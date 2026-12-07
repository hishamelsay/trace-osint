"""One unit of engine work: check one target against one source.

The worker is deliberately thin. It asks the request manager for one URL, maps
the result to a finding state, and persists two things in short-lived sessions:
the task row (what the engine did) and the finding (what was observed). No
database session is open while the request is in flight, and nothing here ever
turns a transport problem into a negative finding.
"""

from __future__ import annotations

import asyncio
import time
from typing import Callable

from app.collectors.control import ControlProbe, calibrate
from app.collectors.identifiers import IdentifierCollector
from app.collectors.models import Detection
from app.collectors.registry import CollectorRegistry
from app.core.logging import get_logger
from app.core.states import (
    FindingState,
    TargetKind,
    VerificationStatus,
    classify_transport_status,
)
from app.db.models import UNATTRIBUTED_OPERATOR
from app.db.repositories.engine_tasks import EngineTaskRepository
from app.audit import record_probe
from app.db.repositories.audit import AuditRepository
from app.db.repositories.findings import FindingRepository, SourceRepository
from app.db.session import Database
from app.engine.exceptions import EngineError
from app.engine.models import FetchResult, TaskOutcome, TaskSpec, TaskStatus
from app.engine.request_manager import HttpRequestManager

logger = get_logger(__name__)


