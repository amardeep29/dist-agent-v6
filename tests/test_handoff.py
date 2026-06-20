#!/usr/bin/env python3
"""
Plain-python tests for dist_core.handoff — runnable as:

    python3 tests/test_handoff.py

No pytest required. Prints "ALL PASS" if every assertion holds.
"""
import os
import sys

# Make the repo root importable when run as `python3 tests/test_handoff.py`.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dist_core import handoff


def make_good_handoff():
    """A minimal but COMPLETE DD-04-shaped handoff: 2 classes that foot."""

    def class_block(commitment, lp_take_away, gp_take_away):
        # Every CLASS_TIER_KEYS key is present. Only the *_take_away fields and
        # the fund totals participate in footing; the rest just satisfy shape.
        return {
            "commitment": commitment,
            "tier1_roc": "0.00",
            "tier2_pref": "0.00",
            "profit_gross": "0.00",
            "gp_catchup": "0.00",
            "mgmt_fees": "0.00",
            "gp_carry": "0.00",
            "lp_carry": "0.00",
            "lp_take_away": lp_take_away,
            "gp_take_away": gp_take_away,
        }

    return {
        # Header
        "fund_id": "OPN-IV",
        "fund_name": "Opniscience Fund IV",
        "dist_id": "DD-04",
        "deal_ref": "Q2-2026 realization",
        "period": "Q2-2026",
        "value_date": "2026-06-24",
        "gate_status": "OPEN",
        "total_distributed": "330000.00",
        "total_lp": "300000.00",
        "total_gp": "30000.00",
        # Per-class bifurcation: A + B foot to the fund totals.
        "class_waterfall": {
            "Class A": class_block("502110000", "200000.00", "20000.00"),
            "Class B": class_block("160000000", "100000.00", "10000.00"),
        },
        # Small register, valid shape.
        "lp_register": [
            {"lp_id": "LP-A-0001", "name": "Atlantic STRS",
             "class": "Class A", "commitment": "200000.00",
             "side_letter": True},
            {"lp_id": "LP-B-0001", "name": "Beacon Pension",
             "class": "Class B", "commitment": "100000.00",
             "side_letter": False},
        ],
    }


def test_validate_good():
    data = make_good_handoff()
    res = handoff.validate_handoff(data)
    assert res["ok"] is True, f"expected ok, got errors: {res['errors']}"
    assert res["errors"] == [], res["errors"]
    print("PASS  validate_handoff ok on full DD-04-shaped dict")


def test_validate_missing_class_tier():
    data = make_good_handoff()
    # Remove gp_carry from Class B -> must reject with a precise error.
    del data["class_waterfall"]["Class B"]["gp_carry"]
    res = handoff.validate_handoff(data)
    assert res["ok"] is False, "expected ok=False when Class B lacks gp_carry"
    expected = "class Class B missing tier key: gp_carry"
    assert expected in res["errors"], (
        f"expected error {expected!r} naming B/gp_carry, got: {res['errors']}"
    )
    print("PASS  validate_handoff names Class B + gp_carry on missing tier")


def test_validate_empty_register():
    data = make_good_handoff()
    data["lp_register"] = []
    res = handoff.validate_handoff(data)
    assert res["ok"] is False, "expected ok=False on empty register"
    assert any("lp_register" in e for e in res["errors"]), res["errors"]
    print("PASS  validate_handoff rejects empty lp_register")


def test_foots_good():
    data = make_good_handoff()
    res = handoff.foots(data)
    assert res["ok"] is True, f"expected foots ok, got: {res['checks']}"
    assert all(c["ok"] for c in res["checks"]), res["checks"]
    print("PASS  foots() True on the good dict (3 checks)")


if __name__ == "__main__":
    test_validate_good()
    test_validate_missing_class_tier()
    test_validate_empty_register()
    test_foots_good()
    print("ALL PASS")
