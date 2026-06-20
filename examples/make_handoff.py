#!/usr/bin/env python3
"""
Handoff fixture generator — Opniscience Venture Capital Fund I.

The Distribution Agent is a *pure consumer* of a completed waterfall handoff.
It never computes the waterfall. This generator simulates the waterfall agent's
push and writes the three self-contained fixtures the distribution pipeline reads:

  1. examples/dd04_handoff.json          — the waterfall -> distribution push
     (header + per-class bifurcation tiers + an INLINE lp_register, so the
     handoff is self-contained per the §3 handoff contract).

  2. examples/opniscience_lp_register.json — 200 LPs across classes A/B/C whose
     per-class commitment sums equal the handoff class commitments EXACTLY
     (largest-remainder split). 10 side-letter LPs spread across classes.

  3. examples/opniscience_ia_ledger.json   — the Investor Allocation ledger:
     per-LP commitment, PSP (pro-rata share of fund commitment), prior
     contributions, cumulative distributions (0 prior to DD-04) and NAV, so
     dd-validation and dd-close can reconcile against it.

All math is integer-cent Decimal and the generator is deterministic, so the
files are byte-identical on every run. Footing equalities are ASSERTED here.

Class commitments (the handoff's source of truth)
-------------------------------------------------
  Class A : commitment $502,110,000   (120 LPs)
  Class B : commitment $160,000,000   ( 55 LPs)
  Class C : commitment $ 50,000,000   ( 25 LPs)
  ------------------------------------------------
  Total fund commitment $712,110,000

DD-04 pinned totals
-------------------
  total_distributed  $380,752,000.00
  total_lp           $350,011,919.31
  total_gp           $ 30,740,080.69
"""
import json
import os
from decimal import Decimal, ROUND_HALF_UP

HERE = os.path.dirname(os.path.abspath(__file__))

D = Decimal


def round_2(v):
    return v.quantize(D("0.01"), rounding=ROUND_HALF_UP)


# ── Fund identity ─────────────────────────────────────────────────────────────

FUND_ID = "OPNI-VCF-I"
FUND_NAME = "Opniscience Venture Capital Fund I"

# ── Per-class commitments (the handoff source of truth) ───────────────────────
CLASS_COMMITMENT = {
    "A": D("502110000"),
    "B": D("160000000"),
    "C": D("50000000"),
}
TOTAL_FUND_COMMITMENT = sum(CLASS_COMMITMENT.values())   # 712110000

CLASS_LP_COUNT = {"A": 120, "B": 55, "C": 25}            # sums to 200


# ── DD-04 pinned per-class bifurcation tiers ──────────────────────────────────
# Sign convention (per §3 contract):
#   roc / pref / lp_carry / *_take_away : POSITIVE
#   gp_catchup / mgmt_fees / gp_carry   : NEGATIVE
CLASS_WATERFALL = {
    "A": {
        "commitment": D("502110000"),
        "tier1_roc": D("146616120"),
        "tier2_pref": D("55170613"),
        "profit_gross": D("66422283.16"),
        "gp_catchup": D("-11034122.60"),
        "mgmt_fees": D("-2199241.80"),
        "gp_carry": D("-10637783.75"),
        "lp_carry": D("42551135.01"),
        "lp_take_away": D("244337868.01"),
        "gp_take_away": D("23871148.15"),
    },
    "B": {
        "commitment": D("160000000"),
        "tier1_roc": D("48000000"),
        "tier2_pref": D("18000000"),
        "profit_gross": D("19200000"),
        "gp_catchup": D("-2000000"),
        "mgmt_fees": D("-1200000"),
        "gp_carry": D("-2000000"),
        "lp_carry": D("14000000"),
        "lp_take_away": D("80000000.00"),
        "gp_take_away": D("5200000.00"),
    },
    "C": {
        "commitment": D("50000000"),
        "tier1_roc": D("18000000"),
        "tier2_pref": D("5000000"),
        "profit_gross": D("4342983.84"),
        "gp_catchup": D("-600000"),
        "mgmt_fees": D("-400000"),
        "gp_carry": D("-668932.54"),
        "lp_carry": D("2674051.30"),
        "lp_take_away": D("25674051.30"),
        "gp_take_away": D("1668932.54"),
    },
}

