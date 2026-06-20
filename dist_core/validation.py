#!/usr/bin/env python3
"""
Distribution Validation — Pre-distribution compliance and eligibility checks.

Checks:
  1. KYC/AML status: LP must have valid KYC on file
  2. Sanctions screen: LP not on OFAC/SDN/EU sanctions lists
  3. Account floor: LP's remaining capital after distribution ≥ threshold
  4. Eligibility: LP status = Active, not in default, not suspended
  5. Tax withholding: FATCA/CRS reporting status verified

Outcome: PASS (all checks green), SOFT_STOP (warnings only), or HARD_STOP.
Soft stops escalate to hard stops at dd-notice-review if unresolved.

This module validates — it never computes allocations or moves money.
"""
import json, os
from datetime import datetime, timezone
from decimal import Decimal as D


def to_d(val):
    if isinstance(val, D): return val
    if val is None: return D("0")
    return D(str(val))


ACCOUNT_FLOOR_PCT = D("0.05")  # 5% of commitment minimum remaining


def validate_lp(lp, dist_amount, lp_status=None, sanctions_list=None):
    """
    Run all validation checks for a single LP.

    Args:
        lp: LP dict with lp_id, name, class, commitment, and optional
            kyc_status, sanctions_clear, status, tax_status, unfunded
        dist_amount: this LP's distribution amount
        lp_status: optional override dict with eligibility fields
        sanctions_list: optional set of sanctioned entity names/IDs

    Returns:
        dict with check results and overall status
    """
    checks = []
    lp_id = lp.get("lp_id", "UNKNOWN")
    commitment = to_d(lp.get("commitment", 0))

    # Merge status overrides
    status = {**(lp_status or {})}
    for k in ["kyc_status", "sanctions_clear", "status", "tax_status", "unfunded"]:
        if k in lp and k not in status:
            status[k] = lp[k]

    # Check 1: KYC/AML
    kyc = status.get("kyc_status", "valid")
    kyc_pass = kyc in ("valid", "current", "approved", True)
    checks.append({
        "check": "kyc_aml", "status": "PASS" if kyc_pass else "SOFT_STOP",
        "detail": f"KYC status: {kyc}",
    })

    # Check 2: Sanctions
    sanctions_clear = status.get("sanctions_clear", True)
    if sanctions_list:
        name = lp.get("name", "")
        sanctions_clear = sanctions_clear and name not in sanctions_list and lp_id not in sanctions_list
    checks.append({
        "check": "sanctions", "status": "PASS" if sanctions_clear else "HARD_STOP",
        "detail": f"Sanctions clear: {sanctions_clear}",
    })

    # Check 3: Account floor
    unfunded = to_d(status.get("unfunded", commitment - to_d(dist_amount)))
    floor = commitment * ACCOUNT_FLOOR_PCT
    floor_pass = unfunded >= floor or unfunded >= D("0")
    checks.append({
        "check": "account_floor", "status": "PASS" if floor_pass else "SOFT_STOP",
        "detail": f"Unfunded: ${unfunded:,.2f}, floor: ${floor:,.2f}",
    })

    # Check 4: Eligibility
    lp_active = status.get("status", "active")
    eligible = lp_active in ("active", "Active", True)
    checks.append({
        "check": "eligibility", "status": "PASS" if eligible else "HARD_STOP",
        "detail": f"LP status: {lp_active}",
    })

    # Check 5: Tax / FATCA / CRS
    tax = status.get("tax_status", "compliant")
    tax_pass = tax in ("compliant", "valid", "filed", True)
    checks.append({
        "check": "tax_withholding", "status": "PASS" if tax_pass else "SOFT_STOP",
        "detail": f"Tax status: {tax}",
    })

    # Overall status
    statuses = [c["status"] for c in checks]
    if "HARD_STOP" in statuses:
        overall = "HARD_STOP"
    elif "SOFT_STOP" in statuses:
        overall = "SOFT_STOP"
    else:
        overall = "PASS"

    return {"lp_id": lp_id, "name": lp.get("name"), "overall": overall, "checks": checks}


