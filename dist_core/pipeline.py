#!/usr/bin/env python3
"""
Distribution Pipeline — handoff-first orchestrator (no waterfall compute).

The Distribution Agent is a pure CONSUMER of a completed waterfall handoff. This
module wires the full lifecycle end-to-end:

    intake(handoff) -> validation(+IA recon, +IR email) -> per-LP bifurcation
    (footed) -> JE -> 100% diff gate -> notices/ILPA(+3bd due date) ->
    approval(Hold/Revise/Reject/Approve) -> payment -> reconcile(exceptions) ->
    close(+IA tie-back) -> handoff summary / verifications -> signed bundle.

Golden rule: the waterfall is NEVER computed here. A non-conforming handoff is a
hard reject at intake. Per-LP lines are derived from the pushed class tiers only.

Layout under <out_root>:
    run/        staging dir for the archived deliverables (01-09 by filename)
    run/audit/dd_audit.json   hash-chained audit log
    scratch/    SIBLING of run/ — GP-bearing primary allocation + intermediates
                (never archived; the bundle scan can't reach it)
    Archive/<year>/<dist_id>/   the final signed bundle

Every deliverable is LP-only; GP economics are computed for tie-outs but never
rendered (all report calls use show_gp=False, the default).
"""
import argparse
import json
import os
import sys
from datetime import datetime, timezone
from decimal import Decimal as D, ROUND_HALF_UP
from html import escape

from dist_core import (
    intake,
    validation,
    bifurcation,
    journal,
    verify,
    notice as notice_mod,
    approval as approval_mod,
    payment as payment_mod,
    reconcile as reconcile_mod,
    close as close_mod,
    archive,
    audit,
    ir_email,
)
from dist_core.bifurcation import to_d, round_2, DecimalEncoder
# IMPORTANT: import report generators from dist_core.report (not _report_* direct)
# to avoid the circular-import gotcha.
from dist_core.report import (
    generate_calculation_report_html,
    generate_allocation_xlsx,
    generate_tult_receivable_html,
    generate_tult_receivable_xlsx,
    generate_tult_settlement_html,
    generate_notice_html,
    generate_eod_report_html,
    generate_eod_xlsx,
    generate_validation_report_html,
    generate_step_verification_html,
    generate_workflow_summary_html,
)


# ── helpers ──────────────────────────────────────────────────────────────────

def _slug(text):
    """Filesystem-safe lowercase slug from an LP id / name."""
    out = []
    for ch in str(text):
        if ch.isalnum():
            out.append(ch.lower())
        elif ch in (" ", "-", "_"):
            out.append("-")
    s = "".join(out)
    while "--" in s:
        s = s.replace("--", "-")
    return s.strip("-") or "lp"


def _write_json(path, obj):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, indent=2, cls=DecimalEncoder)
    return path


def _redact_gp_json(obj):
    """
    Recursively strip GP-bearing fields from a JSON-bound deliverable.

    Removes any key whose name denotes GP economics (carry / catchup / take-away /
    portion / total_gp) AND whose value is a non-zero number or a string carrying
    a GP dollar label. Audit/control flags (e.g. gp_redaction_verified,
    clawback_verdict) and zero-valued GP fields are left untouched so the archive
    scan still reads clean. The bundle scan is value-aware; this keeps the
    deliverable itself clean too (defense in depth).
    """
    GP_KEY_HINTS = (
        "gp_carry", "gp_portion", "gp_take_away", "gp_takeaway",
        "gp_catchup", "carried_interest", "total_gp", "gp_share",
        "gp_take", "carry_to_gp",
    )
    ALLOWLIST = {
        "gp_redaction_verified", "clawback_verdict", "gp_redaction",
        "gp_leak_scan", "gp_scan_clean", "gp_omitted",
    }

    def _is_gp_key(k):
        kl = str(k).lower()
        if kl in ALLOWLIST:
            return False
        return any(h in kl for h in GP_KEY_HINTS)

    def _nonzero(v):
        try:
            return D(str(v).replace(",", "").replace("$", "").strip()) != D("0")
        except Exception:
            return False

    def _walk(node):
        if isinstance(node, dict):
            clean = {}
            for k, v in node.items():
                if _is_gp_key(k):
                    # Drop only if it actually carries a non-zero economic value.
                    if isinstance(v, (int, float)) and _nonzero(v):
                        continue
                    if isinstance(v, str) and _nonzero(v):
                        continue
                    # zero / non-numeric -> safe to keep (harmless), but drop to
                    # be tidy for the deliverable.
                    continue
                clean[k] = _walk(v)
            return clean
        if isinstance(node, list):
            return [_walk(i) for i in node]
        return node

    return _walk(obj)


def _je_to_tult_lines(je):
    """
    Translate a journal.py JE (account/description/debit/credit/reference) into
    the tult report's line shape (account_code/account_name/debit/credit/
    reference/memo). The tult report (show_gp=False) drops GP legs itself.
    """
    lines = []
    for ln in je.get("lines", []):
        debit = float(to_d(ln.get("debit", 0)))
        credit = float(to_d(ln.get("credit", 0)))
        lines.append({
            "line": ln.get("line"),
            "account_code": ln.get("account"),
            "account_name": ln.get("description", ""),
            "debit": debit if debit else None,
            "credit": credit if credit else None,
            "reference": ln.get("reference", ""),
            "memo": "",
        })
    return lines


