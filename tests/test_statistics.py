"""The statistics page counts stored rows and says what it counted (2026-12-06).

The rule the page exists under is that a number without its population is not
evidence, it just looks like it. So these tests check three things and no more: the
figures equal the rows they came from, each section states the population it was
counted from, and a series with nothing in it says so instead of drawing an axis.
"""

from __future__ import annotations

from pathlib import Path

from httpx import AsyncClient

from app.collectors import exclusions
from app.core.states import FindingState, InvestigationStatus, TargetKind, VerificationStatus
from app.db.repositories import InvestigationRepository, SourceRepository, TargetSpec
from app.db.repositories.audit import AuditRepository
from app.db.repositories.findings import FindingRepository
from app.db.session import Database

ROOT = Path(__file__).resolve().parents[1]


async def store_run(
    db: Database,
    answers: list[tuple[str, FindingState, float | None]],
    *,
    label: str | None = None,
    skipped_pairs: int | None = None,
) -> str:
    """One stored run: a finding per (platform, state, confidence), and its plan."""
    async with db.transaction() as session:
        investigations = InvestigationRepository(session)
        investigation = await investigations.create(
            [TargetSpec(kind=TargetKind.USERNAME, value="example-user-0000")], label=label
        )
        findings = FindingRepository(session)
        sources = SourceRepository(session)
        for name, state, confidence in answers:
            source = await sources.get_or_create(
                name, category="code", base_url=f"https://{name}.test"
            )
            await findings.upsert_with_observation(
                investigation_id=investigation.id,
                target_id=investigation.targets[0].id,
                source=source,
                state=state,
                verification_status=VerificationStatus.VERIFIED,
                evidence_summary=f"{name} answered for example-user-0000",
                confidence=confidence,
                public_url=f"https://{name}.test/example-user-0000",
            )
        if skipped_pairs is not None:
            await AuditRepository(session).append(
                action="investigation.run_started",
                actor="sample operator",
                investigation_id=investigation.id,
                summary="The run started.",
                detail={"skipped_pairs": skipped_pairs},
            )
        await investigations.set_status(investigation.id, InvestigationStatus.COMPLETED)
        return investigation.id


async def test_the_page_counts_the_rows_it_was_given(client: AsyncClient, db: Database) -> None:
    """Two runs, five checks: the page prints what is stored, not what it expected."""
    await store_run(
        db,
        [
            ("github", FindingState.FOUND, 0.95),
            ("gitlab", FindingState.NOT_FOUND, 0.90),
            ("codeberg", FindingState.ERROR, None),
        ],
        skipped_pairs=2,
    )
    await store_run(
        db,
        [
            ("github", FindingState.FOUND, 0.50),
            ("mastodon", FindingState.RATE_LIMITED, None),
        ],
        skipped_pairs=1,
    )

    page = (await client.get("/statistics")).text

    assert "Run outcomes" in page
    # found 2, not found 1, could not check 2 (one error, one rate limit), skipped 3
    assert "<td class=\"mono\">2</td>" in page
    assert "Skipped" in page
    assert "<td class=\"mono\">3</td>" in page
    # confidence: one 0.50, one 0.95, and nothing for the rows without a value
    assert "0.50" in page and "0.95" in page


async def test_every_series_states_the_population_it_counted(
    client: AsyncClient, db: Database
) -> None:
    """The denominator is on the page, next to the chart, in words."""
    await store_run(db, [("github", FindingState.FOUND, 0.95)], skipped_pairs=1)

    page = (await client.get("/statistics")).text

    assert "1 check across 1 run." in page
    assert "1 result carry a confidence value." in page
    assert f"{exclusions.counts()['examined']} platforms in the table." in page


async def test_the_platform_buckets_are_the_evidence_files_own_words(
    client: AsyncClient,
) -> None:
    """The page follows the file rather than holding its own vocabulary for it."""
    counts = exclusions.counts()

    page = (await client.get("/statistics")).text

    for verdict in {row["verdict"] for row in exclusions.platforms()}:
        assert verdict in page
    for value in counts.values():
        assert str(value) in page
    # no fourth word invented for the middle bucket
    for invented in ("held", "possible", "weak"):
        assert invented not in page.lower()


