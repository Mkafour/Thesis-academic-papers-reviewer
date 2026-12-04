"""
Job repository for background job queue operations.

Handles job claiming, heartbeat updates, and stale job detection.
"""

from typing import List, Optional
from datetime import datetime, timedelta
from sqlalchemy import select, func, update
from sqlalchemy.orm import Session, selectinload

from app.models import Job, JobStatus, JobType, Document
from app.repositories.base import BaseRepository


class JobRepository(BaseRepository[Job]):
    """Repository for Job model with ownership enforcement."""

    def __init__(self, db: Session, owner_id: str):
        super().__init__(db, Job, owner_id)

    def create_audit_job(self, document_id: str, input_hash: str) -> Job:
        """Create a new audit job for a document."""
        job = Job(
            owner_id=self.owner_id,
            type=JobType.AUDIT,
            document_id=document_id,
            status=JobStatus.QUEUED,
            input_hash=input_hash,
            stage_progress={},
            section_progress_current=0,
            section_progress_total=0,
            llm_call_count=0,
        )
        self.db.add(job)
        self.db.flush()
        return job

    def claim_next_queued_job(self, worker_id: str) -> Optional[Job]:
        """
        Atomically claim the next queued job.

        Uses a single UPDATE with WHERE status='queued' to prevent race conditions.
        Returns the claimed job or None if no jobs available.
        """
        # Find the oldest queued job
        stmt = select(Job).where(
            Job.type == JobType.AUDIT,
            Job.status == JobStatus.QUEUED
        ).order_by(Job.queued_at.asc()).limit(1)

        job = self.db.execute(stmt).scalar_one_or_none()
        if not job:
            return None

        # Atomically claim it
        stmt = (
            update(Job)
            .where(Job.id == job.id, Job.status == JobStatus.QUEUED)
            .values(
                status=JobStatus.RUNNING,
                started_at=datetime.utcnow(),
                heartbeat_at=datetime.utcnow(),
                locked_at=datetime.utcnow(),
                attempts=Job.attempts + 1
            )
            .returning(Job)
        )
        result = self.db.execute(stmt)
        claimed = result.scalar_one_or_none()

        if claimed:
            self.db.flush()
        return claimed

    def update_heartbeat(self, job: Job) -> Job:
        """Update job heartbeat timestamp."""
        job.heartbeat_at = datetime.utcnow()
        self.db.flush()
        return job

    def update_stage_progress(self, job: Job, stage_name: str, status: str) -> Job:
        """Update progress for a specific stage."""
        progress = dict(job.stage_progress or {})
        progress[stage_name] = status
        job.stage_progress = progress
        self.db.flush()
        return job

    def update_section_progress(self, job: Job, current: int, total: int) -> Job:
        """Update section processing progress."""
        job.section_progress_current = current
        job.section_progress_total = total
        self.db.flush()
        return job

    def increment_llm_calls(self, job: Job) -> Job:
        """Increment LLM call counter."""
        job.llm_call_count += 1
        self.db.flush()
        return job

    def complete_job(self, job: Job) -> Job:
        """Mark job as completed."""
        job.status = JobStatus.COMPLETED
        job.completed_at = datetime.utcnow()
        job.heartbeat_at = None
        job.locked_at = None
        self.db.flush()
        return job

    def fail_job(self, job: Job, error_code: str) -> Job:
        """Mark job as failed with error code."""
        job.status = JobStatus.FAILED
        job.error_code = error_code
        job.completed_at = datetime.utcnow()
        job.heartbeat_at = None
        job.locked_at = None
        self.db.flush()
        return job

    def get_stale_jobs(self, stale_seconds: int) -> List[Job]:
        """Get running jobs that haven't sent a heartbeat within stale_seconds."""
        cutoff = datetime.utcnow() - timedelta(seconds=stale_seconds)
        stmt = select(Job).where(
            Job.status == JobStatus.RUNNING,
            Job.heartbeat_at < cutoff
        )
        return list(self.db.execute(stmt).scalars().all())

    def reclaim_stale_job(self, job: Job) -> Job:
        """Reset a stale job to queued for retry."""
        job.status = JobStatus.QUEUED
        job.heartbeat_at = None
        job.locked_at = None
        job.started_at = None
        self.db.flush()
        return job

    def get_by_id_unchecked(self, job_id: str) -> Optional[Job]:
        """Get job by ID without ownership check (for worker)."""
        return self.db.get(Job, job_id)

    def get_with_document(self, job_id: str) -> Optional[Job]:
        """Get job with document eagerly loaded."""
        stmt = select(Job).where(Job.id == job_id).options(selectinload(Job.document))
        return self.db.execute(stmt).scalar_one_or_none()
