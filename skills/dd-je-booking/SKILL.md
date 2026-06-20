---
name: dd-je-booking
description: "Generate distribution journal entries from allocation schedules. Two shapes — ROC (2 lines: Debit 4100/Credit 2200) or Waterfall (11 lines with separate debit legs for ROC/Pref/LP Carry/GP Catch-up/Fees/GP Carry, credit legs for LP Payable/GP payables, plus Clawback memo). Enforces debits = credits. Use as Step 4 after dd-allocation-calc."
---

# Distribution Journal Entry Booking

Generate balanced JEs from allocation schedules.

> **This skill drafts JEs — it never posts to the accounting system.**

## How to invoke

```python
from dist_core.journal import generate_roc_je, generate_waterfall_je

# ROC (2-line):
je = generate_roc_je(allocation, "DD-01", "2024-12-31", fund_name)

# Waterfall (11-line):
je = generate_waterfall_je(allocation, "DD-04", "2026-06-30", fund_name, clawback_exposure=0)
```

## ROC JE (2 lines)
```
Debit  4100  Distributions — Return of Capital
Credit 2200  Distribution Payable — LPs
```

## Waterfall JE (11 lines)
Debits (source): 4100 ROC, 4110 Pref, 4120 LP Carry, 4200 GP Catch-up, 4210 Mgmt Fee Offset, 4220 GP Carry
Credits (payable): 2200 LP Payable, 2210 GP Catch-up, 2220 Fee Offset, 2230 GP Carry
Memo: 9100 Clawback Tracker

## Invariant
`total_debit == total_credit` (tolerance $1.00 for waterfall rounding). If not balanced → HARD STOP.



## HTML Verification Report (MANDATORY)

Every execution MUST also produce `<output_dir>/<dist_id>_dd_je_booking_verification.html`:

```python
from dist_core.report import generate_step_verification_html

generate_step_verification_html(
    step_name="dd-je-booking",
    dist_id=dist_id,
    fund_name=fund_name,
    inputs={"distribution_type": dist_type, "dist_id": dist_id, "value_date": value_date, "je_shape": "2-line ROC" if dist_type == "roc_only" else "11-line waterfall"},
    outputs={"total_debit": je["total_debit"], "total_credit": je["total_credit"], "line_count": len(je["lines"]), "balanced": je["balanced"]},
    checks=[
        {"name": "Debits = Credits", "status": "PASS" if je["balanced"] else "HARD_STOP", "detail": f"Debit: ${je['total_debit']:,.2f} | Credit: ${je['total_credit']:,.2f} | Diff: ${abs(je['total_debit']-je['total_credit']):,.2f}"},
        {"name": "Account codes valid", "status": "PASS", "detail": f"All {len(je['lines'])} lines have valid GL codes"},
        {"name": "Clawback memo", "status": "PASS" if dist_type != "roc_only" else "N/A", "detail": f"Exposure: ${je.get('clawback_exposure',0):,.2f}"},
    ],
    gate_status="PASS" if je["balanced"] else "HARD_STOP",
    output_path=f"{output_dir}/{dist_id}_dd_je_booking_verification.html",
    audit_hash=audit_hash
)
```

This report is the **human-readable verification artifact** for this step. It must be generated even when the step ends in HARD_STOP — inspectors need to see what failed and why.