async def test_a_series_with_no_rows_says_so_instead_of_drawing_an_axis(
    client: AsyncClient,
) -> None:
    """An empty instance has nothing to count, and the page says that in words."""
    page = (await client.get("/statistics")).text

    assert page.count("No rows yet, so there is nothing to draw.") == 2
    # the platform audit is not empty: it comes from the committed table, not the database
    assert "ADMITTED" in page


async def test_the_arabic_page_is_arabic_and_agrees_its_counts(
    client: AsyncClient, db: Database
) -> None:
    """One run in Arabic is "تشغيل واحد", not "1 تشغيل واحد"."""
    await store_run(db, [("github", FindingState.FOUND, 0.95)], skipped_pairs=1)

    page = (await client.get("/statistics/ar")).text

    assert 'dir="rtl"' in page
    assert "تغطية المنصّات" in page
    assert "تشغيل واحد" in page
    assert "1 تشغيل" not in page
    # the file's bucket key is looked up in the catalogue, so the Arabic page reads Arabic
    assert "مقبولة" in page
    assert 'href="/statistics"' in page


async def test_the_charts_are_inline_svg_and_nothing_else_draws_them(
    client: AsyncClient, db: Database
) -> None:
    """No library, no canvas, no script: the markup is the chart."""
    await store_run(db, [("github", FindingState.FOUND, 0.95)], skipped_pairs=1)

    page = (await client.get("/statistics")).text

    assert '<svg class="chart"' in page
    assert 'role="img"' in page
    assert 'aria-label="Run outcomes"' in page
    assert "<canvas" not in page
    # the page's only scripts are the site chrome's: the theme line, the i18n payload
    # and app.js. Nothing inside a chart is script, which is what this pins.
    assert page.count("<script") == 3
    for figure in page.split('<figure class="chart-figure">')[1:]:
        assert "<script" not in figure.split("</figure>")[0]
    for library in ("matplotlib", "plotly", "chart.js", "d3", "bokeh", "altair"):
        assert library not in (ROOT / "requirements.txt").read_text().lower()


async def test_the_arabic_chart_reads_in_the_same_direction_as_the_sentence(
    client: AsyncClient, db: Database
) -> None:
    """In RTL the labels sit on the right and the bars grow leftwards."""
    await store_run(db, [("github", FindingState.FOUND, 0.95)], skipped_pairs=1)

    page = (await client.get("/statistics/ar")).text

    # the label of the first bar is anchored at the right edge of the 720-wide canvas
    assert 'x="706" y=' in page
    assert 'text-anchor="end"' in page


def test_every_bucket_the_evidence_file_uses_has_a_label_in_both_editions() -> None:
    """A bucket renamed in the file fails here instead of shipping an English word.

    The page looks the file's verdict up as stats_bucket_<KEY> in the catalogue it is
    rendering. A key with no label falls back to the raw key, which is right for an
    unexpected bucket and wrong as a permanent state on an Arabic page, so this pins
    that every key the file actually uses is labelled in both catalogues.
    """
    from app.web.i18n import ar as arabic, en as english

    for verdict in {row["verdict"] for row in exclusions.platforms()}:
        key = "stats_bucket_" + verdict
        assert key in english.STRINGS, f"no English label for {verdict}"
        assert key in arabic.STRINGS, f"no Arabic label for {verdict}"
        label = arabic.STRINGS[key]
        assert any("\u0600" <= character <= "\u06ff" for character in label), (
            f"the Arabic label for {verdict} is not Arabic: {label!r}"
        )


def test_an_unknown_bucket_falls_back_to_the_key_rather_than_a_guess() -> None:
    """The fallback is the file's word, not a translation invented at render time."""
    from app.web.pages import _label_for

    assert _label_for("SOMETHING_NEW", {"stats_bucket_ADMITTED": "مقبولة"}) == "SOMETHING_NEW"
    assert _label_for("found", {"found": "Found"}) == "Found"


async def test_the_arabic_page_names_the_buckets_in_arabic(
    client: AsyncClient, db: Database
) -> None:
    """ADMITTED on the Arabic page reads مقبولة, and the token stays out of the text.

    The token is in the markup, on the bar and on the table row, where a test can read
    it and a reader cannot: the Arabic page must not print the evidence file's English
    vocabulary as a label, but it must still be checkable against that file.
    """
    page = (await client.get("/statistics/ar")).text

    assert "مقبولة" in page
    assert "مستبعَدة" in page
    assert ">ADMITTED<" not in page
    assert 'data-verdict="ADMITTED"' in page


