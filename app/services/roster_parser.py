import io
import re
from dataclasses import dataclass
from typing import List, Optional, Dict, Any, Tuple
import openpyxl
from ..models.roster import Student
from ..core.exceptions import RosterValidationError
from ..core.config import get_settings


ROLL_ALIASES = {
    'roll', 'roll_no', 'roll_number', 'register_number', 'reg_number',
    'reg_no', 'student_id', 'id', 'rollno', 'registration_number',
    'usn', 'matric_no', 'matric_number', 'regd_no', 'enrolment_no', 'enrollment_no',
    's_no', 'sno', 'sl_no', 'slno', 'sr_no', 'srno', 'serial_no', 'serial_number'
}

_SERIAL_FALLBACK_ALIASES = {
    's_no', 'sno', 'sl_no', 'slno', 'sr_no', 'srno', 'serial_no', 'serial_number', 'id'
}

NAME_ALIASES = {
    'name', 'student_name', 'full_name', 'student', 'candidate_name', 'learner_name'
}

IMAGE_ALIASES = {
    'image', 'docker_image', 'repo', 'image_name', 'docker_repo',
    'repository', 'submitted_image', 'docker_img', 'submitted_repo',
    'container_image', 'docker_link', 'docker_url', 'hub_link',
    'image_url', 'docker_hub_link', 'docker_hub_url', 'repo_url',
    'submission', 'docker_submission', 'pull_command', 'docker_pull'
}

USERNAME_ALIASES = {
    'docker_username', 'username', 'docker_user', 'docker_profile',
    'docker_id', 'profile', 'hub_username', 'docker_handle', 'handle',
    'docker_account', 'user_name', 'docker_user_name', 'dockerhub_username',
    'docker_hub_username', 'docker_hub_id', 'docker_hub_profile'
}

TAG_ALIASES = {
    'tag', 'image_tag', 'docker_tag', 'version'
}

_DOCKER_PULL_RE = re.compile(r'^\s*docker\s+pull\s+([^\s]+)', re.IGNORECASE)
_HUB_REPO_URL_RE = re.compile(r'https?://(?:www\.)?hub\.docker\.com/r/([^/\s]+)/([^/\s?#]+)', re.IGNORECASE)
_HUB_LAYERS_URL_RE = re.compile(r'https?://(?:www\.)?hub\.docker\.com/layers/([^/\s]+)/([^/\s]+)/([^/\s?#]+)', re.IGNORECASE)
_HUB_OFFICIAL_URL_RE = re.compile(r'https?://(?:www\.)?hub\.docker\.com/_/([^/\s?#]+)', re.IGNORECASE)
_HUB_USER_URL_RE = re.compile(r'https?://(?:www\.)?hub\.docker\.com/u/([^/\s?#]+)', re.IGNORECASE)
_IMAGE_REF_RE = re.compile(r'^[a-z0-9][a-z0-9._-]{1,40}/[a-z0-9][a-z0-9._-]{0,80}(?::[a-zA-Z0-9._-]{1,40})?$')
_EMAIL_RE = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
_ROLL_VALUE_RE = re.compile(r'^(?=.*\d)(?=.*[A-Za-z])[A-Za-z0-9._/-]{4,30}$')
_USERNAME_TOKEN_RE = re.compile(r'^@?[a-zA-Z0-9][a-zA-Z0-9_-]{1,35}$')


@dataclass
class RosterParseResult:
    students: List[Student]
    columns: List[str]
    column_mapping: Dict[str, Optional[str]]


def _normalize_header(val: Optional[Any]) -> str:
    if val is None:
        return ""
    text = str(val).strip().lower()
    # Replace punctuation/separators with underscore
    clean = re.sub(r'[^a-z0-9]+', '_', text).strip('_')
    return clean


def _stringify_cell(val: Any) -> str:
    if val is None:
        return ""
    return str(val).strip()


_HEADER_SLASH_WORDS = {
    'image', 'repo', 'repository', 'user', 'username', 'docker', 'hub',
    'name', 'roll', 'id', 'tag', 'url', 'link', 'profile', 'account',
    'reg', 'regno', 'rollno', 'submission', 'handle', 'github'
}


