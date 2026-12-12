# Phase UI-4: Finding acknowledge/dispute/dismiss (POST)
from __future__ import annotations

from fastapi import APIRouter, Request, Depends, Form, HTTPException
from fastapi.responses import RedirectResponse

from app.security import require_user, validate_csrf_token
from app.services.factory import ServiceFactory

router = APIRouter()


@router.post("/findings/{finding_id}/action", response_class=RedirectResponse)
async def finding_action(
    request: Request,
    finding_id: str,
    status: str = Form(...),
    note: str = Form(""),
    user_id: str = Depends(require_user),
):
    """Update finding status (acknowledged, disputed, dismissed)."""
    # Validate CSRF
    form_data = await request.form()
    csrf_token = form_data.get("csrf_token")
    if not validate_csrf_token(request, csrf_token):
        raise HTTPException(status_code=403, detail="Invalid CSRF token")

    # Validate status
    valid_statuses = {"open", "acknowledged", "disputed", "dismissed"}
    if status not in valid_statuses:
        raise HTTPException(status_code=400, detail="Invalid status")

    report_service = ServiceFactory.report_service()
    try:
        finding = await report_service.update_finding_status(user_id, finding_id, status, note or None)
    except ValueError:
        raise HTTPException(status_code=404, detail="Finding not found")

    # Redirect back to the report page for this document
    response = RedirectResponse(url=f"/documents/{finding.document_id}/report", status_code=303)
    return response
