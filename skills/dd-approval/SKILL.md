---
name: dd-approval
description: "Manage the two-stage distribution approval chain — Stage 1: fund admin review (Hold/Revise/Reject/Approve), Stage 2: GP dual sign-off (two authorized signatories). Blocks if diff gate failed or validation has unresolved hard stops. Must be FULLY_APPROVED before payment. Use as Steps 7-8."
---

# Distribution Approval

Two-stage approval chain gating wire release.

> **This skill manages approval state — it never moves money or sends notices.**

## How to invoke

```python
from dist_core.approval import create_approval_request, submit_approval, is_fully_approved
# Create request:
apr = create_approval_request(dist_id, fund_id, alloc_summary, diff_gate, validation_gate, je_summary)
# Stage 1 — fund admin (hold / revise / reject / approve):
apr = submit_approval(apr, "admin@opniscience.com", "approve", notes="Reviewed allocation schedule")
# Stage 2 — GP sign-off (need 2):
apr = submit_approval(apr, "gp1@opniscience.com", "approve")
apr = submit_approval(apr, "gp2@opniscience.com", "approve")
# Check:
assert is_fully_approved(apr)  # True after 2 GP approvals
```

## Stage 1: Fund Admin
Actions: Hold / Revise / Reject / Approve. Blocked if diff gate ≠ PASS or validation = HARD_STOP.

- **Hold** → `ON_HOLD` (pause; no stage advance).
- **Revise** → `REVISE_REQUESTED` (send back for revision; no stage advance).
- **Reject** → `REJECTED` (terminal).
- **Approve** → advances to Stage 2 (GP dual sign-off).

## Stage 2: GP Dual Sign-off
Two authorized GP signatories must approve → FULLY_APPROVED.



## HTML Verification Report (MANDATORY)

Every execution MUST also produce `<output_dir>/<dist_id>_dd_approval_verification.html`:

```python
from dist_core.report import generate_step_verification_html

generate_step_verification_html(
    step_name="dd-approval",
    dist_id=dist_id,
    fund_name=fund_name,
    inputs={"dist_id": dist_id, "approval_stage": current_stage, "diff_gate": diff_gate, "validation_gate": validation_gate},
    outputs={"approval_status": apr["status"], "admin_decision": apr.get("admin_decision"), "gp_approvals": apr.get("gp_approval_count", 0)},
    checks=[
        {"name": "Diff gate PASS", "status": "PASS" if diff_gate == "PASS" else "HARD_STOP", "detail": f"Diff gate: {diff_gate}"},
        {"name": "Validation gate clear", "status": "PASS" if validation_gate != "HARD_STOP" else "HARD_STOP", "detail": f"Validation: {validation_gate}"},
        {"name": "Fund admin approved", "status": "PASS" if apr.get("admin_decision") == "approve" else "PENDING", "detail": f"Admin: {apr.get('admin_decision', 'pending')}"},
        {"name": "GP dual sign-off", "status": "PASS" if apr.get("gp_approval_count", 0) >= 2 else "PENDING", "detail": f"{apr.get('gp_approval_count', 0)}/2 GP signatures"},
    ],
    gate_status=apr["status"],
    output_path=f"{output_dir}/{dist_id}_dd_approval_verification.html",
    audit_hash=audit_hash
)
```

This report is the **human-readable verification artifact** for this step. It must be generated even when the step ends in HARD_STOP — inspectors need to see what failed and why.