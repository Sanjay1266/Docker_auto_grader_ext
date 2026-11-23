from typing import Any


DANGEROUS_PREFIXES = ('=', '+', '-', '@', '\t', '\r')


def sanitize_formula(value: Any) -> Any:
    """
    Sanitize text against spreadsheet formula injection (CSV/Excel DDE attacks).
    Prepends a single quote (') if the string begins with any trigger characters:
    '=', '+', '-', '@', '\t', '\r'.
    """
    if isinstance(value, str):
        if value.startswith(DANGEROUS_PREFIXES):
            return f"'{value}"
    return value


def set_safe_cell(cell: Any, value: Any) -> None:
    """
    Assigns sanitized value to an openpyxl cell to prevent formula injection.
    """
    safe_val = sanitize_formula(value)
    cell.value = safe_val
