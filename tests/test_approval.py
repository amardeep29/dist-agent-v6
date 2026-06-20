#!/usr/bin/env python3
"""
Plain-python tests for dist_core.approval — runnable as:

    python3 tests/test_approval.py

No pytest required. Prints "ALL PASS" if every assertion holds.

Covers Task 9 of the handoff-first refactor:
  * the fund-admin action set is Hold / Revise / Reject / Approve,
  * `revise` => REVISE_REQUESTED,
  * the full approve chain (fund_admin approve, two gp approves) => FULLY_APPROVED,
  * the old "forward" action is no longer valid.
"""
import os
import sys

# Make the repo root importable when run as `python3 tests/test_approval.py`.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dist_core import approval


PASS_DIFF = {"gate_status": "PASS"}
PASS_VALIDATION = {"gate_status": "PASS"}
ALLOC = {"lp_count": 3, "lp_take_away": "100.00", "gp_take_away": "10.00",
         "tie_out_pass": True}
JE = {"je_shape": "distribution_payable", "balanced": True}


def fresh_request():
    apr = approval.create_approval_request(
        "DD-04", "OPNI", ALLOC, PASS_DIFF, PASS_VALIDATION, JE)
    assert apr["status"] == "PENDING", f"unexpected initial status {apr['status']}"
    assert apr["stage"] == "fund_admin"
    return apr


def test_action_set():
    """The fund-admin action set is exactly Hold / Revise / Reject / Approve."""
    assert approval.VALID_ACTIONS["fund_admin"] == ["hold", "revise", "reject", "approve"], \
        approval.VALID_ACTIONS["fund_admin"]
    assert "forward" not in approval.VALID_ACTIONS["fund_admin"]
    assert "revise" in approval.VALID_ACTIONS["fund_admin"]


def test_revise_sets_revise_requested():
    """`revise` at the fund-admin stage => REVISE_REQUESTED."""
    apr = fresh_request()
    apr = approval.submit_approval(apr, "admin@opni.com", "revise",
                                   notes="please revise class B")
    assert apr["status"] == "REVISE_REQUESTED", apr["status"]
    # Should NOT advance the stage on revise.
    assert apr["stage"] == "fund_admin", apr["stage"]
    assert apr["sign_offs"][-1]["action"] == "revise"


def test_forward_no_longer_valid():
    """The old "forward" action is rejected as invalid."""
    apr = fresh_request()
    out = approval.submit_approval(apr, "admin@opni.com", "forward")
    assert "error" in out, "expected an error for the retired 'forward' action"
    assert "Invalid action 'forward'" in out["error"], out["error"]
    # No FORWARDED status anywhere.
    assert out.get("status") != "FORWARDED"


def test_full_approve_chain():
    """fund_admin approve + two gp approves => FULLY_APPROVED."""
    apr = fresh_request()

    # Stage 1: fund admin approve -> advance to gp_signoff.
    apr = approval.submit_approval(apr, "admin@opni.com", "approve")
    assert apr["stage"] == "gp_signoff", apr["stage"]
    assert apr["status"] == "PENDING_GP_1", apr["status"]
    assert not approval.is_fully_approved(apr)

    # Stage 2: first GP signatory.
    apr = approval.submit_approval(apr, "gp1@opni.com", "approve")
    assert apr["status"] == "PENDING_GP_2", apr["status"]
    assert not approval.is_fully_approved(apr)

    # Stage 2: second GP signatory -> FULLY_APPROVED.
    apr = approval.submit_approval(apr, "gp2@opni.com", "approve")
    assert apr["status"] == "FULLY_APPROVED", apr["status"]
    assert approval.is_fully_approved(apr)


def test_hold_still_works():
    """`hold` => ON_HOLD (sanity, the other retained action)."""
    apr = fresh_request()
    apr = approval.submit_approval(apr, "admin@opni.com", "hold")
    assert apr["status"] == "ON_HOLD", apr["status"]


def main():
    test_action_set()
    test_revise_sets_revise_requested()
    test_forward_no_longer_valid()
    test_full_approve_chain()
    test_hold_still_works()
    print("ALL PASS")


if __name__ == "__main__":
    main()
