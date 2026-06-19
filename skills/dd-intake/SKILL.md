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
