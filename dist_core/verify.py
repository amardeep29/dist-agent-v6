#!/usr/bin/env python3
"""
Distribution Allocation Diff — Independent Re-Verification (100% GATE).

Alternate algorithmic path from dd-allocation-calc:
  Primary (calc):  per-LP iteration, class_share × each tier, then sum to class
  Alternate (diff): compute class subtotals FIRST from waterfall, then allocate
                    each class total proportionally to LPs within that class,
                    and compare all 9 columns

The diff must match the primary across ALL LP rows within tolerance.
Any deviation = HARD STOP. This is the Step 5 gate in the distribution flow.
"""
import json, os, sys
from decimal import Decimal as D, ROUND_HALF_UP
from datetime import datetime, timezone

TOLERANCE = D("1.00")


def to_d(val):
    if isinstance(val, D): return val
    if val is None: return D("0")
    return D(str(val))


def round_2(val):
    return val.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def verify_waterfall_allocation(primary_path, handoff_path):
    """
    Re-verify a waterfall bifurcation using an alternate algorithmic path.

    Alternate path logic:
      1. Load the class waterfall from the handoff (same source data)
      2. For each class, compute the class-level LP take-away
      3. For each LP in that class, compute: (lp_commitment / class_commitment) × class_lp_take_away
         This is ONE multiplication, not 9 separate tier multiplications
      4. Then decompose that single total into 9 columns by the class tier proportions
      5. Compare every cell against the primary allocation

    This is genuinely different from the primary path which multiplies each tier independently.
    """
    with open(primary_path) as f:
        primary = json.load(f)
    with open(handoff_path) as f:
        handoff = json.load(f)

    if primary.get("distribution_type") != "waterfall_bifurcation":
        return verify_roc_allocation(primary_path)

    class_waterfall = handoff["class_waterfall"]
    lp_register = handoff["lp_register"]

    # Build the alternate allocation
    alt_rows = {}

    for cls_name, cw in class_waterfall.items():
        cls_commitment = to_d(cw["commitment"])
        if cls_commitment <= D("0"):
            continue

        # Class-level amounts
        cls_lp_take = to_d(cw["lp_take_away"])
        cls_gp_take = to_d(cw["gp_take_away"])
        cls_total = cls_lp_take + cls_gp_take

        # Tier proportions relative to class total distributed
        if cls_total > D("0"):
            prop_roc = to_d(cw["tier1_roc"]) / cls_total
            prop_pref = to_d(cw["tier2_pref"]) / cls_total
            prop_gain = to_d(cw["profit_gross"]) / cls_total
            prop_catchup = to_d(cw["gp_catchup"]) / cls_total
            prop_fees = to_d(cw["mgmt_fees"]) / cls_total
            prop_gp_carry = to_d(cw["gp_carry"]) / cls_total
            prop_lp_carry = to_d(cw["lp_carry"]) / cls_total
        else:
            continue

        # Get LPs in this class
        for lp in lp_register:
            lp_cls = str(lp.get("class", ""))
            cls_key = lp_cls.replace("Class ", "").strip()
            if cls_key != cls_name and lp_cls != cls_name:
                continue
            if lp_cls.upper().startswith("GP"):
                continue

            # ALTERNATE PATH: single share × class total, then decompose
            lp_share = to_d(lp["commitment"]) / cls_commitment
            lp_total_distributed = cls_total * lp_share

            alt_rows[lp["lp_id"]] = {
                "roc": round_2(lp_total_distributed * prop_roc),
                "pref": round_2(lp_total_distributed * prop_pref),
                "gain_gross": round_2(lp_total_distributed * prop_gain),
                "gp_catchup": round_2(lp_total_distributed * prop_catchup),
                "mgmt_fees": round_2(lp_total_distributed * prop_fees),
                "gp_carry": round_2(lp_total_distributed * prop_gp_carry),
                "lp_carry": round_2(lp_total_distributed * prop_lp_carry),
                "total_lp_take_away": round_2(cls_lp_take * lp_share),
                "gp_portion_ref": round_2(abs(to_d(cw["gp_catchup"])) * lp_share +
                                          abs(to_d(cw["mgmt_fees"])) * lp_share +
                                          abs(to_d(cw["gp_carry"])) * lp_share),
            }

    # Compare against primary
    columns = ["roc", "pref", "gain_gross", "gp_catchup", "mgmt_fees",
               "gp_carry", "lp_carry", "total_lp_take_away", "gp_portion_ref"]

    checks = []
    all_pass = True

    for prow in primary.get("lp_rows", []):
        lp_id = prow["lp_id"]
        if lp_id not in alt_rows:
            checks.append({"lp_id": lp_id, "status": "MISSING_IN_ALT", "failures": []})
            all_pass = False
            continue

        arow = alt_rows[lp_id]
        failures = []
        for col in columns:
            p_val = to_d(prow[col])
            a_val = arow[col]
            delta = abs(p_val - a_val)
            if delta > TOLERANCE:
                failures.append({
                    "column": col, "primary": str(p_val), "alternate": str(a_val),
                    "delta": str(delta),
                })

        status = "PASS" if not failures else "FAIL"
        if failures:
            all_pass = False
        checks.append({"lp_id": lp_id, "status": status, "failures": failures})

    # Summary
    pass_count = sum(1 for c in checks if c["status"] == "PASS")
    fail_count = sum(1 for c in checks if c["status"] != "PASS")

    report = {
        "verification_type": "waterfall_bifurcation_diff",
        "primary_path": primary_path,
        "handoff_path": handoff_path,
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "lp_count": len(checks),
        "pass_count": pass_count,
        "fail_count": fail_count,
        "gate_status": "PASS" if all_pass else "HARD_STOP",
        "tolerance": str(TOLERANCE),
        "checks": checks,
    }

    return report


