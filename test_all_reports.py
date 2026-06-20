#!/usr/bin/env python3
"""
Comprehensive test: generate ALL HTML report types with simulated PE fund data.
Tests: step verification, workflow summary, validation, calculation,
       TULT receivable, TULT settlement, LP notice, EOD reconciliation.
"""
import sys, os, traceback
sys.path.insert(0, os.path.dirname(__file__))

from dist_core.report import (
    generate_step_verification_html,
    generate_workflow_summary_html,
    generate_validation_report_html,
    generate_calculation_report_html,
    generate_tult_receivable_html,
    generate_tult_settlement_html,
    generate_notice_html,
    generate_eod_report_html,
    generate_allocation_xlsx,
    generate_validation_xlsx,
    generate_tult_receivable_xlsx,
    generate_tult_settlement_xlsx,
    generate_eod_xlsx,
)

OUT = os.path.join(os.path.dirname(__file__), "test_output")
os.makedirs(OUT, exist_ok=True)

DIST_ID = "DD-2026-0042"
FUND    = "Meridian Growth Partners IV, LP"
HASH    = "a3f8c1d9e4b72a5601cf89de34a7b12e56f0d8c4e9a1b3c5d7e9f0a2b4c6d8e0"

passed = 0
failed = 0

def run_test(name, fn, fmt="html"):
    global passed, failed
    try:
        path = fn()
        sz = os.path.getsize(path)
        if fmt == "html":
            with open(path) as f:
                content = f.read()
            assert "<html" in content.lower(), "Missing <html> tag"
            assert sz > 1000, f"File too small ({sz} bytes)"
        else:  # xlsx
            import openpyxl
            wb = openpyxl.load_workbook(path)
            assert len(wb.sheetnames) >= 1, "No sheets in workbook"
            assert sz > 2000, f"XLSX too small ({sz} bytes)"
        print(f"  PASS  {name}  ({sz:,} bytes)  -> {os.path.basename(path)}")
        passed += 1
    except Exception as e:
        print(f"  FAIL  {name}  -> {e}")
        traceback.print_exc()
        failed += 1

# ── 1. Step Verification ──────────────────────────────────────────
def test_step_verification():
    return generate_step_verification_html(
        step_name="dd-validation",
        dist_id=DIST_ID,
        fund_name=FUND,
        inputs={"lp_count": 12, "fund_total": 45000000.00, "distribution_type": "waterfall"},
        outputs={"passed": 10, "soft_stops": 2, "hard_stops": 0, "overall": "PASS"},
        checks=[
            {"name": "KYC/AML completeness", "status": "PASS", "detail": "All 12 LPs verified"},
            {"name": "Sanctions screening",  "status": "PASS", "detail": "OFAC/EU cleared"},
            {"name": "Account floor check",  "status": "PASS", "detail": "All above 5% minimum"},
            {"name": "Eligibility status",   "status": "PASS", "detail": "No defaults"},
            {"name": "Tax/FATCA/CRS",        "status": "SOFT_STOP", "detail": "2 LPs pending W-8BEN-E renewal"},
        ],
        gate_status="PASS",
        output_path=os.path.join(OUT, "01_step_verification.html"),
        audit_hash=HASH,
    )

# ── 2. Workflow Summary ──────────────────────────────────────────
def test_workflow_summary():
    steps = [
        {"name": "dd-intake",           "gate_status": "PASS", "checks_passed": 5, "checks_total": 5, "summary": "Work order parsed"},
        {"name": "dd-validation",       "gate_status": "PASS", "checks_passed": 10, "checks_total": 10, "summary": "All LPs cleared"},
        {"name": "dd-allocation-calc",  "gate_status": "PASS", "checks_passed": 4, "checks_total": 4, "summary": "Schedule computed"},
        {"name": "dd-je-booking",       "gate_status": "PASS", "checks_passed": 3, "checks_total": 3, "summary": "JE balanced"},
        {"name": "dd-allocation-diff",  "gate_status": "PASS", "checks_passed": 10, "checks_total": 10, "summary": "100% match"},
        {"name": "dd-notice-draft",     "gate_status": "PASS", "checks_passed": 12, "checks_total": 12, "summary": "12 notices drafted"},
        {"name": "dd-approval",         "gate_status": "PENDING", "checks_passed": 0, "checks_total": 2, "summary": "Awaiting GP sign-off"},
    ]
    totals = {
        "total_distribution": 45000000.00,
        "lp_count": 12,
        "gp_carry": 4500000.00,
        "lp_take_away": 40500000.00,
    }
    return generate_workflow_summary_html(
        dist_id=DIST_ID,
        fund_name=FUND,
        workflow_type="waterfall",
        steps=steps,
        totals=totals,
        output_path=os.path.join(OUT, "02_workflow_summary.html"),
        audit_hashes={"dd-intake": HASH[:16], "dd-validation": HASH[16:32]},
    )

