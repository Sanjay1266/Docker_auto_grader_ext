import os
import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, UploadFile, File, HTTPException
from fastapi.responses import FileResponse

from ...core.exceptions import RosterValidationError
from ...models.roster import RosterUploadResponse
from ...services.roster_parser import parse_roster_with_metadata
from ...services.job_coordinator import coordinator


router = APIRouter(prefix="/roster", tags=["Roster Management"])


@router.post("/upload", response_model=RosterUploadResponse)
async def upload_roster(file: UploadFile = File(...)):
    filename = file.filename or "unknown.xlsx"

    # Quick check for macro files before reading full payload
    if filename.lower().endswith(".xlsm"):
        raise HTTPException(
            status_code=400,
            detail="Macro-enabled workbooks (.xlsm) are strictly rejected for security reasons."
        )

    try:
        contents = await file.read()
        parsed = parse_roster_with_metadata(contents, filename)
    except RosterValidationError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Failed to process roster: {str(e)}")

    roster_id = str(uuid.uuid4())
    coordinator.store_roster(
        roster_id,
        filename,
        parsed.students,
        columns=parsed.columns,
        column_mapping=parsed.column_mapping
    )

    return RosterUploadResponse(
        roster_id=roster_id,
        filename=filename,
        student_count=len(parsed.students),
        columns=parsed.columns,
        column_mapping=parsed.column_mapping,
        students=parsed.students,
        uploaded_at=datetime.now(timezone.utc).isoformat()
    )


@router.get("/{roster_id}")
async def get_roster(roster_id: str):
    data = coordinator.get_roster(roster_id)
    if not data:
        raise HTTPException(status_code=404, detail=f"Roster '{roster_id}' not found.")
    return data


@router.get("/template/download")
async def download_template():
    template_path = "sample_roster.xlsx"
    if not os.path.exists(template_path):
        raise HTTPException(status_code=404, detail="Sample roster template file not found on server.")
    return FileResponse(
        path=template_path,
        filename="sample_roster_template.xlsx",
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
