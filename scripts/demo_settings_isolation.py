"""Two applications, one process, different settings.

Run this to see the Phase 1.1 correction working without reading a test:
each application is built with its own settings object, each answers with its
own target cap and phone region, and the process-wide defaults stay untouched.

    ./.venv/bin/python scripts/demo_settings_isolation.py
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path

# Run from the project root without installing the package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from httpx import ASGITransport, AsyncClient

from app.core.config import Settings, get_settings
from app.main import create_app

THREE_TARGETS = {
    "targets": [
        {"kind": "username", "value": "alpha"},
        {"kind": "username", "value": "bravo"},
        {"kind": "username", "value": "charlie"},
    ]
}
US_PHONE = {"targets": [{"kind": "phone", "value": "4152678901"}]}


def build(name: str, directory: Path, **overrides: object):
    """One application with its own database file and its own settings."""
    settings = Settings(
        _env_file=None,
        environment="test",
        database_url=f"sqlite+aiosqlite:///{directory / (name + '.db')}",
        log_level="CRITICAL",
        log_format="text",
        **overrides,  # type: ignore[arg-type]
    )
    return create_app(settings)


async def main() -> None:
    directory = Path(tempfile.mkdtemp(prefix="trace-isolation-"))
    strict = build("strict", directory, max_targets_per_investigation=2, default_phone_region="US")
    relaxed = build("relaxed", directory, max_targets_per_investigation=5, default_phone_region="EG")

    process_defaults = get_settings()
    print("process defaults          : max_targets=%d region=%s (object %s)" % (
        process_defaults.max_targets_per_investigation,
        process_defaults.default_phone_region,
        hex(id(process_defaults)),
    ))
    for label, application in (("strict ", strict), ("relaxed", relaxed)):
        settings = application.state.settings
        print("%s application settings : max_targets=%d region=%s (object %s)" % (
            label,
            settings.max_targets_per_investigation,
            settings.default_phone_region,
            hex(id(settings)),
        ))
    print()

    async with strict.router.lifespan_context(strict), relaxed.router.lifespan_context(relaxed):
        clients = {
            "strict ": AsyncClient(transport=ASGITransport(app=strict), base_url="http://strict.test"),
            "relaxed": AsyncClient(transport=ASGITransport(app=relaxed), base_url="http://relaxed.test"),
        }
        for label, client in clients.items():
            async with client:
                many = await client.post("/api/investigations", json=THREE_TARGETS)
                phone = await client.post("/api/investigations", json=US_PHONE)
                normalised = (
                    phone.json()["targets"][0]["value"] if phone.status_code == 201 else "-"
                )
                print(
                    "%s: 3 targets -> %d %-12s | US phone 4152678901 -> %d %s" % (
                        label,
                        many.status_code,
                        many.json()["error"]["code"] if many.status_code != 201 else "created",
                        phone.status_code,
                        normalised,
                    )
                )


if __name__ == "__main__":
    asyncio.run(main())
