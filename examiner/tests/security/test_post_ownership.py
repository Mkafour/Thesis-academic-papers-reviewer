import pytest
from fastapi.testclient import TestClient

import app.rate_limit as rl
from app.demo.demo_data import _DEMO_STATES, get_state
from app.main import app
from app.security import create_session

ALICE = "11111111-1111-1111-1111-111111111111"
BOB = "22222222-2222-2222-2222-222222222222"


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(rl, "rate_limiter", rl.RateLimiter(user_burst=1000, ip_burst=1000))
    _DEMO_STATES.clear()
    yield
    _DEMO_STATES.clear()


@pytest.mark.parametrize("path", [
    "/projects/999/upload",
    "/projects/999/delete",
    "/documents/999/outline",
    "/documents/999/analyze",
    "/findings/999/action",
])
def test_alice_cannot_change_bobs_items(path):
    # Give Bob items with ID 999, which Alice does not have
    bob = get_state(BOB)
    p0 = next(iter(bob.projects.values()))
    d0 = next(iter(bob.documents.values()))
    f0 = next(iter(bob.findings.values()))[0]
    bob.projects["999"] = p0.model_copy(update={"id": "999"})
    bob.documents["999"] = d0.model_copy(update={"id": "999", "project_id": "999"})
    bob.findings["999"] = [f0.model_copy(update={"id": "999", "document_id": "999"})]

    client = TestClient(app, follow_redirects=False)
    session = f"examiner_session={create_session(ALICE)}"
    page = client.get("/projects", headers={"Cookie": session})
    token = page.cookies["examiner_csrf"].strip('"')
    client.cookies.clear()

    resp = client.post(
        path,
        data={"csrf_token": token, "status": "acknowledged"},
        files={"file": ("a.docx", b"x")},
        headers={"Cookie": f'{session}; examiner_csrf="{token}"'},
    )
    assert resp.status_code == 404
