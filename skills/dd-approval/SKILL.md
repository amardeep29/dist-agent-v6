---
name: dd-approval
description: "Manage the two-stage distribution approval chain — Stage 1: fund admin review (approve/forward/reject/hold), Stage 2: GP dual sign-off (two authorized signatories). Blocks if diff gate failed or validation has unresolved hard stops. Must be FULLY_APPROVED before payment. Use as Steps 7-8."
---

# Distribution Approval

Two-stage approval chain gating wire release.

> **This skill manages approval state — it never moves money or sends notices.**

## How to invoke

```python
from dist_core.approval import create_approval_request, submit_approval, is_fully_approved
# Create request:
apr = create_approval_request(dist_id, fund_id, alloc_summary, diff_gate, validation_gate, je_summary)
# Stage 1 — fund admin:
apr = submit_approval(apr, "admin@opniscience.com", "approve", notes="Reviewed allocation schedule")
# Stage 2 — GP sign-off (need 2):
apr = submit_approval(apr, "gp1@opniscience.com", "approve")
apr = submit_approval(apr, "gp2@opniscience.com", "approve")
# Check:
assert is_fully_approved(apr)  # True after 2 GP approvals
```

## Stage 1: Fund Admin
Actions: approve, forward, reject, hold. Blocked if diff gate ≠ PASS or validation = HARD_STOP.

## Stage 2: GP Dual Sign-off
Two authorized GP signatories must approve → FULLY_APPROVED.
