"""
TULT & EOD XLSX Report Generators — openpyxl-based spreadsheets.

Provides three styled XLSX reports for distribution accounting:
  1. generate_tult_receivable_xlsx  — Distribution Payable JE
  2. generate_tult_settlement_xlsx  — Cash Settlement JE
  3. generate_eod_xlsx              — End-of-Day Reconciliation
"""
import os
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import (
    Font, PatternFill, Alignment, Border, Side, numbers,
)

from dist_core._report_tult import _is_gp_je_line


# ── Shared style constants ──────────────────────────────────────────────────

_DARK_BG = PatternFill(start_color="0f172a", end_color="0f172a", fill_type="solid")
_WHITE_BOLD = Font(bold=True, color="FFFFFF", size=11)
_WHITE_NORMAL = Font(color="FFFFFF", size=10)
_HEADER_ALIGN = Alignment(horizontal="center", vertical="center", wrap_text=True)

_THIN_BORDER = Border(
    left=Side(style="thin", color="E2E8F0"),
    right=Side(style="thin", color="E2E8F0"),
    top=Side(style="thin", color="E2E8F0"),
    bottom=Side(style="thin", color="E2E8F0"),
)
_TOTALS_BORDER = Border(
    top=Side(style="medium", color="0f172a"),
    bottom=Side(style="thin", color="E2E8F0"),
    left=Side(style="thin", color="E2E8F0"),
    right=Side(style="thin", color="E2E8F0"),
)

_DEBIT_FONT = Font(color="1e40af", size=10)
_CREDIT_FONT = Font(color="15803d", size=10)
_BOLD_FONT = Font(bold=True, size=10)
_NORMAL_FONT = Font(size=10)
_MONETARY_FMT = '$#,##0.00'

_SETTLED_FILL = PatternFill(start_color="dcfce7", end_color="dcfce7", fill_type="solid")
_PENDING_FILL = PatternFill(start_color="fffbeb", end_color="fffbeb", fill_type="solid")
_RETURNED_FILL = PatternFill(start_color="fef2f2", end_color="fef2f2", fill_type="solid")
_RED_FONT = Font(color="dc2626", size=10)
_GREEN_FONT = Font(color="15803d", size=10)

_STATUS_FILLS = {
    "SETTLED": _SETTLED_FILL,
    "PENDING": _PENDING_FILL,
    "RETURNED": _RETURNED_FILL,
    "FAILED": _RETURNED_FILL,
}


# ── Shared helpers ──────────────────────────────────────────────────────────

def _apply_header_row(ws, row, headers):
    """Write a dark-background header row and set column widths."""
    for col_idx, (label, width) in enumerate(headers, start=1):
        cell = ws.cell(row=row, column=col_idx, value=label)
        cell.font = _WHITE_BOLD
        cell.fill = _DARK_BG
        cell.alignment = _HEADER_ALIGN
        cell.border = _THIN_BORDER
        ws.column_dimensions[cell.column_letter].width = width


def _write_title_block(ws, lines):
    """Write title lines into the first rows, merged across the sheet."""
    for row_idx, (text, font) in enumerate(lines, start=1):
        cell = ws.cell(row=row_idx, column=1, value=text)
        cell.font = font
        cell.alignment = Alignment(horizontal="left", vertical="center")


def _write_footer(ws, row, max_col, audit_hash, gen_ts):
    """Write audit-hash and timestamp footer."""
    footer_font = Font(italic=True, color="94a3b8", size=9)
    ts_cell = ws.cell(row=row, column=1,
                      value=f"Generated: {gen_ts}")
    ts_cell.font = footer_font
    if audit_hash:
        ah_cell = ws.cell(row=row + 1, column=1,
                          value=f"Audit Hash: {audit_hash}")
        ah_cell.font = footer_font


def _apply_data_border(ws, row, col_start, col_end):
    """Apply thin borders to a range of cells in a row."""
    for c in range(col_start, col_end + 1):
        ws.cell(row=row, column=c).border = _THIN_BORDER


# ============================================================================
# 1. Distribution Payable JE
# ============================================================================