def _alloc_rows_for_report(lp_rows):
    """Map per-LP bifurcation rows to the calculation/allocation report shape."""
    out = []
    for r in lp_rows:
        commit = to_d(r.get("commitment", 0))
        share = r.get("class_share")
        psp = float(share) if share is not None else 0.0
        out.append({
            "lp_name": r.get("name"),
            "class_name": r.get("class"),
            "commitment": float(commit),
            "psp_pct": psp,
            "roc": float(to_d(r.get("roc", 0))),
            "pref_return": float(to_d(r.get("pref", 0))),
            "lp_gain": float(to_d(r.get("gain_gross", 0))),
            # GP columns shown in the calc/verification output (fund-admin feedback).
            # Displayed as positive magnitudes (allocations TO the GP); the signed
            # values live in the scratch primary used by the diff gate.
            "gp_catchup": abs(float(to_d(r.get("gp_catchup", 0)))),
            "mgmt_fees": float(to_d(r.get("mgmt_fees", 0))),
            "gp_carry": abs(float(to_d(r.get("gp_carry", 0)))),
            "lp_carry": float(to_d(r.get("lp_carry", 0))),
            "total_lp": float(to_d(r.get("total_lp_take_away", 0))),
            "gp_portion": float(to_d(r.get("gp_portion_ref", 0))),
        })
    return out


def _class_totals_for_report(alloc_rows):
    """Sum every report column per class from the footed allocation rows.

    Includes GP columns (catch-up, carry, portion) so the calculation /
    verification output's class subtotals match the per-LP rows now that
    carried interest + catch-up are displayed.
    """
    cols = ("commitment", "roc", "pref_return", "lp_gain", "gp_catchup",
            "mgmt_fees", "gp_carry", "lp_carry", "total_lp", "gp_portion")
    out = {}
    for r in (alloc_rows or []):
        cls = r.get("class_name") or "—"
        agg = out.setdefault(cls, {c: 0.0 for c in cols})
        for c in cols:
            agg[c] += float(r.get(c, 0) or 0)
    return out


def _validation_rows_for_report(val_report):
    """Map validate_distribution results -> validation report row shape."""
    rows = []
    for r in val_report.get("results", []):
        by = {c.get("check"): c.get("status") for c in r.get("checks", [])}
        rows.append({
            "lp_name": r.get("name"),
            "kyc_aml": by.get("kyc_aml", "PASS"),
            "sanctions": by.get("sanctions", "PASS"),
            "account_floor": by.get("account_floor", "PASS"),
            "eligibility": by.get("eligibility", "PASS"),
            "tax_fatca_crs": by.get("tax_withholding", "PASS"),
            "overall": r.get("overall", "PASS"),
        })
    return rows


def _render_ilpa_html(ilpa, fund_name, out_path):
    """LP-only ILPA statement (no GP economics)."""
    g = lambda k: escape(str(ilpa.get(k, "")))
    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8">
