#!/usr/bin/env python3
"""
Plain-python tests for dist_core.archive — runnable as:

    python3 tests/test_archive_guard.py

No pytest required. Prints "ALL PASS" if every assertion holds.

Covers Task 12 of the handoff-first refactor:
  * the GP-leak scan is VALUE-AWARE: a rendered deliverable containing a GP
    dollar value / human label ("GP Carry: $10,637,783.75") HARD-STOPs;
  * a JSON containing ONLY a zero-valued GP field ({"gp_take_away": 0}) or an
    audit control flag ({"gp_redaction_verified": true}) does NOT stop;
  * the bundle only walks run_dir, never a sibling scratch dir.
"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dist_core import archive
from dist_core import audit as audit_mod


META = {"dist_id": "DD-04", "fund_id": "OPNI",
        "fund_name": "Opniscience Fund IV, LP", "year": "2026"}


def _build_valid_audit_log(audit_path):
    """
    Build a chain-valid audit log using dist_core.audit's own helpers, so
    archive's _verify_chain (which calls audit.verify_chain) passes.
    """
    audit_mod.log_start(audit_path, "OPNI", "DD-04", {"intake_mode": "system"})
    audit_mod.log_intake(audit_path, "OPNI", "DD-04", "system", {"ok": True})
    audit_mod.log_end(audit_path, "OPNI", "DD-04", "CLOSED", gate="PASS")
    res = audit_mod.verify_chain(audit_path)
    assert res["valid"], f"test fixture audit log not chain-valid: {res}"


def _make_run_dir(base):
    run_dir = os.path.join(base, "run")
    os.makedirs(run_dir, exist_ok=True)
    return run_dir


def test_gp_value_leak_hard_stops():
    """A rendered deliverable with a GP dollar value/label => RuntimeError."""
    base = tempfile.mkdtemp()
    try:
        run_dir = _make_run_dir(base)
        audit_path = os.path.join(base, "events.json")
        _build_valid_audit_log(audit_path)

        # A NON-exempt deliverable (EOD report) that LEAKS a GP carry figure.
        # (calc/allocation/notices are intentionally GP-bearing and exempt;
        # everything else must still HARD-STOP on GP leakage.)
        leak = os.path.join(run_dir, "eod_report.html")
        with open(leak, "w") as f:
            f.write("<html><body><p>GP Carry: $10,637,783.75</p></body></html>")

        raised = False
        try:
            archive.build_distribution_bundle(run_dir, audit_path, META,
                                              output_root=base)
        except RuntimeError as exc:
            raised = True
            assert "GP LEAKAGE DETECTED" in str(exc), str(exc)
        assert raised, "expected RuntimeError on GP-value leak, none raised"
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_intended_gp_deliverables_exempt():
    """calc/allocation/notice deliverables may carry GP and must NOT hard-stop."""
    base = tempfile.mkdtemp()
    try:
        run_dir = _make_run_dir(base)
        audit_path = os.path.join(base, "events.json")
        _build_valid_audit_log(audit_path)

        # Intended GP-bearing deliverables — must be exempt from the scan.
        with open(os.path.join(run_dir, "calculation_report.html"), "w") as f:
            f.write("<html><body><p>GP Carry: $10,637,783.75</p>"
                    "<p>GP Catch-up: $11,034,122.60</p></body></html>")
        with open(os.path.join(run_dir, "notice_LP001.html"), "w") as f:
            f.write("<html><body><p>Carried Interest (GP portion): $123.45</p>"
                    "<p>GP Catch-up: $67.89</p></body></html>")

        manifest = archive.build_distribution_bundle(run_dir, audit_path, META,
                                                     output_root=base)
        archived = {os.path.basename(e["path"]) for e in manifest["files"]}
        assert "calculation_report.html" in archived
        assert "notice_LP001.html" in archived
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_zero_and_control_flags_do_not_stop():
    """
    Zero-valued GP field and an audit control flag must NOT trip the scan.
    """
    base = tempfile.mkdtemp()
    try:
        run_dir = _make_run_dir(base)
        audit_path = os.path.join(base, "events.json")
        _build_valid_audit_log(audit_path)

        # Zero-valued GP field only — bare key + zero value is allowed.
        with open(os.path.join(run_dir, "work_order.json"), "w") as f:
            f.write('{"gp_take_away": 0}')

        # Manifest-style audit control flag — allow-listed name.
        with open(os.path.join(run_dir, "capital_accounts.json"), "w") as f:
            f.write('{"gp_redaction_verified": true, "clawback_verdict": "PASS"}')

        # A clean LP notice for good measure.
        with open(os.path.join(run_dir, "notice_LP001.html"), "w") as f:
            f.write("<html><body><p>LP distribution: $250,000.00</p></body></html>")

        manifest = archive.build_distribution_bundle(run_dir, audit_path, META,
                                                     output_root=base)
        assert manifest["gp_redaction_verified"] is True, manifest["gp_redaction_verified"]
        assert manifest["chain_verified"] is True
        # All three run_dir files were archived (plus events.jsonl).
        archived = {os.path.basename(e["path"]) for e in manifest["files"]}
        assert "work_order.json" in archived
        assert "capital_accounts.json" in archived
        assert "notice_LP001.html" in archived
    finally:
        shutil.rmtree(base, ignore_errors=True)


def test_sibling_scratch_never_ingested():
    """
    A scratch dir that is a SIBLING of run_dir (and even one inside it) must
    never be archived — even if it would leak GP economics.
    """
    base = tempfile.mkdtemp()
    try:
        run_dir = _make_run_dir(base)
        audit_path = os.path.join(base, "events.json")
        _build_valid_audit_log(audit_path)

        # Sibling scratch dir holding a GP-leaky intermediate.
        scratch = os.path.join(base, "scratch")
        os.makedirs(scratch, exist_ok=True)
        with open(os.path.join(scratch, "primary_alloc.json"), "w") as f:
            f.write('{"gp_carry": -10637783.75}')

        # A nested scratch dir INSIDE run_dir too (defense in depth) — also leaky.
        inner = os.path.join(run_dir, "scratch")
        os.makedirs(inner, exist_ok=True)
        with open(os.path.join(inner, "raw_handoff.json"), "w") as f:
            f.write('{"gp_take_away": 30740080.69}')

        # One legitimate clean deliverable in run_dir.
        with open(os.path.join(run_dir, "notice_LP001.html"), "w") as f:
            f.write("<html><body>LP only</body></html>")

        manifest = archive.build_distribution_bundle(run_dir, audit_path, META,
                                                     output_root=base)
        archived = {os.path.basename(e["path"]) for e in manifest["files"]}
        assert "primary_alloc.json" not in archived, "sibling scratch was ingested"
        assert "raw_handoff.json" not in archived, "nested scratch was ingested"
        assert "notice_LP001.html" in archived
        assert manifest["gp_redaction_verified"] is True
    finally:
        shutil.rmtree(base, ignore_errors=True)


def main():
    test_gp_value_leak_hard_stops()
    test_intended_gp_deliverables_exempt()
    test_zero_and_control_flags_do_not_stop()
    test_sibling_scratch_never_ingested()
    print("ALL PASS")


if __name__ == "__main__":
    main()
