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
)
from ..models.roster import Student
from .docker_hub_client import DockerHubClient
from .test_runner import TestRunner


class JobCoordinator:
    """
    In-memory state and background task coordinator for grading jobs.
    """

    def __init__(self):
        self.rosters: Dict[str, dict] = {}
        self.jobs: Dict[str, EvaluationJob] = {}
        self.hub_client = DockerHubClient()
        self.test_runner = TestRunner()

    def store_roster(self, roster_id: str, filename: str, students: List[Student]) -> None:
        self.rosters[roster_id] = {
            "roster_id": roster_id,
            "filename": filename,
            "students": students,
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
        roster_id: Optional[str] = None
    ) -> str:
        job_id = str(uuid.uuid4())
        now_str = datetime.now(timezone.utc).isoformat()

        evaluations = [
            StudentEvaluation(
                roll_number=s.roll_number,
                name=s.name,
                image_name=s.image_name,
                verdict="PENDING"
            )
            for s in students
        ]

        job = EvaluationJob(
            job_id=job_id,
            roster_id=roster_id,
            assignment_type=assignment_type,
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
                run_container_tests=run_container_tests
            )
        )

        return job_id

    async def _process_evaluation_job(
        self,
        job_id: str,
        students: List[Student],
        assignment_type: str,
        deadline: Optional[str],
        run_container_tests: bool
    ) -> None:
        job = self.jobs[job_id]
        job.status = "RUNNING"
        settings = get_settings()

        # Step 1: Concurrently crawl Docker Hub metadata for all students
        async def check_hub(idx: int, student: Student):
            hub_meta = await self.hub_client.get_tag_metadata(student.image_name, deadline=deadline)
            job.results[idx].hub_metadata = hub_meta
            if not hub_meta.exists:
                job.results[idx].verdict = "INVALID_IMAGE"
                job.results[idx].final_score = 0.0
                job.results[idx].test_result = TestResult(
                    image_name=student.image_name,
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

                    if test_result.status == "PASS":
                        if is_late:
                            job.results[idx].verdict = "LATE_PASS"
                            job.results[idx].final_score = 80.0  # 20% penalty for lateness
                        else:
                            job.results[idx].verdict = "PASS"
                            job.results[idx].final_score = 100.0
                    elif test_result.status == "PULL_FAILED":
                        job.results[idx].verdict = "PULL_FAILED"
                        job.results[idx].final_score = 0.0
                    else:
                        job.results[idx].verdict = "FAIL"
                        job.results[idx].final_score = 0.0

                    job.processed_students += 1

            test_tasks = [run_student_test(i, s) for i, s in enumerate(students)]
            await asyncio.gather(*test_tasks, return_exceptions=True)
        else:
            # Stage 1 only
            for r in job.results:
                if r.hub_metadata and r.hub_metadata.exists:
                    r.final_score = 100.0 if not r.hub_metadata.is_late else 80.0
                    r.verdict = "PASS" if not r.hub_metadata.is_late else "LATE_PASS"
                job.processed_students += 1

        job.status = "COMPLETED"
        job.completed_at = datetime.now(timezone.utc).isoformat()


# Global singleton instance
coordinator = JobCoordinator()
