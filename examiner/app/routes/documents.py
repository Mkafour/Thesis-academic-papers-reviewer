# Phase UI-2/3: Upload, outline, corrections, analyze, progress
from __future__ import annotations

from fastapi import APIRouter, Request, Depends, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.security import require_user, set_csrf_cookie, validate_csrf_token
from app.services.factory import ServiceFactory
from app.schemas import DemoBannerView

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


@router.get("/documents/{document_id}/outline", response_class=HTMLResponse)
async def outline_page(request: Request, document_id: str, user_id: str = Depends(require_user)):
    """Outline page with correction fields and Run audit button."""
    demo_banner = DemoBannerView(active=ServiceFactory.demo_banner_active())

    from app.demo.demo_data import DEMO_USERS
    current_user = DEMO_USERS.get(user_id)

    document_service = ServiceFactory.document_service()
    document = await document_service.get_document(user_id, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    # Get project for navigation
    project_service = ServiceFactory.project_service()
    project = await project_service.get_project(user_id, document.project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    sections = await document_service.get_outline(user_id, document_id)

    response = templates.TemplateResponse(
        "outline.html",
        {
            "request": request,
            "demo_banner": demo_banner,
            "current_user": current_user,
            "document": document,
            "project": project,
            "sections": sections,
        },
    )
    return response


@router.get("/documents/{document_id}/ledger", response_class=HTMLResponse)
async def ledger_page(request: Request, document_id: str, user_id: str = Depends(require_user)):
    """Ledger page — extracted ledger items grouped by kind with spine at top."""
    demo_banner = DemoBannerView(active=ServiceFactory.demo_banner_active())

    from app.demo.demo_data import DEMO_USERS
    current_user = DEMO_USERS.get(user_id)

    document_service = ServiceFactory.document_service()
    document = await document_service.get_document(user_id, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    project_service = ServiceFactory.project_service()
    project = await project_service.get_project(user_id, document.project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    ledger = await document_service.get_ledger(user_id, document_id)
    if not ledger:
        raise HTTPException(status_code=404, detail="Ledger not found")

    response = templates.TemplateResponse(
        "ledger.html",
        {
            "request": request,
            "demo_banner": demo_banner,
            "current_user": current_user,
            "document": document,
            "project": project,
            "ledger": ledger,
        },
    )
    return response


@router.post("/documents/{document_id}/outline", response_class=RedirectResponse)
async def update_outline(
    request: Request,
    document_id: str,
    user_id: str = Depends(require_user),
):
    """Update outline with corrected section titles (demo - not persisted)."""
    # Validate CSRF
    form_data = await request.form()
    csrf_token = form_data.get("csrf_token")
    if not validate_csrf_token(request, csrf_token):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")

    if not await ServiceFactory.document_service().get_document(user_id, document_id):
        raise HTTPException(status_code=404, detail="Document not found")

    # In demo mode, just redirect back
    response = RedirectResponse(url=f"/documents/{document_id}/outline", status_code=303)
    return response


@router.post("/documents/{document_id}/analyze", response_class=RedirectResponse)
async def start_analysis(
    request: Request,
    document_id: str,
    user_id: str = Depends(require_user),
):
    """Start audit analysis - creates job and redirects to progress page."""
    # Validate CSRF
    form_data = await request.form()
    csrf_token = form_data.get("csrf_token")
    if not validate_csrf_token(request, csrf_token):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")

    if not await ServiceFactory.document_service().get_document(user_id, document_id):
        raise HTTPException(status_code=404, detail="Document not found")

    # Check quota
    quota_service = ServiceFactory.quota_service()
    if not await quota_service.check_quota(user_id):
        raise HTTPException(status_code=429, detail="Daily audit quota exceeded")

    document_service = ServiceFactory.document_service()
    job = await document_service.start_analysis(user_id, document_id)
    await quota_service.consume_quota(user_id)

    response = RedirectResponse(url=f"/documents/{document_id}/progress", status_code=303)
    return response


@router.get("/documents/{document_id}/progress", response_class=HTMLResponse)
async def progress_page(request: Request, document_id: str, user_id: str = Depends(require_user)):
    """Progress page with stage checklist and polling."""
    demo_banner = DemoBannerView(active=ServiceFactory.demo_banner_active())

    from app.demo.demo_data import DEMO_USERS
    current_user = DEMO_USERS.get(user_id)

    document_service = ServiceFactory.document_service()
    document = await document_service.get_document(user_id, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    project_service = ServiceFactory.project_service()
    project = await project_service.get_project(user_id, document.project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    # Get the latest job for this document
    from app.demo.demo_data import get_state
    state = get_state(user_id)
    job = None
    for j in reversed(list(state.jobs.values())):
        if j.document_id == document_id:
            job = j
            break

    if not job:
        raise HTTPException(status_code=404, detail="No audit job found for this document")

    response = templates.TemplateResponse(
        "progress.html",
        {
            "request": request,
            "demo_banner": demo_banner,
            "current_user": current_user,
            "document": document,
            "project": project,
            "job_id": job.id,
        },
    )
    return response
