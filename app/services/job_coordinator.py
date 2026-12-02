import asyncio
from datetime import datetime, timezone
from typing import Dict, List, Optional
import uuid

from ..core.config import get_settings
from ..core.exceptions import JobNotFoundError
from ..models.grading import (
    EvaluationJob,
    StudentEvaluation,
    TestResult,
    TestAssertion,
    ScoringRubric,
)
from ..models.docker_hub import DockerHubTagMetadata
from ..models.roster import Student
from .docker_hub_client import DockerHubClient
from .test_runner import TestRunner


STARTUP_ASSERTION_NAMES = {
    "Daemon Readiness",
    "Container Lifecycle Status",
    "Endsem Application Startup",
}
INFRA_ASSERTION_NAMES = {
    "Image Pull",
    "Docker Daemon Availability",
    "Runtime Execution",
}


def compute_rubric_score(
    hub_metadata: Optional[DockerHubTagMetadata],
    test_result: Optional[TestResult],
    rubric: ScoringRubric,
    run_container_tests: bool,
) -> tuple[float, Dict[str, float]]:
    """
    Computes granular marks across configured rubric criteria, strictly capped at 100.0.
    """
    if not hub_metadata or not hub_metadata.exists:
        return 0.0, {
            "hub_or_pull": 0.0,
            "on_time": 0.0,
            "container_start": 0.0,
            "functional_tests": 0.0,
        }

    on_time_score = rubric.on_time_marks if not hub_metadata.is_late else 0.0

    if not run_container_tests:
        hub_score = rubric.hub_or_pull_marks
        total = min(round(hub_score + on_time_score, 2), 100.0)
        return total, {
            "hub_or_pull": round(hub_score, 2),
            "on_time": round(on_time_score, 2),
            "container_start": 0.0,
            "functional_tests": 0.0,
        }

    if not test_result or test_result.status in ("PULL_FAILED", "ERROR"):
        return 0.0, {
            "hub_or_pull": 0.0,
            "on_time": 0.0,
            "container_start": 0.0,
            "functional_tests": 0.0,
        }

    # Image existed & pulled cleanly
    hub_score = rubric.hub_or_pull_marks

    assertions = test_result.assertions or []
    startup_asserts = [a for a in assertions if a.name in STARTUP_ASSERTION_NAMES]
    runtime_failed = any(a.name == "Runtime Execution" and not a.passed for a in assertions)

    if startup_asserts:
        start_score = rubric.container_start_marks if all(a.passed for a in startup_asserts) else 0.0
    else:
        start_score = 0.0 if runtime_failed else rubric.container_start_marks

    func_asserts = [
        a for a in assertions
        if a.name not in STARTUP_ASSERTION_NAMES and a.name not in INFRA_ASSERTION_NAMES
    ]
    if func_asserts:
        passed_func = sum(1 for a in func_asserts if a.passed)
        func_score = round(rubric.functional_test_marks * (passed_func / len(func_asserts)), 2)
    else:
        func_score = rubric.functional_test_marks if test_result.status == "PASS" else 0.0

    total = min(round(hub_score + on_time_score + start_score + func_score, 2), 100.0)
    return total, {
        "hub_or_pull": round(hub_score, 2),
        "on_time": round(on_time_score, 2),
        "container_start": round(start_score, 2),
        "functional_tests": round(func_score, 2),
    }


