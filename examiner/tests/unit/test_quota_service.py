# The real audit-run quota: a fresh day resets it, each user is tracked separately.
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.models import Base
from app.services.quota_service import RealQuotaService

ALICE, BOB = "alice", "bob"


@pytest.fixture
def sf():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


@pytest.fixture
def service(sf):
    return RealQuotaService(sf)


@pytest.mark.asyncio
async def test_quota_blocks_once_the_daily_limit_is_consumed(service, monkeypatch):
    monkeypatch.setattr(settings, "DAILY_AUDIT_QUOTA", 2, raising=False)
    assert await service.check_quota(ALICE) is True
    await service.consume_quota(ALICE)
    assert await service.check_quota(ALICE) is True
    await service.consume_quota(ALICE)
    assert await service.check_quota(ALICE) is False


@pytest.mark.asyncio
async def test_quota_is_tracked_per_user(service, monkeypatch):
    monkeypatch.setattr(settings, "DAILY_AUDIT_QUOTA", 1, raising=False)
    await service.consume_quota(ALICE)
    assert await service.check_quota(ALICE) is False
    assert await service.check_quota(BOB) is True  # Bob is unaffected
