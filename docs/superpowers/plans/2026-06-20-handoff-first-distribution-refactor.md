# Handoff-First Distribution Agent — Implementation Plan

> **For agentic workers:** Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax. This plan is optimized for subagents that CAN read the repo, so mechanical edits are specified by file+change rather than re-pasting whole modules; interface-defining and algorithmic code is given literally.

**Goal:** Make the Distribution Agent a pure consumer of a completed waterfall handoff — it validates → bifurcates → books → reviews → approves → distributes → reconciles → closes, and never computes the waterfall.

**Architecture:** Remove the waterfall engine/skills from this plugin. The run starts from a pushed handoff (or email / system / manual). Per-LP lines are derived as `component = class_tier × (lp_commitment ÷ class_commitment)` with largest-remainder footing. Every deliverable is LP-only; GP is computed for tie-outs but never shown. Output is the existing organized, signed bundle.

**Tech stack:** Python 3.10, Decimal math (`dist_core`), openpyxl, HTML reports. Repo: `dist-agent-v4`.

---

## Decisions & assumptions (confirm at review)

- **Repo:** `~/Projects/dist-agent-v4` (connected). Commits land here; push to `origin/main`.
- **Waterfall removal keeps shared math:** `per_lp_bifurcation`, `clawback_test`, `verify_tie_out`, `to_d`, `round_2` are NOT the waterfall — they stay. The *cascade* functions (`european_*`, `american_*`) + `wf-engine`/`wf-verify` skills + `runner.py` + `waterfall_audit.py`/`waterfall_verify.py` are deleted. `dist_core/waterfall.py` is renamed `dist_core/bifurcation.py`.
- **Triggers without live mail MCP:** T2 (email) and T3 (system push) are implemented as file/JSON intake modes plus *staged draft* emails (never sent), matching the cap-call draft-not-send posture.
- **DD-04 demo handoff:** since the waterfall is external, the repo ships `examples/dd04_handoff.json` representing the waterfall agent's push, pinned to LP `$350,011,919.31` / total `$380,752,000.00`. Class A tiers are yours; Class B/C are synthesized to foot exactly (see Task 5). Swappable.
- **IA ledger:** added as `examples/opniscience_ia_ledger.json` (commitments, PSP, prior distributions, NAV) so dd-validation and dd-close can reconcile against it.

## File structure map

**Remove:** `skills/wf-engine/`, `skills/wf-verify/`, `dist_core/runner.py`, `dist_core/waterfall_audit.py`, `dist_core/waterfall_verify.py`, cascade fns in `waterfall.py`.
**Rename:** `dist_core/waterfall.py` → `dist_core/bifurcation.py` (keep shared helpers + `per_lp_bifurcation`).
**Edit:** `skills/main/SKILL.md`, `dist_core/intake.py`, `dist_core/validation.py`, `dist_core/bifurcation.py` (footing), `dist_core/notice.py`, `dist_core/approval.py`, `dist_core/reconcile.py`, `dist_core/close.py`, `dist_core/archive.py`, `dist_core/pipeline.py`, `agents/dist-agent.md`, `README.md`, `skills/dd-*` SKILL.md bodies as touched.
**Add:** `examples/dd04_handoff.json`, `examples/make_handoff.py`, `examples/opniscience_ia_ledger.json`, `dist_core/triggers.py` (email/system parse → work order), `dist_core/ir_email.py` (staged IR/FM email drafts), `dist_core/businessdays.py` (due-date helper).

---

## Wave 0 — Remove the waterfall from this agent

### Task 1: Delete waterfall skills + scenario modules
**Files:** delete `skills/wf-engine/`, `skills/wf-verify/`, `dist_core/runner.py`, `dist_core/waterfall_audit.py`, `dist_core/waterfall_verify.py`.

