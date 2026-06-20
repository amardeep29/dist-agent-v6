#!/usr/bin/env python3
"""
Fixture generator — Opniscience Venture Capital Fund I.

Writes two JSON files into examples/:

  1. opniscience_fund.json        — multi-class fund definition + DD-04 scenario,
     shaped for dist_core.runner.run_multi_class_scenario /
     dist_core.waterfall.european_waterfall_class_level.

  2. opniscience_lp_register.json — 200 LPs deterministically distributed across
     the three classes so per-class commitments sum to that class's invested
     capital. A handful carry a side_letter flag (drives ILPA statements).

Fund economics
--------------
  Class A : invested $502M, 20% carry
  Class B : invested $160M, 15% carry
  Class C : invested  $50M, 10% carry
  ----------------------------------------
  Total invested              $712M
  Fund size (incl. GP commit) $720M
  DD-04 event                 $850M cumulative realization waterfall (1.19x MOIC)
                              — clears the loss-recoupment gate so real carry flows
                              (carry is computed for tie-out/clawback but never shown)

The generator is deterministic (fixed seed, integer-cent arithmetic) so the
pipeline produces identical figures on every run.
"""
import json
import os
from decimal import Decimal, ROUND_HALF_UP

HERE = os.path.dirname(os.path.abspath(__file__))

D = Decimal


def round_2(v):
    return v.quantize(D("0.01"), rounding=ROUND_HALF_UP)


# ── Fund-level economics ──────────────────────────────────────────────────────

FUND_ID = "OPNI-VCF-I"
FUND_NAME = "Opniscience Venture Capital Fund I, LP"

# invested capital per class (USD)
CLASS_INVESTED = {
    "A": D("502000000"),
    "B": D("160000000"),
    "C": D("50000000"),
}
TOTAL_INVESTED = sum(CLASS_INVESTED.values())          # $712,000,000
FUND_SIZE = D("720000000")                              # incl GP commitment

# carry / catch-up / management-fee per class
CLASS_CARRY_GP = {"A": D("0.20"), "B": D("0.15"), "C": D("0.10")}
CLASS_CATCHUP = {"A": D("0.20"), "B": D("0.15"), "C": D("0.10")}
CLASS_MGMT_FEE = {"A": D("0.02"), "B": D("0.02"), "C": D("0.02")}
# preferred return accrued to date, per class (8% style accrual, pinned)
CLASS_PREF = {
    "A": D("40160000.00"),   # ~8% of invested
    "B": D("12800000.00"),
    "C": D("4000000.00"),
}

# DD-04 cumulative realized proceeds. Set above total invested ($712M) so the
# loss-recoupment gate opens and the carry tiers actually fund — this is what
# makes the "compute GP carry but never display it" requirement meaningful.
DD04_PROCEEDS = D("850000000")   # DD-04 cumulative realization waterfall (~1.19x)


def build_fund():
    """Return the fund definition dict (runner-compatible shape)."""
    classes = {}
    for cn in ("A", "B", "C"):
        invested = CLASS_INVESTED[cn]
        pro_rata = invested / TOTAL_INVESTED
        classes[cn] = {
            "class_name": f"Class {cn}",
            "invested_capital": str(round_2(invested)),
            # pro_rata_share is the share of cumulative proceeds this class gets
            "pro_rata_share": str(pro_rata),
            "carried_interest_gp": str(CLASS_CARRY_GP[cn]),
            "gp_catchup_rate": str(CLASS_CATCHUP[cn]),
            "management_fee_annual": str(CLASS_MGMT_FEE[cn]),
            "pref_accrued_q2_2026": str(round_2(CLASS_PREF[cn])),
        }

    # DD-04 scenario — a class-level waterfall distribution event.
    expected_class_waterfall = {
        cn: {"preferred_return": str(round_2(CLASS_PREF[cn]))} for cn in ("A", "B", "C")
    }

    fund = {
        "fund_id": FUND_ID,
        "fund_name": FUND_NAME,
        "vintage": 2026,
        "currency": "USD",
        "total_invested": str(round_2(TOTAL_INVESTED)),
        "fund_size": str(round_2(FUND_SIZE)),
        "preferred_return_annual": "0.08",
        "whole_fund_carry_pct": "0.20",
        "gp_catchup": True,
        "gp_catchup_rate": "0.20",
        "loss_recoupment": True,
        "classes": classes,
        "scenarios": {
            "dd04": {
                "name": "DD-04 — Cumulative Realization Waterfall (Q2 2026)",
                "period": "Q2 2026",
                "event_type": "distribution",
                "dist_id": "DD-04",
                "total_cum_proceeds": str(round_2(DD04_PROCEEDS)),
                "deal_proceeds": {
                    "Helios AI": "470000000",
                    "Northwind Robotics": "260000000",
                    "Vanta BioWorks": "120000000",
                },
                "expected_class_waterfall": expected_class_waterfall,
            }
        },
    }
    return fund