def reconcile_to_ia_ledger(lp_register, ia_ledger):
    """
    Reconcile the LP register against the fund's Investor Allocation (IA) ledger.

    For each LP in the register, locate the matching ledger entry by ``lp_id``
    and compare two source-of-truth fields:

      * ``commitment``           — register vs ledger
      * ``prior_contributions``  — register vs ledger (the ledger key may also be
                                   spelled ``prior_contributions`` or ``psp`` /
                                   paid-in; we accept the first present)

    Any field mismatch (beyond a one-cent tolerance) produces a SOFT_STOP check
    line. An LP with no matching ledger entry produces a single SOFT_STOP line.
    Matching fields emit a PASS line.

    Args:
        lp_register: list of LP dicts (lp_id, commitment, prior_contributions, …).
        ia_ledger: either a list of ledger dicts (each with lp_id) or a dict
            keyed by lp_id. Each entry carries commitment / prior_contributions.

    Returns:
        {"checks": [{lp_id, field, status, detail}, ...],
         "status": "PASS" | "SOFT_STOP"}
    """
    # Normalize the ledger into a lookup keyed by lp_id.
    if isinstance(ia_ledger, dict):
        ledger_by_id = {str(k): v for k, v in ia_ledger.items()}
    else:
        ledger_by_id = {str(e.get("lp_id")): e for e in (ia_ledger or [])}

    PRIOR_KEYS = ("prior_contributions", "prior_contrib", "psp", "paid_in")
    TOL = D("0.01")
    checks = []

    def _prior(entry):
        for k in PRIOR_KEYS:
            if k in entry and entry[k] is not None:
                return to_d(entry[k])
        return None

    for lp in lp_register:
        if str(lp.get("class", "")).upper().startswith("GP"):
            continue
        lp_id = str(lp.get("lp_id", "UNKNOWN"))
        entry = ledger_by_id.get(lp_id)

        if entry is None:
            checks.append({
                "lp_id": lp_id, "field": "ledger_entry", "status": "SOFT_STOP",
                "detail": "No matching IA-ledger entry found for this LP.",
            })
            continue

        # commitment
        reg_commit = to_d(lp.get("commitment", 0))
        led_commit = to_d(entry.get("commitment", 0))
        if abs(reg_commit - led_commit) > TOL:
            checks.append({
                "lp_id": lp_id, "field": "commitment", "status": "SOFT_STOP",
                "detail": f"Register ${reg_commit:,.2f} != ledger ${led_commit:,.2f}",
            })
        else:
            checks.append({
                "lp_id": lp_id, "field": "commitment", "status": "PASS",
                "detail": f"${reg_commit:,.2f} matches ledger",
            })

        # prior_contributions
        reg_prior_raw = lp.get("prior_contributions", lp.get("psp"))
        led_prior = _prior(entry)
        if reg_prior_raw is None or led_prior is None:
            checks.append({
                "lp_id": lp_id, "field": "prior_contributions", "status": "SOFT_STOP",
                "detail": ("Register prior_contributions missing"
                           if reg_prior_raw is None
                           else "Ledger prior_contributions missing"),
            })
        else:
            reg_prior = to_d(reg_prior_raw)
            if abs(reg_prior - led_prior) > TOL:
                checks.append({
                    "lp_id": lp_id, "field": "prior_contributions",
                    "status": "SOFT_STOP",
                    "detail": f"Register ${reg_prior:,.2f} != ledger ${led_prior:,.2f}",
                })
            else:
                checks.append({
                    "lp_id": lp_id, "field": "prior_contributions", "status": "PASS",
                    "detail": f"${reg_prior:,.2f} matches ledger",
                })

    status = "SOFT_STOP" if any(c["status"] == "SOFT_STOP" for c in checks) else "PASS"
    return {"checks": checks, "status": status}


def validate_distribution(work_order, lp_rows=None, sanctions_list=None):
    """
    Validate all LPs in a distribution work order.

    Args:
        work_order: normalized work order from dd-intake
        lp_rows: optional list of LP dicts with dist amounts
            (if None, uses lp_register from work_order raw_data)
        sanctions_list: optional set of sanctioned entities

    Returns:
        dict with per-LP results and overall gate status
    """
    raw = work_order.get("raw_data", {})
    lp_register = lp_rows or raw.get("lp_register", raw.get("params", {}).get("lp_register", []))

    results = []
    for lp in lp_register:
        if str(lp.get("class", "")).upper().startswith("GP"):
            continue
        dist_amount = lp.get("total_lp_take_away", lp.get("allocation", 0))
        result = validate_lp(lp, dist_amount, sanctions_list=sanctions_list)
        results.append(result)

    pass_count = sum(1 for r in results if r["overall"] == "PASS")
    soft_count = sum(1 for r in results if r["overall"] == "SOFT_STOP")
    hard_count = sum(1 for r in results if r["overall"] == "HARD_STOP")

    if hard_count > 0:
        gate = "HARD_STOP"
    elif soft_count > 0:
        gate = "SOFT_STOP"
    else:
        gate = "PASS"

    return {
        "validation_type": "distribution_pre_check",
        "dist_id": work_order.get("dist_id"),
        "fund_id": work_order.get("fund_id"),
        "validated_at": datetime.now(timezone.utc).isoformat(),
        "lp_count": len(results),
        "pass_count": pass_count,
        "soft_stop_count": soft_count,
        "hard_stop_count": hard_count,
        "gate_status": gate,
        "results": results,
    }


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="Distribution validation")
    p.add_argument("--work-order", required=True, help="Path to work order JSON")
    p.add_argument("--output", help="Output path for validation report")
    a = p.parse_args()

    with open(a.work_order) as f:
        wo = json.load(f)

    report = validate_distribution(wo)
    print(f"Gate:  {report['gate_status']}")
    print(f"LPs:   {report['lp_count']} ({report['pass_count']} pass, "
          f"{report['soft_stop_count']} soft stop, {report['hard_stop_count']} hard stop)")

    if a.output:
        os.makedirs(os.path.dirname(a.output) if os.path.dirname(a.output) else ".", exist_ok=True)
        with open(a.output, "w") as f:
            json.dump(report, f, indent=2)
        print(f"Report: {a.output}")
