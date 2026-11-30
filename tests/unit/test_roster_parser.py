import io
import pytest
import openpyxl
from app.services.roster_parser import parse_roster_file
from app.core.exceptions import RosterValidationError


def _create_test_xlsx(headers, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_parse_valid_roster():
    headers = ["Roll Number", "Student Name", "Docker Image"]
    rows = [
        ["2026-CS-001", "Alice", "ipfs/go-ipfs:v0.12.0"],
        ["2026-CS-002", "Bob", "postgres:15-alpine"]
    ]
    data = _create_test_xlsx(headers, rows)
    students = parse_roster_file(data, "roster.xlsx")

    assert len(students) == 2
    assert students[0].roll_number == "2026-CS-001"
    assert students[0].name == "Alice"
    assert students[0].image_name == "ipfs/go-ipfs:v0.12.0"
    assert students[1].roll_number == "2026-CS-002"


def test_parse_roster_with_header_aliases():
    headers = ["reg_no", "full_name", "repo"]
    rows = [
        ["REG-99", "Charlie", "redis:alpine"]
    ]
    data = _create_test_xlsx(headers, rows)
    students = parse_roster_file(data, "class.xlsx")

    assert len(students) == 1
    assert students[0].roll_number == "REG-99"
    assert students[0].image_name == "redis:alpine"


def test_reject_xlsm_macro_file():
    data = b"dummy content"
    with pytest.raises(RosterValidationError) as exc_info:
        parse_roster_file(data, "malicious_roster.xlsm")
    assert "Macro-enabled workbooks (.xlsm) are strictly rejected" in str(exc_info.value)


def test_missing_required_headers():
    headers = ["Course", "Department", "Semester"]
    rows = [["CS101", "Computer Science", "Fall 2026"]]
    data = _create_test_xlsx(headers, rows)

    with pytest.raises(RosterValidationError) as exc_info:
        parse_roster_file(data, "invalid_headers.xlsx")
    assert "Could not detect required columns" in str(exc_info.value)


def test_empty_workbook():
    wb = openpyxl.Workbook()
    ws = wb.active
    buf = io.BytesIO()
    wb.save(buf)

    with pytest.raises(RosterValidationError) as exc_info:
        parse_roster_file(buf.getvalue(), "empty.xlsx")
    assert "empty" in str(exc_info.value).lower()


def test_parse_roster_with_docker_username_column():
    headers = ["Roll No", "Name", "Docker Username"]
    rows = [
        ["CB.SC.U4CYS23001", "Akash Varunn D", "akashdvnn"],
        ["CB.SC.U4CYS23002", "Anagha B Prasanth", "4n4gh4"]
    ]
    data = _create_test_xlsx(headers, rows)
    students = parse_roster_file(data, "docker_profile.xlsx")

    assert len(students) == 2
    assert students[0].roll_number == "CB.SC.U4CYS23001"
    assert students[0].docker_username == "akashdvnn"
    assert students[0].image_name is None
    assert students[1].docker_username == "4n4gh4"


def test_parse_real_docker_profile_file():
    import os
    if os.path.exists("docker_profile.xlsx"):
        with open("docker_profile.xlsx", "rb") as f:
            content = f.read()
        students = parse_roster_file(content, "docker_profile.xlsx")
        assert len(students) >= 50
        assert students[0].docker_username is not None
