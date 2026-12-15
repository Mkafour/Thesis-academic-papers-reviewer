# Phase UI-2: Project list, create, detail, delete
from __future__ import annotations

import logging

from fastapi import APIRouter, BackgroundTasks, Request, Depends, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.security import require_user, set_csrf_cookie, validate_csrf_token
from app.services.factory import ServiceFactory
from app.schemas import DemoBannerView
from app.upload_validation import UploadLimits, UploadRejected, accept_upload
from app.config import settings
from app.services.errors import QuotaExceeded
from app.flash import clear_flash, read_flash, set_flash

FORM_OVERHEAD_BYTES = 1024 * 1024  # multipart boundaries and the csrf field

router = APIRouter()
logger = logging.getLogger(__name__)


def _upload_rejected(project_id: str, code: str) -> RedirectResponse:
    """Back to the project page with a one-time, signed message. The code is never put in the URL."""
    logger.info("Upload rejected: %s", code)
    response = RedirectResponse(url=f"/projects/{project_id}", status_code=303)
    set_flash(response, project_id, code)
    return response
templates = Jinja2Templates(directory="app/templates")


@router.get("/projects", response_class=HTMLResponse)
async def projects_page(request: Request, user_id: str = Depends(require_user)):
    """Projects list page — requires authentication."""
    demo_banner = DemoBannerView(active=ServiceFactory.demo_banner_active({"project", "document"}))
    request.state.demo_banner = demo_banner

    # Get current user for template
    from app.demo.demo_data import DEMO_USERS
    current_user = DEMO_USERS.get(user_id)

    # Get projects from demo service
    project_service = ServiceFactory.project_service()
    projects = await project_service.list_projects(user_id)

    # Generate CSRF token for forms on this page
    response = templates.TemplateResponse(
        "projects.html",
        {
            "request": request,
            "demo_banner": demo_banner,
            "current_user": current_user,
            "projects": projects,
        },
    )
    return response


@router.post("/projects", response_class=RedirectResponse)
async def create_project(
    request: Request,
    title: str = Form(...),
    level: str = Form(...),
    discipline: str = Form(...),
    user_id: str = Depends(require_user),
):
    """Create a new project."""
    # Validate CSRF
    form_data = await request.form()
    csrf_token = form_data.get("csrf_token")
    if not validate_csrf_token(request, csrf_token):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")

    # Validate inputs
    if level not in ("Diploma", "BSc", "MSc", "PhD"):
        raise HTTPException(status_code=400, detail="Invalid level")
    if not title.strip() or not discipline.strip():
        raise HTTPException(status_code=400, detail="Title and discipline are required")

    project_service = ServiceFactory.project_service()
    await project_service.create_project(user_id, title.strip(), level, discipline.strip())

    response = RedirectResponse(url="/projects", status_code=303)
    return response


@router.get("/projects/{project_id}", response_class=HTMLResponse)
async def project_detail(request: Request, project_id: str, user_id: str = Depends(require_user)):
    """Project detail page with version list and upload form."""
    demo_banner = DemoBannerView(active=ServiceFactory.demo_banner_active({"project", "document"}))
    request.state.demo_banner = demo_banner

    from app.demo.demo_data import DEMO_USERS
    current_user = DEMO_USERS.get(user_id)

    project_service = ServiceFactory.project_service()
    project = await project_service.get_project(user_id, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    document_service = ServiceFactory.document_service()
    documents = await document_service.list_documents(user_id, project_id)

    flash_code = read_flash(request, project_id)
    response = templates.TemplateResponse(
        "project_detail.html",
        {
            "request": request,
            "demo_banner": demo_banner,
            "current_user": current_user,
            "project": project,
            "documents": documents,
            "real_documents": "document" not in ServiceFactory._demo_areas,
            "max_upload_mb": settings.MAX_UPLOAD_MB,
            "upload_error": flash_code,
        },
    )
    if flash_code:
        clear_flash(response)
    return response


@router.post("/projects/{project_id}/upload", response_class=RedirectResponse)
async def upload_document(
    request: Request,
    project_id: str,
    background_tasks: BackgroundTasks,
    user_id: str = Depends(require_user),
):
    """Upload a new document version: size-checked, validated, stored under a random name, recorded."""
    limits = UploadLimits.from_settings()
    declared = request.headers.get("content-length", "")
    if not declared.isdigit():
        raise HTTPException(status_code=411, detail="Content-Length is required")
    if int(declared) > limits.max_upload_bytes + FORM_OVERHEAD_BYTES:
        return _upload_rejected(project_id, "too_large")

    form_data = await request.form()
    if not validate_csrf_token(request, form_data.get("csrf_token")):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")

    file = form_data.get("file")
    if not file or not hasattr(file, "read") or not file.filename:
        return _upload_rejected(project_id, "no_file")

    if not await ServiceFactory.project_service().get_project(user_id, project_id):
        raise HTTPException(status_code=404, detail="Project not found")

    try:
        saved, display_name, _info = await accept_upload(file, file.filename)
    except UploadRejected as exc:
        return _upload_rejected(project_id, exc.code)

    document_service = ServiceFactory.document_service()  # resolved lazily: check demo status after
    if "document" in ServiceFactory._demo_areas:
        saved.path.unlink(missing_ok=True)  # demo mode validates but keeps nothing
    try:
        document = await document_service.create_document(
            user_id, project_id, display_name,
            storage_key=saved.storage_key, file_hash=saved.sha256,
        )
    except QuotaExceeded:
        saved.path.unlink(missing_ok=True)
        return _upload_rejected(project_id, "quota")
    except BaseException:
        saved.path.unlink(missing_ok=True)
        raise

    if "document" not in ServiceFactory._demo_areas:
        from app.services.parsing import parse_document
        background_tasks.add_task(parse_document, document.id)  # runs after the response is sent

    return RedirectResponse(url=f"/projects/{project_id}", status_code=303)


@router.post("/projects/{project_id}/delete", response_class=RedirectResponse)
async def delete_project(
    request: Request,
    project_id: str,
    user_id: str = Depends(require_user),
):
    """Delete a project and all its versions."""
    # Validate CSRF
    form_data = await request.form()
    csrf_token = form_data.get("csrf_token")
    if not validate_csrf_token(request, csrf_token):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")

    project_service = ServiceFactory.project_service()
    deleted = await project_service.delete_project(user_id, project_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Project not found")

    response = RedirectResponse(url="/projects", status_code=303)
    return response
