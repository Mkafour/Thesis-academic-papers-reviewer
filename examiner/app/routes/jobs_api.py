# Phase UI-3 / B1: JSON job status for progress polling (GET /jobs/{id}/status)
from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import JSONResponse

from app.security import require_user
from app.services.factory import ServiceFactory

router = APIRouter()

DEMO_STAGES = ["ingest", "segment", "extract_ledger", "rule_checks", "cross_check", "verify", "assemble_report"]


def _simulate_demo_progress(user_id: str, job_id: str):
    """Demo only: fake time-based progress for a job held in the demo state. None if it isn't one."""
    from app.demo.demo_data import get_state

    job_obj = get_state(user_id).jobs.get(job_id)
    if job_obj is None or job_obj.status != "queued":
        return None

    elapsed = (datetime.now() - job_obj.created_at).total_seconds()
    stage_index = min(int(elapsed / 10), len(DEMO_STAGES))  # each stage ~10 s in the demo

    stage_progress = {}
    for i, stage in enumerate(DEMO_STAGES):
        stage_progress[stage] = "completed" if i < stage_index else "running" if i == stage_index else "pending"

    return {
        "id": job_obj.id,
        "document_id": job_obj.document_id,
        "type": job_obj.type,
        "status": "running" if stage_index < len(DEMO_STAGES) else "completed",
        "stage": DEMO_STAGES[stage_index] if stage_index < len(DEMO_STAGES) else "Done",
        "stage_progress": stage_progress,
        "attempts": job_obj.attempts,
        "error_code": job_obj.error_code,
        "created_at": job_obj.created_at.isoformat(),
        "updated_at": datetime.now().isoformat(),
    }


@router.get("/jobs/{job_id}/status")
async def job_status(request: Request, job_id: str, user_id: str = Depends(require_user)):
    """Job status JSON for progress polling. Owner only (404 otherwise)."""
    document_service = ServiceFactory.document_service()
    job = await document_service.get_job_status(user_id, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    if "document" in ServiceFactory._demo_areas:  # demo mode: keep the simulated progress
        simulated = _simulate_demo_progress(user_id, job_id)
        if simulated is not None:
            return JSONResponse(simulated)

    return JSONResponse(job.model_dump(mode="json"))
