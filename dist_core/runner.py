#!/usr/bin/env python3
"""
Waterfall Runner — Main orchestrator. Fund data provided at runtime.

Usage:
  python waterfall_runner.py --fund-data /path/to/fund.json --scenario sc1
  python waterfall_runner.py --fund-data /path/to/fund.json --all
  cat fund.json | python waterfall_runner.py --stdin --scenario sc1
"""
import argparse, json, os, sys
from decimal import Decimal

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

from waterfall_engine import (european_waterfall_single_class, european_waterfall_class_level,
    american_waterfall_deal, clawback_test, american_clawback_test, verify_tie_out,
    to_d, ZERO, D, round_2, to_json, per_lp_bifurcation)
from waterfall_audit import log_start, log_compute, log_verify, log_export, log_clawback, log_end
from waterfall_report import generate_json_report, generate_html_report


def run_single_class_scenario(fund_data, scenario_key):
    sc = fund_data["scenarios"][scenario_key]
    pos = fund_data.get("position", fund_data.get("position_q1_2026", {}))

    if sc.get("linked_to") and "carry_forward_from_sc2" in sc:
        cf = sc["carry_forward_from_sc2"]
        cum_prior = to_d(cf["cum_realised_proceeds"])
        lp_unreturned = to_d(cf["lp_unreturned_capital"])
        cum_am_gp = to_d(cf.get("cum_am_gp_carry", pos.get("cum_am_gp_carry", 0)))
    else:
        cum_prior = to_d(pos["total_prior_proceeds"])
        lp_unreturned = to_d(pos["lp_unreturned_capital"])
        cum_am_gp = to_d(pos.get("cum_am_gp_carry", 0))

    proceeds = to_d(sc["proceeds"]); invested = to_d(fund_data["total_invested"])

    eu = european_waterfall_single_class(
        proceeds=proceeds, lp_unreturned_capital=lp_unreturned,
        cum_prior_proceeds=cum_prior, total_invested=invested,
        pref_rate_annual=to_d(fund_data.get("preferred_return_annual","0.08")),
        gp_carry_pct=to_d(fund_data.get("gp_carry_pct","0.20")),
        lp_carry_pct=to_d(fund_data.get("lp_carry_pct","0.80")),
        gp_catchup=fund_data.get("gp_catchup",True),
        gp_catchup_rate=to_d(fund_data.get("gp_catchup_rate","0.20")),
        loss_recoupment=fund_data.get("loss_recoupment",True))

    if sc.get("linked_to"):
        prior_gate = sc.get("carry_forward_from_sc2",{}).get("gate_status")
        if prior_gate == "BLOCKED" and eu["gate_status"] == "OPEN":
            eu["gate_status"] = "REOPENED"

    am = {}
    source = sc.get("source_company")
    am_deal_state = pos.get("am_deal_state", {})
    if source and am_deal_state:
        ds = am_deal_state.get(source, {})
        di = next((d for d in fund_data.get("deals",[]) if d["name"] == source), {})
        am = american_waterfall_deal(
            deal_name=source, net_distribution=proceeds,
            lp_capital=to_d(di.get("lp_capital",0)),
            lp_cap_pref_returned=ds.get("lp_cap_pref_returned",False),
            cum_pref_distributed=to_d(ds.get("cum_pref_distributed",0)),
            catchup_satisfied=ds.get("catchup_satisfied",False),
            pref_accrued=to_d(ds.get("lp_pref_accrued",0)),
            carry_pct=to_d(fund_data.get("gp_carry_pct","0.20")))

    new_cum_am = cum_am_gp + to_d(am.get("gp_carry",0))
    am_claw = american_clawback_test(cum_eu_gp_carry=ZERO, cum_am_gp_carry=new_cum_am)
    comparison = {"eu_lp":float(eu["total_to_lp"]),"am_lp":float(am.get("lp_take_away",0)),
                  "eu_gp":float(eu["total_gp_carry"]),"am_gp":float(am.get("gp_carry",0)),
                  "cum_eu_gp_carry":0,"cum_am_gp_carry":float(new_cum_am),
                  "am_clawback_exposure":float(am_claw["am_clawback_exposure"]),
                  "am_clawback_verdict":am_claw["verdict"]}
    claw = clawback_test(eu["cum_realised_proceeds"], invested, eu["total_gp_carry"],
                         to_d(fund_data.get("gp_carry_pct","0.20")))

    return {"fund_id":fund_data.get("fund_id","unknown"),"fund_name":fund_data.get("fund_name","Unknown"),
            "scenario":scenario_key,"scenario_name":sc.get("name",scenario_key),
            "period":sc.get("period",""),"event_type":sc.get("event_type","distribution"),
            "source_company":sc.get("source_company"),"proceeds":float(proceeds),
            "european":{k:float(v) if isinstance(v,Decimal) else v for k,v in eu.items()},
            "american":{k:float(v) if isinstance(v,Decimal) else v for k,v in am.items()} if am else {},
            "comparison":comparison,
            "clawback":{k:float(v) if isinstance(v,Decimal) else v for k,v in claw.items()},
            "gate_status":eu["gate_status"],"total_distributed":float(proceeds),
            "total_lp":float(eu["total_to_lp"]),"total_gp":float(eu["total_gp_carry"]),
            "tie_out":float(eu["tie_out"]),
            "ledger_exports":{"dist_total_lp":float(eu["total_to_lp"]),
                              "carry_total_gp":float(eu["total_gp_carry"]),"gate_status":eu["gate_status"]}}


