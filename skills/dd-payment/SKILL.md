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



## HTML Verification Report (MANDATORY)

Every execution MUST also produce `<output_dir>/<dist_id>_dd_payment_verification.html`:

```python
from dist_core.report import generate_step_verification_html

generate_step_verification_html(
    step_name="dd-payment",
    dist_id=dist_id,
    fund_name=fund_name,
    inputs={"dist_id": dist_id, "value_date": value_date, "fund_balance": fund_balance, "total_distribution": total_distribution},
    outputs={"wire_count": len(pf["wires"]), "total_net_wired": pf["total_net"], "gate_status": check["gate_status"]},
    checks=[
        {"name": "Approval FULLY_APPROVED", "status": "PASS" if check["approval"] else "HARD_STOP", "detail": f"Approval status: {approval_status}"},
        {"name": "Fund balance sufficient", "status": "PASS" if check["balance"] else "HARD_STOP", "detail": f"Balance: ${fund_balance:,.2f} vs Required: ${total_distribution:,.2f}"},
        {"name": "SSI on file per LP", "status": "PASS" if check["ssi"] else "HARD_STOP", "detail": f"{ssi_missing} LPs missing SSI" if ssi_missing else "All SSIs on file"},
        {"name": "Sanctions re-screen", "status": "PASS" if check["sanctions"] else "HARD_STOP", "detail": "Final screening clear" if check["sanctions"] else "Flagged LPs found"},
    ],
    gate_status=check["gate_status"],
    output_path=f"{output_dir}/{dist_id}_dd_payment_verification.html",
    audit_hash=audit_hash
)
```

This report is the **human-readable verification artifact** for this step. It must be generated even when the step ends in HARD_STOP — inspectors need to see what failed and why.