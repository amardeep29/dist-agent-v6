---
name: dd-allocation-diff
description: "Independent re-verification of distribution allocations via alternate algorithmic path — 100% GATE. Primary path multiplies each tier independently per LP. This skill computes class total first, allocates proportionally, decomposes by tier proportions. Every LP cell must match within $1.00. Any deviation = HARD STOP. Use as Step 5 after dd-je-booking. This is the quality gate."
---

# Distribution Allocation Diff — 100% GATE

Two different algorithms must agree on every LP, every column.

> **This is the quality gate. If it fails, the distribution is blocked.**

## How to invoke

```python
from dist_core.verify import verify_waterfall_allocation, verify_roc_allocation

# Waterfall:
report = verify_waterfall_allocation(primary_alloc_path, handoff_path)

# ROC:
report = verify_roc_allocation(primary_alloc_path)
# report.gate_status: "PASS" | "HARD_STOP"
```

## Alternate algorithm (waterfall)

**Primary (dd-allocation-calc):** `class_share × tier_amount` per LP, per tier (9 independent multiplications)
**Alternate (this skill):** `class_share × class_total_distributed` → single LP total → decompose into 9 columns using tier proportions

These are genuinely different computations that must produce the same result within $1.00.

## Alternate algorithm (ROC)

**Primary:** `fund_total × PSP` from the engine
**Alternate:** Recompute PSP from raw commitments and multiply independently

## Gate

`gate_status: "PASS"` → continue to dd-notice-draft
`gate_status: "HARD_STOP"` → distribution blocked, human review required



## HTML Verification Report (MANDATORY)

Every execution MUST also produce `<output_dir>/<dist_id>_dd_allocation_diff_verification.html`:

```python
from dist_core.report import generate_step_verification_html

generate_step_verification_html(
    step_name="dd-allocation-diff",
    dist_id=dist_id,
    fund_name=fund_name,
    inputs={"primary_alloc_path": primary_alloc_path, "algorithm": "alternate-proportional", "tolerance": "$1.00"},
    outputs={"gate_status": report.gate_status, "max_deviation": report.max_deviation, "cells_compared": report.cells_compared, "cells_within_tolerance": report.cells_within_tolerance},
    checks=[
        {"name": "100% cell match", "status": report.gate_status, "detail": f"Max deviation: ${report.max_deviation:,.2f} across {report.cells_compared} cells"},
        {"name": "LP total match", "status": "PASS" if report.lp_total_match else "HARD_STOP", "detail": f"Primary: ${report.primary_lp_total:,.2f} vs Alternate: ${report.alternate_lp_total:,.2f}"},
        {"name": "GP total match", "status": "PASS" if report.gp_total_match else "HARD_STOP", "detail": f"Primary: ${report.primary_gp_total:,.2f} vs Alternate: ${report.alternate_gp_total:,.2f}"},
    ],
    gate_status=report.gate_status,
    output_path=f"{output_dir}/{dist_id}_dd_allocation_diff_verification.html",
    audit_hash=audit_hash
)
```

This report is the **human-readable verification artifact** for this step — the 100% quality gate. It must be generated even when the step ends in HARD_STOP — inspectors need to see what failed and why.