def test_a_new_status_keeps_the_files_order_and_needs_no_edit_here() -> None:
    """A bucket added to the table appears in its own place, labelled or raw.

    The page reads the statuses the file emits, so a sixth status is a row in the
    table and two catalogue entries, not an edit to this page. A status with no label
    yet is printed as the file spells it rather than dropped or guessed at.
    """
    from app.results.statistics import platform_coverage

    rows = [
        {"verdict": "ADMITTED"},
        {"verdict": "QUALIFIED"},
        {"verdict": "capture_pending"},
        {"verdict": "EXCLUDED"},
        {"verdict": "capture_pending"},
    ]
    series = platform_coverage(rows, order=["admitted", "qualified", "excluded", "capture_pending"])

    assert [bar["key"] for bar in series["bars"]] == [
        "ADMITTED",
        "QUALIFIED",
        "EXCLUDED",
        "capture_pending",
    ]
    assert series["bars"][-1]["value"] == 2
    assert series["total"] == 5


def test_a_bucket_the_file_does_not_declare_is_never_invented() -> None:
    """A verdict the file does not declare is not drawn at zero on the page."""
    from app.results.statistics import platform_coverage

    series = platform_coverage([{"verdict": "ADMITTED"}], order=["admitted", "capture_pending"])

    assert [bar["key"] for bar in series["bars"]] == ["ADMITTED"]


def test_a_declared_bucket_with_no_rows_is_drawn_at_zero() -> None:
    """An empty bucket stays a bucket: it is a state of the census, not a word to drop.

    Capture pending went to zero when the deployed host confirmed the one platform in
    it. The page reads the file's own bucket map, so the bucket is still drawn - at
    zero, labelled, with its token - instead of vanishing with its last row.
    """
    from app.results.statistics import platform_coverage

    series = platform_coverage(
        [{"verdict": "ADMITTED"}, {"verdict": "EXCLUDED"}],
        order=["admitted", "qualified", "capture_pending", "excluded"],
        tokens={
            "admitted": "ADMITTED",
            "qualified": "QUALIFIED",
            "capture_pending": "PENDING",
            "excluded": "EXCLUDED",
        },
    )

    assert [bar["key"] for bar in series["bars"]] == [
        "ADMITTED",
        "QUALIFIED",
        "PENDING",
        "EXCLUDED",
    ]
    assert [bar["value"] for bar in series["bars"]] == [1, 0, 0, 1]
    assert series["total"] == 2


async def test_every_bucket_carries_its_token_in_the_markup_and_its_label_as_text(
    client: AsyncClient,
) -> None:
    """Each edition prints the label a reader reads and carries the file's own token.

    Two readers of one page: a person reads "capture pending" or بانتظار الالتقاط, and
    a test reads data-verdict="PENDING". Without the token the page cannot be checked
    against the file it is counted from; without the label the file's vocabulary is
    what a reader gets.
    """
    from app.web.i18n import ar as arabic, en as english

    # Every bucket the file declares, not just the ones with rows today: a bucket that
    # empties out still has to be on the page, so the check follows the declaration.
    tokens = sorted(exclusions.verdict_tokens().values())
    assert tokens, "the exclusion file declares no buckets to check"
    assert "PENDING" in tokens, "the empty bucket is the one this test exists for"

    for path, strings in (("/statistics", english.STRINGS), ("/statistics/ar", arabic.STRINGS)):
        page = (await client.get(path)).text
        for token in tokens:
            assert f'data-verdict="{token}"' in page, f"{token} is not on {path}"
            label = strings["stats_bucket_" + token]
            assert f">{label}<" in page, f"{label} is not printed as text on {path}"


def test_the_two_spellings_of_one_bucket_share_one_label() -> None:
    """The row verdict and the counts key resolve to the same word, not to two."""
    from app.web.i18n import ar as arabic, en as english
    from app.web.pages import _label_for

    for strings in (english.STRINGS, arabic.STRINGS):
        assert _label_for("PENDING", strings) == _label_for("capture_pending", strings)
        assert _label_for("PENDING", strings) != "PENDING"


