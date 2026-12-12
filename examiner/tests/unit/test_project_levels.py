# All four levels can be created; anything else is refused.
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models import Base
from app.services.project_service import RealProjectService

USER = "11111111-1111-1111-1111-111111111111"


@pytest.fixture
def sf():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, expire_on_commit=False)
    engine.dispose()


@pytest.mark.asyncio
async def test_all_four_levels_can_be_created(sf):
    service = RealProjectService(sf)
    for level in ("Diploma", "BSc", "MSc", "PhD"):
        assert (await service.create_project(USER, f"Thesis {level}", level, "Education")).level == level


@pytest.mark.asyncio
async def test_unknown_level_is_refused(sf):
    with pytest.raises(ValueError):
        await RealProjectService(sf).create_project(USER, "Thesis", "Doctor", "Education")
