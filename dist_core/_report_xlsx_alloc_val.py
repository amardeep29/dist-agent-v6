"""
XLSX Report Generators — Allocation Schedule & Validation Report.

Provides two openpyxl-based XLSX generators that mirror the HTML reports
in _report_validation_calc.py but output styled spreadsheets:
  1. generate_allocation_xlsx  — per-LP allocation schedule
  2. generate_validation_xlsx  — per-LP compliance validation
"""
import os
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import (
    Font, PatternFill, Alignment, Border, Side, numbers,
)
from openpyxl.utils import get_column_letter

from dist_core.report import _is_gp_key


# ── Shared style constants ──────────────────────────────────────────────────

_DARK_BLUE = "0F172A"
_WHITE = "FFFFFF"
_LIGHT_GRAY = "F1F5F9"
_MED_GRAY = "E2E8F0"
_GREEN = "DCFCE7"
_RED = "FEF2F2"
_YELLOW = "FFFBEB"

_HEADER_FONT = Font(name="Calibri", bold=True, size=14, color=_WHITE)
_SUBTITLE_FONT = Font(name="Calibri", bold=True, size=11, color=_WHITE)
_COL_HEADER_FONT = Font(name="Calibri", bold=True, size=10, color=_WHITE)
_DATA_FONT = Font(name="Calibri", size=10)
_BOLD_FONT = Font(name="Calibri", bold=True, size=10)
_SMALL_FONT = Font(name="Calibri", size=9, color="64748B")

_DARK_FILL = PatternFill(start_color=_DARK_BLUE, end_color=_DARK_BLUE, fill_type="solid")
_LIGHT_FILL = PatternFill(start_color=_LIGHT_GRAY, end_color=_LIGHT_GRAY, fill_type="solid")
_MED_FILL = PatternFill(start_color=_MED_GRAY, end_color=_MED_GRAY, fill_type="solid")
_GREEN_FILL = PatternFill(start_color=_GREEN, end_color=_GREEN, fill_type="solid")
_RED_FILL = PatternFill(start_color=_RED, end_color=_RED, fill_type="solid")
_YELLOW_FILL = PatternFill(start_color=_YELLOW, end_color=_YELLOW, fill_type="solid")

_CENTER = Alignment(horizontal="center", vertical="center")
_LEFT = Alignment(horizontal="left", vertical="center")
_RIGHT = Alignment(horizontal="right", vertical="center")

_THIN_BORDER = Border(
    left=Side(style="thin", color="D0D5DD"),
    right=Side(style="thin", color="D0D5DD"),
    top=Side(style="thin", color="D0D5DD"),
    bottom=Side(style="thin", color="D0D5DD"),
)

_MONEY_FMT = '$#,##0.00'
_PSP_FMT = '0.0000'


# ── Column definitions (mirroring _report_validation_calc.py) ───────────────

_WATERFALL_COLS = [
    ("lp_name",    "LP Name",             False, False),
    ("class_name", "Class",               False, False),
    ("commitment", "Commitment",          True,  False),
    ("psp_pct",    "PSP",                 False, True),
    ("roc",        "ROC",                 True,  False),
    ("pref_return","Preferred Return",    True,  False),
    ("lp_gain",    "Gain",                True,  False),
    ("gp_catchup", "Catch-up",            True,  False),
    ("mgmt_fees",  "Fees",                True,  False),
    ("gp_carry",   "GP Carry",            True,  False),
    ("lp_carry",   "LP Carry",            True,  False),
    ("total_lp",   "Total LP Take-Away",  True,  False),
    ("gp_portion", "GP Portion",          True,  False),
]

_ROC_COLS = [
    ("lp_name",          "LP Name",             False, False),
    ("commitment",       "Commitment",          True,  False),
    ("psp_pct",          "PSP",                 False, True),
    ("roc_amount",       "ROC Amount",          True,  False),
    ("post_call_unfunded","Post-Call Unfunded", True,  False),
]