async def test_a_stopped_run_puts_its_never_sent_pairs_in_skipped(
    client: AsyncClient, db: Database
) -> None:
    """A pair that was queued and never sent is skipped, not an absence.

    The plan writes a row for every pair it queues. A pair whose row has no start time
    was never put to a platform, so it is not a check that came back negative and it is
    not a check at all: it belongs in Skipped, beside the pairs the plan left out. The
    two are added as recorded facts, not derived by subtracting outcomes.
    """
    from app.audit import record_run_started
    from app.db.repositories.engine_tasks import EngineTaskRepository

    async with db.transaction() as session:
        investigations = InvestigationRepository(session)
        investigation = await investigations.create(
            [TargetSpec(kind=TargetKind.USERNAME, value="example-user-0002")]
        )
        sources = SourceRepository(session)
        pairs = []
        for name in ("github", "gitlab", "codeberg", "mastodon"):
            source = await sources.get_or_create(
                name, category="code", base_url=f"https://{name}.test"
            )
            pairs.append(
                {
                    "investigation_id": investigation.id,
                    "target_id": investigation.targets[0].id,
                    "source_id": source.id,
                    "status": "pending",
                    "attempts": 0,
                }
            )
        tasks = EngineTaskRepository(session)
        await tasks.insert_pending(investigation.id, pairs)
        # one pair reached a platform; the other three never left the queue
        first = (await tasks.list_for_investigation(investigation.id))[0]
        await tasks.mark_running(first)
        await tasks.cancel_unfinished(investigation.id)
        await investigations.set_status(investigation.id, InvestigationStatus.CANCELLED)
        # and the plan had already left two pairs out for a kind reason
        await record_run_started(
            AuditRepository(session),
            investigation_id=investigation.id,
            total_tasks=len(pairs),
            skipped_pairs=2,
        )

    page = (await client.get("/statistics")).text

    # 2 left out of the plan + 3 queued and never sent
    assert '<td class="mono">5</td>' in page
    assert "Skipped counts the pairs a plan left out" in page
    # the never-sent pairs are not findings: no outcome bar is drawn for them
    assert '<td class="mono">0</td>' in page


async def test_a_completed_runs_leftover_rows_are_not_counted_as_skipped(
    client: AsyncClient, db: Database
) -> None:
    """Only a run that stopped contributes its never-sent pairs.

    A completed run can leave rows behind that were never started - a re-run's
    leftovers, a row whose task was dropped - and its own page does not show them as
    cancelled. Counting them here would make this page disagree with the run it is
    counting, so the count is limited to rows whose run actually stopped.
    """
    from app.audit import record_run_started
    from app.db.repositories.engine_tasks import EngineTaskRepository

    async with db.transaction() as session:
        investigations = InvestigationRepository(session)
        investigation = await investigations.create(
            [TargetSpec(kind=TargetKind.USERNAME, value="example-user-0003")]
        )
        sources = SourceRepository(session)
        pairs = []
        for name in ("github", "gitlab", "codeberg"):
            source = await sources.get_or_create(
                name, category="code", base_url=f"https://{name}.test"
            )
            pairs.append(
                {
                    "investigation_id": investigation.id,
                    "target_id": investigation.targets[0].id,
                    "source_id": source.id,
                    "status": "pending",
                    "attempts": 0,
                }
            )
        tasks = EngineTaskRepository(session)
        await tasks.insert_pending(investigation.id, pairs)
        await tasks.cancel_unfinished(investigation.id)
        await investigations.set_status(investigation.id, InvestigationStatus.COMPLETED)
        await record_run_started(
            AuditRepository(session),
            investigation_id=investigation.id,
            total_tasks=len(pairs),
            skipped_pairs=1,
        )

    assert await _never_started_for(db, investigation.id) == 0
    page = (await client.get("/statistics")).text
    # the plan's one left-out pair is still counted; the three unstarted rows are not
    assert '<td class="mono">1</td>' in page


async def _never_started_for(db: Database, investigation_id: str) -> int:
    from app.db.repositories.engine_tasks import EngineTaskRepository

    async with db.transaction() as session:
        return (await EngineTaskRepository(session).never_started_counts()).get(investigation_id, 0)
