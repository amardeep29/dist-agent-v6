---
name: dd-close
description: "Finalize and archive a completed distribution — collect all artifacts into a hash-verified bundle. Update capital accounts (cumulative distributions, DPI, recallable), reduce NAV, update clawback ledger with GP carry impact. Use as Step 12 (final step)."
---

# Distribution Close

Finalize, archive, and update capital accounts.

> **All updates are DRAFT reports for accountant review — never auto-posted.**

## How to invoke

```python
from dist_core.close import close_distribution, build_archive_manifest, update_capital_accounts, update_clawback_ledger
result = close_distribution(
    "DD-04", "OVC-I", allocation,
    artifact_paths={"allocation": alloc_path, "je": je_path, "notices": notice_path,
                    "diff_report": diff_path, "audit": audit_path},
    existing_accounts=current_cap_accounts,
    waterfall_clawback=current_clawback_ledger,
    output_dir="./out/DD-04/close"
)
```

## Archive
SHA-256 hash per artifact. Verify audit chain integrity. Missing files flagged.

## Capital accounts (per LP)
Cumulative distributions, DPI (cumulative/called), NAV post-distribution, recallable (ROC adds to recallable).

## Clawback ledger
Track cumulative GP carry paid. If future losses → clawback test from wf-engine determines exposure.