def _pick_cols(distribution_type):
    """Select column spec based on distribution type."""
    if distribution_type and str(distribution_type).upper() in ("ROC", "RETURN_OF_CAPITAL"):
        return _ROC_COLS
    return _WATERFALL_COLS


def _safe_float(val, default=0.0):
    """Coerce a value to float, returning *default* on failure."""
    if val is None:
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _apply_border(ws, row, col_count):
    """Apply thin border to every cell in the given row."""
    for c in range(1, col_count + 1):
        ws.cell(row=row, column=c).border = _THIN_BORDER


# ── 1. Allocation Schedule XLSX ─────────────────────────────────────────────

def generate_allocation_xlsx(dist_id, fund_name, distribution_type,
                             lp_allocations, class_totals, fund_totals,
                             output_path, audit_hash=None, *, show_gp=False):
    """
    Generate a per-LP allocation schedule workbook (.xlsx).

    Args:
        dist_id:           Distribution run ID
        fund_name:         Human-readable fund name
        distribution_type: "waterfall" or "roc"
        lp_allocations:    list of dicts with per-LP column values
        class_totals:      dict keyed by class name -> dict of column totals
        fund_totals:       dict with fund-level totals
        output_path:       Where to write the .xlsx file
        audit_hash:        Optional audit-log hash
    Returns:
        output_path
    """
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    cols = _pick_cols(distribution_type)

    # GP redaction: drop GP economics columns unless show_gp=True
    if not show_gp:
        cols = [c for c in cols if not _is_gp_key(c[0])]

    col_count = len(cols)
    gen = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    wb = Workbook()
    ws = wb.active
    ws.title = "Allocation Schedule"

    # ── Row 1: Fund name banner ──
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=col_count)
    title_cell = ws.cell(row=1, column=1, value=fund_name)
    title_cell.font = _HEADER_FONT
    title_cell.fill = _DARK_FILL
    title_cell.alignment = _LEFT
    for c in range(1, col_count + 1):
        ws.cell(row=1, column=c).fill = _DARK_FILL

    # ── Row 2: Subtitle ──
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=col_count)
    sub_cell = ws.cell(row=2, column=1,
                       value=f"Distribution Allocation Schedule  |  {dist_id}")
    sub_cell.font = _SUBTITLE_FONT
    sub_cell.fill = _DARK_FILL
    sub_cell.alignment = _LEFT
    for c in range(1, col_count + 1):
        ws.cell(row=2, column=c).fill = _DARK_FILL

    # ── Row 3: blank spacer ──
    # (left empty)

    # ── Row 4: Column headers ──
    for idx, (_key, label, _is_money, _is_psp) in enumerate(cols, start=1):
        cell = ws.cell(row=4, column=idx, value=label)
        cell.font = _COL_HEADER_FONT
        cell.fill = _DARK_FILL
        cell.alignment = _CENTER
        cell.border = _THIN_BORDER

    # ── Column widths ──
    for idx, (key, _label, _is_money, _is_psp) in enumerate(cols, start=1):
        col_letter = get_column_letter(idx)
        ws.column_dimensions[col_letter].width = 25 if key == "lp_name" else 18

    # ── Freeze panes below headers ──
    ws.freeze_panes = "A5"

    # ── Data rows — one per LP, grouped by class ──
    row_num = 5
    current_class = None
    for lp in (lp_allocations or []):
        cls = lp.get("class_name", "")

        # Insert class subtotal when class changes (if we had a previous class)
        if cls and cls != current_class and current_class is not None:
            ct = (class_totals or {}).get(current_class, {})
            for idx, (key, _label, is_money, is_psp) in enumerate(cols, start=1):
                cell = ws.cell(row=row_num, column=idx)
                if key == "lp_name":
                    cell.value = f"{current_class} Subtotal"
                    cell.font = _BOLD_FONT
                elif key == "class_name":
                    cell.value = current_class
                    cell.font = _BOLD_FONT
                elif is_psp:
                    cell.value = None
                elif is_money:
                    cell.value = _safe_float(ct.get(key))
                    cell.number_format = _MONEY_FMT
                    cell.alignment = _RIGHT
                cell.fill = _LIGHT_FILL
                cell.border = _THIN_BORDER
            row_num += 1
        current_class = cls

        # Write LP data row
        for idx, (key, _label, is_money, is_psp) in enumerate(cols, start=1):
            cell = ws.cell(row=row_num, column=idx)
            val = lp.get(key, "")
            if is_psp:
                cell.value = _safe_float(val)
                cell.number_format = _PSP_FMT
                cell.alignment = _RIGHT
            elif is_money:
                cell.value = _safe_float(val)
                cell.number_format = _MONEY_FMT
                cell.alignment = _RIGHT
            else:
                cell.value = str(val) if val else ""
                cell.alignment = _LEFT
            cell.font = _DATA_FONT
            cell.border = _THIN_BORDER
        row_num += 1

    # Final class subtotal (for the last class group)
    if current_class is not None and class_totals:
        ct = class_totals.get(current_class, {})
        for idx, (key, _label, is_money, is_psp) in enumerate(cols, start=1):
            cell = ws.cell(row=row_num, column=idx)
            if key == "lp_name":
                cell.value = f"{current_class} Subtotal"
                cell.font = _BOLD_FONT
            elif key == "class_name":
                cell.value = current_class
                cell.font = _BOLD_FONT
            elif is_psp:
                cell.value = None
            elif is_money:
                cell.value = _safe_float(ct.get(key))
                cell.number_format = _MONEY_FMT
                cell.alignment = _RIGHT
            cell.fill = _LIGHT_FILL
            cell.border = _THIN_BORDER
        row_num += 1

    # ── Fund Total row ──
    if fund_totals:
        for idx, (key, _label, is_money, is_psp) in enumerate(cols, start=1):
            cell = ws.cell(row=row_num, column=idx)
            if key == "lp_name":
                cell.value = "FUND TOTAL"
                cell.font = _BOLD_FONT
            elif key == "class_name":
                cell.value = ""
                cell.font = _BOLD_FONT
            elif is_psp:
                cell.value = None
            elif is_money:
                cell.value = _safe_float(fund_totals.get(key))
                cell.number_format = _MONEY_FMT
                cell.alignment = _RIGHT
            cell.fill = _MED_FILL
            cell.font = _BOLD_FONT
            cell.border = _THIN_BORDER
        row_num += 1

    # ── Footer: audit hash + timestamp ──
    row_num += 1
    if audit_hash:
        cell = ws.cell(row=row_num, column=1, value=f"Audit Hash: {audit_hash}")
        cell.font = _SMALL_FONT
        row_num += 1
    cell = ws.cell(row=row_num, column=1, value=f"Generated: {gen}")
    cell.font = _SMALL_FONT

    wb.save(output_path)
    return output_path