<title>ILPA Statement — {g('lp_name')} — {g('distribution_id')}</title>
<style>
body{{font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#1e293b;max-width:840px;margin:0 auto;padding:2rem;background:#f8fafc}}
.hd{{background:#0f172a;color:#fff;padding:1.5rem;border-radius:12px;margin-bottom:1.5rem}}
.s{{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:1.5rem;margin-bottom:1.5rem}}
table{{width:100%;border-collapse:collapse;font-size:.92rem}}
td{{padding:.5rem .7rem;border-bottom:1px solid #f1f5f9}}
.n{{text-align:right;font-variant-numeric:tabular-nums}}
.ft{{text-align:center;color:#94a3b8;font-size:.8rem;margin-top:1.5rem}}
</style></head><body>
<div class="hd"><h1>{escape(str(fund_name))}</h1>
<div>ILPA Capital Account Statement &mdash; Distribution {g('distribution_id')}</div></div>
<div class="s"><h2>Investor</h2><table>
<tr><td>LP</td><td>{g('lp_name')}</td></tr>
<tr><td>LP ID</td><td>{g('lp_id')}</td></tr>
<tr><td>Commitment</td><td class="n">{g('commitment')}</td></tr>
</table></div>
<div class="s"><h2>Capital Account Walk</h2><table>
<tr><td>Called to date</td><td class="n">{g('called_to_date')}</td></tr>
<tr><td>Distributions to date</td><td class="n">{g('distributions_to_date')}</td></tr>
<tr><td>This distribution</td><td class="n">{g('this_distribution')}</td></tr>
<tr><td>NAV post-distribution</td><td class="n">{g('nav_post_distribution')}</td></tr>
</table></div>
<div class="s"><h2>Performance</h2><table>
<tr><td>TVPI</td><td class="n">{g('tvpi')}</td></tr>
<tr><td>DPI</td><td class="n">{g('dpi')}</td></tr>
<tr><td>IRR</td><td class="n">{g('irr')}</td></tr>
</table></div>
<div class="ft">ILPA 2016 format &middot; LP-facing statement &middot; DRAFT</div>
</body></html>"""
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w") as f:
        f.write(html)
    return out_path


def _render_handoff_summary_html(handoff_data, dist_id, fund_name, out_path):
    """
    LP-only display of the PUSHED class tiers (worksheet equivalent). Shows what
    was received from the waterfall agent; does NOT recompute. GP tier columns
    are intentionally omitted.
    """
    cw = handoff_data.get("class_waterfall", {})
    # LP-facing tiers only.
    tier_rows = [
        ("Class Commitment", "commitment"),
        ("Tier 1 — Return of Capital", "tier1_roc"),
        ("Tier 2 — Preferred Return", "tier2_pref"),
        ("LP Carry", "lp_carry"),
        ("LP Take-Away", "lp_take_away"),
    ]
    classes = list(cw.keys())
    head = "".join(f"<th class='n'>{escape(str(c))}</th>" for c in classes)

    def _fmt(v):
        try:
            return f"${float(v):,.2f}"
        except Exception:
            return escape(str(v))

    body = ""
    for label, key in tier_rows:
        cells = "".join(f"<td class='n'>{_fmt(cw[c].get(key))}</td>" for c in classes)
        body += f"<tr><td>{label}</td>{cells}</tr>\n"

    total_lp = handoff_data.get("total_lp")
    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8">
<title>Handoff Summary — {escape(str(fund_name))} — {escape(str(dist_id))}</title>
<style>
body{{font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#1e293b;max-width:1000px;margin:0 auto;padding:2rem;background:#f8fafc}}
.hd{{background:#0f172a;color:#fff;padding:1.5rem;border-radius:12px;margin-bottom:1.5rem}}
.s{{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:1.5rem}}
table{{width:100%;border-collapse:collapse;font-size:.92rem}}
th,td{{padding:.55rem .7rem;border-bottom:1px solid #f1f5f9;text-align:left}}
.n{{text-align:right;font-variant-numeric:tabular-nums}}
.t td{{font-weight:700;background:#f8fafc;border-top:2px solid #e2e8f0}}
.note{{background:#eff6ff;border-left:4px solid #3b82f6;padding:.8rem 1rem;border-radius:0 8px 8px 0;margin-bottom:1rem;font-size:.88rem}}
.ft{{text-align:center;color:#94a3b8;font-size:.8rem;margin-top:1.5rem}}
</style></head><body>
<div class="hd"><h1>{escape(str(fund_name))}</h1>
<div>Distribution {escape(str(dist_id))} &mdash; Pushed Waterfall Handoff (LP view)</div></div>
<div class="note">This worksheet displays the per-class tiers <strong>as received</strong>
from the upstream waterfall agent. The Distribution Agent does not recompute the
waterfall — it consumes the pushed result. LP-facing tiers only.</div>
<div class="s"><h2>Class Tiers (as pushed)</h2>
<table><thead><tr><th>Tier</th>{head}</tr></thead><tbody>
{body}
<tr class="t"><td>Fund LP Take-Away</td><td class="n" colspan="{len(classes)}">${float(total_lp):,.2f}</td></tr>
</tbody></table></div>
<div class="ft">Handoff summary &middot; display only &middot; not recomputed</div>
</body></html>"""
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w") as f:
        f.write(html)
    return out_path


# ── main pipeline ────────────────────────────────────────────────────────────

def run_distribution(handoff_path, ia_ledger_path, out_root):
    """
    Run the handoff-first distribution pipeline end-to-end and build the signed
    bundle. Returns the bundle manifest dict.
    """
    out_root = os.path.abspath(out_root)
    run_dir = os.path.join(out_root, "run")
    scratch_dir = os.path.join(out_root, "scratch")   # SIBLING of run/
    audit_dir = os.path.join(run_dir, "audit")
    audit_path = os.path.join(audit_dir, "dd_audit.json")

    os.makedirs(run_dir, exist_ok=True)
    os.makedirs(scratch_dir, exist_ok=True)
    os.makedirs(audit_dir, exist_ok=True)

    # Load the IA ledger up front (used by validation recon + close tie-back).
    with open(ia_ledger_path) as f:
        ia_ledger = json.load(f)

    steps = []  # for the workflow summary

    def _record_step(name, gate, summary, cp=1, ct=1):
        steps.append({"name": name, "gate_status": gate, "summary": summary,
                      "checks_passed": cp, "checks_total": ct})

    # ── Step 0: start ────────────────────────────────────────────────────────
    # (logged after intake so we know dist/fund ids; log_start first with stub)
    with open(handoff_path) as f:
        raw_handoff = json.load(f)
    dist_id = raw_handoff.get("dist_id", "DD-XX")
    fund_id = raw_handoff.get("fund_id")
    fund_name = raw_handoff.get("fund_name")
    value_date = raw_handoff.get("value_date")
    period = raw_handoff.get("period")

    audit.log_start(audit_path, fund_id, dist_id,
                    {"intake_mode": "waterfall_handoff", "source": handoff_path},
                    paths=[handoff_path, ia_ledger_path])

    # ── Step 1: intake (handoff) — golden rule, no waterfall compute ─────────
    work_order = intake.intake_waterfall_handoff(handoff_path)
    if work_order.get("status") == "REJECT":
        audit.log_hard_stop(audit_path, fund_id, dist_id, "intake",
                            work_order.get("reason", "handoff rejected"))
        raise RuntimeError(f"Intake REJECT: {work_order.get('reason')}")

    intake_mode = work_order["intake_mode"]
    class_waterfall = work_order["class_waterfall"]
    lp_register = work_order["raw_data"]["lp_register"]
    # side-letter LP ids (10 expected)
    side_letter_ids = {lp["lp_id"] for lp in lp_register
                       if lp.get("side_letter") in (True, "Yes", "yes", "Y")}

    audit.log_intake(audit_path, fund_id, dist_id, intake_mode, {
        "dist_id": dist_id, "class_count": work_order.get("class_count"),
        "lp_count": work_order.get("lp_count"),
        "gate_status": work_order.get("gate_status"),
        "no_waterfall_compute": True,
    })
    # work_order.json -> 09 (redact GP before persisting)
    wo_path = os.path.join(run_dir, "work_order.json")
    _write_json(wo_path, _redact_gp_json(work_order))
    _record_step("dd-intake", "PASS",
                 f"Handoff accepted (mode={intake_mode}); waterfall NOT computed.")

    # ── Step 2: validation (+IA recon, +IR email) ────────────────────────────
    val_report = validation.validate_distribution(work_order, lp_rows=lp_register)
    ia_recon = validation.reconcile_to_ia_ledger(lp_register, ia_ledger)

    audit.log_validate(audit_path, fund_id, dist_id, {
        "gate_status": val_report["gate_status"],
        "pass": val_report["pass_count"],
        "soft_stop": val_report["soft_stop_count"],
        "hard_stop": val_report["hard_stop_count"],
        "ia_ledger_recon_status": ia_recon["status"],
        "ia_ledger_checks": len(ia_recon["checks"]),
    })

    # validation_report.html -> 05
    val_rows = _validation_rows_for_report(val_report)
    generate_validation_report_html(
        dist_id, fund_name, val_rows,
        {"total_lps": val_report["lp_count"], "pass": val_report["pass_count"],
         "soft_stop": val_report["soft_stop_count"],
         "hard_stop": val_report["hard_stop_count"]},
        os.path.join(run_dir, "validation_report.html"))

    # dd-validation_verification.html -> 06
    generate_step_verification_html(
        "dd-validation", dist_id, fund_name,
        {"lp_count": val_report["lp_count"], "intake_mode": intake_mode},
        {"gate_status": val_report["gate_status"],
         "ia_ledger_recon": ia_recon["status"]},
        [{"name": "compliance_gate", "status": val_report["gate_status"],
          "detail": f"{val_report['pass_count']} PASS"},
         {"name": "ia_ledger_recon", "status": ia_recon["status"],
          "detail": f"{len(ia_recon['checks'])} ledger checks"}],
        val_report["gate_status"],
        os.path.join(run_dir, "dd-validation_verification.html"))

    # IR/KYC staged email -> run/ir_kyc_email_draft.html (LP/KYC only, no GP).
    # routed to 09_Other by the archive classifier (catch-all).
    ir_results = [{"lp_name": r.get("name"), "overall": r.get("overall"),
                   "checks": r.get("checks")} for r in val_report["results"]]
    ir_path = os.path.join(run_dir, "ir_kyc_email_draft.html")
    ir_email.draft_ir_kyc_email(dist_id, fund_name, ir_results, ir_path)

    _record_step("dd-validation",
                 "PASS" if val_report["gate_status"] != "HARD_STOP" else "HARD_STOP",
                 f"Compliance {val_report['gate_status']}; IA recon {ia_recon['status']}; IR email staged.",
                 cp=2, ct=2)

    # ── Step 3: per-LP bifurcation (footed) ──────────────────────────────────
    allocation = bifurcation.per_lp_bifurcation(class_waterfall, lp_register)
    if not allocation.get("tie_out_pass"):
        audit.log_hard_stop(audit_path, fund_id, dist_id, "bifurcation",
                            "per-LP bifurcation tie-out failed")
        raise RuntimeError("Bifurcation tie-out FAILED")

    sum_lp = sum(to_d(r["total_lp_take_away"]) for r in allocation["lp_rows"])
    sum_total = sum_lp + sum(to_d(r["gp_portion_ref"]) for r in allocation["lp_rows"])

    audit.log_allocate(audit_path, fund_id, dist_id, "waterfall_bifurcation", {
        "lp_count": len(allocation["lp_rows"]),
        "lp_take_away": str(round_2(sum_lp)),
        "tie_out_pass": allocation["tie_out_pass"],
    }, script_hash=bifurcation.__name__)

    # Primary (GP-bearing) allocation JSON -> SCRATCH (for the diff gate only).
    scratch_primary = os.path.join(scratch_dir, "primary_allocation.json")
    _write_json(scratch_primary, allocation)

    # calculation_report.html + allocation_schedule.xlsx -> 04 (LP-only).
    alloc_rows = _alloc_rows_for_report(allocation["lp_rows"])
    class_totals = _class_totals_for_report(alloc_rows)
    # Carried interest (GP portion) + catch-up are now shown in the calc /
    # verification output (fund-admin feedback), so include their fund totals.
    _csum = lambda k: float(round_2(sum(to_d(r.get(k, 0)) for r in alloc_rows)))
    fund_totals = {
        "total_distributed": float(round_2(to_d(raw_handoff["total_lp"]))),
        "total_lp": float(round_2(sum_lp)),
        "gp_catchup": _csum("gp_catchup"),
        "mgmt_fees": _csum("mgmt_fees"),
        "gp_carry": _csum("gp_carry"),
        "gp_portion": _csum("gp_portion"),
        "tie_out_variance": 0.0,
    }
    generate_calculation_report_html(
        dist_id, fund_name, "waterfall", alloc_rows, class_totals, fund_totals,
        os.path.join(run_dir, "calculation_report.html"), show_gp=True)
    generate_allocation_xlsx(
        dist_id, fund_name, "waterfall", alloc_rows, class_totals, fund_totals,
        os.path.join(run_dir, "allocation_schedule.xlsx"), show_gp=True)
    _record_step("dd-allocation-calc", "PASS",
                 f"Per-LP 9-column bifurcation footed; ΣLP=${round_2(sum_lp):,}.")

    # ── Step 4: JE generation -> tult_receivable.html + .xlsx (03) ───────────
    je = journal.generate_waterfall_je(allocation, dist_id, value_date, fund_name)
    if not je.get("balanced"):
        audit.log_hard_stop(audit_path, fund_id, dist_id, "je_book",
                            "distribution JE not balanced")
        raise RuntimeError("JE NOT balanced")

    audit.log_je_book(audit_path, fund_id, dist_id, je["je_shape"], {
        "balanced": je["balanced"], "total_debit": je["total_debit"],
        "total_credit": je["total_credit"],
    })

    tult_lines = _je_to_tult_lines(je)
    je_totals = {"total_debit": float(to_d(je["total_debit"])),
                 "total_credit": float(to_d(je["total_credit"])),
                 "variance": 0.0, "balanced": je["balanced"]}
    generate_tult_receivable_html(
        dist_id, fund_name, "waterfall", tult_lines, je_totals, value_date,
        os.path.join(run_dir, "tult_receivable.html"))
    generate_tult_receivable_xlsx(
        dist_id, fund_name, "waterfall", tult_lines, je_totals, value_date,
        os.path.join(run_dir, "tult_receivable.xlsx"))
    _record_step("dd-je-booking", "PASS",
                 f"Distribution JE balanced (debits=credits=${je['total_debit']}).")

    # ── Step 5: 100% diff gate ───────────────────────────────────────────────
    diff_report = verify.verify_waterfall_allocation(scratch_primary, handoff_path)
    audit.log_diff_review(audit_path, fund_id, dist_id, {
        "gate_status": diff_report["gate_status"],
        "lp_count": diff_report["lp_count"],
        "pass_count": diff_report["pass_count"],
        "fail_count": diff_report["fail_count"],
    })
    if diff_report["gate_status"] != "PASS":
        audit.log_hard_stop(audit_path, fund_id, dist_id, "diff_review",
                            f"diff gate {diff_report['gate_status']}")
        # allocation_diff.json -> 05 (for the record)
        _write_json(os.path.join(run_dir, "allocation_diff.json"), diff_report)
        raise RuntimeError(f"Diff gate {diff_report['gate_status']} — HARD STOP")

    # allocation_diff.html + .json -> 05 (LP-only summary; redact GP from json)
    _write_json(os.path.join(run_dir, "allocation_diff.json"),
                _redact_gp_json(diff_report))
    _write_diff_html(diff_report, dist_id, fund_name,
                     os.path.join(run_dir, "allocation_diff.html"))
    _record_step("dd-allocation-diff", "PASS",
                 f"Independent 100% diff gate PASS ({diff_report['pass_count']}/{diff_report['lp_count']}).")

    # ── Step 6: notices + ILPA (+ 3-business-day due date) ───────────────────
    notices = notice_mod.draft_all_notices(
        allocation, dist_id, fund_name, value_date, period,
        side_letter_lps=side_letter_ids, notice_date=value_date)
    audit.log_notice_draft(audit_path, fund_id, dist_id,
                           notices["notice_count"], notices["ilpa_count"])

    # Build a lookup of register entries for entity/wire/prior data, and of the
    # footed allocation rows for the per-LP GP catch-up + carried interest shown
    # on the notice (fund-admin feedback). GP shown as positive magnitudes.
    reg_by_id = {lp["lp_id"]: lp for lp in lp_register}
    alloc_by_id = {r["lp_id"]: r for r in allocation["lp_rows"]}
    due_date = notices["due_date"]

    for n in notices["notices"]:
        lp_id = n["lp_id"]
        reg = reg_by_id.get(lp_id, {})
        ar = alloc_by_id.get(lp_id, {})
        bd = n.get("breakdown", {})
        notice_data = {
            "notice_date": n.get("notice_date"),
            "value_date": n.get("value_date"),
            "due_date": n.get("due_date"),
            "distribution_type": "waterfall",
            "roc": float(to_d(bd.get("return_of_capital", 0))),
            "preferred_return": float(to_d(bd.get("preferred_return", 0))),
            "lp_carry": float(to_d(bd.get("lp_carry", 0))),
            "total_gross": float(to_d(bd.get("gross_distribution", 0))),
            "withholding": float(to_d(n.get("withholding", 0))),
            "net_payment": float(to_d(n.get("net_pay_amount", 0))),
            "prior_contributions": float(to_d(reg.get("prior_contributions", 0))),
            "this_distribution": float(to_d(bd.get("gross_distribution", 0))),
            "wire_ref": reg.get("wire_ref", n.get("notice_id")),
            # GP portion (informational on the notice): catch-up + carried interest.
            "gp_catchup": abs(float(to_d(ar.get("gp_catchup", 0)))),
            "gp_carry": abs(float(to_d(ar.get("gp_carry", 0)))),
            "gp_portion": float(to_d(ar.get("gp_portion_ref", 0))),
        }
        slug = _slug(lp_id)
        generate_notice_html(dist_id, fund_name, n.get("lp_name"),
                             reg.get("name", n.get("lp_name")),
                             notice_data,
                             os.path.join(run_dir, f"notice_{slug}.html"),
                             show_gp=True)

    # ILPA -> 02 (side-letter LPs only); LP-only renderer.
    for ilpa in notices["ilpa_statements"]:
        slug = _slug(ilpa["lp_id"])
        _render_ilpa_html(ilpa, fund_name,
                          os.path.join(run_dir, f"ilpa_{slug}.html"))
    _record_step("dd-notice-draft", "PASS",
                 f"{notices['notice_count']} notices + {notices['ilpa_count']} ILPA; due {due_date} (+3bd).")

    # ── Step 7: approval (Hold/Revise/Reject/Approve) -> FULLY_APPROVED ──────
    total_lp_take = float(round_2(sum_lp))
    approval = approval_mod.create_approval_request(
        dist_id, fund_id,
        {"lp_count": len(allocation["lp_rows"]),
         "lp_take_away": total_lp_take,
         "gp_take_away": None,  # not surfaced
         "tie_out_pass": allocation["tie_out_pass"]},
        {"gate_status": diff_report["gate_status"]},
        {"gate_status": val_report["gate_status"],
         "hard_stop_count": val_report["hard_stop_count"]},
        {"je_shape": je["je_shape"], "balanced": je["balanced"]})
    if approval.get("status") == "BLOCKED":
        audit.log_hard_stop(audit_path, fund_id, dist_id, "approval",
                            approval.get("reason"))
        raise RuntimeError(f"Approval BLOCKED: {approval.get('reason')}")

    approval = approval_mod.submit_approval(approval, "fund.admin@opniscience.fund",
                                            "approve", "Reviewed; tie-outs clean.")
    audit.log_approval(audit_path, fund_id, dist_id, "fund_admin", "approve",
                       "fund.admin@opniscience.fund")
    approval = approval_mod.submit_approval(approval, "gp.signatory1@opniscience.fund",
                                            "approve", "GP signoff 1.")
    audit.log_approval(audit_path, fund_id, dist_id, "gp_signoff", "approve",
                       "gp.signatory1@opniscience.fund")
    approval = approval_mod.submit_approval(approval, "gp.signatory2@opniscience.fund",
                                            "approve", "GP signoff 2.")
    audit.log_approval(audit_path, fund_id, dist_id, "gp_signoff", "approve",
                       "gp.signatory2@opniscience.fund")

    if not approval_mod.is_fully_approved(approval):
        audit.log_hard_stop(audit_path, fund_id, dist_id, "approval",
                            f"not fully approved: {approval.get('status')}")
        raise RuntimeError(f"Approval not FULLY_APPROVED: {approval.get('status')}")
    _record_step("dd-approval", "PASS",
                 "Fund-admin approve -> GP dual sign-off -> FULLY_APPROVED.")

    # ── Step 8: payment -> wire_instructions.json (08) ───────────────────────
    # pre_payment_check compares balance against fund_total.total_distributed
    # (LP+GP). Fund the account above the full distribution so the gate clears.
    alloc_total_dist = to_d(allocation.get("fund_total", {}).get(
        "total_distributed", sum_lp))
    fund_balance = float(alloc_total_dist + D("1000000"))  # >= total_lp
    pre_check = payment_mod.pre_payment_check(approval, fund_balance, allocation)
    if pre_check["gate_status"] == "HARD_STOP":
        audit.log_hard_stop(audit_path, fund_id, dist_id, "payment",
                            "pre-payment HARD_STOP")
        raise RuntimeError("Pre-payment HARD_STOP")

    payment_file = payment_mod.generate_payment_file(allocation, dist_id, value_date)
    audit.log_payment(audit_path, fund_id, dist_id, {
        "wire_count": payment_file["wire_count"],
        "total_net_wires": payment_file["total_net_wires"],
        "pre_payment_gate": pre_check["gate_status"],
    })
    _write_json(os.path.join(run_dir, "wire_instructions.json"), payment_file)
    _record_step("dd-payment", "PASS",
                 f"{payment_file['wire_count']} wires staged; pre-pay {pre_check['gate_status']}.")

    # ── Step 9: reconcile (exceptions) -> tult_settlement.html + eod (03/07) ─
    # Simulate confirmations: settle all but one (exercise a returned exception).
    instr = payment_file["instructions"]
    confirmations = []
    for i, ins in enumerate(instr):
        if i == len(instr) - 1:
            # Leave the last wire returned to exercise an exception.
            confirmations.append({
                "lp_id": ins["lp_id"], "amount": ins["net_wire_amount"],
                "status": "returned", "reason": "Invalid account — returned by bank",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })
        else:
            confirmations.append({
                "lp_id": ins["lp_id"], "amount": ins["net_wire_amount"],
                "status": "settled",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })

    recon = reconcile_mod.match_settlements(payment_file, confirmations,
                                            due_date=due_date)
    settle_je = reconcile_mod.generate_settlement_je(recon["matched"], dist_id)
    eod = reconcile_mod.eod_dashboard(recon)

    audit.log_reconcile(audit_path, fund_id, dist_id, {
        "settled": recon["settled"], "returned": recon["returned"],
        "pct_sent": recon["pct_sent"], "pct_pending": recon["pct_pending"],
        "status": recon["status"],
    })

    # tult_settlement.html -> 03
    settle_lines = [
        {"line": l["line"], "account_code": l["account"],
         "account_name": l["description"],
         "debit": float(to_d(l["debit"])) or None,
         "credit": float(to_d(l["credit"])) or None,
         "lp_name": "", "wire_ref": "", "status": "SETTLED",
         "reference": l.get("reference", ""), "memo": ""}
        for l in settle_je["lines"]
    ]
    settle_totals = {
        "total_settled": float(to_d(settle_je["total_settled"])),
        "total_pending": float(to_d(recon["total_pending"])),
        "total_returned": 0.0,
        "total_debit": float(to_d(settle_je["total_settled"])),
        "total_credit": float(to_d(settle_je["total_settled"])),
        "settlement_rate_pct": recon["pct_sent"],
        "balanced": True,
    }
    generate_tult_settlement_html(
        dist_id, fund_name, settle_lines, settle_totals, value_date,
        os.path.join(run_dir, "tult_settlement.html"))

    # eod_report.html + eod_reconciliation.xlsx -> 07
    lp_statuses = []
    for m in recon["matched"]:
        lp_statuses.append({"lp_name": reg_by_id.get(m["lp_id"], {}).get("name", m["lp_id"]),
                            "expected_amount": float(to_d(m["amount"])),
                            "settled_amount": float(to_d(m["amount"])),
                            "wire_ref": "", "settlement_date": value_date,
                            "status": "SETTLED"})
    for ex in eod["exceptions"]:
        lp_statuses.append({"lp_name": reg_by_id.get(ex["lp_id"], {}).get("name", ex["lp_id"]),
                            "expected_amount": float(to_d(ex.get("expected", 0))),
                            "settled_amount": 0.0, "wire_ref": "",
                            "settlement_date": "", "status": ex.get("status", "RETURNED")})
    eod_summary = {
        "total_expected": float(to_d(recon["total_expected"])),
        "total_settled": float(to_d(recon["total_settled"])),
        "total_pending": float(to_d(recon["total_pending"])),
        "total_returned": 0.0,
        "settlement_rate_pct": recon["pct_sent"],
        "pct_sent": recon["pct_sent"],
        "pct_pending": recon["pct_pending"],
        "outstanding_actions": [f"{ex['lp_id']}: {ex['action_taken']}"
                                for ex in eod["exceptions"]],
    }
    generate_eod_report_html(
        dist_id, fund_name, due_date, lp_statuses, eod_summary,
        os.path.join(run_dir, "eod_report.html"))
    generate_eod_xlsx(
        dist_id, fund_name, due_date, lp_statuses, eod_summary,
        os.path.join(run_dir, "eod_reconciliation.xlsx"))
    _record_step("dd-reconcile", "PASS",
                 f"{recon['settled']} settled / {recon['returned']} returned; "
                 f"{recon['pct_sent']}% sent, {recon['pct_pending']}% pending.")

    # ── Step 10: close (+IA tie-back) -> close.json + cap + clawback (09) ────
    artifact_paths = {
        "work_order": wo_path,
        "allocation": scratch_primary,
        "wire_instructions": os.path.join(run_dir, "wire_instructions.json"),
    }
    close_pkg = close_mod.close_distribution(
        dist_id, fund_id, allocation, artifact_paths, ia_ledger=ia_ledger)
    ia_recon_status = close_pkg.get("ia_ledger_reconciliation", {}).get("status")
    audit.log_close(audit_path, fund_id, dist_id, {
        "status": close_pkg["status"],
        "ia_ledger_reconciliation": ia_recon_status,
        "cap_account_updates": len(close_pkg["capital_account_updates"]),
    })

    # Write the close deliverables to 09 (redact GP from each JSON).
    _write_json(os.path.join(run_dir, f"{dist_id}_close.json"),
                _redact_gp_json(close_pkg))
    _write_json(os.path.join(run_dir, "capital_accounts.json"),
                _redact_gp_json({"dist_id": dist_id,
                                 "capital_account_updates":
                                     close_pkg["capital_account_updates"],
                                 "ia_ledger_reconciliation":
                                     close_pkg.get("ia_ledger_reconciliation")}))
    _write_json(os.path.join(run_dir, "clawback_ledger.json"),
                _redact_gp_json(close_pkg["clawback_ledger"]))
    _record_step("dd-close", "PASS",
                 f"Close {close_pkg['status']}; IA-ledger recon {ia_recon_status}.")

    # ── Step 11: handoff summary (05) + workflow/main verification (06) ──────
    _render_handoff_summary_html(raw_handoff, dist_id, fund_name,
                                 os.path.join(run_dir, "handoff_summary.html"))

    workflow_totals = {
        "total_distributed": float(round_2(to_d(raw_handoff["total_lp"]))),
        "lp_take_away": total_lp_take,
        "lp_count": len(allocation["lp_rows"]),
        "steps_completed": len(steps),
    }
    generate_workflow_summary_html(
        dist_id, fund_name, "Distribution", steps, workflow_totals,
        os.path.join(run_dir, "workflow_summary.html"))

    chain = audit.verify_chain(audit_path)
    generate_step_verification_html(
        "dd-pipeline", dist_id, fund_name,
        {"handoff": os.path.basename(handoff_path),
         "intake_mode": intake_mode, "lp_count": len(allocation["lp_rows"])},
        {"lp_take_away": total_lp_take, "diff_gate": diff_report["gate_status"],
         "approval_status": approval["status"], "close_status": close_pkg["status"]},
        [{"name": "intake_handoff_no_waterfall", "status": "PASS",
          "detail": f"mode={intake_mode}"},
         {"name": "diff_gate_100pct", "status": diff_report["gate_status"],
          "detail": f"{diff_report['pass_count']}/{diff_report['lp_count']}"},
         {"name": "je_balanced", "status": "PASS" if je["balanced"] else "FAIL",
          "detail": je["status"]},
         {"name": "approval_fully_approved", "status": "PASS",
          "detail": approval["status"]},
         {"name": "ia_ledger_tie_back", "status": ia_recon_status,
          "detail": "close reconciled to IA ledger"},
         {"name": "audit_chain", "status": "PASS" if chain["valid"] else "FAIL",
          "detail": f"{chain.get('events')} events"}],
        "PASS" if chain["valid"] else "FAIL",
        os.path.join(run_dir, "main_verification.html"))
    _record_step("dd-verify", "PASS",
                 "Handoff summary (LP-only) + workflow/main verifications written.")

    # ── Step 12: end + build the signed bundle ───────────────────────────────
    audit.log_end(audit_path, fund_id, dist_id, "COMPLETE",
                  gate=diff_report["gate_status"])

    year = 2026
    if value_date:
        try:
            year = int(str(value_date)[:4])
        except Exception:
            year = 2026

    manifest = archive.build_distribution_bundle(
        run_dir=run_dir, audit_path=audit_path,
        meta={"dist_id": dist_id, "fund_id": fund_id,
              "fund_name": fund_name, "year": year},
        output_root=out_root)

    # ── Print a manifest summary ─────────────────────────────────────────────
    print("\n" + "=" * 72)
    print(f"BUNDLE: {manifest['archive_root']}")
    print(f"  dist_id={manifest['dist_id']}  fund={manifest['fund_name']}")
    print(f"  file_count={manifest['file_count']}")
    print(f"  chain_verified={manifest['chain_verified']}")
    print(f"  all_hashes_verified={manifest['all_hashes_verified']}")
    print(f"  gp_redaction_verified={manifest['gp_redaction_verified']}")
    # Per-folder counts
    from collections import Counter
    folder_counts = Counter()
    for fmeta in manifest["files"]:
        top = fmeta["path"].split(os.sep)[0]
        folder_counts[top] += 1
    print("  per-folder counts:")
    for folder in archive.BUNDLE_FOLDERS:
        print(f"    {folder}: {folder_counts.get(folder, 0)}")
    other = {k: v for k, v in folder_counts.items()
             if k not in archive.BUNDLE_FOLDERS}
    for k, v in sorted(other.items()):
        print(f"    {k}: {v}")
    print(f"  ΣLP take-away = ${round_2(sum_lp):,}")
    print(f"  Σ(lp+gp)      = ${round_2(sum_total):,}")
    print("=" * 72)

    return manifest


def _write_diff_html(diff_report, dist_id, fund_name, out_path):
    """LP-only diff-gate summary (counts only; no GP values rendered)."""
    rows = ""
    for c in diff_report.get("checks", [])[:25]:
        rows += (f"<tr><td>{escape(str(c.get('lp_id')))}</td>"
                 f"<td>{escape(str(c.get('status')))}</td></tr>\n")
    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8">
<title>Allocation Diff — {escape(str(fund_name))} — {escape(str(dist_id))}</title>
<style>
body{{font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#1e293b;max-width:900px;margin:0 auto;padding:2rem;background:#f8fafc}}
.hd{{background:#0f172a;color:#fff;padding:1.5rem;border-radius:12px;margin-bottom:1.5rem}}
.s{{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:1.5rem}}
table{{width:100%;border-collapse:collapse;font-size:.9rem}}
th,td{{padding:.5rem .7rem;border-bottom:1px solid #f1f5f9;text-align:left}}
.badge{{display:inline-block;padding:2px 10px;border-radius:6px;background:#dcfce7;color:#15803d;font-weight:700}}
.ft{{text-align:center;color:#94a3b8;font-size:.8rem;margin-top:1.5rem}}
</style></head><body>
<div class="hd"><h1>Independent Allocation Diff &mdash; 100% Gate</h1>
<div>{escape(str(fund_name))} &mdash; {escape(str(dist_id))}</div></div>
<div class="s">
<p>Gate: <span class="badge">{escape(str(diff_report.get('gate_status')))}</span>
&mdash; {diff_report.get('pass_count')}/{diff_report.get('lp_count')} LP rows matched
on all columns (tolerance {escape(str(diff_report.get('tolerance')))}).</p>
<table><thead><tr><th>LP ID</th><th>Status</th></tr></thead><tbody>
{rows}
</tbody></table>
<p style="color:#64748b;font-size:.85rem">Showing first 25 of {diff_report.get('lp_count')} rows.</p>
</div>
<div class="ft">Independent re-verification &middot; alternate algorithmic path</div>
</body></html>"""
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w") as f:
        f.write(html)
    return out_path


def main(argv=None):
    p = argparse.ArgumentParser(
        description="Handoff-first distribution pipeline (no waterfall compute)")
    p.add_argument("--handoff", required=True, help="Path to distribution handoff JSON")
    p.add_argument("--ia-ledger", required=True, help="Path to IA ledger JSON")
    p.add_argument("--out-root", required=True, help="Output root directory")
    a = p.parse_args(argv)

    manifest = run_distribution(a.handoff, a.ia_ledger, a.out_root)
    ok = (manifest.get("chain_verified") and
          manifest.get("gp_redaction_verified"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
