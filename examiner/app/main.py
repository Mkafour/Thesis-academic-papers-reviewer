# Phase UI-1: FastAPI app factory, middleware, headers, route registration
from __future__ import annotations

from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import settings
from app.logging_setup import setup_logging, get_logger
from app.security import SecurityHeadersMiddleware, get_current_user_id, set_csrf_cookie, generate_csrf_token, validate_csrf_token
from app.rate_limit import RateLimitMiddleware
from app.errors import (
    http_exception_handler,
    starlette_http_exception_handler,
    unhandled_exception_handler,
)
from app.services.factory import ServiceFactory, DemoGuardError
from app.demo.demo_data import DEMO_USERS
from app.schemas import DemoBannerView

logger = get_logger("main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    setup_logging()
    logger.info("Application starting", extra={"env": settings.ENV})

    # B1: swap demo project/document services for database-backed ones when enabled
    if settings.USE_REAL_SERVICES:
        from app.services.wiring import use_real_services
        use_real_services()
        logger.info("Real project and document services enabled")

    # Demo guard: refuse to start if demo services active in non-development
    try:
        ServiceFactory.check_demo_guard()
    except DemoGuardError as e:
        logger.critical("Demo guard failed", extra={"error": str(e)})
        raise

    recovery = None
    if settings.USE_REAL_SERVICES:
        import asyncio
        from app.services.parsing import recover_unparsed
        recovery = asyncio.create_task(recover_unparsed())

    worker_task = None
    if settings.USE_REAL_SERVICES and getattr(settings, "ENABLE_WORKER", False):
        from app.pipeline.worker import start_worker
        worker_task = start_worker()
        logger.info("Audit worker started")

    yield

    if worker_task is not None:
        worker_task.cancel()
    if recovery is not None and not recovery.done():
        recovery.cancel()

    # Shutdown
    logger.info("Application shutting down")


def create_app() -> FastAPI:
    app = FastAPI(
        title="Examiner",
        description="AI Dissertation Audit Platform",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None,  # Disable OpenAPI docs in MVP
        redoc_url=None,
    )

    # Middleware order matters: security headers wrap the rate limiter
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)

    # Static files
    app.mount("/static", StaticFiles(directory="app/static"), name="static")

    # Exception handlers
    app.add_exception_handler(400, http_exception_handler)
    app.add_exception_handler(401, http_exception_handler)
    app.add_exception_handler(403, http_exception_handler)
    app.add_exception_handler(404, http_exception_handler)
    app.add_exception_handler(413, http_exception_handler)
    app.add_exception_handler(422, http_exception_handler)
    app.add_exception_handler(429, http_exception_handler)
    app.add_exception_handler(500, unhandled_exception_handler)
    # Starlette HTTPException (e.g., from router)
    from starlette.exceptions import HTTPException as StarletteHTTPException
    app.add_exception_handler(StarletteHTTPException, starlette_http_exception_handler)

    # Routes
    from app.routes import landing, health, auth, projects, documents, reports, findings, compare, jobs_api, viva
    app.include_router(landing.router)
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(projects.router)
    app.include_router(documents.router)
    app.include_router(reports.router)
    app.include_router(findings.router)
    app.include_router(compare.router)
    app.include_router(viva.router)
    app.include_router(jobs_api.router)

    # Template globals
    templates = Jinja2Templates(directory="app/templates")
    app.state.templates = templates

    @app.middleware("http")
    async def add_template_globals(request: Request, call_next):
        # Get user_id from session
        user_id = get_current_user_id(request)
        current_user = DEMO_USERS.get(user_id) if user_id else None

        # Ensure CSRF token exists: if request has no CSRF cookie, generate one
        # and set it on BOTH request.state (for current template) and response (for next request)
        csrf_token = request.cookies.get("examiner_csrf")
        if not validate_csrf_token(request, csrf_token):
            csrf_token = generate_csrf_token(request)
            # We'll set the cookie on the response after call_next
            request.state._new_csrf_token = csrf_token
        request.state.csrf_token = csrf_token

        # Set template globals
        request.state.current_user = current_user
        request.state.demo_banner = DemoBannerView(active=ServiceFactory.demo_banner_active())
        request.state.flash_messages = []

        # Process the request
        response = await call_next(request)

        # If we generated a new CSRF token, set it as a cookie on the response
        if hasattr(request.state, "_new_csrf_token"):
            response.set_cookie(
                key="examiner_csrf",
                value=request.state._new_csrf_token,
                max_age=60 * 60 * 24 * 14,  # 14 days
                httponly=True,
                samesite="lax",
                secure=not settings.is_development,
                path="/",
            )

        return response

    return app


app = create_app()
