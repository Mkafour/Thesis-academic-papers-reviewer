# Phase UI-1: Pytest fixtures (TestClient, demo services, auth helpers)
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.services.factory import ServiceFactory
from app.demo.demo_services import (
    DemoProjectService, DemoDocumentService, DemoAnalysisService,
    DemoReportService, DemoCompareService, DemoQuotaService, DemoRetentionService
)
from app.demo.demo_data import get_state, DEMO_USERS, _DEMO_STATES


@pytest.fixture(scope="session")
def client() -> TestClient:
    """Test client for the FastAPI app."""
    return TestClient(app)


@pytest.fixture(autouse=True)
def reset_demo_state():
    """Reset demo state before each test."""
    _DEMO_STATES.clear()
    # Reset factory to demo services
    ServiceFactory._project_service = None
    ServiceFactory._document_service = None
    ServiceFactory._analysis_service = None
    ServiceFactory._report_service = None
    ServiceFactory._compare_service = None
    ServiceFactory._quota_service = None
    ServiceFactory._retention_service = None
    ServiceFactory._demo_areas.clear()
    yield
    _DEMO_STATES.clear()


@pytest.fixture
def demo_user_id() -> int:
    """Return a demo user ID."""
    return 1


@pytest.fixture
def auth_headers(client: TestClient, demo_user_id: int) -> dict:
    """Get authentication headers for a demo user."""
    # Simulate login by setting session cookie
    from app.security import create_session
    session = create_session(demo_user_id)
    return {"Cookie": f"examiner_session={session}"}


@pytest.fixture
def csrf_token(client: TestClient, auth_headers: dict) -> str:
    """Get a CSRF token by making a request that sets the cookie."""
    response = client.get("/projects", headers=auth_headers)
    # Extract CSRF token from cookie
    for cookie in response.cookies:
        if cookie.name == "examiner_csrf":
            return cookie.value
    return ""


@pytest.fixture
def demo_project_service() -> DemoProjectService:
    """Get demo project service instance."""
    return ServiceFactory.project_service()


@pytest.fixture
def demo_document_service() -> DemoDocumentService:
    """Get demo document service instance."""
    return ServiceFactory.document_service()


@pytest.fixture
def demo_report_service() -> DemoReportService:
    """Get demo report service instance."""
    return ServiceFactory.report_service()


import pytest as _pytest


@_pytest.fixture(autouse=True)
def _force_demo_services(monkeypatch):
    """Unit and security tests run on demo data, even when the dev .env enables real services."""
    from app.config import settings
    monkeypatch.setattr(settings, "USE_REAL_SERVICES", False, raising=False)


@_pytest.fixture(autouse=True)
def _reset_rate_limiter():
    """The limiter is a process-wide global; without this, tests starve each other with 429s."""
    from app.rate_limit import rate_limiter
    for value in vars(rate_limiter).values():
        if isinstance(value, dict):
            value.clear()
    yield
