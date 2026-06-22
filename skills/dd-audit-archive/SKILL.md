---
name: dist-agent-dd-audit-archive
description: "Archive a completed distribution run into an examination-ready, organized bundle — verify the hash chain, route every artifact into numbered folders, scan every deliverable for GP leakage, write a signed manifest + signature + SEC-mapping README, and vendor dist_core for offline replay. HARD STOP on a broken chain, a hash mismatch, or any GP figure leaking into a rendered deliverable. Use as the terminal step of the workflow (Step 13), after dd-close, immediately before human sign-off."
---

# Distribution Audit Archive

Bundle a completed distribution run into a single, examination-ready archive — the deliverable handed to the human reviewer.

> **HARD STOP on chain/hash/GP-leak failure. A bundle is never produced if the chain is broken, a file hash mismatches, or any GP figure leaks into a rendered deliverable.**

This is the final step. It does not compute distributions, draft notices, or post anything — it collects what the prior steps wrote, proves its integrity, and organizes it.

## How to invoke

```python
from dist_core.archive import build_distribution_bundle

manifest = build_distribution_bundle(
    run_dir="./out/DD-04",                 # flat staging dir the pipeline wrote into
    audit_path="./out/DD-04/events.jsonl", # hash-chained audit log
    meta={
        "dist_id": "DD-04",
        "fund_id": "OVC-I",
        "fund_name": "Opniscience Venture Capital Fund I",
        "year": "2026",
    },
    output_root="./Archive",               # Archive/<year>/<dist_id>/ is created under here
)
assert manifest["chain_verified"]
assert manifest["all_hashes_verified"]
assert manifest["gp_redaction_verified"]
```

`build_distribution_bundle(run_dir, audit_path, meta, output_root=None) -> dict`:

1. Log start via `dist_core.audit` if a logger is wired; otherwise skip gracefully.
2. Verify the hash chain (`dist_core.audit.verify_chain`) — **HARD STOP** on failure.
3. Create `Archive/<year>/<dist_id>/` with the 9 numbered folders.
4. Route every file in `run_dir` by the classification map; copy verbatim.
5. SHA-256 each copied file and compare to the audit-recorded hash where available — **HARD STOP** on mismatch.
6. GP-leakage scan over every copied HTML/XLSX/JSON deliverable — **HARD STOP** on a hit.
7. Copy `events.jsonl`; vendor `dist_core/` into `_dist_core/` (record version + SHA-256).
8. Write `manifest.json` (+ retention fields), `manifest.sig` (SHA-256 of `manifest.json`), and `README.md` (SEC mapping).

## Folder taxonomy

The pipeline writes artifacts into a flat staging `run_dir` with predictable names; the bundler routes each one by filename into:

```
Archive/<YYYY>/<DD-ID>/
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

### Classification map (filename in `run_dir` → folder)

| Filename pattern                                            | Bundle folder              |
|------------------------------------------------------------|----------------------------|
| `notice_*.html`                                            | 01_LP_Distribution_Notices |
| `ilpa_*.*`                                                 | 02_ILPA_Statements         |
| `tult_receivable.*`, `tult_settlement.*`                  | 03_TULT_Journal_Entries    |
| `allocation_schedule.*`, `calculation_report.*`           | 04_Investor_Calculations   |
| `waterfall_*.*`, `validation_report.*`, `allocation_diff.*` | 05_Worksheets            |
| `*_verification.html`, `workflow_summary.*`               | 06_Audit_Trail             |
| `eod_*.*`                                                  | 07_Reconciliation_Report   |
| `wire_*.*`                                                 | 08_Payment_Wire_Files      |
| `work_order.*`, `*_close.json`, `capital_accounts.*`, `clawback_ledger.*` | 09_Other_Documents |
| anything unmatched                                        | 09_Other_Documents         |

## Manifest fields

`manifest.json` records, at minimum:

- `dist_id`, `fund_id`, `fund_name`, `year`
- `archive_root` — absolute path to `Archive/<year>/<dist_id>/`
- `files[]` — relative path + SHA-256 for every archived file
- `file_count`
- `chain_verified` — audit hash chain validated end to end
- `all_hashes_verified` — every copied file matches its audit-recorded hash
- `gp_redaction_verified` — GP-leakage scan found nothing
- `dist_core_version`, `dist_core_sha256` — the vendored math lib pinned for replay
- `retention_policy = "7-years-mandatory"`, `retention_until`

`manifest.sig` is the SHA-256 seal over `manifest.json`.

## GP-leakage HARD STOP

Defense in depth on the GP-economics policy: the bundler scans every human-readable deliverable it copies (HTML/XLSX/JSON) for GP labels — "GP Carry", "Carried Interest", "GP Take", "GP Portion", "GP Catch". The **calculation report, allocation schedule, and per-LP notices are exempt** — GP catch-up + carried interest are intentionally shown there (verification-workbook parity). A GP value/label found in **any other** deliverable HARD-STOPs the archive and no bundle is produced. The scan is value-aware: bare field names, zero-valued GP fields, and audit control flags (e.g. `gp_redaction_verified`) never trip it.

## Deliverable

The completed `Archive/<year>/<dist_id>/` folder is the single artifact handed to the human reviewer for sign-off. It is self-contained and offline-replayable: the audit trail, every input and output, and the pinned `dist_core` are all inside it.

## HTML Verification Report (MANDATORY)

Every execution MUST also produce `<output_dir>/<dist_id>_dd_audit_archive_verification.html`:

```python
from dist_core.report import generate_step_verification_html

generate_step_verification_html(
    step_name="dd-audit-archive",
    dist_id=dist_id,
    fund_name=fund_name,
    inputs={"dist_id": dist_id, "fund_id": fund_id, "run_dir": run_dir, "audit_path": audit_path},
    outputs={"archive_root": manifest["archive_root"], "file_count": manifest["file_count"], "dist_core_version": manifest.get("dist_core_version")},
    checks=[
        {"name": "Audit chain verified", "status": "PASS" if manifest["chain_verified"] else "HARD_STOP", "detail": "Hash chain valid" if manifest["chain_verified"] else "Chain BROKEN"},
        {"name": "All file hashes verified", "status": "PASS" if manifest["all_hashes_verified"] else "HARD_STOP", "detail": f"{manifest['file_count']} files content-addressed"},
        {"name": "GP redaction verified", "status": "PASS" if manifest["gp_redaction_verified"] else "HARD_STOP", "detail": "No GP figures in any rendered deliverable" if manifest["gp_redaction_verified"] else "GP LEAK FOUND"},
        {"name": "dist_core vendored for replay", "status": "PASS", "detail": f"version {manifest.get('dist_core_version')} sha256 {str(manifest.get('dist_core_sha256'))[:16]}"},
    ],
    gate_status="PASS" if (manifest["chain_verified"] and manifest["all_hashes_verified"] and manifest["gp_redaction_verified"]) else "HARD_STOP",
    output_path=f"{output_dir}/{dist_id}_dd_audit_archive_verification.html",
    audit_hash=manifest.get("manifest_sig"),
)
```

This report is the **human-readable verification artifact** for the final bundling step. It must be generated even when the step ends in HARD_STOP — inspectors need to see what failed and why.
