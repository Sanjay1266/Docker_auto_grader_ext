import io
import pytest
from fastapi.testclient import TestClient
import openpyxl

from app.main import app


client = TestClient(app)


def _create_roster_file_bytes():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Roll Number", "Student Name", "Docker Image"])
    ws.append(["2026-CS-001", "Alice Walker", "ipfs/go-ipfs:v0.12.0"])
    ws.append(["2026-CS-002", "Bob Smith", "postgres:15-alpine"])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_health_endpoint():
    res = client.get("/api/health")
    assert res.status_code == 200
    data = res.json()
    assert data["status"] == "healthy"


def test_roster_template_download():
    res = client.get("/api/roster/template/download")
    assert res.status_code == 200
    assert "spreadsheetml" in res.headers["content-type"]


def test_upload_roster_and_fetch():
    file_bytes = _create_roster_file_bytes()
    files = {"file": ("students.xlsx", file_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    res = client.post("/api/roster/upload", files=files)
    assert res.status_code == 200
    data = res.json()
    assert "roster_id" in data
    assert data["student_count"] == 2

    # Fetch stored roster
    roster_id = data["roster_id"]
    get_res = client.get(f"/api/roster/{roster_id}")
    assert get_res.status_code == 200
    assert get_res.json()["roster_id"] == roster_id


def test_upload_macro_rejected():
    files = {"file": ("malicious.xlsm", b"evil", "application/vnd.ms-excel.sheet.macroEnabled.12")}
    res = client.post("/api/roster/upload", files=files)
    assert res.status_code == 400
    assert "rejected" in res.json()["detail"].lower()


def test_evaluate_start_and_status_and_report():
    # Test validate-only with direct images
    req = {
        "direct_images": ["library/alpine:latest", "library/busybox:latest"],
        "assignment_type": "ipfs",
        "deadline": "2026-11-20T23:59:00Z",
        "run_container_tests": False
    }
    start_res = client.post("/api/evaluate/validate-only", json=req)
    assert start_res.status_code == 200
    job_id = start_res.json()["job_id"]

    # Poll status
    status_res = client.get(f"/api/jobs/{job_id}/status")
    assert status_res.status_code == 200
    st_data = status_res.json()
    assert st_data["job_id"] == job_id
    assert st_data["total_students"] == 2

    # Fetch logs
    logs_res = client.get(f"/api/jobs/{job_id}/logs")
    assert logs_res.status_code == 200
    assert "logs" in logs_res.json()

    # Download Excel report
    report_res = client.get(f"/api/reports/{job_id}/download")
    assert report_res.status_code == 200
    assert "spreadsheetml" in report_res.headers["content-type"]
    assert len(report_res.content) > 1000


def test_scoring_rubric_validation_rejects_over_100():
    req = {
        "direct_images": ["library/alpine:latest"],
        "assignment_type": "ipfs",
        "run_container_tests": False,
        "scoring_rubric": {
            "hub_or_pull_marks": 20,
            "on_time_marks": 20,
            "container_start_marks": 30,
            "functional_test_marks": 40
        }
    }
    res = client.post("/api/evaluate/start", json=req)
    assert res.status_code == 422


def test_rubric_partial_scoring_and_excel_report_with_commands():
    from app.models.grading import (
        ScoringRubric,
        TestResult,
        TestAssertion,
        CommandLog,
        EvaluationJob,
        StudentEvaluation,
    )
    from app.models.docker_hub import DockerHubTagMetadata
    from app.services.job_coordinator import compute_rubric_score
    from app.services.report_generator import generate_evaluation_excel_report

    rubric = ScoringRubric(
        hub_or_pull_marks=5,
        on_time_marks=15,
        container_start_marks=20,
        functional_test_marks=60,
    )
    hub_meta = DockerHubTagMetadata(
        namespace="student", repository="ipfs", tag="latest", exists=True, is_late=False
    )
    test_res = TestResult(
        image_name="student/ipfs:latest",
        status="FAIL",
        exit_code=0,
        container_cmd="ipfs daemon",
        assigned_ports={"5001/tcp": "55001"},
        commands_executed=[
            CommandLog(command="ipfs version", exit_code=0, output="ipfs version 0.12.0"),
            CommandLog(command="ipfs add /tmp/test.txt", exit_code=1, output="error"),
        ],
        assertions=[
            TestAssertion(name="Image Pull", passed=True),
            TestAssertion(name="Daemon Readiness", passed=True),
            TestAssertion(name="IPFS Version Check", passed=True),
            TestAssertion(name="IPFS Add File", passed=False),
        ],
        stdout="\x1b[32mDaemon is ready\x1b[0m\x00",
        stderr="Failed ipfs add",
    )

    total, breakdown = compute_rubric_score(hub_meta, test_res, rubric, run_container_tests=True)
    # 5 (pull) + 15 (on-time) + 20 (start) + 30 (1/2 functional tests) = 70
    assert total == 70.0
    assert breakdown == {
        "hub_or_pull": 5.0,
        "on_time": 15.0,
        "container_start": 20.0,
        "functional_tests": 30.0,
    }

    job = EvaluationJob(
        job_id="job-rubric-test",
        assignment_type="ipfs",
        scoring_rubric=rubric,
        status="COMPLETED",
        total_students=1,
        processed_students=1,
        created_at="2026-12-02T00:00:00Z",
        results=[
            StudentEvaluation(
                roll_number="2026-001",
                name="Alice",
                image_name="student/ipfs:latest",
                hub_metadata=hub_meta,
                test_result=test_res,
                score_breakdown=breakdown,
                final_score=total,
                verdict="FAIL",
            )
        ],
    )
    stream = generate_evaluation_excel_report(job)
    wb = openpyxl.load_workbook(stream)
    assert "Executive Summary" in wb.sheetnames
    assert "Detailed Results" in wb.sheetnames
    assert "Execution Logs" in wb.sheetnames
    logs_ws = wb["Execution Logs"]
    assert "ipfs daemon" in str(logs_ws["D2"].value)
    assert "$ ipfs version" in str(logs_ws["E2"].value)
    assert "Daemon is ready" in str(logs_ws["G2"].value)
