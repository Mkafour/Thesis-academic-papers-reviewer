"""
Upload validation for .docx files (B2).

A .docx is a zip of XML parts, so we defend against: wrong file types, macros and embedded
objects, remote content (external links and templates), field codes that run or fetch
(DDE, INCLUDETEXT), zip bombs, zip-slip names and XML entity attacks (XXE, billion laughs).

Nothing is extracted to disk: members are read in memory with hard size caps.
Pure functions plus one streaming saver, with no web or database code.
"""
from __future__ import annotations

import hashlib
import os
import re
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Protocol
from uuid import uuid4
from xml.etree.ElementTree import ParseError

from defusedxml import ElementTree as SafeET
from defusedxml.common import DefusedXmlException

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
HYPERLINK_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink"
ATTACHED_TEMPLATE_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/attachedTemplate"
_LOCAL_TEMPLATE_RE = re.compile(r"^(file:///)?([A-Za-z]:[\\/]|/(Users|Volumes|home)/)|^[^:/\\]+$")


def _is_local_target(target: str) -> bool:
    """Word records the path of the author's own template (Normal.dotm). Remote and network targets stay rejected."""
    return bool(_LOCAL_TEMPLATE_RE.match(target.strip()))
OLE2_MAGIC = bytes.fromhex("D0CF11E0A1B11AE1")  # legacy .doc
ZIP_MAGIC = b"PK\x03\x04"
REQUIRED_PARTS = ("[Content_Types].xml", "word/document.xml")
DANGEROUS_FIELDS = {"DDE", "DDEAUTO", "INCLUDETEXT", "INCLUDEPICTURE", "LINK", "IMPORT"}
RATIO_CHECK_MIN_BYTES = 1024 * 1024
CHUNK = 1024 * 1024
MB = 1024 * 1024


