# Spec — Cap-call-aligned organized output bundle for the Distribution Agent

Date: 2026-06-20
Status: Approved (design gate passed)

## Goal

Make the Distribution Agent produce a single, examination-ready, **organized output
bundle** — numbered subfolders with notices, journal entries, calculations,
worksheets, audit trail, reconciliation, and wire files — exactly the way the
Capital-Call agent does, instead of dumping a flat pile of HTML/XLSX into one folder.
Add a dedicated orchestrator agent and a final bundling step so the workflow runs
end-to-end to a signed bundle.

## Hard requirement: GP redaction

GP economics (carried interest, GP catch-up, GP take-away, GP portion, GP payable
legs) are **computed** wherever needed for correctness — waterfall cascade, per-LP
bifurcation, JE balancing, clawback, tie-outs — but are **never rendered in any
deliverable that lands in the bundle**. Only LP distribution figures are shown.

- Every report generator gets a keyword-only flag `show_gp: bool = False` (default
  False = redacted). When False, omit all GP columns/rows/KPI cards.
- For journal entries: when `show_gp=False`, suppress the GP-specific payable credit
  lines (GP carry payable, GP catch-up payable) **and** their matching debit legs so
  the displayed JE still foots on the LP side (debits = LP-facing credits). The
  internal balanced JE (with GP) remains in memory/audit for tie-out only.
- Defense in depth: the bundler scans every human-readable deliverable it copies for
  GP leakage (labels like "GP Carry", "Carried Interest", "GP Take", "GP Portion",
  "GP Catch") and HARD-STOPs if any is found.

## Output taxonomy (distribution-tailored)

Archive root follows the cap-call convention `Archive/<YYYY>/<DD-ID>/`:

```
Archive/2026/DD-04/
├── README.md                       # auto-generated: folder guide + SEC mapping
├── manifest.json                   # every file + SHA-256, 7-year retention
├── manifest.sig                    # SHA-256 seal over manifest.json
├── events.jsonl                    # hash-chained audit trail (verbatim)
├── 01_LP_Distribution_Notices/     # per-LP distribution notices (HTML)
├── 02_ILPA_Statements/             # ILPA statements for side-letter LPs
├── 03_TULT_Journal_Entries/        # distribution-payable JE + cash settlement JE (LP-side)
├── 04_Investor_Calculations/       # per-LP bifurcation schedule (HTML + XLSX), calc report
├── 05_Worksheets/                  # waterfall worksheet, validation report, diff report
├── 06_Audit_Trail/                 # step-verification HTMLs, workflow summary
├── 07_Reconciliation_Report/       # EOD settlement reconciliation (HTML + XLSX)
├── 08_Payment_Wire_Files/          # draft wire instruction files
├── 09_Other_Documents/             # work order, capital accounts, clawback ledger, close pkg
└── _dist_core/                     # vendored math lib (version + hash) for offline replay
```

## File classification map (pipeline writes / bundler routes)

The pipeline writes each artifact into a flat staging `run_dir` with predictable
names; the bundler routes by filename to the folder above.

| Filename pattern (in run_dir)            | Bundle folder                  |
|------------------------------------------|--------------------------------|
| `notice_*.html`                          | 01_LP_Distribution_Notices     |
| `ilpa_*.*`                               | 02_ILPA_Statements             |
| `tult_receivable.*`, `tult_settlement.*` | 03_TULT_Journal_Entries        |
| `allocation_schedule.*`, `calculation_report.*` | 04_Investor_Calculations |
| `waterfall_*.*`, `validation_report.*`, `allocation_diff.*` | 05_Worksheets |
| `*_verification.html`, `workflow_summary.*` | 06_Audit_Trail              |
| `eod_*.*`                                | 07_Reconciliation_Report       |
| `wire_*.*`                               | 08_Payment_Wire_Files          |
| `work_order.*`, `*_close.json`, `capital_accounts.*`, `clawback_ledger.*` | 09_Other_Documents |
| anything unmatched                       | 09_Other_Documents             |

## Interfaces (pinned)

### `dist_core/archive.py` (new)

```python
def build_distribution_bundle(run_dir, audit_path, meta, output_root=None) -> dict:
    """
    meta = {"dist_id","fund_id","fund_name","year"}
    1. log start (dist_core.audit) if a logger is wired; otherwise skip gracefully
    2. verify hash chain via dist_core.audit.verify_chain(events) -> HARD STOP on fail
    3. create Archive/<year>/<dist_id>/ with the 9 numbered folders
    4. route every file in run_dir by the classification map; copy verbatim
    5. SHA-256 each copied file; compare to audit-recorded hash where available
    6. GP-leakage scan over copied HTML/XLSX/JSON deliverables -> HARD STOP on hit
    7. copy events.jsonl; vendor dist_core/ into _dist_core/ (record version+sha256)
    8. write manifest.json (+ retention_policy=7-years-mandatory, retention_until),
       manifest.sig (sha256 of manifest.json), README.md (SEC mapping)
    Returns manifest dict incl. archive_root, chain_verified, all_hashes_verified,
            gp_redaction_verified, file_count.
    """
```

### Report generators (`dist_core/report.py` + `_report_*.py`)

Add keyword-only `show_gp: bool = False` to: `generate_calculation_report_html`,
`generate_allocation_xlsx`, `generate_workflow_summary_html`,
`generate_tult_receivable_html`, `generate_tult_receivable_xlsx`,
`generate_notice_html`, `generate_eod_report_html`, and any generator that currently
emits a GP figure. Default False = redacted. Existing callers keep working.

### `dist_core/pipeline.py` (new) + `examples/` fixture (integration; built after agents)

End-to-end driver: waterfall (wf-engine) -> handoff -> intake -> validation ->
allocation-calc -> je-booking -> allocation-diff (GATE) -> notice-draft -> approval
-> payment -> reconcile -> close -> archive. Writes artifacts to a staging run_dir
with `show_gp=False`, logs the audit chain, then calls `build_distribution_bundle`.
Fixture: synthesize the Opniscience Venture Capital Fund I (Class A $502M/20%,
B $160M/15%, C $50M/10%, 200 LPs) + DD-04 $380M waterfall, generated by a small
script so it stays compact.

## Docs

- `agents/dist-agent.md` — dedicated orchestrator mirroring `cap-call-agent.md`:
  what it produces (organized signed bundle, LP-only figures), the workflow, the
  guardrails (GP-redaction, diff gate, audit-log-or-halt, draft-not-send).
- `skills/dd-audit-archive/SKILL.md` — the final bundling step calling `archive.py`.
- `skills/main/SKILL.md` — add dd-audit-archive as the terminal step and note GP
  redaction + the organized bundle as the deliverable.

## Non-goals

- No real money movement, no sending, no posting (unchanged safety posture).
- No change to the pinned waterfall/bifurcation math values.
- PDF rendering not required; notices/statements stay HTML like the rest of the agent.
