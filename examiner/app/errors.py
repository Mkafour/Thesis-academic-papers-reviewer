# Phase UI-1: Generic error pages and exception handlers
from __future__ import annotations

from fastapi import Request, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import settings
from app.logging_setup import get_logger

logger = get_logger("errors")
templates = Jinja2Templates(directory="app/templates")


async def http_exception_handler(request: Request, exc: HTTPException) -> HTMLResponse | JSONResponse:
    """Handle FastAPI HTTPExceptions with generic error pages."""
    # Log without sensitive details
    logger.warning(
        "HTTP exception",
        extra={"status_code": exc.status_code, "path": request.url.path, "detail": exc.detail}
    )

    # Return JSON for API endpoints (jobs status, health)
    if request.url.path.startswith("/jobs/") or request.url.path == "/health":
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": exc.detail},
        )

    # Render generic error page for browser requests
    return templates.TemplateResponse(
        "error.html",
        {
            "request": request,
            "status_code": exc.status_code,
            "message": _user_friendly_message(exc.status_code),
        },
        status_code=exc.status_code,
    )


async def starlette_http_exception_handler(request: Request, exc: StarletteHTTPException) -> HTMLResponse | JSONResponse:
    """Handle Starlette HTTPExceptions (e.g., 404 from router)."""
    return await http_exception_handler(request, HTTPException(status_code=exc.status_code, detail=exc.detail))


async def unhandled_exception_handler(request: Request, exc: Exception) -> HTMLResponse | JSONResponse:
    """Catch-all for unhandled exceptions — never leak details to user."""
    logger.exception(
        "Unhandled exception",
        extra={"path": request.url.path, "method": request.method}
    )

    if request.url.path.startswith("/jobs/") or request.url.path == "/health":
        return JSONResponse(
            status_code=500,
            content={"error": "Internal server error"},
        )

    return templates.TemplateResponse(
        "error.html",
        {
            "request": request,
            "status_code": 500,
            "message": "Something went wrong. Please try again later.",
        },
        status_code=500,
    )


def _user_friendly_message(status_code: int) -> str:
    """Map status codes to user-friendly messages."""
    messages = {
        400: "Invalid request. Please check your input and try again.",
        401: "Please sign in to continue.",
        403: "Access denied. This action is not allowed.",
        404: "Page not found.",
        413: "File too large. Maximum size is 20 MB.",
        422: "Invalid data. Please check your input.",
        429: "Too many requests. Please wait a moment and try again.",
        500: "Something went wrong. Please try again later.",
    }
    return messages.get(status_code, "An error occurred. Please try again.")
