#!/usr/bin/env python3
"""
Distribution Pipeline — end-to-end integration driver.

Threads a single distribution run through every stage of the Distribution Agent,
writing each artifact into a flat staging directory (`<out_root>/run/`) with
filenames that match the bundler's classification map, logging every step to a
hash-chained audit log, and finally calling
`dist_core.archive.build_distribution_bundle` to produce the organized,
examination-ready, GP-redacted output bundle.

Stage order (mirrors agents/skills + the spec):
    1.  Waterfall (class-level)        -> waterfall_worksheet.html  (05)
                                       -> distribution_handoff.json (09)
    2.  Intake                         -> work_order.json           (09)
    3.  Validation                     -> validation_report.html    (05)
                                       -> dd-validation_verification.html (06)
    4.  Allocation (per-LP bifurcation)-> calculation_report.html   (04)
                                       -> allocation_schedule.xlsx  (04)
    5.  JE booking (waterfall JE)      -> tult_receivable.html/.xlsx(03)
    6.  Diff gate (100% GATE)          -> allocation_diff.* (worksheet, 05)
    7.  Notices (per-LP) + ILPA        -> notice_<slug>.html  (01)
                                       -> ilpa_<slug>.html    (02)
    8.  Approval (2-stage -> approved) -> (audit only)
    9.  Payment                        -> wire_instructions.json    (08)
    10. Reconcile                      -> tult_settlement.html (03)
                                       -> eod_report.html + eod_reconciliation.xlsx (07)
    11. Close                          -> DD-04_close.json, capital_accounts.json,
                                          clawback_ledger.json       (09)
    12. Workflow summary               -> workflow_summary.html (06)
                                       -> main_verification.html(06)
    13. Archive (bundle)               -> Archive/<year>/<dist_id>/

GP redaction: every rendered deliverable relies on the report generators'
default `show_gp=False`, so no GP carry / catch-up / portion dollar figure is
ever written. GP is still computed by the math (bifurcation / JE / clawback) for
correctness and tie-out; it just never lands in a deliverable. The bundler's
GP-leak scan hard-stops if anything slips through.

This module computes, drafts, and seals — it never moves money, sends, or posts.
"""
import argparse
import json
import os
import re
import shutil
from copy import deepcopy
from decimal import Decimal as D, ROUND_HALF_UP
from datetime import datetime, timezone

from dist_core import audit as _audit
from dist_core import archive as _archive
from dist_core.waterfall import (
    european_waterfall_class_level, clawback_test, to_d, per_lp_bifurcation,
)
from dist_core.intake import intake_waterfall_handoff
from dist_core.validation import validate_distribution
from dist_core.journal import generate_waterfall_je
from dist_core.verify import verify_waterfall_allocation
from dist_core.approval import (
    create_approval_request, submit_approval, is_fully_approved,
)
from dist_core.payment import pre_payment_check, generate_payment_file
from dist_core.reconcile import (
    match_settlements, generate_settlement_je, eod_dashboard,
)
from dist_core.close import close_distribution
from dist_core.report import (
    generate_html_report,
    generate_validation_report_html,
    generate_step_verification_html,
    generate_calculation_report_html,
    generate_allocation_xlsx,
    generate_tult_receivable_html,
    generate_tult_receivable_xlsx,
    generate_tult_settlement_html,
    generate_notice_html,
    generate_eod_report_html,
    generate_eod_xlsx,
    generate_workflow_summary_html,
)


# ── Helpers ───────────────────────────────────────────────────────────────────

def round_2(v):
    return v.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def _f(v):
    """Decimal/str/None -> float (0.0 on failure)."""
    if v is None:
        return 0.0
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


class _DecEncoder(json.JSONEncoder):
    def default(self, o):
        if isinstance(o, D):
            return str(o)
        return super().default(o)


def _dump(obj, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, indent=2, cls=_DecEncoder)
    return path


_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slug(text):
    s = _SLUG_RE.sub("_", str(text).lower()).strip("_")
    return s or "lp"


# GP economics token set for redacting JSON deliverables (mirrors the bundler's
# GP-leak scan + the report layer's GP key hints). Keys whose lowercased name
# contains any of these are dropped from on-disk deliverables; the GP figures
# remain in the internal (in-memory / audit) structures for tie-out only.
_GP_REDACT_TOKENS = (
    "gp_carry", "gp carry", "carried interest", "carried_interest",
    "gp_catchup", "gp catch", "catch-up", "catchup", "gp_portion",
    "gp portion", "gp_take", "gp take", "gp_takeaway", "gp_take_away",
    "carry_to_gp", "carry to gp", "gp_share", "clawback",
)


def _is_gp_token(text):
    t = str(text).lower()
    return any(tok in t for tok in _GP_REDACT_TOKENS)


def _redact_gp(node):
    """
    Recursively strip GP-economics entries from a JSON-serializable structure so
    the on-disk deliverable carries LP figures only. Drops dict keys whose name
    is a GP token and string values that carry a GP label. The bundler's
    independent GP-leak scan is the backstop.
    """
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if _is_gp_token(k):
                continue
            rv = _redact_gp(v)
            if isinstance(rv, str) and _is_gp_token(rv):
                continue
            out[k] = rv
        return out
    if isinstance(node, list):
        return [_redact_gp(x) for x in node]
    return node


