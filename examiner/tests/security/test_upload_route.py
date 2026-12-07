# B2: the upload route enforces size, type, CSRF and ownership, and never keeps rejected files.
import asyncio
import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.security import create_session
from app.services.factory import ServiceFactory

ALICE = "11111111-1111-1111-1111-111111111111"
BOB = "22222222-2222-2222-2222-222222222222"
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
EMPTY_RELS = '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>'


def docx_bytes(extra=None) -> bytes:
    parts = {
        "[Content_Types].xml": '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>',
        "_rels/.rels": EMPTY_RELS,
        "word/document.xml": f'<?xml version="1.0"?><w:document xmlns:w="{W}"><w:body><w:p><w:r><w:t>Hi</w:t></w:r></w:p></w:body></w:document>',
        **(extra or {}),
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in parts.items():
            zf.writestr(name, data)
    return buf.getvalue()


def login(client, user_id):
    session = create_session(user_id)
    client.cookies.clear()
    resp = client.get("/projects", headers={"Cookie": f"examiner_session={session}"})
    token = resp.cookies.get("examiner_csrf")
    assert resp.status_code == 200 and token
    return {"Cookie": f"examiner_session={session}; examiner_csrf={token}"}, token


@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "STORAGE_DIR", str(tmp_path / "store"), raising=False)
    return TestClient(app), tmp_path / "store"


def new_project(user_id):
    return asyncio.run(ServiceFactory.project_service().create_project(user_id, "Upload test", "MSc", "Testing")).id


def post(client, project_id, headers, token, name, content, csrf=True):
    data = {"csrf_token": token} if csrf else {}
    return client.post(f"/projects/{project_id}/upload", data=data, headers=headers,
                       files={"file": (name, content, "application/octet-stream")}, follow_redirects=False)


def stored(store):
    return list(store.iterdir()) if store.exists() else []


def test_valid_upload_is_accepted_and_nothing_kept_in_demo(web):
    client, store = web
    headers, token = login(client, ALICE)
    resp = post(client, new_project(ALICE), headers, token, "thesis.docx", docx_bytes())
    assert resp.status_code == 303
    assert stored(store) == []


def test_macro_document_is_rejected(web):
    client, store = web
    headers, token = login(client, ALICE)
    resp = post(client, new_project(ALICE), headers, token, "m.docx", docx_bytes({"word/vbaProject.bin": b"\0"}))
    assert resp.status_code == 400
    assert stored(store) == []


@pytest.mark.parametrize("name", ["report.pdf", "macro.docm", "notes.txt"])
def test_wrong_extension_is_rejected(web, name):
    client, store = web
    headers, token = login(client, ALICE)
    assert post(client, new_project(ALICE), headers, token, name, docx_bytes()).status_code == 400
    assert stored(store) == []


def test_fake_docx_is_rejected(web):
    client, store = web
    headers, token = login(client, ALICE)
    assert post(client, new_project(ALICE), headers, token, "x.docx", b"not a zip at all").status_code == 400
    assert stored(store) == []


def test_oversize_is_rejected_before_parsing(web, monkeypatch):
    client, store = web
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 1, raising=False)
    headers, token = login(client, ALICE)
    resp = post(client, new_project(ALICE), headers, token, "big.docx", b"\0" * (3 * 1024 * 1024))
    assert resp.status_code == 413
    assert stored(store) == []


def test_missing_csrf_is_rejected(web):
    client, store = web
    headers, token = login(client, ALICE)
    assert post(client, new_project(ALICE), headers, token, "a.docx", docx_bytes(), csrf=False).status_code == 403
    assert stored(store) == []


def test_other_users_project_looks_missing(web):
    client, store = web
    project_id = new_project(ALICE)
    headers, token = login(client, BOB)
    assert post(client, project_id, headers, token, "a.docx", docx_bytes()).status_code == 404
    assert stored(store) == []
