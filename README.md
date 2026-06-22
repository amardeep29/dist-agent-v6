# Distribution Agent — v6

**Handoff-First Per-LP Distribution Pipeline for PE Fund Operations**

A skill-per-step distribution agent that **consumes a completed waterfall handoff** and runs the downstream distribution workflow for private equity fund operations. Built for the Vector platform (Opniscience).

> **The waterfall engine has been REMOVED from this agent.** The cascade (European/American, class-level bifurcation, clawback, scenario comparison) is now owned by a **separate waterfall agent/region**. This agent never computes or recomputes the waterfall — it starts from a pushed handoff and only validates → bifurcates → books → reviews → approves → distributes → reconciles → closes → archives.

## What's new in v4

- **Handoff-first architecture** — the waterfall engine and `wf-*` skills are removed. The run begins from a pushed handoff (`examples/dd04_handoff.json`) that already carries the full per-class bifurcation. A handoff lacking per-class bifurcation is **REJECTED at intake**. Intake recognizes four triggers: T1 waterfall push (primary), T2 fund-manager email, T3 system/API final-LP-number push, T4 manual accountant entry.
- **IA-ledger reconciliation** — `dd-validation` reconciles the register to the Investor Allocation ledger (`examples/opniscience_ia_ledger.json`) and stages an IR-team KYC email; `dd-close` ties capital accounts back to the same ledger.
- **Cap-call-aligned organized output bundle** — every run is packaged into a numbered, examination-ready folder tree (LP notices, ILPA statements, TULT journal entries, investor calculations, worksheets, audit trail, reconciliation, wire files) with `manifest.json` + `manifest.sig` + an auto-generated SEC-mapping `README.md`, via `dist_core/archive.py` and the `dd-audit-archive` skill.
- **GP economics policy** — the calculation/verification output (calculation report + allocation schedule) and the LP-facing notices show the full per-LP bifurcation **including GP catch-up and carried interest (GP portion)**, matching the verification workbook. Every other deliverable (EOD, summaries, JE, work order, close) shows LP figures only. The bundler's GP-leak scan exempts the calc/allocation/notice deliverables and HARD-STOPs on GP in any other file.
- **Dedicated orchestrator** — `agents/dist-agent.md` runs the pipeline end to end to a signed, organized bundle.
- **End-to-end handoff-first pipeline + sample fixtures** — `dist_core/pipeline.py` plus `examples/` (Opniscience VC Fund I, 200 LPs across 3 classes, DD-04 handoff pinned to LP $350,011,919.31 / total $380,752,000.00):

  ```bash
  python3 -m dist_core.pipeline --handoff examples/dd04_handoff.json \
      --ia-ledger examples/opniscience_ia_ledger.json --out-root output
  ```

## Architecture

A single downstream pipeline under one agent — the waterfall is external:

- **Distribution** (`dd-*` skills): Handoff intake (four triggers), per-LP bifurcation of the pushed class tiers, journal entries, notices, approvals, payment, reconciliation, close, archive
- The waterfall cascade is **out of scope** — it runs in a separate waterfall agent that pushes the completed handoff into this agent.

All arithmetic uses Python `Decimal` with `ROUND_HALF_UP` and precision 28.

## Structure

```
dist-agent/
├── dist_core/           ← Pinned math library
│   ├── bifurcation.py   ← Per-LP bifurcation + shared math (NOT a waterfall engine)
│   ├── handoff.py       ← Handoff-contract validator (rejects missing bifurcation)
│   ├── triggers.py      ← Email (T2) / system (T3) intake → work order
│   ├── intake.py        ← Handoff-contract intake (four triggers)
│   ├── validation.py    ← KYC/AML/sanctions/eligibility/tax + IA-ledger recon
│   ├── ir_email.py      ← Staged IR/FM email drafts (never sent)
│   ├── businessdays.py  ← +3-business-day due-date helper
│   ├── journal.py       ← JE generation (LP-facing legs foot)
│   ├── verify.py        ← Alternate-algorithm diff reviewer (100% GATE)
│   ├── audit.py         ← Hash-chained SEC 17a-4 event log
│   ├── notice.py        ← Per-LP notices + ILPA (portal-upload-ready, due+3bd)
│   ├── approval.py      ← accountant → fund manager (Hold/Revise/Reject/Approve)
│   ├── payment.py       ← Wire file + balance HARD STOP
│   ├── reconcile.py     ← Settlement matching + %sent/%pending + exceptions
│   ├── close.py         ← Capital accounts + NAV + IA-ledger tie-back
│   └── archive.py       ← Organized signed bundle + GP-leak scan
├── skills/              ← Skill definitions (SKILL.md per step)
│   ├── dist-agent:main/ ← Main orchestrator (entry point)
│   └── dist-agent:dd-*/ ← Distribution skills
├── examples/            ← dd04_handoff.json, opniscience_ia_ledger.json, register
├── tests/               ← Test suite
└── docs/                ← Implementation plans
```

## Workflow

The pipeline starts at intake from a pushed handoff. The waterfall is external.

```
Waterfall agent (separate) ──push──> examples/dd04_handoff.json
                                              ↓
dd-intake (T1 push / T2 email / T3 system / T4 manual; REJECT if no bifurcation)
→ dd-validation (+ IA-ledger recon, + staged IR email)
→ dd-allocation-calc (split pushed tiers, largest-remainder footing)
→ dd-je-booking → dd-allocation-diff (100% GATE)
→ dd-notice-draft (due = notice + 3 business days)
→ dd-approval (Hold/Revise/Reject/Approve; release only on FM Approve)
→ dd-payment (HARD STOP) → dd-reconcile (%sent/%pending + exceptions)
→ dd-close (IA-ledger tie-back) → dd-audit-archive (TERMINAL)
```

## Verified Against

- **DD-04 handoff**: per-LP bifurcation splits the pushed class tiers to 200 LPs × 9 columns (1,800 cells); cents foot exactly — Σ LP take-away = $350,011,919.31, total = $380,752,000.00
- IA-ledger reconciliation (validation + close) passes against `examples/opniscience_ia_ledger.json`
- Full pipeline: intake → validation → bifurcation → diff → JE (balanced) → audit chain valid → GP-leak scan clean

## Fund: Opniscience Venture Capital Fund I

- $720M total (Class A: $502M/20% carry, Class B: $160M/15%, Class C: $50M/10%)
- 200 LPs + GP across 3 classes
- DD-04: $380,752,000.00 distribution (handoff: LP $350,011,919.31 / GP $30,740,080.69)

## Safety

- Compute and report only — never posts JEs, never moves money, never sends notices
- Hash-chained audit trail (SEC 17a-4 alternative)
- Every output is DRAFT staged for human review
- Standalone from capital-call agent (no shared data)
