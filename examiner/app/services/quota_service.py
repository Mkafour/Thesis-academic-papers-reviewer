"""Real daily audit-run quota, counted from an append-only log - never deleted, so replacing
or evicting a document's old versions can never be used to dodge the limit."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select

from app.config import settings
from app.models import AuditEvent


class RealQuotaService:
    def __init__(self, session_factory):
        self._session_factory = session_factory

    async def check_quota(self, user_id: str) -> bool:
        with self._session_factory() as db:
            return self._audits_today(db, user_id) < settings.DAILY_AUDIT_QUOTA

    async def consume_quota(self, user_id: str) -> None:
        with self._session_factory() as db:
            db.add(AuditEvent(owner_id=user_id))
            db.commit()

    @staticmethod
    def _audits_today(db, user_id: str) -> int:
        day_start = datetime.now(timezone.utc).replace(tzinfo=None, hour=0, minute=0, second=0, microsecond=0)
        return db.scalar(select(func.count()).select_from(AuditEvent).where(
            AuditEvent.owner_id == user_id, AuditEvent.created_at >= day_start)) or 0
