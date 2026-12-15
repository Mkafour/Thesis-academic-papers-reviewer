# Phase UI-4: Report page with filters, finding actions
from __future__ import annotations

from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.security import require_user, set_csrf_cookie
from app.services.factory import ServiceFactory
from app.schemas import DemoBannerView

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


@router.get("/documents/{document_id}/report", response_class=HTMLResponse)
async def report_page(request: Request, document_id: str, user_id: str = Depends(require_user)):
    """Report page with filters and findings."""
    demo_banner = DemoBannerView(active=ServiceFactory.demo_banner_active({"report", "document"}))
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

    # Get filters from query params
    filters = {
        "category": request.query_params.get("category", ""),
        "severity": request.query_params.get("severity", ""),
        "status": request.query_params.get("status", ""),
    }

    report_service = ServiceFactory.report_service()
    report = await report_service.get_report(user_id, document_id, filters)
    ledger = await document_service.get_ledger(user_id, document_id)

    response = templates.TemplateResponse(
        "report.html",
        {
            "request": request,
            "demo_banner": demo_banner,
            "current_user": current_user,
            "document": document,
            "project": project,
            "report": report,
            "spine": ledger.spine if ledger else None,
        },
    )
    return response