- [ ] Step 1: `git rm -r skills/wf-engine skills/wf-verify dist_core/runner.py dist_core/waterfall_audit.py dist_core/waterfall_verify.py`
- [ ] Step 2: `grep -rn "wf-engine\|wf-verify\|waterfall_audit\|waterfall_verify\|runner" dist_core skills agents README.md` — note every reference for Task 2/Task 16.
- [ ] Step 3: Commit `chore: remove waterfall engine/skills from distribution agent`.

### Task 2: Slim + rename waterfall.py → bifurcation.py
**Files:** `dist_core/waterfall.py` → `dist_core/bifurcation.py`; update importers (`pipeline.py`, `close.py`, `verify.py`, `dist_core/__init__.py`, any `_report_*`).

- [ ] Step 1: `git mv dist_core/waterfall.py dist_core/bifurcation.py`.
- [ ] Step 2: In `bifurcation.py` delete `european_waterfall_single_class`, `european_waterfall_class_level`, `american_waterfall_deal`, `american_clawback_test`. KEEP `to_d`, `round_2`, `per_lp_bifurcation`, `clawback_test`, `verify_tie_out`, `DecimalEncoder`, `to_json`, constants. Update the module docstring to "Per-LP bifurcation + shared distribution math. This agent never computes the waterfall."
- [ ] Step 3: `grep -rln "from dist_core.waterfall\|dist_core\.waterfall\|import waterfall" dist_core` then update each to `bifurcation`.
- [ ] Step 4: `python3 -c "import dist_core.bifurcation"` and `python3 -m py_compile dist_core/*.py` → expect clean.
- [ ] Step 5: Commit `refactor: bifurcation.py holds per-LP math; cascade removed`.

---

## Wave 1 — Handoff contract + triggers (the core fix)

### Task 3: Handoff schema validator
**Files:** Create `dist_core/handoff.py`; Test `tests/test_handoff.py`.

- [ ] Step 1: Write `validate_handoff(data) -> {"ok": bool, "errors": [..]}` enforcing the §3 contract: header (`fund_id, fund_name, dist_id, deal_ref, period, value_date, gate_status, total_distributed, total_lp, total_gp`), `class_waterfall` with EACH class carrying all tier keys (`commitment, tier1_roc, tier2_pref, profit_gross, gp_catchup, mgmt_fees, gp_carry, lp_carry, lp_take_away, gp_take_away`), and `lp_register` non-empty with `lp_id,name,class,commitment,side_letter`. Reject (ok=False) if any class lacks the bifurcation tiers.
- [ ] Step 2: Add `foots(data, tol=0.01)`: Σ class.lp_take_away == total_lp and Σ class.gp_take_away == total_gp and total_lp+total_gp == total_distributed.
- [ ] Step 3: Test: a full DD-04-shaped dict passes; one with a class missing `gp_carry` fails with a clear error; a register-less dict fails.
- [ ] Step 4: `pytest tests/test_handoff.py -v` → PASS. Commit.

### Task 4: Edit intake to the handoff contract + 4 triggers
**Files:** `dist_core/intake.py`; Create `dist_core/triggers.py`; Test `tests/test_intake.py`.

- [ ] Step 1: In `intake_waterfall_handoff`, call `handoff.validate_handoff` first; on `ok=False` return `{"status":"REJECT","reason":...}`. Read `dist_id` from `data["dist_id"]` (not `scenario`). Carry the full `class_waterfall` and `value_date` into the work order.
- [ ] Step 2: `triggers.py`: `from_email(path_or_text)` parses a fund-manager distribution instruction (fund, dist_id, amount/handoff ref) → normalized work-order stub flagged `intake_mode="email"`, surfacing missing fields for human follow-up (mirror cap-call cc-email-parse; reader-only, untrusted). `from_system(json_path)` for T3 (final LP number / API push) → `intake_mode="system"`.
- [ ] Step 3: Make `intake_router_handoff` real: accept a router work order that itself embeds or references a validated handoff.
- [ ] Step 4: Tests: handoff missing per-class tiers → REJECT; valid handoff → ACCEPTED with `dist_id="DD-04"`; email stub surfaces missing fields. `pytest` PASS. Commit.