# ── 3. Validation Report ─────────────────────────────────────────
def test_validation_report():
    lp_results = [
        {"lp_name": "CalPERS",          "kyc_aml": "PASS", "sanctions": "PASS", "account_floor": "PASS", "eligibility": "PASS", "tax_fatca_crs": "PASS", "overall": "PASS"},
        {"lp_name": "Ontario Teachers",  "kyc_aml": "PASS", "sanctions": "PASS", "account_floor": "PASS", "eligibility": "PASS", "tax_fatca_crs": "SOFT_STOP", "overall": "SOFT_STOP"},
        {"lp_name": "Abu Dhabi IA",      "kyc_aml": "PASS", "sanctions": "PASS", "account_floor": "PASS", "eligibility": "PASS", "tax_fatca_crs": "PASS", "overall": "PASS"},
        {"lp_name": "Yale Endowment",    "kyc_aml": "PASS", "sanctions": "PASS", "account_floor": "FAIL", "eligibility": "PASS", "tax_fatca_crs": "PASS", "overall": "HARD_STOP"},
        {"lp_name": "GIC Singapore",     "kyc_aml": "PASS", "sanctions": "PASS", "account_floor": "PASS", "eligibility": "PASS", "tax_fatca_crs": "PASS", "overall": "PASS"},
    ]
    summary = {"total": 5, "pass": 3, "soft_stop": 1, "hard_stop": 1}
    return generate_validation_report_html(
        dist_id=DIST_ID,
        fund_name=FUND,
        lp_results=lp_results,
        summary=summary,
        output_path=os.path.join(OUT, "03_validation_report.html"),
        audit_hash=HASH,
    )

# ── 4. Calculation Report (Waterfall) ─────────────────────────────
def test_calculation_report():
    lp_allocs = [
        {"lp_name": "CalPERS",         "commitment": 15000000, "psp": 0.3333, "roc": 5000000, "preferred_return": 600000, "gain": 2400000, "catchup": 300000, "fees": 150000, "gp_carry": 480000, "lp_carry": 0, "total_lp_take_away": 7700000, "gp_portion": 930000, "class": "A"},
        {"lp_name": "Ontario Teachers", "commitment": 10000000, "psp": 0.2222, "roc": 3333333, "preferred_return": 400000, "gain": 1600000, "catchup": 200000, "fees": 100000, "gp_carry": 320000, "lp_carry": 0, "total_lp_take_away": 5133333, "gp_portion": 620000, "class": "A"},
        {"lp_name": "Abu Dhabi IA",     "commitment": 10000000, "psp": 0.2222, "roc": 3333333, "preferred_return": 400000, "gain": 1600000, "catchup": 200000, "fees": 100000, "gp_carry": 320000, "lp_carry": 0, "total_lp_take_away": 5133333, "gp_portion": 620000, "class": "B"},
        {"lp_name": "GIC Singapore",    "commitment": 10000000, "psp": 0.2222, "roc": 3333334, "preferred_return": 400000, "gain": 1600000, "catchup": 200000, "fees": 100000, "gp_carry": 320000, "lp_carry": 0, "total_lp_take_away": 5133334, "gp_portion": 620000, "class": "B"},
    ]
    class_totals = {
        "A": {"roc": 8333333, "preferred_return": 1000000, "total_lp_take_away": 12833333, "gp_portion": 1550000},
        "B": {"roc": 6666667, "preferred_return": 800000,  "total_lp_take_away": 10266667, "gp_portion": 1240000},
    }
    fund_totals = {"roc": 15000000, "preferred_return": 1800000, "total_lp_take_away": 23100000, "gp_portion": 2790000}
    return generate_calculation_report_html(
        dist_id=DIST_ID,
        fund_name=FUND,
        distribution_type="waterfall",
        lp_allocations=lp_allocs,
        class_totals=class_totals,
        fund_totals=fund_totals,
        output_path=os.path.join(OUT, "04_calculation_report.html"),
        audit_hash=HASH,
    )

