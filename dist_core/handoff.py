#!/usr/bin/env python3
"""
Handoff contract — schema validation + footing checks for the pushed waterfall.

This agent NEVER computes the waterfall. It starts from a completed handoff
pushed by a separate waterfall agent. Every run is gated on a handoff that:
  1. carries the full header,
  2. carries a per-class bifurcation block with EVERY tier present, and
  3. foots to the fund totals to the cent.

`validate_handoff` enforces the structural contract (shape + required keys).
`foots` enforces the arithmetic contract (class sums == fund totals) in Decimal.

Both are reader-only: they inspect a dict (already parsed from JSON) and never
mutate it, never read the network, and never compute the waterfall.
"""
from decimal import Decimal, InvalidOperation

# Header keys every handoff must carry.
HEADER_KEYS = [
    "fund_id", "fund_name", "dist_id", "deal_ref", "period", "value_date",
    "gate_status", "total_distributed", "total_lp", "total_gp",
]

# Tier keys every class block in class_waterfall must carry. A class missing
# any of these means the waterfall agent did not push a complete bifurcation,
# so the handoff is rejected (this agent must never fill the gap itself).
CLASS_TIER_KEYS = [
    "commitment", "tier1_roc", "tier2_pref", "profit_gross", "gp_catchup",
    "mgmt_fees", "gp_carry", "lp_carry", "lp_take_away", "gp_take_away",
]

# Keys every LP register entry must carry.
LP_KEYS = ["lp_id", "name", "class", "commitment", "side_letter"]


def _to_dec(val):
    """Best-effort Decimal coercion; raises on non-numeric input."""
    if isinstance(val, Decimal):
        return val
    if val is None:
        raise InvalidOperation("None is not numeric")
    return Decimal(str(val))


def validate_handoff(data):
    """
    Validate the structural contract of a pushed waterfall handoff.

    Returns {"ok": bool, "errors": [str]}.

    Checks, in order:
      - data is a dict;
      - every header key in HEADER_KEYS is present;
      - class_waterfall is a non-empty dict, and EACH class block is a dict
        carrying ALL of CLASS_TIER_KEYS (a missing tier names the class + key);
      - lp_register is a non-empty list, and each entry carries ALL of LP_KEYS.
    """
    errors = []

    if not isinstance(data, dict):
        return {"ok": False, "errors": ["handoff must be a JSON object (dict)"]}

    # Header keys.
    for key in HEADER_KEYS:
        if key not in data:
            errors.append(f"header missing required key: {key}")

    # class_waterfall: non-empty dict, each class carries every tier key.
    cw = data.get("class_waterfall")
    if not isinstance(cw, dict) or not cw:
        errors.append("class_waterfall must be a non-empty dict")
    else:
        for class_name, block in cw.items():
            if not isinstance(block, dict):
                errors.append(f"class {class_name}: block must be a dict")
                continue
            for tier in CLASS_TIER_KEYS:
                if tier not in block:
                    errors.append(
                        f"class {class_name} missing tier key: {tier}"
                    )

    # lp_register: non-empty list, each entry carries every LP key.
    reg = data.get("lp_register")
    if not isinstance(reg, list) or not reg:
        errors.append("lp_register must be a non-empty list")
    else:
        for i, entry in enumerate(reg):
            if not isinstance(entry, dict):
                errors.append(f"lp_register[{i}]: entry must be a dict")
                continue
            for key in LP_KEYS:
                if key not in entry:
                    errors.append(f"lp_register[{i}] missing key: {key}")

    return {"ok": not errors, "errors": errors}


def foots(data, tol=0.01):
    """
    Verify the arithmetic contract: class sums foot to the fund totals.

    Returns {"ok": bool, "checks": [...]}, where each check is a dict with
    name/expected/actual/diff/ok. All math is Decimal.

    Three checks:
      - Σ class.lp_take_away == total_lp
      - Σ class.gp_take_away == total_gp
      - total_lp + total_gp == total_distributed
    """
    tolerance = _to_dec(tol)
    checks = []

    cw = data.get("class_waterfall") or {}

    def _sum_class(field):
        total = Decimal("0")
        for block in cw.values():
            if isinstance(block, dict) and field in block:
                total += _to_dec(block[field])
        return total

    try:
        total_lp = _to_dec(data.get("total_lp"))
        total_gp = _to_dec(data.get("total_gp"))
        total_distributed = _to_dec(data.get("total_distributed"))

        sum_lp = _sum_class("lp_take_away")
        sum_gp = _sum_class("gp_take_away")

        for name, expected, actual in [
            ("sum_class_lp_take_away == total_lp", total_lp, sum_lp),
            ("sum_class_gp_take_away == total_gp", total_gp, sum_gp),
            ("total_lp + total_gp == total_distributed",
             total_distributed, total_lp + total_gp),
        ]:
            diff = (actual - expected).copy_abs()
            checks.append({
                "name": name,
                "expected": str(expected),
                "actual": str(actual),
                "diff": str(diff),
                "ok": diff <= tolerance,
            })
    except (InvalidOperation, TypeError) as exc:
        checks.append({
            "name": "decimal_coercion",
            "ok": False,
            "error": f"non-numeric value in handoff totals/tiers: {exc}",
        })

    return {"ok": all(c["ok"] for c in checks), "checks": checks}
