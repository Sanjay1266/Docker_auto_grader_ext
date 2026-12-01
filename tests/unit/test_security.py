import pytest
import openpyxl
from app.core.security import sanitize_formula, set_safe_cell


def test_sanitize_formula_dangerous_prefixes():
    # Test '=' prefix (formula / command injection)
    assert sanitize_formula("=1+1") == "'=1+1"
    assert sanitize_formula("=cmd|' /C calc'!A0") == "'=cmd|' /C calc'!A0"

    # Test '+' prefix
    assert sanitize_formula("+1234") == "'+1234"

    # Test '-' prefix
    assert sanitize_formula("-5+2") == "'-5+2"

    # Test '@' prefix
    assert sanitize_formula("@SUM(A1:A10)") == "'@SUM(A1:A10)"

    # Test tab '\t' and carriage return '\r'
    assert sanitize_formula("\tpayload") == "'\tpayload"
    assert sanitize_formula("\rpayload") == "'\rpayload"


def test_sanitize_formula_safe_values():
    assert sanitize_formula("Alice") == "Alice"
    assert sanitize_formula("ipfs/go-ipfs:v0.12.0") == "ipfs/go-ipfs:v0.12.0"
    assert sanitize_formula(1234) == 1234
    assert sanitize_formula(99.5) == 99.5
    assert sanitize_formula(None) is None
    assert sanitize_formula(True) is True


def test_set_safe_cell_openpyxl():
    wb = openpyxl.Workbook()
    ws = wb.active
    cell1 = ws.cell(row=1, column=1)
    cell2 = ws.cell(row=1, column=2)
    cell3 = ws.cell(row=1, column=3)

    set_safe_cell(cell1, "=SUM(A1:A5)")
    set_safe_cell(cell2, "Normal Student Name")
    set_safe_cell(cell3, 100)

    assert cell1.value == "'=SUM(A1:A5)"
    assert cell2.value == "Normal Student Name"
    assert cell3.value == 100


def test_sanitize_strips_ansi_and_illegal_xml_chars():
    wb = openpyxl.Workbook()
    ws = wb.active
    cell = ws.cell(row=1, column=1)

    dirty_log = "\x1b[32mIPFS started\x1b[0m\x00\x07\x08\nNext line"
    set_safe_cell(cell, dirty_log)
    assert cell.value == "IPFS started\nNext line"

    # Saving to BytesIO must succeed without openpyxl IllegalCharacterError
    import io
    buf = io.BytesIO()
    wb.save(buf)
    assert len(buf.getvalue()) > 0
