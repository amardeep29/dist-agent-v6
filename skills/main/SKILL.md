---
name: dist-agent-main
description: "Main orchestrator for the Distribution Agent — consumes a completed waterfall handoff and runs the downstream distribution pipeline: validate → bifurcate → book → review → approve → distribute → reconcile → close → archive. Determines the intake trigger, invokes sub-skills in sequence, enforces hard stops, and produces an examination-ready audit trail. This agent NEVER computes or recomputes the waterfall. Use whenever a completed distribution handoff needs processing — this is the entry point for the downstream distribution pipeline. Also use when the user mentions distribution intake, LP bifurcation, per-LP allocation, distribution notices, return of capital, DD-01/02/03/04, or any fund distribution event handed off from the waterfall agent."
---

# Distribution Agent — Main Orchestrator

This is the **entry point** for the downstream distribution pipeline. It receives a completed waterfall handoff, determines the intake trigger, invokes sub-skills in sequence, enforces hard stops, and produces an examination-ready audit trail.

> ## GOLDEN RULE
> **This agent never computes or recomputes the waterfall. It consumes a completed handoff.**
> The waterfall cascade (European/American, class-level bifurcation, clawback, scenario comparison) is owned by a **separate waterfall agent** that pushes a finished, footing handoff into this agent. This agent only validates → bifurcates (splits the already-computed class tiers down to each LP) → books → reviews → approves → distributes → reconciles → closes → archives.

> **Compute and report only — never posts journal entries, never moves money, never sends notices.** Every output is a draft deliverable staged for human review.

> **GP economics policy.** The **calculation / verification output** (calculation report + allocation schedule) and the **LP-facing notices** show the full per-LP bifurcation **including GP catch-up and carried interest (GP portion)**, matching the verification workbook. Every **other** deliverable (EOD reconciliation, workflow/handoff summaries, journal entries, work order, close) shows LP distribution figures only. The bundler's GP-leak scan exempts the calc/allocation/notice deliverables and still HARD-STOPs on GP economics in any other file. The final deliverable is an organized, signed bundle produced by `dd-audit-archive`.

## Architecture

The distribution agent is a **pure consumer of a completed waterfall handoff**. The waterfall lives in a separate agent/region and is out of scope here.

**Distribution pipeline** (`dd-*` skills): Given a completed handoff that already carries the full per-class waterfall bifurcation, validate every LP, split the pushed class tiers down to each LP, draft balanced journal entries, independently re-verify, draft notices and ILPA statements, manage approvals, orchestrate payment, reconcile settlement, close capital accounts, and archive an organized signed bundle.

The shared math library is **`dist_core`** — vendored at the plugin root. All arithmetic is Decimal, pinned, deterministic. Sub-skills never regenerate math — they build typed inputs and call pinned `dist_core` functions. `dist_core.bifurcation` holds the per-LP split (it is **not** a waterfall engine — the cascade has been removed from this agent).

```python
import sys, os
sys.path.insert(0, os.environ.get("DIST_AGENT_ROOT", "."))
import dist_core
from dist_core.bifurcation import per_lp_bifurcation
from dist_core.journal import generate_waterfall_je
```

## The handoff contract

The handoff is the **only way distribution work begins**. A valid handoff carries a header (`fund_id`, `fund_name`, `dist_id`, `deal_ref`, `period`, `value_date`, `gate_status`, `total_distributed`, `total_lp`, `total_gp`), a `class_waterfall` where **every class carries its full bifurcation tiers** (`commitment`, `tier1_roc`, `tier2_pref`, `profit_gross`, `gp_catchup`, `mgmt_fees`, `gp_carry`, `lp_carry`, `lp_take_away`, `gp_take_away`), and a non-empty `lp_register`.

> **A handoff lacking per-class bifurcation is REJECTED at intake.** If any class is missing its tier breakdown, intake returns `REJECT` and the pipeline does not start. This agent does not fill in, infer, or recompute the missing waterfall — it sends the handoff back.

## Workflow decision tree

