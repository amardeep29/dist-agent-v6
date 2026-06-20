---
name: wf-engine
description: "Run European and American waterfall scenarios with class-level bifurcation, clawback testing, and multi-scenario comparison. Given fund data (deals, classes, fees, carry rates), compute the 5-tier cascade per class and produce class-level output plus a distribution_handoff.json for the distribution pipeline. Use when the user mentions waterfall, carried interest, exit proceeds, impairment, recovery, deal-level returns, GP/LP split, loss recoupment, or any fund distribution event that requires waterfall calculation."
---

# Waterfall Engine

Run waterfall distribution scenarios and produce the class-level output that feeds LP bifurcation.

> **Compute and report only — never posts, never moves money.** The engine produces JSON + HTML reports that humans review before any distribution proceeds.

## What this skill does

Given fund data (deals with cost/proceeds/dates, classes with carry rates/hurdles, management fees), compute:

1. **European waterfall** (whole-fund, booked): 5-tier cascade per class — ROC → Preferred Return → Profit Split → GP Catch-up → Management Fee Offset
2. **American waterfall** (deal-by-deal, comparison): per-deal carry for scenario comparison
3. **Clawback test**: does cumulative GP carry exceed the whole-fund entitlement?
4. **Distribution handoff**: structured JSON for the distribution pipeline

## How to invoke

The pinned math lives in `dist_core.waterfall` and `dist_core.runner`:

```python
import sys, os
sys.path.insert(0, os.environ.get("DIST_AGENT_ROOT", "."))
from dist_core.waterfall import (
    european_waterfall_single_class, european_waterfall_class_level,
    american_waterfall_deal, clawback_test, per_lp_bifurcation,
    to_d, round_2, to_json
)
from dist_core.runner import run_scenario, run_all_scenarios, emit_distribution_handoff
```

## Step 1: Load fund data

Fund data JSON schema (see `dist_core/waterfall.py` for full spec):
```json
{
  "fund_id": "OVC-I",
  "fund_name": "Opniscience Venture Capital Fund I",
  "fund_size": 720000000,
  "classes": {
    "A": {"invested_capital": 502110000, "carry_rate": 0.20, "hurdle_rate": 0.08, "mgmt_fee_rate": 0.02},
    "B": {"invested_capital": 160440000, "carry_rate": 0.15, "hurdle_rate": 0.08, "mgmt_fee_rate": 0.02},
    "C": {"invested_capital": 50250000, "carry_rate": 0.10, "hurdle_rate": 0.08, "mgmt_fee_rate": 0.02}
  },
  "deals": [
    {"deal_id": "D1", "name": "Deal Alpha", "cost": 100000000, "proceeds": 180000000, "exit_date": "2026-03-31"}
  ],
  "scenarios": { "sc1": {"label": "Normal", "deals": {...}}, "sc2": {...} }
}
```

## Step 2: Run scenarios

```python
result = run_scenario(fund_data, "sc1", output_dir="./out/OVC-I/sc1")
```

This produces:
- `scenario_result.json` — full waterfall output
- `waterfall_report.html` — formatted HTML report

## Step 3: Emit distribution handoff

When an LP register is available, produce the handoff for the distribution pipeline:

```python
from dist_core.runner import emit_distribution_handoff
handoff_path = emit_distribution_handoff(result, lp_register, output_dir)
```

The handoff maps waterfall engine keys to bifurcation input schema:
```json
{
  "handoff_type": "waterfall_to_distribution",
  "fund_id": "OVC-I",
  "class_waterfall": {
    "A": { "commitment": ..., "tier1_roc": ..., "tier2_pref": ..., "lp_take_away": ..., "gp_take_away": ... }
  },
  "lp_register": [...],
  "clawback": { "verdict": "PASS", "clawback_owed": 0 }
}
```

## Step 4: Log to audit

```python
from dist_core.audit import log_start, log_end
log_start(audit_path, fund_id, dist_id, {"type": "waterfall", "scenario": "sc1"})
# ... run waterfall ...
log_end(audit_path, fund_id, dist_id, "COMPLETE", gate_status)
```

## Output

`./out/<fund_id>/<scenario>/scenario_result.json` + `waterfall_report.html` + `distribution_handoff.json`

## Exception handling

If any class has negative proceeds (impairment), the loss-recoupment gate fires and the clawback test is mandatory. If clawback_owed > 0, this is a SOFT exception — surface to human, do not auto-deduct.



## HTML Verification Report (MANDATORY)

In addition to `waterfall_report.html`, every execution MUST also produce `<output_dir>/<dist_id>_wf_engine_verification.html`:

```python
from dist_core.report import generate_step_verification_html

generate_step_verification_html(
    step_name="wf-engine",
    dist_id=dist_id,
    fund_name=fund_name,
    inputs={"scenario": scenario_name, "event_type": event_type, "num_classes": len(fund_data["classes"]), "num_deals": len(fund_data["deals"])},
    outputs={"total_distributed": result.get("total_distributed"), "total_lp": result.get("total_lp"), "total_gp": result.get("total_gp"), "gate_status": gate_status, "tie_out": result.get("tie_out")},
    checks=[
        {"name": "Tie-out (LP+GP=Total)", "status": "PASS" if abs(float(result.get("tie_out",0))) < 1 else "FAIL", "detail": f"Variance: ${abs(float(result.get('tie_out',0))):,.2f}"},
        {"name": "Class totals match", "status": class_check_status, "detail": class_check_detail},
        {"name": "Handoff emitted", "status": "PASS" if handoff_path else "FAIL", "detail": handoff_path or "Not generated"},
    ],
    gate_status=gate_status,
    output_path=f"{output_dir}/{dist_id}_wf_engine_verification.html",
    audit_hash=audit_hash
)
```

This report is the **human-readable verification artifact** for this step. It must be generated even when the step ends in HARD_STOP — inspectors need to see what failed and why.