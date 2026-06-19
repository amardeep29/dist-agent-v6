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
