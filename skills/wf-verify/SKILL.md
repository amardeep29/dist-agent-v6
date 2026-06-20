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



## HTML Verification Report (MANDATORY)

Every execution MUST also produce `<output_dir>/<dist_id>_wf_verify_verification.html`:

```python
from dist_core.report import generate_step_verification_html

generate_step_verification_html(
    step_name="wf-verify",
    dist_id=dist_id,
    fund_name=fund_name,
    inputs={"scenario_result_path": scenario_result_path, "num_classes": num_classes},
    outputs={"checks_passed": checks_passed, "checks_failed": checks_failed, "total_checks": total_checks},
    checks=[
        {"name": "LP + GP = Total", "status": lpgp_status, "detail": lpgp_detail},
        {"name": "Carry rates correct", "status": carry_status, "detail": carry_detail},
        {"name": "Loss recoupment gate", "status": loss_status, "detail": loss_detail},
        {"name": "Clawback test", "status": claw_status, "detail": claw_detail},
        {"name": "Cross-scenario consistency", "status": cross_status, "detail": cross_detail},
    ],
    gate_status=overall_gate,
    output_path=f"{output_dir}/{dist_id}_wf_verify_verification.html",
    audit_hash=audit_hash
)
```

This report is the **human-readable verification artifact** for this step. It must be generated even when the step ends in HARD_STOP — inspectors need to see what failed and why.