The pipeline **starts at intake**. There is no waterfall branch — the cascade has already run in the separate waterfall agent. Intake recognizes four triggers, all of which must resolve to a completed handoff (carrying the full per-class bifurcation) before the pipeline proceeds.

```
Intake (Step 1) — four triggers:
    │
    ├─ T1  Waterfall push  (PRIMARY)  → completed handoff JSON, carries full bifurcation
    ├─ T2  Fund-manager email          → distribution instruction → resolve to handoff
    ├─ T3  System / API push           → final LP-number push       → resolve to handoff
    └─ T4  Manual accountant entry      → accountant-keyed handoff
    │
    ├─ Handoff carries per-class bifurcation?
    │     NO  → REJECT (pipeline does not start; sent back to waterfall agent)
    │     YES → proceed
    │
    └─ Distribution pipeline:
        dd-intake          ← Step 1: Validate handoff contract → work order
        dd-validation      ← Step 2: KYC/AML/sanctions/eligibility/tax per LP
                              + reconcile to Investor Allocation (IA) ledger
                              + stage IR-team KYC email (draft, never sent)
        dd-allocation-calc ← Step 3: Per-LP bifurcation — consume pushed tiers,
                              largest-remainder footing (never recompute waterfall)
        dd-je-booking      ← Step 4: Draft journal entries (LP-facing legs foot)
        dd-allocation-diff ← Step 5: 100% GATE (alternate algorithm)
        ──── HARD STOP if diff fails ────
        dd-notice-draft    ← Step 6: Per-LP notices + ILPA; due = notice + 3 business
                              days; portal-upload-ready filenames
        dd-approval        ← Step 7-8: accountant → fund manager
                              actions: Hold / Revise / Reject / Approve
        ──── notices release ONLY on fund-manager Approve (FULLY_APPROVED) ────
        dd-payment         ← Step 9: Wire release (balance check HARD STOP)
        ──── WIRES GO BEFORE NOTICES ────
        dd-reconcile       ← Step 10-11: Settlement matching + EOD;
                              reports % sent / % pending + exception reasons + actions
        dd-close           ← Step 12: Capital accounts + NAV; tie back to IA ledger
        dd-audit-archive   ← Step 13: Build organized signed bundle (TERMINAL)
        ──── HARD STOP on broken chain / hash mismatch / GP leak ────
```

## Four intake triggers

1. **T1 — Waterfall push (PRIMARY):** the separate waterfall agent pushes a completed handoff JSON that carries the full per-class bifurcation. `dd-intake` validates the contract and proceeds. This is the normal path.
2. **T2 — Fund-manager email:** a fund-manager distribution instruction is parsed (reader-only, untrusted; missing fields surfaced for human follow-up) and resolved to the completed handoff.
3. **T3 — System / API push:** a system pushes the final LP number / API payload, resolved to the completed handoff.
4. **T4 — Manual accountant entry:** an accountant keys the completed handoff directly.

In every case the **handoff contract is enforced** — a handoff lacking per-class bifurcation is `REJECT`ed at intake and the pipeline does not start.

## Hard stops and gates

| Gate | Location | Condition | Effect |
|------|----------|-----------|--------|
| Handoff contract | dd-intake | Any class missing its bifurcation tiers | REJECT — pipeline does not start |
| Allocation tie-out | dd-allocation-calc | Reconciliation checks fail | Blocks entire distribution |
| Diff 100% gate | dd-allocation-diff | Any LP cell delta > $1.00 | Blocks notice drafting |
| JE balance | dd-je-booking | Debits ≠ Credits | Blocks JE |
| Sanctions | dd-validation | LP flagged on sanctions list | Excludes LP (HARD) |
| Fund balance | dd-payment | Cash < total distribution | Blocks all wires |
| Approval | dd-payment | Not FULLY_APPROVED (FM Approve) | Blocks all wires; notices held |

## Audit trail

Every sub-skill calls `dd-audit-log` at start and end. The log is hash-chained (SEC 17a-4 alternative). At close, `dd-close` verifies the chain and bundles all artifacts into an examination-ready archive.

## Fund data — standalone

