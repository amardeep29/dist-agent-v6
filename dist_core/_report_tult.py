"""
TULT Report Generators — Transaction Upload Layout Template HTML reports.

Provides two JE-centric HTML reports for distribution accounting:
  1. generate_tult_receivable_html  — Distribution Payable JE
  2. generate_tult_settlement_html  — Cash Settlement JE
"""
import os
from datetime import datetime

from dist_core.report import _fmt, _badge, _smart_val, _is_gp_label


# ── CSS shared by both TULT reports ───────────────────────────────────────────

_TULT_CSS = """
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:'Inter',-apple-system,sans-serif;background:#f8fafc;color:#1e293b;line-height:1.6;padding:2rem}
.c{max-width:1100px;margin:0 auto}
.hd{background:#0f172a;color:white;padding:2rem;border-radius:12px;margin-bottom:2rem}
.hd h1{font-size:1.5rem;font-weight:700;margin-bottom:.5rem}
.hd .m{color:#94a3b8;font-size:.9rem}.hd .m span{margin-right:1.5rem}
.s{background:white;border-radius:12px;padding:1.5rem;margin-bottom:1.5rem;border:1px solid #e2e8f0}
.s h2{font-size:1.15rem;font-weight:700;color:#0f172a;margin-bottom:1rem;padding-bottom:.5rem;border-bottom:2px solid #e2e8f0}
table{width:100%;border-collapse:collapse;font-size:.9rem}
th{text-align:left;padding:.6rem .8rem;background:#f8fafc;font-weight:600;color:#475569;border-bottom:2px solid #e2e8f0}
td{padding:.6rem .8rem;border-bottom:1px solid #f1f5f9}
.n{text-align:right;font-variant-numeric:tabular-nums}
.t td{font-weight:700;background:#f8fafc;border-top:2px solid #e2e8f0}
.dr td.n{background:#eff6ff}
.cr td.n{background:#f0fdf4}
.kg{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:1rem;margin-bottom:1rem}
.k{background:#f8fafc;border-radius:8px;padding:1rem;text-align:center}
.k .l{font-size:.8rem;color:#64748b;margin-bottom:.25rem}.k .v{font-size:1.4rem;font-weight:700;color:#0f172a}
.memo{background:#fffbeb;border-left:4px solid #f59e0b;padding:1rem;border-radius:0 8px 8px 0;margin-bottom:1.5rem;font-size:.9rem}
.ft{text-align:center;color:#94a3b8;font-size:.8rem;margin-top:2rem;padding-top:1rem;border-top:1px solid #e2e8f0}
"""


# ── 1. Distribution Payable JE ────────────────────────────────────────────────

def _is_gp_je_line(ln):
    """
    Return True if a journal-entry line is GP economics (suppressed when redacted).

    Catches GP-specific payable credit lines (GP Carry Payable, GP Catch-up
    Payable) and their matching debit legs (GP Catch-up, GP Carried Interest, any
    GP-share line) via the account name or memo, plus clawback-memo lines (which
    carry the GP clawback dollar label and must not appear when redacted).
    """
    name = str(ln.get("account_name", ""))
    memo = str(ln.get("memo", ""))
    if _is_gp_label(name) or _is_gp_label(memo):
        return True
    if "clawback" in name.lower() or "clawback" in memo.lower():
        return True
    return False