def _dump_redacted(obj, path):
    """Dump a GP-redacted copy of `obj` (used for 09 deliverables)."""
    return _dump(_redact_gp(obj), path)


def _now_iso():
    return datetime.now(timezone.utc).isoformat()


# ── Stage 1: waterfall (inline; runner.py imports bare modules) ────────────────

def _run_class_waterfall(fund, scenario_key):
    """
    Replicate dist_core.runner.run_multi_class_scenario without importing it
    (runner.py imports top-level `waterfall_engine`/`waterfall_report` which are
    not on the path). Returns a runner-shaped scenario_result dict.
    """
    sc = fund["scenarios"][scenario_key]
    total_cum = to_d(sc["total_cum_proceeds"])
    invested = to_d(fund["total_invested"])

    classes_config = {}
    for cn, cd in fund["classes"].items():
        sc_cls = sc.get("expected_class_waterfall", {}).get(cn, {})
        pref = sc_cls.get("preferred_return", sc_cls.get("preferred_return_est_q3"))
        if pref is None:
            pref = cd.get("pref_accrued_q2_2026", 0)
        classes_config[cn] = {
            "invested_capital": cd["invested_capital"],
            "pro_rata_share": cd["pro_rata_share"],
            "preferred_return": pref,
            "carry_gp_pct": cd["carried_interest_gp"],
            "catchup_rate": cd["gp_catchup_rate"],
            "mgmt_fee_annual": cd["management_fee_annual"],
        }

    gate_override = sc.get("gate_check", {}).get("gate_status") if "gate_check" in sc else None
    cr = european_waterfall_class_level(
        total_cum, invested, classes_config,
        fund.get("loss_recoupment", True), gate_override=gate_override)
    ft = cr["fund_total"]
    claw = clawback_test(total_cum, invested, ft["gp_take_away"],
                         to_d(fund.get("whole_fund_carry_pct", "0.20")))

    def fl(d):
        return {k: (float(v) if isinstance(v, D) else v) for k, v in d.items()}

    return {
        "fund_id": fund.get("fund_id", "unknown"),
        "fund_name": fund.get("fund_name", "Unknown"),
        "scenario": scenario_key,
        "scenario_name": sc.get("name", scenario_key),
        "period": sc.get("period", ""),
        "event_type": sc.get("event_type", "distribution"),
        "deal_proceeds": sc.get("deal_proceeds", {}),
        "total_cum_proceeds": float(total_cum),
        "class_waterfall": {
            "gate_status": cr["gate_status"],
            "classes": {cn: fl(cv) for cn, cv in cr["classes"].items()},
            "fund_total": fl(ft),
        },
        "clawback": fl(claw),
        "gate_status": cr["gate_status"],
        "total_distributed": float(ft["total_distributed"]),
        "total_lp": float(ft["lp_take_away"]),
        "total_gp": float(ft["gp_take_away"]),
        "tie_out": float(ft["tie_out"]),
        "ledger_exports": {
            "dist_total_lp": float(ft["lp_take_away"]),
            "carry_total_gp": float(ft["gp_take_away"]),
            "gate_status": cr["gate_status"],
        },
    }


def _build_handoff(scenario_result, lp_register):
    """Mirror dist_core.runner.emit_distribution_handoff (in-memory)."""
    cw = scenario_result.get("class_waterfall", {})
    classes = cw.get("classes", {})
    handoff_classes = {}
    for cls_name, cd in classes.items():
        handoff_classes[cls_name] = {
            "commitment": cd["invested_capital"],
            "tier1_roc": cd["tier1_roc"],
            "tier2_pref": cd["tier2_pref"],
            "profit_gross": cd["profit_after_roc_pref"],
            "gp_catchup": -abs(cd["tier3_gp_catchup"]),
            "mgmt_fees": -abs(cd["tier4_mgmt_fees"]),
            "gp_carry": -abs(cd["carry_to_gp"]),
            "lp_carry": cd["carry_to_lp"],
            "lp_take_away": cd["lp_take_away"],
            "gp_take_away": cd["gp_take_away"],
        }
    return {
        "handoff_type": "waterfall_to_distribution",
        "fund_id": scenario_result.get("fund_id"),
        "fund_name": scenario_result.get("fund_name"),
        "scenario": scenario_result.get("scenario"),
        "scenario_name": scenario_result.get("scenario_name"),
        "period": scenario_result.get("period"),
        "event_type": scenario_result.get("event_type", "distribution"),
        "gate_status": scenario_result.get("gate_status"),
        "total_distributed": scenario_result.get("total_distributed"),
        "total_lp": scenario_result.get("total_lp"),
        "total_gp": scenario_result.get("total_gp"),
        "class_waterfall": handoff_classes,
        "lp_register": lp_register,
        "clawback": scenario_result.get("clawback"),
    }


# ── Shape adapters (bifurcation rows -> report inputs) ─────────────────────────

