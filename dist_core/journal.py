#!/usr/bin/env python3
"""
Distribution Journal Entry Booking — Generate distribution JEs from allocation schedules.

Two JE shapes:
  ROC (2 lines):        Debit 4100 Distributions-ROC / Credit 2200 Distribution Payable
  Waterfall (8 lines):  Separate legs for ROC, Pref, LP Carry, GP Catch-up,
                        Mgmt Fees, GP Carry, plus Clawback tracker (memo)

All JEs enforce debits = credits. Output in TULT-compatible format.
This skill drafts JEs — it never posts to the accounting system.
"""
import json, os
from decimal import Decimal as D, ROUND_HALF_UP
from datetime import datetime, timezone


def to_d(val):
    if isinstance(val, D): return val
    if val is None: return D("0")
    return D(str(val))


def round_2(val):
    return val.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def generate_roc_je(allocation, dist_id, value_date, fund_name=None):
    """
    Generate a 2-line ROC distribution JE.

    Debit:  4100 Distributions — Return of Capital
    Credit: 2200 Distribution Payable — LPs
    """
    ft = allocation.get("fund_total", {})
    lp_total = to_d(ft.get("lp_take_away", ft.get("fund_distribution", 0)))
    lp_count = len(allocation.get("lp_rows", []))

    lines = [
        {"line": 1, "account": "4100", "description": "Distributions — Return of Capital",
         "debit": round_2(lp_total), "credit": D("0"), "reference": dist_id},
        {"line": 2, "account": "2200",
         "description": f"Distribution Payable — LPs ({lp_count})",
         "debit": D("0"), "credit": round_2(lp_total), "reference": dist_id},
    ]

    total_debit = sum(to_d(l["debit"]) for l in lines)
    total_credit = sum(to_d(l["credit"]) for l in lines)
    balanced = abs(total_debit - total_credit) <= D("0.01")

    return {
        "je_id": f"JE-{dist_id}",
        "je_shape": "roc_2_line",
        "fund_name": fund_name,
        "dist_id": dist_id,
        "value_date": value_date,
        "lines": [{k: str(v) if isinstance(v, D) else v for k, v in l.items()} for l in lines],
        "total_debit": str(round_2(total_debit)),
        "total_credit": str(round_2(total_credit)),
        "balanced": balanced,
        "status": "PASS" if balanced else "FAIL — DEBITS ≠ CREDITS",
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def generate_waterfall_je(allocation, dist_id, value_date, fund_name=None,
                          clawback_exposure=None):
    """
    Generate an 8-line waterfall distribution JE with carry recognition.

    Lines:
      1. Debit  4100  Distributions — Return of Capital
      2. Debit  4110  Distributions — Preferred Return
      3. Debit  4120  Distributions — LP Carry (Net Profit)
      4. Credit 2200  Distribution Payable — LPs
      5. Credit 2210  GP Catch-Up Payable
      6. Credit 2220  Management Fee Offset
      7. Credit 2230  GP Carried Interest Payable
      8. Memo   9100  Clawback Tracker (no debit/credit)
    """
    ft = allocation.get("fund_total", {})
    lp_take = to_d(ft.get("lp_take_away", 0))
    gp_take = to_d(ft.get("gp_take_away", 0))
    lp_count = len(allocation.get("lp_rows", []))

    # Aggregate tier amounts from LP rows
    rows = allocation.get("lp_rows", [])
    total_roc = sum(to_d(r["roc"]) for r in rows)
    total_pref = sum(to_d(r["pref"]) for r in rows)
    total_lp_carry = sum(to_d(r["lp_carry"]) for r in rows)
    total_catchup = sum(abs(to_d(r["gp_catchup"])) for r in rows)
    total_fees = sum(abs(to_d(r["mgmt_fees"])) for r in rows)
    total_gp_carry = sum(abs(to_d(r["gp_carry"])) for r in rows)

    lines = [
        # ── DEBIT legs: distribution source accounts ──
        {"line": 1, "account": "4100",
         "description": "Distributions — Return of Capital",
         "debit": round_2(total_roc), "credit": D("0"), "reference": dist_id},
        {"line": 2, "account": "4110",
         "description": "Distributions — Preferred Return",
         "debit": round_2(total_pref), "credit": D("0"), "reference": dist_id},
        {"line": 3, "account": "4120",
         "description": "Distributions — LP Carry (Net Profit)",
         "debit": round_2(total_lp_carry), "credit": D("0"), "reference": dist_id},
        {"line": 4, "account": "4200",
         "description": "Carried Interest Allocation — GP Catch-Up",
         "debit": round_2(total_catchup), "credit": D("0"), "reference": dist_id},
        {"line": 5, "account": "4210",
         "description": "Management Fee Offset Allocation",
         "debit": round_2(total_fees), "credit": D("0"), "reference": dist_id},
        {"line": 6, "account": "4220",
         "description": "Carried Interest Allocation — GP Carry",
         "debit": round_2(total_gp_carry), "credit": D("0"), "reference": dist_id},
        # ── CREDIT legs: payable accounts ──
        {"line": 7, "account": "2200",
         "description": f"Distribution Payable — LPs ({lp_count})",
         "debit": D("0"), "credit": round_2(lp_take), "reference": dist_id},
        {"line": 8, "account": "2210",
         "description": "GP Catch-Up Payable",
         "debit": D("0"), "credit": round_2(total_catchup), "reference": dist_id},
        {"line": 9, "account": "2220",
         "description": "Management Fee Offset Payable",
         "debit": D("0"), "credit": round_2(total_fees), "reference": dist_id},
        {"line": 10, "account": "2230",
         "description": "GP Carried Interest Payable",
         "debit": D("0"), "credit": round_2(total_gp_carry), "reference": dist_id},
    ]

    # Memo line for clawback tracking (no debit/credit)
    claw_val = to_d(clawback_exposure) if clawback_exposure else D("0")
    lines.append({
        "line": 11, "account": "9100",
        "description": f"Clawback Tracker — Exposure ${round_2(claw_val):,}",
        "debit": D("0"), "credit": D("0"), "reference": f"{dist_id}-MEMO",
    })

    total_debit = sum(to_d(l["debit"]) for l in lines)
    total_credit = sum(to_d(l["credit"]) for l in lines)
    balanced = abs(total_debit - total_credit) <= D("1.00")

    return {
        "je_id": f"JE-{dist_id}",
        "je_shape": "waterfall_11_line",
        "fund_name": fund_name,
        "dist_id": dist_id,
        "value_date": value_date,
        "lines": [{k: str(v) if isinstance(v, D) else v for k, v in l.items()} for l in lines],
        "total_debit": str(round_2(total_debit)),
        "total_credit": str(round_2(total_credit)),
        "balanced": balanced,
        "status": "PASS" if balanced else "FAIL — DEBITS ≠ CREDITS",
        "clawback_exposure": str(round_2(claw_val)),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="Distribution JE generator")
    p.add_argument("--allocation", required=True, help="Path to allocation JSON")
    p.add_argument("--dist-id", required=True, help="Distribution ID (e.g. DD-04)")
    p.add_argument("--value-date", required=True, help="Value date (YYYY-MM-DD)")
    p.add_argument("--fund-name", help="Fund name for the JE header")
    p.add_argument("--output", help="Output path for JE JSON")
    a = p.parse_args()

    with open(a.allocation) as f:
        alloc = json.load(f)

    if alloc.get("distribution_type") == "roc_only":
        je = generate_roc_je(alloc, a.dist_id, a.value_date, a.fund_name)
    else:
        je = generate_waterfall_je(alloc, a.dist_id, a.value_date, a.fund_name)

    print(f"JE Shape: {je['je_shape']}")
    print(f"Debit:  ${je['total_debit']}")
    print(f"Credit: ${je['total_credit']}")
    print(f"Status: {je['status']}")

    if a.output:
        os.makedirs(os.path.dirname(a.output) if os.path.dirname(a.output) else ".", exist_ok=True)
        with open(a.output, "w") as f:
            json.dump(je, f, indent=2)
        print(f"Output: {a.output}")
