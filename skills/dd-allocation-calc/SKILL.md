---
name: dd-allocation-calc
description: "Compute per-LP distribution allocations — ROC path: fund_total × PSP per LP. Waterfall path: class_tier × class_share per LP across 9 columns (ROC, Pref, Gain, Catch-up, Fees, GP Carry, LP Carry, Total LP Take-Away, GP Portion). Produces allocation schedule + reconciliation checks. Use as Step 3. Intent only — math is pinned dist_core.waterfall.per_lp_bifurcation."
---

# Per-LP Distribution Allocation

Given a validated work order and either a waterfall handoff or ROC parameters, compute each LP's distribution.

> **All arithmetic is owned by `dist_core.waterfall.per_lp_bifurcation()`.** This skill assembles typed inputs and calls the pinned function; it never re-derives formulas.

## How to invoke

```python
from dist_core.waterfall import per_lp_bifurcation, to_d
from dist_core import round_2, TOLERANCE

# Waterfall (DD-04+):
result = per_lp_bifurcation(class_waterfall, lp_register)

# ROC-only (DD-01/02/03):
result = per_lp_bifurcation(None, lp_register, roc_only_amount=Decimal("99360000"),
                             fund_size=Decimal("720000000"))
```

## Two paths

### ROC-only (DD-01/02/03)
`fund_total × PSP` per LP. PSP = lp_commitment / fund_size (includes GP commitment in denominator). Only ROC column populated. Largest-remainder rounding guarantees exact footing.

### Waterfall bifurcation (DD-04+)
`class_tier_amount × (lp_commitment / class_commitment)` across 9 columns. GP portion stored as positive reference (abs of negative netting columns).

## Reconciliation checks

**Waterfall (6 checks):** Total LP = Waterfall LP, ROC = Tier 1, Pref = Tier 2, per-class LP = class waterfall. All must PASS. Any FAIL = HARD STOP.

**ROC (2 checks):** LP total = expected, PSP sum = expected.

## Output schema

```json
{
  "distribution_type": "waterfall_bifurcation",
  "lp_count": 200,
  "lp_rows": [{ "lp_id": "LP003", "roc": 1877560.00, "pref": 706512.60, ..., "total_lp_take_away": 3128980.68 }],
  "class_subtotals": { "A": {...}, "B": {...}, "C": {...} },
  "fund_total": { "lp_take_away": 350011919.22, "gp_take_away": 30740080.69 },
  "reconciliation": [{ "check": "...", "variance": 0.09, "status": "PASS" }],
  "tie_out_pass": true
}
```



## HTML Verification Report (MANDATORY)

Every execution MUST also produce `<output_dir>/<dist_id>_dd_allocation_calc_verification.html`:

```python
from dist_core.report import generate_step_verification_html

generate_step_verification_html(
    step_name="dd-allocation-calc",
    dist_id=dist_id,
    fund_name=fund_name,
    inputs={"distribution_type": result["distribution_type"], "lp_count": result["lp_count"], "num_classes": len(result.get("class_subtotals", {}))},
    outputs={"lp_take_away": result["fund_total"]["lp_take_away"], "gp_take_away": result["fund_total"].get("gp_take_away", 0), "tie_out_pass": result["tie_out_pass"]},
    checks=[{"name": r["check"], "status": r["status"], "detail": f"Variance: ${r['variance']:,.2f}"} for r in result["reconciliation"]],
    gate_status="PASS" if result["tie_out_pass"] else "HARD_STOP",
    output_path=f"{output_dir}/{dist_id}_dd_allocation_calc_verification.html",
    audit_hash=audit_hash
)
```

This report is the **human-readable verification artifact** for this step. It must be generated even when the step ends in HARD_STOP — inspectors need to see what failed and why.