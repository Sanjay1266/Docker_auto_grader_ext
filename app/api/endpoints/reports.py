from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from ...core.exceptions import JobNotFoundError
from ...services.job_coordinator import coordinator
from ...services.report_generator import generate_evaluation_excel_report


router = APIRouter(prefix="/reports", tags=["Reporting & Exports"])


@router.get("/{job_id}/download")
async def download_report(job_id: str):
    try:
        job = coordinator.get_job(job_id)
    except JobNotFoundError:
        raise HTTPException(status_code=404, detail=f"Job '{job_id}' not found.")

    stream = generate_evaluation_excel_report(job)
    filename = f"grading_report_{job.assignment_type}_{job.job_id[:8]}.xlsx"

    return StreamingResponse(
        stream,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f"attachment; filename={filename}",
            "Access-Control-Expose-Headers": "Content-Disposition"
        }
    )