class JobCoordinator:
    """
    In-memory state and background task coordinator for grading jobs.
    """

    def __init__(self):
        self.rosters: Dict[str, dict] = {}
        self.jobs: Dict[str, EvaluationJob] = {}
        self.hub_client = DockerHubClient()
        self.test_runner = TestRunner()

    def store_roster(
        self,
        roster_id: str,
        filename: str,
        students: List[Student],
        columns: Optional[List[str]] = None,
        column_mapping: Optional[Dict[str, Optional[str]]] = None
    ) -> None:
        self.rosters[roster_id] = {
            "roster_id": roster_id,
            "filename": filename,
            "students": students,
            "columns": columns or [],
            "column_mapping": column_mapping or {},
            "uploaded_at": datetime.now(timezone.utc).isoformat()
        }

    def get_roster(self, roster_id: str) -> Optional[dict]:
        return self.rosters.get(roster_id)

    def get_job(self, job_id: str) -> EvaluationJob:
        if job_id not in self.jobs:
            raise JobNotFoundError(f"Job with ID '{job_id}' not found.")
        return self.jobs[job_id]

    def create_job(
        self,
        assignment_type: str,
        students: List[Student],
        deadline: Optional[str] = None,
        run_container_tests: bool = True,
        roster_id: Optional[str] = None,
        repo_pattern: Optional[str] = None,
        scoring_rubric: Optional[ScoringRubric] = None,
        source_columns: Optional[List[str]] = None
    ) -> str:
        job_id = str(uuid.uuid4())
        now_str = datetime.now(timezone.utc).isoformat()
        rubric = scoring_rubric or ScoringRubric()

        cols = list(source_columns or [])
        if not cols and students:
            seen_cols = set()
            for s in students:
                for k in (s.extra_columns or {}).keys():
                    if k not in seen_cols:
                        seen_cols.add(k)
                        cols.append(k)

        evaluations = [
            StudentEvaluation(
                roll_number=s.roll_number,
                name=s.name,
                image_name=s.image_name,
                docker_username=s.docker_username,
                extra_columns=dict(s.extra_columns or {}),
                verdict="PENDING"
            )
            for s in students
        ]

        job = EvaluationJob(
            job_id=job_id,
            roster_id=roster_id,
            assignment_type=assignment_type,
            repo_pattern=repo_pattern,
            source_columns=cols,
            scoring_rubric=rubric,
            status="PENDING",
            total_students=len(students),
            processed_students=0,
            results=evaluations,
            created_at=now_str
        )
        self.jobs[job_id] = job

        # Trigger background processing
        asyncio.create_task(
            self._process_evaluation_job(
                job_id=job_id,
                students=students,
                assignment_type=assignment_type,
                deadline=deadline,
                run_container_tests=run_container_tests,
                repo_pattern=repo_pattern,
                rubric=rubric
            )
        )

        return job_id

    async def _process_evaluation_job(
        self,
        job_id: str,
        students: List[Student],
        assignment_type: str,
        deadline: Optional[str],
        run_container_tests: bool,
        repo_pattern: Optional[str] = None,
        rubric: Optional[ScoringRubric] = None
    ) -> None:
        job = self.jobs[job_id]
        job.status = "RUNNING"
        settings = get_settings()
        active_rubric = rubric or job.scoring_rubric

        # Step 1: Concurrently crawl / resolve Docker Hub metadata for all students
        async def check_hub(idx: int, student: Student):
            target_image = student.image_name

            resolved_from_profile = False
            # Automatically resolve repository from Docker Hub username if image_name not given
            if not target_image and student.docker_username:
                resolved_img, resolve_err = await self.hub_client.find_image_for_assignment(
                    username=student.docker_username,
                    assignment_type=assignment_type,
                    custom_pattern=repo_pattern
                )
                if resolved_img:
                    target_image = resolved_img
                    resolved_from_profile = True
                    student.image_name = resolved_img
                    job.results[idx].image_name = resolved_img
                    job.results[idx].resolved_repo = resolved_img
                else:
                    job.results[idx].verdict = "NO_REPO_FOUND"
                    job.results[idx].final_score = 0.0
                    job.results[idx].test_result = TestResult(
                        image_name=student.docker_username,
                        status="FAIL",
                        exit_code=1,
                        assertions=[TestAssertion(name="Repository Discovery", passed=False, details=resolve_err or "No matching repository found")],
                        stdout="",
                        stderr=resolve_err or "No matching repository found in student Docker Hub profile",
                        execution_time_seconds=0.0
                    )
                    return

            if not target_image:
                job.results[idx].verdict = "INVALID_IMAGE"
                job.results[idx].final_score = 0.0
                job.results[idx].test_result = TestResult(
                    image_name="missing",
                    status="FAIL",
                    exit_code=1,
                    assertions=[TestAssertion(name="Image Definition", passed=False, details="No Docker image or username provided")],
                    stdout="",
                    stderr="Missing Docker image and username",
                    execution_time_seconds=0.0
                )
                return

            hub_meta = await self.hub_client.get_tag_metadata(
                target_image,
                deadline=deadline,
                allow_tag_fallback=True if (resolved_from_profile or ':' not in target_image.split('/')[-1]) else False
            )
            # If bare single-token image wasn't an official library image, try resolving it as a Docker Hub username
            if not hub_meta.exists and student.docker_username and '/' not in target_image and ':' not in target_image:
                resolved_img, _ = await self.hub_client.find_image_for_assignment(
                    username=student.docker_username,
                    assignment_type=assignment_type,
                    custom_pattern=repo_pattern
                )
                if resolved_img:
                    target_image = resolved_img
                    student.image_name = resolved_img
                    job.results[idx].image_name = resolved_img
                    job.results[idx].resolved_repo = resolved_img
                    hub_meta = await self.hub_client.get_tag_metadata(
                        target_image, deadline=deadline, allow_tag_fallback=True
                    )

            # Sync exact resolved tag (e.g. 'adithyans636/midtermeval:v1.2') so Stage 2 pulls the real tag
            if hub_meta.exists:
                exact_ref = f"{hub_meta.namespace}/{hub_meta.repository}:{hub_meta.tag}"
                student.image_name = exact_ref
                job.results[idx].image_name = exact_ref

            job.results[idx].hub_metadata = hub_meta
            if not hub_meta.exists:
                job.results[idx].verdict = "INVALID_IMAGE"
                job.results[idx].final_score = 0.0
                job.results[idx].test_result = TestResult(
                    image_name=target_image,
                    status="FAIL",
                    exit_code=1,
                    assertions=[TestAssertion(name="Docker Hub Existence", passed=False, details=hub_meta.error or "Not found")],
                    stdout="",
                    stderr=hub_meta.error or "Docker Hub image/tag not found",
                    execution_time_seconds=0.0
                )
            else:
                if hub_meta.is_late:
                    job.results[idx].verdict = "LATE"
                else:
                    job.results[idx].verdict = "VALIDATED"

        hub_tasks = [check_hub(i, s) for i, s in enumerate(students)]
        await asyncio.gather(*hub_tasks, return_exceptions=True)

        # Step 2: Dynamic Container Execution (if enabled)
        if run_container_tests:
            concurrency_sem = asyncio.Semaphore(settings.DOCKER_CONCURRENCY)

            async def run_student_test(idx: int, student: Student):
                # If image wasn't found on Docker Hub, skip container execution
                if not job.results[idx].hub_metadata or not job.results[idx].hub_metadata.exists:
                    job.processed_students += 1
                    return

                async with concurrency_sem:
                    # Run container test in thread pool to not block asyncio event loop
                    test_result = await asyncio.to_thread(
                        self.test_runner.run_assignment_test,
                        student.image_name,
                        assignment_type,
                        settings.CONTAINER_TIMEOUT_SECONDS
                    )

                    job.results[idx].test_result = test_result
                    is_late = (
                        job.results[idx].hub_metadata.is_late
                        if job.results[idx].hub_metadata
                        else False
                    )

                    total_score, breakdown = compute_rubric_score(
                        hub_metadata=job.results[idx].hub_metadata,
                        test_result=test_result,
                        rubric=active_rubric,
                        run_container_tests=True,
                    )
                    job.results[idx].score_breakdown = breakdown
                    job.results[idx].final_score = total_score

                    if test_result.status == "PASS":
                        if is_late:
                            job.results[idx].verdict = "LATE_PASS"
                        else:
                            job.results[idx].verdict = "PASS"
                    elif test_result.status == "PULL_FAILED":
                        job.results[idx].verdict = "PULL_FAILED"
                    else:
                        job.results[idx].verdict = "FAIL"

                    job.processed_students += 1

            test_tasks = [run_student_test(i, s) for i, s in enumerate(students)]
            await asyncio.gather(*test_tasks, return_exceptions=True)
        else:
            # Stage 1 only
            for r in job.results:
                if r.hub_metadata and r.hub_metadata.exists:
                    total_score, breakdown = compute_rubric_score(
                        hub_metadata=r.hub_metadata,
                        test_result=None,
                        rubric=active_rubric,
                        run_container_tests=False,
                    )
                    r.score_breakdown = breakdown
                    r.final_score = total_score
                    r.verdict = "PASS" if not r.hub_metadata.is_late else "LATE_PASS"
                job.processed_students += 1

        job.status = "COMPLETED"
        job.completed_at = datetime.now(timezone.utc).isoformat()


# Global singleton instance
coordinator = JobCoordinator()
