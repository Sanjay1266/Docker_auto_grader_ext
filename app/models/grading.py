from typing import Optional, List
from pydantic import BaseModel, Field
from .docker_hub import DockerHubTagMetadata


class AssignmentConfig(BaseModel):
    assignment_type: str = Field("ipfs", description="Assignment type: ipfs, dbconnector, webscraper, midterm, endsem")
    deadline: Optional[str] = Field(None, description="ISO format deadline or YYYY-MM-DD HH:MM:SS string")
    timeout_seconds: Optional[int] = Field(45, description="Container execution timeout")
    run_tests: bool = Field(True, description="Whether to execute Stage 2 container dynamic tests")


class TestAssertion(BaseModel):
    __test__ = False
    name: str
    passed: bool
    details: Optional[str] = None


class TestResult(BaseModel):
    __test__ = False
    image_name: str
    status: str = "PENDING"  # PASS, FAIL, PULL_FAILED, TIMEOUT, ERROR, SKIPPED
    exit_code: Optional[int] = None
    assertions: List[TestAssertion] = []
    stdout: str = ""
    stderr: str = ""
    execution_time_seconds: float = 0.0


class StudentEvaluation(BaseModel):
    roll_number: str
    name: Optional[str] = None
    image_name: Optional[str] = None
    docker_username: Optional[str] = None
    resolved_repo: Optional[str] = None
    hub_metadata: Optional[DockerHubTagMetadata] = None
    test_result: Optional[TestResult] = None
    final_score: float = 0.0
    verdict: str = "PENDING"  # PASS, FAIL, LATE, INVALID_IMAGE, PULL_FAILED, NO_REPO_FOUND, PENDING, RUNNING


class EvaluationJob(BaseModel):
    job_id: str
    roster_id: Optional[str] = None
    assignment_type: str
    repo_pattern: Optional[str] = None
    status: str = "PENDING"  # PENDING, RUNNING, COMPLETED, FAILED
    total_students: int = 0
    processed_students: int = 0
    results: List[StudentEvaluation] = []
    created_at: str
    completed_at: Optional[str] = None
    error: Optional[str] = None


class EvaluateRequest(BaseModel):
    roster_id: Optional[str] = None
    direct_images: Optional[List[str]] = None
    assignment_type: str = "ipfs"
    repo_pattern: Optional[str] = None
    deadline: Optional[str] = None
    run_container_tests: bool = True
