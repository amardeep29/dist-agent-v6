---
name: dd-intake
description: "Receive a distribution handoff from the waterfall engine, manual entry, or the router agent (future), and normalize it into a standard DistributionWorkOrder. Three modes — waterfall_handoff (reads distribution_handoff.json), manual (fund admin enters params), router_handoff (future centralized router). Use as Step 1 of every distribution workflow."
---

# Distribution Intake

Normalize any distribution trigger into a standard work order.

> **This skill receives and normalizes — it never computes or moves money.**

## How to invoke

```python
from dist_core.intake import (
    intake_waterfall_handoff, intake_manual, intake_router_handoff, save_work_order
)
# Waterfall handoff:
wo = intake_waterfall_handoff("./out/distribution_handoff.json")
# Manual ROC:
wo = intake_manual({"distribution_type": "roc_only", "fund_id": "OVC-I", "dist_id": "DD-01",
                     "amount": 99360000, "fund_size": 720000000, "lp_register_path": "lp_reg.json"})
# Router handoff (future):
wo = intake_router_handoff(router_work_order)
# Save:
path = save_work_order(wo, "./out/DD-01")
```

## Three intake modes

1. **waterfall_handoff**: Reads `distribution_handoff.json`, validates required fields (handoff_type, class_waterfall, lp_register), attaches SHA-256 hash
2. **manual**: Fund admin provides distribution_type, fund_id, dist_id, amount, fund_size, lp_register_path, value_date
3. **router_handoff** (future): Centralized router provides structured work order with source, intent, fund_id, dist_id

All modes normalize into the same work order schema with `status: ACCEPTED | REJECT`.

## Output

`<dist_id>_work_order.json`



## HTML Verification Report (MANDATORY)

Every execution MUST also produce `<output_dir>/<dist_id>_dd_intake_verification.html`:

```python
from dist_core.report import generate_step_verification_html

generate_step_verification_html(
    step_name="dd-intake",
    dist_id=dist_id,
    fund_name=fund_name,
    inputs={"mode": mode, "source": source_path or "manual", "distribution_type": wo.get("distribution_type")},
    outputs={"work_order_status": wo["status"], "dist_id": wo["dist_id"], "distribution_type": wo["distribution_type"], "lp_count": wo.get("lp_count", "N/A")},
    checks=[
        {"name": "Schema validation", "status": "PASS" if wo["status"] == "ACCEPTED" else "FAIL", "detail": "All required fields present" if wo["status"] == "ACCEPTED" else "Missing fields"},
        {"name": "Source hash verified", "status": "PASS" if source_hash else "FAIL", "detail": f"SHA-256: {source_hash[:16]}..." if source_hash else "No hash"},
    ],
    gate_status="PASS" if wo["status"] == "ACCEPTED" else "FAIL",
    output_path=f"{output_dir}/{dist_id}_dd_intake_verification.html",
    audit_hash=audit_hash
)
```

This report is the **human-readable verification artifact** for this step. It must be generated even when the step ends in HARD_STOP — inspectors need to see what failed and why.