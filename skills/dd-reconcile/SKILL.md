---
name: dd-reconcile
description: "Track outbound distribution wires to settlement — match confirmations to payment instructions, flag returns/rejects, generate settlement cash JE (clear payable vs cash), EOD dashboard showing settled/pending/returned/failed. Use as Steps 10-11 after dd-payment."
---

# Distribution Reconcile

Settlement tracking and cash reconciliation.

> **This skill reconciles — it does NOT execute wires or modify bank records.**

## How to invoke

```python
from dist_core.reconcile import match_settlements, generate_settlement_je, eod_dashboard
recon = match_settlements(payment_file, confirmations)
je = generate_settlement_je(recon["matched"], "DD-04")
dashboard = eod_dashboard(recon)
```

## Settlement matching
Match by LP ID + amount (tolerance $0.01). Status: SETTLED, AMOUNT_MISMATCH, RETURNED, FAILED, NO_CONFIRMATION.

## Cash JE (as wires settle)
`Debit 2200 Distribution Payable / Credit 1000 Cash` — clears the payable.

## EOD Dashboard
Due date +1: total wires, settled, pending, returned, failed, settlement rate %.
