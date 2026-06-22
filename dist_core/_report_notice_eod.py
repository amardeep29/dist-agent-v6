"""
Distribution Notice & End-of-Day Reconciliation Report Generators.

Per-LP formal notice (letter-style) and EOD settlement dashboard.
"""
import os
from datetime import datetime

from dist_core.report import _fmt, _badge, _smart_val


# -- CSS shared by both reports (mirrors report.py palette) --------------------

_CSS_BASE = """
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:'Inter',-apple-system,sans-serif;background:#f8fafc;color:#1e293b;line-height:1.6;padding:2rem}
.c{max-width:1000px;margin:0 auto}
.hd{background:#0f172a;color:white;padding:2rem;border-radius:12px;margin-bottom:2rem}
.hd h1{font-size:1.5rem;font-weight:700;margin-bottom:.5rem}
.hd .m{color:#94a3b8;font-size:.9rem}.hd .m span{margin-right:1.5rem}
.s{background:white;border-radius:12px;padding:1.5rem;margin-bottom:1.5rem;border:1px solid #e2e8f0}
.s h2{font-size:1.15rem;font-weight:700;color:#0f172a;margin-bottom:1rem;padding-bottom:.5rem;border-bottom:2px solid #e2e8f0}
table{width:100%;border-collapse:collapse;font-size:.9rem}
th{text-align:left;padding:.6rem .8rem;background:#f8fafc;font-weight:600;color:#475569;border-bottom:2px solid #e2e8f0}
td{padding:.6rem .8rem;border-bottom:1px solid #f1f5f9}
"""

_CSS_COMMON = """
.n{text-align:right;font-variant-numeric:tabular-nums}
.t td{font-weight:700;background:#f8fafc;border-top:2px solid #e2e8f0}
.kg{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:1rem;margin-bottom:1rem}
.k{background:#f8fafc;border-radius:8px;padding:1rem;text-align:center}
.k .l{font-size:.8rem;color:#64748b;margin-bottom:.25rem}
.k .v{font-size:1.3rem;font-weight:700;color:#0f172a}
.ft{text-align:center;color:#94a3b8;font-size:.8rem;margin-top:2rem;padding-top:1rem;border-top:1px solid #e2e8f0}
"""

# -- Notice-specific CSS (formal letter feel) ----------------------------------

_CSS_NOTICE = """
.letterhead{text-align:center;padding-bottom:1.5rem;border-bottom:3px solid #0f172a;margin-bottom:2rem}
.letterhead h1{font-size:1.6rem;font-weight:800;color:#0f172a;letter-spacing:.5px}
.letterhead .notice-type{font-size:1.1rem;font-weight:700;color:#475569;margin-top:.5rem;text-transform:uppercase;letter-spacing:2px}
.letterhead .notice-date{font-size:.9rem;color:#64748b;margin-top:.25rem}
.addressee{margin-bottom:2rem;padding:1rem 1.5rem;background:#f8fafc;border-left:4px solid #0f172a;border-radius:0 8px 8px 0}
.addressee .label{font-size:.8rem;color:#64748b;text-transform:uppercase;letter-spacing:1px;margin-bottom:.25rem}
.addressee .name{font-size:1.1rem;font-weight:700;color:#0f172a}
.addressee .entity{font-size:.9rem;color:#475569}
.disclaimer{background:#fffbeb;border:1px solid #fbbf24;border-radius:8px;padding:1.25rem;font-size:.85rem;color:#92400e;line-height:1.5}
"""

# -- EOD-specific CSS (dashboard feel) -----------------------------------------

