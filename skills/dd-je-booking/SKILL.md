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
