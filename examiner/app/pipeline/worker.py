"""
Audit job worker. One job at a time (matches MAX_CONCURRENT_JOBS=1 on a CPU machine).

Claiming is an atomic UPDATE, so two processes can never run the same job. A running job sends a
heartbeat; if the heartbeat goes stale the job is re-queued (or failed after JOB_MAX_ATTEMPTS).
Temporary model problems (Ollama down or slow) are retried later with a delay. Error codes are
stored on the job; prompt text and model replies are never logged or stored here.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional, Sequence, Tuple

from sqlalchemy import or_, select, update

from app.llm.types import LLMTimeout, LLMUnavailable, TokenBudget
from app.models import Document, DocumentStatus, Job, JobStatus, JobType

logger = logging.getLogger(__name__)

TRANSIENT_ERRORS = (LLMUnavailable, LLMTimeout)
RETRY_BACKOFF_SECONDS = 30


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class StageError(Exception):
    """A stage failed for a known reason. `code` is stored on the job and shown to the user."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(message or code)
        self.code = code


class Stage:
    name: str = ""

    async def run(self, ctx: "StageContext") -> None:
        raise NotImplementedError


@dataclass
class StageContext:
    job_id: str
    document_id: str
    owner_id: str
    session_factory: Callable
    gateway: Any
    budget: TokenBudget
    settings: Any

    async def set_progress(self, current: int, total: Optional[int] = None) -> None:
        await asyncio.to_thread(set_section_progress, self.session_factory, self.job_id, current, total)


# ---------------------------------------------------------------- database helpers (synchronous)

def claim_next_job(sf, now: Optional[datetime] = None) -> Optional[str]:
    now = now or utcnow()
    with sf() as db:
        row = db.execute(
            select(Job.id)
            .where(Job.status == JobStatus.QUEUED, Job.type == JobType.AUDIT, Job.queued_at <= now)
            .order_by(Job.queued_at, Job.id).limit(1)
        ).first()
        if row is None:
            return None
        result = db.execute(
            update(Job).where(Job.id == row[0], Job.status == JobStatus.QUEUED)
            .values(status=JobStatus.RUNNING, started_at=now, heartbeat_at=now, locked_at=now,
                    attempts=Job.attempts + 1))
        db.commit()
        return row[0] if result.rowcount == 1 else None


def _mark_queued(db, job: Job, queued_at: Optional[datetime] = None) -> None:
    job.status = JobStatus.QUEUED
    if queued_at is not None:
        job.queued_at = queued_at
    job.locked_at = None
    job.heartbeat_at = None
    job.stage_progress = {}
    job.section_progress_current = 0


def _mark_failed(db, job: Job, code: str, now: datetime) -> None:
    job.status = JobStatus.FAILED
    job.error_code = code
    job.completed_at = now
    job.locked_at = None
    doc = db.get(Document, job.document_id)
    if doc is not None and doc.status == DocumentStatus.ANALYSING:
        doc.status = DocumentStatus.OUTLINE_READY  # the user can press Analyse again


def reclaim_stale_jobs(sf, stale_seconds: int, max_attempts: int, now: Optional[datetime] = None) -> Tuple[int, int]:
    now = now or utcnow()
    cutoff = now - timedelta(seconds=stale_seconds)
    requeued = failed = 0
    with sf() as db:
        stale = db.scalars(select(Job).where(
            Job.status == JobStatus.RUNNING,
            or_(Job.heartbeat_at.is_(None), Job.heartbeat_at < cutoff))).all()
        for job in stale:
            if job.attempts >= max_attempts:
                _mark_failed(db, job, "stale_too_many_attempts", now)
                failed += 1
            else:
                _mark_queued(db, job)
                requeued += 1
        db.commit()
    return requeued, failed


def load_running_job(sf, job_id: str) -> Optional[Tuple[str, str]]:
    with sf() as db:
        job = db.get(Job, job_id)
        if job is None or job.status != JobStatus.RUNNING:
            return None
        return job.document_id, job.owner_id


def write_progress(sf, job_id: str, progress: dict) -> None:
    with sf() as db:
        db.execute(update(Job).where(Job.id == job_id).values(stage_progress=dict(progress)))
        db.commit()


def set_section_progress(sf, job_id: str, current: int, total: Optional[int] = None) -> None:
    values: dict = {"section_progress_current": current}
    if total is not None:
        values["section_progress_total"] = total
    with sf() as db:
        db.execute(update(Job).where(Job.id == job_id).values(**values))
        db.commit()


def send_heartbeat(sf, job_id: str) -> bool:
    with sf() as db:
        result = db.execute(update(Job).where(Job.id == job_id, Job.status == JobStatus.RUNNING)
                            .values(heartbeat_at=utcnow()))
        db.commit()
        return result.rowcount == 1


def finish_completed(sf, job_id: str, now: Optional[datetime] = None) -> bool:
    now = now or utcnow()
    with sf() as db:
        job = db.get(Job, job_id)
        if job is None or job.status != JobStatus.RUNNING:
            return False
        job.status = JobStatus.COMPLETED
        job.completed_at = now
        job.error_code = None
        job.locked_at = None
        doc = db.get(Document, job.document_id)
        if doc is not None:
            doc.status = DocumentStatus.READY
            doc.completed_at = now
        db.commit()
        return True


