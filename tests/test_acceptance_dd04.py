#!/usr/bin/env python3
"""
DD-04 acceptance test (spec §6) for the handoff-first Distribution Agent.

Runs the full pipeline from examples/dd04_handoff.json and asserts every §6
acceptance item with plain asserts. Prints a PASS/FAIL line per item plus the
bundle manifest summary.

Run:  python3 tests/test_acceptance_dd04.py
"""
import json
import os
import re
import sys
from collections import Counter
from decimal import Decimal

# Make the repo root importable when run directly.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from dist_core import pipeline, approval as approval_mod, verify, journal, bifurcation
from dist_core import intake as intake_mod
from dist_core.businessdays import add_business_days

HANDOFF = os.path.join(ROOT, "examples", "dd04_handoff.json")
IA_LEDGER = os.path.join(ROOT, "examples", "opniscience_ia_ledger.json")
OUT_ROOT = os.path.join(ROOT, "output")

NINE_COLS = ["roc", "pref", "gain_gross", "gp_catchup", "mgmt_fees",
             "gp_carry", "lp_carry", "total_lp_take_away", "gp_portion_ref"]

GP_LEAK_LABELS = ("gp carry", "carried interest", "gp catch", "gp portion", "gp take")

results = []  # (item_letter, label, passed)


def check(letter, label, cond):
    results.append((letter, label, bool(cond)))
    return bool(cond)


