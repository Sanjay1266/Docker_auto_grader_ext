import io
import re
from typing import List, Optional, Tuple, Dict
import openpyxl
from ..models.roster import Student
from ..core.exceptions import RosterValidationError
from ..core.config import get_settings


ROLL_ALIASES = {
    'roll', 'roll_no', 'roll_number', 'register_number',
    'reg_no', 'student_id', 'id', 'rollno', 'registration_number'
}

NAME_ALIASES = {
    'name', 'student_name', 'full_name', 'student', 'candidate_name'
}

IMAGE_ALIASES = {
    'image', 'docker_image', 'repo', 'image_name',
    'docker_repo', 'repository', 'submitted_image', 'docker_img', 'submitted_repo'
}

USERNAME_ALIASES = {
    'docker_username', 'username', 'docker_user', 'docker_profile',
    'docker_id', 'profile', 'hub_username', 'docker_handle', 'handle',
    'docker_account', 'user_name', 'docker_user_name'
}


def _normalize_header(val: Optional[str]) -> str:
    if not val:
        return ""
    # Strip whitespace, lower case, replace hyphens and spaces with underscores
    clean = re.sub(r'[\s\-]+', '_', str(val).strip().lower())
    return clean


def parse_roster_file(upload_bytes: bytes, filename: str) -> List[Student]:
    """
    Parses an uploaded roster in-memory using openpyxl in read_only, data_only mode.
    Strictly rejects macro files (.xlsm) and enforces file size and student caps.
    """
    settings = get_settings()

    # Reject macro-enabled workbooks
    if filename.lower().endswith('.xlsm'):
        raise RosterValidationError("Macro-enabled workbooks (.xlsm) are strictly rejected for security reasons.")

    # Size check
    max_bytes = settings.MAX_UPLOAD_MB * 1024 * 1024
    if len(upload_bytes) > max_bytes:
        raise RosterValidationError(f"File size exceeds limit of {settings.MAX_UPLOAD_MB}MB.")

    if not upload_bytes:
        raise RosterValidationError("Uploaded file is empty.")

    try:
        wb = openpyxl.load_workbook(io.BytesIO(upload_bytes), read_only=True, data_only=True)
    except Exception as e:
        raise RosterValidationError(f"Failed to open Excel workbook: {str(e)}")

    sheet_names = wb.sheetnames
    if not sheet_names:
        wb.close()
        raise RosterValidationError("Workbook does not contain any sheets.")

    ws = wb[sheet_names[0]]

    rows = list(ws.iter_rows(values_only=True))
    wb.close()

    if not rows:
        raise RosterValidationError("Roster sheet is empty.")

    # Locate header row (check first 5 rows for header aliases)
    header_idx = -1
    col_map: Dict[str, int] = {}

    for idx, row in enumerate(rows[:5]):
        cur_map = {}
        for col_i, cell in enumerate(row):
            norm = _normalize_header(cell)
            if norm in ROLL_ALIASES:
                cur_map['roll'] = col_i
            elif norm in NAME_ALIASES:
                cur_map['name'] = col_i
            elif norm in IMAGE_ALIASES:
                cur_map['image'] = col_i
            elif norm in USERNAME_ALIASES:
                cur_map['username'] = col_i

        if 'roll' in cur_map and ('image' in cur_map or 'username' in cur_map):
            header_idx = idx
            col_map = cur_map
            break

    if header_idx == -1:
        raise RosterValidationError(
            "Could not detect required columns. Please provide columns for Roll Number and Docker Image (or Docker Username)."
        )

    students: List[Student] = []
    seen_rolls = set()

    for row in rows[header_idx + 1:]:
        if not row or all(cell is None or str(cell).strip() == "" for cell in row):
            continue

        roll_val = row[col_map['roll']] if col_map['roll'] < len(row) else None
        image_val = row[col_map['image']] if ('image' in col_map and col_map['image'] < len(row)) else None
        username_val = row[col_map['username']] if ('username' in col_map and col_map['username'] < len(row)) else None
        name_val = row[col_map.get('name')] if ('name' in col_map and col_map['name'] < len(row)) else None

        if not roll_val:
            continue

        roll_str = str(roll_val).strip()
        if not roll_str:
            continue

        image_str = str(image_val).strip() if image_val is not None and str(image_val).strip() else None
        username_str = str(username_val).strip() if username_val is not None and str(username_val).strip() else None

        # If user only specified username, or image without slash
        if not image_str and not username_str:
            continue

        if image_str and not username_str and '/' not in image_str:
            username_str = image_str

        name_str = str(name_val).strip() if name_val is not None else None

        if roll_str in seen_rolls:
            continue
        seen_rolls.add(roll_str)

        students.append(Student(
            roll_number=roll_str,
            name=name_str,
            image_name=image_str,
            docker_username=username_str
        ))

        if len(students) >= settings.MAX_STUDENTS:
            break

    if not students:
        raise RosterValidationError("No valid student records found in the roster.")

    return students
