# Phase UI-1: Health endpoint (GET /health)
from __future__ import annotations

from fastapi import APIRouter
from fastapi.responses import JSONResponse

router = APIRouter()


@router.get("/health")
async def health():
    """Health check endpoint — no authentication required."""
    return JSONResponse({"status": "ok"})