def main():
    # ── Run the pipeline ──────────────────────────────────────────────────────
    manifest = pipeline.run_distribution(HANDOFF, IA_LEDGER, OUT_ROOT)
    bundle = manifest["archive_root"]

    with open(HANDOFF) as f:
        handoff = json.load(f)

    # Recompute the pieces the test needs to assert against, from source.
    class_waterfall = handoff["class_waterfall"]
    lp_register = handoff["lp_register"]
    allocation = bifurcation.per_lp_bifurcation(class_waterfall, lp_register)
    lp_rows = allocation["lp_rows"]

    # ── (a) intake mode == waterfall_handoff; no waterfall cascade import ─────
    wo = intake_mod.intake_waterfall_handoff(HANDOFF)
    mode_ok = wo.get("intake_mode") == "waterfall_handoff"
    # No cascade functions exist in bifurcation; intake imports handoff only.
    import dist_core.intake as _intake
    import dist_core.pipeline as _pl
    cascade_names = ("european_waterfall_single_class", "european_waterfall_class_level",
                     "american_waterfall_deal", "american_clawback_test")
    no_cascade = (not any(hasattr(bifurcation, n) for n in cascade_names)
                  and "waterfall" not in [m for m in dir(_intake)
                                          if m in ("runner",)])
    # The pipeline module must not import a waterfall cascade module.
    pl_src = open(_pl.__file__).read()
    no_cascade_import = ("import runner" not in pl_src
                         and "european_waterfall" not in pl_src
                         and "american_waterfall" not in pl_src)
    check("a", "intake mode == waterfall_handoff & no waterfall cascade import",
          mode_ok and no_cascade and no_cascade_import)

    # ── (b) IR email file exists ─────────────────────────────────────────────
    ir_path = os.path.join(bundle, "09_Other_Documents", "ir_kyc_email_draft.html")
    check("b", "IR email file exists", os.path.exists(ir_path))

    # ── (c) each LP row has all 9 columns ────────────────────────────────────
    cols_ok = all(all(c in r for c in NINE_COLS) for r in lp_rows) and len(lp_rows) > 0
    check("c", "each LP row has all 9 columns", cols_ok)

    # ── (d) Σ total_lp_take_away & Σ(lp+gp) to the cent ──────────────────────
    sum_lp = sum(bifurcation.to_d(r["total_lp_take_away"]) for r in lp_rows)
    sum_gp = sum(bifurcation.to_d(r["gp_portion_ref"]) for r in lp_rows)
    sum_lp_q = bifurcation.round_2(sum_lp)
    sum_total_q = bifurcation.round_2(sum_lp + sum_gp)
    check("d", "Σ total_lp_take_away == 350,011,919.31 and Σ(lp+gp) == 380,752,000.00",
          sum_lp_q == Decimal("350011919.31") and sum_total_q == Decimal("380752000.00"))

    # ── (e) diff gate PASS ───────────────────────────────────────────────────
    scratch_primary = os.path.join(OUT_ROOT, "scratch", "primary_allocation.json")
    diff = verify.verify_waterfall_allocation(scratch_primary, HANDOFF)
    check("e", "diff gate PASS", diff["gate_status"] == "PASS")

    # ── (f) JE balanced ──────────────────────────────────────────────────────
    je = journal.generate_waterfall_je(allocation, "DD-04",
                                       handoff["value_date"], handoff["fund_name"])
    check("f", "JE balanced", je["balanced"] is True)

    # ── (g) approval action set + final FULLY_APPROVED ───────────────────────
    action_set_ok = approval_mod.VALID_ACTIONS["fund_admin"] == \
        ["hold", "revise", "reject", "approve"]
    apr = approval_mod.create_approval_request(
        "DD-04", "OPNI-VCF-I",
        {"lp_count": len(lp_rows), "lp_take_away": float(sum_lp_q),
         "tie_out_pass": True},
        {"gate_status": "PASS"}, {"gate_status": "PASS", "hard_stop_count": 0},
        {"je_shape": je["je_shape"], "balanced": True})
    apr = approval_mod.submit_approval(apr, "fa", "approve")
    apr = approval_mod.submit_approval(apr, "gp1", "approve")
    apr = approval_mod.submit_approval(apr, "gp2", "approve")
    check("g", "approval action set Hold/Revise/Reject/Approve & FULLY_APPROVED",
          action_set_ok and approval_mod.is_fully_approved(apr))

    # ── (h) a notice due date == notice_date + 3bd & exactly 10 ILPA files ───
    notice_dir = os.path.join(bundle, "01_LP_Distribution_Notices")
    one_notice = sorted(os.listdir(notice_dir))[0]
    notice_html = open(os.path.join(notice_dir, one_notice)).read()
    # value_date 2026-06-24 (Wed) -> due 2026-06-29 (Mon)
    expected_due = add_business_days(handoff["value_date"], 3).isoformat()
    due_ok = expected_due in notice_html
    ilpa_dir = os.path.join(bundle, "02_ILPA_Statements")
    ilpa_files = [f for f in os.listdir(ilpa_dir) if f.startswith("ilpa_")]
    check("h", "notice due == notice_date+3bd & exactly 10 ILPA files",
          due_ok and len(ilpa_files) == 10)

    # ── (i) eod summary has pct_sent/pct_pending + exception fields ──────────
    # Read the audit log's reconcile event for the structured EOD summary.
    audit_path = os.path.join(OUT_ROOT, "run", "audit", "dd_audit.json")
    audit_log = json.load(open(audit_path))
    recon_evt = next((e for e in audit_log["events"]
                      if e["phase"] == "reconcile"), {})
    recon_data = recon_evt.get("data", {}).get("reconciliation", {})
    eod_has = ("pct_sent" in recon_data and "pct_pending" in recon_data)
    # exception fields present in the EOD report HTML / returned detail
    eod_html = open(os.path.join(bundle, "07_Reconciliation_Report",
                                 "eod_report.html")).read().lower()
    exc_ok = ("returned" in eod_html or "pending" in eod_html)
    check("i", "eod summary has pct_sent/pct_pending + exception fields",
          eod_has and exc_ok and recon_data.get("returned", 0) >= 1)

    # ── (j) close output has ia_ledger_reconciliation status PASS ────────────
    close_json = json.load(open(os.path.join(bundle, "09_Other_Documents",
                                             "DD-04_close.json")))
    ia_status = close_json.get("ia_ledger_reconciliation", {}).get("status")
    check("j", "close ia_ledger_reconciliation status PASS", ia_status == "PASS")

    # ── (k) audit verify_chain valid ─────────────────────────────────────────
    from dist_core import audit as _audit
    chain = _audit.verify_chain(audit_path)
    check("k", "audit verify_chain valid", chain.get("valid") is True)

    # ── (l) grep bundle 01-09 for GP labels -> 0 (excl _dist_core, events.jsonl)
    gp_hits = 0
    for folder in sorted(os.listdir(bundle)):
        if folder == "_dist_core" or folder == "events.jsonl":
            continue
        fpath = os.path.join(bundle, folder)
        if not os.path.isdir(fpath):
            continue
        if not re.match(r"0[1-9]_", folder):
            continue
        for root, _dirs, files in os.walk(fpath):
            for fn in files:
                if fn == "events.jsonl":
                    continue
                _fl = fn.lower()
                # Calc/verification output, allocation schedule, and notices
                # INTENTIONALLY show GP catch-up + carried interest (fund-admin
                # requirement) — exempt from the unintended-leak grep.
                if (_fl.startswith("calculation_report.")
                        or _fl.startswith("allocation_schedule.")
                        or _fl.startswith("notice_")):
                    continue
                full = os.path.join(root, fn)
                ext = os.path.splitext(fn)[1].lower()
                if ext == ".xlsx":
                    try:
                        from openpyxl import load_workbook
                        wb = load_workbook(full, read_only=True, data_only=True)
                        text = []
                        for ws in wb.worksheets:
                            for row in ws.iter_rows(values_only=True):
                                for cell in row:
                                    if cell is not None:
                                        text.append(str(cell))
                        wb.close()
                        content = "\n".join(text).lower()
                    except Exception:
                        content = ""
                else:
                    try:
                        content = open(full, encoding="utf-8",
                                       errors="replace").read().lower()
                    except Exception:
                        content = ""
                for label in GP_LEAK_LABELS:
                    if label in content:
                        gp_hits += 1
                        print(f"  [GP LEAK] {folder}/{fn}: '{label}'")
                        break
    check("l", "GP-label grep over NON-intended deliverables (excl calc/alloc/notices) == 0",
          gp_hits == 0)

    # ── (m) carried interest (GP portion) + catch-up SHOWN in calc + notices ──
    calc_html = open(os.path.join(bundle, "04_Investor_Calculations",
                                  "calculation_report.html"),
                     encoding="utf-8").read().lower()
    calc_gp_ok = ("gp catch-up" in calc_html) and ("gp carry" in calc_html)
    nl = notice_html.lower()
    notice_gp_ok = ("gp catch-up" in nl) and ("carried interest" in nl)
    check("m", "carried interest + catch-up shown in calc report AND LP notices",
          calc_gp_ok and notice_gp_ok)

    # ── Report ────────────────────────────────────────────────────────────────
    print("\n" + "=" * 72)
    print("DD-04 ACCEPTANCE (spec §6)")
    print("=" * 72)
    all_pass = True
    for letter, label, passed in results:
        status = "PASS" if passed else "FAIL"
        if not passed:
            all_pass = False
        print(f"  ({letter}) {status}  {label}")

    print("-" * 72)
    print(f"  Σ LP take-away      = {sum_lp_q}")
    print(f"  Σ (lp + gp)         = {sum_total_q}")
    print(f"  diff gate           = {diff['gate_status']}")
    print("-" * 72)
    print("BUNDLE MANIFEST SUMMARY")
    print(f"  file_count            = {manifest['file_count']}")
    print(f"  chain_verified        = {manifest['chain_verified']}")
    print(f"  all_hashes_verified   = {manifest['all_hashes_verified']}")
    print(f"  gp_redaction_verified = {manifest['gp_redaction_verified']}")
    folder_counts = Counter()
    for fmeta in manifest["files"]:
        folder_counts[fmeta["path"].split(os.sep)[0]] += 1
    print("  per-folder counts:")
    from dist_core import archive as _arch
    for folder in _arch.BUNDLE_FOLDERS:
        print(f"    {folder}: {folder_counts.get(folder, 0)}")
    print("=" * 72)
    print("OVERALL: " + ("PASS" if all_pass else "FAIL"))

    assert all_pass, "One or more §6 acceptance items FAILED"
    return 0


if __name__ == "__main__":
    sys.exit(main())