def _looks_like_data_value(raw_val: Any) -> bool:
    s = _stringify_cell(raw_val)
    if not s:
        return False
    sl = s.lower()
    if sl.startswith(('http://', 'https://')) or 'hub.docker.com' in sl:
        return True
    if _DOCKER_PULL_RE.match(s) or _EMAIL_RE.match(s):
        return True
    if _IMAGE_REF_RE.match(sl):
        # Do not treat header labels like "Image/Repo" or "User/Handle" as data rows
        parts = re.split(r'[/:]', sl)
        if all(p in _HEADER_SLASH_WORDS for p in parts if p):
            return False
        return True
    if _ROLL_VALUE_RE.match(s):
        # Short header labels like "Col1" or "ID1" shouldn't block a row if other cells are headers
        if re.match(r'^(col|column|id|roll|field|part|q|task)[_-]?\d+$', sl):
            return False
        return True
    return False


def _classify_header(norm: str, raw_val: Any = None) -> Optional[str]:
    if not norm:
        return None
    if raw_val is not None and _looks_like_data_value(raw_val):
        return None
    if norm in ROLL_ALIASES:
        return 'roll'
    if norm in NAME_ALIASES:
        return 'name'
    if norm in TAG_ALIASES:
        return 'tag'
    if norm in USERNAME_ALIASES:
        return 'username'
    if norm in IMAGE_ALIASES:
        return 'image'

    # Tier 2 substring heuristics for out-of-format / verbose headers (e.g. Google Forms exports)
    if any(k in norm for k in ('roll', 'reg_no', 'register_no', 'registration', 'student_id', 'usn', 'matric')):
        return 'roll'
    if 'tag' in norm and 'stage' not in norm and 'timestamp' not in norm:
        return 'tag'
    if any(k in norm for k in ('username', 'user_name', 'docker_user', 'docker_profile', 'hub_user', 'hub_id', 'user_id', 'uname', 'uid', 'handle', 'account')):
        return 'username'
    if any(k in norm for k in ('image', 'docker', 'repo', 'container', 'hub_link', 'hub_url', 'pull', 'submission', 'link', 'url')):
        return 'image'
    if 'name' in norm and not any(bad in norm for bad in ('user', 'image', 'repo', 'file', 'host', 'sheet')):
        return 'name'

    return None


def _extract_docker_ref(raw_val: str, preferred_role: str = 'image') -> Tuple[Optional[str], Optional[str]]:
    """
    Extracts (image_name, docker_username) from arbitrary user-entered formats:
      - 'docker pull user/repo:tag'
      - 'https://hub.docker.com/r/user/repo'
      - 'https://hub.docker.com/u/user'
      - 'https://hub.docker.com/_/ubuntu'
      - 'user/repo:tag' or 'user/repo'
      - '@username' or 'username'
    """
    val = raw_val.strip().strip("'\"")
    if not val:
        return None, None

    # 1. 'docker pull <ref>'
    m_pull = _DOCKER_PULL_RE.match(val)
    if m_pull:
        ref = m_pull.group(1).strip()
        if '/' not in ref and ':' not in ref:
            return f"library/{ref}", None
        return ref, None

    # 2. Docker Hub layers URL
    m_layers = _HUB_LAYERS_URL_RE.search(val)
    if m_layers:
        user, repo, tag = m_layers.group(1), m_layers.group(2), m_layers.group(3)
        return f"{user}/{repo}:{tag}", user

    # 3. Docker Hub /r/user/repo URL (leave tagless so Tag col or Docker Hub latest-tag fallback resolves it)
    m_repo = _HUB_REPO_URL_RE.search(val)
    if m_repo:
        user, repo = m_repo.group(1), m_repo.group(2)
        return f"{user}/{repo}", user

    # 4. Docker Hub official /_/repo URL
    m_off = _HUB_OFFICIAL_URL_RE.search(val)
    if m_off:
        repo = m_off.group(1)
        return f"library/{repo}", None

    # 5. Docker Hub /u/user URL
    m_user = _HUB_USER_URL_RE.search(val)
    if m_user:
        return None, m_user.group(1)

    # Strip any trailing/inline whitespace tokens if someone wrote notes after/before image
    tokens = val.split()
    if len(tokens) > 1:
        for tok in tokens:
            if _IMAGE_REF_RE.match(tok.lower()):
                user_part = tok.split('/')[0] if '/' in tok else None
                return tok, user_part
        first_token = tokens[0]
    else:
        first_token = val

    if preferred_role == 'username':
        handle = first_token.lstrip('@').strip('/')
        if '/' in handle:
            # User actually pasted user/repo inside a username column!
            return handle, handle.split('/')[0]
        return None, handle

    # preferred_role == 'image'
    if '/' in first_token or ':' in first_token:
        user_part = first_token.split('/')[0] if '/' in first_token else None
        return first_token, user_part

    # Single bare token inside an image column (could be official image like 'ubuntu' or username)
    clean_tok = first_token.lstrip('@').strip('/')
    return clean_tok, clean_tok


