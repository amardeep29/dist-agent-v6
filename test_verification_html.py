"""
Smoke test: generate step verification HTMLs + workflow summary with simulated PE fund data.
Exercises generate_step_verification_html() and generate_workflow_summary_html().
"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))

from dist_core.report import generate_step_verification_html, generate_workflow_summary_html

OUT = os.path.join(os.path.dirname(__file__), "test_output")
os.makedirs(OUT, exist_ok=True)

DIST_ID = "DD-2026-0042"
FUND    = "Meridian Growth Partners IV, LP"
HASH    = "a3f8c1d9e4b72a5601cf89de34a7b12e56f0d8c4e9a1b3c5d7e9f0a2b4c6d8e0"

# Track steps for workflow summary
workflow_steps = []

# ── 1. dd-intake ──────────────────────────────────────────────────────────────
generate_step_verification_html(
    step_name="dd-intake",
    dist_id=DIST_ID, fund_name=FUND,
    inputs={"mode": "waterfall_handoff", "source": "waterfall_handoff_DD-2026-0042.json",
            "distribution_type": "waterfall"},
    outputs={"work_order_status": "ACCEPTED", "dist_id": DIST_ID,
             "distribution_type": "waterfall", "lp_count": 12},
    checks=[
        {"name": "Schema validation", "status": "PASS", "detail": "All required fields present"},
        {"name": "Source hash verified", "status": "PASS", "detail": "SHA-256: a3f8c1d9e4b7..."},
    ],
    gate_status="PASS",
    output_path=os.path.join(OUT, f"{DIST_ID}_dd_intake_verification.html"),
    audit_hash=HASH
)
workflow_steps.append({"name": "dd-intake", "gate_status": "PASS", "checks_passed": 2,
                        "checks_total": 2, "summary": "Work order ACCEPTED from waterfall handoff"})
print("✓ dd-intake")

# ── 2. dd-validation ──────────────────────────────────────────────────────────
generate_step_verification_html(
    step_name="dd-validation",
    dist_id=DIST_ID, fund_name=FUND,
    inputs={"lp_count": 12, "sanctions_list_size": 14832},
    outputs={"gate_status": "SOFT_STOP", "pass_count": 4, "soft_stop_count": 1, "hard_stop_count": 0},
    checks=[
        {"name": "KYC/AML", "status": "PASS", "detail": "12/12 LPs current"},
        {"name": "Sanctions (OFAC/SDN/EU)", "status": "PASS", "detail": "All clear"},
        {"name": "Account floor (5%)", "status": "PASS", "detail": "All above"},
        {"name": "Eligibility (active)", "status": "PASS", "detail": "All active"},
        {"name": "Tax/FATCA/CRS", "status": "SOFT_STOP", "detail": "1 pending — LP: Cascade Pension Fund"},
    ],
    gate_status="SOFT_STOP",
    output_path=os.path.join(OUT, f"{DIST_ID}_dd_validation_verification.html"),
    audit_hash=HASH
)
workflow_steps.append({"name": "dd-validation", "gate_status": "SOFT_STOP", "checks_passed": 4,
                        "checks_total": 5, "summary": "SOFT_STOP: 1 LP pending FATCA/CRS"})
print("✓ dd-validation (SOFT_STOP)")

# ── 3. dd-allocation-calc ─────────────────────────────────────────────────────
generate_step_verification_html(
    step_name="dd-allocation-calc",
    dist_id=DIST_ID, fund_name=FUND,
    inputs={"distribution_type": "waterfall", "lp_count": 12, "num_classes": 2},
    outputs={"lp_take_away": 18750000.00, "gp_take_away": 4250000.00, "tie_out_pass": True},
    checks=[
        {"name": "Σ LP per-class = class LP total", "status": "PASS", "detail": "Variance: $0.00"},
        {"name": "Σ GP per-class = class GP total", "status": "PASS", "detail": "Variance: $0.00"},
        {"name": "LP + GP = Total distributed", "status": "PASS", "detail": "Variance: $0.00"},
        {"name": "Per-LP ROC ≤ unfunded", "status": "PASS", "detail": "All 12 LPs within limit"},
        {"name": "Class A subtotal", "status": "PASS", "detail": "Variance: $0.00"},
        {"name": "Class B subtotal", "status": "PASS", "detail": "Variance: $0.00"},
    ],
    gate_status="PASS",
    output_path=os.path.join(OUT, f"{DIST_ID}_dd_allocation_calc_verification.html"),
    audit_hash=HASH
)
workflow_steps.append({"name": "dd-allocation-calc", "gate_status": "PASS", "checks_passed": 6,
                        "checks_total": 6, "summary": "All allocations balanced across 2 classes"})
print("✓ dd-allocation-calc")

# ── 4. dd-je-booking ──────────────────────────────────────────────────────────
generate_step_verification_html(
    step_name="dd-je-booking",
    dist_id=DIST_ID, fund_name=FUND,
    inputs={"distribution_type": "waterfall", "dist_id": DIST_ID,
            "value_date": "2026-06-30", "je_shape": "11-line waterfall"},
    outputs={"total_debit": 23000000.00, "total_credit": 23000000.00,
             "line_count": 11, "balanced": True},
    checks=[
        {"name": "Debits = Credits", "status": "PASS",
         "detail": "Debit: $23,000,000.00 | Credit: $23,000,000.00 | Diff: $0.00"},
        {"name": "Account codes valid", "status": "PASS", "detail": "All 11 lines have valid GL codes"},
        {"name": "Clawback memo", "status": "PASS", "detail": "Exposure: $4,250,000.00"},
    ],
    gate_status="PASS",
    output_path=os.path.join(OUT, f"{DIST_ID}_dd_je_booking_verification.html"),
    audit_hash=HASH
)
workflow_steps.append({"name": "dd-je-booking", "gate_status": "PASS", "checks_passed": 3,
                        "checks_total": 3, "summary": "JE balanced: $23,000,000.00"})
print("✓ dd-je-booking")

# ── 5. dd-allocation-diff (HARD_STOP example) ────────────────────────────────
generate_step_verification_html(
    step_name="dd-allocation-diff",
    dist_id=DIST_ID, fund_name=FUND,
    inputs={"primary_alloc_path": "DD-2026-0042_allocation.json",
            "algorithm": "alternate-proportional", "tolerance": "$1.00"},
    outputs={"gate_status": "HARD_STOP", "max_deviation": 1247.83,
             "cells_compared": 108, "cells_within_tolerance": 105},
    checks=[
        {"name": "100% cell match", "status": "HARD_STOP",
         "detail": "Max deviation: $1,247.83 across 108 cells — 3 FAILED"},
        {"name": "LP total match", "status": "HARD_STOP",
         "detail": "Primary: $18,750,000.00 vs Alternate: $18,748,752.17"},
        {"name": "GP total match", "status": "PASS",
         "detail": "Primary: $4,250,000.00 vs Alternate: $4,250,000.00"},
    ],
    gate_status="HARD_STOP",
    output_path=os.path.join(OUT, f"{DIST_ID}_dd_allocation_diff_verification.html"),
    audit_hash=HASH
)
workflow_steps.append({"name": "dd-allocation-diff", "gate_status": "HARD_STOP", "checks_passed": 1,
                        "checks_total": 3, "summary": "HARD_STOP: 3 cells deviated beyond $1.00"})
print("✓ dd-allocation-diff (HARD_STOP)")

# ── 6. dd-payment ─────────────────────────────────────────────────────────────
generate_step_verification_html(
    step_name="dd-payment",
    dist_id=DIST_ID, fund_name=FUND,
    inputs={"dist_id": DIST_ID, "value_date": "2026-06-30",
            "fund_balance": 45000000.00, "total_distribution": 23000000.00},
    outputs={"wire_count": 12, "total_net_wired": 22310000.00, "gate_status": "PASS"},
    checks=[
        {"name": "Approval FULLY_APPROVED", "status": "PASS", "detail": "Approval status: FULLY_APPROVED"},
        {"name": "Fund balance sufficient", "status": "PASS",
         "detail": "Balance: $45,000,000.00 vs Required: $23,000,000.00"},
        {"name": "SSI on file per LP", "status": "PASS", "detail": "All SSIs on file"},
        {"name": "Sanctions re-screen", "status": "PASS", "detail": "Final screening clear"},
    ],
    gate_status="PASS",
    output_path=os.path.join(OUT, f"{DIST_ID}_dd_payment_verification.html"),
    audit_hash=HASH
)
workflow_steps.append({"name": "dd-payment", "gate_status": "PASS", "checks_passed": 4,
                        "checks_total": 4, "summary": "12 wires generated, total: $22,310,000.00"})
print("✓ dd-payment")

# ── 7. Workflow Summary HTML ──────────────────────────────────────────────────
summary_path = os.path.join(OUT, f"{DIST_ID}_workflow_summary.html")
generate_workflow_summary_html(
    dist_id=DIST_ID,
    fund_name=FUND,
    workflow_type="Distribution",
    steps=workflow_steps,
    totals={
        "total_distributed": 23000000.00,
        "lp_take_away": 18750000.00,
        "gp_carry": 4250000.00,
        "lp_count": 12,
        "steps_completed": 6,
    },
    output_path=summary_path,
    audit_hashes={s["name"]: HASH for s in workflow_steps}
)
print("✓ workflow-summary")

# ── Bug verification ──────────────────────────────────────────────────────────
print(f"\n{'='*60}")
print("BUG FIX VERIFICATION — non-monetary values must NOT show $")
# Read back dd-intake HTML and check lp_count is NOT "$12.00"
with open(os.path.join(OUT, f"{DIST_ID}_dd_intake_verification.html")) as f:
    intake_html = f.read()
if "$12.00" in intake_html:
    print("  ✗ FAIL: lp_count still shows as $12.00")
else:
    print("  ✓ PASS: lp_count does NOT show as $12.00")
if ">12<" in intake_html or ">12</td>" in intake_html:
    print("  ✓ PASS: lp_count shows as plain 12")
else:
    print("  ? INFO: check lp_count rendering manually")

# Read back dd-allocation-diff HTML and check cells_compared
with open(os.path.join(OUT, f"{DIST_ID}_dd_allocation_diff_verification.html")) as f:
    diff_html = f.read()
if "$108.00" in diff_html:
    print("  ✗ FAIL: cells_compared still shows as $108.00")
else:
    print("  ✓ PASS: cells_compared does NOT show as $108.00")

# Check workflow summary has KPI cards
with open(summary_path) as f:
    summ_html = f.read()
if "Steps Passed" in summ_html and "Workflow Summary" in summ_html:
    print("  ✓ PASS: workflow summary HTML generated with KPI cards")
else:
    print("  ✗ FAIL: workflow summary missing expected content")

# ── File listing ──────────────────────────────────────────────────────────────
files = [f for f in os.listdir(OUT) if f.endswith(".html")]
print(f"\n{'='*60}")
print(f"Generated {len(files)} HTML reports in {OUT}/")
for f in sorted(files):
    size = os.path.getsize(os.path.join(OUT, f))
    print(f"  {f}  ({size:,} bytes)")
print(f"{'='*60}")