def generate_tult_receivable_html(dist_id, fund_name, distribution_type,
                                   je_lines, je_totals, value_date,
                                   output_path, audit_hash=None, *, show_gp=False):
    """
    Generate a TULT — Distribution Payable Journal Entry HTML report.

    Args:
        dist_id:           Distribution run ID
        fund_name:         Human-readable fund name
        distribution_type: "waterfall" or "roc"
        je_lines:          list of dicts, each:
                             {"line": int, "account_code": str,
                              "account_name": str, "debit": float|None,
                              "credit": float|None, "reference": str,
                              "memo": str}
        je_totals:         dict:
                             {"total_debit": float, "total_credit": float,
                              "variance": float, "balanced": bool}
        value_date:        Value / effective date string
        output_path:       Where to write the HTML file
        audit_hash:        Optional audit-log hash
    Returns:
        output_path
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    gen = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = je_lines or []
    totals = je_totals or {}

    # ── GP redaction ──
    # When show_gp=False, suppress GP payable credit lines + their matching debit
    # legs so the DISPLAYED JE still foots on the LP side, then recompute the
    # displayed totals from only the shown lines.
    if not show_gp:
        lines = [ln for ln in lines if not _is_gp_je_line(ln)]
        total_debit = sum(float(ln.get("debit", 0) or 0) for ln in lines)
        total_credit = sum(float(ln.get("credit", 0) or 0) for ln in lines)
        variance = total_debit - total_credit
        balanced = abs(variance) < 0.01
    else:
        total_debit = totals.get("total_debit", 0.0)
        total_credit = totals.get("total_credit", 0.0)
        variance = totals.get("variance", 0.0)
        balanced = totals.get("balanced", abs(variance) < 0.01)
    line_count = len(lines)

    # ── JE line rows ──
    je_rows = ""
    clawback_memos = []
    for ln in lines:
        debit = ln.get("debit")
        credit = ln.get("credit")
        row_class = ' class="dr"' if debit else (' class="cr"' if credit else "")
        memo_text = ln.get("memo", "")
        if "clawback" in memo_text.lower():
            clawback_memos.append(memo_text)
        je_rows += (
            f"<tr{row_class}>"
            f"<td class='n'>{ln.get('line', '')}</td>"
            f"<td>{ln.get('account_code', '')}</td>"
            f"<td>{ln.get('account_name', '')}</td>"
            f"<td class='n'>{_fmt(debit) if debit else ''}</td>"
            f"<td class='n'>{_fmt(credit) if credit else ''}</td>"
            f"<td>{ln.get('reference', '')}</td>"
            f"<td>{memo_text}</td></tr>\n"
        )

    # ── Totals row ──
    je_rows += (
        f'<tr class="t"><td></td><td></td><td><strong>TOTALS</strong></td>'
        f"<td class='n'>{_fmt(total_debit)}</td>"
        f"<td class='n'>{_fmt(total_credit)}</td>"
        f"<td></td><td>{_badge('PASS' if balanced else 'FAIL')} "
        f"Variance: {_fmt(variance)}</td></tr>\n"
    )

    # ── Clawback memo section ──
    clawback_sec = ""
    if clawback_memos:
        items = "".join(f"<li>{m}</li>" for m in clawback_memos)
        clawback_sec = (
            f'<div class="memo"><strong>Clawback Memo</strong>'
            f"<ul style='margin-top:.5rem;padding-left:1.2rem'>{items}</ul></div>"
        )

    # ── Audit hash card ──
    audit_card = ""
    if audit_hash:
        audit_card = (
            f"<div class='k'><div class='l'>Audit Hash</div>"
            f"<div class='v' style='font-size:.65rem;word-break:break-all'>"
            f"{audit_hash[:24]}...</div></div>"
        )

    # ── Distribution type badge ──
    dtype_upper = str(distribution_type).upper()
    dtype_badge = _badge(dtype_upper) if dtype_upper in ("WATERFALL", "ROC") else dtype_upper

    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8">
<title>TULT Payable JE — {fund_name} — {dist_id}</title>
<style>{_TULT_CSS}</style></head><body><div class="c">
<div class="hd"><h1>{fund_name}</h1><div class="m">
<span>Dist ID: <strong>{dist_id}</strong></span>
<span>Type: <strong>{dtype_badge}</strong></span>
<span>Distribution Payable Journal Entry</span>
<span>Value Date: <strong>{value_date}</strong></span></div></div>
<div class="kg">
<div class="k"><div class="l">Total Debits</div><div class="v">{_fmt(total_debit)}</div></div>
<div class="k"><div class="l">Total Credits</div><div class="v">{_fmt(total_credit)}</div></div>
<div class="k"><div class="l">Variance</div><div class="v">{_badge('PASS' if balanced else 'FAIL')} {_fmt(variance)}</div></div>
<div class="k"><div class="l">Line Count</div><div class="v">{line_count}</div></div>
{audit_card}
</div>
{clawback_sec}
<div class="s"><h2>Journal Entry Lines</h2>
<table><thead><tr>
<th class="n">#</th><th>Account Code</th><th>Account Name</th>
<th class="n">Debit</th><th class="n">Credit</th>
<th>Reference</th><th>Memo</th></tr></thead>
<tbody>{je_rows}</tbody></table></div>
<div class="ft">Generated {gen} · Distribution Agent v1.0.0 · TULT · Compute only — never moves money{' · Audit: ' + audit_hash[:16] + '...' if audit_hash else ''}</div>
</div></body></html>"""
    with open(output_path, "w") as f:
        f.write(html)
    return output_path


# ── 2. Cash Settlement JE ─────────────────────────────────────────────────────

