#!/usr/bin/env python3
"""
Distribution Notice Draft — Generate per-LP distribution notices.

Each LP receives a notice with:
  - Fund name, LP name, distribution number (DD-XX)
  - Amount breakdown (ROC, pref, carry for waterfall; ROC only for ROC)
  - Recallable portion, withholding, net pay amount
  - Pay date, wire instructions reference
  - Capital account summary post-distribution

ILPA statements generated for Side Letter = Yes LPs (additional detail).

This skill drafts notices — they are NOT sent until after payment (Step 9).
"""
import json, os
from datetime import datetime, timezone, date
from decimal import Decimal as D, ROUND_HALF_UP

from dist_core.businessdays import add_business_days, to_date

# Distribution notices are due 3 business days after the notice date.
DUE_DATE_BUSINESS_DAYS = 3


def to_d(val):
    if isinstance(val, D): return val
    if val is None: return D("0")
    return D(str(val))


def round_2(val):
    return val.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def _resolve_notice_date(notice_date, value_date):
    """
    Determine the notice date. Falls back to value_date, then today (UTC).
    Returns an ISO 'YYYY-MM-DD' string.
    """
    chosen = notice_date or value_date
    if not chosen:
        return datetime.now(timezone.utc).date().isoformat()
    return to_date(chosen).isoformat()


def draft_notice(lp_row, dist_id, fund_name, value_date, period,
                 dist_type="waterfall_bifurcation", withholding_rate=None,
                 notice_date=None):
    """
    Draft a single LP distribution notice.

    The payment due date is computed as notice_date + 3 business days
    (weekends skipped). notice_date defaults to value_date, then today.
    """
    lp_id = lp_row.get("lp_id")
    name = lp_row.get("name")
    total = to_d(lp_row.get("total_lp_take_away", 0))
    commitment = to_d(lp_row.get("commitment", 0))

    withholding = D("0")
    if withholding_rate:
        withholding = round_2(total * to_d(withholding_rate))
    net_pay = round_2(total - withholding)

    notice_date_iso = _resolve_notice_date(notice_date, value_date)
    due_date_iso = add_business_days(notice_date_iso, DUE_DATE_BUSINESS_DAYS).isoformat()

    notice = {
        "notice_id": f"DN-{dist_id}-{lp_id}",
        "lp_id": lp_id,
        "lp_name": name,
        "fund_name": fund_name,
        "distribution_id": dist_id,
        "distribution_type": dist_type,
        "period": period,
        "value_date": value_date,
        "notice_date": notice_date_iso,
        "due_date": due_date_iso,
        "commitment": str(round_2(commitment)),
    }

    if dist_type == "waterfall_bifurcation":
        notice["breakdown"] = {
            "return_of_capital": str(round_2(to_d(lp_row.get("roc", 0)))),
            "preferred_return": str(round_2(to_d(lp_row.get("pref", 0)))),
            "lp_carry": str(round_2(to_d(lp_row.get("lp_carry", 0)))),
            "gross_distribution": str(round_2(total)),
        }
    else:
        notice["breakdown"] = {
            "return_of_capital": str(round_2(total)),
            "gross_distribution": str(round_2(total)),
        }

    notice["withholding"] = str(round_2(withholding))
    notice["net_pay_amount"] = str(round_2(net_pay))
    notice["drafted_at"] = datetime.now(timezone.utc).isoformat()
    notice["status"] = "DRAFT"

    return notice


def draft_ilpa_statement(lp_row, dist_id, fund_name, cumulative_data=None):
    """
    Draft an ILPA-compliant statement for Side Letter = Yes LPs.
    Additional detail: capital account walk, IRR, TVPI, DPI.
    """
    lp_id = lp_row.get("lp_id")
    cd = cumulative_data or {}

    return {
        "ilpa_id": f"ILPA-{dist_id}-{lp_id}",
        "lp_id": lp_id,
        "lp_name": lp_row.get("name"),
        "fund_name": fund_name,
        "distribution_id": dist_id,
        "commitment": str(to_d(lp_row.get("commitment", 0))),
        "called_to_date": str(to_d(cd.get("called_to_date", 0))),
        "distributions_to_date": str(to_d(cd.get("distributions_to_date", 0))),
        "this_distribution": str(to_d(lp_row.get("total_lp_take_away", 0))),
        "nav_post_distribution": str(to_d(cd.get("nav_post", 0))),
        "tvpi": str(to_d(cd.get("tvpi", 0))),
        "dpi": str(to_d(cd.get("dpi", 0))),
        "irr": str(to_d(cd.get("irr", 0))),
        "status": "DRAFT",
    }


def draft_all_notices(allocation, dist_id, fund_name, value_date, period,
                      side_letter_lps=None, withholding_rate=None, output_dir=None,
                      notice_date=None):
    """
    Draft notices for all LPs in the allocation.

    Args:
        allocation: allocation result from dd-allocation-calc
        side_letter_lps: set of LP IDs with Side Letter = Yes
        withholding_rate: default withholding rate (per-LP overrides possible)
        output_dir: where to write notice JSONs
        notice_date: notice issuance date (ISO str or date); defaults to
                     value_date, then today. Drives the +3-business-day due date.

    Returns:
        dict with notice count, ILPA count, notices list (each with due_date)
    """
    dist_type = allocation.get("distribution_type", "waterfall_bifurcation")
    notices = []
    ilpa_statements = []
    side_letters = side_letter_lps or set()

    notice_date_iso = _resolve_notice_date(notice_date, value_date)
    due_date_iso = add_business_days(notice_date_iso, DUE_DATE_BUSINESS_DAYS).isoformat()

    for row in allocation.get("lp_rows", []):
        notice = draft_notice(row, dist_id, fund_name, value_date, period,
                              dist_type, withholding_rate,
                              notice_date=notice_date_iso)
        notices.append(notice)

        if row.get("lp_id") in side_letters:
            ilpa = draft_ilpa_statement(row, dist_id, fund_name)
            ilpa_statements.append(ilpa)

    result = {
        "dist_id": dist_id,
        "fund_name": fund_name,
        "notice_date": notice_date_iso,
        "due_date": due_date_iso,
        "notice_count": len(notices),
        "ilpa_count": len(ilpa_statements),
        "drafted_at": datetime.now(timezone.utc).isoformat(),
        "notices": notices,
        "ilpa_statements": ilpa_statements,
        "status": "DRAFTED",
    }

    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
        path = os.path.join(output_dir, f"{dist_id}_notices.json")
        with open(path, "w") as f:
            json.dump(result, f, indent=2)
        result["output_path"] = path

    return result


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="Distribution notice drafter")
    p.add_argument("--allocation", required=True, help="Path to allocation JSON")
    p.add_argument("--dist-id", required=True, help="Distribution ID")
    p.add_argument("--fund-name", required=True, help="Fund name")
    p.add_argument("--value-date", required=True, help="Value date YYYY-MM-DD")
    p.add_argument("--period", default="", help="Period description")
    p.add_argument("--output-dir", default="./out", help="Output directory")
    a = p.parse_args()

    with open(a.allocation) as f:
        alloc = json.load(f)

    result = draft_all_notices(alloc, a.dist_id, a.fund_name,
                               a.value_date, a.period, output_dir=a.output_dir)
    print(f"Notices:   {result['notice_count']}")
    print(f"ILPA:      {result['ilpa_count']}")
    print(f"Status:    {result['status']}")
