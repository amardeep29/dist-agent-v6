---
name: dist-agent-main
description: "Main orchestrator for the Distribution Agent — handles both waterfall events (exit/impairment/recovery) and distribution events (ROC, carry, waterfall proceeds). Determines the correct workflow path, invokes sub-skills in sequence, enforces hard stops, and produces an examination-ready audit trail. Use whenever a distribution or waterfall event needs processing — this is the entry point for the entire distribution pipeline. Also use when the user mentions distribution, waterfall, LP bifurcation, carried interest split, return of capital, DD-01/02/03/04, or any fund distribution event."
---

# Distribution Agent — Main Orchestrator

This is the **entry point** for every distribution and waterfall event. It determines the correct workflow path, invokes sub-skills in sequence, enforces hard stops, and produces an examination-ready audit trail.

> **Compute and report only — never posts journal entries, never moves money, never sends notices.** Every output is a draft deliverable staged for human review.

> **All rendered output shows LP distribution figures only.** GP carried interest, GP catch-up, and GP payable legs are computed wherever correctness requires them (waterfall cascade, bifurcation, JE balancing, clawback, tie-outs) but are redacted from every deliverable — they survive only in memory and the audit chain. The final deliverable is an organized, signed bundle (numbered folder taxonomy) produced by `dd-audit-archive`.

## Architecture

The distribution agent covers two connected workflows under one agent:

**Waterfall workflow** (`wf-*` skills): Given exit/impairment/recovery data + fund parameters, compute the European and American waterfall cascades with class-level bifurcation, clawback testing, and scenario comparison. Produce a `distribution_handoff.json` that feeds the distribution workflow.

**Distribution workflow** (`dd-*` skills): Given a waterfall handoff (or direct ROC parameters), compute per-LP allocations, generate journal entries, produce notices, manage approvals, orchestrate payment, and close.

The shared math library is **`dist_core`** — vendored at the plugin root. All arithmetic is Decimal, pinned, deterministic. Sub-skills never regenerate math — they build typed inputs and call pinned `dist_core` functions.

```python
import sys, os
sys.path.insert(0, os.environ.get("DIST_AGENT_ROOT", "."))
import dist_core
from dist_core.waterfall import per_lp_bifurcation
from dist_core.journal import generate_waterfall_je
```

## Workflow decision tree

```
Inbound event
    │
    ├─ Is this a WATERFALL event (exit/impairment/recovery)?
    │   │
    │   ├─ YES → wf-engine (run waterfall scenarios)
    │   │         → wf-verify (verify calculations)
    │   │         → emit distribution_handoff.json
    │   │         → CONTINUE to distribution workflow below
    │   │
    │   └─ NO → Is this a ROC distribution (DD-01/02/03 style)?
    │       │
    │       ├─ YES → dd-intake (manual or router handoff)
    │       │         → CONTINUE to distribution workflow below
    │       │
    │       └─ NO → Surface to human: unrecognized event type
    │
    └─ Distribution workflow (both paths converge here):
        │
        dd-intake          ← Step 1: Normalize handoff → work order
        dd-validation      ← Step 2: KYC/AML/sanctions per LP
        dd-allocation-calc ← Step 3: Per-LP bifurcation (ROC or waterfall)
        dd-je-booking      ← Step 4: Draft journal entries
        dd-allocation-diff ← Step 5: 100% GATE (alternate algorithm)
        ──── HARD STOP if diff fails ────
        dd-notice-draft    ← Step 6: Draft per-LP notices + ILPA
        dd-approval        ← Step 7-8: Fund admin → GP dual sign-off
        ──── HARD STOP if not FULLY_APPROVED ────
        dd-payment         ← Step 9: Wire release (balance check HARD STOP)
        ──── WIRES GO BEFORE NOTICES ────
        dd-reconcile       ← Step 10-11: Settlement matching + EOD
        dd-close           ← Step 12: Capital accounts + NAV + clawback
        dd-audit-archive   ← Step 13: Build organized signed bundle (TERMINAL)
        ──── HARD STOP on broken chain / hash mismatch / GP leak ────
```

## Three intake modes

1. **Waterfall handoff**: Waterfall engine produces `distribution_handoff.json` → `dd-intake` reads it → proceeds with waterfall bifurcation path
2. **Manual entry**: Fund admin provides ROC parameters (amount, fund_size, LP register) → `dd-intake` normalizes → proceeds with ROC-only path
3. **Router handoff** (future): Centralized router agent parses GP email, classifies intent, routes structured work order → `dd-intake` receives → determines path

## Hard stops and gates

| Gate | Location | Condition | Effect |
|------|----------|-----------|--------|
| Allocation tie-out | dd-allocation-calc | Reconciliation checks fail | Blocks entire distribution |
| Diff 100% gate | dd-allocation-diff | Any LP cell delta > $1.00 | Blocks notice drafting |
| JE balance | dd-je-booking | Debits ≠ Credits | Blocks JE |
| Sanctions | dd-validation | LP flagged on sanctions list | Excludes LP (HARD) |
| Fund balance | dd-payment | Cash < total distribution | Blocks all wires |
| Approval | dd-payment | Not FULLY_APPROVED | Blocks all wires |

