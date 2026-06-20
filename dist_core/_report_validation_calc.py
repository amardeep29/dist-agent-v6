"""
Validation & Calculation Report Generators — HTML output.

Two specialised dashboards that complement the core waterfall report:
  1. generate_validation_report_html  — per-LP compliance validation
  2. generate_calculation_report_html — per-LP allocation schedule
"""
import os
from datetime import datetime

from dist_core.report import _fmt, _badge, _smart_val, _is_monetary, _is_gp_key


# ── Shared CSS (mirrors report.py styling exactly) ────────────────────────────

_CSS = """\
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:'Inter',-apple-system,sans-serif;background:#f8fafc;color:#1e293b;line-height:1.6;padding:2rem}
.c{max-width:1200px;margin:0 auto}
.hd{background:#0f172a;color:white;padding:2rem;border-radius:12px;margin-bottom:2rem}
.hd h1{font-size:1.5rem;font-weight:700;margin-bottom:.5rem}
.hd .m{color:#94a3b8;font-size:.9rem}.hd .m span{margin-right:1.5rem}
.s{background:white;border-radius:12px;padding:1.5rem;margin-bottom:1.5rem;border:1px solid #e2e8f0}
.s h2{font-size:1.15rem;font-weight:700;color:#0f172a;margin-bottom:1rem;padding-bottom:.5rem;border-bottom:2px solid #e2e8f0}
.tw{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:.9rem}
th{text-align:left;padding:.6rem .8rem;background:#f8fafc;font-weight:600;color:#475569;border-bottom:2px solid #e2e8f0}
td{padding:.6rem .8rem;border-bottom:1px solid #f1f5f9}
.n{text-align:right;font-variant-numeric:tabular-nums}
.t td{font-weight:700;background:#f8fafc;border-top:2px solid #e2e8f0}
.st td{font-weight:600;background:#f1f5f9;border-top:1px solid #e2e8f0}
.g{background:#fffbeb}
.kg{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:1rem;margin-bottom:1rem}
.k{background:#f8fafc;border-radius:8px;padding:1rem;text-align:center}
.k .l{font-size:.8rem;color:#64748b;margin-bottom:.25rem}.k .v{font-size:1.3rem;font-weight:700;color:#0f172a}
.ft{text-align:center;color:#94a3b8;font-size:.8rem;margin-top:2rem;padding-top:1rem;border-top:1px solid #e2e8f0}
"""


# ── 1. Validation Report ─────────────────────────────────────────────────────

def generate_validation_report_html(dist_id, fund_name, lp_results, summary,
                                     output_path, audit_hash=None):
    """
    Generate a per-LP compliance validation dashboard.

    Args:
        dist_id:     Distribution ID
        fund_name:   Human-readable fund name
        lp_results:  list of dicts, each:
                       {"lp_name": str,
                        "kyc_aml": "PASS"|"FAIL",
                        "sanctions": "PASS"|"FAIL",
                        "account_floor": "PASS"|"FAIL",
                        "eligibility": "PASS"|"FAIL",
                        "tax_fatca_crs": "PASS"|"SOFT_STOP"|"FAIL",
                        "overall": "PASS"|"SOFT_STOP"|"HARD_STOP"}
        summary:     {"total_lps": int, "pass": int,
                      "soft_stop": int, "hard_stop": int}
        output_path: Where to write the HTML file
        audit_hash:  Optional audit-log hash
    Returns:
        output_path
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    gen = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # ── LP rows ──
    lp_rows = ""
    for lp in (lp_results or []):
        lp_rows += (
            f"<tr>"
            f"<td>{lp.get('lp_name', '')}</td>"
            f"<td>{_badge(lp.get('kyc_aml', ''))}</td>"
            f"<td>{_badge(lp.get('sanctions', ''))}</td>"
            f"<td>{_badge(lp.get('account_floor', ''))}</td>"
            f"<td>{_badge(lp.get('eligibility', ''))}</td>"
            f"<td>{_badge(lp.get('tax_fatca_crs', ''))}</td>"
            f"<td>{_badge(lp.get('overall', ''))}</td>"
            f"</tr>\n"
        )

    # ── Audit card ──
    audit_card = ""
    if audit_hash:
        audit_card = (
            f"<div class='k'><div class='l'>Audit Hash</div>"
            f"<div class='v' style='font-size:.65rem;word-break:break-all'>"
            f"{audit_hash[:24]}...</div></div>"
        )

    total_lps = summary.get("total_lps", 0)
    pass_count = summary.get("pass", 0)
    soft_count = summary.get("soft_stop", 0)
    hard_count = summary.get("hard_stop", 0)

    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><title>Validation — {fund_name} — {dist_id}</title>
<style>{_CSS}</style></head><body><div class="c">
<div class="hd"><h1>LP Compliance Validation</h1><div class="m">
<span>Fund: <strong>{fund_name}</strong></span>
<span>Dist ID: <strong>{dist_id}</strong></span>
<span>Generated: <strong>{gen}</strong></span></div></div>
<div class="kg">
<div class="k"><div class="l">Total LPs</div><div class="v">{total_lps}</div></div>
<div class="k"><div class="l">PASS</div><div class="v">{_badge("PASS")} {pass_count}</div></div>
<div class="k"><div class="l">SOFT STOP</div><div class="v">{_badge("SOFT_STOP")} {soft_count}</div></div>
<div class="k"><div class="l">HARD STOP</div><div class="v">{_badge("HARD_STOP")} {hard_count}</div></div>
{audit_card}
</div>
<div class="s"><h2>Per-LP Validation Results</h2><div class="tw"><table>
<thead><tr>
<th>LP Name</th><th>KYC / AML</th><th>Sanctions (OFAC/SDN/EU)</th>
<th>Account Floor (5% min)</th><th>Eligibility</th>
<th>Tax / FATCA / CRS</th><th>Overall</th>
</tr></thead>
<tbody>{lp_rows if lp_rows else "<tr><td colspan='7'>No LP results recorded</td></tr>"}</tbody>
</table></div></div>
<div class="ft">Distribution Agent v1.0.0 &middot; Compliance Validation &middot; Compute only — never moves money{' &middot; Audit: ' + audit_hash[:16] + '...' if audit_hash else ''}</div>
</div></body></html>"""
    with open(output_path, "w") as f:
        f.write(html)
    return output_path


