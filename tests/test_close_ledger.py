#!/usr/bin/env python3
"""
Plain-python tests for dist_core.close.tie_back_to_ia_ledger — runnable as:

    python3 tests/test_close_ledger.py

No pytest required. Prints "ALL PASS" if every assertion holds.

Covers Task 11 of the handoff-first refactor:
  * per LP, cumulative_distributions = prior + this distribution,
  * DPI = cumulative_distributions / prior_contributions (guarded),
  * NAV reduced by the LP's distribution,
  * an ia_ledger_reconciliation block with status PASS is emitted,
  * close_distribution stays backward compatible when no ledger is passed.
"""
import os
import sys
from decimal import Decimal as D

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dist_core import close


# A small allocation: 2 LPs, each with this-distribution take-away.
ALLOCATION = {
    "distribution_type": "waterfall_bifurcation",
    "lp_rows": [
        {"lp_id": "LP-001", "commitment": "1000000.00",
         "total_lp_take_away": "250000.00", "roc": "100000.00"},
        {"lp_id": "LP-002", "commitment": "500000.00",
         "total_lp_take_away": "125000.00", "roc": "50000.00"},
    ],
    "fund_total": {"total_distributed": "375000.00"},
}

# IA ledger with PRIOR balances (before this distribution).
IA_LEDGER = {
    "lps": [
        {"lp_id": "LP-001", "commitment": "1000000.00",
         "prior_contributions": "1000000.00",
         "cumulative_distributions": "400000.00",
         "nav": "900000.00"},
        {"lp_id": "LP-002", "commitment": "500000.00",
         "prior_contributions": "500000.00",
         "cumulative_distributions": "100000.00",
         "nav": "450000.00"},
    ],
}


def _row(pkg, lp_id):
    for r in pkg["capital_account_updates"]:
        if r["lp_id"] == lp_id:
            return r
    raise AssertionError(f"row {lp_id} missing")


def test_tie_back_math():
    pkg = close.close_distribution(
        "DD-04", "OPNI", ALLOCATION,
        artifact_paths={},          # no files -> manifest all_present False, fine
        ia_ledger=IA_LEDGER,
    )

    recon = pkg.get("ia_ledger_reconciliation")
    assert recon is not None, "recon block missing"
    assert recon["status"] == "PASS", recon["status"]
    assert recon["reconciled_lp_count"] == 2, recon["reconciled_lp_count"]
    assert recon["variances"] == [], recon["variances"]

    # LP-001: cumulative = 400,000 + 250,000 = 650,000 ; NAV = 900,000 - 250,000 = 650,000.
    r1 = _row(pkg, "LP-001")
    assert D(r1["cumulative_distributions"]) == D("650000.00"), r1["cumulative_distributions"]
    assert D(r1["prior_cumulative_distributions"]) == D("400000.00"), r1["prior_cumulative_distributions"]
    assert D(r1["nav_post_distribution"]) == D("650000.00"), r1["nav_post_distribution"]
    # DPI = 650,000 / 1,000,000 = 65.00%
    assert r1["dpi"] == "65.00%", r1["dpi"]

    # LP-002: cumulative = 100,000 + 125,000 = 225,000 ; NAV = 450,000 - 125,000 = 325,000.
    r2 = _row(pkg, "LP-002")
    assert D(r2["cumulative_distributions"]) == D("225000.00"), r2["cumulative_distributions"]
    assert D(r2["nav_post_distribution"]) == D("325000.00"), r2["nav_post_distribution"]
    # DPI = 225,000 / 500,000 = 45.00%
    assert r2["dpi"] == "45.00%", r2["dpi"]

    # Total distribution / NAV reduction folded across LPs.
    assert D(recon["total_distribution"]) == D("375000.00"), recon["total_distribution"]
    assert D(recon["total_nav_reduction"]) == D("375000.00"), recon["total_nav_reduction"]


def test_dpi_divide_by_zero_guard():
    """prior_contributions == 0 => DPI 0.00%, no crash."""
    ledger = {"lps": [
        {"lp_id": "LP-001", "prior_contributions": "0",
         "cumulative_distributions": "0", "nav": "0"},
    ]}
    alloc = {"lp_rows": [
        {"lp_id": "LP-001", "commitment": "0",
         "total_lp_take_away": "10000.00"}]}
    pkg = close.close_distribution("DD-04", "OPNI", alloc,
                                   artifact_paths={}, ia_ledger=ledger)
    r = _row(pkg, "LP-001")
    assert r["dpi"] == "0.00%", r["dpi"]
    assert D(r["nav_post_distribution"]) == D("-10000.00"), r["nav_post_distribution"]


def test_backward_compatible_without_ledger():
    """No ia_ledger => no recon block, original behaviour preserved."""
    pkg = close.close_distribution("DD-04", "OPNI", ALLOCATION,
                                   artifact_paths={})
    assert "ia_ledger_reconciliation" not in pkg
    assert len(pkg["capital_account_updates"]) == 2


def main():
    test_tie_back_math()
    test_dpi_divide_by_zero_guard()
    test_backward_compatible_without_ledger()
    print("ALL PASS")


if __name__ == "__main__":
    main()