### Task 5: DD-04 handoff + IA-ledger + register fixtures
**Files:** Create `examples/make_handoff.py`, `examples/dd04_handoff.json`, `examples/opniscience_ia_ledger.json`; regenerate `examples/opniscience_lp_register.json`.

- [ ] Step 1: `make_handoff.py` writes `dd04_handoff.json` with these PINNED, footing numbers:
  - Header: `total_distributed 380752000.00, total_lp 350011919.31, total_gp 30740080.69, gate_status "OPEN", value_date "2026-06-24", dist_id "DD-04", deal_ref "Q2-2026 realization"`.
  - Class A (commitment 502110000): `tier1_roc 146616120, tier2_pref 55170613, profit_gross 66422283.16, gp_catchup -11034122.60, mgmt_fees -2199241.80, gp_carry -10637783.75, lp_carry 42551135.01, lp_take_away 244337868.01, gp_take_away 23871148.15`.
  - Class B (commitment 160000000): `roc 48000000, pref 18000000, profit_gross 19200000, gp_catchup -2000000, mgmt_fees -1200000, gp_carry -2000000, lp_carry 14000000, lp_take_away 80000000.00, gp_take_away 5200000.00`.
  - Class C (commitment 50000000): `roc 18000000, pref 5000000, profit_gross 4342983.84, gp_catchup -600000, mgmt_fees -400000, gp_carry -668932.54, lp_carry 2674051.30, lp_take_away 25674051.30, gp_take_away 1668932.54`.
  - (Checks: Σ lp_take_away = 244337868.01+80000000+25674051.30 = 350011919.31 ✓; Σ gp_take_away = 23871148.15+5200000+1668932.54 = 30740080.69 ✓.)
- [ ] Step 2: Regenerate the 200-LP register so per-class commitment sums equal 502110000 / 160000000 / 50000000 (largest-remainder split, 10 side-letter LPs).
- [ ] Step 3: `opniscience_ia_ledger.json`: per-LP `commitment, psp, prior_contributions, cumulative_distributions, nav` consistent with the register.
- [ ] Step 4: Assert `handoff.foots()` True on the written file. Commit.

---

## Wave 2 — Footing, validation, allocation

### Task 6: Largest-remainder footing on the waterfall bifurcation path
**Files:** `dist_core/bifurcation.py` (`per_lp_bifurcation` waterfall branch); Test `tests/test_footing.py`.

- [ ] Step 1: In the waterfall branch, after computing each LP's raw per-tier amounts (`class_tier × lp_commitment/class_commitment`), round each column and apply largest-remainder PER CLASS PER COLUMN so the per-LP column cents sum EXACTLY to that class tier, and class sums to the fund tier. Reuse the ROC-path residual pattern already in the file (lines ~331-343).
- [ ] Step 2: Test on `dd04_handoff.json`: Σ per-LP `total_lp_take_away` == 350011919.31 to the cent; Σ per class == each class `lp_take_away`. `pytest` PASS.
- [ ] Step 3: Add an internal (non-rendered) `gp_portion_ref` per LP = catchup+fees+carry share. Commit.

### Task 7: dd-validation — IA-ledger reconciliation + IR email
**Files:** `dist_core/validation.py`; Create `dist_core/ir_email.py`; Test `tests/test_validation_recon.py`.

- [ ] Step 1: Add `reconcile_to_ia_ledger(lp_register, ia_ledger) -> {checks:[...], status}` verifying each LP's commitment / PSP / prior_distributions match the ledger; mismatch → SOFT_STOP line.
- [ ] Step 2: `ir_email.py`: `draft_ir_kyc_email(dist_id, fund_name, lp_results, out_path)` → a STAGED draft (HTML/eml, never sent) sharing KYC/validation status with the IR team.
- [ ] Step 3: Wire both into the validation step output. Keep existing KYC/AML/sanctions/eligibility/tax checks.
- [ ] Step 4: Tests: a register matching the ledger → recon PASS; a tampered commitment → SOFT_STOP; IR email file is created. `pytest` PASS. Commit.

