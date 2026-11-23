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
