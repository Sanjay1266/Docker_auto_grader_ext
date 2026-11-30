import io
from typing import Any
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

from ..core.security import set_safe_cell
from ..models.grading import EvaluationJob


def generate_evaluation_excel_report(job: EvaluationJob) -> io.BytesIO:
    """
    Builds a beautifully styled 3-sheet Excel report:
    1. Executive Summary
    2. Detailed Results
    3. Execution Logs
    Neutralizes formula injection via set_safe_cell().
    """
    wb = openpyxl.Workbook()
    # Remove default sheet
    wb.remove(wb.active)

    # Styles
    navy_fill = PatternFill(start_color="1F4E79", end_color="1F4E79", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    title_font = Font(name="Calibri", size=15, bold=True, color="1F4E79")
    bold_font = Font(name="Calibri", size=11, bold=True)
    regular_font = Font(name="Calibri", size=10)
    center_align = Alignment(horizontal="center", vertical="center")
    left_align = Alignment(horizontal="left", vertical="center")
    wrap_align = Alignment(horizontal="left", vertical="top", wrap_text=True)

    pass_fill = PatternFill(start_color="E2F0D9", end_color="E2F0D9", fill_type="solid")
    pass_font = Font(name="Calibri", size=10, bold=True, color="385723")

    fail_fill = PatternFill(start_color="FCE4D6", end_color="FCE4D6", fill_type="solid")
    fail_font = Font(name="Calibri", size=10, bold=True, color="C65911")

    warn_fill = PatternFill(start_color="FFF2CC", end_color="FFF2CC", fill_type="solid")
    warn_font = Font(name="Calibri", size=10, bold=True, color="833C0C")

    thin_border = Border(
        left=Side(style="thin", color="D3D3D3"),
        right=Side(style="thin", color="D3D3D3"),
        top=Side(style="thin", color="D3D3D3"),
        bottom=Side(style="thin", color="D3D3D3")
    )

    # Calculate statistics
    total = len(job.results)
    valid_images = sum(1 for r in job.results if r.hub_metadata and r.hub_metadata.exists)
    missing_images = total - valid_images
    on_time = sum(1 for r in job.results if r.hub_metadata and r.hub_metadata.exists and not r.hub_metadata.is_late)
    late = sum(1 for r in job.results if r.hub_metadata and r.hub_metadata.exists and r.hub_metadata.is_late)
    passed_tests = sum(1 for r in job.results if "PASS" in r.verdict)
    failed_tests = total - passed_tests
    pass_rate = round((passed_tests / total * 100.0), 1) if total > 0 else 0.0

    # ----------------------------------------------------
    # SHEET 1: Executive Summary
    # ----------------------------------------------------
    ws1 = wb.create_sheet(title="Executive Summary")
    ws1.views.sheetView[0].showGridLines = True

    ws1.cell(row=2, column=2, value="Unified Docker Auto-Grader - Evaluation Summary").font = title_font

    meta_info = [
        ("Job ID", job.job_id),
        ("Assignment Type", job.assignment_type.upper()),
        ("Job Status", job.status),
        ("Evaluated At", job.completed_at or job.created_at),
        ("Total Submissions", total),
    ]
    for idx, (lbl, val) in enumerate(meta_info, start=4):
        c_lbl = ws1.cell(row=idx, column=2)
        set_safe_cell(c_lbl, lbl)
        c_lbl.font = bold_font
        c_val = ws1.cell(row=idx, column=3)
        set_safe_cell(c_val, val)
        c_val.font = regular_font

    # KPI Block Header
    ws1.cell(row=10, column=2, value="Key Performance Indicators (KPIs)").font = Font(name="Calibri", size=12, bold=True, color="1F4E79")

    kpi_headers = ["Metric", "Count / Value", "Proportion (%)"]
    for c_idx, h in enumerate(kpi_headers, start=2):
        cell = ws1.cell(row=11, column=c_idx)
        set_safe_cell(cell, h)
        cell.fill = navy_fill
        cell.font = header_font
        cell.alignment = center_align

    kpi_data = [
        ("Total Submissions Evaluated", total, 100.0),
        ("Valid Docker Hub Images", valid_images, round((valid_images / total * 100), 1) if total else 0.0),
        ("Invalid / Missing Images", missing_images, round((missing_images / total * 100), 1) if total else 0.0),
        ("On-Time Submissions", on_time, round((on_time / total * 100), 1) if total else 0.0),
        ("Late Submissions", late, round((late / total * 100), 1) if total else 0.0),
        ("Passing Submissions (Final)", passed_tests, pass_rate),
        ("Failing / Rejected Submissions", failed_tests, round(100.0 - pass_rate, 1)),
    ]

    for r_idx, (metric, count_val, pct) in enumerate(kpi_data, start=12):
        fill = PatternFill(start_color="F9FAFB" if r_idx % 2 == 0 else "FFFFFF", fill_type="solid")
        c1 = ws1.cell(row=r_idx, column=2)
        set_safe_cell(c1, metric)
        c1.font = regular_font
        c1.fill = fill
        c1.border = thin_border

        c2 = ws1.cell(row=r_idx, column=3)
        set_safe_cell(c2, count_val)
        c2.font = bold_font
        c2.alignment = center_align
        c2.fill = fill
        c2.border = thin_border

        c3 = ws1.cell(row=r_idx, column=4)
        set_safe_cell(c3, f"{pct}%")
        c3.font = regular_font
        c3.alignment = center_align
        c3.fill = fill
        c3.border = thin_border

    ws1.column_dimensions["B"].width = 35
    ws1.column_dimensions["C"].width = 20
    ws1.column_dimensions["D"].width = 20

    # ----------------------------------------------------
    # SHEET 2: Detailed Results
    # ----------------------------------------------------
    ws2 = wb.create_sheet(title="Detailed Results")
    ws2.views.sheetView[0].showGridLines = True
    ws2.freeze_panes = "A2"

    headers_2 = [
        "Roll Number",
        "Student Name",
        "Docker Image",
        "Tag",
        "Digest",
        "Last Pushed (UTC)",
        "Deadline Status",
        "Lateness (Mins)",
        "Container Test",
        "Exit Code",
        "Score",
        "Verdict"
    ]

    for col_idx, h_text in enumerate(headers_2, start=1):
        cell = ws2.cell(row=1, column=col_idx)
        set_safe_cell(cell, h_text)
        cell.fill = navy_fill
        cell.font = header_font
        cell.alignment = center_align

    for row_idx, res in enumerate(job.results, start=2):
        meta = res.hub_metadata
        test = res.test_result

        # Determine deadline label
        if not meta or not meta.exists:
            deadline_status = "N/A"
            lateness_mins = 0.0
            last_pushed = "N/A"
            digest_str = "N/A"
            tag_str = "N/A"
        else:
            deadline_status = "LATE" if meta.is_late else "ON TIME"
            lateness_mins = meta.lateness_minutes or 0.0
            last_pushed = meta.last_pushed or "N/A"
            digest_str = (meta.digest[:19] + "...") if meta.digest and len(meta.digest) > 19 else (meta.digest or "N/A")
            tag_str = meta.tag

        test_status = test.status if test else "SKIPPED"
        exit_code_str = str(test.exit_code) if test and test.exit_code is not None else "-"

        image_display = res.image_name
        if not image_display and res.docker_username:
            image_display = f"{res.docker_username} (unresolved)"
        elif not image_display:
            image_display = "N/A"

        row_values = [
            res.roll_number,
            res.name or "N/A",
            image_display,
            tag_str,
            digest_str,
            last_pushed,
            deadline_status,
            lateness_mins,
            test_status,
            exit_code_str,
            res.final_score,
            res.verdict
        ]

        zebra_fill = PatternFill(start_color="F9FAFB" if row_idx % 2 == 0 else "FFFFFF", fill_type="solid")

        for col_idx, val in enumerate(row_values, start=1):
            cell = ws2.cell(row=row_idx, column=col_idx)
            set_safe_cell(cell, val)
            cell.font = regular_font
            cell.border = thin_border
            cell.fill = zebra_fill
            cell.alignment = left_align

            # Centering for specific columns
            if col_idx in [1, 4, 7, 8, 9, 10, 11, 12]:
                cell.alignment = center_align

            # Verdict badge styling
            if col_idx == 12:
                if "PASS" in str(val):
                    cell.fill = pass_fill
                    cell.font = pass_font
                elif "LATE" in str(val):
                    cell.fill = warn_fill
                    cell.font = warn_font
                elif any(bad in str(val) for bad in ["FAIL", "INVALID", "PULL_FAILED", "ERROR"]):
                    cell.fill = fail_fill
                    cell.font = fail_font

    # Auto column width for Sheet 2
    for col in ws2.columns:
        max_len = 0
        col_letter = get_column_letter(col[0].column)
        for cell in col:
            val_str = str(cell.value or "")
            if len(val_str) > max_len:
                max_len = len(val_str)
        ws2.column_dimensions[col_letter].width = max(max_len + 3, 12)

    # ----------------------------------------------------
    # SHEET 3: Execution Logs
    # ----------------------------------------------------
    ws3 = wb.create_sheet(title="Execution Logs")
    ws3.views.sheetView[0].showGridLines = True
    ws3.freeze_panes = "A2"

    headers_3 = [
        "Roll Number",
        "Docker Image",
        "Final Verdict",
        "Assertions & Checks",
        "Stdout Logs",
        "Stderr / Error Message"
    ]

    for col_idx, h_text in enumerate(headers_3, start=1):
        cell = ws3.cell(row=1, column=col_idx)
        set_safe_cell(cell, h_text)
        cell.fill = navy_fill
        cell.font = header_font
        cell.alignment = center_align

    for row_idx, res in enumerate(job.results, start=2):
        zebra_fill = PatternFill(start_color="F9FAFB" if row_idx % 2 == 0 else "FFFFFF", fill_type="solid")
        test = res.test_result

        # Assertions string
        assertions_summary = ""
        if test and test.assertions:
            assertions_summary = "\n".join(
                f"[{'PASS' if a.passed else 'FAIL'}] {a.name}: {a.details or ''}"
                for a in test.assertions
            )
        elif res.hub_metadata and not res.hub_metadata.exists:
            assertions_summary = f"[FAIL] Docker Hub: {res.hub_metadata.error or 'Repository/tag not found'}"

        stdout_val = (test.stdout[:1500] + "\n...[truncated]") if (test and len(test.stdout) > 1500) else (test.stdout if test else "")
        stderr_val = test.stderr if test else (res.hub_metadata.error if (res.hub_metadata and res.hub_metadata.error) else "")

        log_values = [
            res.roll_number,
            res.image_name,
            res.verdict,
            assertions_summary,
            stdout_val,
            stderr_val
        ]

        for col_idx, val in enumerate(log_values, start=1):
            cell = ws3.cell(row=row_idx, column=col_idx)
            set_safe_cell(cell, val)
            cell.font = regular_font
            cell.border = thin_border
            cell.fill = zebra_fill
            cell.alignment = wrap_align if col_idx in [4, 5, 6] else left_align

    ws3.column_dimensions["A"].width = 18
    ws3.column_dimensions["B"].width = 30
    ws3.column_dimensions["C"].width = 18
    ws3.column_dimensions["D"].width = 40
    ws3.column_dimensions["E"].width = 50
    ws3.column_dimensions["F"].width = 40

    stream = io.BytesIO()
    wb.save(stream)
    stream.seek(0)
    return stream
