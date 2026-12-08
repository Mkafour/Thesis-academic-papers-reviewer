# B2: the upload route enforces size, type, CSRF and ownership, never keeps rejected files, and
# explains every rejection once, through a signed one-time cookie (never through the URL).
import asyncio
import io
import zipfile

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.flash import ALLOWED_CODES, FLASH_COOKIE, decode_flash, encode_flash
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


def rejected_with(resp, project_id, code):
    assert resp.status_code == 303 and resp.headers["location"] == f"/projects/{project_id}"  # no code in the URL
    assert decode_flash(resp.cookies.get(FLASH_COOKIE), project_id) == code


def view(client, headers, project_id, flash=None, query=""):
    cookie = headers["Cookie"] + (f"; {FLASH_COOKIE}={flash}" if flash else "")
    return client.get(f"/projects/{project_id}{query}", headers={"Cookie": cookie})


# ---- acceptance and rejection -------------------------------------------------

def test_valid_upload_is_accepted_and_nothing_kept_in_demo(web):
    client, store = web
    headers, token = login(client, ALICE)
    pid = new_project(ALICE)
    resp = post(client, pid, headers, token, "thesis.docx", docx_bytes())
    assert resp.status_code == 303 and resp.headers["location"] == f"/projects/{pid}"
    assert FLASH_COOKIE not in resp.cookies
    assert stored(store) == []


def test_macro_document_is_rejected_with_its_code(web):
    client, store = web
    headers, token = login(client, ALICE)
    pid = new_project(ALICE)
    rejected_with(post(client, pid, headers, token, "m.docx", docx_bytes({"word/vbaProject.bin": b"\0"})), pid, "macro")
    assert stored(store) == []


@pytest.mark.parametrize("name", ["report.pdf", "macro.docm", "notes.txt"])
def test_wrong_extension_is_rejected(web, name):
    client, store = web
    headers, token = login(client, ALICE)
    pid = new_project(ALICE)
    rejected_with(post(client, pid, headers, token, name, docx_bytes()), pid, "not_docx")
    assert stored(store) == []


def test_fake_docx_is_rejected(web):
    client, store = web
    headers, token = login(client, ALICE)
    pid = new_project(ALICE)
    rejected_with(post(client, pid, headers, token, "x.docx", b"not a zip at all"), pid, "not_docx")
    assert stored(store) == []


def test_oversize_is_rejected_before_parsing(web, monkeypatch):
    client, store = web
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 1, raising=False)
    headers, token = login(client, ALICE)
    pid = new_project(ALICE)
    rejected_with(post(client, pid, headers, token, "big.docx", b"\0" * (3 * 1024 * 1024)), pid, "too_large")
    assert stored(store) == []


def test_no_file_chosen(web):
    client, _ = web
    headers, token = login(client, ALICE)
    pid = new_project(ALICE)
    resp = client.post(f"/projects/{pid}/upload", data={"csrf_token": token}, headers=headers, follow_redirects=False)
    rejected_with(resp, pid, "no_file")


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


# ---- the pop-up: once, signed, bound to the project, never from the URL ----------

def test_popup_shows_once_with_the_walkthrough_then_the_cookie_is_cleared(web):
    client, _ = web
    headers, token = login(client, ALICE)
    pid = new_project(ALICE)
    raw = post(client, pid, headers, token, "report.pdf", docx_bytes()).cookies.get(FLASH_COOKIE)

    first = view(client, headers, pid, flash=raw)
    assert '<dialog open id="upload-help-dialog"' in first.text
    assert "Google Docs" in first.text and "Only have a PDF?" in first.text
    assert 'method="dialog"' in first.text  # closes without JavaScript
    cleared = " ".join(first.headers.get_list("set-cookie")).lower()
    assert f"{FLASH_COOKIE}=" in cleared and "max-age=0" in cleared

    assert "upload-help-dialog" not in view(client, headers, pid).text  # a refresh shows nothing


def test_flash_cookie_is_hardened(web):
    client, _ = web
    headers, token = login(client, ALICE)
    resp = post(client, new_project(ALICE), headers, token, "report.pdf", docx_bytes())
    header = " ".join(resp.headers.get_list("set-cookie")).lower()
    assert FLASH_COOKIE in header
    for attribute in ("httponly", "samesite=lax", "path=/projects", "max-age=120"):
        assert attribute in header


def test_crafted_url_cannot_trigger_the_popup(web):
    client, _ = web
    headers, _token = login(client, ALICE)
    pid = new_project(ALICE)
    for query in ("?upload_error=not_docx", "?upload_error=ZZZUNKNOWN", "?flash=macro"):
        page = view(client, headers, pid, query=query).text
        assert "upload-help-dialog" not in page and "ZZZUNKNOWN" not in page


def test_flash_for_another_project_is_ignored(web):
    client, _ = web
    headers, _token = login(client, ALICE)
    pid_a, pid_b = new_project(ALICE), new_project(ALICE)
    assert "upload-help-dialog" not in view(client, headers, pid_b, flash=encode_flash(pid_a, "macro")).text


def test_tampered_flash_is_ignored(web):
    client, _ = web
    headers, _token = login(client, ALICE)
    pid = new_project(ALICE)
    raw = encode_flash(pid, "macro")
    for bad in (raw + "x", raw[:-4], "garbage", raw.replace(":", "|", 1)):
        assert "upload-help-dialog" not in view(client, headers, pid, flash=bad).text


@pytest.mark.parametrize("code", sorted(ALLOWED_CODES))
def test_every_code_shows_a_message_and_steps(web, code):
    client, _ = web
    headers, _token = login(client, ALICE)
    pid = new_project(ALICE)
    page = view(client, headers, pid, flash=encode_flash(pid, code)).text
    assert "upload-help-dialog" in page and "How to fix it" in page


def test_unknown_codes_fall_back_to_the_generic_message():
    assert decode_flash(encode_flash("p1", "made-up"), "p1") == "other"


def test_flash_decoding_rules():
    raw = encode_flash("p1", "macro")
    assert decode_flash(raw, "p1") == "macro"
    assert decode_flash(raw, "p2") is None              # wrong project
    assert decode_flash(raw, "p1", max_age=-1) is None  # expired
    assert decode_flash(None, "p1") is None and decode_flash("", "p1") is None


def test_popup_uses_the_stylesheet_class_not_inline_styles(web):
    client, _ = web
    headers, _token = login(client, ALICE)
    pid = new_project(ALICE)
    page = view(client, headers, pid, flash=encode_flash(pid, "macro")).text
    start = page.index('<dialog open id="upload-help-dialog"')
    tag = page[start: page.index(">", start)]
    assert 'class="upload-dialog"' in tag and "style=" not in tag
