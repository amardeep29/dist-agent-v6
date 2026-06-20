#!/usr/bin/env python3
"""
Tests for dist_core.reconcile — exceptions + percentages. Plain asserts, run via:
    python3 tests/test_reconcile.py
"""
import os
import sys

# Make the repo root importable when run directly.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dist_core.reconcile import match_settlements, eod_dashboard


def _payment_file():
    # Small payment file: 4 LPs, $100 each, expected total $400.
    return {
        "dist_id": "DD-TEST",
        "instructions": [
            {"lp_id": "LP-001", "net_wire_amount": "100.00"},
            {"lp_id": "LP-002", "net_wire_amount": "100.00"},
            {"lp_id": "LP-003", "net_wire_amount": "100.00"},
            {"lp_id": "LP-004", "net_wire_amount": "100.00"},
        ],
    }


def _confirmations():
    # 3 settle cleanly; LP-003 is a returned wire (bank-side return).
    return [
        {"lp_id": "LP-001", "amount": "100.00", "status": "settled", "timestamp": "2026-06-29T10:00:00"},
        {"lp_id": "LP-002", "amount": "100.00", "status": "settled", "timestamp": "2026-06-29T10:01:00"},
        {"lp_id": "LP-003", "amount": "100.00", "status": "returned", "reason": "Wire rejected by bank — invalid account"},
        {"lp_id": "LP-004", "amount": "100.00", "status": "settled", "timestamp": "2026-06-29T10:03:00"},
    ]


def test_returned_wire_has_exception_reason():
    recon = match_settlements(_payment_file(), _confirmations(), due_date="2026-06-29")

    # The returned wire should be captured with a non-"none" exception reason.
    assert len(recon["returned_detail"]) == 1, "expected exactly one returned wire"
    ret = recon["returned_detail"][0]
    assert ret["lp_id"] == "LP-003"
    assert ret["exception_reason"] != "none", "returned wire must have a non-'none' reason"
    assert ret["exception_reason"] == "bank_issue", \
        f"bank-rejected wire should classify as bank_issue, got {ret['exception_reason']}"
    assert ret["action_taken"], "returned wire must carry an action_taken note"

    # Settled items carry exception_reason == 'none'.
    assert all(m["exception_reason"] == "none" for m in recon["matched"])


def test_summary_percentages():
    recon = match_settlements(_payment_file(), _confirmations(), due_date="2026-06-29")

    # 3 of 4 wires ($300 of $400 expected) settled.
    assert recon["total_expected"] == "400.00", recon["total_expected"]
    assert recon["total_settled"] == "300.00", recon["total_settled"]
    assert recon["total_pending"] == "100.00", recon["total_pending"]
    assert recon["pct_sent"] == 75.0, recon["pct_sent"]
    assert recon["pct_pending"] == 25.0, recon["pct_pending"]

    dash = eod_dashboard(recon)
    assert dash["summary"]["pct_sent"] == 75.0
    assert dash["summary"]["pct_pending"] == 25.0
    assert dash["due_date"] == "2026-06-29"

    # The dashboard surfaces the exception with its reason + action.
    reasons = {e["exception_reason"] for e in dash["exceptions"]}
    assert "bank_issue" in reasons, reasons
    assert all(e["action_taken"] for e in dash["exceptions"] if e["exception_reason"] != "none")


def test_investor_change_classification():
    pf = _payment_file()
    confs = [
        {"lp_id": "LP-001", "amount": "100.00", "status": "settled", "timestamp": "t"},
        {"lp_id": "LP-002", "amount": "100.00", "status": "settled", "timestamp": "t"},
        {"lp_id": "LP-003", "amount": "100.00", "status": "settled", "timestamp": "t"},
        {"lp_id": "LP-004", "amount": "0.00", "status": "failed", "reason": "Investor KYC ownership change pending"},
    ]
    recon = match_settlements(pf, confs, due_date="2026-06-29")
    failed = recon["failed_detail"][0]
    assert failed["exception_reason"] == "investor_change", failed["exception_reason"]


if __name__ == "__main__":
    test_returned_wire_has_exception_reason()
    test_summary_percentages()
    test_investor_change_classification()
    print("ALL PASS")