def _infer_columns_from_content(rows: List[Tuple[Any, ...]], max_cols: int, existing_map: Dict[str, int]) -> Dict[str, int]:
    """
    Infers missing column roles by inspecting actual cell contents across sample rows.
    """
    inferred = dict(existing_map)
    used_cols = set(inferred.values())
    sample_rows = rows[:35]

    col_scores: Dict[int, Dict[str, int]] = {c: {'image': 0, 'username': 0, 'roll': 0, 'name': 0} for c in range(max_cols)}

    for row in sample_rows:
        for c in range(min(len(row), max_cols)):
            if c in used_cols:
                continue
            val = _stringify_cell(row[c])
            if not val:
                continue

            if (_DOCKER_PULL_RE.match(val)
                    or _HUB_REPO_URL_RE.search(val)
                    or _HUB_LAYERS_URL_RE.search(val)
                    or _HUB_OFFICIAL_URL_RE.search(val)
                    or _IMAGE_REF_RE.match(val.lower())):
                col_scores[c]['image'] += 2
            elif _HUB_USER_URL_RE.search(val):
                col_scores[c]['username'] += 2
            elif _EMAIL_RE.match(val):
                # Do not mistake email for username/roll/name
                continue
            elif _ROLL_VALUE_RE.match(val):
                col_scores[c]['roll'] += 1
            elif _USERNAME_TOKEN_RE.match(val) and not val.isdigit():
                col_scores[c]['username'] += 1
            elif ' ' in val and any(ch.isalpha() for ch in val) and not val.lower().startswith('http'):
                col_scores[c]['name'] += 1

    # Assign image if missing and strong Docker image/URL evidence exists
    if 'image' not in inferred:
        best_img_col = max(col_scores.keys(), key=lambda c: col_scores[c]['image'], default=None)
        if best_img_col is not None and col_scores[best_img_col]['image'] > 0:
            inferred['image'] = best_img_col
            used_cols.add(best_img_col)

    # Assign username if neither image nor username matched yet and URL/strong handle evidence exists
    if 'username' not in inferred and 'image' not in inferred:
        best_user_col = max(
            (c for c in col_scores if c not in used_cols),
            key=lambda c: col_scores[c]['username'],
            default=None
        )
        if best_user_col is not None and col_scores[best_user_col]['username'] > 0:
            inferred['username'] = best_user_col
            used_cols.add(best_user_col)

    # Assign roll if missing and roll-like column exists
    if 'roll' not in inferred:
        best_roll_col = max(
            (c for c in col_scores if c not in used_cols),
            key=lambda c: col_scores[c]['roll'],
            default=None
        )
        if best_roll_col is not None and col_scores[best_roll_col]['roll'] > 0:
            inferred['roll'] = best_roll_col
            used_cols.add(best_roll_col)

    # Assign name if missing
    if 'name' not in inferred:
        best_name_col = max(
            (c for c in col_scores if c not in used_cols),
            key=lambda c: col_scores[c]['name'],
            default=None
        )
        if best_name_col is not None and col_scores[best_name_col]['name'] > 0:
            inferred['name'] = best_name_col
            used_cols.add(best_name_col)

    return inferred


def _build_unique_headers(header_row: Optional[Tuple[Any, ...]], max_cols: int) -> List[str]:
    headers: List[str] = []
    seen: Dict[str, int] = {}
    for i in range(max_cols):
        raw = _stringify_cell(header_row[i]) if (header_row and i < len(header_row)) else ""
        base = raw if raw else f"Column {i + 1}"
        count = seen.get(base, 0) + 1
        seen[base] = count
        headers.append(base if count == 1 else f"{base} ({count})")
    return headers


