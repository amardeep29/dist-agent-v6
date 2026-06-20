#!/usr/bin/env python3
"""
Triggers — file/JSON-based intake stubs (reader-only, never sending).

These mirror the cap-call draft-not-send posture: this agent has no live mail
server. Instead it reads a fund-manager instruction from a file/text (email
trigger) or a system/API push JSON (system trigger) and produces a normalized
work-order STUB for human review.

Hard rule: NEVER guess. Anything not found is surfaced in `missing_fields`
rather than invented. Stubs are flagged NEEDS_REVIEW so a human confirms before
the run proceeds. Both functions are reader-only and never transmit anything.
"""
import json
import os
import re

# Tolerant patterns for a plain-text fund-manager distribution instruction.
_FUND_NAME_RE = re.compile(r"fund\s*name\s*[:\-]\s*(.+)", re.IGNORECASE)
_FUND_ID_RE = re.compile(r"fund\s*id\s*[:\-]\s*([A-Za-z0-9_\-]+)", re.IGNORECASE)
_DIST_ID_RE = re.compile(
    r"(?:dist(?:ribution)?\s*id|dist_id)\s*[:\-]\s*([A-Za-z0-9_\-]+)",
    re.IGNORECASE,
)
_HANDOFF_RE = re.compile(
    r"handoff(?:\s*(?:path|ref|reference))?\s*[:\-]\s*(\S+)", re.IGNORECASE
)
# Amount: a "$1,234,567.89" or "amount: 1234567.89" style number.
_AMOUNT_RE = re.compile(
    r"(?:amount|total|distribute[d]?)\s*[:\-]?\s*\$?\s*([\d,]+(?:\.\d+)?)",
    re.IGNORECASE,
)


def _parse_amount(text):
    m = _AMOUNT_RE.search(text)
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return None


def from_email(path_or_text):
    """
    Parse a fund-manager distribution instruction (plain text, or a path to an
    .eml/.txt file) into a work-order stub.

    Extracts fund_name / fund_id, dist_id, and EITHER an amount OR a referenced
    handoff path. Anything not found goes into `missing_fields` — never guessed.

    Returns a stub with intake_mode="email", status="NEEDS_REVIEW".
    """
    # Accept either a filesystem path or the raw text body.
    if isinstance(path_or_text, str) and os.path.isfile(path_or_text):
        source_path = path_or_text
        with open(path_or_text, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
    else:
        source_path = None
        text = path_or_text if isinstance(path_or_text, str) else ""

    def _grab(rx):
        m = rx.search(text)
        return m.group(1).strip() if m else None

    fund_name = _grab(_FUND_NAME_RE)
    fund_id = _grab(_FUND_ID_RE)
    dist_id = _grab(_DIST_ID_RE)
    handoff_path = _grab(_HANDOFF_RE)
    amount = _parse_amount(text)

    missing_fields = []
    if not fund_name:
        missing_fields.append("fund_name")
    if not fund_id:
        missing_fields.append("fund_id")
    if not dist_id:
        missing_fields.append("dist_id")
    # Need at least one of amount or a referenced handoff to act on.
    if amount is None and not handoff_path:
        missing_fields.append("amount_or_handoff_path")

    return {
        "intake_mode": "email",
        "status": "NEEDS_REVIEW",
        "fund_name": fund_name,
        "fund_id": fund_id,
        "dist_id": dist_id,
        "amount": amount,
        "handoff_path": handoff_path,
        "missing_fields": missing_fields,
        "source_path": source_path,
        "raw_text": text,
    }


def from_system(json_path):
    """
    Read a system/API push JSON carrying the final LP distribution number
    (and optionally a referenced handoff path) into a work-order stub.

    Accepts a variety of key spellings the upstream system may use; anything not
    found is surfaced in `missing_fields` — never guessed.

    Returns a stub with intake_mode="system", status="NEEDS_REVIEW".
    """
    with open(json_path, "r", encoding="utf-8", errors="replace") as f:
        data = json.load(f)

    if not isinstance(data, dict):
        return {
            "intake_mode": "system",
            "status": "NEEDS_REVIEW",
            "missing_fields": ["fund_id", "fund_name", "dist_id", "total_lp"],
            "source_path": json_path,
            "raw_data": data,
        }

    def _first(*keys):
        for k in keys:
            if k in data and data[k] not in (None, ""):
                return data[k]
        return None

    fund_id = _first("fund_id", "fundId")
    fund_name = _first("fund_name", "fundName")
    dist_id = _first("dist_id", "distId", "distribution_id")
    total_lp = _first("total_lp", "lp_total", "final_lp_number", "totalLp")
    handoff_path = _first("handoff_path", "handoff", "handoff_ref")

    missing_fields = []
    if not fund_id:
        missing_fields.append("fund_id")
    if not fund_name:
        missing_fields.append("fund_name")
    if not dist_id:
        missing_fields.append("dist_id")
    if total_lp is None and not handoff_path:
        missing_fields.append("total_lp_or_handoff_path")

    return {
        "intake_mode": "system",
        "status": "NEEDS_REVIEW",
        "fund_id": fund_id,
        "fund_name": fund_name,
        "dist_id": dist_id,
        "total_lp": total_lp,
        "handoff_path": handoff_path,
        "missing_fields": missing_fields,
        "source_path": json_path,
        "raw_data": data,
    }