def finish_failed(sf, job_id: str, code: str, now: Optional[datetime] = None) -> bool:
    now = now or utcnow()
    with sf() as db:
        job = db.get(Job, job_id)
        if job is None or job.status != JobStatus.RUNNING:
            return False
        _mark_failed(db, job, code, now)
        db.commit()
        return True


def retry_or_fail(sf, job_id: str, code: str, max_attempts: int, now: Optional[datetime] = None) -> str:
    now = now or utcnow()
    with sf() as db:
        job = db.get(Job, job_id)
        if job is None or job.status != JobStatus.RUNNING:
            return "lost"
        if job.attempts < max_attempts:
            _mark_queued(db, job, queued_at=now + timedelta(seconds=RETRY_BACKOFF_SECONDS * job.attempts))
            db.commit()
            return "requeued"
        _mark_failed(db, job, code, now)
        db.commit()
        return "failed"


# ---------------------------------------------------------------- running one job

async def _heartbeat_loop(sf, job_id: str, interval: float, lost: asyncio.Event) -> None:
    while True:
        await asyncio.sleep(interval)
        try:
            alive = await asyncio.to_thread(send_heartbeat, sf, job_id)
        except Exception:
            logger.warning("Heartbeat write failed", extra={"job_id": job_id})
            continue
        if not alive:
            lost.set()  # someone else took the job: stop touching it
            return


async def run_job(job_id: str, *, session_factory, stages: Sequence[Stage], gateway, settings,
                  heartbeat_seconds: float = 15.0) -> str:
    """Runs every stage in order. Returns completed, failed, requeued, lost or skipped."""
    info = await asyncio.to_thread(load_running_job, session_factory, job_id)
    if info is None:
        return "skipped"
    document_id, owner_id = info
    progress = {s.name: "pending" for s in stages}
    await asyncio.to_thread(write_progress, session_factory, job_id, progress)
    ctx = StageContext(job_id, document_id, owner_id, session_factory, gateway,
                       TokenBudget(settings.JOB_TOKEN_BUDGET), settings)
    lost = asyncio.Event()
    beat = asyncio.create_task(_heartbeat_loop(session_factory, job_id, heartbeat_seconds, lost))
    current: Optional[str] = None
    try:
        for stage in stages:
            current = stage.name
            progress[current] = "running"
            await asyncio.to_thread(write_progress, session_factory, job_id, progress)
            await stage.run(ctx)
            if lost.is_set():
                return "lost"
            progress[current] = "completed"
            await asyncio.to_thread(write_progress, session_factory, job_id, progress)
        if lost.is_set():
            return "lost"
        done = await asyncio.to_thread(finish_completed, session_factory, job_id)
        return "completed" if done else "lost"
    except asyncio.CancelledError:
        raise  # shutting down: leave the job RUNNING, stale reclaim picks it up later
    except Exception as exc:
        if lost.is_set():
            return "lost"
        code = getattr(exc, "code", None) or "pipeline_error"
        if current:
            progress[current] = "failed"
            await asyncio.to_thread(write_progress, session_factory, job_id, progress)
        logger.error("Audit job failed", extra={"job_id": job_id, "stage": current, "error_code": code,
                                                "error_type": type(exc).__name__})
        if isinstance(exc, TRANSIENT_ERRORS):
            return await asyncio.to_thread(retry_or_fail, session_factory, job_id, code, settings.JOB_MAX_ATTEMPTS)
        await asyncio.to_thread(finish_failed, session_factory, job_id, code)
        return "failed"
    finally:
        beat.cancel()


# ---------------------------------------------------------------- the worker loop

class AuditWorker:
    def __init__(self, session_factory, stages: Sequence[Stage], gateway_factory: Callable, settings, *,
                 heartbeat_seconds: Optional[float] = None):
        self._sf = session_factory
        self._stages = list(stages)
        self._gateway_factory = gateway_factory
        self._s = settings
        self._heartbeat = heartbeat_seconds or max(1.0, min(15.0, settings.STALE_JOB_SECONDS / 3))

    async def run_once(self) -> Optional[str]:
        await asyncio.to_thread(reclaim_stale_jobs, self._sf, self._s.STALE_JOB_SECONDS, self._s.JOB_MAX_ATTEMPTS)
        job_id = await asyncio.to_thread(claim_next_job, self._sf)
        if job_id is None:
            return None
        return await run_job(job_id, session_factory=self._sf, stages=self._stages,
                             gateway=self._gateway_factory(), settings=self._s, heartbeat_seconds=self._heartbeat)

    async def run_forever(self) -> None:
        while True:
            try:
                result = await self.run_once()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Audit worker loop error")
                result = None
            if result is None:
                await asyncio.sleep(self._s.JOB_POLL_INTERVAL_SECONDS)


def start_worker() -> "asyncio.Task":
    from app.config import settings
    from app.db import SessionLocal
    from app.llm.gateway import get_gateway
    from app.pipeline.stages import default_stages
    worker = AuditWorker(SessionLocal, default_stages(), get_gateway, settings)
    return asyncio.create_task(worker.run_forever(), name="audit-worker")
