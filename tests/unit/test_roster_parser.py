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


def test_parse_out_of_format_excel_preserves_all_columns():
    from app.services.roster_parser import parse_roster_with_metadata

    wb = openpyxl.Workbook()
    ws = wb.active
    # Title banner rows above actual header
    ws.append(["Department of Computer Science - Lab Evaluation"])
    ws.append(["Fall Semester 2026"])
    ws.append([])
    ws.append([
        "Timestamp",
        "Email Address",
        "Student Roll No.",
        "Candidate Full Name",
        "Section",
        "Enter your Docker Hub Repository Link",
        "Container Tag",
        "Remarks"
    ])
    ws.append([
        "2026-12-01 10:00",
        "alice@univ.edu",
        "23CYS001",
        "Alice Walker",
        "A",
        "https://hub.docker.com/r/alice/ipfs-node",
        "v2",
        "Submitted early"
    ])
    ws.append([
        "2026-12-01 11:00",
        "bob@univ.edu",
        "23CYS002",
        "Bob Miller",
        "B",
        "docker pull bob/web-scraper:latest",
        "",
        "Tested locally"
    ])
    buf = io.BytesIO()
    wb.save(buf)

    parsed = parse_roster_with_metadata(buf.getvalue(), "forms_export.xlsx")
    assert len(parsed.columns) == 8
    assert parsed.columns == [
        "Timestamp",
        "Email Address",
        "Student Roll No.",
        "Candidate Full Name",
        "Section",
        "Enter your Docker Hub Repository Link",
        "Container Tag",
        "Remarks",
    ]
    assert len(parsed.students) == 2

    s0 = parsed.students[0]
    assert s0.roll_number == "23CYS001"
    assert s0.name == "Alice Walker"
    assert s0.image_name == "alice/ipfs-node:v2"
    assert s0.extra_columns["Email Address"] == "alice@univ.edu"
    assert s0.extra_columns["Section"] == "A"
    assert s0.extra_columns["Remarks"] == "Submitted early"
    assert len(s0.extra_columns) == 8

    s1 = parsed.students[1]
    assert s1.image_name == "bob/web-scraper:latest"
    assert s1.extra_columns["Section"] == "B"


def test_parse_headerless_excel_auto_infers_columns():
    from app.services.roster_parser import parse_roster_with_metadata

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["CB.SC.U4CYS23001", "Akash Varunn D", "akashdvnn/ipfs-lab:latest", "Batch-1"])
    ws.append(["CB.SC.U4CYS23002", "Anagha B", "https://hub.docker.com/r/4n4gh4/mt_di_ipfs", "Batch-2"])
    buf = io.BytesIO()
    wb.save(buf)

    parsed = parse_roster_with_metadata(buf.getvalue(), "no_headers.xlsx")
    assert len(parsed.columns) == 4
    assert len(parsed.students) == 2
    assert parsed.students[0].roll_number == "CB.SC.U4CYS23001"
    assert parsed.students[0].name == "Akash Varunn D"
    assert parsed.students[0].image_name == "akashdvnn/ipfs-lab:latest"
    assert parsed.students[0].extra_columns["Column 4"] == "Batch-1"
    assert parsed.students[1].image_name == "4n4gh4/mt_di_ipfs"


def test_parse_unlabeled_docker_column_with_content_fallback():
    from app.services.roster_parser import parse_roster_with_metadata

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Sl.No", "Student", "Col_X", "Notes"])
    ws.append(["CS-01", "John Doe", "johndoe/my-app:1.0", "First attempt"])
    ws.append(["CS-02", "Jane Roe", "janeroe/my-app", "Second attempt"])
    buf = io.BytesIO()
    wb.save(buf)

    parsed = parse_roster_with_metadata(buf.getvalue(), "weird_headers.xlsx")
    assert len(parsed.columns) == 4
    assert len(parsed.students) == 2
    assert parsed.students[0].image_name == "johndoe/my-app:1.0"
    assert parsed.students[1].image_name == "janeroe/my-app"
    assert parsed.students[0].extra_columns["Notes"] == "First attempt"


def test_parse_slash_header_and_hub_id_with_banner():
    from app.services.roster_parser import parse_roster_with_metadata

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Class Docker Submissions"])
    ws.append(["ID1", "Student", "Image/Repo", "Extra"])
    ws.append(["23001", "Alice", "alice/ipfs:v1", "OK"])
    ws.append(["23002", "Bob", "Note: bob/ipfs:v2", "Done"])
    buf = io.BytesIO()
    wb.save(buf)

    parsed = parse_roster_with_metadata(buf.getvalue(), "slash_header.xlsx")
    assert parsed.columns == ["ID1", "Student", "Image/Repo", "Extra"]
    assert len(parsed.students) == 2
    assert parsed.students[0].image_name == "alice/ipfs:v1"
    assert parsed.students[1].image_name == "bob/ipfs:v2"
    assert parsed.students[1].extra_columns["Extra"] == "Done"


def test_parse_real_midterm_repositories_file():
    import os
    from app.services.roster_parser import parse_roster_with_metadata

    if os.path.exists("midterm_docker_repositories.xlsx"):
        with open("midterm_docker_repositories.xlsx", "rb") as f:
            content = f.read()
        parsed = parse_roster_with_metadata(content, "midterm_docker_repositories.xlsx")
        assert parsed.columns == ["S no", "Docker Hub Username", "Docker Repository Name", "Docker Hub Repository URL"]
        assert len(parsed.students) == 30
        assert parsed.students[0].roll_number == "1"
        assert parsed.students[0].docker_username == "adithyans636"
        assert parsed.students[0].image_name == "adithyans636/midtermeval"
        assert parsed.students[0].extra_columns["Docker Hub Repository URL"] == "https://hub.docker.com/r/adithyans636/midtermeval"
        assert parsed.students[9].image_name == "vettrivelganappathi/midtermlab_v1.2"
        assert parsed.students[10].image_name == "vettrivelganappathi/midtermlab_v1"