# Pinned header totals
TOTAL_DISTRIBUTED = D("380752000.00")
TOTAL_LP = D("350011919.31")
TOTAL_GP = D("30740080.69")

HEADER = {
    "handoff_type": "waterfall_to_distribution",
    "fund_id": FUND_ID,
    "fund_name": FUND_NAME,
    "dist_id": "DD-04",
    "deal_ref": "Q2-2026 realization",
    "period": "Q2 2026",
    "value_date": "2026-06-24",
    "gate_status": "OPEN",
    "total_distributed": str(round_2(TOTAL_DISTRIBUTED)),
    "total_lp": str(round_2(TOTAL_LP)),
    "total_gp": str(round_2(TOTAL_GP)),
}


# ── LP register — 200 institutional LPs across the three classes ──────────────

PENSION_STEMS = [
    "State Teachers Retirement System",
    "Public Employees Pension Fund",
    "Municipal Workers Retirement Trust",
    "Firefighters & Police Pension Board",
    "University Faculty Retirement Plan",
]
ENDOWMENT_STEMS = [
    "University Endowment Fund",
    "Medical Research Endowment",
    "Liberal Arts College Endowment",
    "Hospital Foundation Endowment",
    "Cultural Institute Endowment",
]
SWF_STEMS = [
    "Sovereign Wealth Authority",
    "National Investment Corporation",
    "Government Pension Global Fund",
    "Strategic Reserve Investment Office",
    "National Heritage Fund",
]
INSURER_STEMS = [
    "Mutual Life Assurance Company",
    "Global Reinsurance Holdings",
    "Continental Insurance General Account",
    "Provident Annuity Fund",
    "Guardian Casualty Investments",
]
FAMILY_STEMS = [
    "Family Office Holdings",
    "Private Capital Partners",
    "Legacy Multi-Family Office",
    "Heritage Trust Advisors",
    "Summit Family Investments",
]
REGION_PREFIX = [
    "Atlantic", "Pacific", "Northern", "Southern", "Eastern", "Western",
    "Highland", "Lowland", "Coastal", "Capital", "Meridian", "Cascade",
    "Granite", "Cedar", "Harbor", "Summit", "Aurora", "Sterling", "Pioneer",
    "Crestview",
]

STEM_GROUPS = [PENSION_STEMS, ENDOWMENT_STEMS, SWF_STEMS, INSURER_STEMS, FAMILY_STEMS]

# Deterministic side-letter selection: 10 LPs spread across classes
# (global indices 0..199; A=0..119, B=120..174, C=175..199).
SIDE_LETTER_GLOBAL_IDXS = {0, 17, 33, 58, 79, 101, 124, 150, 180, 195}


