---
name: wf-verify
description: "Verify waterfall calculations — run tie-out checks on class totals, fund totals, and deal-level returns. Confirm LP + GP = Total, per-class carry rates are correct, and the loss-recoupment gate is applied consistently. Use after wf-engine produces scenario results."
---

# Waterfall Verification

Independent verification of waterfall engine output.

> **Verify only — never modifies the waterfall output.**

## How to invoke

```python
from dist_core.waterfall import verify_tie_out, to_d, round_2
check = verify_tie_out("total_distributed", actual, expected, tolerance="1.00")
```

## Checks

1. **LP + GP = Total**: Per class and fund-wide
2. **Carry rates**: GP carry / profit = stated carry rate per class
3. **Loss recoupment**: If any deal is underwater, verify gate logic
4. **Clawback**: If American carry > European carry, verify clawback amount
5. **Cross-scenario**: SC1 vs SC2 deltas make directional sense

## Output

Verification report with PASS/FAIL per check and variance amounts.
