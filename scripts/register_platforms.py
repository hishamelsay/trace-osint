"""Register the approved username platforms as sources.

The engine only checks a source that exists in the database, and the collector
layer only interprets a response when the source name matches the catalog. This
script is the bridge between the two: it registers the catalog platforms once,
so an investigation can select them, and reports what it did.

It writes nothing else - no targets, no investigations, no findings - and
running it twice is safe.
"""

from __future__ import annotations

import argparse
import asyncio

from app.collectors.models import Platform
from app.collectors.platforms import EXCLUDED_PLATFORMS, PLATFORMS
from app.core.config import get_settings
from app.db.repositories.findings import SourceRepository
from app.db.session import Database


#: Column widths, from the catalog itself: a fixed width let the longest category
#: ("package_registry") run into the URL column, which made the report unreadable
#: exactly where it mattered.
NAME_WIDTH = max(len(platform.name) for platform in PLATFORMS) + 2
CATEGORY_WIDTH = max(len(platform.category) for platform in PLATFORMS) + 2


def _notes(platform: Platform) -> str:
    """The recorded policy text for one platform."""
    return f"{platform.policy_note} Policy: {platform.policy_url}"


def _print_catalog() -> None:
    """Print the catalog without touching the database.

    Both URLs are shown because they are not the same thing: ``base_url`` is what
    a source row stores, and the template is what a request goes to.
    """
    print(f"{'platform':<{NAME_WIDTH}}{'category':<{CATEGORY_WIDTH}}{'base_url':<34}api template")
    for platform in PLATFORMS:
        print(
            f"{platform.name:<{NAME_WIDTH}}{platform.category:<{CATEGORY_WIDTH}}"
            f"{platform.base_url:<34}{platform.api_template}"
        )
    print()
    print("Not collected, with the reason recorded in the catalog:")
    for name, reason in EXCLUDED_PLATFORMS:
        print(f"  {name:<12}{reason}")


async def run(*, dry_run: bool, sync: bool, include_disabled: bool = False) -> int:
    """Register missing sources; report the state of the ones already present.

    A platform that is not enabled by default is skipped unless the caller asks
    for it: the catalog records the decision and this script is where it takes
    effect, so a fresh installation cannot start checking a platform that has
    not been verified.
    """
    settings = get_settings()
    database = Database(settings.database_url)
    created = updated = unchanged = skipped = 0
    try:
        async with database.transaction() as session:
            repository = SourceRepository(session)
            for platform in PLATFORMS:
                existing = await repository.get_by_name(platform.name)
                notes = _notes(platform)
                if not platform.enabled_by_default and not include_disabled:
                    skipped += 1
                    print(
                        f"skip    {platform.name:<{NAME_WIDTH}}disabled by default: "
                        f"{platform.disabled_reason}"
                    )
                    continue
                if existing is None:
                    created += 1
                    # One value, printed and stored: an earlier version printed the
                    # API template while storing the base URL, so the report showed a
                    # URL that never reached the database.
                    stored_base_url = platform.base_url
                    print(
                        f"create  {platform.name:<{NAME_WIDTH}}"
                        f"{platform.category:<{CATEGORY_WIDTH}}{stored_base_url}"
                    )
                    if not dry_run:
                        await repository.get_or_create(
                            platform.name,
                            category=platform.category,
                            base_url=stored_base_url,
                            notes=notes,
                        )
                    continue
                changes = [
                    field
                    for field, current, wanted in (
                        ("category", existing.category, platform.category),
                        ("base_url", existing.base_url, platform.base_url),
                        ("notes", existing.notes or "", notes),
                    )
                    if current != wanted
                ]
                if not changes:
                    unchanged += 1
                    print(f"keep    {platform.name:<{NAME_WIDTH}}already registered")
                    continue
                if not sync:
                    unchanged += 1
                    print(
                        f"keep    {platform.name:<{NAME_WIDTH}}already registered "
                        f"(differs in {', '.join(changes)}; --sync updates it)"
                    )
                    continue
                updated += 1
                print(f"update  {platform.name:<{NAME_WIDTH}}{', '.join(changes)}")
                if not dry_run:
                    existing.category = platform.category
                    existing.base_url = platform.base_url
                    existing.notes = notes
    except Exception as error:  # noqa: BLE001 - the message is the whole value here
        print(f"could not read the database: {type(error).__name__}: {error}")
        print("Run 'alembic upgrade head' first if the database has never been created.")
        return 1
    finally:
        await database.dispose()

    verb = "would create" if dry_run else "created"
    print()
    print(f"{verb} {created}, updated {updated}, unchanged {unchanged}, skipped {skipped}")
    if skipped:
        print(
            "Skipped platforms are in the catalog but not enabled; pass "
            "--include-disabled to register one deliberately."
        )
    if dry_run:
        print("Dry run: nothing was written.")
    return 0


def main() -> int:
    """Parse arguments and run."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="print the catalog and exit")
    parser.add_argument("--dry-run", action="store_true", help="report without writing")
    parser.add_argument(
        "--sync",
        action="store_true",
        help="update the category, base_url and notes of sources that already exist",
    )
    parser.add_argument(
        "--include-disabled",
        action="store_true",
        help="also register platforms the catalog disables by default",
    )
    arguments = parser.parse_args()
    if arguments.list:
        _print_catalog()
        return 0
    return asyncio.run(
        run(
            dry_run=arguments.dry_run,
            sync=arguments.sync,
            include_disabled=arguments.include_disabled,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