# ── 2. Calculation Report ────────────────────────────────────────────────────

# Column definitions per distribution type
_WATERFALL_COLS = [
    ("lp_name",        "LP Name",          False),
    ("class_name",     "Class",            False),
    ("commitment",     "Commitment",       True),
    ("psp_pct",        "PSP %",            True),
    ("roc",            "ROC",              True),
    ("pref_return",    "Pref Return",      True),
    ("lp_gain",        "LP Gain",          True),
    ("gp_catchup",     "GP Catch-up",      True),
    ("mgmt_fees",      "Mgmt Fees",        True),
    ("gp_carry",       "GP Carry",         True),
    ("lp_carry",       "LP Carry",         True),
    ("total_lp",       "Total LP Take-Away", True),
    ("gp_portion",     "GP Portion",       True),
]

_ROC_COLS = [
    ("lp_name",    "LP Name",    False),
    ("commitment", "Commitment", True),
    ("psp_pct",    "PSP %",      True),
    ("roc_amount", "ROC Amount", True),
    ("total",      "Total",      True),
]


def _pick_cols(distribution_type):
    """Select column spec based on distribution type."""
    if distribution_type and distribution_type.upper() in ("ROC", "RETURN_OF_CAPITAL"):
        return _ROC_COLS
    return _WATERFALL_COLS