## Audit trail

Every sub-skill calls `dd-audit-log` at start and end. The log is hash-chained (SEC 17a-4 alternative). At close, `dd-close` verifies the chain and bundles all artifacts into an examination-ready archive.

## Fund data — standalone

This agent is **completely standalone** from the capital-call agent. Different funds, different LPs, different LP registers. The only shared element is architectural patterns (skill-per-step, hash-chained audit, deterministic Python, Decimal math). There is no shared data model, no shared LP register, no imports from `capcall_core`.

## How to invoke sub-skills

Each sub-skill has a flat `SKILL.md` describing its inputs, steps, and outputs. The main agent reads the relevant sub-skill when it reaches that step. Sub-skills reference `dist_core` for all deterministic math:

```python
# Example: waterfall bifurcation from dd-allocation-calc
from dist_core.waterfall import per_lp_bifurcation, to_d
from dist_core import round_2, TOLERANCE
result = per_lp_bifurcation(class_waterfall, lp_register)
```

```python
# Example: JE generation from dd-je-booking
from dist_core.journal import generate_waterfall_je, generate_roc_je
je = generate_waterfall_je(allocation, "DD-04", "2026-06-30", fund_name)
```

```python
# Example: audit logging
from dist_core.audit import log_start, log_allocate, log_end, verify_chain
log_start(audit_path, fund_id, dist_id, work_order)
```

## Test data (verified)

The engine is tested against two xlsx files from the build pack:

- **DD-04** (waterfall): 200 LPs × 9 columns = 1,800 cells verified within $1.00. All 6 reconciliation checks pass (max variance $0.10). Class subtotals match waterfall input. Fund totals match.

- **DD-01** (ROC): 200 LP allocations verified against xlsx. PSP uses fund_size ($720M including GP) as denominator. Largest-remainder rounding guarantees exact footing.

## Skill inventory

### Waterfall skills
| Skill | Purpose |
|-------|---------|
| `dist-agent:wf-engine` | Run waterfall scenarios (European/American, multi-class, clawback) |
| `dist-agent:wf-verify` | Verify waterfall calculations |

### Distribution skills
| Skill | Purpose |
|-------|---------|
| `dist-agent:dd-audit-log` | Hash-chained audit trail |
| `dist-agent:dd-intake` | Receive handoff → normalized work order |
| `dist-agent:dd-validation` | KYC/AML/sanctions/account-floor checks |
| `dist-agent:dd-allocation-calc` | Per-LP bifurcation (ROC + waterfall paths) |
| `dist-agent:dd-je-booking` | Draft journal entries (2-line ROC or 11-line waterfall) |
| `dist-agent:dd-allocation-diff` | 100% GATE — alternate algorithm verification |
| `dist-agent:dd-notice-draft` | Per-LP notices + ILPA statements |
| `dist-agent:dd-approval` | Fund admin → GP dual sign-off chain |
| `dist-agent:dd-payment` | Wire file generation (balance check HARD STOP) |
| `dist-agent:dd-reconcile` | Settlement matching + EOD dashboard |
| `dist-agent:dd-close` | Capital accounts, NAV, clawback ledger |
| `dist-agent:dd-audit-archive` | Terminal step — verify chain, route artifacts into the numbered folder bundle, GP-leak scan, signed manifest + SEC-mapping README |



## HTML Verification Report (MANDATORY)

Every execution of the main orchestrator MUST produce `<output_dir>/<dist_id>_main_verification.html`:

```python
from dist_core.report import generate_step_verification_html

generate_step_verification_html(
    step_name="main-orchestrator",
    dist_id=dist_id,
    fund_name=fund_name,
    inputs={"event_type": event_type, "dist_id": dist_id, "fund_id": fund_id, "workflow_path": workflow_path, "intake_mode": intake_mode},
    outputs={"steps_completed": steps_completed, "final_gate": final_gate, "artifacts": list(artifact_paths.keys())},
    checks=[
        {"name": "Workflow routing", "status": routing_status, "detail": f"Path: {workflow_path}"},
        {"name": "All hard-stop gates", "status": final_gate, "detail": f"{steps_completed} steps completed"},
        {"name": "Audit chain integrity", "status": chain_result["valid"] and "PASS" or "FAIL", "detail": f"{chain_result['events']} events logged"},
    ],
    gate_status=final_gate,
    output_path=f"{output_dir}/{dist_id}_main_verification.html",
    audit_hash=audit_hash
)
```

This report is the **human-readable verification artifact** for the complete workflow run. It must be generated even when a step ends in HARD_STOP — inspectors need to see what failed and why.