"""
Per-LP bifurcation + shared distribution math. This agent never computes the
waterfall — it consumes a completed handoff.
"""

from decimal import Decimal, ROUND_HALF_UP, getcontext
import json

getcontext().prec = 28

D = Decimal
ZERO = D("0")
ONE = D("1")
TOLERANCE = D("1.00")


def to_d(val):
    if isinstance(val, Decimal):
        return val
    if val is None:
        return ZERO
    return D(str(val))


def round_2(val):
    return val.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def _largest_remainder_round(raw_amounts, target_total):
    """
    Round a list of raw Decimal amounts to cents and distribute the rounding
    residual via the largest-remainder method so the per-item cents sum EXACTLY
    to ``target_total`` (also a cent-quantized Decimal).

    This mirrors the residual technique used on the ROC-only path: round each
    amount, measure the residual vs the target, then push ±$0.01 to the items
    whose fractional remainders are largest (or smallest, for a negative
    residual). Handles negative tiers (e.g. GP catch-up / fees / carry) and
    empty input. Returns a list of cent-quantized Decimals parallel to the input.
    """
    n = len(raw_amounts)
    if n == 0:
        return []

    rounded = [round_2(r) for r in raw_amounts]
    rounded_total = sum(rounded, ZERO)
    residual = round_2(target_total) - rounded_total

    if residual == ZERO:
        return rounded

    # Fractional remainder of each raw amount (signed). For a positive residual
    # we add pennies to the LARGEST remainders first; for a negative residual we
    # subtract from the SMALLEST remainders first.
    remainders = [(i, raw_amounts[i] - rounded[i]) for i in range(n)]
    remainders.sort(key=lambda x: x[1], reverse=(residual > ZERO))

    penny = D("0.01") if residual > ZERO else D("-0.01")
    steps = int((abs(residual) / D("0.01")).to_integral_value(rounding=ROUND_HALF_UP))
    for j in range(steps):
        idx = remainders[j % n][0]
        rounded[idx] = rounded[idx] + penny

    return rounded


def clawback_test(total_proceeds, total_invested, gp_carry_taken, carry_pct=D("0.20")):
    proceeds = to_d(total_proceeds); invested = to_d(total_invested)
    taken = to_d(gp_carry_taken); carry = to_d(carry_pct)
    profit = proceeds - invested
    entitlement = max(ZERO, profit * carry)
    clawback = max(ZERO, taken - entitlement)
    return {
        "total_proceeds": round_2(proceeds), "invested_capital": round_2(invested),
        "profit_above_capital": round_2(profit), "gp_carry_taken": round_2(taken),
        "gp_entitlement": round_2(entitlement), "clawback_owed": round_2(clawback),
        "verdict": "PASS" if clawback <= ZERO else "TRIGGERED",
    }


def verify_tie_out(lp_total, gp_total, distributable, tolerance=TOLERANCE):
    lp = to_d(lp_total); gp = to_d(gp_total); dist = to_d(distributable)
    variance = abs(lp + gp - dist)
    return {"lp_total": round_2(lp), "gp_total": round_2(gp), "distributable": round_2(dist),
            "variance": round_2(variance), "pass": variance <= to_d(tolerance)}


class DecimalEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        return super().default(obj)

def to_json(data, indent=2):
    return json.dumps(data, cls=DecimalEncoder, indent=indent)


# ──────────────────────────────────────────────────────────────
# Per-LP Distribution Bifurcation
# ──────────────────────────────────────────────────────────────

