# Phase UI-1: Dev login, logout, (B6: Google OAuth)
from __future__ import annotations

from fastapi import APIRouter, Request, Form, Depends, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.config import settings
from app.security import (
    get_current_user_id, require_user, set_session_cookie, clear_session_cookie,
    set_csrf_cookie, validate_csrf_token, csrf_protect
)
from app.demo.demo_data import DEMO_USERS
from app.services.factory import ServiceFactory
from app.schemas import DemoBannerView

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    """Login page — shows dev picker in development, Google button in production (B6)."""
    if not settings.is_development:
        # In production (B6), this will show Google OAuth button
        # For now, return 404 since dev login is only for development
        raise HTTPException(status_code=404, detail="Not found")

    demo_banner = DemoBannerView(active=False)  # auth pages touch no analysed data
    request.state.demo_banner = demo_banner
    # Generate CSRF token for the login form
    response = templates.TemplateResponse(
        "login.html",
        {
            "request": request,
            "demo_banner": demo_banner,
        },
    )
    return response


@router.post("/dev-login")
async def dev_login(request: Request, user_id: str = Form(...), csrf_token: str = Form("")):
    """Dev-only login: sets session cookie for chosen fake user."""
    if not validate_csrf_token(request, csrf_token):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")

    if not settings.is_development:
        raise HTTPException(status_code=404, detail="Not found")

    if user_id not in DEMO_USERS:
        raise HTTPException(status_code=400, detail="Invalid user")

    if settings.USE_REAL_SERVICES:
        from app.db import SessionLocal
        from app.models import User
        with SessionLocal() as db:
            if db.get(User, user_id) is None:
                raise HTTPException(status_code=503, detail="Demo users are not in the database. Run: python -m app.seed_demo_users")

    response = RedirectResponse(url="/projects", status_code=303)
    set_session_cookie(response, user_id)
    return response


@router.post("/logout")
async def logout(request: Request, csrf_token: str = Form("")):
    """Logout: clears session cookie. Requires CSRF token."""
    # Validate CSRF
    if not validate_csrf_token(request, csrf_token):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")

    response = RedirectResponse(url="/", status_code=303)
    clear_session_cookie(response)
    return response
