import asyncio

import pytest
from fastapi.testclient import TestClient

import app.rate_limit as rl
from app.demo.demo_data import _DEMO_STATES
from app.main import app
from app.security import create_session
from app.services.factory import ServiceFactory

# Demo user UUIDs (matching DEMO_USERS in demo_data.py)
ALICE = "11111111-1111-1111-1111-111111111111"
BOB = "22222222-2222-2222-2222-222222222222"

PATHS = [
    "/projects/{p}",
    "/projects/{p}/compare?from_version=1&to_version=2",
    "/documents/{d}/outline",
    "/documents/{d}/report",
]


@pytest.fixture
def ids(monkeypatch):
    monkeypatch.setattr(rl, "rate_limiter", rl.RateLimiter(user_burst=1000, ip_burst=1000))
    _DEMO_STATES.clear()

    async def make():
        projects = ServiceFactory.project_service()
        documents = ServiceFactory.document_service()
        await projects.create_project(BOB, "Bob extra", "MSc", "Business")
        p = await projects.create_project(BOB, "Bob private", "PhD", "Management")
        await documents.create_document(BOB, p.id, "v1.docx")
        d = await documents.create_document(BOB, p.id, "v2.docx")
        return {"p": p.id, "d": d.id}

    yield asyncio.run(make())
    _DEMO_STATES.clear()


def get(user_id, url):
    cookie = f"examiner_session={create_session(user_id)}"
    return TestClient(app).get(url, headers={"Cookie": cookie}, follow_redirects=False)


@pytest.mark.parametrize("path", PATHS)
def test_owner_can_open(ids, path):
    assert get(BOB, path.format(**ids)).status_code == 200


@pytest.mark.parametrize("path", PATHS)
def test_other_user_gets_404(ids, path):
    assert get(ALICE, path.format(**ids)).status_code == 404
