"""
Makes the Analyse-button audit quota real (was always-True demo), and lowers the daily upload
quota from 20 to 3 per your request (pairs with the keep-last-2-versions eviction already built).

Idempotent. Run from the `examiner` project root:

    python patch_real_quota.py
    python -m pytest -q
"""
from pathlib import Path

CONFIG = Path("app/config.py")
MODELS = Path("app/models.py")
WIRING = Path("app/services/wiring.py")
QUOTA_SERVICE = Path("app/services/quota_service.py")
TEST = Path("tests/unit/test_quota_service.py")


def replace_once(text: str, old: str, new: str, label: str) -> str:
    if new in text:
        print(f"skip (already applied): {label}")
        return text
    count = text.count(old)
    assert count == 1, f"expected exactly 1 match for {label!r}, found {count}"
    return text.replace(old, new, 1)


# ---------------------------------------------------------------- config.py: lower upload quota

src = CONFIG.read_text()
src = replace_once(
    src,
    'DAILY_UPLOAD_QUOTA: int = Field(default=20, description="Max uploads per user per day")',
    'DAILY_UPLOAD_QUOTA: int = Field(default=3, description="Max uploads per user per day")',
    "config.py: DAILY_UPLOAD_QUOTA 20 -> 3",
)
CONFIG.write_text(src)

# ---------------------------------------------------------------- models.py: AuditEvent

src = MODELS.read_text()
src = replace_once(
    src,
    'class UploadEvent(Base):\n'
    '    """One row per successful document upload. Never deleted, even when the document it\n'
    '    represents is later replaced — this is what the daily upload quota counts, so replacing\n'
    '    or deleting a document can never be used to dodge the limit."""\n'
    '    __tablename__ = "upload_events"\n'
    '\n'
    '    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))\n'
    '    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)\n'
    '    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False, index=True)\n',
    'class UploadEvent(Base):\n'
    '    """One row per successful document upload. Never deleted, even when the document it\n'
    '    represents is later replaced — this is what the daily upload quota counts, so replacing\n'
    '    or deleting a document can never be used to dodge the limit."""\n'
    '    __tablename__ = "upload_events"\n'
    '\n'
    '    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))\n'
    '    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)\n'
    '    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False, index=True)\n'
    '\n'
    '\n'
    'class AuditEvent(Base):\n'
    '    """One row per audit run started (the "Analyse" button). Never deleted - this is what the\n'
    '    daily audit quota counts."""\n'
    '    __tablename__ = "audit_events"\n'
    '\n'
    '    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))\n'
    '    owner_id: Mapped[str] = mapped_column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)\n'
    '    created_at: Mapped[datetime] = mapped_column(DateTime, default=func.now(), nullable=False, index=True)\n',
    "models.py: add AuditEvent next to UploadEvent",
)
MODELS.write_text(src)

# ---------------------------------------------------------------- new real quota service

if QUOTA_SERVICE.exists() and "RealQuotaService" in QUOTA_SERVICE.read_text():
    print("skip (already applied): app/services/quota_service.py")
else:
    QUOTA_SERVICE.write_text(
        '"""Real daily audit-run quota, counted from an append-only log - never deleted, so replacing\n'
        'or evicting a document\'s old versions can never be used to dodge the limit."""\n'
        'from __future__ import annotations\n'
        '\n'
        'from datetime import datetime, timezone\n'
        '\n'
        'from sqlalchemy import func, select\n'
        '\n'
        'from app.config import settings\n'
        'from app.models import AuditEvent\n'
        '\n'
        '\n'
        'class RealQuotaService:\n'
        '    def __init__(self, session_factory):\n'
        '        self._session_factory = session_factory\n'
        '\n'
        '    async def check_quota(self, user_id: str) -> bool:\n'
        '        with self._session_factory() as db:\n'
        '            return self._audits_today(db, user_id) < settings.DAILY_AUDIT_QUOTA\n'
        '\n'
        '    async def consume_quota(self, user_id: str) -> None:\n'
        '        with self._session_factory() as db:\n'
        '            db.add(AuditEvent(owner_id=user_id))\n'
        '            db.commit()\n'
        '\n'
        '    @staticmethod\n'
        '    def _audits_today(db, user_id: str) -> int:\n'
        '        day_start = datetime.now(timezone.utc).replace(tzinfo=None, hour=0, minute=0, second=0, microsecond=0)\n'
        '        return db.scalar(select(func.count()).select_from(AuditEvent).where(\n'
        '            AuditEvent.owner_id == user_id, AuditEvent.created_at >= day_start)) or 0\n'
    )
    print("wrote: app/services/quota_service.py")

# ---------------------------------------------------------------- wire it in

src = WIRING.read_text()
src = replace_once(
    src,
    'from app.services.project_service import RealProjectService\n'
    'from app.services.report_service import RealReportService\n',
    'from app.services.project_service import RealProjectService\n'
    'from app.services.quota_service import RealQuotaService\n'
    'from app.services.report_service import RealReportService\n',
    "wiring.py: import RealQuotaService",
)
src = replace_once(
    src,
    '    ServiceFactory.set_report_service(RealReportService(session_factory))\n',
    '    ServiceFactory.set_report_service(RealReportService(session_factory))\n'
    '    ServiceFactory.set_quota_service(RealQuotaService(session_factory))\n',
    "wiring.py: wire RealQuotaService",
)
WIRING.write_text(src)

# ---------------------------------------------------------------- tests

if TEST.exists() and "test_quota_blocks_once_the_daily_limit_is_consumed" in TEST.read_text():
    print("skip (already applied): tests/unit/test_quota_service.py")
else:
    TEST.write_text(
        '# The real audit-run quota: a fresh day resets it, each user is tracked separately.\n'
        'import pytest\n'
        'from sqlalchemy import create_engine\n'
        'from sqlalchemy.orm import sessionmaker\n'
        'from sqlalchemy.pool import StaticPool\n'
        '\n'
        'from app.config import settings\n'
        'from app.models import Base\n'
        'from app.services.quota_service import RealQuotaService\n'
        '\n'
        'ALICE, BOB = "alice", "bob"\n'
        '\n'
        '\n'
        '@pytest.fixture\n'
        'def sf():\n'
        '    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)\n'
        '    Base.metadata.create_all(engine)\n'
        '    yield sessionmaker(bind=engine, expire_on_commit=False)\n'
        '    engine.dispose()\n'
        '\n'
        '\n'
        '@pytest.fixture\n'
        'def service(sf):\n'
        '    return RealQuotaService(sf)\n'
        '\n'
        '\n'
        '@pytest.mark.asyncio\n'
        'async def test_quota_blocks_once_the_daily_limit_is_consumed(service, monkeypatch):\n'
        '    monkeypatch.setattr(settings, "DAILY_AUDIT_QUOTA", 2, raising=False)\n'
        '    assert await service.check_quota(ALICE) is True\n'
        '    await service.consume_quota(ALICE)\n'
        '    assert await service.check_quota(ALICE) is True\n'
        '    await service.consume_quota(ALICE)\n'
        '    assert await service.check_quota(ALICE) is False\n'
        '\n'
        '\n'
        '@pytest.mark.asyncio\n'
        'async def test_quota_is_tracked_per_user(service, monkeypatch):\n'
        '    monkeypatch.setattr(settings, "DAILY_AUDIT_QUOTA", 1, raising=False)\n'
        '    await service.consume_quota(ALICE)\n'
        '    assert await service.check_quota(ALICE) is False\n'
        '    assert await service.check_quota(BOB) is True  # Bob is unaffected\n'
    )
    print("wrote: tests/unit/test_quota_service.py")

print("done.")
