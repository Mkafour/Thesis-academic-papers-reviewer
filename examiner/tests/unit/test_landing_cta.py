# The landing page call to action must follow the session, like the header does
from fastapi.testclient import TestClient

from app.main import app
from app.security import create_session

ALICE = "11111111-1111-1111-1111-111111111111"


def test_landing_cta_follows_session():
    client = TestClient(app)
    anonymous = client.get("/")
    assert "Sign in to start" in anonymous.text
    assert "Go to your projects" not in anonymous.text

    client.cookies.set("examiner_session", create_session(ALICE))
    signed_in = client.get("/")
    assert "Go to your projects" in signed_in.text
    assert "Sign in to start" not in signed_in.text
