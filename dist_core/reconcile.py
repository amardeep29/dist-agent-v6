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


# -- Exception classification --------------------------------------------------
# Every LP item carries an exception_reason. "none" means the wire settled
# cleanly. Anything that did not settle is mapped to a non-"none" reason so the
# operator knows what to chase.
EXCEPTION_REASONS = ("none", "bank_issue", "investor_change", "deal_change")

# Heuristic: map a free-text return/failure reason to a category. Defaults to
# bank_issue for returned/failed wires (the most common operational cause).
_INVESTOR_CHANGE_HINTS = (
    "investor", "kyc", "account closed", "name change", "ownership",
    "beneficiary", "registration", "transfer of interest", "assignment",
)
_DEAL_CHANGE_HINTS = (
    "deal", "amount revised", "allocation change", "rescind", "cancelled deal",
    "restructure", "side letter", "amendment",
)
_BANK_HINTS = (
    "bank", "wire", "aba", "routing", "iban", "swift", "rejected by bank",
    "invalid account", "returned funds", "nsf", "recall",
)


def classify_exception(raw_reason, status):
    """
    Map a wire status (+ optional free-text reason) to an exception category.

    Settled/clean wires -> "none". Returned/failed/unmatched -> a non-"none"
    reason inferred from the reason text, defaulting to "bank_issue".
    """
    st = str(status or "").upper()
    if st in ("SETTLED", "MATCHED", "COMPLETE", "NONE", ""):
        return "none"

    text = str(raw_reason or "").lower()
    if any(h in text for h in _INVESTOR_CHANGE_HINTS):
        return "investor_change"
    if any(h in text for h in _DEAL_CHANGE_HINTS):
        return "deal_change"
    if any(h in text for h in _BANK_HINTS):
        return "bank_issue"
    # Non-settled with no diagnostic text: treat as an operational bank issue.
    return "bank_issue"


def _default_action(exception_reason, status):
    """Suggest a default action_taken note for a given exception."""
    if exception_reason == "none":
        return ""
    st = str(status or "").upper()
    base = {
        "bank_issue": "Investigate wire with bank; re-issue payment instruction",
        "investor_change": "Confirm updated investor banking/KYC details before re-wire",
        "deal_change": "Escalate to deal team; confirm revised allocation",
    }.get(exception_reason, "Investigate and re-process")
    if st == "NO_CONFIRMATION":
        return "Follow up on missing wire confirmation"
    if st == "AMOUNT_MISMATCH":
        return "Reconcile amount difference; confirm correct net wire"
    return base


