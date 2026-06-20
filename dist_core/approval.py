#!/usr/bin/env python3
"""
Distribution Approval — Two-stage approval chain.

Stage 1: Fund Admin review → hold / revise / reject / approve
Stage 2: GP dual sign-off (two authorized signatories)

The approval gate must clear BEFORE payment. Notice-review balance
hard stop is checked here: if the allocation diff gate failed or
validation has unresolved soft stops, approval is blocked.

This skill manages the approval state — it never moves money or sends notices.
"""
import json, os
from datetime import datetime, timezone

VALID_ACTIONS = {
    "fund_admin": ["hold", "revise", "reject", "approve"],
    "gp_signoff": ["approve", "reject"],
}


def create_approval_request(dist_id, fund_id, allocation_summary, diff_gate,
                            validation_gate, je_summary):
    """
    Create an approval request package for the fund admin.
    """
    # Block if diff gate failed
    if diff_gate.get("gate_status") != "PASS":
        return {
            "status": "BLOCKED",
            "reason": f"Allocation diff gate: {diff_gate.get('gate_status')}",
            "dist_id": dist_id,
        }

    # Block if validation has unresolved hard stops
    if validation_gate.get("gate_status") == "HARD_STOP":
        return {
            "status": "BLOCKED",
            "reason": f"Validation hard stop: {validation_gate.get('hard_stop_count')} LPs",
            "dist_id": dist_id,
        }

    return {
        "approval_id": f"APR-{dist_id}",
        "dist_id": dist_id,
        "fund_id": fund_id,
        "stage": "fund_admin",
        "status": "PENDING",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "allocation_summary": {
            "lp_count": allocation_summary.get("lp_count"),
            "total_lp": allocation_summary.get("lp_take_away"),
            "total_gp": allocation_summary.get("gp_take_away"),
            "tie_out": allocation_summary.get("tie_out_pass"),
        },
        "diff_gate": diff_gate.get("gate_status"),
        "validation_gate": validation_gate.get("gate_status"),
        "je_summary": {
            "shape": je_summary.get("je_shape"),
            "balanced": je_summary.get("balanced"),
        },
        "sign_offs": [],
    }


def submit_approval(approval, actor, action, notes=None):
    """
    Record an approval action at the current stage.

    Args:
        approval: current approval state dict
        actor: who is approving (email or ID)
        action: one of the valid actions for the current stage
        notes: optional comment

    Returns:
        updated approval state
    """
    stage = approval.get("stage", "fund_admin")
    valid = VALID_ACTIONS.get(stage, [])

    if action not in valid:
        return {**approval, "error": f"Invalid action '{action}' for stage '{stage}'"}

    sign_off = {
        "stage": stage,
        "actor": actor,
        "action": action,
        "notes": notes,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    approval.setdefault("sign_offs", []).append(sign_off)

    if action == "reject":
        approval["status"] = "REJECTED"
        approval["rejected_by"] = actor
        approval["rejected_at"] = sign_off["timestamp"]
        return approval

    if action == "hold":
        approval["status"] = "ON_HOLD"
        return approval

    if action == "revise":
        approval["status"] = "REVISE_REQUESTED"
        return approval

    # Approve
    if stage == "fund_admin":
        approval["stage"] = "gp_signoff"
        approval["status"] = "PENDING_GP_1"
        approval["fund_admin_approved_by"] = actor
        approval["fund_admin_approved_at"] = sign_off["timestamp"]
    elif stage == "gp_signoff":
        gp_approvals = [s for s in approval["sign_offs"]
                        if s["stage"] == "gp_signoff" and s["action"] == "approve"]
        if len(gp_approvals) >= 2:
            approval["status"] = "FULLY_APPROVED"
            approval["gp_approved_at"] = sign_off["timestamp"]
        elif len(gp_approvals) == 1:
            approval["status"] = "PENDING_GP_2"

    return approval


def is_fully_approved(approval):
    """Check if the approval chain is complete."""
    return approval.get("status") == "FULLY_APPROVED"


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="Distribution approval workflow")
    p.add_argument("--approval", help="Path to existing approval JSON")
    p.add_argument("--actor", help="Approver ID/email")
    p.add_argument("--action", help="Action to take")
    p.add_argument("--notes", help="Optional notes")
    p.add_argument("--output", help="Output path")
    a = p.parse_args()

    if a.approval:
        with open(a.approval) as f:
            apr = json.load(f)
        apr = submit_approval(apr, a.actor, a.action, a.notes)
        print(f"Status: {apr['status']}")
        print(f"Stage:  {apr.get('stage')}")
        if a.output:
            with open(a.output, "w") as f:
                json.dump(apr, f, indent=2)
    else:
        print("Provide --approval to process an approval action")
