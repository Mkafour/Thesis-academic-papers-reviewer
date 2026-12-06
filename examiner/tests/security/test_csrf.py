"""CSRF: every POST needs a valid token that matches the cookie and session."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.demo.demo_data import _DEMO_STATES
from app.main import app
from app.rate_limit import RateLimitMiddleware
from app.security import create_session

PROJECT = {"title": "Test", "level": "MSc", "discipline": "Business", "status": "acknowledged", "action": "acknowledge", "note": "test"}
PATHS = [
    "/projects",
    "/projects/999/delete",
    "/projects/999/upload",
    "/documents/999/outline",
    "/documents/999/analyze",
    "/findings/999/action",
    "/logout",
]


@pytest.fixture
def client(monkeypatch):
    async def no_limit(self, request, call_next):
        return await call_next(request)

    monkeypatch.setattr(RateLimitMiddleware, "dispatch", no_limit)
    monkeypatch.setattr(app, "middleware_stack", None)
    _DEMO_STATES.clear()
    with TestClient(app, follow_redirects=False) as c:
        yield c
    _DEMO_STATES.clear()


def login(client, user_id="11111111-1111-1111-1111-111111111111"):
    """Return a session cookie value and its CSRF token."""
    session = create_session(user_id)
    client.cookies.clear()
    resp = client.get("/projects", headers={"Cookie": f"examiner_session={session}"})
    token = resp.cookies.get("examiner_csrf", "").strip('"')
    assert resp.status_code == 200 and token
    return session, token


def cookies(session, token):
    return {"Cookie": f"examiner_session={session}; examiner_csrf={token}"}


def test_valid_token_is_accepted(client):
    session, token = login(client)
    resp = client.post(
        "/projects",
        data={**PROJECT, "csrf_token": token},
        headers=cookies(session, token),
    )
    assert resp.status_code == 303


def test_logout_works_first_time(client):
    session, token = login(client)
    resp = client.post(
        "/logout",
        data={"csrf_token": token},
        headers=cookies(session, token),
    )
    assert resp.status_code in (302, 303)


@pytest.mark.parametrize("path", PATHS)
@pytest.mark.parametrize("form_token", [None, "forged"])
def test_bad_form_token_is_rejected(client, path, form_token):
    session, token = login(client)
    data = dict(PROJECT) if form_token is None else {**PROJECT, "csrf_token": form_token}
    resp = client.post(path, data=data, headers=cookies(session, token))
    assert resp.status_code == 403


def test_missing_cookie_is_rejected(client):
    session, token = login(client)
    resp = client.post(
        "/projects",
        data={**PROJECT, "csrf_token": token},
        headers={"Cookie": f"examiner_session={session}"},
    )
    assert resp.status_code == 403


def test_token_is_bound_to_session(client):
    _, token1 = login(client, user_id="11111111-1111-1111-1111-111111111111")
    session2, _ = login(client, user_id="22222222-2222-2222-2222-222222222222")
    resp = client.post(
        "/projects",
        data={**PROJECT, "csrf_token": token1},
        headers=cookies(session2, token1),
    )
    assert resp.status_code == 403


def test_form_contains_matching_token(client):
    session, token = login(client)
    resp = client.get("/projects", headers=cookies(session, token))
    assert resp.status_code == 200
    assert 'name="csrf_token"' in resp.text
    assert f'value="{token}"' in resp.text

def test_dev_login_requires_token(client):
    resp = client.post("/dev-login", data={"user_id": "11111111-1111-1111-1111-111111111111"})
    assert resp.status_code == 403


def test_dev_login_accepts_token(client):
    token = client.get("/login").cookies.get("examiner_csrf", "").strip('"')
    resp = client.post("/dev-login", data={"user_id": "11111111-1111-1111-1111-111111111111", "csrf_token": token})
    assert resp.status_code == 303