---

## Wave 3 — Notices, approval, reconcile, close

### Task 8: Business-day due date + portal-ready notices
**Files:** Create `dist_core/businessdays.py`; `dist_core/notice.py`, `dist_core/_report_notice_eod.py`; Test `tests/test_businessdays.py`.

- [ ] Step 1: `businessdays.py`: `add_business_days(date, n)` skipping Sat/Sun. (Holidays out of scope.)
- [ ] Step 2: In notice drafting, set `due_date = add_business_days(notice_date, 3)`. Render it on the notice.
- [ ] Step 3: Notices write to a `notices/` subfolder with stable filenames (portal-upload-ready); keep LP-only + ILPA for side-letter LPs.
- [ ] Step 4: Test: notice on 2026-06-24 (Wed) → due 2026-06-29 (Mon). `pytest` PASS. Commit.

### Task 9: Approval action set rename
**Files:** `dist_core/approval.py`; `skills/dd-approval/SKILL.md`; Test `tests/test_approval.py`.

- [ ] Step 1: Change `VALID_ACTIONS["fund_admin"]` to `["hold","revise","reject","approve"]`; map old `forward`→`revise` (status `REVISE_REQUESTED`). Keep two stages (accountant → fund manager); notices release only on `FULLY_APPROVED`.
- [ ] Step 2: Update SKILL.md action vocabulary to Hold / Revise / Reject / Approve.
- [ ] Step 3: Test: `revise` sets `REVISE_REQUESTED`; full chain still reaches `FULLY_APPROVED`. `pytest` PASS. Commit.

### Task 10: Reconcile exceptions + %sent/pending
**Files:** `dist_core/reconcile.py`, `dist_core/_report_notice_eod.py` (EOD report); Test `tests/test_reconcile.py`.

- [ ] Step 1: In `match_settlements`/`eod_dashboard`, add per-item `exception_reason` (bank issue / investor change / deal change / none) and `action_taken`, plus summary `pct_sent` and `pct_pending` measured to the due date.
- [ ] Step 2: Render these in the EOD reconciliation report.
- [ ] Step 3: Test: a returned wire shows reason+action; summary percentages correct. `pytest` PASS. Commit.

### Task 11: Close — IA-ledger tie-back
**Files:** `dist_core/close.py`; Test `tests/test_close_ledger.py`.

- [ ] Step 1: Add `tie_back_to_ia_ledger(close_pkg, ia_ledger)` updating/validating cumulative distributions, DPI, and NAV reduction against the ledger; emit a recon block (PASS/variance).
- [ ] Step 2: Test on the fixture: post-distribution cumulative distributions = prior + this; NAV reduced by LP take-away; recon PASS. `pytest` PASS. Commit.

---

## Wave 4 — Archive hardening

### Task 12: Scratch outside run dir + value-aware GP scan
**Files:** `dist_core/archive.py`, `dist_core/pipeline.py`; Test `tests/test_archive_guard.py`.

- [ ] Step 1: Pipeline writes intermediates (primary allocation w/ GP, raw handoff copy) to a `scratch/` dir that is a SIBLING of `run/`, never inside it — so the archive can't pick them up even if cleanup is skipped.
- [ ] Step 2: Make the GP-leak scan value-aware: only HARD-STOP on a GP **dollar value/label in a rendered deliverable**; do not stop on field NAMES, zero-valued fields, or internal-only audit control flags (e.g. `gp_redaction_verified`, `clawback_verdict`). Keep scanning 01-09; exclude `_dist_core/` and the verbatim `events.jsonl`.
- [ ] Step 3: Test: a deliverable with "GP Carry: $10,637,783.75" HARD-STOPs; a JSON containing only the key `"gp_take_away": 0` or an audit flag does NOT. `pytest` PASS. Commit.

---

## Wave 5 — Orchestrator, pipeline rewire, acceptance

### Task 13: Update main orchestrator + dist-agent.md + README
**Files:** `skills/main/SKILL.md`, `agents/dist-agent.md`, `README.md`.