# ── 2. Validation Report XLSX ───────────────────────────────────────────────

_VALIDATION_COLS = [
    ("lp_name",       "LP Name"),
    ("kyc_aml",       "KYC/AML"),
    ("sanctions",     "Sanctions"),
    ("account_floor", "Account Floor"),
    ("eligibility",   "Eligibility"),
    ("tax_fatca_crs", "Tax/FATCA/CRS"),
    ("overall",       "Overall"),
]


def _status_fill(status):
    """Return the appropriate PatternFill for a validation status string."""
    s = str(status).upper() if status else ""
    if s == "PASS":
        return _GREEN_FILL
    if s in ("FAIL", "HARD_STOP"):
        return _RED_FILL
    if s == "SOFT_STOP":
        return _YELLOW_FILL
    return None


def generate_validation_xlsx(dist_id, fund_name, lp_results, summary,
                             output_path, audit_hash=None):
    """
    Generate a per-LP compliance validation workbook (.xlsx).

    Args:
        dist_id:     Distribution run ID
        fund_name:   Human-readable fund name
        lp_results:  list of dicts, each:
                       {"lp_name": str,
                        "kyc_aml": "PASS"|"FAIL",
                        "sanctions": "PASS"|"FAIL",
                        "account_floor": "PASS"|"FAIL",
                        "eligibility": "PASS"|"FAIL",
                        "tax_fatca_crs": "PASS"|"SOFT_STOP"|"FAIL",
                        "overall": "PASS"|"SOFT_STOP"|"HARD_STOP"}
        summary:     {"total": int, "pass": int,
                      "soft_stop": int, "hard_stop": int}
        output_path: Where to write the .xlsx file
        audit_hash:  Optional audit-log hash
    Returns:
        output_path
    """
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    col_count = len(_VALIDATION_COLS)
    gen = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    summary = summary or {}

    wb = Workbook()
    ws = wb.active
    ws.title = "Validation Report"

    # ── Row 1: Fund name banner ──
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=col_count)
    title_cell = ws.cell(row=1, column=1, value=fund_name)
    title_cell.font = _HEADER_FONT
    title_cell.fill = _DARK_FILL
    title_cell.alignment = _LEFT
    for c in range(1, col_count + 1):
        ws.cell(row=1, column=c).fill = _DARK_FILL

    # ── Row 2: Subtitle ──
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=col_count)
    sub_cell = ws.cell(row=2, column=1,
                       value=f"Validation Report  |  {dist_id}")
    sub_cell.font = _SUBTITLE_FONT
    sub_cell.fill = _DARK_FILL
    sub_cell.alignment = _LEFT
    for c in range(1, col_count + 1):
        ws.cell(row=2, column=c).fill = _DARK_FILL

    # ── Row 3: Summary line ──
    total_lps = summary.get("total", summary.get("total_lps", 0))
    pass_count = summary.get("pass", 0)
    soft_count = summary.get("soft_stop", 0)
    hard_count = summary.get("hard_stop", 0)
    summary_text = (
        f"Total: {total_lps}  |  PASS: {pass_count}  |  "
        f"Soft Stop: {soft_count}  |  Hard Stop: {hard_count}"
    )
    ws.merge_cells(start_row=3, start_column=1, end_row=3, end_column=col_count)
    sum_cell = ws.cell(row=3, column=1, value=summary_text)
    sum_cell.font = Font(name="Calibri", bold=True, size=10)
    sum_cell.alignment = _LEFT

    # ── Row 4: blank spacer ──

    # ── Row 5: Column headers ──
    for idx, (_key, label) in enumerate(_VALIDATION_COLS, start=1):
        cell = ws.cell(row=5, column=idx, value=label)
        cell.font = _COL_HEADER_FONT
        cell.fill = _DARK_FILL
        cell.alignment = _CENTER
        cell.border = _THIN_BORDER

    # ── Column widths ──
    for idx, (key, _label) in enumerate(_VALIDATION_COLS, start=1):
        col_letter = get_column_letter(idx)
        ws.column_dimensions[col_letter].width = 25 if key == "lp_name" else 18

    # ── Freeze panes below headers ──
    ws.freeze_panes = "A6"

    # ── Data rows ──
    row_num = 6
    for lp in (lp_results or []):
        for idx, (key, _label) in enumerate(_VALIDATION_COLS, start=1):
            cell = ws.cell(row=row_num, column=idx)
            val = lp.get(key, "")
            cell.value = str(val) if val else ""
            cell.font = _DATA_FONT
            cell.border = _THIN_BORDER

            if key == "lp_name":
                cell.alignment = _LEFT
            else:
                cell.alignment = _CENTER
                fill = _status_fill(val)
                if fill:
                    cell.fill = fill
        row_num += 1

    # ── Footer: audit hash + timestamp ──
    row_num += 1
    if audit_hash:
        cell = ws.cell(row=row_num, column=1, value=f"Audit Hash: {audit_hash}")
        cell.font = _SMALL_FONT
        row_num += 1
    cell = ws.cell(row=row_num, column=1, value=f"Generated: {gen}")
    cell.font = _SMALL_FONT

    wb.save(output_path)
    return output_path
