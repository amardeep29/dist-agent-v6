#!/usr/bin/env python3
"""
Distribution Reconcile — Track outbound wires to settlement.

Functions:
  1. Match wire confirmations to payment instructions
  2. Flag returns/rejects
  3. Generate cash JE as wires settle (clear distribution payable vs cash)
  4. Due date +1 EOD dashboard: all settled / partial / returned / failed

This skill reconciles — it does NOT execute wires or modify bank records.
"""
import json, os
from datetime import datetime, timezone
from decimal import Decimal as D, ROUND_HALF_UP


def to_d(val):
    if isinstance(val, D): return val
    if val is None: return D("0")
    return D(str(val))


def round_2(val):
    return val.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def match_settlements(payment_file, confirmations):
    """
    Match wire confirmations to payment instructions.

    Args:
        payment_file: generated payment file with instructions
        confirmations: list of dicts with lp_id, amount, status, ref, timestamp

    Returns:
        reconciliation result with matched/unmatched/returned
    """
    instructions = {i["lp_id"]: i for i in payment_file.get("instructions", [])}
    conf_by_lp = {}
    for c in confirmations:
        conf_by_lp.setdefault(c["lp_id"], []).append(c)

    matched = []
    unmatched = []
    returned = []
    failed = []

    for lp_id, instr in instructions.items():
        expected = to_d(instr["net_wire_amount"])
        confs = conf_by_lp.get(lp_id, [])

        if not confs:
            unmatched.append({"lp_id": lp_id, "expected": str(expected),
                              "status": "NO_CONFIRMATION"})
            continue

        for conf in confs:
            actual = to_d(conf.get("amount", 0))
            delta = abs(expected - actual)

            if conf.get("status") == "returned":
                returned.append({"lp_id": lp_id, "expected": str(expected),
                                 "actual": str(actual), "reason": conf.get("reason"),
                                 "status": "RETURNED"})
            elif conf.get("status") == "failed":
                failed.append({"lp_id": lp_id, "expected": str(expected),
                               "reason": conf.get("reason"), "status": "FAILED"})
            elif delta <= D("0.01"):
                matched.append({"lp_id": lp_id, "amount": str(actual),
                                "confirmed_at": conf.get("timestamp"),
                                "status": "SETTLED"})
            else:
                unmatched.append({"lp_id": lp_id, "expected": str(expected),
                                  "actual": str(actual), "delta": str(delta),
                                  "status": "AMOUNT_MISMATCH"})

    total = len(instructions)
    return {
        "dist_id": payment_file.get("dist_id"),
        "reconciled_at": datetime.now(timezone.utc).isoformat(),
        "total_wires": total,
        "settled": len(matched),
        "unmatched": len(unmatched),
        "returned": len(returned),
        "failed": len(failed),
        "settlement_rate": f"{len(matched)/total*100:.1f}%" if total > 0 else "N/A",
        "status": "COMPLETE" if len(matched) == total else "PARTIAL",
        "matched": matched,
        "unmatched_detail": unmatched,
        "returned_detail": returned,
        "failed_detail": failed,
    }


def generate_settlement_je(matched_wires, dist_id):
    """
    Generate cash JE for settled wires.
    Debit: 2200 Distribution Payable (clearing)
    Credit: 1000 Cash/Bank Account
    """
    total_settled = sum(to_d(m["amount"]) for m in matched_wires)

    lines = [
        {"line": 1, "account": "2200",
         "description": f"Clear Distribution Payable — {len(matched_wires)} wires",
         "debit": str(round_2(total_settled)), "credit": "0.00",
         "reference": f"SETTLE-{dist_id}"},
        {"line": 2, "account": "1000",
         "description": "Cash — Fund Operating Account",
         "debit": "0.00", "credit": str(round_2(total_settled)),
         "reference": f"SETTLE-{dist_id}"},
    ]

    return {
        "je_id": f"JE-SETTLE-{dist_id}",
        "je_shape": "settlement_2_line",
        "total_settled": str(round_2(total_settled)),
        "wire_count": len(matched_wires),
        "lines": lines,
        "balanced": True,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }


def eod_dashboard(recon_result):
    """
    Generate the Due Date +1 EOD dashboard summary.
    """
    return {
        "dashboard_type": "distribution_eod",
        "dist_id": recon_result.get("dist_id"),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary": {
            "total_wires": recon_result.get("total_wires"),
            "settled": recon_result.get("settled"),
            "pending": recon_result.get("unmatched"),
            "returned": recon_result.get("returned"),
            "failed": recon_result.get("failed"),
            "settlement_rate": recon_result.get("settlement_rate"),
        },
        "status": recon_result.get("status"),
        "action_required": recon_result.get("status") != "COMPLETE",
    }