This agent is **completely standalone** from the capital-call agent. Different funds, different LPs, different LP registers. The only shared element is architectural patterns (skill-per-step, hash-chained audit, deterministic Python, Decimal math). There is no shared data model, no shared LP register, no imports from `capcall_core`.

## How to invoke sub-skills

Each sub-skill has a flat `SKILL.md` describing its inputs, steps, and outputs. The main agent reads the relevant sub-skill when it reaches that step. Sub-skills reference `dist_core` for all deterministic math:

```python
# Example: per-LP bifurcation from dd-allocation-calc — consumes the pushed
# class tiers and splits them to each LP with largest-remainder footing.
# This NEVER computes the waterfall; it reads the already-finished tiers.
from dist_core.bifurcation import per_lp_bifurcation, to_d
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

The pipeline is exercised from a pushed handoff fixture:

- **DD-04** (handoff): the separate waterfall agent's push, pinned to LP `$350,011,919.31` / total `$380,752,000.00`. Per-LP bifurcation splits the pushed class tiers down to 200 LPs × 9 columns = 1,800 cells; per-LP column cents foot exactly to each class tier and to the fund total via largest-remainder footing. Shipped as `examples/dd04_handoff.json`.

- **IA ledger**: `examples/opniscience_ia_ledger.json` (per-LP commitment, PSP, prior distributions, NAV) — `dd-validation` reconciles the register against it and `dd-close` ties capital accounts back to it.

## Skill inventory

### Distribution skills
| Skill | Purpose |
|-------|---------|
| `dist-agent:dd-audit-log` | Hash-chained audit trail |
| `dist-agent:dd-intake` | Validate handoff contract (four triggers) → normalized work order; REJECT if any class lacks bifurcation |
| `dist-agent:dd-validation` | KYC/AML/sanctions/eligibility/tax checks + IA-ledger reconciliation + staged IR-team KYC email |
| `dist-agent:dd-allocation-calc` | Per-LP bifurcation — consume pushed class tiers with largest-remainder footing |
| `dist-agent:dd-je-booking` | Draft journal entries (LP-facing legs foot) |
| `dist-agent:dd-allocation-diff` | 100% GATE — alternate algorithm verification |
| `dist-agent:dd-notice-draft` | Per-LP notices + ILPA; due = notice + 3 business days; portal-upload-ready |
| `dist-agent:dd-approval` | accountant → fund manager; actions Hold / Revise / Reject / Approve; notices release only on FM Approve |
| `dist-agent:dd-payment` | Wire file generation (balance check HARD STOP) |
| `dist-agent:dd-reconcile` | Settlement matching + EOD; % sent / % pending + exception reasons + actions |
| `dist-agent:dd-close` | Capital accounts, NAV; ties capital accounts back to the IA ledger |
| `dist-agent:dd-audit-archive` | Terminal step — verify chain, route artifacts into the numbered folder bundle, GP-leak scan, signed manifest + SEC-mapping README |



## HTML Verification Report (MANDATORY)

Every execution of the main orchestrator MUST produce `<output_dir>/<dist_id>_main_verification.html`:

```python
from dist_core.report import generate_step_verification_html

generate_step_verification_html(
    step_name="main-orchestrator",
    dist_id=dist_id,
    fund_name=fund_name,
    inputs={"intake_trigger": intake_trigger, "dist_id": dist_id, "fund_id": fund_id, "handoff_ref": handoff_ref},
    outputs={"steps_completed": steps_completed, "final_gate": final_gate, "artifacts": list(artifact_paths.keys())},
    checks=[
        {"name": "Handoff contract", "status": handoff_status, "detail": f"Trigger: {intake_trigger}"},
        {"name": "All hard-stop gates", "status": final_gate, "detail": f"{steps_completed} steps completed"},
        {"name": "Audit chain integrity", "status": chain_result["valid"] and "PASS" or "FAIL", "detail": f"{chain_result['events']} events logged"},
    ],
    gate_status=final_gate,
    output_path=f"{output_dir}/{dist_id}_main_verification.html",
    audit_hash=audit_hash
)
```

This report is the **human-readable verification artifact** for the complete workflow run. It must be generated even when a step ends in HARD_STOP — inspectors need to see what failed and why.