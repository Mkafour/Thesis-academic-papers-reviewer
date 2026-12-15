# Phase UI-2/3: Upload, outline, corrections, analyze, progress
from __future__ import annotations

from fastapi import APIRouter, Request, Depends, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.security import require_user, set_csrf_cookie, validate_csrf_token
from app.services.factory import ServiceFactory
from app.schemas import DemoBannerView
from app.services.errors import NotReady

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


@router.get("/documents/{document_id}/outline", response_class=HTMLResponse)
async def outline_page(request: Request, document_id: str, user_id: str = Depends(require_user)):
    """Outline page with correction fields and Run audit button."""
    demo_banner = DemoBannerView(active=ServiceFactory.demo_banner_active({"document"}))
    request.state.demo_banner = demo_banner

    from app.demo.demo_data import DEMO_USERS
    current_user = DEMO_USERS.get(user_id)

    document_service = ServiceFactory.document_service()
    document = await document_service.get_document(user_id, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="Document not found")

    if "document" not in ServiceFactory._demo_areas and document.status in ("uploaded", "parsing", "failed"):
        return RedirectResponse(url=f"/projects/{document.project_id}", status_code=303)  # no outline yet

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
            "saved": request.query_params.get("saved") == "1",
        },
    )
    return response


@router.get("/documents/{document_id}/ledger", response_class=HTMLResponse)
async def ledger_page(request: Request, document_id: str, user_id: str = Depends(require_user)):
    """Ledger page — extracted ledger items grouped by kind with spine at top."""
    demo_banner = DemoBannerView(active=ServiceFactory.demo_banner_active({"document"}))
    request.state.demo_banner = demo_banner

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


def _title_corrections(form_data) -> list:
    """Title edits from the outline form: fields named section_<id>_title. Titles only, never structure."""
    corrections = []
    for key, value in form_data.multi_items():
        if key.startswith("section_") and key.endswith("_title") and isinstance(value, str):
            section_id = key[len("section_"):-len("_title")]
            if 0 < len(section_id) <= 36 and len(corrections) < 2000:
                corrections.append({"id": section_id, "section_id": section_id, "title": value[:500]})
    return corrections


@router.post("/documents/{document_id}/outline", response_class=RedirectResponse)
async def update_outline(
    request: Request,
    document_id: str,
    user_id: str = Depends(require_user),
):
    """Save corrected section titles."""
    form_data = await request.form()
    if not validate_csrf_token(request, form_data.get("csrf_token")):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")

    document_service = ServiceFactory.document_service()
    if not await document_service.get_document(user_id, document_id):
        raise HTTPException(status_code=404, detail="Document not found")

    corrections = _title_corrections(form_data)
    if corrections:
        await document_service.update_outline(user_id, document_id, corrections)

    return RedirectResponse(url=f"/documents/{document_id}/outline?saved=1", status_code=303)


@router.post("/documents/{document_id}/analyze", response_class=RedirectResponse)
async def start_analysis(
    request: Request,
    document_id: str,
    user_id: str = Depends(require_user),
):
    """Save any pending title edits, then start the audit and go to the progress page."""
    form_data = await request.form()
    if not validate_csrf_token(request, form_data.get("csrf_token")):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")

    document_service = ServiceFactory.document_service()
    if not await document_service.get_document(user_id, document_id):
        raise HTTPException(status_code=404, detail="Document not found")

    quota_service = ServiceFactory.quota_service()
    if not await quota_service.check_quota(user_id):
        raise HTTPException(status_code=429, detail="Daily audit quota exceeded")

    try:
        corrections = _title_corrections(form_data)
        if corrections:
            await document_service.update_outline(user_id, document_id, corrections)
        await document_service.start_analysis(user_id, document_id)
    except NotReady as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    await quota_service.consume_quota(user_id)

    return RedirectResponse(url=f"/documents/{document_id}/progress", status_code=303)


@router.get("/documents/{document_id}/progress", response_class=HTMLResponse)
async def progress_page(request: Request, document_id: str, user_id: str = Depends(require_user)):
    """Progress page with stage checklist and polling."""
    demo_banner = DemoBannerView(active=ServiceFactory.demo_banner_active({"document"}))
    request.state.demo_banner = demo_banner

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

    # Latest job for this document, through the service (demo or real)
    job = await document_service.get_latest_job(user_id, document_id)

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
