---
name: dd-notice-draft
description: "Generate per-LP distribution notices from the allocation schedule. Each LP gets amount breakdown (ROC/pref/carry for waterfall, ROC-only for ROC), withholding, net pay, value date, wire instructions ref. ILPA statements for Side Letter = Yes LPs. Notices are DRAFT — sent AFTER payment (wires before notices). Use as Step 6 after dd-allocation-diff."
---

# Distribution Notice Draft

Generate per-LP distribution notices ready for review.

> **Notices are DRAFT. They go out AFTER payment — wires before notices.**

## How to invoke

```python
from dist_core.notice import draft_all_notices, draft_notice, draft_ilpa_statement
result = draft_all_notices(allocation, "DD-04", fund_name, "2026-06-30", "Q2 2026",
                           side_letter_lps={"LP012", "LP045"}, withholding_rate=None,
                           output_dir="./out/DD-04/notices")
```

## Notice fields
Fund name, LP name, dist ID, period, value date, amount breakdown (ROC/pref/carry or ROC-only), gross distribution, withholding, net pay amount.

## ILPA statements
Side Letter = Yes LPs get: capital account walk, IRR, TVPI, DPI, commitment, called-to-date, distributions-to-date, NAV post-distribution.

## Output
`<dist_id>_notices.json` with `notices[]` and `ilpa_statements[]`.



## HTML Verification Report (MANDATORY)

Every execution MUST also produce `<output_dir>/<dist_id>_dd_notice_draft_verification.html`:

```python
from dist_core.report import generate_step_verification_html

generate_step_verification_html(
    step_name="dd-notice-draft",
    dist_id=dist_id,
    fund_name=fund_name,
    inputs={"dist_id": dist_id, "value_date": value_date, "period": period, "side_letter_lps": len(side_letter_lps)},
    outputs={"notices_generated": len(result["notices"]), "ilpa_statements": len(result.get("ilpa_statements", [])), "total_net_distributed": sum(n["net_pay"] for n in result["notices"])},
    checks=[
        {"name": "All LPs covered", "status": "PASS" if len(result["notices"]) == lp_count else "FAIL", "detail": f"{len(result['notices'])}/{lp_count} LPs have notices"},
        {"name": "ILPA for side-letter LPs", "status": "PASS" if ilpa_count >= len(side_letter_lps) else "FAIL", "detail": f"{ilpa_count}/{len(side_letter_lps)} ILPA statements generated"},
        {"name": "Net amounts reconcile", "status": "PASS" if net_reconciled else "FAIL", "detail": f"Notice total: ${notice_total:,.2f} vs Allocation total: ${alloc_total:,.2f}"},
    ],
    gate_status="PASS" if all_checks_pass else "FAIL",
    output_path=f"{output_dir}/{dist_id}_dd_notice_draft_verification.html",
    audit_hash=audit_hash
)
```

This report is the **human-readable verification artifact** for this step. It must be generated even when the step ends in HARD_STOP — inspectors need to see what failed and why.