# Phase UI-5: CSRF token required on all POST, 403 on missing/wrong, double-submit cookie bound to session
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.security import create_session, validate_csrf_token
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


def _login(client: TestClient, user_id: int = 1) -> dict:
    """Helper to log in and return headers with session + CSRF cookies."""
    session = create_session(user_id)
    # First request to get CSRF cookie
    resp = client.get("/projects", headers={"Cookie": f"examiner_session={session}"})
    csrf = None
    for cookie in resp.cookies:
        if cookie.name == "examiner_csrf":
            csrf = cookie.value
            break
    return {"Cookie": f"examiner_session={session}; examiner_csrf={csrf}"}


def test_csrf_required_on_project_create(client: TestClient):
    """POST /projects without CSRF returns 403."""
    headers = _login(client)
    # Remove CSRF cookie
    headers_no_csrf = {"Cookie": "examiner_session=" + headers["Cookie"].split("examiner_session=")[1].split(";")[0]}
    resp = client.post("/projects", data={"title": "Test", "level": "MSc", "discipline": "Business"}, headers=headers_no_csrf)
    assert resp.status_code == 403


def test_csrf_required_on_project_delete(client: TestClient):
    """POST /projects/{id}/delete without CSRF returns 403."""
    headers = _login(client)
    # Create a project first
    resp = client.post("/projects", data={"title": "Test", "level": "MSc", "discipline": "Business"}, headers=headers)
    assert resp.status_code == 303
    # Try delete without CSRF
    headers_no_csrf = {"Cookie": "examiner_session=" + headers["Cookie"].split("examiner_session=")[1].split(";")[0]}
    resp = client.post("/projects/1/delete", headers=headers_no_csrf)
    assert resp.status_code == 403


def test_csrf_required_on_upload(client: TestClient):
    """POST /projects/{id}/upload without CSRF returns 403."""
    headers = _login(client)
    # Create project
    resp = client.post("/projects", data={"title": "Test", "level": "MSc", "discipline": "Business"}, headers=headers)
    assert resp.status_code == 303
    # Try upload without CSRF
    headers_no_csrf = {"Cookie": "examiner_session=" + headers["Cookie"].split("examiner_session=")[1].split(";")[0]}
    resp = client.post("/projects/1/upload", files={"file": ("test.docx", b"dummy", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}, headers=headers_no_csrf)
    assert resp.status_code == 403


def test_csrf_required_on_outline_update(client: TestClient):
    """POST /documents/{id}/outline without CSRF returns 403."""
    headers = _login(client)
    # Create project and document
    client.post("/projects", data={"title": "Test", "level": "MSc", "discipline": "Business"}, headers=headers)
    client.post("/projects/1/upload", files={"file": ("test.docx", b"dummy", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}, headers=headers)
    # Try outline update without CSRF
    headers_no_csrf = {"Cookie": "examiner_session=" + headers["Cookie"].split("examiner_session=")[1].split(";")[0]}
    resp = client.post("/documents/1/outline", headers=headers_no_csrf)
    assert resp.status_code == 403


def test_csrf_required_on_analyze(client: TestClient):
    """POST /documents/{id}/analyze without CSRF returns 403."""
    headers = _login(client)
    client.post("/projects", data={"title": "Test", "level": "MSc", "discipline": "Business"}, headers=headers)
    client.post("/projects/1/upload", files={"file": ("test.docx", b"dummy", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}, headers=headers)
    headers_no_csrf = {"Cookie": "examiner_session=" + headers["Cookie"].split("examiner_session=")[1].split(";")[0]}
    resp = client.post("/documents/1/analyze", headers=headers_no_csrf)
    assert resp.status_code == 403


def test_csrf_required_on_finding_action(client: TestClient):
    """POST /findings/{id}/action without CSRF returns 403."""
    headers = _login(client)
    client.post("/projects", data={"title": "Test", "level": "MSc", "discipline": "Business"}, headers=headers)
    client.post("/projects/1/upload", files={"file": ("test.docx", b"dummy", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}, headers=headers)
    client.post("/documents/1/analyze", headers=headers)
    # Wait for job to complete (demo is instant)
    import time; time.sleep(0.5)
    headers_no_csrf = {"Cookie": "examiner_session=" + headers["Cookie"].split("examiner_session=")[1].split(";")[0]}
    resp = client.post("/findings/1/action", data={"status": "acknowledged", "note": ""}, headers=headers_no_csrf)
    assert resp.status_code == 403


def test_csrf_required_on_logout(client: TestClient):
    """POST /logout without CSRF returns 403."""
    headers = _login(client)
    headers_no_csrf = {"Cookie": "examiner_session=" + headers["Cookie"].split("examiner_session=")[1].split(";")[0]}
    resp = client.post("/logout", headers=headers_no_csrf)
    assert resp.status_code == 403


def test_csrf_invalid_token_rejected(client: TestClient):
    """POST with wrong CSRF token returns 403."""
    headers = _login(client)
    # Corrupt the CSRF token
    bad_headers = {"Cookie": "examiner_session=" + headers["Cookie"].split("examiner_session=")[1].split(";")[0] + "; examiner_csrf=invalid_token"}
    resp = client.post("/projects", data={"title": "Test", "level": "MSc", "discipline": "Business"}, headers=bad_headers)
    assert resp.status_code == 403


def test_csrf_token_bound_to_session(client: TestClient):
    """CSRF token from one session cannot be used with another session."""
    # Login as user 1, get their CSRF
    headers1 = _login(client, user_id=1)
    csrf1 = headers1["Cookie"].split("examiner_csrf=")[1]
    
    # Login as user 2, but use user 1's CSRF token
    session2 = create_session(2)
    headers2 = {"Cookie": f"examiner_session={session2}; examiner_csrf={csrf1}"}
    
    resp = client.post("/projects", data={"title": "Test", "level": "MSc", "discipline": "Business"}, headers=headers2)
    assert resp.status_code == 403


def test_csrf_token_returned_in_form(client: TestClient):
    """GET /projects returns a form with CSRF hidden input."""
    headers = _login(client)
    resp = client.get("/projects", headers=headers)
    assert resp.status_code == 200
    assert 'name="csrf_token"' in resp.text
    assert 'value="' in resp.text