class SourceWorker:
    """Execute one (target, source) task."""

    def __init__(
        self,
        *,
        request_manager: HttpRequestManager,
        database: Database,
        clock: Callable[[], float] = time.perf_counter,
        collectors: CollectorRegistry | None = None,
        task_deadline_seconds: float = 33.0,
    ) -> None:
        self._requests = request_manager
        self._database = database
        self._clock = clock
        #: One ceiling for the whole task, not one per wait inside it. The permit wait
        #: and the request each have their own bound, but a task can still be held by
        #: something neither of them owns (a name lookup, a body read, a connection the
        #: client never returns). Without this the task stays in flight, the run never
        #: closes, and nothing is recorded about the check that never happened.
        self._task_deadline = float(task_deadline_seconds)
        # A source only gets platform-aware detection when a collector exists for
        # its name and the target is a username. Everything else keeps the
        # transport-only classification, which is what every earlier phase used.
        self._collectors = collectors
        # One probe for the life of this worker, which is the life of one run: a
        # platform's control request is issued once per run and every absence in
        # that run is calibrated against the same live answer.
        self._probe = ControlProbe(request_manager)

    async def execute(
        self,
        task: TaskSpec,
        *,
        investigation_id: str,
        operator: str = UNATTRIBUTED_OPERATOR,
    ) -> TaskOutcome:
        """Run one task and persist its task row and finding.

        ``operator`` is the name recorded on the investigation that owns this task.
        Every audit entry the task writes carries it as the actor, so the log
        answers who asked for the check as well as what it returned.
        """
        if not self._can_answer(task):
            # The plan leaves these pairs out, so reaching this means a durable row
            # that predates the rule. The request is not sent: it would disclose the
            # target value to a platform that cannot answer for that kind, and the
            # only possible result is a transport classification that says nothing
            # about the target.
            outcome = TaskOutcome(
                task=task,
                status=TaskStatus.CANCELLED,
                state=FindingState.UNKNOWN,
                error=(
                    f"{task.source.name} cannot check a {task.target.kind} target, "
                    "so no request was sent"
                ),
                evidence=(
                    f"No request was sent: {task.source.name} cannot check a "
                    f"{task.target.kind} target, so the value was not disclosed to it. "
                    "Nothing is claimed about the target."
                ),
            )
            await self._persist(task, investigation_id, outcome, None, operator)
            return outcome
        url = self._request_url(task)
        started = self._clock()
        await self._mark_running(task, investigation_id)
        try:
            async with asyncio.timeout(self._task_deadline):
                result = await self._requests.fetch(url, label=task.key)
        except TimeoutError:
            # The task's own ceiling, reached somewhere the request's own bounds do not
            # cover. The check is recorded as a failure and the run moves on: a run that
            # waits on one task forever never closes, and a closed run with a counted
            # failure says more than an open one that says nothing.
            duration = self._clock() - started
            logger.warning(
                "task exceeded its deadline",
                extra={
                    "investigation_id": investigation_id,
                    "task": task.key,
                    "deadline_seconds": self._task_deadline,
                },
            )
            outcome = TaskOutcome(
                task=task,
                status=TaskStatus.FAILED,
                state=FindingState.ERROR,
                error=(
                    f"the check did not finish within its {self._task_deadline:g}s deadline "
                    "and was abandoned; no answer was received, so this is not a statement "
                    "about whether the account exists"
                ),
                duration_seconds=duration,
            )
            await self._persist(task, investigation_id, outcome, None, operator)
            return outcome
        except asyncio.CancelledError:
            raise
        except EngineError as exc:
            logger.warning(
                "task failed before a response",
                extra={"investigation_id": investigation_id, "task": task.key, "reason": str(exc)},
            )
            outcome = TaskOutcome(
                task=task,
                status=TaskStatus.FAILED,
                state=FindingState.ERROR,
                error=str(exc),
                duration_seconds=self._clock() - started,
            )
            await self._persist(task, investigation_id, outcome, None, operator)
            return outcome
        duration = self._clock() - started
        try:
            outcome = self._classify(task, result, duration)
            async with asyncio.timeout(self._task_deadline):
                outcome = await self._probe_absence(task, result, outcome, duration)
        except TimeoutError:
            # The control request is a second request in the same task. If it is the one
            # that never returns, the answer it was meant to confirm is withdrawn rather
            # than left waiting: an unconfirmed absence is recorded as unknown.
            logger.warning(
                "control probe exceeded the task deadline",
                extra={"investigation_id": investigation_id, "task": task.key},
            )
            outcome = TaskOutcome(
                task=task,
                status=TaskStatus.FAILED,
                state=FindingState.ERROR,
                error=(
                    "the control check did not finish within the task's deadline, so the "
                    "answer was withdrawn; this is not a statement about whether the "
                    "account exists"
                ),
                duration_seconds=self._clock() - started,
            )
            await self._persist(task, investigation_id, outcome, None, operator)
            return outcome
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # A classification bug must not leave the durable row in "running": that
            # row is what a later reader trusts. The exception class is recorded and
            # its message is not, because it can carry a platform's own words. The
            # finding says the check produced no usable answer, which is true.
            logger.exception(
                "classification failed after a response arrived",
                extra={"investigation_id": investigation_id, "task": task.key},
            )
            outcome = TaskOutcome(
                task=task,
                status=TaskStatus.FAILED,
                state=FindingState.ERROR,
                attempts=result.attempts,
                http_status=result.status,
                error=f"classification failed: {type(exc).__name__}",
                duration_seconds=self._clock() - started,
                evidence=(
                    "A response arrived, but this collector could not classify it, so the "
                    "check produced no usable answer. Nothing is claimed about the target."
                ),
            )
        await self._persist(task, investigation_id, outcome, result, operator)
        return outcome

    def _request_url(self, task: TaskSpec) -> str:
        """The URL this task is requested at.

        An identifier collector (email, phone) owns how its value appears in the URL:
        Gravatar asks for the hash of an address, never the address. ``SourceSpec.url_for``
        only URL-encodes the raw value, so using it here put the address itself in the
        request and never matched a profile. A username collector keeps the source
        spec's URL, which is what every earlier phase requested.
        """
        collector = self._collector_for(task)
        if isinstance(collector, IdentifierCollector):
            return collector.url_for(collector.normalise(task.target.value))
        return task.source.url_for(task.target.value)

    def _collector_for(self, task: TaskSpec):
        """The platform collector for this task, when there is one."""
        if self._collectors is None or not self._can_answer(task):
            return None
        return self._collectors.get(task.source.name)

    def _can_answer(self, task: TaskSpec) -> bool:
        """Whether this source can produce an answer for this target kind."""
        if self._collectors is None:
            return task.target.kind == TargetKind.USERNAME.value
        return self._collectors.supports_kind(task.source.name, task.target.kind)

    def _classify(self, task: TaskSpec, result: FetchResult, duration: float) -> TaskOutcome:
        """Map a fetch result to a task status and a finding state.

        When a platform collector exists for this source, the collector reads the
        response and decides the state, verification, confidence and evidence.
        Otherwise the transport status is all this phase can honestly record.
        """
        detection = self._detection(task, result)
        if detection is not None:
            return self._outcome_from(task, detection, result, duration)
        if result.status is None:
            state = FindingState.RATE_LIMITED if result.error_type == "status" else FindingState.ERROR
            return TaskOutcome(
                task=task,
                status=TaskStatus.FAILED,
                state=state,
                attempts=result.attempts,
                error=result.error or "no response",
                duration_seconds=duration,
            )
        state = classify_transport_status(result.status)
        status = TaskStatus.COMPLETED
        if state in (FindingState.ERROR, FindingState.RATE_LIMITED):
            status = TaskStatus.FAILED
        return TaskOutcome(
            task=task,
            status=status,
            state=state,
            attempts=result.attempts,
            http_status=result.status,
            duration_seconds=duration,
            bytes_received=len(result.body),
        )

    def _detection(self, task: TaskSpec, result: FetchResult) -> Detection | None:
        """The collector's reading of one response, or None without a collector."""
        collector = self._collector_for(task)
        if collector is None:
            return None
        return collector.interpret(collector.normalise(task.target.value), result)

    def _outcome_from(
        self, task: TaskSpec, detection: Detection, result: FetchResult, duration: float
    ) -> TaskOutcome:
        """The task outcome that carries one detection."""
        status = TaskStatus.COMPLETED
        if detection.state in (FindingState.ERROR, FindingState.RATE_LIMITED):
            status = TaskStatus.FAILED
        return TaskOutcome(
            task=task,
            status=status,
            state=detection.state,
            attempts=result.attempts,
            http_status=result.status,
            error=result.error,
            duration_seconds=duration,
            bytes_received=len(result.body),
            verification=detection.verification,
            confidence=detection.confidence,
            evidence=detection.evidence,
            public_url=detection.public_url,
            signals=tuple(str(name) for name in detection.detail.get("signals_agreed", ())),
            error_class=detection.detail.get("error_class"),
            band=detection.as_result(
                platform=task.source.name, handle=task.target.value
            ).band.value,
            rate_limit_stated_by=detection.detail.get("rate_limit_stated_by"),
            retry_after_seconds=detection.detail.get("retry_after_seconds"),
        )

    async def _probe_absence(
        self,
        task: TaskSpec,
        result: FetchResult,
        outcome: TaskOutcome,
        duration: float,
    ) -> TaskOutcome:
        """Cross-check an absence against a live control request in this run.

        Only an absence is cross-checked: a ``FOUND`` rests on the platform naming
        the handle, which no absence signature can affect, and anything else is
        already not a negative finding. The control is issued once per platform per
        run, so the second and later absences in a run reuse the first answer and
        record the same confirmation.

        A control that disagrees, or that never got an answer, withdraws the
        absence to ``UNKNOWN``. That is the whole point of the probe: ``NOT_FOUND``
        is reported only when the real response and the control both agree the
        shape is an absence.
        """
        if outcome.state is not FindingState.NOT_FOUND:
            return outcome
        collector = self._collector_for(task)
        if collector is None:
            return outcome
        detection = self._detection(task, result)
        if detection is None or detection.state is not FindingState.NOT_FOUND:
            return outcome
        handle = collector.normalise(task.target.value)
        if self._requests is None:
            # The engine always supplies a request manager (see ``_worker``). A
            # worker built without one can only classify responses, so no control
            # could have been issued and the absence is withdrawn rather than
            # recorded on the captured signal alone.
            calibrated = calibrate(detection, None, control_handle=None)
        else:
            calibrated = await self._probe.calibrate(
                collector,
                handle,
                detection,
                url_for=lambda value: task.source.url_for(value),
            )
        if calibrated is detection:
            return outcome
        return self._outcome_from(task, calibrated, result, duration)

    async def _mark_running(self, task: TaskSpec, investigation_id: str) -> None:
        """Record that this task started, in its own short transaction."""
        async with self._database.transaction() as session:
            source = await SourceRepository(session).get_or_create(
                task.source.name,
                category=task.source.category,
                base_url=task.source.base_url or task.source.url_template,
            )
            repository = EngineTaskRepository(session)
            row = await repository.get_or_create(
                investigation_id=investigation_id,
                target_id=task.target.id,
                source_id=source.id,
            )
            await repository.mark_running(row)

    async def _persist(
        self,
        task: TaskSpec,
        investigation_id: str,
        outcome: TaskOutcome,
        result: FetchResult | None,
        operator: str = UNATTRIBUTED_OPERATOR,
    ) -> None:
        """Store the task result and the finding in one short transaction."""
        evidence = self._evidence_text(task, outcome, result)
        async with self._database.transaction() as session:
            sources = SourceRepository(session)
            source = await sources.get_or_create(
                task.source.name,
                category=task.source.category,
                base_url=task.source.base_url or task.source.url_template,
            )
            tasks = EngineTaskRepository(session)
            row = await tasks.get_or_create(
                investigation_id=investigation_id,
                target_id=task.target.id,
                source_id=source.id,
            )
            await tasks.mark_finished(
                row,
                status=outcome.status,
                finding_state=outcome.state,
                attempts=outcome.attempts,
                http_status=outcome.http_status,
                error=outcome.error,
            )
            finding, observation, change, _created = await FindingRepository(
                session
            ).upsert_with_observation(
                investigation_id=investigation_id,
                target_id=task.target.id,
                source=source,
                state=outcome.state,
                verification_status=outcome.verification or VerificationStatus.INCONCLUSIVE,
                evidence_summary=outcome.evidence or evidence,
                confidence=outcome.confidence,
                public_url=outcome.public_url
                or (result.url if result and result.status is not None else None),
            )
            if observation is not None:
                # The audit entry is written in the same transaction as the
                # finding, so a reader cannot find an action without its record
                # or a record without its action.
                await record_probe(
                    AuditRepository(session),
                    investigation_id=investigation_id,
                    target_kind=task.target.kind,
                    target_value=task.target.value,
                    platform=task.source.name,
                    state=outcome.state,
                    verification=outcome.verification or VerificationStatus.INCONCLUSIVE,
                    confidence=outcome.confidence,
                    http_status=outcome.http_status,
                    finding_id=finding.id,
                    observation_id=observation.id,
                    change=change,
                    observation_count=observation.observation_count,
                    operator=operator,
                    signals=outcome.signals,
                )

    @staticmethod
    def _evidence_text(task: TaskSpec, outcome: TaskOutcome, result: FetchResult | None) -> str:
        """Describe the check that produced the row, without guessing an identity."""
        if outcome.http_status is None:
            return (
                f"No response from {task.source.name}: {outcome.error}. "
                f"This is a transport outcome after {outcome.attempts} attempt(s), not a statement "
                f"about whether the target exists there."
            )
        return (
            f"HTTP {outcome.http_status} from {task.source.name} in "
            f"{outcome.duration_seconds:.3f}s, {outcome.bytes_received} bytes, "
            f"{outcome.attempts} attempt(s). The transport reached the source; this phase records "
            f"the check, not an account verdict."
        )
