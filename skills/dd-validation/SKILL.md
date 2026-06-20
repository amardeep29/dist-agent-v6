---
name: dd-validation
description: "Run pre-distribution compliance checks on every LP — KYC/AML, OFAC/SDN/EU sanctions, account floor (5% minimum remaining), eligibility (active/not defaulted), tax/FATCA/CRS. Outcome: PASS, SOFT_STOP, or HARD_STOP. Soft stops escalate at dd-notice-review. Use as Step 2 after dd-intake."
---

# Distribution Validation

Pre-distribution compliance gate. Every LP must pass before allocation.

> **This skill validates — it never computes allocations or moves money.**

## How to invoke

```python
from dist_core.validation import validate_distribution, validate_lp
report = validate_distribution(work_order, lp_rows=allocation_rows, sanctions_list=sanctions_set)
# report.gate_status: "PASS" | "SOFT_STOP" | "HARD_STOP"
```

## Checks per LP

1. **KYC/AML**: Valid KYC on file → SOFT_STOP if expired
2. **Sanctions**: OFAC/SDN/EU screening → HARD_STOP if flagged
3. **Account floor**: Remaining capital ≥ 5% of commitment → SOFT_STOP if below
4. **Eligibility**: LP status = Active → HARD_STOP if suspended/defaulted
5. **Tax/FATCA/CRS**: Compliant → SOFT_STOP if pending

## Escalation

SOFT_STOP here becomes HARD_STOP at dd-notice-review if unresolved. HARD_STOP excludes the LP from the allocation entirely.



## HTML Verification Report (MANDATORY)

Every execution MUST also produce `<output_dir>/<dist_id>_dd_validation_verification.html`:

```python
from dist_core.report import generate_step_verification_html

generate_step_verification_html(
    step_name="dd-validation",
    dist_id=dist_id,
    fund_name=fund_name,
    inputs={"lp_count": len(lp_rows), "sanctions_list_size": len(sanctions_set)},
    outputs={"gate_status": report.gate_status, "pass_count": report.pass_count, "soft_stop_count": report.soft_stop_count, "hard_stop_count": report.hard_stop_count},
    checks=[
        {"name": "KYC/AML", "status": kyc_status, "detail": f"{kyc_pass}/{len(lp_rows)} LPs current"},
        {"name": "Sanctions (OFAC/SDN/EU)", "status": sanctions_status, "detail": f"{sanctions_flagged} flagged" if sanctions_flagged else "All clear"},
        {"name": "Account floor (5%)", "status": floor_status, "detail": f"{floor_below} LPs below floor" if floor_below else "All above"},
        {"name": "Eligibility (active)", "status": elig_status, "detail": f"{elig_excluded} excluded" if elig_excluded else "All active"},
        {"name": "Tax/FATCA/CRS", "status": tax_status, "detail": f"{tax_pending} pending" if tax_pending else "All compliant"},
    ],
    gate_status=report.gate_status,
    output_path=f"{output_dir}/{dist_id}_dd_validation_verification.html",
    audit_hash=audit_hash
)
```

This report is the **human-readable verification artifact** for this step. It must be generated even when the step ends in HARD_STOP — inspectors need to see what failed and why.