# ── 5. TULT Receivable (Distribution Payable JE) ─────────────────
def test_tult_receivable():
    je_lines = [
        {"line": 1, "account_code": "4100", "account_name": "Unrealized Gain — Investments",     "debit": 15000000, "credit": None,     "reference": DIST_ID, "memo": "ROC"},
        {"line": 2, "account_code": "4200", "account_name": "Preferred Return Payable",           "debit": 1800000,  "credit": None,     "reference": DIST_ID, "memo": "Pref"},
        {"line": 3, "account_code": "4300", "account_name": "LP Capital Gain",                    "debit": 5600000,  "credit": None,     "reference": DIST_ID, "memo": "Gain"},
        {"line": 4, "account_code": "4400", "account_name": "GP Catch-up",                        "debit": 700000,   "credit": None,     "reference": DIST_ID, "memo": "Catch-up"},
        {"line": 5, "account_code": "4500", "account_name": "Management Fee Offset",              "debit": 350000,   "credit": None,     "reference": DIST_ID, "memo": "Fees"},
        {"line": 6, "account_code": "4600", "account_name": "GP Carried Interest",                "debit": 1120000,  "credit": None,     "reference": DIST_ID, "memo": "GP Carry"},
        {"line": 7, "account_code": "2200", "account_name": "LP Distribution Payable",            "debit": None,     "credit": 23100000, "reference": DIST_ID, "memo": "LP Take-Away"},
        {"line": 8, "account_code": "2210", "account_name": "GP Carry Payable",                   "debit": None,     "credit": 1120000,  "reference": DIST_ID, "memo": "GP Carry Payable"},
        {"line": 9, "account_code": "2220", "account_name": "GP Catch-up Payable",                "debit": None,     "credit": 700000,   "reference": DIST_ID, "memo": "GP Catch-up Payable"},
        {"line":10, "account_code": "2230", "account_name": "Fee Payable",                        "debit": None,     "credit": 350000,   "reference": DIST_ID, "memo": "Fee Payable"},
        {"line":11, "account_code": "9900", "account_name": "Clawback Reserve (memo)",            "debit": None,     "credit": 300000,   "reference": DIST_ID, "memo": "Clawback memo"},
    ]
    je_totals = {"total_debit": 24570000, "total_credit": 25270000}  # memo line included
    return generate_tult_receivable_html(
        dist_id=DIST_ID,
        fund_name=FUND,
        distribution_type="waterfall",
        je_lines=je_lines,
        je_totals=je_totals,
        value_date="2026-07-15",
        output_path=os.path.join(OUT, "05_tult_receivable.html"),
        audit_hash=HASH,
    )

