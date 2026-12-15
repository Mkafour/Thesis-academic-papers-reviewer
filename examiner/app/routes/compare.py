# Phase UI-4: Version compare page
from __future__ import annotations

from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.security import require_user, set_csrf_cookie
from app.services.factory import ServiceFactory
from app.schemas import DemoBannerView

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


@router.get("/projects/{project_id}/compare", response_class=HTMLResponse)
async def compare_page(
    request: Request,
    project_id: str,
    from_version: int = 1,
    to_version: int = 2,
    user_id: str = Depends(require_user),
):
    """Compare versions page with demo data."""
    demo_banner = DemoBannerView(active=ServiceFactory.demo_banner_active({"compare"}))
    request.state.demo_banner = demo_banner

    from app.demo.demo_data import DEMO_USERS
    current_user = DEMO_USERS.get(user_id)

    project_service = ServiceFactory.project_service()
    project = await project_service.get_project(user_id, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")

    document_service = ServiceFactory.document_service()
    documents = await document_service.list_documents(user_id, project_id)

    # Get compare data from demo service
    compare_service = ServiceFactory.compare_service()
    compare = await compare_service.compare_versions(user_id, project_id, from_version, to_version)

    response = templates.TemplateResponse(
        "compare.html",
        {
            "request": request,
            "demo_banner": demo_banner,
            "current_user": current_user,
            "project": project,
            "documents": documents,
            "compare": compare,
        },
    )
    return response
