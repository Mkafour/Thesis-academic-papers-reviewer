"""
One-time messages carried across a redirect in a short-lived, signed, HttpOnly cookie.

Used for upload rejections, so the pop-up cannot be triggered from a URL: only the server,
right after a real rejection, can set the cookie, and the page that reads it clears it.
The cookie holds a project id and a code from a fixed list. Never user text or file content.
"""
from __future__ import annotations

from typing import Optional

from fastapi import Request
from itsdangerous import BadSignature, TimestampSigner
from starlette.responses import Response

from app.config import settings

FLASH_COOKIE = "examiner_flash"
FLASH_PATH = "/projects"
MAX_AGE_SECONDS = 120
ALLOWED_CODES = frozenset({
    "no_file", "empty", "too_large", "not_docx", "macro", "embedded_object", "external_link",
    "active_content", "unsafe_archive", "zip_bomb", "unsafe_xml", "quota", "other",
})


def _signer() -> TimestampSigner:
    return TimestampSigner(settings.SECRET_KEY, salt="examiner.flash.v1")


def _secure() -> bool:
    return settings.ENV != "development"


def encode_flash(project_id: str, code: str) -> str:
    if code not in ALLOWED_CODES:
        code = "other"
    return _signer().sign(f"{project_id}:{code}").decode()


def decode_flash(raw: Optional[str], project_id: str, max_age: int = MAX_AGE_SECONDS) -> Optional[str]:
    """The code, only if the cookie is genuine, fresh, for this project and on the fixed list."""
    if not raw:
        return None
    try:
        value = _signer().unsign(raw, max_age=max_age).decode()
    except (BadSignature, UnicodeDecodeError):
        return None
    pid, _, code = value.rpartition(":")
    return code if pid == project_id and code in ALLOWED_CODES else None


def set_flash(response: Response, project_id: str, code: str) -> None:
    response.set_cookie(FLASH_COOKIE, encode_flash(project_id, code), max_age=MAX_AGE_SECONDS,
                        httponly=True, samesite="lax", secure=_secure(), path=FLASH_PATH)


def read_flash(request: Request, project_id: str) -> Optional[str]:
    return decode_flash(request.cookies.get(FLASH_COOKIE), project_id)


def clear_flash(response: Response) -> None:
    response.delete_cookie(FLASH_COOKIE, path=FLASH_PATH, httponly=True, samesite="lax", secure=_secure())