def _parse_sheet_rows(rows: List[Tuple[Any, ...]], max_students: int) -> RosterParseResult:
    non_empty_rows = [r for r in rows if r and any(_stringify_cell(c) != "" for c in r)]
    if not non_empty_rows:
        raise RosterValidationError("Roster sheet is empty.")

    max_cols = max(len(r) for r in non_empty_rows)

    # Search first 25 rows for best header row
    header_idx = -1
    col_map: Dict[str, int] = {}
    best_score = 0

    for idx, row in enumerate(rows[:25]):
        if not row or all(_stringify_cell(c) == "" for c in row):
            continue
        # A row containing URLs, 'user/repo' image refs, or roll IDs is data, not a header row
        if any(_looks_like_data_value(c) for c in row):
            continue
        cur_map: Dict[str, int] = {}
        cur_image_cols: List[int] = []
        for col_i, cell in enumerate(row):
            norm = _normalize_header(cell)
            role = _classify_header(norm, cell)
            if not role:
                continue
            if role == 'image':
                cur_image_cols.append(col_i)
                # Prefer URL/link columns over plain repo-name columns when multiple image columns exist
                if 'image' not in cur_map or any(k in norm for k in ('url', 'link', 'pull')):
                    cur_map['image'] = col_i
            elif role == 'roll':
                if 'roll' not in cur_map or _normalize_header(row[cur_map['roll']]) in _SERIAL_FALLBACK_ALIASES:
                    cur_map['roll'] = col_i
            elif role not in cur_map:
                cur_map[role] = col_i

        # Score header candidate: prioritize having image/username + roll + name
        score = 0
        if 'image' in cur_map or 'username' in cur_map:
            score += 3
        if 'roll' in cur_map:
            score += 2
        if 'name' in cur_map:
            score += 1
        if 'tag' in cur_map:
            score += 1

        if score > best_score and ('image' in cur_map or 'username' in cur_map):
            best_score = score
            header_idx = idx
            col_map = cur_map

    # If headers didn't yield image/username, check if there IS a header row with roll/name
    # and infer the image/username column from data contents; or treat as headerless if row 0 is data.
    if header_idx == -1:
        # Check if row 0 looks like text headers (no image ref / no roll digits)
        first_row = non_empty_rows[0]
        first_row_has_data_pattern = any(_looks_like_data_value(c) for c in first_row)

        if first_row_has_data_pattern:
            # Headerless sheet: data starts immediately at row 0
            data_rows = non_empty_rows
            col_map = _infer_columns_from_content(data_rows, max_cols, {})
            all_headers = _build_unique_headers(None, max_cols)
        else:
            # Skip single-cell title banners at the top and locate the actual table header row
            candidate_row = first_row
            for cand in non_empty_rows[:15]:
                non_blank_cnt = sum(1 for c in cand if _stringify_cell(c) != "")
                if non_blank_cnt >= min(2, max_cols):
                    candidate_row = cand
                    break

            first_idx = rows.index(candidate_row)
            header_row_map: Dict[str, int] = {}
            for col_i, cell in enumerate(candidate_row):
                role = _classify_header(_normalize_header(cell), cell)
                if role and role not in header_row_map:
                    header_row_map[role] = col_i
            data_rows = [r for r in rows[first_idx + 1:] if r and any(_stringify_cell(c) != "" for c in r)]
            col_map = _infer_columns_from_content(data_rows, max_cols, header_row_map)
            if 'image' in col_map or 'username' in col_map:
                header_idx = first_idx
            all_headers = _build_unique_headers(candidate_row, max_cols)
    else:
        data_rows = [r for r in rows[header_idx + 1:] if r and any(_stringify_cell(c) != "" for c in r)]
        col_map = _infer_columns_from_content(data_rows, max_cols, col_map)
        all_headers = _build_unique_headers(rows[header_idx], max_cols)

    # Collect all image-like columns (e.g. both 'Docker Repository Name' and 'Docker Hub Repository URL')
    image_cols: List[int] = []
    if 'image' in col_map:
        image_cols.append(col_map['image'])
    for col_i, h in enumerate(all_headers):
        if _classify_header(_normalize_header(h)) == 'image' and col_i not in image_cols:
            image_cols.append(col_i)

    # Require at least an image or username column (either from header or Docker content inference)
    if 'image' not in col_map and 'username' not in col_map:
        raise RosterValidationError(
            f"Could not detect required columns. Please provide columns for Roll Number and Docker Image (or Docker Username). Detected columns: {all_headers}"
        )

    column_mapping: Dict[str, Optional[str]] = {
        "roll_number": all_headers[col_map['roll']] if 'roll' in col_map and col_map['roll'] < len(all_headers) else None,
        "name": all_headers[col_map['name']] if 'name' in col_map and col_map['name'] < len(all_headers) else None,
        "image_name": all_headers[col_map['image']] if 'image' in col_map and col_map['image'] < len(all_headers) else None,
        "docker_username": all_headers[col_map['username']] if 'username' in col_map and col_map['username'] < len(all_headers) else None,
        "tag": all_headers[col_map['tag']] if 'tag' in col_map and col_map['tag'] < len(all_headers) else None,
    }

    students: List[Student] = []
    seen_rolls = set()

    for row_num, row in enumerate(data_rows, start=1):
        # Capture EVERY column in this row
        extra_cols: Dict[str, Any] = {}
        for col_i in range(max_cols):
            val = row[col_i] if col_i < len(row) else None
            extra_cols[all_headers[col_i]] = _stringify_cell(val)

        roll_raw = row[col_map['roll']] if ('roll' in col_map and col_map['roll'] < len(row)) else None
        image_raw = row[col_map['image']] if ('image' in col_map and col_map['image'] < len(row)) else None
        username_raw = row[col_map['username']] if ('username' in col_map and col_map['username'] < len(row)) else None
        name_raw = row[col_map['name']] if ('name' in col_map and col_map['name'] < len(row)) else None
        tag_raw = row[col_map['tag']] if ('tag' in col_map and col_map['tag'] < len(row)) else None

        roll_str = _stringify_cell(roll_raw)
        name_str = _stringify_cell(name_raw) or None
        tag_str = _stringify_cell(tag_raw)

        # Skip repeated header rows embedded mid-sheet
        if roll_str and _normalize_header(roll_str) in ROLL_ALIASES:
            continue

        # Extract image/username from all image columns, preferring full <user>/<repo> or URL over bare repo name
        img_from_img_col: Optional[str] = None
        user_from_img_col: Optional[str] = None
        for img_c in image_cols:
            raw_cell = _stringify_cell(row[img_c]) if img_c < len(row) else ""
            if not raw_cell:
                continue
            cand_img, cand_user = _extract_docker_ref(raw_cell, preferred_role='image')
            if cand_img:
                # Prefer full namespace/repo over bare repo token
                if img_from_img_col is None or ('/' in cand_img and '/' not in img_from_img_col):
                    img_from_img_col = cand_img
                    user_from_img_col = cand_user

        img_from_user_col, user_from_user_col = (
            _extract_docker_ref(_stringify_cell(username_raw), preferred_role='username')
            if _stringify_cell(username_raw) else (None, None)
        )

        image_str = img_from_img_col or img_from_user_col
        username_str = user_from_user_col or user_from_img_col

        # Combine Docker Hub Username + bare Repository Name (e.g. 'adithyans636' + 'midtermeval' -> 'adithyans636/midtermeval')
        if image_str and '/' not in image_str and user_from_user_col:
            image_str = f"{user_from_user_col}/{image_str}"
            username_str = user_from_user_col

        # Combine separate Tag column if image lacks explicit tag
        if image_str and tag_str and ':' not in image_str.split('/')[-1]:
            image_str = f"{image_str}:{tag_str}"

        # If roll column wasn't present or blank on this row, auto-assign row identifier
        if not roll_str:
            if not (image_str or username_str or name_str):
                continue
            roll_str = f"ROW-{row_num:03d}"

        # Keep every student row even if their submission column is blank, unless neither roll nor any submission exists
        if roll_str in seen_rolls:
            # Make roll unique instead of dropping row silently
            roll_str = f"{roll_str}_{row_num}"
        seen_rolls.add(roll_str)

        students.append(Student(
            roll_number=roll_str,
            name=name_str,
            image_name=image_str,
            docker_username=username_str,
            extra_columns=extra_cols
        ))

        if len(students) >= max_students:
            break

    if not students:
        raise RosterValidationError("No valid student records found in the roster.")

    return RosterParseResult(
        students=students,
        columns=all_headers,
        column_mapping=column_mapping
    )