_CSS_EOD = """
.alert-box{background:#fef2f2;border:2px solid #dc2626;border-radius:8px;padding:1.25rem;margin-bottom:1.5rem}
.alert-box h3{color:#dc2626;font-size:1rem;margin-bottom:.5rem}
.alert-box ul{margin-left:1.5rem;color:#991b1b;font-size:.9rem}
.bar{height:8px;border-radius:4px;background:#e2e8f0;margin-top:1rem;overflow:hidden}
.bar .fill{height:100%;border-radius:4px;background:#15803d;transition:width .3s}
.breakdown-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:.75rem;margin-top:1rem}
.breakdown-item{background:#f8fafc;border-radius:6px;padding:.75rem;text-align:center}
.breakdown-item .bl{font-size:.75rem;color:#64748b;text-transform:uppercase;letter-spacing:.5px}
.breakdown-item .bv{font-size:1.1rem;font-weight:700;color:#0f172a;margin-top:.25rem}
.breakdown-item .bc{font-size:.8rem;color:#475569}
"""


# ==============================================================================
# 1. Per-LP Distribution Notice
# ==============================================================================

def generate_notice_html(dist_id, fund_name, lp_name, lp_entity,
                         notice_data, output_path, audit_hash=None, *, show_gp=False):
    """
    Generate a formal per-LP Distribution Notice (letter-style HTML).

    Args:
        dist_id:      Distribution ID
        fund_name:    Fund legal name
        lp_name:      LP investor name
        lp_entity:    LP legal entity name
        notice_data:  dict with notice fields (amounts, wire info, capital account)
        output_path:  Where to write the HTML file
        audit_hash:   Optional audit-log hash
    Returns:
        output_path
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    nd = notice_data or {}
    gen = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    notice_date = nd.get("notice_date", gen[:10])
    value_date = nd.get("value_date", "")
    due_date = nd.get("due_date", "")
    dist_type = nd.get("distribution_type", "")

    # -- Allocation rows (waterfall vs ROC-only) --
    is_waterfall = any(nd.get(k) for k in ("preferred_return", "lp_carry"))

    # GP redaction: the LP carry figure is an LP-facing amount and is always kept,
    # but its label only carries the full "LP Carried Interest" wording when GP
    # economics are being shown; otherwise it reads "LP Carry" so no GP token leaks.
    lp_carry_label = "LP Carried Interest" if show_gp else "LP Carry"

    if is_waterfall:
        alloc_rows = (
            f"<tr><td>Return of Capital (ROC)</td><td class='n'>{_fmt(nd.get('roc'))}</td></tr>"
            f"<tr><td>Preferred Return</td><td class='n'>{_fmt(nd.get('preferred_return'))}</td></tr>"
            f"<tr><td>{lp_carry_label}</td><td class='n'>{_fmt(nd.get('lp_carry'))}</td></tr>"
            f"<tr class='t'><td>Total Gross Distribution</td><td class='n'>{_fmt(nd.get('total_gross'))}</td></tr>"
            f"<tr><td>Less: Withholding Tax</td><td class='n'>{_fmt(nd.get('withholding'))}</td></tr>"
            f"<tr class='t'><td>Net Payment Due</td><td class='n'>{_fmt(nd.get('net_payment'))}</td></tr>"
        )
    else:
        alloc_rows = (
            f"<tr><td>Return of Capital (ROC)</td><td class='n'>{_fmt(nd.get('roc'))}</td></tr>"
            f"<tr><td>Less: Withholding Tax</td><td class='n'>{_fmt(nd.get('withholding'))}</td></tr>"
            f"<tr class='t'><td>Net Payment Due</td><td class='n'>{_fmt(nd.get('net_payment'))}</td></tr>"
        )

    # -- GP allocation (informational) — carried interest + catch-up --
    # Shown on the notice when show_gp=True (fund-admin feedback). These are the
    # GP's portion for this LP and are NOT part of the LP's Net Payment Due.
    gp_section = ""
    if show_gp:
        _gpc = nd.get("gp_catchup")
        _gpcarry = nd.get("gp_carry")
        _gpp = nd.get("gp_portion")
        if any(v not in (None, 0, 0.0) for v in (_gpc, _gpcarry, _gpp)):
            gp_section = (
                '<div class="s"><h2>GP Allocation (informational)</h2>'
                '<table><thead><tr><th>Component</th><th class="n">Amount</th></tr></thead><tbody>'
                f"<tr><td>GP Catch-up</td><td class='n'>{_fmt(_gpc)}</td></tr>"
                f"<tr><td>Carried Interest (GP portion)</td><td class='n'>{_fmt(_gpcarry)}</td></tr>"
                f"<tr class='t'><td>Total GP Portion</td><td class='n'>{_fmt(_gpp)}</td></tr>"
                "</tbody></table></div>"
            )

    # -- Capital account rows --
    cap_rows = (
        f"<tr><td>Prior Contributions</td><td class='n'>{_fmt(nd.get('prior_contributions'))}</td></tr>"
        f"<tr><td>This Distribution</td><td class='n'>{_fmt(nd.get('this_distribution'))}</td></tr>"
        f"<tr class='t'><td>Post-Distribution Balance</td><td class='n'>{_fmt(nd.get('post_balance'))}</td></tr>"
        f"<tr><td>Unfunded Commitment</td><td class='n'>{_fmt(nd.get('unfunded_commitment'))}</td></tr>"
    )

    # -- Wire reference rows --
    wire_rows = (
        f"<tr><td>Bank</td><td>{nd.get('bank_name', chr(8212))}</td></tr>"
        f"<tr><td>Account</td><td>{nd.get('account_masked', chr(8212))}</td></tr>"
        f"<tr><td>Wire Reference</td><td><strong>{nd.get('wire_ref', chr(8212))}</strong></td></tr>"
    )

    # -- Audit hash footer fragment --
    audit_frag = ""
    if audit_hash:
        audit_frag = f" &middot; Audit: {audit_hash[:16]}&hellip;"

    fund_admin = nd.get('fund_admin_contact', 'the address on file')

    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><title>Distribution Notice &mdash; {lp_name} &mdash; {dist_id}</title>
<style>
{_CSS_BASE}
{_CSS_COMMON}
{_CSS_NOTICE}
</style></head><body><div class="c">
<div class="letterhead">
<h1>{fund_name}</h1>
<div class="notice-type">Distribution Notice</div>
<div class="notice-date">{notice_date}</div>
</div>
<div class="addressee">
<div class="label">To</div>
<div class="name">{lp_name}</div>
<div class="entity">{lp_entity}</div>
</div>
<div class="s"><h2>Distribution Summary</h2>
<table>
<tr><td>Distribution ID</td><td>{dist_id}</td></tr>
<tr><td>Value Date</td><td>{value_date}</td></tr>
<tr><td>Payment Due Date</td><td><strong>{due_date or chr(8212)}</strong></td></tr>
<tr><td>Distribution Type</td><td><strong>{dist_type}</strong></td></tr>
</table></div>
<div class="s"><h2>Your Allocation</h2>
<table><thead><tr><th>Amount Type</th><th class="n">Amount</th></tr></thead>
<tbody>{alloc_rows}</tbody></table></div>
{gp_section}
<div class="s"><h2>Capital Account Update</h2>
<table><thead><tr><th>Line Item</th><th class="n">Balance</th></tr></thead>
<tbody>{cap_rows}</tbody></table></div>
<div class="s"><h2>Wire Instructions Reference</h2>
<table>{wire_rows}</table></div>
<div class="s"><h2>Important Notice</h2>
<div class="disclaimer">
This notice is for informational purposes only and does not constitute an offer,
solicitation, or recommendation. The distribution amounts reflected herein are subject
to the terms and conditions of the Limited Partnership Agreement. All figures are
denominated in the fund&rsquo;s base currency and may be subject to adjustment upon final
reconciliation. Tax information provided is for reference only; investors should
consult their own tax advisors regarding the treatment of distributions received.
Please direct any questions to the Fund Administrator at
<strong>{fund_admin}</strong>.
</div></div>
<div class="ft">
Generated {gen} &middot; Distribution Agent v1.0.0 &middot; Distribution notice &middot; Compute only &mdash; never moves money{audit_frag}
</div>
</div></body></html>"""

    with open(output_path, "w") as f:
        f.write(html)
    return output_path