def run_multi_class_scenario(fund_data, scenario_key):
    sc = fund_data["scenarios"][scenario_key]
    total_cum = to_d(sc["total_cum_proceeds"]); invested = to_d(fund_data["total_invested"])

    classes_config = {}
    for cn, cd in fund_data["classes"].items():
        sc_cls = sc.get("expected_class_waterfall",{}).get(cn,{})
        pref = sc_cls.get("preferred_return", sc_cls.get("preferred_return_est_q3"))
        if pref is None:
            pref = cd.get("pref_accrued_q2_2026", 0)
        classes_config[cn] = {"invested_capital":cd["invested_capital"],"pro_rata_share":cd["pro_rata_share"],
                              "preferred_return":pref,"carry_gp_pct":cd["carried_interest_gp"],
                              "catchup_rate":cd["gp_catchup_rate"],"mgmt_fee_annual":cd["management_fee_annual"]}

    gate_override = sc.get("gate_check",{}).get("gate_status") if "gate_check" in sc else None
    cr = european_waterfall_class_level(total_cum, invested, classes_config,
                                        fund_data.get("loss_recoupment",True), gate_override=gate_override)
    ft = cr["fund_total"]
    claw = clawback_test(total_cum, invested, ft["gp_take_away"],
                         to_d(fund_data.get("whole_fund_carry_pct","0.20")))

    return {"fund_id":fund_data.get("fund_id","unknown"),"fund_name":fund_data.get("fund_name","Unknown"),
            "scenario":scenario_key,"scenario_name":sc.get("name",scenario_key),
            "period":sc.get("period",""),"event_type":sc.get("event_type","distribution"),
            "deal_proceeds":sc.get("deal_proceeds",{}),"total_cum_proceeds":float(total_cum),
            "class_waterfall":{"gate_status":cr["gate_status"],
                "classes":{cn:{k:float(v) if isinstance(v,Decimal) else v for k,v in cv.items()} for cn,cv in cr["classes"].items()},
                "fund_total":{k:float(v) if isinstance(v,Decimal) else v for k,v in ft.items()}},
            "clawback":{k:float(v) if isinstance(v,Decimal) else v for k,v in claw.items()},
            "gate_status":cr["gate_status"],"total_distributed":float(ft["total_distributed"]),
            "total_lp":float(ft["lp_take_away"]),"total_gp":float(ft["gp_take_away"]),
            "tie_out":float(ft["tie_out"]),
            "ledger_exports":{"dist_total_lp":float(ft["lp_take_away"]),
                              "carry_total_gp":float(ft["gp_take_away"]),"gate_status":cr["gate_status"]}}


def run_scenario(fund_data, scenario_key, output_dir=None):
    fid = fund_data.get("fund_id","unknown")
    if output_dir is None: output_dir = os.path.join(os.getcwd(),"output",fid,scenario_key)
    os.makedirs(output_dir, exist_ok=True)
    audit_path = os.path.join(output_dir,"audit","waterfall_audit.json")
    json_path = os.path.join(output_dir,"waterfall.json")
    html_path = os.path.join(output_dir,"waterfall_report.html")
    sc = fund_data["scenarios"][scenario_key]

    log_start(audit_path, fid, scenario_key, {"period":sc.get("period"),
              "proceeds":sc.get("proceeds",sc.get("total_q2_proceeds",sc.get("total_q3_proceeds")))})

    result = run_multi_class_scenario(fund_data, scenario_key) if fund_data.get("classes") else run_single_class_scenario(fund_data, scenario_key)

    log_compute(audit_path, fid, scenario_key, result.get("gate_status",""),
                {"total_lp":result["total_lp"],"total_gp":result["total_gp"]})

    tie = verify_tie_out(result["total_lp"], result["total_gp"], result["total_distributed"])
    result["verification"] = {"tie_out":tie, "all_pass":tie["pass"]}
    if not tie["pass"]:
        print(f"  ❌ HARD STOP: Tie-out failed! Variance: ${tie['variance']}")
        log_verify(audit_path, fid, scenario_key, {"tie_out":"FAIL"})
        log_end(audit_path, fid, scenario_key, "HARD_STOP", result.get("gate_status"))
        return result

    log_verify(audit_path, fid, scenario_key, {"tie_out":"PASS"})
    generate_json_report(result, json_path)
    generate_html_report(result, html_path)
    log_export(audit_path, fid, scenario_key, result["ledger_exports"], [json_path, html_path])
    log_clawback(audit_path, fid, scenario_key, result["clawback"])
    log_end(audit_path, fid, scenario_key, "COMPLETE", result.get("gate_status"))
    return result


