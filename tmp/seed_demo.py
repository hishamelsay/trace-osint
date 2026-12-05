import asyncio, os
os.environ.setdefault("TRACE_DATABASE_URL", "sqlite+aiosqlite:////tmp/demo.db")
from app.db.migrations import upgrade_to_head
from app.db.session import Database
from app.db.repositories import AuditRepository, InvestigationRepository, SourceRepository, TargetSpec
from app.db.repositories.findings import FindingRepository
from app.collectors.bootstrap import register_catalog_sources
from app.audit import record_run_started, record_run_finished
from app.core.states import FindingState, InvestigationStatus, TargetKind, VerificationStatus

ANSWERS = {
    "github": (FindingState.FOUND, 0.95, "https://github.com/octocat",
               "The profile page loaded and its title names the handle."),
    "gitlab": (FindingState.FOUND, 0.9, "https://gitlab.com/octocat",
               "The account page loaded and its name field matches the handle."),
    "codeberg": (FindingState.NOT_FOUND, 0.9, None,
                 "The platform returned its documented not-found page."),
    "keybase": (FindingState.RATE_LIMITED, None, None,
                "The platform asked us to slow down, so this check did not answer."),
}

async def main():
    await upgrade_to_head(os.environ["TRACE_DATABASE_URL"])
    db = Database(os.environ["TRACE_DATABASE_URL"])
    await register_catalog_sources(db)
    async with db.transaction() as s:
        investigations = InvestigationRepository(s)
        findings = FindingRepository(s)
        sources = SourceRepository(s)
        audit = AuditRepository(s)
        a = await investigations.create([TargetSpec(kind=TargetKind.USERNAME, value="octocat")],
                                        label="Case 14 initial", operator="dina",
                                        selected_sources=["github", "gitlab", "codeberg", "keybase"])
        await record_run_started(audit, investigation_id=a.id, total_tasks=4, operator="dina",
                                 skipped_pairs=1, not_asked=[("phone", "+201000000000")])
        for name, (state, conf, url, evidence) in ANSWERS.items():
            source = await sources.get_or_create(name, category="code", base_url="https://%s.test" % name)
            await findings.upsert_with_observation(
                investigation_id=a.id, target_id=a.targets[0].id, source=source, state=state,
                verification_status=VerificationStatus.VERIFIED, evidence_summary=evidence,
                confidence=conf, public_url=url)
        from app.db.repositories.engine_tasks import EngineTaskRepository
        tasks = EngineTaskRepository(s)
        for name, (state, conf, url, evidence) in ANSWERS.items():
            stored = await sources.get_by_name(name)
            await tasks.insert_pending(a.id, [{
                "investigation_id": a.id, "target_id": a.targets[0].id, "source_id": stored.id,
                "status": "failed" if state is FindingState.RATE_LIMITED else "completed",
                "attempts": 1,
            }])
        a.started_at = a.created_at
        await investigations.set_status(a.id, InvestigationStatus.COMPLETED)
        await record_run_finished(audit, investigation_id=a.id, outcome="completed",
                                  total_tasks=4, completed_tasks=4, failed_tasks=0, operator="dina")

        b = await investigations.create([TargetSpec(kind=TargetKind.USERNAME, value="octocat")],
                                        label="Case 14 re-run", operator="sam",
                                        selected_sources=["github", "gitlab", "codeberg", "keybase", "hackernews"])
        await record_run_started(audit, investigation_id=b.id, total_tasks=5, operator="sam")
        changed = dict(ANSWERS)
        changed["github"] = (FindingState.NOT_FOUND, 0.9, "https://github.com/octocat",
                             "The platform answered with its documented absence signal.")
        changed["hackernews"] = (FindingState.FOUND, 0.8, "https://news.ycombinator.com/user?id=octocat",
                                 "The user page loaded and names the handle.")
        for name, (state, conf, url, evidence) in changed.items():
            source = await sources.get_or_create(name, category="code", base_url="https://%s.test" % name)
            await findings.upsert_with_observation(
                investigation_id=b.id, target_id=b.targets[0].id, source=source, state=state,
                verification_status=VerificationStatus.VERIFIED, evidence_summary=evidence,
                confidence=conf, public_url=url)
        for name in changed:
            stored = await sources.get_by_name(name)
            await tasks.insert_pending(b.id, [{
                "investigation_id": b.id, "target_id": b.targets[0].id, "source_id": stored.id,
                "status": "completed", "attempts": 1,
            }])
        b.started_at = b.created_at
        await investigations.set_status(b.id, InvestigationStatus.COMPLETED)
        await record_run_finished(audit, investigation_id=b.id, outcome="completed",
                                  total_tasks=5, completed_tasks=5, failed_tasks=0, operator="sam")

        c = await investigations.create([TargetSpec(kind=TargetKind.USERNAME, value="torvalds")],
                                        label="Case 15 live", operator="dina")
        await record_run_started(audit, investigation_id=c.id, total_tasks=12, operator="dina")
        await investigations.set_status(c.id, InvestigationStatus.RUNNING)
        print("A", a.id); print("B", b.id); print("C", c.id)
    await db.dispose()

asyncio.run(main())
