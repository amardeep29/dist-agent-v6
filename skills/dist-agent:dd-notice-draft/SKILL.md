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
