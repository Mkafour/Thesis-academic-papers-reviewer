# Phase UI-2: Project list, create, detail, delete
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Request, Depends, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.security import require_user, set_csrf_cookie, validate_csrf_token
from app.services.factory import ServiceFactory
from app.schemas import DemoBannerView
from app.upload_validation import UploadLimits, UploadRejected, accept_upload

FORM_OVERHEAD_BYTES = 1024 * 1024  # multipart boundaries and the csrf field

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


@router.get("/projects", response_class=HTMLResponse)
async def projects_page(request: Request, user_id: str = Depends(require_user)):
    """Projects list page — requires authentication."""
    demo_banner = DemoBannerView(active=ServiceFactory.demo_banner_active())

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
    if level not in ("MSc", "PhD"):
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
    demo_banner = DemoBannerView(active=ServiceFactory.demo_banner_active())

    from app.demo.demo_data import DEMO_USERS
    current_user = DEMO_USERS.get(user_id)

    project_service = ServiceFactory.project_service()
    project = await project_service.get_project(user_id, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    document_service = ServiceFactory.document_service()
    documents = await document_service.list_documents(user_id, project_id)

    response = templates.TemplateResponse(
        "project_detail.html",
        {
            "request": request,
            "demo_banner": demo_banner,
            "current_user": current_user,
            "project": project,
            "documents": documents,
        },
    )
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
        raise HTTPException(
            status_code=413,
            detail=f"The file is larger than {limits.max_upload_bytes // (1024 * 1024)} MB.",
        )

    form_data = await request.form()
    if not validate_csrf_token(request, form_data.get("csrf_token")):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")

    file = form_data.get("file")
    if not file or not hasattr(file, "read") or not file.filename:
        raise HTTPException(status_code=400, detail="No file uploaded")

    if not await ServiceFactory.project_service().get_project(user_id, project_id):
        raise HTTPException(status_code=404, detail="Project not found")

    try:
        saved, display_name, _info = await accept_upload(file, file.filename)
    except UploadRejected as exc:
        raise HTTPException(status_code=413 if exc.code == "too_large" else 400, detail=exc.message)

    document_service = ServiceFactory.document_service()  # resolved lazily: check demo status after
    if "document" in ServiceFactory._demo_areas:
        saved.path.unlink(missing_ok=True)  # demo mode validates but keeps nothing
    try:
        document = await document_service.create_document(
            user_id, project_id, display_name,
            storage_key=saved.storage_key, file_hash=saved.sha256,
        )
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