def generate_tult_settlement_html(dist_id, fund_name, settlement_lines,
                                   settlement_totals, settlement_date,
                                   output_path, audit_hash=None, *, show_gp=False):
    """
    Generate a TULT — Cash Settlement Journal Entry HTML report.

    Args:
        dist_id:            Distribution run ID
        fund_name:          Human-readable fund name
        settlement_lines:   list of dicts, each:
                              {"line": int, "account_code": str,
                               "account_name": str, "debit": float|None,
                               "credit": float|None, "lp_name": str,
                               "wire_ref": str, "status": str}
        settlement_totals:  dict:
                              {"total_settled": float, "total_pending": float,
                               "total_returned": float,
                               "settlement_rate_pct": float,
                               "balanced": bool}
        settlement_date:    Cash settlement / wire date string
        output_path:        Where to write the HTML file
        audit_hash:         Optional audit-log hash
    Returns:
        output_path
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    gen = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines = settlement_lines or []
    totals = settlement_totals or {}

    # GP redaction: drop any GP-facing settlement legs unless show_gp=True.
    if not show_gp:
        lines = [ln for ln in lines if not _is_gp_je_line(ln)]

    total_settled = totals.get("total_settled", 0.0)
    total_pending = totals.get("total_pending", 0.0)
    total_returned = totals.get("total_returned", 0.0)
    rate_pct = totals.get("settlement_rate_pct", 0.0)
    balanced = totals.get("balanced", True)

    # ── Settlement line rows ──
    stl_rows = ""
    for ln in lines:
        debit = ln.get("debit")
        credit = ln.get("credit")
        status = ln.get("status", "")
        row_class = ' class="dr"' if debit else (' class="cr"' if credit else "")
        stl_rows += (
            f"<tr{row_class}>"
            f"<td class='n'>{ln.get('line', '')}</td>"
            f"<td>{ln.get('account_code', '')}</td>"
            f"<td>{ln.get('account_name', '')}</td>"
            f"<td class='n'>{_fmt(debit) if debit else ''}</td>"
            f"<td class='n'>{_fmt(credit) if credit else ''}</td>"
            f"<td>{ln.get('lp_name', '')}</td>"
            f"<td>{ln.get('wire_ref', '')}</td>"
            f"<td>{_badge(status)}</td></tr>\n"
        )

    # ── Totals row ──
    total_debit_sum = sum(float(ln.get("debit", 0) or 0) for ln in lines)
    total_credit_sum = sum(float(ln.get("credit", 0) or 0) for ln in lines)
    stl_rows += (
        f'<tr class="t"><td></td><td></td><td><strong>TOTALS</strong></td>'
        f"<td class='n'>{_fmt(total_debit_sum)}</td>"
        f"<td class='n'>{_fmt(total_credit_sum)}</td>"
        f"<td></td><td></td>"
        f"<td>{_badge('PASS' if balanced else 'FAIL')}</td></tr>\n"
    )

    # ── Audit hash card ──
    audit_card = ""
    if audit_hash:
        audit_card = (
            f"<div class='k'><div class='l'>Audit Hash</div>"
            f"<div class='v' style='font-size:.65rem;word-break:break-all'>"
            f"{audit_hash[:24]}...</div></div>"
        )

    # ── Settlement rate color ──
    rate_color = "#15803d" if rate_pct >= 100 else ("#d97706" if rate_pct >= 80 else "#dc2626")

    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8">
<title>TULT Settlement JE — {fund_name} — {dist_id}</title>
<style>{_TULT_CSS}</style></head><body><div class="c">
<div class="hd"><h1>{fund_name}</h1><div class="m">
<span>Dist ID: <strong>{dist_id}</strong></span>
<span>Cash Settlement Journal Entry</span>
<span>Settlement Date: <strong>{settlement_date}</strong></span></div></div>
<div class="kg">
<div class="k"><div class="l">Total Settled</div><div class="v">{_fmt(total_settled)}</div></div>
<div class="k"><div class="l">Pending</div><div class="v">{_fmt(total_pending)}</div></div>
<div class="k"><div class="l">Returned</div><div class="v" style="color:{('#dc2626' if total_returned > 0 else '#0f172a')}">{_fmt(total_returned)}</div></div>
<div class="k"><div class="l">Settlement Rate</div><div class="v" style="color:{rate_color}">{rate_pct:.1f}%</div></div>
{audit_card}
</div>
<div class="s"><h2>Settlement Journal Entry Lines</h2>
<table><thead><tr>
<th class="n">#</th><th>Account Code</th><th>Account Name</th>
<th class="n">Debit</th><th class="n">Credit</th>
<th>LP Name</th><th>Wire Ref</th><th>Status</th></tr></thead>
<tbody>{stl_rows}</tbody></table></div>
<div class="ft">Generated {gen} · Distribution Agent v1.0.0 · TULT · Compute only — never moves money{' · Audit: ' + audit_hash[:16] + '...' if audit_hash else ''}</div>
</div></body></html>"""
    with open(output_path, "w") as f:
        f.write(html)
    return output_path
