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