# ==============================================================================
# 2. End-of-Day Reconciliation Dashboard
# ==============================================================================

def generate_eod_report_html(dist_id, fund_name, report_date, lp_statuses,
                             summary, output_path, audit_hash=None, *, show_gp=False):
    """
    Generate an End-of-Day Reconciliation dashboard (HTML).

    Args:
        dist_id:       Distribution ID
        fund_name:     Fund legal name
        report_date:   Date string for the EOD report
        lp_statuses:   list of dicts, each:
                         {"lp_name": str, "expected_amount": float,
                          "settled_amount": float, "wire_ref": str,
                          "settlement_date": str, "status": str}
        summary:       dict:
                         {"total_expected": float, "total_settled": float,
                          "total_pending": float, "total_returned": float,
                          "settlement_rate_pct": float,
                          "outstanding_actions": list[str]}
        output_path:   Where to write the HTML file
        audit_hash:    Optional audit-log hash
    Returns:
        output_path
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    gen = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    sm = summary or {}
    statuses = lp_statuses or []

    # -- Extended badge palette for settlement statuses --
    def _settle_badge(status):
        extra = {
            "SETTLED": ("#15803d", "#dcfce7"),
            "PENDING": ("#d97706", "#fffbeb"),
            "RETURNED": ("#dc2626", "#fef2f2"),
            "FAILED": ("#dc2626", "#fef2f2"),
            "PARTIAL": ("#9333ea", "#faf5ff"),
        }
        s = str(status).upper()
        fg, bg = extra.get(s, ("#374151", "#f3f4f6"))
        return (
            f'<span style="background:{bg};color:{fg};padding:2px 10px;'
            f'border-radius:4px;font-weight:600;font-size:0.85em;">{s}</span>'
        )

    # -- Settlement rate colour --
    # Accept settlement_rate_pct (preferred) or fall back to pct_sent.
    rate = float(sm.get("settlement_rate_pct", sm.get("pct_sent", 0)) or 0)
    rate_colour = "#15803d" if rate >= 95 else ("#d97706" if rate >= 75 else "#dc2626")

    # -- Percent sent / pending (settled vs expected, to the due date) --
    pct_sent = sm.get("pct_sent")
    pct_pending = sm.get("pct_pending")
    pct_sent_disp = f"{float(pct_sent):.1f}%" if pct_sent is not None else "—"
    pct_pending_disp = f"{float(pct_pending):.1f}%" if pct_pending is not None else "—"

    # -- Per-LP table rows (incl. exception reason + action) --
    lp_rows = ""
    for lp in statuses:
        reason = lp.get("exception_reason", "none")
        reason_disp = "—" if not reason or reason == "none" else str(reason).replace("_", " ")
        action_disp = lp.get("action_taken") or "—"
        lp_rows += (
            f"<tr>"
            f"<td>{lp.get('lp_name', chr(8212))}</td>"
            f"<td class='n'>{_fmt(lp.get('expected_amount'))}</td>"
            f"<td class='n'>{_fmt(lp.get('settled_amount'))}</td>"
            f"<td>{lp.get('wire_ref', chr(8212))}</td>"
            f"<td>{lp.get('settlement_date', chr(8212))}</td>"
            f"<td>{_settle_badge(lp.get('status', ''))}</td>"
            f"<td>{reason_disp}</td>"
            f"<td>{action_disp}</td>"
            f"</tr>\n"
        )

    # -- Status breakdown --
    status_counts = {}
    status_amounts = {}
    for lp in statuses:
        s = str(lp.get("status", "UNKNOWN")).upper()
        status_counts[s] = status_counts.get(s, 0) + 1
        status_amounts[s] = status_amounts.get(s, 0.0) + float(lp.get("expected_amount", 0))

    breakdown_items = ""
    for s in ("SETTLED", "PENDING", "PARTIAL", "RETURNED", "FAILED"):
        if s in status_counts:
            breakdown_items += (
                f"<div class='breakdown-item'>"
                f"<div class='bl'>{s}</div>"
                f"<div class='bv'>{_fmt(status_amounts[s])}</div>"
                f"<div class='bc'>{status_counts[s]} LP(s)</div>"
                f"</div>\n"
            )

    # -- Alert box for RETURNED / FAILED --
    problem_lps = [
        lp for lp in statuses
        if str(lp.get("status", "")).upper() in ("RETURNED", "FAILED")
    ]
    alert_html = ""
    if problem_lps:
        items = "".join(
            f"<li><strong>{lp.get('lp_name', chr(8212))}</strong> &mdash; "
            f"{lp.get('status', '').upper()}: {_fmt(lp.get('expected_amount'))} "
            f"(Wire Ref: {lp.get('wire_ref', chr(8212))})</li>"
            for lp in problem_lps
        )
        alert_html = (
            f"<div class='alert-box'>"
            f"<h3>Action Required &mdash; Returned / Failed Settlements</h3>"
            f"<ul>{items}</ul>"
            f"</div>"
        )

    # -- Outstanding actions list --
    actions = sm.get("outstanding_actions", [])
    actions_html = ""
    if actions:
        action_items = "".join(f"<li>{a}</li>" for a in actions)
        actions_html = (
            f"<div class='s'><h2>Outstanding Actions</h2>"
            f"<ul style='margin-left:1.5rem;font-size:.9rem;color:#1e293b'>{action_items}</ul></div>"
        )

    # -- Audit hash footer fragment --
    audit_frag = ""
    if audit_hash:
        audit_frag = f" &middot; Audit: {audit_hash[:16]}&hellip;"

    no_lp = "<tr><td colspan='8'>No LP records</td></tr>"
    no_bd = "<div class='breakdown-item'><div class='bl'>No Data</div></div>"

    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><title>EOD Reconciliation &mdash; {dist_id} &mdash; {report_date}</title>
<style>
{_CSS_BASE}
{_CSS_COMMON}
{_CSS_EOD}
</style></head><body><div class="c">
<div class="hd"><h1>End-of-Day Reconciliation</h1><div class="m">
<span>Fund: <strong>{fund_name}</strong></span>
<span>Distribution: <strong>{dist_id}</strong></span>
<span>Report Date: <strong>{report_date}</strong></span>
<span>Generated: <strong>{gen}</strong></span>
</div></div>
<div class="kg">
<div class="k"><div class="l">Total Expected</div><div class="v">{_fmt(sm.get('total_expected'))}</div></div>
<div class="k"><div class="l">Total Settled</div><div class="v">{_fmt(sm.get('total_settled'))}</div></div>
<div class="k"><div class="l">Total Pending</div><div class="v">{_fmt(sm.get('total_pending'))}</div></div>
<div class="k"><div class="l">Returned / Failed</div><div class="v">{_fmt(sm.get('total_returned'))}</div></div>
<div class="k"><div class="l">% Sent</div><div class="v" style="color:#15803d">{pct_sent_disp}</div></div>
<div class="k"><div class="l">% Pending</div><div class="v" style="color:#d97706">{pct_pending_disp}</div></div>
<div class="k"><div class="l">Settlement Rate</div><div class="v" style="color:{rate_colour}">{rate:.1f}%</div></div>
</div>
<div class="bar"><div class="fill" style="width:{rate:.0f}%"></div></div>
{alert_html}
<div class="s"><h2>Per-LP Settlement Status</h2>
<table><thead><tr>
<th>LP Name</th><th class="n">Expected Amount</th><th class="n">Settled Amount</th>
<th>Wire Ref</th><th>Settlement Date</th><th>Status</th>
<th>Exception Reason</th><th>Action Taken</th>
</tr></thead>
<tbody>{lp_rows if lp_rows else no_lp}</tbody></table></div>
<div class="s"><h2>Settlement Breakdown by Status</h2>
<div class="breakdown-grid">
{breakdown_items if breakdown_items else no_bd}
</div></div>
{actions_html}
<div class="ft">
Generated {gen} &middot; Distribution Agent v1.0.0 &middot; EOD reconciliation &middot; Compute only &mdash; never moves money{audit_frag}
</div>
</div></body></html>"""

    with open(output_path, "w") as f:
        f.write(html)
    return output_path
