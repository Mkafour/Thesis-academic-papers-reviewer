# Phase UI-5: Per-user and per-IP rate limiting enforced
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.security import create_session
from app.demo.demo_data import _DEMO_STATES
from app.services.factory import ServiceFactory


@pytest.fixture(scope="session")
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture(autouse=True)
def reset_demo_state():
    _DEMO_STATES.clear()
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


def _login_headers(user_id: int = 1) -> dict:
    """Create headers with session and CSRF for a user."""
    session = create_session(user_id)
    # We need to get a CSRF cookie first by making a request
    from fastapi.testclient import TestClient
    temp_client = TestClient(app)
    resp = temp_client.get("/projects", headers={"Cookie": f"examiner_session={session}"})
    csrf = None
    for cookie in resp.cookies:
        if cookie.name == "examiner_csrf":
            csrf = cookie.value
            break
    return {"Cookie": f"examiner_session={session}; examiner_csrf={csrf}"}


def test_rate_limit_per_user(client: TestClient):
    """Per-user rate limit: 60 requests/minute, burst 10."""
    headers = _login_headers(1)
    
    # Make requests up to burst limit (10)
    for i in range(10):
        resp = client.get("/projects", headers=headers)
        assert resp.status_code == 200, f"Request {i+1} should succeed"
    
    # Next request should be rate limited (429)
    resp = client.get("/projects", headers=headers)
    assert resp.status_code == 429, "Request 11 should be rate limited"
    assert "Too many requests" in resp.json().get("error", "")


def test_rate_limit_per_ip(client: TestClient):
    """Per-IP rate limit: 120 requests/minute, burst 20."""
    # No session, just IP-based
    for i in range(20):
        resp = client.get("/health")
        assert resp.status_code == 200, f"Request {i+1} should succeed"
    
    # Next request should be rate limited
    resp = client.get("/health")
    assert resp.status_code == 429, "Request 21 should be rate limited"


def test_rate_limit_separate_users(client: TestClient):
    """Rate limits are separate per user."""
    headers1 = _login_headers(1)
    headers2 = _login_headers(2)
    
    # Exhaust user 1's limit
    for _ in range(10):
        client.get("/projects", headers=headers1)
    resp = client.get("/projects", headers=headers1)
    assert resp.status_code == 429
    
    # User 2 should still have their limit
    for _ in range(10):
        resp = client.get("/projects", headers=headers2)
        assert resp.status_code == 200
    
    resp = client.get("/projects", headers=headers2)
    assert resp.status_code == 429


def test_rate_limit_skips_static_and_health(client: TestClient):
    """Static files and health endpoint are not rate limited."""
    # Health endpoint
    for _ in range(150):
        resp = client.get("/health")
        assert resp.status_code == 200
    
    # Static files (if they exist)
    resp = client.get("/static/style.css")
    # May be 404 if file doesn't exist, but should not be 429
    assert resp.status_code != 429
