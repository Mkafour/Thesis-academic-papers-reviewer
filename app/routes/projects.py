"""
Project routes: list, create, detail, delete, upload.

All routes require authentication and enforce ownership via services.
"""

from typing import List
from fastapi import APIRouter, Depends, Form, Request, UploadFile, File, HTTPException, status
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.security import get_current_user, require_user, get_csrf_token, validate_csrf
from app.services.factory import create_service_factory
from app.schemas import ProjectCreate, ProjectView, ProjectDetailView, UserView
from app.templates import templates

router = APIRouter()


@router.get("/projects", response_class=HTMLResponse)
async def list_projects(
    request: Request,
    user: UserView = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Show user's projects with create form."""
    factory = create_service_factory(db, user.id)
    project_service = factory.get_project_service()
    projects = project_service.list_projects()

    return templates.TemplateResponse("projects.html", {
        "request": request,
        "user": user,
        "projects": projects,
        "csrf_token": get_csrf_token(request),
        "demo_banner": factory.use_demo,
    })


@router.post("/projects", response_class=HTMLResponse)
async def create_project(
    request: Request,
    title: str = Form(...),
    level: str = Form(...),
    discipline: str = Form(...),
    user: UserView = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Create a new project."""
    # Validate CSRF
    await validate_csrf(request)

    factory = create_service_factory(db, user.id)
    project_service = factory.get_project_service()

    # Validate input
    if not title.strip():
        raise HTTPException(status_code=400, detail="Title is required")
    if level not in ("MSc", "PhD"):
        raise HTTPException(status_code=400, detail="Invalid level")
    if not discipline.strip():
        raise HTTPException(status_code=400, detail="Discipline is required")

    project_data = ProjectCreate(title=title.strip(), level=level, discipline=discipline.strip())
    project = project_service.create_project(project_data)

    return RedirectResponse(url=f"/projects/{project.id}", status_code=303)


@router.get("/projects/{project_id}", response_class=HTMLResponse)
async def project_detail(
    request: Request,
    project_id: str,
    user: UserView = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Show project detail with version list and upload form."""
    factory = create_service_factory(db, user.id)
    project_service = factory.get_project_service()
    project = project_service.get_project(project_id)

    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    return templates.TemplateResponse("project_detail.html", {
        "request": request,
        "user": user,
        "project": project,
        "csrf_token": get_csrf_token(request),
        "demo_banner": factory.use_demo,
        "max_upload_mb": settings.MAX_FILE_SIZE_MB,
    })


@router.post("/projects/{project_id}/delete", response_class=HTMLResponse)
async def delete_project(
    request: Request,
    project_id: str,
    user: UserView = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Delete a project (cascades to all documents, sections, findings, jobs)."""
    await validate_csrf(request)

    factory = create_service_factory(db, user.id)
    project_service = factory.get_project_service()

    success = project_service.delete_project(project_id)
    if not success:
        raise HTTPException(status_code=404, detail="Project not found")

    return RedirectResponse(url="/projects", status_code=303)


@router.post("/projects/{project_id}/upload", response_class=HTMLResponse)
async def upload_document(
    request: Request,
    project_id: str,
    file: UploadFile = File(...),
    user: UserView = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Upload a new document version for a project."""
    await validate_csrf(request)

    factory = create_service_factory(db, user.id)
    project_service = factory.get_project_service()
    document_service = factory.get_document_service()

    # Verify project exists and belongs to user
    project = project_service.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Validate file
    if not file.filename or not file.filename.endswith(".docx"):
        raise HTTPException(status_code=400, detail="Only .docx files are allowed")

    # Check file size (streaming check would be in real implementation)
    content = await file.read()
    if len(content) > settings.MAX_FILE_SIZE_MB * 1024 * 1024:
        raise HTTPException(status_code=400, detail=f"File exceeds {settings.MAX_FILE_SIZE_MB} MB limit")

    # In demo mode, just record filename and create fake document
    if factory.use_demo:
        # Demo service handles this
        from app.demo.demo_services import DemoDocumentService
        demo_service = DemoDocumentService(user.id)
        doc = demo_service.create_document_from_upload(project_id, file.filename, len(content))
        return RedirectResponse(url=f"/documents/{doc.id}/outline", status_code=303)

    # Real implementation: store file, create document row, parse in background
    # This will be fully implemented in B2
    raise HTTPException(status_code=501, detail="Real upload not yet implemented (B2)")


@router.get("/documents/{document_id}/outline", response_class=HTMLResponse)
async def document_outline(
    request: Request,
    document_id: str,
    user: UserView = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Show document outline with correction fields."""
    factory = create_service_factory(db, user.id)
    document_service = factory.get_document_service()

    outline = document_service.get_outline(document_id)
    if not outline:
        raise HTTPException(status_code=404, detail="Document not found")

    return templates.TemplateResponse("outline.html", {
        "request": request,
        "user": user,
        "outline": outline,
        "csrf_token": get_csrf_token(request),
        "demo_banner": factory.use_demo,
    })


@router.post("/documents/{document_id}/outline", response_class=HTMLResponse)
async def update_outline(
    request: Request,
    document_id: str,
    user: UserView = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Apply user corrections to outline (demo: not persisted)."""
    await validate_csrf(request)

    factory = create_service_factory(db, user.id)
    document_service = factory.get_document_service()

    form = await request.form()
    corrections = []
    for key, value in form.items():
        if key.startswith("section_") and key.endswith("_title"):
            section_id = key[8:-6]  # Remove "section_" and "_title"
            corrections.append({"section_id": section_id, "title": value})

    outline = document_service.update_outline(document_id, corrections)
    if not outline:
        raise HTTPException(status_code=404, detail="Document not found")

    return templates.TemplateResponse("outline.html", {
        "request": request,
        "user": user,
        "outline": outline,
        "csrf_token": get_csrf_token(request),
        "demo_banner": factory.use_demo,
        "flash": "Outline corrections saved (demo mode: not persisted)",
    })


@router.get("/documents/{document_id}/ledger", response_class=HTMLResponse)
async def document_ledger(
    request: Request,
    document_id: str,
    user: UserView = Depends(require_user),
    db: Session = Depends(get_db),
):
    """Show extracted ledger with spine (read-only)."""
    factory = create_service_factory(db, user.id)
    document_service = factory.get_document_service()

    ledger = document_service.get_ledger(document_id)
    if not ledger:
        raise HTTPException(status_code=404, detail="Document not found")

    return templates.TemplateResponse("ledger.html", {
        "request": request,
        "user": user,
        "ledger": ledger,
        "demo_banner": factory.use_demo,
    })