# ── 6. TULT Settlement (Cash Settlement JE) ──────────────────────
def test_tult_settlement():
    settlement_lines = [
        {"line": 1, "account_code": "2200", "account_name": "LP Distribution Payable", "debit": 7700000,  "credit": None,    "reference": "WIRE-001", "memo": "CalPERS",          "lp_name": "CalPERS",         "wire_ref": "WIRE-001", "status": "SETTLED"},
        {"line": 2, "account_code": "2200", "account_name": "LP Distribution Payable", "debit": 5133333,  "credit": None,    "reference": "WIRE-002", "memo": "Ontario Teachers",  "lp_name": "Ontario Teachers","wire_ref": "WIRE-002", "status": "SETTLED"},
        {"line": 3, "account_code": "2200", "account_name": "LP Distribution Payable", "debit": 5133333,  "credit": None,    "reference": "WIRE-003", "memo": "Abu Dhabi IA",      "lp_name": "Abu Dhabi IA",    "wire_ref": "WIRE-003", "status": "PENDING"},
        {"line": 4, "account_code": "2200", "account_name": "LP Distribution Payable", "debit": 5133334,  "credit": None,    "reference": "WIRE-004", "memo": "GIC Singapore",     "lp_name": "GIC Singapore",   "wire_ref": "WIRE-004", "status": "SETTLED"},
        {"line": 5, "account_code": "1010", "account_name": "Cash — Operating",        "debit": None,     "credit": 23100000,"reference": DIST_ID,    "memo": "Settlement",        "lp_name": "",                "wire_ref": "",         "status": ""},
    ]
    settlement_totals = {"total_debit": 23100000, "total_credit": 23100000}
    return generate_tult_settlement_html(
        dist_id=DIST_ID,
        fund_name=FUND,
        settlement_lines=settlement_lines,
        settlement_totals=settlement_totals,
        settlement_date="2026-07-15",
        output_path=os.path.join(OUT, "06_tult_settlement.html"),
        audit_hash=HASH,
    )

# ── 7. LP Notice ─────────────────────────────────────────────────
def test_notice():
    notice_data = {
        "notice_date": "2026-07-10",
        "value_date": "2026-07-15",
        "distribution_type": "waterfall",
        "roc": 5000000,
        "preferred_return": 600000,
        "gain": 2400000,
        "catchup": 300000,
        "fees": 150000,
        "gp_carry": 480000,
        "total_lp_take_away": 7700000,
        "withholding": 0,
        "net_pay": 7700000,
        "prior_contributions": 15000000,
        "prior_distributions": 0,
        "post_unfunded": 0,
        "post_nav_share": 0,
        "wire_bank": "JPMorgan Chase",
        "wire_aba": "021000021",
        "wire_account": "****6789",
        "wire_ref": "WIRE-001",
    }
    return generate_notice_html(
        dist_id=DIST_ID,
        fund_name=FUND,
        lp_name="CalPERS",
        lp_entity="California Public Employees' Retirement System",
        notice_data=notice_data,
        output_path=os.path.join(OUT, "07_lp_notice.html"),
        audit_hash=HASH,
    )

# ── 8. EOD Reconciliation Report ─────────────────────────────────
def test_eod_report():
    lp_statuses = [
        {"lp_name": "CalPERS",         "expected_amount": 7700000,  "settled_amount": 7700000,  "wire_ref": "WIRE-001", "settlement_date": "2026-07-15", "status": "SETTLED"},
        {"lp_name": "Ontario Teachers", "expected_amount": 5133333,  "settled_amount": 5133333,  "wire_ref": "WIRE-002", "settlement_date": "2026-07-15", "status": "SETTLED"},
        {"lp_name": "Abu Dhabi IA",     "expected_amount": 5133333,  "settled_amount": 0,         "wire_ref": "WIRE-003", "settlement_date": "",           "status": "PENDING"},
        {"lp_name": "GIC Singapore",    "expected_amount": 5133334,  "settled_amount": 5133334,  "wire_ref": "WIRE-004", "settlement_date": "2026-07-15", "status": "SETTLED"},
    ]
    summary = {
        "total_expected": 23100000,
        "total_settled": 17966667,
        "total_pending": 5133333,
        "total_returned": 0,
        "total_failed": 0,
        "settlement_rate": 0.7778,
    }
    return generate_eod_report_html(
        dist_id=DIST_ID,
        fund_name=FUND,
        report_date="2026-07-15",
        lp_statuses=lp_statuses,
        summary=summary,
        output_path=os.path.join(OUT, "08_eod_report.html"),
        audit_hash=HASH,
    )