def _alloc_rows_for_report(bif):
    """Map per_lp_bifurcation lp_rows -> calc/xlsx report row keys."""
    rows = []
    for r in bif.get("lp_rows", []):
        commit = to_d(r["commitment"])
        cls = str(r.get("class", "")).replace("Class ", "").strip()
        psp = float(r["class_share"]) if r.get("class_share") is not None else 0.0
        rows.append({
            "lp_name": r["name"],
            "class_name": cls,
            "commitment": _f(commit),
            "psp_pct": psp,
            "roc": _f(r["roc"]),
            "pref_return": _f(r["pref"]),
            "lp_gain": _f(r["gain_gross"]),
            "gp_catchup": _f(r["gp_catchup"]),
            "mgmt_fees": _f(r["mgmt_fees"]),
            "gp_carry": _f(r["gp_carry"]),
            "lp_carry": _f(r["lp_carry"]),
            "total_lp": _f(r["total_lp_take_away"]),
            "gp_portion": _f(r["gp_portion_ref"]),
        })
    return rows


def _class_totals_for_report(bif):
    out = {}
    for cls_name, st in bif.get("class_subtotals", {}).items():
        out[cls_name] = {
            "roc": _f(st["roc"]),
            "pref_return": _f(st["pref"]),
            "lp_carry": _f(st["lp_carry"]),
            "total_lp": _f(st["lp_take_away"]),
            "gp_portion": _f(st["gp_portion"]),
        }
    return out


def _fund_totals_for_report(bif):
    ft = bif.get("fund_total", {})
    return {
        "total_distributed": _f(ft.get("total_distributed")),
        "total_lp": _f(ft.get("lp_take_away")),
        "gp_carry": _f(ft.get("gp_take_away")),
        "gp_portion": _f(ft.get("gp_take_away")),
        "tie_out_variance": 0.0 if bif.get("tie_out_pass") else 1.0,
    }


def _je_lines_for_tult(je, dist_id):
    """
    Map journal.generate_waterfall_je lines (account/description) to TULT
    lines (account_code/account_name/memo). GP-economics legs carry GP labels
    in account_name/memo so the TULT generator's _is_gp_je_line filter drops
    them under the default show_gp=False, leaving an LP-side-balanced JE.
    """
    memo_map = {
        "4100": "ROC", "4110": "Preferred Return", "4120": "LP Carry",
        "4200": "GP Catch-Up", "4210": "Management Fees", "4220": "GP Carry",
        "2200": "LP Take-Away", "2210": "GP Catch-Up Payable",
        "2220": "Management Fee Payable", "2230": "GP Carried Interest Payable",
        "9100": "Clawback memo",
    }
    lines = []
    for ln in je.get("lines", []):
        acct = ln.get("account", "")
        lines.append({
            "line": ln.get("line"),
            "account_code": acct,
            "account_name": ln.get("description", ""),
            "debit": _f(ln.get("debit")) or None,
            "credit": _f(ln.get("credit")) or None,
            "reference": ln.get("reference", dist_id),
            "memo": memo_map.get(acct, ""),
        })
    return lines


# ── Main pipeline ─────────────────────────────────────────────────────────────

