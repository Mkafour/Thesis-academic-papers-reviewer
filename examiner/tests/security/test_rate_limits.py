from fastapi.testclient import TestClient

import app.rate_limit as rl
from app.main import app


def test_limit_returns_429_even_with_spoofed_ip(monkeypatch):
    monkeypatch.setattr(rl, "rate_limiter", rl.RateLimiter(ip_rate=1, ip_burst=1))
    client = TestClient(app)
    assert client.get("/").status_code == 200
    resp = client.get("/", headers={"X-Forwarded-For": "1.2.3.4"})
    assert resp.status_code == 429
    assert resp.headers["retry-after"] == "60"
    assert "content-security-policy" in resp.headers