# ── 9. Allocation Schedule XLSX ───────────────────────────────────
def test_allocation_xlsx():
    lp_allocs = [
        {"lp_name": "CalPERS",         "commitment": 15000000, "psp": 0.3333, "roc": 5000000, "preferred_return": 600000, "gain": 2400000, "catchup": 300000, "fees": 150000, "gp_carry": 480000, "lp_carry": 0, "total_lp_take_away": 7700000, "gp_portion": 930000, "class": "A"},
        {"lp_name": "Ontario Teachers", "commitment": 10000000, "psp": 0.2222, "roc": 3333333, "preferred_return": 400000, "gain": 1600000, "catchup": 200000, "fees": 100000, "gp_carry": 320000, "lp_carry": 0, "total_lp_take_away": 5133333, "gp_portion": 620000, "class": "A"},
        {"lp_name": "Abu Dhabi IA",     "commitment": 10000000, "psp": 0.2222, "roc": 3333333, "preferred_return": 400000, "gain": 1600000, "catchup": 200000, "fees": 100000, "gp_carry": 320000, "lp_carry": 0, "total_lp_take_away": 5133333, "gp_portion": 620000, "class": "B"},
        {"lp_name": "GIC Singapore",    "commitment": 10000000, "psp": 0.2222, "roc": 3333334, "preferred_return": 400000, "gain": 1600000, "catchup": 200000, "fees": 100000, "gp_carry": 320000, "lp_carry": 0, "total_lp_take_away": 5133334, "gp_portion": 620000, "class": "B"},
    ]
    class_totals = {
        "A": {"roc": 8333333, "preferred_return": 1000000, "total_lp_take_away": 12833333, "gp_portion": 1550000},
        "B": {"roc": 6666667, "preferred_return": 800000,  "total_lp_take_away": 10266667, "gp_portion": 1240000},
    }
    fund_totals = {"roc": 15000000, "preferred_return": 1800000, "total_lp_take_away": 23100000, "gp_portion": 2790000}
    return generate_allocation_xlsx(
        dist_id=DIST_ID, fund_name=FUND, distribution_type="waterfall",
        lp_allocations=lp_allocs, class_totals=class_totals, fund_totals=fund_totals,
        output_path=os.path.join(OUT, "09_allocation_schedule.xlsx"), audit_hash=HASH,
    )

# ── 10. Validation XLSX ──────────────────────────────────────────
def test_validation_xlsx():
    lp_results = [
        {"lp_name": "CalPERS",          "kyc_aml": "PASS", "sanctions": "PASS", "account_floor": "PASS", "eligibility": "PASS", "tax_fatca_crs": "PASS", "overall": "PASS"},
        {"lp_name": "Ontario Teachers",  "kyc_aml": "PASS", "sanctions": "PASS", "account_floor": "PASS", "eligibility": "PASS", "tax_fatca_crs": "SOFT_STOP", "overall": "SOFT_STOP"},
        {"lp_name": "Yale Endowment",    "kyc_aml": "PASS", "sanctions": "PASS", "account_floor": "FAIL", "eligibility": "PASS", "tax_fatca_crs": "PASS", "overall": "HARD_STOP"},
    ]
    summary = {"total": 3, "pass": 1, "soft_stop": 1, "hard_stop": 1}
    return generate_validation_xlsx(
        dist_id=DIST_ID, fund_name=FUND, lp_results=lp_results, summary=summary,
        output_path=os.path.join(OUT, "10_validation_report.xlsx"), audit_hash=HASH,
    )

# ── 11. TULT Receivable XLSX ─────────────────────────────────────
def test_tult_receivable_xlsx():
    je_lines = [
        {"line": 1, "account_code": "4100", "account_name": "Unrealized Gain",  "debit": 15000000, "credit": None,     "reference": DIST_ID, "memo": "ROC"},
        {"line": 2, "account_code": "4200", "account_name": "Pref Return",      "debit": 1800000,  "credit": None,     "reference": DIST_ID, "memo": "Pref"},
        {"line": 3, "account_code": "2200", "account_name": "LP Dist Payable",  "debit": None,     "credit": 16800000, "reference": DIST_ID, "memo": "LP"},
    ]
    je_totals = {"total_debit": 16800000, "total_credit": 16800000}
    return generate_tult_receivable_xlsx(
        dist_id=DIST_ID, fund_name=FUND, distribution_type="waterfall",
        je_lines=je_lines, je_totals=je_totals, value_date="2026-07-15",
        output_path=os.path.join(OUT, "11_tult_receivable.xlsx"), audit_hash=HASH,
    )

