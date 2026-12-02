from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field, model_validator
from .docker_hub import DockerHubTagMetadata


class ScoringRubric(BaseModel):
    hub_or_pull_marks: float = Field(10.0, ge=0.0, le=100.0, description="Marks for valid Docker Hub image & pull")
    on_time_marks: float = Field(10.0, ge=0.0, le=100.0, description="Marks for on-time submission")
    container_start_marks: float = Field(20.0, ge=0.0, le=100.0, description="Marks for container startup & readiness")
    functional_test_marks: float = Field(60.0, ge=0.0, le=100.0, description="Marks for dynamic functional test assertions")

    @model_validator(mode="after")
    def validate_total_under_100(self):
        total = (
            self.hub_or_pull_marks
            + self.on_time_marks
            + self.container_start_marks
            + self.functional_test_marks
        )
        if round(total, 4) > 100.0:
            raise ValueError(
                f"Total scoring rubric marks ({total}) cannot exceed 100."
            )
        return self

    @property
    def max_total(self) -> float:
        return min(
            round(
                self.hub_or_pull_marks
                + self.on_time_marks
                + self.container_start_marks
                + self.functional_test_marks,
                2,
            ),
            100.0,
        )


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


class CommandLog(BaseModel):
    command: str
    exit_code: Optional[int] = None
    output: str = ""


class TestResult(BaseModel):
    __test__ = False
    image_name: str
    status: str = "PENDING"  # PASS, FAIL, PULL_FAILED, TIMEOUT, ERROR, SKIPPED
    exit_code: Optional[int] = None
    container_cmd: Optional[str] = None
    assigned_ports: Dict[str, str] = {}
    commands_executed: List[CommandLog] = []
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
    extra_columns: Dict[str, Any] = Field(default_factory=dict)
    hub_metadata: Optional[DockerHubTagMetadata] = None
    test_result: Optional[TestResult] = None
    score_breakdown: Dict[str, float] = {}
    final_score: float = 0.0
    verdict: str = "PENDING"  # PASS, FAIL, LATE, INVALID_IMAGE, PULL_FAILED, NO_REPO_FOUND, MISSING_IMAGE, PENDING, RUNNING


class EvaluationJob(BaseModel):
    job_id: str
    roster_id: Optional[str] = None
    assignment_type: str
    repo_pattern: Optional[str] = None
    source_columns: List[str] = Field(default_factory=list)
    scoring_rubric: ScoringRubric = Field(default_factory=ScoringRubric)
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
    scoring_rubric: Optional[ScoringRubric] = None
