# Distribution Agent — v4

**Waterfall Engine + Per-LP Distribution Pipeline for PE Fund Operations**

A skill-per-step distribution agent covering waterfall calculations and distribution workflows for private equity fund operations. Built for the Vector platform (Opniscience).

## What's new in v4

- **Cap-call-aligned organized output bundle** — every run is packaged into a numbered, examination-ready folder tree (LP notices, ILPA statements, TULT journal entries, investor calculations, worksheets, audit trail, reconciliation, wire files) with `manifest.json` + `manifest.sig` + an auto-generated SEC-mapping `README.md`, via `dist_core/archive.py` and the `dd-audit-archive` skill.
- **LP-only deliverables** — GP carried interest is computed for tie-outs, JE balancing, and clawback, but is never rendered in any deliverable (`show_gp=False` default across all report generators, plus a hard-stop GP-leakage scan in the bundler).
- **Dedicated orchestrator** — `agents/dist-agent.md` runs the workflow end to end to a signed, organized bundle.
- **End-to-end pipeline + sample fixture** — `dist_core/pipeline.py` plus `examples/` (Opniscience VC Fund I, 200 LPs across 3 classes, DD-04 waterfall):

  ```bash
  python3 examples/make_fixture.py
  python3 -m dist_core.pipeline --fund examples/opniscience_fund.json \
      --lp-register examples/opniscience_lp_register.json \
      --scenario dd04 --dist-id DD-04 --out-root output
  ```

## Architecture

Two connected workflows under one agent:

- **Waterfall** (`wf-*` skills): European/American waterfall with class-level bifurcation, clawback testing, multi-scenario comparison
- **Distribution** (`dd-*` skills): Per-LP allocation, journal entries, notices, approvals, payment, reconciliation, close

All arithmetic uses Python `Decimal` with `ROUND_HALF_UP` and precision 28.

## Structure

```
dist-agent/
├── dist_core/           ← Pinned math library (16 modules)
│   ├── waterfall.py     ← European/American waterfall + per_lp_bifurcation
│   ├── journal.py       ← 2-line ROC + 11-line waterfall JE generation
│   ├── verify.py        ← Alternate-algorithm diff reviewer (100% GATE)
│   ├── audit.py         ← Hash-chained SEC 17a-4 event log
│   ├── intake.py        ← 3-mode work order normalization
│   ├── validation.py    ← KYC/AML/sanctions/floor checks
│   ├── notice.py        ← Per-LP notices + ILPA statements
│   ├── approval.py      ← Fund admin → GP dual sign-off
│   ├── payment.py       ← Wire file + balance HARD STOP
│   ├── reconcile.py     ← Settlement matching + cash JE
│   └── close.py         ← Archive + capital accounts + clawback
├── skills/              ← Skill definitions (SKILL.md per step)
│   ├── dist-agent:main/ ← Main orchestrator (entry point)
│   ├── dist-agent:wf-*/ ← Waterfall skills
│   └── dist-agent:dd-*/ ← Distribution skills (11 steps)
├── tests/               ← Test suite (verified against xlsx)
└── plans/               ← Implementation plans
```

## Workflow

```
Inbound event → wf-engine (if waterfall) → distribution_handoff.json
                                              ↓
dd-intake → dd-validation → dd-allocation-calc → dd-je-booking
→ dd-allocation-diff (100% GATE) → dd-notice-draft → dd-approval
→ dd-payment (HARD STOP) → dd-reconcile → dd-close
```

## Verified Against

- **DD-04**: 200 LPs × 9 columns (1,800 cells), all 6 reconciliation checks pass
- **DD-01**: 200 LP ROC allocations verified against xlsx
- Full pipeline: allocation → diff → JE (balanced) → audit chain valid

## Fund: Opniscience Venture Capital Fund I

- $720M total (Class A: $502M/20% carry, Class B: $160M/15%, Class C: $50M/10%)
- 200 LPs + GP across 3 classes
- DD-01/02/03: ROC distributions ($99M, $17M, $22M)
- DD-04: $380M waterfall distribution

## Safety

- Compute and report only — never posts JEs, never moves money, never sends notices
- Hash-chained audit trail (SEC 17a-4 alternative)
- Every output is DRAFT staged for human review
- Standalone from capital-call agent (no shared data)
