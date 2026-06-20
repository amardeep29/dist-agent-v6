#!/usr/bin/env python3
"""
Test: per-class, per-column largest-remainder footing on the waterfall
bifurcation path of per_lp_bifurcation.

Self-contained — builds a 2-class handoff-shaped class_waterfall plus a small
LP register whose per-class commitment sums equal the class commitments, then
asserts the per-LP cents foot EXACTLY to the class tiers and the fund total.

DD-04 Class A / Class B tier magnitudes are used (from the implementation plan):
  Class A lp_take_away 244,337,868.01 ; Class B lp_take_away 80,000,000.00
  Fund LP take-away (A+B) = 324,337,868.01

Run: python3 tests/test_footing.py
"""
import os, sys
from decimal import Decimal as D

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dist_core.bifurcation import per_lp_bifurcation, to_d, round_2  # noqa: E402

CENT = D("0.01")


# ── DD-04 magnitude class tiers (A + B) ──────────────────────────────
# total_lp_take_away per class = tier1_roc + tier2_pref + lp_carry.
CLASS_WATERFALL = {
    "A": {
        "commitment": D("502110000"),
        "tier1_roc": D("146616120"),
        "tier2_pref": D("55170613"),
        "profit_gross": D("66422283.16"),
        "gp_catchup": D("-11034122.60"),
        "mgmt_fees": D("-2199241.80"),
        "gp_carry": D("-10637783.75"),
        "lp_carry": D("42551135.01"),
        "lp_take_away": D("244337868.01"),
        "gp_take_away": D("23871148.15"),
    },
    "B": {
        "commitment": D("160000000"),
        "tier1_roc": D("48000000"),
        "tier2_pref": D("18000000"),
        "profit_gross": D("19200000"),
        "gp_catchup": D("-2000000"),
        "mgmt_fees": D("-1200000"),
        "gp_carry": D("-2000000"),
        "lp_carry": D("14000000"),
        "lp_take_away": D("80000000.00"),
        "gp_take_away": D("5200000.00"),
    },
}


def _largest_remainder_split(total, n):
    """Split an integer-dollar `total` into n positive commitments that sum
    EXACTLY to total, using uneven-but-footed cent amounts (stress-tests the
    footing residual logic with ragged class shares)."""
    total = D(str(total))
    base = (total / n).quantize(CENT)
    parts = [base] * n
    # fix residual so sum == total exactly
    diff = total - sum(parts)
    parts[0] = parts[0] + diff
    # make the shares ragged so rounding remainders vary across LPs
    bump = D("1234.57")
    if n >= 2:
        parts[0] = parts[0] + bump
        parts[1] = parts[1] - bump
    if n >= 4:
        parts[2] = parts[2] + D("0.33")
        parts[3] = parts[3] - D("0.33")
    assert sum(parts) == total, (sum(parts), total)
    return parts


def build_register():
    reg = []
    # Class A: 13 LPs summing to 502,110,000
    a_parts = _largest_remainder_split("502110000", 13)
    for i, c in enumerate(a_parts, 1):
        reg.append({"lp_id": f"LP-A-{i:04d}", "name": f"Class A LP {i}",
                    "class": "Class A", "commitment": str(c)})
    # Class B: 7 LPs summing to 160,000,000
    b_parts = _largest_remainder_split("160000000", 7)
    for i, c in enumerate(b_parts, 1):
        reg.append({"lp_id": f"LP-B-{i:04d}", "name": f"Class B LP {i}",
                    "class": "Class B", "commitment": str(c)})
    # sanity: per-class commitment sums equal class commitments
    a_sum = sum(to_d(r["commitment"]) for r in reg if r["class"] == "Class A")
    b_sum = sum(to_d(r["commitment"]) for r in reg if r["class"] == "Class B")
    assert a_sum == CLASS_WATERFALL["A"]["commitment"], (a_sum,)
    assert b_sum == CLASS_WATERFALL["B"]["commitment"], (b_sum,)
    return reg


def main():
    reg = build_register()
    result = per_lp_bifurcation(CLASS_WATERFALL, reg)
    rows = result["lp_rows"]

    fund_lp_take = D("324337868.01")  # 244337868.01 + 80000000.00

    failures = 0

    def check(label, cond, extra=""):
        nonlocal failures
        if cond:
            print(f"  PASS  {label}")
        else:
            print(f"  FAIL  {label}  {extra}")
            failures += 1

    # 1) Fund total_lp_take_away sums to the cent
    sum_total = sum(r["total_lp_take_away"] for r in rows)
    check("Sum total_lp_take_away == fund LP take-away (to the cent)",
          sum_total == fund_lp_take, f"got {sum_total} want {fund_lp_take}")

    # 2) Per class total_lp_take_away == class lp_take_away
    for cls_key, cls_label in (("A", "Class A"), ("B", "Class B")):
        cls_rows = [r for r in rows if r["class"] == cls_label]
        cls_sum = sum(r["total_lp_take_away"] for r in cls_rows)
        want = CLASS_WATERFALL[cls_key]["lp_take_away"]
        check(f"Sum total_lp_take_away for {cls_label} == class lp_take_away",
              cls_sum == want, f"got {cls_sum} want {want}")

    # 3) EVERY footed monetary column foots to its class tier to the cent
    col_to_tier = {
        "roc": "tier1_roc", "pref": "tier2_pref", "gain_gross": "profit_gross",
        "gp_catchup": "gp_catchup", "mgmt_fees": "mgmt_fees",
        "gp_carry": "gp_carry", "lp_carry": "lp_carry",
    }
    for cls_key, cls_label in (("A", "Class A"), ("B", "Class B")):
        cls_rows = [r for r in rows if r["class"] == cls_label]
        for col, tier in col_to_tier.items():
            col_sum = sum(r[col] for r in cls_rows)
            want = round_2(CLASS_WATERFALL[cls_key][tier])
            check(f"{cls_label} column '{col}' foots to tier {tier}",
                  col_sum == want, f"got {col_sum} want {want}")

    # 4) total_lp_take_away is internally consistent: == roc + pref + lp_carry
    consistent = all(
        r["total_lp_take_away"] == r["roc"] + r["pref"] + r["lp_carry"]
        for r in rows
    )
    check("Per-LP total_lp_take_away == roc + pref + lp_carry (internally consistent)",
          consistent)

    # 5) gp_portion_ref present (internal, non-rendered)
    has_gp_ref = all("gp_portion_ref" in r for r in rows)
    check("Per-LP internal gp_portion_ref present", has_gp_ref)

    # 6) reconciliation gate passes
    check("Bifurcation reconciliation tie_out_pass == True",
          result["tie_out_pass"] is True,
          f"recon={result['reconciliation']}")

    print()
    if failures == 0:
        print("ALL PASS")
        return 0
    print(f"{failures} CHECK(S) FAILED")
    return 1


if __name__ == "__main__":
    sys.exit(main())