def run_all_scenarios(fund_data, output_dir=None):
    fid = fund_data.get("fund_id","unknown"); fn = fund_data.get("fund_name","Unknown")
    results = {}; all_pass = True
    for sk in sorted(fund_data.get("scenarios",{}).keys()):
        sn = fund_data["scenarios"][sk].get("name",sk)
        print(f"\n{'='*60}\n  {fn} — {sn} ({sk})\n{'='*60}")
        od = os.path.join(output_dir,fid,sk) if output_dir else None
        r = run_scenario(fund_data, sk, od)
        g = r.get("gate_status",""); t = r.get("tie_out",0); c = r.get("clawback",{}).get("verdict","")
        print(f"  LP Take-Away:  ${r['total_lp']:>15,.2f}\n  GP Carry:      ${r['total_gp']:>15,.2f}")
        print(f"  Gate:          {g}\n  Tie-Out:       ${t:>10,.2f}  {'✅ PASS' if abs(t)<1 else '❌ FAIL'}\n  Clawback:      {c}")
        if abs(t) >= 1: all_pass = False
        results[f"{fid}_{sk}"] = r
    print(f"\n{'='*60}\n  ALL SCENARIOS: {'✅ ALL PASS' if all_pass else '❌ FAILURES DETECTED'}\n{'='*60}\n")
    return results


def main():
    p = argparse.ArgumentParser(description="Run waterfall distribution scenarios")
    p.add_argument("--fund-data", help="Path to fund data JSON file")
    p.add_argument("--stdin", action="store_true", help="Read fund data from stdin")
    p.add_argument("--scenario", choices=["sc1","sc2","sc3"], help="Scenario to run")
    p.add_argument("--all", action="store_true", help="Run all scenarios")
    p.add_argument("--output-dir", help="Custom output directory")
    p.add_argument("--lp-register", help="Path to LP register JSON (enables distribution handoff)")
    a = p.parse_args()
    if a.stdin: fd = json.load(sys.stdin)
    elif a.fund_data:
        with open(a.fund_data) as f: fd = json.load(f)
    else: p.error("Provide --fund-data or --stdin"); return

    lp_reg = None
    if a.lp_register:
        with open(a.lp_register) as f: lp_reg = json.load(f)

    if a.all: run_all_scenarios(fd, a.output_dir or os.path.join(os.getcwd(),"output"))
    elif a.scenario:
        result = run_scenario(fd, a.scenario, a.output_dir)
        print(to_json(result))
        if lp_reg:
            od = a.output_dir or os.path.join(os.getcwd(),"output",fd.get("fund_id","unknown"),a.scenario)
            hp = emit_distribution_handoff(result, lp_reg, od)
            print(f"\n  Distribution handoff: {hp}")
    else: p.error("Provide --scenario or --all")


def emit_distribution_handoff(scenario_result, lp_register, output_dir):
    """
    Emit a distribution_handoff.json that the distribution agent consumes.

    Maps waterfall engine output keys to the bifurcation input schema.
    The handoff contains everything dd-allocation-calc needs:
    class waterfall tiers, fund metadata, and LP register.

    Args:
        scenario_result: output from run_multi_class_scenario or run_single_class_scenario
        lp_register: list of LP dicts with lp_id, name, class, commitment
        output_dir: where to write the handoff JSON

    Returns:
        path to the written handoff file
    """
    os.makedirs(output_dir, exist_ok=True)
    cw = scenario_result.get("class_waterfall", {})
    classes = cw.get("classes", {})

    # Map engine output keys → bifurcation input keys
    handoff_classes = {}
    for cls_name, cls_data in classes.items():
        handoff_classes[cls_name] = {
            "commitment": cls_data["invested_capital"],
            "tier1_roc": cls_data["tier1_roc"],
            "tier2_pref": cls_data["tier2_pref"],
            "profit_gross": cls_data["profit_after_roc_pref"],
            "gp_catchup": -abs(cls_data["tier3_gp_catchup"]),
            "mgmt_fees": -abs(cls_data["tier4_mgmt_fees"]),
            "gp_carry": -abs(cls_data["carry_to_gp"]),
            "lp_carry": cls_data["carry_to_lp"],
            "lp_take_away": cls_data["lp_take_away"],
            "gp_take_away": cls_data["gp_take_away"],
        }

    handoff = {
        "handoff_type": "waterfall_to_distribution",
        "fund_id": scenario_result.get("fund_id"),
        "fund_name": scenario_result.get("fund_name"),
        "scenario": scenario_result.get("scenario"),
        "scenario_name": scenario_result.get("scenario_name"),
        "period": scenario_result.get("period"),
        "event_type": scenario_result.get("event_type", "distribution"),
        "gate_status": scenario_result.get("gate_status"),
        "total_distributed": scenario_result.get("total_distributed"),
        "total_lp": scenario_result.get("total_lp"),
        "total_gp": scenario_result.get("total_gp"),
        "class_waterfall": handoff_classes,
        "lp_register": lp_register,
        "clawback": scenario_result.get("clawback"),
    }

    path = os.path.join(output_dir, "distribution_handoff.json")
    with open(path, "w") as f:
        json.dump(handoff, f, indent=2, default=str)
    return path

if __name__ == "__main__": main()
