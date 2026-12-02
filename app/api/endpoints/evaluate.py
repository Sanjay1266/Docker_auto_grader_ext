from typing import List
from fastapi import APIRouter, HTTPException

from ...models.grading import EvaluateRequest
from ...models.roster import Student
from ...services.job_coordinator import coordinator


router = APIRouter(prefix="/evaluate", tags=["Evaluation Pipeline"])


def _extract_students_from_request(req: EvaluateRequest) -> tuple[List[Student], List[str]]:
    students: List[Student] = []
    source_columns: List[str] = []

    if req.roster_id:
        roster_data = coordinator.get_roster(req.roster_id)
        if not roster_data:
            raise HTTPException(status_code=404, detail=f"Roster ID '{req.roster_id}' not found.")
        students = roster_data.get("students", [])
        source_columns = roster_data.get("columns", [])

    elif req.direct_images:
        for idx, img in enumerate(req.direct_images, start=1):
            clean_img = img.strip()
            if clean_img:
                students.append(
                    Student(
                        roll_number=f"MANUAL-{idx:03d}",
                        name=f"Student {idx}",
                        image_name=clean_img
                    )
                )

    if not students:
        raise HTTPException(
            status_code=400,
            detail="No submissions found. Provide a valid 'roster_id' or non-empty 'direct_images'."
        )

    return students, source_columns


@router.post("/start")
async def start_evaluation(req: EvaluateRequest):
    students, source_columns = _extract_students_from_request(req)
    job_id = coordinator.create_job(
        assignment_type=req.assignment_type,
        students=students,
        deadline=req.deadline,
        run_container_tests=req.run_container_tests,
        roster_id=req.roster_id,
        repo_pattern=req.repo_pattern,
        scoring_rubric=req.scoring_rubric,
        source_columns=source_columns
    )
    return {
        "job_id": job_id,
        "status": "RUNNING",
        "assignment_type": req.assignment_type,
        "repo_pattern": req.repo_pattern,
        "total_submissions": len(students),
        "message": "Evaluation job started successfully."
    }


@router.post("/validate-only")
async def validate_only(req: EvaluateRequest):
    req.run_container_tests = False
    students, source_columns = _extract_students_from_request(req)
    job_id = coordinator.create_job(
        assignment_type=req.assignment_type,
        students=students,
        deadline=req.deadline,
        run_container_tests=False,
        roster_id=req.roster_id,
        repo_pattern=req.repo_pattern,
        scoring_rubric=req.scoring_rubric,
        source_columns=source_columns
    )
    return {
        "job_id": job_id,
        "status": "RUNNING",
        "assignment_type": req.assignment_type,
        "repo_pattern": req.repo_pattern,
        "total_submissions": len(students),
        "message": "Stage 1 Docker Hub pre-flight check started successfully."
    }