class UploadRejected(Exception):
    """Raised for any upload we refuse. `code` is stable for tests and UI; `message` is user-safe."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class UploadLimits:
    max_upload_bytes: int
    max_extracted_bytes: int
    max_entry_bytes: int = 100 * MB
    max_entries: int = 2000
    max_ratio: int = 100  # uncompressed / compressed, per entry

    @classmethod
    def from_settings(cls) -> "UploadLimits":
        from app.config import settings
        return cls(settings.MAX_UPLOAD_MB * MB, settings.MAX_EXTRACTED_MB * MB)


@dataclass(frozen=True)
class DocxInfo:
    entry_count: int
    uncompressed_bytes: int


@dataclass(frozen=True)
class SavedUpload:
    storage_key: str
    path: Path
    size: int
    sha256: str


class AsyncReader(Protocol):
    async def read(self, size: int = -1) -> bytes: ...


# ---- filename -----------------------------------------------------------

def sanitize_filename(raw: Optional[str]) -> str:
    """Display-only name: no path, no control or bidi characters, bounded length, .docx required."""
    name = (raw or "").replace("\\", "/").split("/")[-1]
    name = re.sub(r"[\s\u00a0]+", " ", name)
    name = "".join(ch for ch in name if ch.isprintable() and ch not in '<>:"|?*').strip().lstrip(".")
    if not name.lower().endswith(".docx"):
        raise UploadRejected("not_docx", "Only .docx files are accepted.")
    stem = name[:-5][:100].strip()
    return (stem or "document") + ".docx"


# ---- archive checks -----------------------------------------------------

def validate_docx(path, limits: Optional[UploadLimits] = None) -> DocxInfo:
    limits = limits or UploadLimits.from_settings()
    path = Path(path)
    size = path.stat().st_size
    if size == 0:
        raise UploadRejected("empty", "The file is empty.")
    if size > limits.max_upload_bytes:
        raise UploadRejected("too_large", f"The file is larger than {limits.max_upload_bytes // MB} MB.")

    with open(path, "rb") as fh:
        head = fh.read(8)
    if head.startswith(OLE2_MAGIC):
        raise UploadRejected("not_docx", "This looks like an old .doc file. Open it in Word and save it as .docx.")
    if not head.startswith(ZIP_MAGIC):
        raise UploadRejected("not_docx", "This is not a .docx file.")

    try:
        with zipfile.ZipFile(path) as zf:
            return _check_archive(zf, limits)
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError):
        raise UploadRejected("not_docx", "The file is damaged or is not a valid .docx.")


def _check_archive(zf: zipfile.ZipFile, limits: UploadLimits) -> DocxInfo:
    infos = zf.infolist()
    if len(infos) > limits.max_entries:
        raise UploadRejected("zip_bomb", "The file contains too many parts.")

    total = 0
    for info in infos:
        _check_name(info.filename)
        if info.flag_bits & 0x1:
            raise UploadRejected("not_docx", "Password-protected files are not supported.")
        if info.file_size > limits.max_entry_bytes:
            raise UploadRejected("zip_bomb", "The file expands to an unsafe size.")
        if (info.file_size > RATIO_CHECK_MIN_BYTES and info.compress_size
                and info.file_size / info.compress_size > limits.max_ratio):
            raise UploadRejected("zip_bomb", "The file expands to an unsafe size.")
        total += info.file_size
        if total > limits.max_extracted_bytes:
            raise UploadRejected("zip_bomb", "The file expands to an unsafe size.")

    names = {i.filename for i in infos}
    if any(part not in names for part in REQUIRED_PARTS):
        raise UploadRejected("not_docx", "This is not a valid Word document.")

    _check_active_parts({n.lower() for n in names})
    _check_xml_parts(zf, infos, limits)
    return DocxInfo(len(infos), total)


def _check_name(name: str) -> None:
    """Zip-slip and odd names. We never extract, but a bad name means a hostile or broken file."""
    if (not name or "\x00" in name or "\\" in name or name.startswith("/")
            or re.match(r"^[A-Za-z]:", name) or ".." in name.split("/")):
        raise UploadRejected("unsafe_archive", "The file contains unsafe paths.")


def _check_active_parts(lowered: set) -> None:
    for n in lowered:
        if n.endswith("vbaproject.bin") or n.endswith("vbadata.xml") or "/vbaproject" in n:
            raise UploadRejected("macro", "Documents with macros are not accepted. Save a copy without macros.")
        if n.startswith(("word/embeddings/", "word/activex/", "word/oleobject")):
            raise UploadRejected("embedded_object", "Documents with embedded objects are not accepted.")


def _read_member(zf: zipfile.ZipFile, info: zipfile.ZipInfo, limits: UploadLimits) -> bytes:
    with zf.open(info) as fh:
        data = fh.read(limits.max_entry_bytes + 1)  # bounded: never trust declared sizes
    if len(data) > limits.max_entry_bytes:
        raise UploadRejected("zip_bomb", "The file expands to an unsafe size.")
    return data


def _parse(data: bytes):
    try:
        return SafeET.fromstring(data, forbid_dtd=True)
    except DefusedXmlException:
        raise UploadRejected("unsafe_xml", "The file contains unsafe XML.")
    except ParseError:
        raise UploadRejected("not_docx", "The file is damaged or is not a valid .docx.")


def _check_xml_parts(zf: zipfile.ZipFile, infos, limits: UploadLimits) -> None:
    for info in infos:
        name = info.filename
        if name == "[Content_Types].xml":
            data = _read_member(zf, info, limits)
            lowered = data.lower()
            if b"macroenabled" in lowered or b"vbaproject" in lowered:
                raise UploadRejected("macro", "Documents with macros are not accepted. Save a copy without macros.")
            _parse(data)
        elif name.endswith(".rels"):
            root = _parse(_read_member(zf, info, limits))
            for rel in root.iter():
                if rel.tag.endswith("Relationship") and rel.get("TargetMode") == "External" \
                        and rel.get("Type") != HYPERLINK_REL:
                    if rel.get("Type") == ATTACHED_TEMPLATE_REL and _is_local_target(rel.get("Target", "")):
                        continue  # we never fetch it, and Word writes this into many real documents
                    raise UploadRejected("external_link", "Documents that load external content are not accepted.")
        elif name == "word/document.xml":
            _check_document_xml(_parse(_read_member(zf, info, limits)))


def _check_document_xml(root) -> None:
    for el in root.iter():
        if el.tag == f"{{{W_NS}}}altChunk":
            raise UploadRejected("active_content", "Documents with embedded foreign content are not accepted.")
        field = None
        if el.tag == f"{{{W_NS}}}instrText":
            field = el.text
        elif el.tag == f"{{{W_NS}}}fldSimple":
            field = el.get(f"{{{W_NS}}}instr")
        if field and field.strip():
            if field.strip().split(None, 1)[0].upper() in DANGEROUS_FIELDS:
                raise UploadRejected("active_content", "Documents with active field codes are not accepted.")


# ---- saving -------------------------------------------------------------

async def save_upload_stream(upload: AsyncReader, storage_dir, max_bytes: int) -> SavedUpload:
    """Stream to a UUID-named file, enforcing the size cap while reading. No partial files remain."""
    storage_dir = Path(storage_dir)
    storage_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    key = str(uuid4())
    final, part = storage_dir / key, storage_dir / f"{key}.part"
    digest, size = hashlib.sha256(), 0
    try:
        with open(part, "xb") as out:
            while True:
                chunk = await upload.read(CHUNK)
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    raise UploadRejected("too_large", f"The file is larger than {max_bytes // MB} MB.")
                digest.update(chunk)
                out.write(chunk)
        if size == 0:
            raise UploadRejected("empty", "The file is empty.")
        os.chmod(part, 0o600)
        os.replace(part, final)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return SavedUpload(key, final, size, digest.hexdigest())


async def accept_upload(upload: AsyncReader, filename: Optional[str], storage_dir=None,
                        limits: Optional[UploadLimits] = None):
    """Sanitise the name, save, validate. Returns (SavedUpload, display_name, DocxInfo).
    Any rejection leaves nothing behind in storage."""
    limits = limits or UploadLimits.from_settings()
    display_name = sanitize_filename(filename)
    if storage_dir is None:
        from app.config import settings
        storage_dir = settings.STORAGE_DIR
    saved = await save_upload_stream(upload, storage_dir, limits.max_upload_bytes)
    try:
        info = validate_docx(saved.path, limits)
    except BaseException:
        saved.path.unlink(missing_ok=True)
        raise
    return saved, display_name, info
