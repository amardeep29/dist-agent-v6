---
name: dd-payment
description: "Generate wire instruction files for distribution payments. Pre-payment HARD STOP checks — fund balance ≥ total, SSI on file, sanctions re-screen, approval FULLY_APPROVED. Wire file per LP (net of withholding). Wires go BEFORE notices. Use as Step 9. This skill generates payment files — does NOT execute wires."
---

# Distribution Payment

Wire release orchestration with HARD STOP pre-checks.

> **This skill generates payment instruction files — it does NOT execute wires.**

## How to invoke

```python
from dist_core.payment import pre_payment_check, generate_payment_file
# Pre-check:
check = pre_payment_check(approval, fund_balance=500000000, allocation=alloc, ssi_registry=ssi)
assert check["gate_status"] == "PASS"
# Generate wires:
pf = generate_payment_file(allocation, "DD-04", "2026-06-30", withholding_rates={"LP045": "0.30"})
```

## Pre-payment checks (all HARD STOP)
1. Approval = FULLY_APPROVED
2. Fund balance ≥ total distribution
3. SSI on file per LP
4. Sanctions re-screen (final check)

## Payment file
One wire line per LP: gross, withholding rate, withholding amount, net wire, currency, value date, reference (`DIST-DD-04-LP003`).