def generate_tult_receivable_xlsx(dist_id, fund_name, distribution_type,
                                  je_lines, je_totals, value_date,
                                  output_path, audit_hash=None, *, show_gp=False):
    """
    Generate a TULT Distribution Payable Journal Entry XLSX workbook.

    Args:
        dist_id:           Distribution run ID
        fund_name:         Human-readable fund name
        distribution_type: "waterfall" or "roc"
        je_lines:          list of dicts with keys:
                             line, account_code, account_name,
                             debit, credit, reference, memo
        je_totals:         dict with total_debit, total_credit
        value_date:        Value / effective date string
        output_path:       Where to write the XLSX file
        audit_hash:        Optional audit-log hash
    Returns:
        output_path
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    gen = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = je_lines or []
    totals = je_totals or {}

    # GP redaction: drop GP payable credit lines + matching debit legs and recompute
    # the displayed totals from only the shown LP-facing lines so the JE still foots.
    if not show_gp:
        lines = [ln for ln in lines if not _is_gp_je_line(ln)]
        totals = {
            "total_debit": sum(float(ln.get("debit", 0) or 0) for ln in lines),
            "total_credit": sum(float(ln.get("credit", 0) or 0) for ln in lines),
        }

    wb = Workbook()
    ws = wb.active
    ws.title = "Distribution JE"

    # ── Title block ──
    _write_title_block(ws, [
        (fund_name, Font(bold=True, size=14, color="0f172a")),
        ("Distribution Payable — TULT Format", Font(bold=True, size=12, color="475569")),
        (f"Dist ID: {dist_id}    Value Date: {value_date}", _NORMAL_FONT),
    ])

    # ── Column headers (row 5) ──
    header_row = 5
    headers = [
        ("Line", 8),
        ("Account Code", 15),
        ("Account Name", 25),
        ("Debit", 18),
        ("Credit", 18),
        ("Reference", 20),
        ("Memo", 30),
    ]
    _apply_header_row(ws, header_row, headers)
    ws.freeze_panes = f"A{header_row + 1}"

    # ── Data rows ──
    data_start = header_row + 1
    for idx, ln in enumerate(lines):
        r = data_start + idx
        ws.cell(row=r, column=1, value=ln.get("line")).font = _NORMAL_FONT
        ws.cell(row=r, column=2, value=ln.get("account_code")).font = _NORMAL_FONT
        ws.cell(row=r, column=3, value=ln.get("account_name")).font = _NORMAL_FONT

        debit = ln.get("debit")
        credit = ln.get("credit")

        dc = ws.cell(row=r, column=4)
        if debit is not None:
            dc.value = float(debit)
            dc.font = _DEBIT_FONT
            dc.number_format = _MONETARY_FMT
        # else leave blank

        cc = ws.cell(row=r, column=5)
        if credit is not None:
            cc.value = float(credit)
            cc.font = _CREDIT_FONT
            cc.number_format = _MONETARY_FMT
        # else leave blank

        ws.cell(row=r, column=6, value=ln.get("reference", "")).font = _NORMAL_FONT
        ws.cell(row=r, column=7, value=ln.get("memo", "")).font = _NORMAL_FONT
        _apply_data_border(ws, r, 1, 7)

    # ── Totals row ──
    totals_row = data_start + len(lines)
    ws.cell(row=totals_row, column=3, value="TOTALS").font = _BOLD_FONT

    td = ws.cell(row=totals_row, column=4,
                 value=float(totals.get("total_debit", 0)))
    td.font = Font(bold=True, color="1e40af", size=10)
    td.number_format = _MONETARY_FMT

    tc = ws.cell(row=totals_row, column=5,
                 value=float(totals.get("total_credit", 0)))
    tc.font = Font(bold=True, color="15803d", size=10)
    tc.number_format = _MONETARY_FMT

    for c in range(1, 8):
        ws.cell(row=totals_row, column=c).border = _TOTALS_BORDER

    # ── Footer ──
    _write_footer(ws, totals_row + 2, 7, audit_hash, gen)

    wb.save(output_path)
    return output_path


# ============================================================================
# 2. Cash Settlement JE
# ============================================================================

def generate_tult_settlement_xlsx(dist_id, fund_name, settlement_lines,
                                   settlement_totals, settlement_date,
                                   output_path, audit_hash=None, *, show_gp=False):
    """
    Generate a TULT Cash Settlement Journal Entry XLSX workbook.

    Args:
        dist_id:            Distribution run ID
        fund_name:          Human-readable fund name
        settlement_lines:   list of dicts with keys:
                              line, account_code, account_name,
                              debit, credit, lp_name, wire_ref,
                              status, reference, memo
        settlement_totals:  dict with total_debit, total_credit
        settlement_date:    Cash settlement / wire date string
        output_path:        Where to write the XLSX file
        audit_hash:         Optional audit-log hash
    Returns:
        output_path
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    gen = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = settlement_lines or []
    totals = settlement_totals or {}

    # GP redaction: drop any GP-facing settlement legs and recompute displayed
    # totals from only the shown lines unless show_gp=True.
    if not show_gp:
        lines = [ln for ln in lines if not _is_gp_je_line(ln)]
        totals = {
            "total_debit": sum(float(ln.get("debit", 0) or 0) for ln in lines),
            "total_credit": sum(float(ln.get("credit", 0) or 0) for ln in lines),
        }

    wb = Workbook()
    ws = wb.active
    ws.title = "Settlement JE"

    # ── Title block ──
    _write_title_block(ws, [
        (fund_name, Font(bold=True, size=14, color="0f172a")),
        ("Cash Settlement — TULT Format", Font(bold=True, size=12, color="475569")),
        (f"Dist ID: {dist_id}    Settlement Date: {settlement_date}", _NORMAL_FONT),
    ])

    # ── Column headers (row 5) ──
    header_row = 5
    headers = [
        ("Line", 8),
        ("Account Code", 15),
        ("Account Name", 25),
        ("Debit", 18),
        ("Credit", 18),
        ("LP Name", 25),
        ("Wire Ref", 20),
        ("Status", 12),
        ("Reference", 20),
        ("Memo", 30),
    ]
    _apply_header_row(ws, header_row, headers)
    ws.freeze_panes = f"A{header_row + 1}"

    # ── Data rows ──
    data_start = header_row + 1
    num_cols = len(headers)

    for idx, ln in enumerate(lines):
        r = data_start + idx
        ws.cell(row=r, column=1, value=ln.get("line")).font = _NORMAL_FONT
        ws.cell(row=r, column=2, value=ln.get("account_code")).font = _NORMAL_FONT
        ws.cell(row=r, column=3, value=ln.get("account_name")).font = _NORMAL_FONT

        debit = ln.get("debit")
        credit = ln.get("credit")

        dc = ws.cell(row=r, column=4)
        if debit is not None:
            dc.value = float(debit)
            dc.font = _DEBIT_FONT
            dc.number_format = _MONETARY_FMT

        cc = ws.cell(row=r, column=5)
        if credit is not None:
            cc.value = float(credit)
            cc.font = _CREDIT_FONT
            cc.number_format = _MONETARY_FMT

        ws.cell(row=r, column=6, value=ln.get("lp_name", "")).font = _NORMAL_FONT
        ws.cell(row=r, column=7, value=ln.get("wire_ref", "")).font = _NORMAL_FONT

        # Status cell with color coding
        status_val = str(ln.get("status", "")).upper()
        status_cell = ws.cell(row=r, column=8, value=status_val)
        status_cell.font = _BOLD_FONT
        status_fill = _STATUS_FILLS.get(status_val)
        if status_fill:
            status_cell.fill = status_fill

        ws.cell(row=r, column=9, value=ln.get("reference", "")).font = _NORMAL_FONT
        ws.cell(row=r, column=10, value=ln.get("memo", "")).font = _NORMAL_FONT
        _apply_data_border(ws, r, 1, num_cols)

    # ── Totals row ──
    totals_row = data_start + len(lines)
    ws.cell(row=totals_row, column=3, value="TOTALS").font = _BOLD_FONT

    td = ws.cell(row=totals_row, column=4,
                 value=float(totals.get("total_debit", 0)))
    td.font = Font(bold=True, color="1e40af", size=10)
    td.number_format = _MONETARY_FMT

    tc = ws.cell(row=totals_row, column=5,
                 value=float(totals.get("total_credit", 0)))
    tc.font = Font(bold=True, color="15803d", size=10)
    tc.number_format = _MONETARY_FMT

    for c in range(1, num_cols + 1):
        ws.cell(row=totals_row, column=c).border = _TOTALS_BORDER

    # ── Footer ──
    _write_footer(ws, totals_row + 2, num_cols, audit_hash, gen)

    wb.save(output_path)
    return output_path


