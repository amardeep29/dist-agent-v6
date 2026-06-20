"""
Waterfall Report Generator — HTML + JSON output.
"""
import json, os
from datetime import datetime

def generate_json_report(result, output_path):
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w") as f: json.dump(result, f, indent=2, default=str)
    return output_path

def _fmt(val):
    if val is None: return "—"
    try:
        v = float(val)
        return f"-${abs(v):,.2f}" if v < 0 else f"${v:,.2f}"
    except (TypeError, ValueError): return str(val)

def _badge(status):
    colors = {"OPEN": ("#15803d","#dcfce7"), "REOPENED": ("#15803d","#dcfce7"),
              "BLOCKED": ("#dc2626","#fef2f2"), "PASS": ("#15803d","#dcfce7"),
              "TRIGGERED": ("#dc2626","#fef2f2"), "FAIL": ("#dc2626","#fef2f2"),
              "HARD_STOP": ("#dc2626","#fef2f2"), "SOFT_STOP": ("#d97706","#fffbeb")}
    fg, bg = colors.get(str(status), ("#374151","#f3f4f6"))
    return f'<span style="background:{bg};color:{fg};padding:2px 10px;border-radius:4px;font-weight:600;font-size:0.85em;">{status}</span>'

_MONETARY_HINTS = {
    "amount", "total", "balance", "capital", "proceeds", "fee", "carry",
    "penalty", "principal", "payment", "invested", "distributed", "nav",
    "unreturned", "preferred", "profit", "residual", "catchup", "pref",
    "roc", "gain", "loss", "cost", "price", "value", "contribution",
    "commitment", "called", "unfunded", "payable", "receivable", "debit",
    "credit", "withholding", "net_pay", "wire", "interest", "mgmt",
}

def _is_monetary(key):
    """Return True if the key name suggests a dollar value."""
    k = str(key).lower()
    return any(h in k for h in _MONETARY_HINTS)


# ── GP redaction helpers ──────────────────────────────────────────────────────
# Substrings that mark a field / label / account as GP economics. When a report
# is rendered with show_gp=False (the default), anything matching is suppressed.
_GP_KEY_HINTS = (
    "gp_carry", "gp_portion", "gp_take_away", "gp_takeaway",
    "gp_catchup", "catchup", "carry_to_gp", "carried_interest",
    "total_gp", "gp_share",
)
_GP_LABEL_HINTS = (
    "gp carry", "gp catch", "carried interest", "gp portion",
    "gp take", "carry to gp", "gp share", "catch-up",
)


def _is_gp_key(key):
    """Return True if a dict key denotes GP economics (suppressed when redacted)."""
    k = str(key).lower()
    return any(h in k for h in _GP_KEY_HINTS)


def _is_gp_label(text):
    """Return True if a human label / account / memo denotes GP economics."""
    t = str(text).lower()
    return any(h in t for h in _GP_LABEL_HINTS)

def _smart_val(key, val):
    """Format a value: currency for monetary keys, plain number for counts."""
    if val is None:
        return "—"
    if isinstance(val, (int, float)):
        if _is_monetary(key):
            return _fmt(val)
        v = float(val)
        return f"{v:,.0f}" if v == int(v) else f"{v:,.2f}"
    return str(val)