- [ ] Step 1: Delete the waterfall-recompute branch from the decision tree; the run STARTS at intake from a handoff/email/system/manual (the Golden Rule stated explicitly). Remove wf-* from inventories.
- [ ] Step 2: Add the four triggers (T1 push / T2 email / T3 system / T4 manual), the IR email, the IA-ledger recon (validation + close), the Hold/Revise/Reject/Approve action set, the +3-business-day due date, and reconcile exceptions to the workflow docs.
- [ ] Step 3: Commit.

### Task 14: Rewire pipeline.py to be handoff-first (no waterfall)
**Files:** `dist_core/pipeline.py`.

- [ ] Step 1: Remove the inlined waterfall computation. New signature: `run_distribution(handoff_path, ia_ledger_path, out_root)`. Step order: intake(handoff) → validation(+IA recon, +IR email) → bifurcation(footed) → JE → diff gate → notices/ILPA(+due date) → approval(Hold/Revise/Reject/Approve) → payment → reconcile(exceptions) → close(+IA tie-back) → archive. Write a `waterfall_worksheet`-equivalent **handoff summary** (LP-only) into 05_Worksheets from the pushed tiers (display, not compute).
- [ ] Step 2: All report calls keep `show_gp=False`.
- [ ] Step 3: CLI: `python3 -m dist_core.pipeline --handoff examples/dd04_handoff.json --ia-ledger examples/opniscience_ia_ledger.json --out-root output`. Commit.

### Task 15: Acceptance run (DD-04) + verification
**Files:** Create `tests/test_acceptance_dd04.py`.

- [ ] Step 1: Run the pipeline from `dd04_handoff.json` only.
- [ ] Step 2: Assert against §6: no waterfall compute in logs; IR email staged; per-LP bifurcation has all 9 columns; Σ LP take-away == `350011919.31` and total == `380752000.00` to the cent; diff gate PASS; JE balanced; approval set = Hold/Revise/Reject/Approve with two stages; notices LP-only + 10 ILPA + due = notice+3bd; reconcile shows %sent/%pending + reasons; close ties to IA ledger; audit chain valid; GP-leak scan over deliverables == 0.
- [ ] Step 3: Run existing `test_all_reports.py` + new `pytest` suite green. Commit.

### Task 16: Cleanup pass
- [ ] Step 1: `grep -rn "waterfall" dist_core skills agents` — confirm only `bifurcation`/handoff-summary references remain (no cascade/engine). Fix stragglers.
- [ ] Step 2: Push `origin main`.

---

## Acceptance mapping (spec §6 → tasks)

| Acceptance item | Task(s) |
|---|---|
| Starts from handoff/email/system/manual; no waterfall recompute | 1,2,4,13,14 |
| Validation runs AND IR email staged | 7 |
| Per-LP 9-column bifurcation incl. GP portion (internal) | 6 |
| Cents foot to class & fund totals (350,011,919.31 / 380,752,000.00) | 5,6,15 |
| Diff 100% gate PASS; JE balanced | (existing) 15 |
| Action set Hold/Revise/Reject/Approve; accountant→FM | 9 |
| Notices LP-only, 10 ILPA, due=notice+3bd | 8 |
| Reconciliation %sent/%pending + reasons + actions | 10 |
| Close ties to IA ledger | 11 |
| Audit chain valid, hashes, no GP leakage | 12,15 |

## Sub-agent execution waves (parallelism)

- **Wave A (parallel):** Task 3 (handoff), Task 8 (businessdays/notice), Task 9 (approval), Task 12 (archive guard) — independent files.
- **Wave B (parallel, after A where noted):** Task 2 (rename), Task 6 (footing), Task 7 (validation+IR), Task 10 (reconcile), Task 11 (close).
- **Wave C (after fixtures+intake):** Task 5 (fixtures) → Task 4 (intake) → Task 14 (pipeline) → Task 15 (acceptance) → Task 16. Tasks 1,13 (removals/docs) can run anytime; do removals first.
