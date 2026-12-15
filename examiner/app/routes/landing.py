# Phase UI-1: Public landing page (GET /)
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.services.factory import ServiceFactory
from app.schemas import DemoBannerView

router = APIRouter()
templates = Jinja2Templates(directory="app/templates")


@router.get("/", response_class=HTMLResponse)
async def landing(request: Request):
    """Public landing page — no authentication required."""
    demo_banner = DemoBannerView(active=False)  # landing page touches no analysed data
    request.state.demo_banner = demo_banner
    return templates.TemplateResponse(
        "landing.html",
        {
            "request": request,
            "demo_banner": demo_banner,
        },
    )