def parse_roster_with_metadata(upload_bytes: bytes, filename: str) -> RosterParseResult:
    """
    Parses an uploaded Excel workbook in-memory (read_only=True, data_only=True),
    auto-detecting columns across arbitrary sheet layouts and preserving ALL columns.
    """
    settings = get_settings()

    if filename.lower().endswith('.xlsm'):
        raise RosterValidationError("Macro-enabled workbooks (.xlsm) are strictly rejected for security reasons.")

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

    last_error: Optional[RosterValidationError] = None
    try:
        for s_name in sheet_names:
            ws = wb[s_name]
            if hasattr(ws, "reset_dimensions"):
                ws.reset_dimensions()
            rows = list(ws.iter_rows(values_only=True))
            if not rows or all(not r or all(_stringify_cell(c) == "" for c in r) for r in rows):
                continue
            try:
                return _parse_sheet_rows(rows, settings.MAX_STUDENTS)
            except RosterValidationError as e:
                last_error = e
                continue
    finally:
        wb.close()

    if last_error:
        raise last_error
    raise RosterValidationError("Roster sheet is empty.")


def parse_roster_file(upload_bytes: bytes, filename: str) -> List[Student]:
    """
    Backward-compatible helper returning the parsed List[Student].
    """
    return parse_roster_with_metadata(upload_bytes, filename).students