def match_settlements(payment_file, confirmations, due_date=None):
    """
    Match wire confirmations to payment instructions.

    Args:
        payment_file: generated payment file with instructions
        confirmations: list of dicts with lp_id, amount, status, ref, timestamp
        due_date:     optional ISO due date; carried into the result so the EOD
                      summary can measure percentages "to the due date".

    Returns:
        reconciliation result with matched/unmatched/returned/failed. Every LP
        item carries `exception_reason` (one of EXCEPTION_REASONS) and a free
        text `action_taken`. Summary totals (expected/settled/pending dollars)
        are included for percentage reporting.
    """
    instructions = {i["lp_id"]: i for i in payment_file.get("instructions", [])}
    conf_by_lp = {}
    for c in confirmations:
        conf_by_lp.setdefault(c["lp_id"], []).append(c)

    matched = []
    unmatched = []
    returned = []
    failed = []

    total_expected = D("0")
    total_settled = D("0")

    for lp_id, instr in instructions.items():
        expected = to_d(instr["net_wire_amount"])
        total_expected += expected
        confs = conf_by_lp.get(lp_id, [])

        if not confs:
            reason = classify_exception(None, "NO_CONFIRMATION")
            unmatched.append({"lp_id": lp_id, "expected": str(expected),
                              "status": "NO_CONFIRMATION",
                              "exception_reason": reason,
                              "action_taken": _default_action(reason, "NO_CONFIRMATION")})
            continue

        for conf in confs:
            actual = to_d(conf.get("amount", 0))
            delta = abs(expected - actual)

            if conf.get("status") == "returned":
                reason = classify_exception(conf.get("reason"), "RETURNED")
                returned.append({"lp_id": lp_id, "expected": str(expected),
                                 "actual": str(actual), "reason": conf.get("reason"),
                                 "status": "RETURNED",
                                 "exception_reason": reason,
                                 "action_taken": _default_action(reason, "RETURNED")})
            elif conf.get("status") == "failed":
                reason = classify_exception(conf.get("reason"), "FAILED")
                failed.append({"lp_id": lp_id, "expected": str(expected),
                               "reason": conf.get("reason"), "status": "FAILED",
                               "exception_reason": reason,
                               "action_taken": _default_action(reason, "FAILED")})
            elif delta <= D("0.01"):
                total_settled += actual
                matched.append({"lp_id": lp_id, "amount": str(actual),
                                "confirmed_at": conf.get("timestamp"),
                                "status": "SETTLED",
                                "exception_reason": "none",
                                "action_taken": ""})
            else:
                reason = classify_exception(conf.get("reason"), "AMOUNT_MISMATCH")
                unmatched.append({"lp_id": lp_id, "expected": str(expected),
                                  "actual": str(actual), "delta": str(delta),
                                  "status": "AMOUNT_MISMATCH",
                                  "exception_reason": reason,
                                  "action_taken": _default_action(reason, "AMOUNT_MISMATCH")})

    total = len(instructions)
    total_pending = round_2(total_expected - total_settled)
    if total_pending < D("0"):
        total_pending = D("0.00")

    # Percentages of dollars settled vs expected, measured to the due date.
    if total_expected > 0:
        pct_sent = round(float(total_settled / total_expected) * 100, 1)
    else:
        pct_sent = 0.0
    pct_pending = round(100.0 - pct_sent, 1)

    return {
        "dist_id": payment_file.get("dist_id"),
        "reconciled_at": datetime.now(timezone.utc).isoformat(),
        "due_date": due_date,
        "total_wires": total,
        "settled": len(matched),
        "unmatched": len(unmatched),
        "returned": len(returned),
        "failed": len(failed),
        "total_expected": str(round_2(total_expected)),
        "total_settled": str(round_2(total_settled)),
        "total_pending": str(total_pending),
        "pct_sent": pct_sent,
        "pct_pending": pct_pending,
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

    Includes dollar totals and pct_sent / pct_pending (settled vs expected,
    to the due date) alongside the per-status counts. Each exceptions entry
    carries its exception_reason and action_taken.
    """
    exceptions = []
    for item in (recon_result.get("unmatched_detail", [])
                 + recon_result.get("returned_detail", [])
                 + recon_result.get("failed_detail", [])):
        exceptions.append({
            "lp_id": item.get("lp_id"),
            "status": item.get("status"),
            "expected": item.get("expected"),
            "exception_reason": item.get("exception_reason", "bank_issue"),
            "action_taken": item.get("action_taken", ""),
        })

    return {
        "dashboard_type": "distribution_eod",
        "dist_id": recon_result.get("dist_id"),
        "due_date": recon_result.get("due_date"),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "summary": {
            "total_wires": recon_result.get("total_wires"),
            "settled": recon_result.get("settled"),
            "pending": recon_result.get("unmatched"),
            "returned": recon_result.get("returned"),
            "failed": recon_result.get("failed"),
            "total_expected": recon_result.get("total_expected"),
            "total_settled": recon_result.get("total_settled"),
            "total_pending": recon_result.get("total_pending"),
            "pct_sent": recon_result.get("pct_sent"),
            "pct_pending": recon_result.get("pct_pending"),
            "settlement_rate": recon_result.get("settlement_rate"),
        },
        "exceptions": exceptions,
        "status": recon_result.get("status"),
        "action_required": recon_result.get("status") != "COMPLETE",
    }