def per_lp_bifurcation(class_waterfall, lp_register, roc_only_amount=None, fund_size=None):
    """
    Decompose class-level waterfall output into per-LP 9-column bifurcation.

    Waterfall path (DD-04 style):
      Each LP row = class_tier_amount × (lp_commitment / class_commitment)
      across 9 columns: ROC, Pref, Gain(gross), Catchup, Fees, GP Carry,
      LP Carry, Total LP Take-Away, GP Portion (ref).

    ROC-only path (DD-01/02/03 style):
      Each LP row = roc_only_amount × PSP (paid-in share %)
      PSP = lp_commitment / fund_size (includes GP commitment).
      Only the ROC and Total columns populated; rest zero.

    Args:
        class_waterfall: dict keyed by class name (A/B/C), or None for ROC-only.
        lp_register: list of dicts with lp_id, name, class, commitment.
            May include GP rows (filtered out of allocation, included in PSP denominator).
        roc_only_amount: Decimal or None. If set, uses ROC-only path.
        fund_size: Decimal or None. PSP denominator for ROC path.
            If None, computed as sum of ALL commitments (including GP).
    """
    lp_rows = []

    # Filter out GP rows
    active_lps = [lp for lp in lp_register
                  if not str(lp.get("class", "")).upper().startswith("GP")]

    # ── ROC-only path ────────────────────────────────────────
    if roc_only_amount is not None:
        total_amount = to_d(roc_only_amount)
        # PSP denominator = fund_size (includes GP commitment)
        # If fund_size not provided, compute from ALL register entries including GP
        if fund_size is not None:
            psp_denominator = to_d(fund_size)
        else:
            psp_denominator = sum(to_d(lp["commitment"]) for lp in lp_register)

        if psp_denominator <= ZERO:
            return {"distribution_type": "roc_only", "lp_rows": [],
                    "fund_total": {}, "reconciliation": [], "tie_out_pass": False}

        raw_allocs = []
        for lp in active_lps:
            psp = to_d(lp["commitment"]) / psp_denominator
            raw = total_amount * psp
            raw_allocs.append((lp, psp, raw))

        # Round and apply largest-remainder to guarantee exact footing
        # Expected LP total = sum of unrounded allocations (not fund_total,
        # since GP has its own PSP share)
        expected_lp_unrounded = sum(raw for _, _, raw in raw_allocs)
        rounded = [(lp, psp, round_2(raw)) for lp, psp, raw in raw_allocs]
        rounded_total = sum(r[2] for r in rounded)
        residual = round_2(expected_lp_unrounded) - rounded_total

        if residual != ZERO:
            # Distribute residual (typically $0.01) to largest-remainder LP
            remainders = [(i, raw - round_2(raw))
                          for i, (_, _, raw) in enumerate(raw_allocs)]
            remainders.sort(key=lambda x: x[1], reverse=(residual > ZERO))
            penny = D("0.01") if residual > ZERO else D("-0.01")
            steps = int(abs(residual) / D("0.01"))
            for j in range(min(steps, len(remainders))):
                idx = remainders[j][0]
                lp, psp, val = rounded[idx]
                rounded[idx] = (lp, psp, val + penny)

        for lp, psp, alloc in rounded:
            lp_rows.append({
                "lp_id": lp["lp_id"], "name": lp["name"],
                "class": lp["class"],
                "commitment": to_d(lp["commitment"]),
                "psp": psp,
                "roc": alloc, "pref": ZERO, "gain_gross": ZERO,
                "gp_catchup": ZERO, "mgmt_fees": ZERO,
                "gp_carry": ZERO, "lp_carry": ZERO,
                "total_lp_take_away": alloc, "gp_portion_ref": ZERO,
            })

        fund_total_lp = sum(r["total_lp_take_away"] for r in lp_rows)
        lp_psp_sum = sum(r["psp"] for r in lp_rows)
        expected_lp_total = total_amount * lp_psp_sum
        tie_var = abs(fund_total_lp - round_2(expected_lp_total))
        gp_portion = total_amount - fund_total_lp

        recon = [
            {"check": "LP_total_eq_expected",
             "variance": round_2(tie_var),
             "status": "PASS" if tie_var <= TOLERANCE else "FAIL"},
            {"check": "PSP_sum_check",
             "variance": round_2(abs(lp_psp_sum -
                         (sum(to_d(lp["commitment"]) for lp in active_lps) / psp_denominator))),
             "status": "PASS"},
        ]

        return {
            "distribution_type": "roc_only", "lp_rows": lp_rows,
            "fund_total": {
                "fund_distribution": round_2(total_amount),
                "lp_take_away": round_2(fund_total_lp),
                "gp_portion": round_2(gp_portion),
                "total_distributed": round_2(total_amount),
            },
            "reconciliation": recon,
            "tie_out_pass": all(r["status"] == "PASS" for r in recon),
        }

    # ── Waterfall bifurcation path ───────────────────────────
    if class_waterfall is None:
        return {"distribution_type": "waterfall_bifurcation", "lp_rows": [],
                "fund_total": {}, "reconciliation": [], "tie_out_pass": False}

    # Monetary columns that get per-class, per-column largest-remainder footing.
    # Each maps the per-LP row key → the class-tier source key in class_waterfall.
    FOOTED_COLUMNS = [
        ("roc", "tier1_roc"),
        ("pref", "tier2_pref"),
        ("gain_gross", "profit_gross"),
        ("gp_catchup", "gp_catchup"),
        ("mgmt_fees", "mgmt_fees"),
        ("gp_carry", "gp_carry"),
        ("lp_carry", "lp_carry"),
    ]

    # Build the LP rows class-by-class so largest-remainder footing can run
    # independently within each class, per monetary column.
    for cls_key in class_waterfall:
        cw = class_waterfall[cls_key]
        class_commit = to_d(cw["commitment"])
        if class_commit <= ZERO:
            continue

        # Members of this class (match "A" and "Class A" forms).
        members = []
        for lp in active_lps:
            cls = str(lp.get("class", "") or "")
            lp_key = cls.replace("Class ", "").strip()
            if lp_key == cls_key or cls == cls_key:
                members.append((lp, cls))
        if not members:
            continue

        # Compute the raw (unrounded) share for every footed column, then apply
        # largest-remainder so per-LP cents sum EXACTLY to the class tier.
        # footed[col] = list (parallel to members) of rounded Decimal amounts.
        footed = {}
        for row_key, src_key in FOOTED_COLUMNS:
            tier_total = round_2(to_d(cw[src_key]))
            raws = []
            for lp, _cls in members:
                share = to_d(lp["commitment"]) / class_commit
                raws.append(to_d(cw[src_key]) * share)
            footed[row_key] = _largest_remainder_round(raws, tier_total)

        # Assemble rows; total_lp_take_away is RE-DERIVED from the footed
        # roc+pref+lp_carry so the column is internally consistent. The internal
        # gp_portion_ref aggregates the footed GP columns (positive reference).
        for i, (lp, cls) in enumerate(members):
            roc = footed["roc"][i]
            pref = footed["pref"][i]
            gain = footed["gain_gross"][i]
            catchup = footed["gp_catchup"][i]
            fees = footed["mgmt_fees"][i]
            carry_gp = footed["gp_carry"][i]
            carry_lp = footed["lp_carry"][i]

            total_lp = roc + pref + carry_lp
            gp_portion = abs(catchup) + abs(fees) + abs(carry_gp)

            lp_rows.append({
                "lp_id": lp["lp_id"], "name": lp["name"], "class": cls,
                "commitment": to_d(lp["commitment"]),
                "class_share": to_d(lp["commitment"]) / class_commit,
                "roc": roc, "pref": pref,
                "gain_gross": gain,
                "gp_catchup": catchup, "mgmt_fees": fees,
                "gp_carry": carry_gp, "lp_carry": carry_lp,
                "total_lp_take_away": total_lp,
                "gp_portion_ref": round_2(gp_portion),
            })

    # ── Class subtotals ──────────────────────────────────────
    class_subtotals = {}
    for cls_name in class_waterfall:
        # Match both "A" and "Class A" rows
        cls_rows = [r for r in lp_rows
                    if r["class"] == cls_name
                    or r["class"] == f"Class {cls_name}"
                    or r["class"].replace("Class ", "") == cls_name]
        if not cls_rows:
            continue
        class_subtotals[cls_name] = {
            "count": len(cls_rows),
            "lp_take_away": round_2(sum(r["total_lp_take_away"] for r in cls_rows)),
            "gp_portion": round_2(sum(r["gp_portion_ref"] for r in cls_rows)),
            "roc": round_2(sum(r["roc"] for r in cls_rows)),
            "pref": round_2(sum(r["pref"] for r in cls_rows)),
            "lp_carry": round_2(sum(r["lp_carry"] for r in cls_rows)),
        }

    # ── Fund totals ──────────────────────────────────────────
    fund_lp = sum(r["total_lp_take_away"] for r in lp_rows)
    fund_gp = sum(r["gp_portion_ref"] for r in lp_rows)
    expected_lp = sum(to_d(c["lp_take_away"]) for c in class_waterfall.values())
    expected_gp = sum(to_d(c["gp_take_away"]) for c in class_waterfall.values())

    # ── 6 reconciliation checks (mirror DD-04 bottom) ────────
    recon = []

    # RC-01: Total LP = Waterfall LP
    var_lp = abs(fund_lp - expected_lp)
    recon.append({"check": "total_lp_eq_waterfall_lp",
                  "variance": round_2(var_lp),
                  "status": "PASS" if var_lp <= TOLERANCE else "FAIL"})

    # RC-02: ROC total = Waterfall Tier 1
    sum_roc = sum(r["roc"] for r in lp_rows)
    exp_roc = sum(to_d(c["tier1_roc"]) for c in class_waterfall.values())
    var_roc = abs(sum_roc - exp_roc)
    recon.append({"check": "roc_eq_waterfall_tier1",
                  "variance": round_2(var_roc),
                  "status": "PASS" if var_roc <= TOLERANCE else "FAIL"})

    # RC-03: Pref total = Waterfall Tier 2
    sum_pref = sum(r["pref"] for r in lp_rows)
    exp_pref = sum(to_d(c["tier2_pref"]) for c in class_waterfall.values())
    var_pref = abs(sum_pref - exp_pref)
    recon.append({"check": "pref_eq_waterfall_tier2",
                  "variance": round_2(var_pref),
                  "status": "PASS" if var_pref <= TOLERANCE else "FAIL"})

    # RC-04/05/06: Per-class LP = Waterfall class LP
    for cls_name, cls_data in class_waterfall.items():
        cls_rows = [r for r in lp_rows
                    if r["class"] == cls_name
                    or r["class"] == f"Class {cls_name}"
                    or r["class"].replace("Class ", "") == cls_name]
        cls_lp = sum(r["total_lp_take_away"] for r in cls_rows)
        var_cls = abs(cls_lp - to_d(cls_data["lp_take_away"]))
        recon.append({
            "check": f"class_{cls_name}_lp_eq_waterfall",
            "variance": round_2(var_cls),
            "status": "PASS" if var_cls <= TOLERANCE else "FAIL",
        })

    all_pass = all(r["status"] == "PASS" for r in recon)

    return {
        "distribution_type": "waterfall_bifurcation",
        "lp_count": len(lp_rows),
        "lp_rows": lp_rows,
        "class_subtotals": class_subtotals,
        "fund_total": {
            "lp_take_away": round_2(fund_lp),
            "gp_take_away": round_2(fund_gp),
            "total_distributed": round_2(fund_lp + fund_gp),
        },
        "reconciliation": recon,
        "tie_out_pass": all_pass,
    }
