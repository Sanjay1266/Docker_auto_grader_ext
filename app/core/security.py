import re
from typing import Any


DANGEROUS_PREFIXES = ('=', '+', '-', '@', '\t', '\r')
EXCEL_MAX_CELL_CHARS = 32000

# Match ANSI/VT100 escape sequences (e.g. color codes from container logs)
_ANSI_ESCAPE_RE = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')
# Match XML 1.0 illegal control chars (openpyxl IllegalCharacterError), keeping \t (0x09), \n (0x0A), \r (0x0D)
_ILLEGAL_XML_CHARS_RE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]')


def sanitize_excel_text(value: str) -> str:
    """
    Remove ANSI escape codes and illegal XML control characters that cause openpyxl
    IllegalCharacterError during .xlsx export, and clamp length to Excel's cell limit.
    """
    cleaned = _ANSI_ESCAPE_RE.sub('', value)
    cleaned = _ILLEGAL_XML_CHARS_RE.sub('', cleaned)
    if len(cleaned) > EXCEL_MAX_CELL_CHARS:
        cleaned = cleaned[:EXCEL_MAX_CELL_CHARS] + "\n...[truncated]"
    return cleaned


def sanitize_formula(value: Any) -> Any:
    """
    Sanitize text against spreadsheet formula injection (CSV/Excel DDE attacks)
    and strip illegal XML/ANSI control characters for openpyxl safety.
    Prepends a single quote (') if the string begins with any trigger characters:
    '=', '+', '-', '@', '\t', '\r'.
    """
    if isinstance(value, str):
        cleaned = sanitize_excel_text(value)
        if cleaned.startswith(DANGEROUS_PREFIXES):
            return f"'{cleaned}"
        return cleaned
    return value


def set_safe_cell(cell: Any, value: Any) -> None:
    """
    Assigns sanitized value to an openpyxl cell to prevent formula injection
    and IllegalCharacterError.
    """
    safe_val = sanitize_formula(value)
    cell.value = safe_val
