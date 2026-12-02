from typing import Optional
from fastapi import APIRouter, HTTPException, Query

from ...core.exceptions import JobNotFoundError
from ...services.job_coordinator import coordinator


router = APIRouter(prefix="/jobs", tags=["Job Tracking"])


@router.get("/{job_id}/status")
async def get_job_status(job_id: str):
    try:
        job = coordinator.get_job(job_id)
    except JobNotFoundError:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")

    progress_pct = (
        round((job.processed_students / job.total_students) * 100, 1)
        if job.total_students > 0
        else 0.0
    )

    return {
        "job_id": job.job_id,
        "roster_id": job.roster_id,
        "assignment_type": job.assignment_type,
        "source_columns": job.source_columns,
        "scoring_rubric": job.scoring_rubric.model_dump(),
        "status": job.status,
        "total_students": job.total_students,
        "processed_students": job.processed_students,
        "progress_percent": progress_pct,
        "created_at": job.created_at,
        "completed_at": job.completed_at,
        "error": job.error,
        "results": [r.model_dump() for r in job.results]
    }


@router.get("/{job_id}/logs")
async def get_job_logs(job_id: str, roll_number: Optional[str] = Query(None)):
    try:
        job = coordinator.get_job(job_id)
    except JobNotFoundError:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")

    logs = []
    for r in job.results:
        if roll_number and r.roll_number != roll_number:
            continue

        test = r.test_result
        logs.append({
            "roll_number": r.roll_number,
            "name": r.name,
            "image_name": r.image_name,
            "extra_columns": r.extra_columns,
            "verdict": r.verdict,
            "score": r.final_score,
            "score_breakdown": r.score_breakdown,
            "container_cmd": test.container_cmd if test else None,
            "assigned_ports": test.assigned_ports if test else {},
            "commands_executed": [c.model_dump() for c in test.commands_executed] if test else [],
            "stdout": test.stdout if test else "",
            "stderr": test.stderr if test else (r.hub_metadata.error if r.hub_metadata else ""),
            "assertions": [a.model_dump() for a in test.assertions] if test else []
        })

    return {
        "job_id": job_id,
        "total_logs": len(logs),
        "logs": logs
    }