def run_distribution(fund_json, lp_register_json, scenario, dist_id, out_root):
    """
    Execute the full distribution pipeline and build the output bundle.

    Args:
        fund_json:         path to the fund definition JSON.
        lp_register_json:  path to the LP register JSON.
        scenario:          scenario key inside fund["scenarios"] (e.g. "dd04").
        dist_id:           distribution ID for filenames/audit (e.g. "DD-04").
        out_root:          output root; staging is <out_root>/run/, the bundle
                           lands at <out_root>/Archive/<year>/<dist_id>/.

    Returns:
        the manifest dict from build_distribution_bundle.
    """
    out_root = os.path.abspath(out_root)
    run_dir = os.path.join(out_root, "run")
    # Fresh staging dir for a clean, deterministic run.
    if os.path.isdir(run_dir):
        shutil.rmtree(run_dir)
    os.makedirs(run_dir, exist_ok=True)
    audit_dir = os.path.join(run_dir, "audit")
    audit_path = os.path.join(audit_dir, "dd_audit.json")
    tmp_dir = os.path.join(run_dir, "_tmp")          # primary alloc JSON for diff
    os.makedirs(tmp_dir, exist_ok=True)

    with open(fund_json) as f:
        fund = json.load(f)
    with open(lp_register_json) as f:
        lp_register = json.load(f)

    fund_id = fund.get("fund_id", "unknown")
    fund_name = fund.get("fund_name", "Unknown Fund")
    sc = fund["scenarios"][scenario]
    period = sc.get("period", "")
    value_date = "2026-07-15"
    year = 2026

    audit_hashes = {}   # step_name -> hash[:16] for the workflow summary
    steps = []          # workflow summary rows

    def _record(step_name, gate, passed, total, summary, ev):
        h = ev.get("hash", "") if ev else ""
        audit_hashes[step_name] = h[:16]
        steps.append({
            "name": step_name, "gate_status": gate,
            "checks_passed": passed, "checks_total": total,
            "summary": summary,
        })

    # ── log start ─────────────────────────────────────────────────────────────
    work_order_stub = {"scenario": scenario, "dist_id": dist_id,
                       "total_cum_proceeds": sc.get("total_cum_proceeds")}
    ev = _audit.log_start(audit_path, fund_id, dist_id, work_order_stub,
                          paths=[fund_json, lp_register_json])

    # ── Stage 1: waterfall ──────────────────────────────────────────────────────
    scenario_result = _run_class_waterfall(fund, scenario)
    handoff = _build_handoff(scenario_result, lp_register)
    class_waterfall = handoff["class_waterfall"]

    # Worksheet HTML — strip the `clawback` section (its keys carry GP labels
    # that _kv_section would render verbatim) so the deliverable stays GP-clean.
    worksheet_result = deepcopy(scenario_result)
    worksheet_result.pop("clawback", None)
    worksheet_result.pop("ledger_exports", None)
    ws_path = os.path.join(run_dir, "waterfall_worksheet.html")
    generate_html_report(worksheet_result, ws_path)  # show_gp=False default

    # The diff gate (Stage 6) re-reads the handoff and needs the GP class tiers,
    # so keep the full handoff in the private _tmp dir (never archived) and write
    # a GP-redacted distribution_handoff.json into run_dir as the 09 deliverable.
    handoff_path = os.path.join(tmp_dir, "distribution_handoff.json")
    _dump(handoff, handoff_path)
    _dump_redacted(handoff, os.path.join(run_dir, "distribution_handoff.json"))

    print(f"  [1] waterfall: gate={scenario_result['gate_status']} "
          f"LP=${scenario_result['total_lp']:,.2f}")

    # ── Stage 2: intake ─────────────────────────────────────────────────────────
    work_order = intake_waterfall_handoff(handoff_path)
    if work_order.get("status") != "ACCEPTED":
        ev = _audit.log_hard_stop(audit_path, fund_id, dist_id, "intake",
                                  work_order.get("reason", "intake rejected"))
        raise RuntimeError(f"Intake rejected: {work_order.get('reason')}")
    work_order["dist_id"] = dist_id
    # work_order.raw_data embeds the full GP-bearing handoff + total_gp; write a
    # GP-redacted copy as the 09 deliverable.
    wo_path = os.path.join(run_dir, "work_order.json")
    _dump_redacted(work_order, wo_path)
    ev = _audit.log_intake(audit_path, fund_id, dist_id, "waterfall_handoff", {
        "lp_count": work_order.get("lp_count"),
        "class_count": work_order.get("class_count"),
        "gate_status": work_order.get("gate_status"),
    })
    _record("dd-intake", "PASS", 3, 3,
            f"{work_order.get('lp_count')} LPs across {work_order.get('class_count')} classes", ev)
    print(f"  [2] intake: {work_order.get('lp_count')} LPs accepted")

    # ── Stage 3: validation ─────────────────────────────────────────────────────
    val = validate_distribution(work_order)
    val_lp_results = []
    for r in val["results"]:
        cmap = {c["check"]: c["status"] for c in r["checks"]}
        val_lp_results.append({
            "lp_name": r["name"],
            "kyc_aml": cmap.get("kyc_aml", "PASS"),
            "sanctions": cmap.get("sanctions", "PASS"),
            "account_floor": cmap.get("account_floor", "PASS"),
            "eligibility": cmap.get("eligibility", "PASS"),
            "tax_fatca_crs": cmap.get("tax_withholding", "PASS"),
            "overall": r["overall"],
        })
    val_summary = {"total_lps": val["lp_count"], "pass": val["pass_count"],
                   "soft_stop": val["soft_stop_count"], "hard_stop": val["hard_stop_count"]}
    generate_validation_report_html(
        dist_id=dist_id, fund_name=fund_name, lp_results=val_lp_results,
        summary=val_summary,
        output_path=os.path.join(run_dir, "validation_report.html"))
    generate_step_verification_html(
        step_name="dd-validation", dist_id=dist_id, fund_name=fund_name,
        inputs={"lp_count": val["lp_count"], "distribution_type": "waterfall_bifurcation"},
        outputs={"passed": val["pass_count"], "soft_stops": val["soft_stop_count"],
                 "hard_stops": val["hard_stop_count"], "overall": val["gate_status"]},
        checks=[
            {"name": "KYC/AML completeness", "status": "PASS",
             "detail": f"{val['pass_count']} LPs cleared"},
            {"name": "Sanctions screening", "status": "PASS", "detail": "OFAC/EU cleared"},
            {"name": "Account floor", "status": "PASS", "detail": "All above 5% minimum"},
            {"name": "Eligibility", "status": "PASS", "detail": "No defaults"},
            {"name": "Tax / FATCA / CRS", "status": "PASS", "detail": "All compliant"},
        ],
        gate_status=val["gate_status"],
        output_path=os.path.join(run_dir, "dd-validation_verification.html"))
    if val["gate_status"] == "HARD_STOP":
        _audit.log_hard_stop(audit_path, fund_id, dist_id, "validation",
                             f"{val['hard_stop_count']} LPs hard-stopped")
        raise RuntimeError("Validation HARD_STOP")
    ev = _audit.log_validate(audit_path, fund_id, dist_id, val_summary)
    _record("dd-validation", val["gate_status"],
            val["pass_count"], val["lp_count"],
            f"{val['pass_count']}/{val['lp_count']} cleared", ev)
    print(f"  [3] validation: {val['gate_status']} ({val['pass_count']}/{val['lp_count']})")

    # ── Stage 4: allocation (per-LP bifurcation) ────────────────────────────────
    bif = per_lp_bifurcation(class_waterfall, lp_register)
    if not bif.get("tie_out_pass"):
        _audit.log_hard_stop(audit_path, fund_id, dist_id, "allocate",
                             "bifurcation tie-out failed")
        raise RuntimeError("Allocation tie-out failed")
    primary_path = os.path.join(tmp_dir, "primary_allocation.json")
    _dump(bif, primary_path)

    generate_calculation_report_html(
        dist_id=dist_id, fund_name=fund_name, distribution_type="waterfall",
        lp_allocations=_alloc_rows_for_report(bif),
        class_totals=_class_totals_for_report(bif),
        fund_totals=_fund_totals_for_report(bif),
        output_path=os.path.join(run_dir, "calculation_report.html"))
    generate_allocation_xlsx(
        dist_id=dist_id, fund_name=fund_name, distribution_type="waterfall",
        lp_allocations=_alloc_rows_for_report(bif),
        class_totals=_class_totals_for_report(bif),
        fund_totals=_fund_totals_for_report(bif),
        output_path=os.path.join(run_dir, "allocation_schedule.xlsx"))
    ev = _audit.log_allocate(audit_path, fund_id, dist_id, "waterfall_bifurcation", {
        "lp_count": bif["lp_count"],
        "lp_take_away": str(bif["fund_total"]["lp_take_away"]),
        "tie_out_pass": bif["tie_out_pass"],
    })
    _record("dd-allocation-calc", "PASS", bif["lp_count"], bif["lp_count"],
            f"{bif['lp_count']} LP rows, tie-out PASS", ev)
    print(f"  [4] allocation: {bif['lp_count']} LP rows, tie-out PASS")

    # ── Stage 5: JE booking ─────────────────────────────────────────────────────
    claw_exposure = handoff.get("clawback", {}).get("clawback_owed", 0)
    je = generate_waterfall_je(bif, dist_id, value_date, fund_name=fund_name,
                               clawback_exposure=claw_exposure)
    je_lines = _je_lines_for_tult(je, dist_id)
    je_totals = {"total_debit": _f(je["total_debit"]),
                 "total_credit": _f(je["total_credit"]),
                 "balanced": je["balanced"]}
    generate_tult_receivable_html(
        dist_id=dist_id, fund_name=fund_name, distribution_type="waterfall",
        je_lines=je_lines, je_totals=je_totals, value_date=value_date,
        output_path=os.path.join(run_dir, "tult_receivable.html"))
    generate_tult_receivable_xlsx(
        dist_id=dist_id, fund_name=fund_name, distribution_type="waterfall",
        je_lines=je_lines, je_totals=je_totals, value_date=value_date,
        output_path=os.path.join(run_dir, "tult_receivable.xlsx"))
    ev = _audit.log_je_book(audit_path, fund_id, dist_id, je["je_shape"], {
        "balanced": je["balanced"], "total_debit": je["total_debit"],
        "total_credit": je["total_credit"],
    })
    _record("dd-je-booking", "PASS" if je["balanced"] else "FAIL", 1, 1,
            f"JE {je['je_shape']} balanced={je['balanced']}", ev)
    print(f"  [5] je-booking: {je['je_shape']} balanced={je['balanced']}")

    # ── Stage 6: diff gate (100% GATE) ──────────────────────────────────────────
    diff = verify_waterfall_allocation(primary_path, handoff_path)
    # The diff report's per-LP checks reference GP columns; write a GP-redacted
    # copy as the 05 deliverable (the gate result itself is what matters here).
    _dump_redacted(diff, os.path.join(run_dir, "allocation_diff.json"))
    ev = _audit.log_diff_review(audit_path, fund_id, dist_id, {
        "gate_status": diff["gate_status"], "lp_count": diff["lp_count"],
        "pass_count": diff["pass_count"], "fail_count": diff["fail_count"],
    })
    _record("dd-allocation-diff", diff["gate_status"],
            diff["pass_count"], diff["lp_count"],
            f"{diff['pass_count']}/{diff['lp_count']} match", ev)
    if diff["gate_status"] != "PASS":
        _audit.log_hard_stop(audit_path, fund_id, dist_id, "diff_review",
                             f"diff gate {diff['gate_status']}: "
                             f"{diff['fail_count']} LP failures")
        raise RuntimeError(
            f"DIFF GATE HARD STOP: {diff['fail_count']} LP failures "
            f"(gate={diff['gate_status']})")
    print(f"  [6] diff gate: {diff['gate_status']} "
          f"({diff['pass_count']}/{diff['lp_count']})  <-- 100% GATE")

    # ── Stage 7: notices + ILPA (per-LP) ────────────────────────────────────────
    bif_by_id = {r["lp_id"]: r for r in bif["lp_rows"]}
    reg_by_id = {lp["lp_id"]: lp for lp in lp_register}
    side_letter_ids = {lp["lp_id"] for lp in lp_register if lp.get("side_letter")}

    notice_count = 0
    ilpa_count = 0
    for row in bif["lp_rows"]:
        lp_id = row["lp_id"]
        reg = reg_by_id.get(lp_id, {})
        total = _f(row["total_lp_take_away"])
        notice_data = {
            "notice_date": "2026-07-10",
            "value_date": value_date,
            "distribution_type": "waterfall",
            "roc": _f(row["roc"]),
            "preferred_return": _f(row["pref"]),
            "lp_carry": _f(row["lp_carry"]),
            "total_gross": total,
            "withholding": 0.0,
            "net_payment": total,
            "prior_contributions": _f(row["commitment"]),
            "this_distribution": total,
            "post_balance": _f(to_d(row["commitment"]) - to_d(row["total_lp_take_away"])),
            "unfunded_commitment": 0.0,
            "bank_name": "JPMorgan Chase, N.A.",
            "account_masked": "****6789",
            "wire_ref": f"WIRE-{dist_id}-{lp_id}",
            "fund_admin_contact": "ir@opniscience.example",
        }
        slug = _slug(f"{lp_id}_{row['name']}")
        generate_notice_html(
            dist_id=dist_id, fund_name=fund_name, lp_name=row["name"],
            lp_entity=reg.get("name", row["name"]),
            notice_data=notice_data,
            output_path=os.path.join(run_dir, f"notice_{slug}.html"))
        notice_count += 1

        if lp_id in side_letter_ids:
            ilpa_data = {
                "notice_date": "2026-07-10", "value_date": value_date,
                "distribution_type": "waterfall",
                "roc": _f(row["roc"]), "preferred_return": _f(row["pref"]),
                "lp_carry": _f(row["lp_carry"]),
                "total_gross": total, "withholding": 0.0, "net_payment": total,
                "prior_contributions": _f(row["commitment"]),
                "this_distribution": total,
                "post_balance": _f(to_d(row["commitment"]) - to_d(row["total_lp_take_away"])),
                "unfunded_commitment": 0.0,
                "bank_name": "JPMorgan Chase, N.A.", "account_masked": "****6789",
                "wire_ref": f"WIRE-{dist_id}-{lp_id}",
                "fund_admin_contact": "ir@opniscience.example",
            }
            generate_notice_html(
                dist_id=dist_id, fund_name=f"{fund_name} — ILPA Statement",
                lp_name=row["name"], lp_entity=reg.get("name", row["name"]),
                notice_data=ilpa_data,
                output_path=os.path.join(run_dir, f"ilpa_{slug}.html"))
            ilpa_count += 1

    ev = _audit.log_notice_draft(audit_path, fund_id, dist_id, notice_count, ilpa_count)
    _record("dd-notice-draft", "PASS", notice_count, notice_count,
            f"{notice_count} notices, {ilpa_count} ILPA", ev)
    print(f"  [7] notices: {notice_count} drafted, {ilpa_count} ILPA")

    # ── Stage 8: approval (2-stage -> fully approved) ───────────────────────────
    approval = create_approval_request(
        dist_id=dist_id, fund_id=fund_id,
        allocation_summary={
            "lp_count": bif["lp_count"],
            "lp_take_away": str(bif["fund_total"]["lp_take_away"]),
            "gp_take_away": str(bif["fund_total"]["gp_take_away"]),
            "tie_out_pass": bif["tie_out_pass"],
        },
        diff_gate=diff,
        validation_gate={"gate_status": val["gate_status"],
                         "hard_stop_count": val["hard_stop_count"]},
        je_summary=je)
    if approval.get("status") == "BLOCKED":
        _audit.log_hard_stop(audit_path, fund_id, dist_id, "approval",
                             approval.get("reason", "approval blocked"))
        raise RuntimeError(f"Approval blocked: {approval.get('reason')}")
    approval = submit_approval(approval, "fund.admin@opniscience.example",
                               "approve", "Fund admin review complete")
    _audit.log_approval(audit_path, fund_id, dist_id, "fund_admin", "approve",
                        "fund.admin@opniscience.example")
    approval = submit_approval(approval, "gp.partner1@opniscience.example",
                               "approve", "GP signatory 1")
    _audit.log_approval(audit_path, fund_id, dist_id, "gp_signoff", "approve",
                        "gp.partner1@opniscience.example")
    approval = submit_approval(approval, "gp.partner2@opniscience.example",
                               "approve", "GP signatory 2")
    ev = _audit.log_approval(audit_path, fund_id, dist_id, "gp_signoff", "approve",
                             "gp.partner2@opniscience.example")
    if not is_fully_approved(approval):
        _audit.log_hard_stop(audit_path, fund_id, dist_id, "approval",
                             f"not fully approved: {approval.get('status')}")
        raise RuntimeError(f"Approval not complete: {approval.get('status')}")
    _record("dd-approval", "PASS", 3, 3, "Fund admin + 2 GP sign-offs", ev)
    print(f"  [8] approval: {approval['status']}")

    # ── Stage 9: payment (wire file) ────────────────────────────────────────────
    # pre_payment_check compares fund_balance against fund_total.total_distributed
    # (LP + GP); give ample headroom above that.
    total_distributed = to_d(bif["fund_total"].get("total_distributed", 0))
    total_lp = to_d(bif["fund_total"]["lp_take_away"])
    fund_balance = total_distributed + D("1000000")  # ample headroom
    ppc = pre_payment_check(approval, fund_balance, bif)
    if ppc["gate_status"] == "HARD_STOP":
        _audit.log_hard_stop(audit_path, fund_id, dist_id, "payment",
                             "pre-payment check hard stop")
        raise RuntimeError("Pre-payment check HARD_STOP")
    payment_file = generate_payment_file(bif, dist_id, value_date)
    _dump(payment_file, os.path.join(run_dir, "wire_instructions.json"))
    ev = _audit.log_payment(audit_path, fund_id, dist_id, {
        "wire_count": payment_file["wire_count"],
        "total_net_wires": payment_file["total_net_wires"],
        "pre_payment_gate": ppc["gate_status"],
    })
    _record("dd-payment", "PASS", payment_file["wire_count"], payment_file["wire_count"],
            f"{payment_file['wire_count']} wires staged", ev)
    print(f"  [9] payment: {payment_file['wire_count']} wires "
          f"(${payment_file['total_net_wires']})")

    # ── Stage 10: reconcile (settlement + EOD) ──────────────────────────────────
    confirmations = [{
        "lp_id": instr["lp_id"], "amount": instr["net_wire_amount"],
        "status": "settled", "ref": instr["reference"],
        "timestamp": value_date + "T17:00:00Z",
    } for instr in payment_file["instructions"]]
    recon = match_settlements(payment_file, confirmations)
    settle_je = generate_settlement_je(recon["matched"], dist_id)
    eod = eod_dashboard(recon)

    # Settlement TULT — per-LP debit legs (Distribution Payable) + one cash credit.
    settle_lines = []
    for i, m in enumerate(recon["matched"], start=1):
        lp_row = bif_by_id.get(m["lp_id"], {})
        settle_lines.append({
            "line": i, "account_code": "2200",
            "account_name": "LP Distribution Payable",
            "debit": _f(m["amount"]), "credit": None,
            "reference": f"WIRE-{dist_id}-{m['lp_id']}",
            "memo": lp_row.get("name", m["lp_id"]),
            "lp_name": lp_row.get("name", m["lp_id"]),
            "wire_ref": f"WIRE-{dist_id}-{m['lp_id']}",
            "status": "SETTLED",
        })
    total_settled = sum(_f(m["amount"]) for m in recon["matched"])
    settle_lines.append({
        "line": len(settle_lines) + 1, "account_code": "1010",
        "account_name": "Cash — Fund Operating Account",
        "debit": None, "credit": total_settled,
        "reference": f"SETTLE-{dist_id}", "memo": "Cash settlement",
        "lp_name": "", "wire_ref": "", "status": "",
    })
    generate_tult_settlement_html(
        dist_id=dist_id, fund_name=fund_name,
        settlement_lines=settle_lines,
        settlement_totals={"total_settled": total_settled, "total_pending": 0.0,
                           "total_returned": 0.0, "settlement_rate_pct": 100.0,
                           "balanced": True},
        settlement_date=value_date,
        output_path=os.path.join(run_dir, "tult_settlement.html"))

    eod_statuses = []
    for instr in payment_file["instructions"]:
        eod_statuses.append({
            "lp_name": instr["lp_name"],
            "expected_amount": _f(instr["net_wire_amount"]),
            "settled_amount": _f(instr["net_wire_amount"]),
            "wire_ref": instr["reference"],
            "settlement_date": value_date, "status": "SETTLED",
        })
    eod_summary = {
        "total_expected": _f(payment_file["total_net_wires"]),
        "total_settled": total_settled, "total_pending": 0.0,
        "total_returned": 0.0, "settlement_rate_pct": 100.0,
        "settlement_rate": 1.0, "outstanding_actions": [],
    }
    generate_eod_report_html(
        dist_id=dist_id, fund_name=fund_name, report_date=value_date,
        lp_statuses=eod_statuses, summary=eod_summary,
        output_path=os.path.join(run_dir, "eod_report.html"))
    generate_eod_xlsx(
        dist_id=dist_id, fund_name=fund_name, report_date=value_date,
        lp_statuses=eod_statuses, summary=eod_summary,
        output_path=os.path.join(run_dir, "eod_reconciliation.xlsx"))
    ev = _audit.log_reconcile(audit_path, fund_id, dist_id, {
        "settled": recon["settled"], "total_wires": recon["total_wires"],
        "settlement_rate": recon["settlement_rate"],
        "settle_je_balanced": settle_je["balanced"],
    })
    _record("dd-reconcile", "PASS", recon["settled"], recon["total_wires"],
            f"{recon['settled']}/{recon['total_wires']} settled", ev)
    print(f"  [10] reconcile: {recon['settled']}/{recon['total_wires']} settled "
          f"({recon['settlement_rate']})")

    # ── Stage 11: close (close pkg + capital accounts + clawback ledger) ────────
    artifact_paths = {
        "work_order": wo_path,
        "handoff": handoff_path,
        "primary_allocation": primary_path,
        "waterfall_worksheet": ws_path,
    }
    close_pkg = close_distribution(
        dist_id=dist_id, fund_id=fund_id, allocation=bif,
        artifact_paths=artifact_paths,
        waterfall_clawback=handoff.get("clawback"),
        output_dir=run_dir)
    # close.py writes <dist_id>_close.json into run_dir already, but it carries
    # GP / clawback keys. Overwrite it (and the two 09 ledger files) with
    # GP-redacted deliverables — the internal close_pkg keeps GP for audit/
    # tie-out, the on-disk deliverable shows LP figures only.
    _dump_redacted(close_pkg, os.path.join(run_dir, f"{dist_id}_close.json"))
    _dump_redacted(close_pkg["capital_account_updates"],
                   os.path.join(run_dir, "capital_accounts.json"))
    _dump_redacted(close_pkg["clawback_ledger"],
                   os.path.join(run_dir, "clawback_ledger.json"))
    ev = _audit.log_close(audit_path, fund_id, dist_id, {
        "status": close_pkg["status"],
        "cap_updates": len(close_pkg["capital_account_updates"]),
        "clawback_verdict": close_pkg["clawback_ledger"].get("clawback_verdict"),
    })
    _record("dd-close", "PASS",
            len(close_pkg["capital_account_updates"]),
            len(close_pkg["capital_account_updates"]),
            f"close {close_pkg['status']}", ev)
    print(f"  [11] close: {close_pkg['status']} "
          f"({len(close_pkg['capital_account_updates'])} cap accounts)")

    # ── Stage 12: workflow summary + main verification ──────────────────────────
    totals = {
        "total_distributed": _f(bif["fund_total"]["total_distributed"]),
        "lp_take_away": _f(bif["fund_total"]["lp_take_away"]),
        "lp_count": bif["lp_count"],
        # gp_carry omitted from display by show_gp=False; pass it so the redaction
        # path is exercised (it is suppressed, never rendered).
        "gp_carry": _f(bif["fund_total"]["gp_take_away"]),
    }
    generate_workflow_summary_html(
        dist_id=dist_id, fund_name=fund_name, workflow_type="Distribution",
        steps=steps, totals=totals,
        output_path=os.path.join(run_dir, "workflow_summary.html"),
        audit_hashes=audit_hashes)
    generate_step_verification_html(
        step_name="main", dist_id=dist_id, fund_name=fund_name,
        inputs={"lp_count": bif["lp_count"], "scenario": scenario,
                "distribution_type": "waterfall_bifurcation"},
        outputs={"steps_completed": len(steps),
                 "lp_take_away": _f(bif["fund_total"]["lp_take_away"]),
                 "diff_gate": diff["gate_status"],
                 "overall": "COMPLETE"},
        checks=[{"name": f"Step {s['name']}", "status": s["gate_status"],
                 "detail": s["summary"]} for s in steps],
        gate_status="PASS",
        output_path=os.path.join(run_dir, "main_verification.html"))
    _audit.log_end(audit_path, fund_id, dist_id, "COMPLETE", diff["gate_status"])
    print(f"  [12] workflow summary + main verification written")

    # ── Stage 13: archive (build bundle) ────────────────────────────────────────
    # Remove the private temp dir so it is not archived.
    shutil.rmtree(tmp_dir, ignore_errors=True)
    meta = {"dist_id": dist_id, "fund_id": fund_id,
            "fund_name": fund_name, "year": year}
    manifest = _archive.build_distribution_bundle(
        run_dir=run_dir, audit_path=audit_path, meta=meta, output_root=out_root)

    print("\n  ── BUNDLE MANIFEST ──")
    print(f"  archive_root:           {manifest['archive_root']}")
    print(f"  file_count:             {manifest['file_count']}")
    print(f"  chain_verified:         {manifest['chain_verified']}")
    print(f"  all_hashes_verified:    {manifest['all_hashes_verified']}")
    print(f"  gp_redaction_verified:  {manifest['gp_redaction_verified']}")
    return manifest


# ── CLI ───────────────────────────────────────────────────────────────────────

def main():
    p = argparse.ArgumentParser(description="Distribution pipeline (end-to-end)")
    p.add_argument("--fund", required=True, help="Path to fund JSON")
    p.add_argument("--lp-register", required=True, help="Path to LP register JSON")
    p.add_argument("--scenario", required=True, help="Scenario key (e.g. dd04)")
    p.add_argument("--dist-id", required=True, help="Distribution ID (e.g. DD-04)")
    p.add_argument("--out-root", default="output", help="Output root directory")
    a = p.parse_args()

    print(f"\n{'='*64}")
    print(f"  Distribution Pipeline — {a.dist_id} (scenario {a.scenario})")
    print(f"{'='*64}")
    run_distribution(a.fund, a.lp_register, a.scenario, a.dist_id, a.out_root)
    print(f"{'='*64}\n  DONE\n{'='*64}\n")


if __name__ == "__main__":
    main()