# ============================================================================
# 3. End-of-Day Reconciliation
# ============================================================================

def generate_eod_xlsx(dist_id, fund_name, report_date, lp_statuses,
                      summary, output_path, audit_hash=None, *, show_gp=False):
    """
    Generate an End-of-Day Reconciliation XLSX workbook.

    Args:
        dist_id:       Distribution ID
        fund_name:     Fund legal name
        report_date:   Date string for the EOD report
        lp_statuses:   list of dicts with keys:
                         lp_name, expected_amount, settled_amount,
                         wire_ref, settlement_date, status
        summary:       dict with keys:
                         total_expected, total_settled,
                         total_pending, settlement_rate
        output_path:   Where to write the XLSX file
        audit_hash:    Optional audit-log hash
    Returns:
        output_path
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    gen = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    statuses = lp_statuses or []
    sm = summary or {}

    wb = Workbook()
    ws = wb.active
    ws.title = "EOD Reconciliation"

    # ── Title block ──
    _write_title_block(ws, [
        (fund_name, Font(bold=True, size=14, color="0f172a")),
        ("End-of-Day Settlement Report", Font(bold=True, size=12, color="475569")),
        (f"Dist ID: {dist_id}    Report Date: {report_date}", _NORMAL_FONT),
    ])

    # ── Summary section (rows 5-8) ──
    summary_label_font = Font(bold=True, size=10, color="475569")
    summary_value_font = Font(bold=True, size=11, color="0f172a")

    total_expected = float(sm.get("total_expected", 0))
    total_settled = float(sm.get("total_settled", 0))
    total_pending = float(sm.get("total_pending", 0))
    settlement_rate = float(sm.get("settlement_rate", 0))

    summary_items = [
        ("Total Expected:", total_expected, _MONETARY_FMT),
        ("Total Settled:", total_settled, _MONETARY_FMT),
        ("Pending:", total_pending, _MONETARY_FMT),
        (f"Settlement Rate: {settlement_rate * 100:.1f}%", None, None),
    ]
    for i, (label, value, fmt) in enumerate(summary_items):
        r = 5 + i
        ws.cell(row=r, column=1, value=label).font = summary_label_font
        if value is not None:
            vc = ws.cell(row=r, column=2, value=value)
            vc.font = summary_value_font
            vc.number_format = fmt

    # ── Column headers (row 10) ──
    header_row = 10
    headers = [
        ("LP Name", 25),
        ("Expected Amount", 18),
        ("Settled Amount", 18),
        ("Variance", 18),
        ("Wire Ref", 20),
        ("Settlement Date", 15),
        ("Status", 12),
    ]
    _apply_header_row(ws, header_row, headers)
    ws.freeze_panes = f"A{header_row + 1}"

    # ── Data rows ──
    data_start = header_row + 1
    num_cols = len(headers)

    for idx, lp in enumerate(statuses):
        r = data_start + idx
        ws.cell(row=r, column=1, value=lp.get("lp_name", "")).font = _NORMAL_FONT

        expected = float(lp.get("expected_amount", 0))
        settled = float(lp.get("settled_amount", 0))
        variance = settled - expected

        ec = ws.cell(row=r, column=2, value=expected)
        ec.font = _NORMAL_FONT
        ec.number_format = _MONETARY_FMT

        sc = ws.cell(row=r, column=3, value=settled)
        sc.font = _NORMAL_FONT
        sc.number_format = _MONETARY_FMT

        # Variance with conditional font color
        vc = ws.cell(row=r, column=4, value=variance)
        vc.number_format = _MONETARY_FMT
        if variance < 0:
            vc.font = _RED_FONT
        elif variance == 0:
            vc.font = _GREEN_FONT
        else:
            vc.font = _NORMAL_FONT

        ws.cell(row=r, column=5, value=lp.get("wire_ref", "")).font = _NORMAL_FONT
        ws.cell(row=r, column=6, value=lp.get("settlement_date", "")).font = _NORMAL_FONT

        # Status with color fill
        status_val = str(lp.get("status", "")).upper()
        status_cell = ws.cell(row=r, column=7, value=status_val)
        status_cell.font = _BOLD_FONT
        status_fill = _STATUS_FILLS.get(status_val)
        if status_fill:
            status_cell.fill = status_fill

        _apply_data_border(ws, r, 1, num_cols)

    # ── Footer ──
    footer_row = data_start + len(statuses) + 2
    _write_footer(ws, footer_row, num_cols, audit_hash, gen)

    wb.save(output_path)
    return output_path