def verify_roc_allocation(primary_path):
    """
    Re-verify a ROC-only allocation using an alternate path.
    Alternate: recompute PSP from raw commitments and multiply independently.
    """
    with open(primary_path) as f:
        primary = json.load(f)

    meta = primary.get("metadata", {})
    fund_total = to_d(meta.get("fund_total", "0"))
    fund_size = to_d(meta.get("fund_size", "0"))

    if fund_size <= D("0") or fund_total <= D("0"):
        return {"gate_status": "HARD_STOP", "reason": "Missing fund_total or fund_size in metadata"}

    # Alternate path: recompute from raw data
    checks = []
    all_pass = True

    for prow in primary.get("lp_rows", []):
        alt_psp = to_d(prow["commitment"]) / fund_size
        alt_alloc = round_2(fund_total * alt_psp)
        p_alloc = to_d(prow["total_lp_take_away"])
        delta = abs(p_alloc - alt_alloc)

        status = "PASS" if delta <= TOLERANCE else "FAIL"
        if status == "FAIL":
            all_pass = False
        checks.append({
            "lp_id": prow["lp_id"], "status": status,
            "primary": str(p_alloc), "alternate": str(alt_alloc), "delta": str(delta),
        })

    return {
        "verification_type": "roc_only_diff",
        "primary_path": primary_path,
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "lp_count": len(checks),
        "pass_count": sum(1 for c in checks if c["status"] == "PASS"),
        "fail_count": sum(1 for c in checks if c["status"] != "PASS"),
        "gate_status": "PASS" if all_pass else "HARD_STOP",
        "tolerance": str(TOLERANCE),
        "checks": checks,
    }


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="Distribution allocation diff reviewer")
    p.add_argument("--primary", required=True, help="Path to primary allocation JSON")
    p.add_argument("--handoff", help="Path to distribution_handoff.json (waterfall only)")
    p.add_argument("--output", help="Path to write reviewer report")
    a = p.parse_args()

    if a.handoff:
        report = verify_waterfall_allocation(a.primary, a.handoff)
    else:
        report = verify_roc_allocation(a.primary)

    gate = report["gate_status"]
    print(f"Gate: {gate}")
    print(f"LPs: {report['lp_count']} ({report['pass_count']} pass, {report['fail_count']} fail)")

    if a.output:
        os.makedirs(os.path.dirname(a.output), exist_ok=True)
        with open(a.output, "w") as f:
            json.dump(report, f, indent=2)
        print(f"Report: {a.output}")

    if gate != "PASS":
        failures = [c for c in report["checks"] if c["status"] != "PASS"]
        for f in failures[:10]:
            print(f"  FAIL: {f}")
        sys.exit(1)