# ── LP register — 200 LPs across the three classes ────────────────────────────

# How many LPs in each class (sums to 200).
CLASS_LP_COUNT = {"A": 120, "B": 55, "C": 25}

# Institutional-investor name stems for realistic LP names.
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


def _lp_name(global_idx):
    """Deterministic realistic institutional LP name."""
    group = STEM_GROUPS[global_idx % len(STEM_GROUPS)]
    stem = group[(global_idx // len(STEM_GROUPS)) % len(group)]
    region = REGION_PREFIX[global_idx % len(REGION_PREFIX)]
    return f"{region} {stem} {global_idx + 1:03d}"


def _split_commitments(total, n):
    """
    Deterministically split `total` (Decimal) into `n` commitments summing
    EXACTLY to total. Uses a fixed weight ramp so a few LPs are large anchors
    and the rest are smaller, then largest-remainder to absorb the rounding
    residual into the first (largest) LP.
    """
    # Deterministic weights: anchor investors heavier, long tail lighter.
    weights = []
    for i in range(n):
        # weight pattern: cycles 5,4,3,2,1 with a slow upward ramp on index
        base = 5 - (i % 5)
        ramp = 1 + (i // 25)  # every 25 LPs bump the tail slightly
        weights.append(D(base * ramp))
    wsum = sum(weights)

    raw = [total * w / wsum for w in weights]
    rounded = [round_2(r) for r in raw]
    residual = round_2(total) - sum(rounded)
    # absorb residual (typically a few cents) into the first commitment
    rounded[0] = round_2(rounded[0] + residual)
    return rounded


def build_lp_register():
    register = []
    global_idx = 0
    # Deterministic side-letter selection: ~10 LPs spread across classes.
    side_letter_global_idxs = {0, 17, 33, 58, 79, 101, 122, 140, 165, 188}

    for cn in ("A", "B", "C"):
        n = CLASS_LP_COUNT[cn]
        commitments = _split_commitments(CLASS_INVESTED[cn], n)
        for k in range(n):
            lp = {
                "lp_id": f"LP-{cn}-{k + 1:04d}",
                "name": _lp_name(global_idx),
                "class": f"Class {cn}",
                "commitment": str(commitments[k]),
                "side_letter": global_idx in side_letter_global_idxs,
            }
            register.append(lp)
            global_idx += 1
    return register


def main():
    fund = build_fund()
    register = build_lp_register()

    fund_path = os.path.join(HERE, "opniscience_fund.json")
    reg_path = os.path.join(HERE, "opniscience_lp_register.json")

    with open(fund_path, "w") as f:
        json.dump(fund, f, indent=2)
    with open(reg_path, "w") as f:
        json.dump(register, f, indent=2)

    # ── Sanity print ──
    side_count = sum(1 for lp in register if lp["side_letter"])
    print(f"Fund:           {FUND_NAME}")
    print(f"  total invested: ${TOTAL_INVESTED:,.2f}  fund size: ${FUND_SIZE:,.2f}")
    for cn in ("A", "B", "C"):
        n = CLASS_LP_COUNT[cn]
        cls_lps = [lp for lp in register if lp["class"] == f"Class {cn}"]
        s = sum(D(lp["commitment"]) for lp in cls_lps)
        print(f"  Class {cn}: {n:>3} LPs  invested ${CLASS_INVESTED[cn]:>14,.2f}  "
              f"sum(commitments) ${s:>14,.2f}  {'OK' if s == CLASS_INVESTED[cn] else 'MISMATCH'}")
    print(f"LP register:    {len(register)} LPs ({side_count} side-letter)")
    print(f"  fund  -> {fund_path}")
    print(f"  reg   -> {reg_path}")


if __name__ == "__main__":
    main()