def generate_calculation_report_html(dist_id, fund_name, distribution_type,
                                      lp_allocations, class_totals,
                                      fund_totals, output_path,
                                      audit_hash=None, *, show_gp=False):
    """
    Generate a per-LP allocation schedule (waterfall breakdown).

    Args:
        dist_id:           Distribution ID
        fund_name:         Human-readable fund name
        distribution_type: "waterfall" or "ROC" (selects column layout)
        lp_allocations:    list of dicts with per-LP column values
        class_totals:      dict keyed by class name, each value is a dict
                           of column totals for that class
        fund_totals:       dict with fund-level totals
        output_path:       Where to write the HTML file
        audit_hash:        Optional audit-log hash
    Returns:
        output_path
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    gen = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    cols = _pick_cols(distribution_type)

    # GP redaction: drop GP economics columns unless show_gp=True
    if not show_gp:
        cols = [c for c in cols if not _is_gp_key(c[0])]

    # ── Table header ──
    th_cells = "".join(
        f"<th class='n'>{label}</th>" if is_num else f"<th>{label}</th>"
        for _key, label, is_num in cols
    )

    # ── LP rows, grouped by class ──
    lp_rows = ""
    seen_classes = []
    for lp in (lp_allocations or []):
        cls = lp.get("class_name", "")
        cells = ""
        for key, _label, is_num in cols:
            val = lp.get(key, "")
            if is_num:
                if key == "psp_pct":
                    try:
                        cells += f"<td class='n'>{float(val):.4%}</td>"
                    except (TypeError, ValueError):
                        cells += f"<td class='n'>{val}</td>"
                else:
                    cells += f"<td class='n'>{_fmt(val)}</td>"
            else:
                cells += f"<td>{val}</td>"
        lp_rows += f"<tr>{cells}</tr>\n"

        # Emit class subtotal row after last LP in each class
        if cls and cls not in seen_classes:
            seen_classes.append(cls)

    # ── Class subtotal rows ──
    class_rows = ""
    for cls_name, cls_vals in (class_totals or {}).items():
        cells = ""
        for key, _label, is_num in cols:
            if key == "lp_name":
                cells += f"<td><strong>{cls_name} Subtotal</strong></td>"
            elif key == "class_name":
                cells += f"<td>{cls_name}</td>"
            elif is_num:
                if key == "psp_pct":
                    cells += "<td class='n'></td>"
                else:
                    cells += f"<td class='n'>{_fmt(cls_vals.get(key))}</td>"
            else:
                cells += "<td></td>"
        class_rows += f"<tr class='st'>{cells}</tr>\n"

    # ── Fund total row ──
    fund_row = ""
    if fund_totals:
        cells = ""
        for key, _label, is_num in cols:
            if key == "lp_name":
                cells += "<td><strong>FUND TOTAL</strong></td>"
            elif key == "class_name":
                cells += "<td></td>"
            elif is_num:
                if key == "psp_pct":
                    cells += "<td class='n'></td>"
                else:
                    cells += f"<td class='n'>{_fmt(fund_totals.get(key))}</td>"
            else:
                cells += "<td></td>"
        fund_row = f"<tr class='t'>{cells}</tr>\n"

    # ── Tie-out row ──
    tie_out_row = ""
    variance = fund_totals.get("tie_out_variance", 0) if fund_totals else 0
    try:
        var_val = float(variance)
        tie_status = "PASS" if abs(var_val) < 1 else "FAIL"
    except (TypeError, ValueError):
        var_val = 0
        tie_status = "FAIL"

    tie_colspan = len(cols) - 2
    tie_out_row = (
        f"<tr class='g'><td><strong>Tie-Out Variance</strong></td>"
        f"<td>{_badge(tie_status)}</td>"
        f"<td class='n' colspan='{tie_colspan}'>{_fmt(var_val)}</td></tr>\n"
    )

    # ── KPI cards ──
    total_distributed = fund_totals.get("total_distributed") if fund_totals else None
    lp_take = fund_totals.get("total_lp") if fund_totals else None
    gp_carry = fund_totals.get("gp_carry") if fund_totals else None

    # GP redaction: only render the GP Carry KPI card when show_gp=True
    gp_kpi_card = (
        f'<div class="k"><div class="l">GP Carry</div>'
        f'<div class="v">{_fmt(gp_carry)}</div></div>'
        if show_gp else ""
    )

    audit_card = ""
    if audit_hash:
        audit_card = (
            f"<div class='k'><div class='l'>Audit Hash</div>"
            f"<div class='v' style='font-size:.65rem;word-break:break-all'>"
            f"{audit_hash[:24]}...</div></div>"
        )

    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><title>Allocation — {fund_name} — {dist_id}</title>
<style>{_CSS}</style></head><body><div class="c">
<div class="hd"><h1>LP Allocation Schedule</h1><div class="m">
<span>Fund: <strong>{fund_name}</strong></span>
<span>Dist ID: <strong>{dist_id}</strong></span>
<span>Type: <strong>{distribution_type}</strong></span>
<span>Generated: <strong>{gen}</strong></span></div></div>
<div class="kg">
<div class="k"><div class="l">Total Distributed</div><div class="v">{_fmt(total_distributed)}</div></div>
<div class="k"><div class="l">LP Take-Away</div><div class="v">{_fmt(lp_take)}</div></div>
{gp_kpi_card}
<div class="k"><div class="l">Tie-Out</div><div class="v">{_badge(tie_status)}</div></div>
{audit_card}
</div>
<div class="s"><h2>Per-LP Allocation Detail</h2><div class="tw"><table>
<thead><tr>{th_cells}</tr></thead>
<tbody>
{lp_rows if lp_rows else "<tr><td colspan='" + str(len(cols)) + "'>No allocations recorded</td></tr>"}
{class_rows}
{fund_row}
{tie_out_row}
</tbody></table></div></div>
<div class="ft">Distribution Agent v1.0.0 &middot; Allocation Schedule &middot; Compute only — never moves money{' &middot; Audit: ' + audit_hash[:16] + '...' if audit_hash else ''}</div>
</div></body></html>"""
    with open(output_path, "w") as f:
        f.write(html)
    return output_path