def generate_html_report(result, output_path, *, show_gp=False):
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    fn = result.get("fund_name","Unknown"); sn = result.get("scenario_name",""); per = result.get("period","")
    et = result.get("event_type",""); gen = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    eu = result.get("european",{}); gate = eu.get("gate_status", result.get("gate_status",""))
    classes = result.get("class_waterfall",{})
    eu_sec = _class_html(classes, show_gp=show_gp) if classes and "classes" in classes else _eu_html(eu, show_gp=show_gp)
    am_sec = _am_html(result.get("american",{}))
    comp_sec = _kv_section("European vs American", result.get("comparison",{}))
    claw_sec = _kv_section("Clawback Test", result.get("clawback",{}))
    exports = result.get("ledger_exports",{})

    # GP redaction: only render GP carry KPI / ledger row when show_gp=True
    gp_kpi_card = (
        f'<div class="k"><div class="l">GP Carry</div>'
        f'<div class="v">{_fmt(result.get("total_gp"))}</div></div>'
        if show_gp else ""
    )
    gp_ledger_row = (
        f'<tr><td>carry_total (GP)</td><td class="n">{_fmt(exports.get("carry_total_gp"))}</td></tr>'
        if show_gp else ""
    )

    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><title>Waterfall — {fn} — {sn}</title>
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:'Inter',-apple-system,sans-serif;background:#f8fafc;color:#1e293b;line-height:1.6;padding:2rem}}
.c{{max-width:1000px;margin:0 auto}}
.hd{{background:#0f172a;color:white;padding:2rem;border-radius:12px;margin-bottom:2rem}}
.hd h1{{font-size:1.5rem;font-weight:700;margin-bottom:.5rem}}
.hd .m{{color:#94a3b8;font-size:.9rem}}.hd .m span{{margin-right:1.5rem}}
.s{{background:white;border-radius:12px;padding:1.5rem;margin-bottom:1.5rem;border:1px solid #e2e8f0}}
.s h2{{font-size:1.15rem;font-weight:700;color:#0f172a;margin-bottom:1rem;padding-bottom:.5rem;border-bottom:2px solid #e2e8f0}}
table{{width:100%;border-collapse:collapse;font-size:.9rem}}
th{{text-align:left;padding:.6rem .8rem;background:#f8fafc;font-weight:600;color:#475569;border-bottom:2px solid #e2e8f0}}
td{{padding:.6rem .8rem;border-bottom:1px solid #f1f5f9}}
.n{{text-align:right;font-variant-numeric:tabular-nums}}
.t td{{font-weight:700;background:#f8fafc;border-top:2px solid #e2e8f0}}
.g{{background:#fffbeb}}
.kg{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:1rem;margin-bottom:1rem}}
.k{{background:#f8fafc;border-radius:8px;padding:1rem;text-align:center}}
.k .l{{font-size:.8rem;color:#64748b;margin-bottom:.25rem}}.k .v{{font-size:1.4rem;font-weight:700;color:#0f172a}}
.ft{{text-align:center;color:#94a3b8;font-size:.8rem;margin-top:2rem;padding-top:1rem;border-top:1px solid #e2e8f0}}
</style></head><body><div class="c">
<div class="hd"><h1>{fn}</h1><div class="m">
<span>Scenario: <strong>{sn}</strong></span><span>Period: <strong>{per}</strong></span>
<span>Event: <strong>{et}</strong></span><span>Gate: {_badge(gate)}</span></div></div>
<div class="kg">
<div class="k"><div class="l">Total Distributed</div><div class="v">{_fmt(result.get('total_distributed'))}</div></div>
<div class="k"><div class="l">LP Take-Away</div><div class="v">{_fmt(result.get('total_lp'))}</div></div>
{gp_kpi_card}
<div class="k"><div class="l">Tie-Out</div><div class="v">{_badge('PASS' if abs(float(result.get('tie_out',0))) < 1 else 'FAIL')}</div></div>
</div>
{eu_sec}{am_sec}{comp_sec}{claw_sec}
<div class="s"><h2>Ledger Exports</h2><table>
<tr><td>dist_total (LP)</td><td class="n">{_fmt(exports.get('dist_total_lp'))}</td></tr>
{gp_ledger_row}
<tr><td>Gate</td><td>{_badge(gate)}</td></tr></table></div>
<div class="ft">Generated {gen} · Waterfall Engine v1.0.0 · Compute only — never moves money</div>
</div></body></html>"""
    with open(output_path, "w") as f: f.write(html)
    return output_path


# ── Universal Step Verification HTML ──────────────────────────────────────────

def generate_step_verification_html(step_name, dist_id, fund_name, inputs, outputs,
                                     checks, gate_status, output_path, audit_hash=None):
    """
    Generate a universal step-level HTML verification report.

    Args:
        step_name:   Skill / workflow step name (e.g. "dd-intake")
        dist_id:     Distribution or workflow run ID
        fund_name:   Human-readable fund name
        inputs:      dict of input parameters
        outputs:     dict of output values
        checks:      list of {"name": str, "status": "PASS"|"FAIL"|..., "detail": str}
        gate_status: Overall gate status for this step
        output_path: Where to write the HTML file
        audit_hash:  Optional audit-log hash for this event
    Returns:
        output_path
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    gen = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    # Build inputs table (uses _smart_val to avoid $-formatting counts)
    inp_rows = "".join(
        f"<tr><td>{k}</td><td class='n'>{_smart_val(k, v)}</td></tr>"
        for k, v in (inputs or {}).items()
    )

    # Build outputs table (uses _smart_val to avoid $-formatting counts)
    out_rows = "".join(
        f"<tr><td>{k}</td><td class='n'>{_smart_val(k, v)}</td></tr>"
        for k, v in (outputs or {}).items()
    )

    # Build checks table
    chk_rows = "".join(
        f"<tr><td>{c.get('name','')}</td><td>{_badge(c.get('status',''))}</td><td>{c.get('detail','')}</td></tr>"
        for c in (checks or [])
    )

    pass_count = sum(1 for c in (checks or []) if c.get("status") == "PASS")
    total_count = len(checks or [])

    audit_card = ""
    if audit_hash:
        audit_card = (
            f"<div class='k'><div class='l'>Audit Hash</div>"
            f"<div class='v' style='font-size:.65rem;word-break:break-all'>{audit_hash[:24]}…</div></div>"
        )

    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><title>Verification — {step_name} — {dist_id}</title>
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:'Inter',-apple-system,sans-serif;background:#f8fafc;color:#1e293b;line-height:1.6;padding:2rem}}
.c{{max-width:900px;margin:0 auto}}
.hd{{background:#0f172a;color:white;padding:2rem;border-radius:12px;margin-bottom:2rem}}
.hd h1{{font-size:1.5rem;font-weight:700;margin-bottom:.5rem}}
.hd .m{{color:#94a3b8;font-size:.9rem}}.hd .m span{{margin-right:1.5rem}}
.s{{background:white;border-radius:12px;padding:1.5rem;margin-bottom:1.5rem;border:1px solid #e2e8f0}}
.s h2{{font-size:1.15rem;font-weight:700;color:#0f172a;margin-bottom:1rem;padding-bottom:.5rem;border-bottom:2px solid #e2e8f0}}
table{{width:100%;border-collapse:collapse;font-size:.9rem}}
th{{text-align:left;padding:.6rem .8rem;background:#f8fafc;font-weight:600;color:#475569;border-bottom:2px solid #e2e8f0}}
td{{padding:.6rem .8rem;border-bottom:1px solid #f1f5f9}}
.n{{text-align:right;font-variant-numeric:tabular-nums}}
.kg{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:1rem;margin-bottom:1rem}}
.k{{background:#f8fafc;border-radius:8px;padding:1rem;text-align:center}}
.k .l{{font-size:.8rem;color:#64748b;margin-bottom:.25rem}}.k .v{{font-size:1.3rem;font-weight:700;color:#0f172a}}
.ft{{text-align:center;color:#94a3b8;font-size:.8rem;margin-top:2rem;padding-top:1rem;border-top:1px solid #e2e8f0}}
</style></head><body><div class="c">
<div class="hd"><h1>Step Verification: {step_name}</h1><div class="m">
<span>Fund: <strong>{fund_name}</strong></span><span>Dist ID: <strong>{dist_id}</strong></span>
<span>Generated: <strong>{gen}</strong></span></div></div>
<div class="kg">
<div class="k"><div class="l">Step</div><div class="v">{step_name}</div></div>
<div class="k"><div class="l">Gate Status</div><div class="v">{_badge(gate_status)}</div></div>
<div class="k"><div class="l">Checks</div><div class="v">{pass_count}/{total_count} PASS</div></div>
{audit_card}
</div>
<div class="s"><h2>Inputs</h2><table><thead><tr><th>Parameter</th><th>Value</th></tr></thead>
<tbody>{inp_rows if inp_rows else "<tr><td colspan='2'>No inputs recorded</td></tr>"}</tbody></table></div>
<div class="s"><h2>Verification Checks</h2><table><thead><tr><th>Check</th><th>Status</th><th>Detail</th></tr></thead>
<tbody>{chk_rows if chk_rows else "<tr><td colspan='3'>No checks recorded</td></tr>"}</tbody></table></div>
<div class="s"><h2>Outputs</h2><table><thead><tr><th>Field</th><th>Value</th></tr></thead>
<tbody>{out_rows if out_rows else "<tr><td colspan='2'>No outputs recorded</td></tr>"}</tbody></table></div>
<div class="ft">Distribution Agent v1.0.0 · Step verification · Compute only — never moves money{' · Audit: ' + audit_hash[:16] + '…' if audit_hash else ''}</div>
</div></body></html>"""
    with open(output_path, "w") as f: f.write(html)
    return output_path


# ── Workflow Summary HTML (main deliverable alongside JSON) ───────────────────

def generate_workflow_summary_html(dist_id, fund_name, workflow_type, steps,
                                    totals, output_path, audit_hashes=None,
                                    *, show_gp=False):
    """
    Generate a workflow-level HTML dashboard — the primary HTML deliverable.

    Args:
        dist_id:       Distribution / workflow run ID
        fund_name:     Human-readable fund name
        workflow_type:  e.g. "Distribution", "Capital Call", "Waterfall"
        steps:         list of dicts, each:
                         {"name": str, "gate_status": str, "started": str,
                          "completed": str, "summary": str,
                          "checks_passed": int, "checks_total": int}
        totals:        dict of summary KPIs, e.g.
                         {"total_distributed": ..., "lp_take_away": ...,
                          "gp_carry": ..., "lp_count": ..., "steps_completed": ...}
        output_path:   Where to write the HTML file
        audit_hashes:  Optional dict {step_name: hash} for audit trail references
    Returns:
        output_path
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    gen = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    hashes = audit_hashes or {}

    # ── KPI cards ── (GP economics suppressed unless show_gp=True)
    kpi_cards = ""
    for k, v in (totals or {}).items():
        if not show_gp and _is_gp_key(k):
            continue
        label = k.replace("_", " ").title()
        display = _smart_val(k, v) if isinstance(v, (int, float)) else (_badge(v) if k == "overall_gate" else str(v))
        kpi_cards += f"<div class='k'><div class='l'>{label}</div><div class='v'>{display}</div></div>\n"

    # ── Steps table ──
    step_rows = ""
    for i, s in enumerate(steps or [], 1):
        name = s.get("name", "")
        gate = s.get("gate_status", "")
        cp = s.get("checks_passed", 0)
        ct = s.get("checks_total", 0)
        summary = s.get("summary", "")
        h = hashes.get(name, "")
        hash_cell = f"<span style='font-size:.7em;color:#64748b'>{h[:12]}…</span>" if h else "—"
        step_rows += (
            f"<tr><td>{i}</td><td><strong>{name}</strong></td>"
            f"<td>{_badge(gate)}</td><td class='n'>{cp}/{ct}</td>"
            f"<td>{summary}</td><td>{hash_cell}</td></tr>\n"
        )

    # ── Overall gate ──
    statuses = [s.get("gate_status", "") for s in (steps or [])]
    if "HARD_STOP" in statuses:
        overall = "HARD_STOP"
    elif "SOFT_STOP" in statuses:
        overall = "SOFT_STOP"
    elif "FAIL" in statuses:
        overall = "FAIL"
    elif all(s == "PASS" for s in statuses):
        overall = "PASS"
    else:
        overall = "IN_PROGRESS"

    total_pass = sum(1 for s in statuses if s == "PASS")
    total_steps = len(statuses)

    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"><title>Workflow Summary — {dist_id}</title>
<style>
*{{margin:0;padding:0;box-sizing:border-box}}
body{{font-family:'Inter',-apple-system,sans-serif;background:#f8fafc;color:#1e293b;line-height:1.6;padding:2rem}}
.c{{max-width:1100px;margin:0 auto}}
.hd{{background:#0f172a;color:white;padding:2rem;border-radius:12px;margin-bottom:2rem}}
.hd h1{{font-size:1.5rem;font-weight:700;margin-bottom:.5rem}}
.hd .m{{color:#94a3b8;font-size:.9rem}}.hd .m span{{margin-right:1.5rem}}
.s{{background:white;border-radius:12px;padding:1.5rem;margin-bottom:1.5rem;border:1px solid #e2e8f0}}
.s h2{{font-size:1.15rem;font-weight:700;color:#0f172a;margin-bottom:1rem;padding-bottom:.5rem;border-bottom:2px solid #e2e8f0}}
table{{width:100%;border-collapse:collapse;font-size:.9rem}}
th{{text-align:left;padding:.6rem .8rem;background:#f8fafc;font-weight:600;color:#475569;border-bottom:2px solid #e2e8f0}}
td{{padding:.6rem .8rem;border-bottom:1px solid #f1f5f9}}
.n{{text-align:right;font-variant-numeric:tabular-nums}}
.kg{{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:1rem;margin-bottom:1rem}}
.k{{background:#f8fafc;border-radius:8px;padding:1rem;text-align:center}}
.k .l{{font-size:.8rem;color:#64748b;margin-bottom:.25rem}}.k .v{{font-size:1.3rem;font-weight:700;color:#0f172a}}
.bar{{height:8px;border-radius:4px;background:#e2e8f0;margin-top:1rem;overflow:hidden}}
.bar .fill{{height:100%;border-radius:4px;background:#15803d;transition:width .3s}}
.ft{{text-align:center;color:#94a3b8;font-size:.8rem;margin-top:2rem;padding-top:1rem;border-top:1px solid #e2e8f0}}
</style></head><body><div class="c">
<div class="hd"><h1>{workflow_type} Workflow Summary</h1><div class="m">
<span>Fund: <strong>{fund_name}</strong></span>
<span>ID: <strong>{dist_id}</strong></span>
<span>Generated: <strong>{gen}</strong></span>
<span>Overall: {_badge(overall)}</span></div></div>
<div class="kg">
<div class="k"><div class="l">Steps Passed</div><div class="v">{total_pass}/{total_steps}</div></div>
{kpi_cards}
</div>
<div class="bar"><div class="fill" style="width:{(total_pass/max(total_steps,1))*100:.0f}%"></div></div>
<div class="s"><h2>Step-by-Step Results</h2>
<table><thead><tr><th>#</th><th>Step</th><th>Gate</th><th>Checks</th><th>Summary</th><th>Audit</th></tr></thead>
<tbody>{step_rows if step_rows else "<tr><td colspan='6'>No steps recorded</td></tr>"}</tbody></table></div>
<div class="ft">Distribution Agent v1.0.0 · Workflow summary · Compute only — never moves money</div>
</div></body></html>"""
    with open(output_path, "w") as f: f.write(html)
    return output_path


def _eu_html(eu, *, show_gp=False):
    if not eu: return ""
    rows = [("Proceeds",eu.get("proceeds")),("Cum. proceeds",eu.get("cum_realised_proceeds")),
            ("Cum. gain/(loss)",eu.get("cum_realised_gain_loss")),
            ("Tier 1 — ROC → LP",eu.get("tier1_roc_to_lp")),("  LP unreturned after",eu.get("lp_unreturned_after")),
            ("Tier 2 — Preferred → LP",eu.get("tier2_preferred"))]
    tb = "".join(f"<tr><td>{l}</td><td class='n'>{_fmt(v)}</td></tr>" for l,v in rows)
    tb += f'<tr class="g"><td>Loss-Recoupment Gate</td><td class="n">{_badge(eu.get("gate_status",""))}</td></tr>'
    if show_gp:
        tb += f"<tr><td>Tier 3 — GP Catch-Up</td><td class='n'>{_fmt(eu.get('tier3_gp_catchup'))}</td></tr>"
    tb += f"<tr><td>Tier 4 — LP (80%)</td><td class='n'>{_fmt(eu.get('tier4_lp_portion'))}</td></tr>"
    if show_gp:
        tb += f"<tr><td>Tier 4 — GP (20%)</td><td class='n'>{_fmt(eu.get('tier4_gp_portion'))}</td></tr>"
    tb += f'<tr class="t"><td>TOTAL TO LPs</td><td class="n">{_fmt(eu.get("total_to_lp"))}</td></tr>'
    if show_gp:
        tb += f'<tr class="t"><td>TOTAL GP CARRY</td><td class="n">{_fmt(eu.get("total_gp_carry"))}</td></tr>'
    tb += f'<tr class="t"><td>TIE-OUT</td><td class="n">{_fmt(eu.get("tie_out"))}</td></tr>'
    return f'<div class="s"><h2>European Waterfall (Whole-Fund — Booked)</h2><table>{tb}</table></div>'

def _class_html(cw, *, show_gp=False):
    cls = cw.get("classes",{}); ft = cw.get("fund_total",{}); gate = cw.get("gate_status","")
    cn = list(cls.keys()); hd = "".join(f"<th class='n'>{c}</th>" for c in cn) + "<th class='n'>Fund Total</th>"
    def row(l,f,t=False):
        c = ' class="t"' if t else ""
        cells = "".join(f"<td class='n'>{_fmt(cls[n].get(f))}</td>" for n in cn)
        cells += f"<td class='n'>{_fmt(ft.get(f,sum(float(cls[n].get(f,0)) for n in cn)))}</td>"
        return f"<tr{c}><td>{l}</td>{cells}</tr>"
    tb = row("Invested capital","invested_capital")+row("Proceeds","proceeds_pro_rata")
    tb += row("Preferred","preferred_return")+row("1. ROC → LP","tier1_roc")+row("2. Pref → LP","tier2_pref")
    tb += row("  Profit after ROC+pref","profit_after_roc_pref")
    tb += f'<tr class="g"><td>Gate</td>'+"".join(f"<td class='n'>{_badge(gate)}</td>" for _ in cn)+f"<td class='n'>{_badge(gate)}</td></tr>"
    if show_gp:
        tb += row("3. GP Catch-Up","tier3_gp_catchup")
    tb += row("4. Mgmt Fees","tier4_mgmt_fees")
    tb += row("  Residual","residual_carry_base")
    if show_gp:
        tb += row("  Carry → GP","carry_to_gp")
    tb += row("  Carry → LP","carry_to_lp")
    if show_gp:
        tb += row("GP Take-Away","gp_take_away",True)
    tb += row("LP Take-Away","lp_take_away",True)
    tb += row("Total","total_distributed",True)+row("Tie-Out","tie_out")
    return f'<div class="s"><h2>Class-Level European Waterfall</h2><table><thead><tr><th>Line</th>{hd}</tr></thead><tbody>{tb}</tbody></table></div>'

def _am_html(am):
    if not am: return ""
    tb = "".join(f"<tr><td>{k.replace('_',' ').title()}</td><td class='n'>{_fmt(v) if isinstance(v,(int,float)) else str(v)}</td></tr>" for k,v in am.items() if k != "deal")
    return f'<div class="s"><h2>American Waterfall — {am.get("deal","")} (Comparison Only)</h2><table>{tb}</table></div>'

def _kv_section(title, d):
    if not d: return ""
    tb = "".join(f"<tr><td>{k.replace('_',' ').title()}</td><td class='n'>{_badge(v) if 'verdict' in k else _fmt(v)}</td></tr>" for k,v in d.items())
    return f'<div class="s"><h2>{title}</h2><table>{tb}</table></div>'


# ── Re-exports: all report generators importable from dist_core.report ────────
from dist_core._report_validation_calc import (
    generate_validation_report_html,
    generate_calculation_report_html,
)
from dist_core._report_tult import (
    generate_tult_receivable_html,
    generate_tult_settlement_html,
)
from dist_core._report_notice_eod import (
    generate_notice_html,
    generate_eod_report_html,
)
from dist_core._report_xlsx_alloc_val import (
    generate_allocation_xlsx,
    generate_validation_xlsx,
)
from dist_core._report_xlsx_tult_eod import (
    generate_tult_receivable_xlsx,
    generate_tult_settlement_xlsx,
    generate_eod_xlsx,
)
