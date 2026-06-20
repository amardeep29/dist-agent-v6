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



## HTML Verification Report (MANDATORY)

Every execution MUST also produce `<output_dir>/<dist_id>_dd_close_verification.html`:

```python
from dist_core.report import generate_step_verification_html

generate_step_verification_html(
    step_name="dd-close",
    dist_id=dist_id,
    fund_name=fund_name,
    inputs={"dist_id": dist_id, "fund_id": fund_id, "artifact_count": len(artifact_paths), "has_clawback": bool(waterfall_clawback)},
    outputs={"bundle_hash": result["bundle_hash"][:24], "artifacts_verified": result["artifacts_verified"], "capital_accounts_updated": result["accounts_updated"], "clawback_impact": result.get("clawback_impact", "N/A")},
    checks=[
        {"name": "Audit chain verified", "status": "PASS" if result["chain_valid"] else "FAIL", "detail": f"Chain: {'valid' if result['chain_valid'] else 'BROKEN'} ({result['chain_events']} events)"},
        {"name": "All artifacts present", "status": "PASS" if result["all_artifacts_present"] else "FAIL", "detail": f"{result['artifacts_verified']}/{len(artifact_paths)} artifacts hashed"},
        {"name": "Capital accounts updated", "status": "PASS" if result["accounts_updated"] else "FAIL", "detail": f"DPI, NAV, cumulative distributions updated for {result.get('lp_count', 'N/A')} LPs"},
        {"name": "Clawback ledger", "status": "PASS", "detail": f"Cumulative GP carry: ${result.get('cum_gp_carry', 0):,.2f}"},
    ],
    gate_status="PASS" if result["chain_valid"] and result["all_artifacts_present"] else "FAIL",
    output_path=f"{output_dir}/{dist_id}_dd_close_verification.html",
    audit_hash=result["bundle_hash"]
)
```

This report is the **human-readable verification artifact** for the final step — the distribution archive. It must be generated even when the step ends in HARD_STOP — inspectors need to see what failed and why.