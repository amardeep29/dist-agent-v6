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



## HTML Verification Report (MANDATORY)

Every execution MUST also produce `<output_dir>/<dist_id>_dd_reconcile_verification.html`:

```python
from dist_core.report import generate_step_verification_html

generate_step_verification_html(
    step_name="dd-reconcile",
    dist_id=dist_id,
    fund_name=fund_name,
    inputs={"wire_count": len(payment_file["wires"]), "confirmations_received": len(confirmations)},
    outputs={"settled": recon["settled"], "pending": recon["pending"], "returned": recon["returned"], "failed": recon["failed"], "settlement_rate": f"{recon['settlement_rate']:.1f}%"},
    checks=[
        {"name": "All wires tracked", "status": "PASS" if recon["unmatched"] == 0 else "FAIL", "detail": f"{recon['unmatched']} unmatched wires" if recon["unmatched"] else "All wires accounted for"},
        {"name": "Amount match", "status": "PASS" if recon["amount_mismatches"] == 0 else "FAIL", "detail": f"{recon['amount_mismatches']} mismatches" if recon["amount_mismatches"] else "All amounts match"},
        {"name": "Settlement JE balanced", "status": "PASS" if je["balanced"] else "FAIL", "detail": f"Debit: ${je['total_debit']:,.2f} = Credit: ${je['total_credit']:,.2f}"},
    ],
    gate_status="PASS" if recon["failed"] == 0 and recon["amount_mismatches"] == 0 else "FAIL",
    output_path=f"{output_dir}/{dist_id}_dd_reconcile_verification.html",
    audit_hash=audit_hash
)
```

This report is the **human-readable verification artifact** for this step. It must be generated even when the step ends in HARD_STOP — inspectors need to see what failed and why.