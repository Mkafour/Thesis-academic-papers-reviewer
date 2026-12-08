# B2: upload validation. One test per attack; fixtures are built in memory, no real documents.
from __future__ import annotations

import hashlib
import io
import zipfile

import pytest

from app.upload_validation import (
    UploadLimits, UploadRejected, accept_upload, sanitize_filename, save_upload_stream, validate_docx,
)

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
REL_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
HYPERLINK = f"{REL_NS}/hyperlink"
LIMITS = UploadLimits(max_upload_bytes=5 * 1024 * 1024, max_extracted_bytes=200 * 1024 * 1024)

CONTENT_TYPES = ('<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                 '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
EMPTY_RELS = '<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>'


def document(body: str = "<w:p><w:r><w:t>Hello</w:t></w:r></w:p>") -> str:
    return f'<?xml version="1.0"?><w:document xmlns:w="{W}"><w:body>{body}</w:body></w:document>'


def rels(*items) -> str:
    out = ""
    for i, (rel_type, target, external) in enumerate(items):
        mode = ' TargetMode="External"' if external else ""
        out += f'<Relationship Id="r{i}" Type="{rel_type}" Target="{target}"{mode}/>'
    return f'<?xml version="1.0"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{out}</Relationships>'


def build(target, *, content_types=CONTENT_TYPES, doc=None, extra=None, drop=()):
    parts = {"[Content_Types].xml": content_types, "_rels/.rels": EMPTY_RELS,
             "word/document.xml": doc if doc is not None else document(),
             "word/_rels/document.xml.rels": EMPTY_RELS}
    for name in drop:
        parts.pop(name)
    parts.update(extra or {})
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in parts.items():
            zf.writestr(name, data)
    return target


def build_bytes(**kwargs) -> bytes:
    buf = io.BytesIO()
    build(buf, **kwargs)
    return buf.getvalue()


def rejected(path, code, limits=LIMITS):
    with pytest.raises(UploadRejected) as exc:
        validate_docx(path, limits)
    assert exc.value.code == code, exc.value.message


# ---- accepted ------------------------------------------------------------

def test_valid_minimal_docx_passes(tmp_path):
    info = validate_docx(build(tmp_path / "ok.docx"), LIMITS)
    assert info.entry_count == 4


def test_external_hyperlinks_are_allowed(tmp_path):
    """Dissertations cite URLs, so plain external hyperlinks must pass."""
    path = build(tmp_path / "ok.docx", extra={"word/_rels/document.xml.rels": rels((HYPERLINK, "https://example.com", True))})
    validate_docx(path, LIMITS)


def test_safe_field_codes_are_allowed(tmp_path):
    body = '<w:p><w:r><w:instrText> TOC \\o "1-3" </w:instrText></w:r><w:r><w:instrText>HYPERLINK "https://x.org"</w:instrText></w:r></w:p>'
    validate_docx(build(tmp_path / "ok.docx", doc=document(body)), LIMITS)


# ---- wrong type / damaged -----------------------------------------------

def test_empty_file(tmp_path):
    p = tmp_path / "a.docx"; p.write_bytes(b"")
    rejected(p, "empty")


def test_too_large(tmp_path):
    rejected(build(tmp_path / "a.docx"), "too_large", UploadLimits(max_upload_bytes=100, max_extracted_bytes=10**9))


def test_plain_text_renamed_to_docx(tmp_path):
    p = tmp_path / "a.docx"; p.write_bytes(b"hello world, definitely not a zip")
    rejected(p, "not_docx")


def test_legacy_doc_gets_a_helpful_message(tmp_path):
    p = tmp_path / "a.docx"; p.write_bytes(bytes.fromhex("D0CF11E0A1B11AE1") + b"\0" * 200)
    with pytest.raises(UploadRejected) as exc:
        validate_docx(p, LIMITS)
    assert exc.value.code == "not_docx" and ".doc" in exc.value.message


def test_truncated_zip(tmp_path):
    p = build(tmp_path / "a.docx")
    p.write_bytes(p.read_bytes()[: p.stat().st_size // 2])
    rejected(p, "not_docx")


def test_zip_without_word_document(tmp_path):
    rejected(build(tmp_path / "a.docx", drop=("word/document.xml",)), "not_docx")


# ---- active content ------------------------------------------------------

def test_macro_project_is_rejected(tmp_path):
    rejected(build(tmp_path / "a.docx", extra={"word/vbaProject.bin": b"\x00\x01"}), "macro")


def test_macro_enabled_content_type_is_rejected(tmp_path):
    ct = CONTENT_TYPES.replace("document.main+xml", "document.macroEnabled.main+xml")
    rejected(build(tmp_path / "a.docx", content_types=ct), "macro")


def test_embedded_ole_object_is_rejected(tmp_path):
    rejected(build(tmp_path / "a.docx", extra={"word/embeddings/oleObject1.bin": b"x"}), "embedded_object")


@pytest.mark.parametrize("rel_type", ["attachedTemplate", "image", "oleObject", "frame"])
def test_external_non_hyperlink_relationships_are_rejected(tmp_path, rel_type):
    r = rels((f"{REL_NS}/{rel_type}", "https://evil.example/x", True))
    rejected(build(tmp_path / "a.docx", extra={"word/_rels/document.xml.rels": r}), "external_link")


def test_alt_chunk_is_rejected(tmp_path):
    rejected(build(tmp_path / "a.docx", doc=document("<w:altChunk/>")), "active_content")


@pytest.mark.parametrize("field", ['DDEAUTO c:\\\\windows\\\\system32\\\\cmd.exe "/k calc.exe"', "dde cmd", "INCLUDETEXT \\\\\\\\host\\\\share\\\\x.docx", "LINK Excel.Sheet.12 x"])
def test_dangerous_field_codes_are_rejected(tmp_path, field):
    body = f"<w:p><w:r><w:instrText> {field} </w:instrText></w:r></w:p>"
    rejected(build(tmp_path / "a.docx", doc=document(body)), "active_content")


def test_dangerous_simple_field_is_rejected(tmp_path):
    body = f'<w:p><w:fldSimple w:instr="DDEAUTO cmd"/></w:p>'
    rejected(build(tmp_path / "a.docx", doc=document(body)), "active_content")


# ---- archive abuse -------------------------------------------------------

def test_zip_slip_name_is_rejected(tmp_path):
    rejected(build(tmp_path / "a.docx", extra={"../evil.xml": "x"}), "unsafe_archive")


def test_absolute_path_name_is_rejected(tmp_path):
    rejected(build(tmp_path / "a.docx", extra={"/etc/evil.xml": "x"}), "unsafe_archive")


def test_high_compression_ratio_is_a_zip_bomb(tmp_path):
    rejected(build(tmp_path / "a.docx", extra={"word/media/bomb.bin": b"\0" * (30 * 1024 * 1024)}), "zip_bomb")


def test_total_uncompressed_cap(tmp_path):
    small_cap = UploadLimits(max_upload_bytes=5 * 1024 * 1024, max_extracted_bytes=1024 * 1024)
    rejected(build(tmp_path / "a.docx", extra={"word/media/big.bin": b"\0" * (2 * 1024 * 1024)}), "zip_bomb", small_cap)


def test_too_many_entries(tmp_path):
    extra = {f"word/media/{i}.bin": b"x" for i in range(30)}
    rejected(build(tmp_path / "a.docx", extra=extra), "zip_bomb",
             UploadLimits(5 * 1024 * 1024, 200 * 1024 * 1024, max_entries=20))


# ---- XML attacks ---------------------------------------------------------

def test_xxe_entity_is_rejected(tmp_path):
    xxe = (f'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
           f'<w:document xmlns:w="{W}"><w:body><w:p><w:r><w:t>&x;</w:t></w:r></w:p></w:body></w:document>')
    rejected(build(tmp_path / "a.docx", doc=xxe), "unsafe_xml")


def test_billion_laughs_is_rejected(tmp_path):
    bomb = (f'<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "lol"><!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">'
            f'<!ENTITY c "&b;&b;&b;&b;&b;&b;&b;&b;&b;&b;">]>'
            f'<w:document xmlns:w="{W}"><w:body><w:p><w:r><w:t>&c;</w:t></w:r></w:p></w:body></w:document>')
    rejected(build(tmp_path / "a.docx", doc=bomb), "unsafe_xml")


def test_malformed_xml_is_rejected(tmp_path):
    rejected(build(tmp_path / "a.docx", doc="<w:document><unclosed>"), "not_docx")


# ---- filenames -----------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("thesis.docx", "thesis.docx"),
    ("../../etc/passwd.docx", "passwd.docx"),
    ("C:\\Users\\me\\My   Thesis.DOCX", "My Thesis.docx"),
    ("evil\u202egnp.docx", "evilgnp.docx"),
    ("tab\tand\nnewline.docx", "tab and newline.docx"),
])
def test_sanitize_filename(raw, expected):
    assert sanitize_filename(raw) == expected


def test_sanitize_filename_strips_markup_and_limits_length():
    clean = sanitize_filename("<script>alert(1)</script>x.docx")
    assert "<" not in clean and ">" not in clean and clean.endswith(".docx")
    assert len(sanitize_filename("a" * 300 + ".docx")) <= 105


@pytest.mark.parametrize("raw", ["report.pdf", "macro.docm", "", None, ".docx"])
def test_sanitize_rejects_non_docx(raw):
    with pytest.raises(UploadRejected) as exc:
        sanitize_filename(raw)
    assert exc.value.code == "not_docx"


# ---- saving --------------------------------------------------------------

class FakeUpload:
    def __init__(self, data: bytes):
        self._buf = io.BytesIO(data)

    async def read(self, size: int = -1) -> bytes:
        return self._buf.read(size)


@pytest.mark.asyncio
async def test_save_streams_hashes_and_leaves_no_partial(tmp_path):
    data = b"x" * 3_000_000
    saved = await save_upload_stream(FakeUpload(data), tmp_path / "store", 5 * 1024 * 1024)
    assert saved.size == len(data)
    assert saved.sha256 == hashlib.sha256(data).hexdigest()
    assert saved.path.read_bytes() == data
    assert [p.name for p in (tmp_path / "store").iterdir()] == [saved.storage_key]
    assert oct(saved.path.stat().st_mode & 0o777) == "0o600"


@pytest.mark.asyncio
async def test_oversize_upload_is_cut_off_and_cleaned_up(tmp_path):
    with pytest.raises(UploadRejected) as exc:
        await save_upload_stream(FakeUpload(b"x" * 3_000_000), tmp_path / "store", 1_000_000)
    assert exc.value.code == "too_large"
    assert list((tmp_path / "store").iterdir()) == []


@pytest.mark.asyncio
async def test_empty_upload_leaves_nothing(tmp_path):
    with pytest.raises(UploadRejected) as exc:
        await save_upload_stream(FakeUpload(b""), tmp_path / "store", 1_000_000)
    assert exc.value.code == "empty"
    assert list((tmp_path / "store").iterdir()) == []


@pytest.mark.asyncio
async def test_accept_valid_upload(tmp_path):
    saved, name, info = await accept_upload(FakeUpload(build_bytes()), "My Thesis.docx", tmp_path / "store", LIMITS)
    assert name == "My Thesis.docx" and info.entry_count == 4
    assert saved.path.exists() and saved.path.name == saved.storage_key


@pytest.mark.asyncio
async def test_rejected_upload_is_deleted_from_storage(tmp_path):
    bad = build_bytes(extra={"word/vbaProject.bin": b"\x00"})
    with pytest.raises(UploadRejected) as exc:
        await accept_upload(FakeUpload(bad), "macro.docx", tmp_path / "store", LIMITS)
    assert exc.value.code == "macro"
    assert list((tmp_path / "store").iterdir()) == []


# ---- attached templates: local Word paths are normal, remote ones are not ---

@pytest.mark.parametrize("target", [
    "Normal.dotm",
    "file:///C:\\Users\\me\\AppData\\Roaming\\Microsoft\\Templates\\Normal.dotm",
    "C:\\Users\\me\\Normal.dotm",
    "/Users/me/Library/Normal.dotm",
])
def test_local_attached_template_is_allowed(tmp_path, target):
    r = rels((f"{REL_NS}/attachedTemplate", target, True))
    validate_docx(build(tmp_path / "a.docx", extra={"word/_rels/document.xml.rels": r}), LIMITS)


@pytest.mark.parametrize("target", [
    "https://evil.example/t.dotm", "http://evil.example/t.dotm", "ftp://evil.example/t",
    "\\\\evil\\share\\t.dotm", "file://evil/share/t.dotm", "//evil/share/t.dotm",
])
def test_remote_attached_template_is_rejected(tmp_path, target):
    r = rels((f"{REL_NS}/attachedTemplate", target, True))
    rejected(build(tmp_path / "a.docx", extra={"word/_rels/document.xml.rels": r}), "external_link")
