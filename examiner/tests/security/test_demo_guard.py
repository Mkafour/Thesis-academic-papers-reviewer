import pytest

from app.config import settings
from app.services.factory import DemoGuardError, ServiceFactory

AREAS = ["project", "document", "analysis", "report", "compare", "quota", "retention"]


@pytest.fixture(autouse=True)
def fresh_factory(monkeypatch):
    for area in AREAS:
        monkeypatch.setattr(ServiceFactory, f"_{area}_service", None)
    monkeypatch.setattr(ServiceFactory, "_demo_areas", set())


def test_allows_demo_in_development(monkeypatch):
    monkeypatch.setattr(settings, "ENV", "development")
    ServiceFactory.check_demo_guard()


@pytest.mark.parametrize("env", ["staging", "production"])
def test_blocks_demo_outside_development(monkeypatch, env):
    monkeypatch.setattr(settings, "ENV", env)
    with pytest.raises(DemoGuardError):
        ServiceFactory.check_demo_guard()


def test_allows_production_with_real_services(monkeypatch):
    monkeypatch.setattr(settings, "ENV", "production")
    for area in AREAS:
        getattr(ServiceFactory, f"set_{area}_service")(object())
    ServiceFactory.check_demo_guard()
