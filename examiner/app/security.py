# Phase UI-1: Sessions, CSRF, current-user dependency, security headers
from __future__ import annotations

import secrets
import base64
import time
from typing import Optional

from fastapi import Request, Response, HTTPException, Depends
from fastapi.responses import RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware
from itsdangerous import TimestampSigner, BadSignature, SignatureExpired

from app.config import settings


# ──────────────────────────────────────────────────────────────────────
# Signed cookie session (user_id only)
# ──────────────────────────────────────────────────────────────────────
SESSION_COOKIE_NAME = "examiner_session"
SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 14  # 14 days
_signer = TimestampSigner(settings.secret_key)


def create_session(user_id: int) -> str:
    """Sign a session value containing only the user id."""
    return _signer.sign(str(user_id).encode()).decode()


def decode_session(session_value: str) -> Optional[int]:
    """Verify and decode a session value, returning user_id or None."""
    try:
        data = _signer.unsign(session_value.encode(), max_age=SESSION_MAX_AGE_SECONDS)
        return int(data.decode())
    except (BadSignature, SignatureExpired, ValueError):
        return None


def get_current_user_id(request: Request) -> Optional[int]:
    """Extract user_id from session cookie. Returns None if not authenticated."""
    session = request.cookies.get(SESSION_COOKIE_NAME)
    if not session:
        return None
    return decode_session(session)


def require_user(request: Request) -> int:
    """Dependency that requires an authenticated user; raises 401 if missing."""
    user_id = get_current_user_id(request)
    if user_id is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return user_id


def set_session_cookie(response: Response, user_id: int) -> None:
    """Set the signed session cookie on the response."""
    value = create_session(user_id)
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=value,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=not settings.is_development,  # Secure in production
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    """Clear the session cookie (logout)."""
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        secure=not settings.is_development,
        samesite="lax",
    )


# ──────────────────────────────────────────────────────────────────────
# CSRF protection (double-submit cookie pattern)
# ──────────────────────────────────────────────────────────────────────
CSRF_COOKIE_NAME = "examiner_csrf"
CSRF_HEADER_NAME = "X-CSRF-Token"
CSRF_FORM_FIELD = "csrf_token"
_CSRF_SIGNER = TimestampSigner(settings.secret_key + "-csrf")


def generate_csrf_token() -> str:
    """Generate a new CSRF token (random bytes, signed, base64 encoded)."""
    raw = secrets.token_bytes(32)
    signed = _CSRF_SIGNER.sign(raw)
    # Use URL-safe base64 encoding to avoid UTF-8 decode issues
    return base64.urlsafe_b64encode(signed).decode()


def validate_csrf_token(request: Request, form_token: Optional[str] = None) -> bool:
    """
    Validate CSRF token from form field or header against the cookie.
    Returns True if valid, False otherwise.
    """
    cookie_token = request.cookies.get(CSRF_COOKIE_NAME)
    if not cookie_token:
        return False

    # Token can come from form field or header
    submitted = form_token or request.headers.get(CSRF_HEADER_NAME)
    if not submitted:
        return False

    try:
        # Decode both tokens from base64, then verify signatures
        cookie_signed = base64.urlsafe_b64decode(cookie_token.encode())
        submitted_signed = base64.urlsafe_b64decode(submitted.encode())
        
        _CSRF_SIGNER.unsign(cookie_signed, max_age=SESSION_MAX_AGE_SECONDS)
        _CSRF_SIGNER.unsign(submitted_signed, max_age=SESSION_MAX_AGE_SECONDS)
        return secrets.compare_digest(cookie_token, submitted)
    except (BadSignature, SignatureExpired, ValueError):
        return False


def set_csrf_cookie(response: Response) -> str:
    """Generate a new CSRF token, set it as a cookie, and return the token for forms."""
    token = generate_csrf_token()
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=token,
        max_age=SESSION_MAX_AGE_SECONDS,
        httponly=True,  # Not readable by JS; form reads from hidden field
        samesite="lax",
        secure=not settings.is_development,
        path="/",
    )
    return token


def csrf_protect(form_field: str = CSRF_FORM_FIELD):
    """
    FastAPI dependency that validates CSRF on state-changing requests.
    Usage: `csrf_token: str = Depends(csrf_protect())`
    """
    async def _check(request: Request, form_token: str = Depends(lambda: None)) -> None:
        # For form submissions, the token comes from the form field
        # For HTMX/fetch, it comes from the header
        token = form_token or request.headers.get(CSRF_HEADER_NAME)
        if not validate_csrf_token(request, token):
            raise HTTPException(status_code=403, detail="Invalid CSRF token")
    return _check


# ──────────────────────────────────────────────────────────────────────
# Security headers middleware
# ──────────────────────────────────────────────────────────────────────
class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """
    Adds restrictive security headers to every response.
    CSP uses a nonce for inline scripts (only progress.js needs it later).
    """

    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)

        # Generate a nonce for this request (used in base.html for script tags)
        nonce = secrets.token_urlsafe(16)
        request.state.csp_nonce = nonce

        csp = (
            "default-src 'self'; "
            f"script-src 'self' 'nonce-{nonce}'; "
            "style-src 'self'; "
            "img-src 'self' data:; "
            "font-src 'self'; "
            "connect-src 'self'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self'"
        )

        response.headers["Content-Security-Policy"] = csp
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"

        return response


# ──────────────────────────────────────────────────────────────────────
# Demo banner view model (shown when any demo service is active)
# ──────────────────────────────────────────────────────────────────────
class DemoBannerView:
    """Simple view model for the demo banner."""
    def __init__(self, active: bool):
        self.active = active

    def __bool__(self) -> bool:
        return self.active