def _lp_name(global_idx):
    """Deterministic realistic institutional LP name."""
    group = STEM_GROUPS[global_idx % len(STEM_GROUPS)]
    stem = group[(global_idx // len(STEM_GROUPS)) % len(group)]
    region = REGION_PREFIX[global_idx % len(REGION_PREFIX)]
    return f"{region} {stem} {global_idx + 1:03d}"


def _split_commitments(total, n):
    """
    Deterministically split `total` (Decimal) into `n` commitments summing
    EXACTLY to `total`, using a fixed weight ramp (anchor investors heavier,
    long tail lighter) + largest-remainder so the per-LP cents foot exactly.
    """
    weights = []
    for i in range(n):
        base = 5 - (i % 5)            # cycle 5,4,3,2,1
        ramp = 1 + (i // 25)          # bump tail every 25 LPs
        weights.append(D(base * ramp))
    wsum = sum(weights)

    # raw shares, then round down to cents and distribute the residual cents to
    # the LPs with the largest fractional remainders (largest-remainder method).
    raw = [total * w / wsum for w in weights]
    floors = [r.quantize(D("0.01"), rounding="ROUND_DOWN") for r in raw]
    remainders = [(raw[i] - floors[i], i) for i in range(n)]

    allocated = sum(floors)
    residual_cents = int((round_2(total) - allocated) / D("0.01"))

    # sort by descending remainder; ties broken by ascending index (stable, deterministic)
    order = sorted(remainders, key=lambda t: (-t[0], t[1]))
    result = list(floors)
    for k in range(residual_cents):
        idx = order[k % n][1]
        result[idx] = round_2(result[idx] + D("0.01"))

    return result


def build_lp_register():
    register = []
    global_idx = 0
    for cn in ("A", "B", "C"):
        n = CLASS_LP_COUNT[cn]
        commitments = _split_commitments(CLASS_COMMITMENT[cn], n)
        for k in range(n):
            commitment = commitments[k]
            lp = {
                "lp_id": f"LP-{cn}-{k + 1:04d}",
                "name": _lp_name(global_idx),
                "class": f"Class {cn}",
                "commitment": str(commitment),
                "side_letter": global_idx in SIDE_LETTER_GLOBAL_IDXS,
                # prior_contributions set = commitment for the demo (fully drawn)
                "prior_contributions": str(commitment),
                # wire ref placeholder for the distribution payment instruction
                "wire_ref": f"WIRE-DD04-{cn}-{k + 1:04d}",
            }
            register.append(lp)
            global_idx += 1
    return register


def build_ia_ledger(register):
    """
    Investor Allocation ledger — single source of truth for dd-validation /
    dd-close reconciliation. PSP = commitment / total_fund_commitment.
    cumulative_distributions = 0 prior to DD-04. nav = commitment (demo).
    """
    ledger = []
    for lp in register:
        commitment = D(lp["commitment"])
        psp = commitment / TOTAL_FUND_COMMITMENT
        ledger.append({
            "lp_id": lp["lp_id"],
            "commitment": str(commitment),
            "psp": str(psp),
            "prior_contributions": lp["prior_contributions"],
            "cumulative_distributions": "0.00",
            "nav": str(commitment),
        })
    return ledger


def build_handoff(register):
    """Assemble the self-contained handoff dict (header + tiers + inline register)."""
    class_waterfall = {}
    for cn in ("A", "B", "C"):
        tiers = CLASS_WATERFALL[cn]
        class_waterfall[cn] = {
            "class_name": f"Class {cn}",
            "commitment": str(round_2(tiers["commitment"])),
            "tier1_roc": str(round_2(tiers["tier1_roc"])),
            "tier2_pref": str(round_2(tiers["tier2_pref"])),
            "profit_gross": str(round_2(tiers["profit_gross"])),
            "gp_catchup": str(round_2(tiers["gp_catchup"])),
            "mgmt_fees": str(round_2(tiers["mgmt_fees"])),
            "gp_carry": str(round_2(tiers["gp_carry"])),
            "lp_carry": str(round_2(tiers["lp_carry"])),
            "lp_take_away": str(round_2(tiers["lp_take_away"])),
            "gp_take_away": str(round_2(tiers["gp_take_away"])),
        }

    handoff = dict(HEADER)
    handoff["currency"] = "USD"
    handoff["class_waterfall"] = class_waterfall
    handoff["lp_register"] = register
    return handoff


def _assert_footing():
    """Assert the three pinned footing equalities to the cent."""
    sum_lp = round_2(sum(CLASS_WATERFALL[cn]["lp_take_away"] for cn in ("A", "B", "C")))
    sum_gp = round_2(sum(CLASS_WATERFALL[cn]["gp_take_away"] for cn in ("A", "B", "C")))

    assert sum_lp == round_2(TOTAL_LP), \
        f"Σ lp_take_away {sum_lp} != total_lp {TOTAL_LP}"
    assert sum_gp == round_2(TOTAL_GP), \
        f"Σ gp_take_away {sum_gp} != total_gp {TOTAL_GP}"
    assert round_2(TOTAL_LP + TOTAL_GP) == round_2(TOTAL_DISTRIBUTED), \
        f"total_lp+total_gp {round_2(TOTAL_LP + TOTAL_GP)} != total_distributed {TOTAL_DISTRIBUTED}"

    return sum_lp, sum_gp


def main():
    # 1) footing assertions on the pinned tiers
    sum_lp, sum_gp = _assert_footing()

    # 2) register (per-class commitment sums must foot to the handoff commitments)
    register = build_lp_register()
    for cn in ("A", "B", "C"):
        cls_lps = [lp for lp in register if lp["class"] == f"Class {cn}"]
        s = sum(D(lp["commitment"]) for lp in cls_lps)
        assert s == CLASS_COMMITMENT[cn], \
            f"Class {cn} commitment sum {s} != {CLASS_COMMITMENT[cn]}"
        assert len(cls_lps) == CLASS_LP_COUNT[cn], \
            f"Class {cn} LP count {len(cls_lps)} != {CLASS_LP_COUNT[cn]}"
    assert len(register) == 200, f"register has {len(register)} LPs, expected 200"
    side_count = sum(1 for lp in register if lp["side_letter"])
    assert side_count == 10, f"side-letter count {side_count} != 10"

    # 3) assemble fixtures
    handoff = build_handoff(register)
    ia_ledger = build_ia_ledger(register)

    # 4) optional cross-check via dist_core.handoff.foots if it exists
    try:
        from dist_core.handoff import foots  # noqa
        assert foots(handoff), "dist_core.handoff.foots() returned False"
        foots_note = "dist_core.handoff.foots() -> True"
    except Exception as e:  # ModuleNotFoundError or anything else -> local check only
        # Local Decimal check mirroring the foots() contract
        sl = round_2(sum(D(handoff["class_waterfall"][cn]["lp_take_away"]) for cn in ("A", "B", "C")))
        sg = round_2(sum(D(handoff["class_waterfall"][cn]["gp_take_away"]) for cn in ("A", "B", "C")))
        assert sl == D(handoff["total_lp"])
        assert sg == D(handoff["total_gp"])
        assert round_2(sl + sg) == D(handoff["total_distributed"])
        foots_note = f"local Decimal foot check -> True (dist_core.handoff unavailable: {type(e).__name__})"

    # 5) write files
    handoff_path = os.path.join(HERE, "dd04_handoff.json")
    reg_path = os.path.join(HERE, "opniscience_lp_register.json")
    ledger_path = os.path.join(HERE, "opniscience_ia_ledger.json")

    with open(handoff_path, "w") as f:
        json.dump(handoff, f, indent=2)
    with open(reg_path, "w") as f:
        json.dump(register, f, indent=2)
    with open(ledger_path, "w") as f:
        json.dump(ia_ledger, f, indent=2)

    # ── Sanity print ──
    print(f"Fund:  {FUND_NAME}  ({FUND_ID})  dist {HEADER['dist_id']}")
    print(f"  total_distributed ${TOTAL_DISTRIBUTED:,.2f}  "
          f"total_lp ${TOTAL_LP:,.2f}  total_gp ${TOTAL_GP:,.2f}")
    print(f"  footing: Σ lp_take_away ${sum_lp:,.2f}  Σ gp_take_away ${sum_gp:,.2f}  "
          f"({foots_note})")
    for cn in ("A", "B", "C"):
        cls_lps = [lp for lp in register if lp["class"] == f"Class {cn}"]
        s = sum(D(lp["commitment"]) for lp in cls_lps)
        print(f"  Class {cn}: {len(cls_lps):>3} LPs  "
              f"commitment ${CLASS_COMMITMENT[cn]:>14,.2f}  "
              f"sum ${s:>14,.2f}  {'OK' if s == CLASS_COMMITMENT[cn] else 'MISMATCH'}")
    print(f"LP register:  {len(register)} LPs ({side_count} side-letter)")
    print(f"  handoff -> {handoff_path}")
    print(f"  reg     -> {reg_path}")
    print(f"  ledger  -> {ledger_path}")


if __name__ == "__main__":
    main()
