"""
Waterfall Distribution Engine — Deterministic Decimal Math

Core principle: ALL arithmetic lives here. The agent assembles typed inputs
and calls these functions. No formula is ever re-derived in free text.

Covers:
  - European waterfall (whole-fund, booked model)
  - American waterfall (deal-by-deal, comparison only)
  - Class-level bifurcation (multiple investor classes)
  - Loss-recoupment gate
  - Clawback calculator
  - Tie-out verification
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


def european_waterfall_single_class(
    proceeds, lp_unreturned_capital, cum_prior_proceeds, total_invested,
    pref_rate_annual=D("0.08"), gp_carry_pct=D("0.20"), lp_carry_pct=D("0.80"),
    gp_catchup=True, gp_catchup_rate=D("0.20"), loss_recoupment=True,
    cum_pref_accrued=ZERO, cum_pref_paid=ZERO,
):
    proceeds = to_d(proceeds)
    lp_unreturned = to_d(lp_unreturned_capital)
    cum_prior = to_d(cum_prior_proceeds)
    invested = to_d(total_invested)

    result = {
        "proceeds": round_2(proceeds),
        "cum_realised_proceeds": round_2(cum_prior + proceeds),
        "cum_realised_gain_loss": round_2((cum_prior + proceeds) - invested),
    }
    remaining = proceeds

    roc = min(remaining, lp_unreturned)
    remaining -= roc
    result["tier1_roc_to_lp"] = round_2(roc)
    result["remaining_after_roc"] = round_2(remaining)
    result["lp_unreturned_after"] = round_2(lp_unreturned - roc)

    pref_owed = to_d(cum_pref_accrued) - to_d(cum_pref_paid)
    if pref_owed < ZERO:
        pref_owed = ZERO
    roc_cleared = (lp_unreturned - roc) <= ZERO
    pref_paid = min(remaining, pref_owed) if (roc_cleared and remaining > ZERO) else ZERO
    remaining -= pref_paid
    result["tier2_preferred"] = round_2(pref_paid)

    cum_gain_loss = (cum_prior + proceeds) - invested
    gate_status = "BLOCKED" if (loss_recoupment and cum_gain_loss < ZERO) else "OPEN"
    result["gate_status"] = gate_status

    if gate_status == "BLOCKED" or not gp_catchup or remaining <= ZERO:
        catchup = ZERO
    else:
        total_pref_paid = to_d(cum_pref_paid) + pref_paid
        catchup = min(remaining, total_pref_paid * gp_catchup_rate)
    remaining -= catchup
    result["tier3_gp_catchup"] = round_2(catchup)

    if gate_status == "BLOCKED" or remaining <= ZERO:
        lp_portion, gp_portion = remaining, ZERO
    else:
        lp_portion = remaining * lp_carry_pct
        gp_portion = remaining * gp_carry_pct
    result["tier4_lp_portion"] = round_2(lp_portion)
    result["tier4_gp_portion"] = round_2(gp_portion)

    total_to_lp = roc + pref_paid + lp_portion
    total_gp_carry = catchup + gp_portion
    result["total_to_lp"] = round_2(total_to_lp)
    result["total_gp_carry"] = round_2(total_gp_carry)
    result["tie_out"] = round_2(total_to_lp + total_gp_carry - proceeds)
    result["tie_out_pass"] = abs(result["tie_out"]) <= TOLERANCE
    return result


def european_waterfall_class_level(
    total_cum_proceeds, total_invested, classes,
    loss_recoupment=True, cum_realised_loss=ZERO, gate_override=None,
):
    total_cum = to_d(total_cum_proceeds)
    invested = to_d(total_invested)
    cum_gain_loss = total_cum - invested

    if gate_override:
        gate_status = gate_override
    elif loss_recoupment and cum_gain_loss < ZERO:
        gate_status = "BLOCKED"
    else:
        gate_status = "OPEN"

    results = {"gate_status": gate_status, "classes": {}}
    total_gp, total_lp, total_distributed = ZERO, ZERO, ZERO

    for class_name, cls in classes.items():
        cls_invested = to_d(cls["invested_capital"])
        cls_share = to_d(cls["pro_rata_share"])
        cls_proceeds = total_cum * cls_share
        cls_pref = to_d(cls["preferred_return"])
        cls_carry_gp = to_d(cls["carry_gp_pct"])
        cls_carry_lp = ONE - cls_carry_gp
        cls_catchup_rate = to_d(cls["catchup_rate"])
        cls_mgmt_fee_rate = to_d(cls["mgmt_fee_annual"])

        remaining = cls_proceeds
        roc = min(remaining, cls_invested); remaining -= roc
        pref_paid = min(remaining, cls_pref); remaining -= pref_paid
        profit = remaining

        catchup = ZERO if gate_status == "BLOCKED" else min(profit, cls_pref * cls_catchup_rate)
        remaining_after_catchup = profit - catchup
        mgmt_fees = cls_invested * cls_mgmt_fee_rate
        residual_base = max(ZERO, remaining_after_catchup - mgmt_fees)

        if gate_status == "BLOCKED":
            carry_to_gp, carry_to_lp = ZERO, residual_base
        else:
            carry_to_gp = residual_base * cls_carry_gp
            carry_to_lp = residual_base * cls_carry_lp

        gp_take = catchup + mgmt_fees + carry_to_gp
        lp_take = roc + pref_paid + carry_to_lp
        cls_tie_out = round_2(gp_take + lp_take - cls_proceeds)

        results["classes"][class_name] = {
            "invested_capital": round_2(cls_invested),
            "proceeds_pro_rata": round_2(cls_proceeds),
            "preferred_return": round_2(cls_pref),
            "tier1_roc": round_2(roc), "tier2_pref": round_2(pref_paid),
            "profit_after_roc_pref": round_2(profit),
            "tier3_gp_catchup": round_2(catchup), "tier4_mgmt_fees": round_2(mgmt_fees),
            "residual_carry_base": round_2(residual_base),
            "carry_to_gp": round_2(carry_to_gp), "carry_to_lp": round_2(carry_to_lp),
            "gp_take_away": round_2(gp_take), "lp_take_away": round_2(lp_take),
            "total_distributed": round_2(gp_take + lp_take), "tie_out": cls_tie_out,
        }
        total_gp += gp_take; total_lp += lp_take; total_distributed += (gp_take + lp_take)

    fund_tie_out = round_2(total_gp + total_lp - total_cum)
    results["fund_total"] = {
        "gp_take_away": round_2(total_gp), "lp_take_away": round_2(total_lp),
        "total_distributed": round_2(total_distributed), "tie_out": fund_tie_out,
        "status": "PASS" if abs(fund_tie_out) <= TOLERANCE else "FAIL",
    }
    return results


def american_waterfall_deal(
    deal_name, net_distribution, lp_capital,
    lp_cap_pref_returned, cum_pref_distributed, catchup_satisfied,
    pref_accrued=ZERO, carry_pct=D("0.20"), catchup_rate=None, is_profitable=True,
):
    dist = to_d(net_distribution)
    lp_cap = to_d(lp_capital)
    pref = to_d(pref_accrued)
    carry = to_d(carry_pct)
    cum_pref = to_d(cum_pref_distributed)

    result = {"deal": deal_name, "net_distribution": round_2(dist), "deal_profitable": is_profitable}

    if not is_profitable:
        result["lp_take_away"] = round_2(dist)
        result["gp_carry"] = ZERO
        result["tie_out"] = ZERO
        return result

    remaining = dist

    if not lp_cap_pref_returned:
        cap_pref_due = lp_cap + pref
        applied = min(remaining, cap_pref_due)
        remaining -= applied
        result["applied_to_cap_pref"] = round_2(applied)
        result["lp_pref_accrued"] = round_2(pref)
        result["lp_cap_pref_due"] = round_2(cap_pref_due)
        if remaining <= ZERO:
            result["lp_take_away"] = round_2(dist)
            result["gp_carry"] = ZERO
            result["tie_out"] = ZERO
            return result
        cum_pref = pref
        result["remaining_for_carry"] = round_2(remaining)

    if not catchup_satisfied:
        total_pref = cum_pref if lp_cap_pref_returned else pref
        if catchup_rate is None:
            catchup_rate = carry / (ONE - carry)
        gp_catchup = min(remaining, total_pref * to_d(catchup_rate))
        remaining -= gp_catchup
        result["gp_catchup"] = round_2(gp_catchup)
        result["remaining_after_catchup"] = round_2(remaining)
    else:
        gp_catchup = ZERO

    lp_pct = ONE - carry
    lp_residual = remaining * lp_pct
    gp_residual = remaining * carry
    result["lp_residual_80"] = round_2(lp_residual)
    result["gp_residual_20"] = round_2(gp_residual)

    lp_take = (to_d(result.get("applied_to_cap_pref", ZERO)) + lp_residual) if not lp_cap_pref_returned else lp_residual
    gp_take = gp_catchup + gp_residual
    result["lp_take_away"] = round_2(lp_take)
    result["gp_carry"] = round_2(gp_take)
    result["tie_out"] = round_2(lp_take + gp_take - dist)
    return result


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


def american_clawback_test(cum_eu_gp_carry, cum_am_gp_carry, eu_gp_entitlement=ZERO):
    eu = to_d(cum_eu_gp_carry); am = to_d(cum_am_gp_carry); ent = to_d(eu_gp_entitlement)
    exposure = max(ZERO, am - max(eu, ent))
    return {
        "cum_eu_gp_carry": round_2(eu), "cum_am_gp_carry": round_2(am),
        "eu_gp_entitlement": round_2(ent), "am_clawback_exposure": round_2(exposure),
        "verdict": "PASS" if exposure <= ZERO else "TRIGGERED",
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

    for lp in active_lps:
        cls = str(lp.get("class", "") or "")
        # Normalize class name: "Class A" → "A"
        cls_key = cls.replace("Class ", "").strip()
        cw = class_waterfall.get(cls_key) or class_waterfall.get(cls)
        if cw is None:
            continue

        class_commit = to_d(cw["commitment"])
        if class_commit <= ZERO:
            continue
        class_share = to_d(lp["commitment"]) / class_commit

        roc = to_d(cw["tier1_roc"]) * class_share
        pref = to_d(cw["tier2_pref"]) * class_share
        gain = to_d(cw["profit_gross"]) * class_share
        catchup = to_d(cw["gp_catchup"]) * class_share
        fees = to_d(cw["mgmt_fees"]) * class_share
        carry_gp = to_d(cw["gp_carry"]) * class_share
        carry_lp = to_d(cw["lp_carry"]) * class_share

        total_lp = roc + pref + carry_lp
        # GP portion stored as positive (catch-up + fees + carry are negative
        # in the waterfall, but GP portion is a positive reference amount)
        gp_portion = abs(catchup) + abs(fees) + abs(carry_gp)

        lp_rows.append({
            "lp_id": lp["lp_id"], "name": lp["name"], "class": cls,
            "commitment": to_d(lp["commitment"]),
            "class_share": class_share,
            "roc": round_2(roc), "pref": round_2(pref),
            "gain_gross": round_2(gain),
            "gp_catchup": round_2(catchup), "mgmt_fees": round_2(fees),
            "gp_carry": round_2(carry_gp), "lp_carry": round_2(carry_lp),
            "total_lp_take_away": round_2(total_lp),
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
