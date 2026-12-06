# Phase UI-3: JSON job status for progress polling (GET /jobs/{id}/status)
from __future__ import annotations

from fastapi import APIRouter, Request, Depends, HTTPException
from fastapi.responses import JSONResponse

from app.security import require_user
from app.services.factory import ServiceFactory

router = APIRouter()


@router.get("/jobs/{job_id}/status")
async def job_status(request: Request, job_id: str, user_id: str = Depends(require_user)):
    """Job status JSON for progress polling - demo implementation."""
    document_service = ServiceFactory.document_service()
    job = await document_service.get_job_status(user_id, job_id)
    
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    
    # In demo mode, simulate progress based on elapsed time
    from datetime import datetime
    from app.demo.demo_data import get_state
    
    state = get_state(user_id)
    job_obj = state.jobs.get(job_id)
    
    if job_obj and job_obj.status == "queued":
        # Simulate progression through stages based on time since creation
        elapsed = (datetime.now() - job_obj.created_at).total_seconds()
        
        stages = [
            "ingest", "segment", "extract_ledger", "rule_checks", 
            "cross_check", "verify", "assemble_report"
        ]
        
        # Each stage takes ~10 seconds in demo
        stage_index = min(int(elapsed / 10), len(stages))
        
        stage_progress = {}
        for i, stage in enumerate(stages):
            if i < stage_index:
                stage_progress[stage] = "completed"
            elif i == stage_index:
                stage_progress[stage] = "running"
            else:
                stage_progress[stage] = "pending"
        
        current_stage = stages[stage_index] if stage_index < len(stages) else "Done"
        status = "running" if stage_index < len(stages) else "completed"
        
        return JSONResponse({
            "id": job_obj.id,
            "document_id": job_obj.document_id,
            "type": job_obj.type,
            "status": status,
            "stage": current_stage,
            "stage_progress": stage_progress,
            "attempts": job_obj.attempts,
            "error_code": job_obj.error_code,
            "created_at": job_obj.created_at.isoformat(),
            "updated_at": datetime.now().isoformat(),
        })
    
    # Return actual job data for completed/failed jobs
    return JSONResponse({
        "id": job.id,
        "document_id": job.document_id,
        "type": job.type,
        "status": job.status,
        "stage": job.stage,
        "stage_progress": job.stage_progress,
        "attempts": job.attempts,
        "error_code": job.error_code,
        "created_at": job.created_at.isoformat() if hasattr(job.created_at, 'isoformat') else str(job.created_at),
        "updated_at": job.updated_at.isoformat() if hasattr(job.updated_at, 'isoformat') else str(job.updated_at),
    })