# ── 12. TULT Settlement XLSX ─────────────────────────────────────
def test_tult_settlement_xlsx():
    settlement_lines = [
        {"line": 1, "account_code": "2200", "account_name": "LP Dist Payable", "debit": 7700000, "credit": None,    "reference": "W-001", "memo": "CalPERS",   "lp_name": "CalPERS",   "wire_ref": "W-001", "status": "SETTLED"},
        {"line": 2, "account_code": "1010", "account_name": "Cash Operating",  "debit": None,    "credit": 7700000, "reference": DIST_ID, "memo": "Settlement", "lp_name": "",          "wire_ref": "",      "status": ""},
    ]
    settlement_totals = {"total_debit": 7700000, "total_credit": 7700000}
    return generate_tult_settlement_xlsx(
        dist_id=DIST_ID, fund_name=FUND, settlement_lines=settlement_lines,
        settlement_totals=settlement_totals, settlement_date="2026-07-15",
        output_path=os.path.join(OUT, "12_tult_settlement.xlsx"), audit_hash=HASH,
    )

# ── 13. EOD Reconciliation XLSX ──────────────────────────────────
def test_eod_xlsx():
    lp_statuses = [
        {"lp_name": "CalPERS",         "expected_amount": 7700000, "settled_amount": 7700000, "wire_ref": "W-001", "settlement_date": "2026-07-15", "status": "SETTLED"},
        {"lp_name": "Abu Dhabi IA",     "expected_amount": 5133333, "settled_amount": 0,       "wire_ref": "W-003", "settlement_date": "",           "status": "PENDING"},
    ]
    summary = {"total_expected": 12833333, "total_settled": 7700000, "total_pending": 5133333, "total_returned": 0, "total_failed": 0, "settlement_rate": 0.60}
    return generate_eod_xlsx(
        dist_id=DIST_ID, fund_name=FUND, report_date="2026-07-15",
        lp_statuses=lp_statuses, summary=summary,
        output_path=os.path.join(OUT, "13_eod_reconciliation.xlsx"), audit_hash=HASH,
    )

# ── Run all ───────────────────────────────────────────────────────
if __name__ == "__main__":
    print(f"\n{'='*60}")
    print(f"  Distribution Agent — Report Test Suite (HTML + XLSX)")
    print(f"  Fund: {FUND}")
    print(f"  Dist: {DIST_ID}")
    print(f"{'='*60}\n")

    print("  ── HTML Reports ──")
    html_tests = [
        ("Step Verification",    test_step_verification),
        ("Workflow Summary",     test_workflow_summary),
        ("Validation Report",    test_validation_report),
        ("Calculation Report",   test_calculation_report),
        ("TULT Receivable",      test_tult_receivable),
        ("TULT Settlement",      test_tult_settlement),
        ("LP Notice",            test_notice),
        ("EOD Reconciliation",   test_eod_report),
    ]
    for name, fn in html_tests:
        run_test(name, fn, "html")

    print("\n  ── XLSX Reports ──")
    xlsx_tests = [
        ("Allocation XLSX",      test_allocation_xlsx),
        ("Validation XLSX",      test_validation_xlsx),
        ("TULT Receivable XLSX", test_tult_receivable_xlsx),
        ("TULT Settlement XLSX", test_tult_settlement_xlsx),
        ("EOD Recon XLSX",       test_eod_xlsx),
    ]
    for name, fn in xlsx_tests:
        run_test(name, fn, "xlsx")

    print(f"\n{'='*60}")
    print(f"  Results: {passed} passed, {failed} failed out of {passed+failed}")
    print(f"{'='*60}\n")

    if failed:
        sys.exit(1)
    else:
        print("  All reports generated successfully in test_output/\n")
