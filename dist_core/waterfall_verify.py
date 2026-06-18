#!/usr/bin/env python3
"""
Waterfall Verification — Compare engine outputs against expected values.
Usage: python waterfall_verify.py --fund-data /path/to/fund.json --tolerance 1.00
"""
import argparse, json, os, sys
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)
TOLERANCE = 1.00

def compare(label, actual, expected, tol=TOLERANCE):
    if expected is None or actual is None: return True, 0, "skipped"
    if isinstance(expected, str): ok = str(actual)==expected; return ok, 0, f"actual={actual} expected={expected}"
    try:
        a,e = float(actual), float(expected); d = abs(a-e)
        return d<=tol, d, f"actual={a:,.2f} expected={e:,.2f} delta={d:,.2f}"
    except: return str(actual)==str(expected), 0, f"actual={actual} expected={expected}"

def verify_single_class(fd, results, tol=TOLERANCE):
    checks = []; fid = fd.get("fund_id","unknown")
    for sk in sorted(fd.get("scenarios",{}).keys()):
        sc = fd["scenarios"][sk]; r = results.get(f"{fid}_{sk}")
        if not r: checks.append({"scenario":sk,"status":"MISSING","fields":[],"pass":False}); continue
        c = {"scenario":sk,"fields":[],"pass":True}
        eu_e = sc.get("expected_european",{}); eu_a = r.get("european",{})
        for f in ["proceeds","cum_realised_proceeds","cum_realised_gain_loss","tier1_roc_to_lp",
                   "lp_unreturned_after","tier2_preferred","tier3_gp_catchup","total_to_lp","total_gp_carry","tie_out"]:
            if f in eu_e:
                ok,d,det = compare(f"EU {f}", eu_a.get(f), eu_e[f], tol)
                c["fields"].append({"field":f"EU {f}","pass":ok,"delta":d,"detail":det})
                if not ok: c["pass"] = False
        if "gate_status" in eu_e:
            ok,_,det = compare("EU gate", eu_a.get("gate_status"), eu_e["gate_status"])
            c["fields"].append({"field":"EU gate","pass":ok,"delta":0,"detail":det})
            if not ok: c["pass"] = False
        am_e = sc.get("expected_american",{}); am_a = r.get("american",{})
        for f in ["gp_carry","lp_take_away","tie_out"]:
            if f in am_e:
                ok,d,det = compare(f"AM {f}", am_a.get(f), am_e[f], tol)
                c["fields"].append({"field":f"AM {f}","pass":ok,"delta":d,"detail":det})
                if not ok: c["pass"] = False
        comp_e = sc.get("expected_comparison",{}); comp_a = r.get("comparison",{})
        for f in ["am_clawback_exposure","cum_am_gp_carry"]:
            if f in comp_e:
                ok,d,det = compare(f"COMP {f}", comp_a.get(f), comp_e[f], tol)
                c["fields"].append({"field":f"COMP {f}","pass":ok,"delta":d,"detail":det})
                if not ok: c["pass"] = False
        checks.append(c)
    return checks

def verify_multi_class(fd, results, tol=TOLERANCE):
    checks = []; fid = fd.get("fund_id","unknown")
    for sk in sorted(fd.get("scenarios",{}).keys()):
        sc = fd["scenarios"][sk]; r = results.get(f"{fid}_{sk}")
        if not r: checks.append({"scenario":sk,"status":"MISSING","fields":[],"pass":False}); continue
        c = {"scenario":sk,"fields":[],"pass":True}
        ecw = sc.get("expected_class_waterfall",{}); acw = r.get("class_waterfall",{}).get("classes",{})
        for cn in sorted(ecw.keys()):
            if cn == "fund_total": continue
            ec = ecw[cn]; ac = acw.get(cn,{})
            for f in ["gp_take_away","lp_take_away","tie_out","tier3_gp_catchup","carry_to_gp"]:
                if f in ec:
                    ok,d,det = compare(f"Class {cn} {f}", ac.get(f), ec[f], tol)
                    c["fields"].append({"field":f"Class {cn} {f}","pass":ok,"delta":d,"detail":det})
                    if not ok: c["pass"] = False
        eft = ecw.get("fund_total",{}); aft = r.get("class_waterfall",{}).get("fund_total",{})
        for f in ["gp_take_away","lp_take_away","tie_out"]:
            if f in eft:
                ok,d,det = compare(f"Fund {f}", aft.get(f), eft[f], tol)
                c["fields"].append({"field":f"Fund {f}","pass":ok,"delta":d,"detail":det})
                if not ok: c["pass"] = False
        ce = fd.get("clawback",{}).get(sk,{}); ca = r.get("clawback",{})
        for f in ["verdict","clawback_owed"]:
            if f in ce:
                ok,d,det = compare(f"Claw {f}", ca.get(f), ce[f], tol)
                c["fields"].append({"field":f"Claw {f}","pass":ok,"delta":d,"detail":det})
                if not ok: c["pass"] = False
        checks.append(c)
    return checks

def run_verification(paths, tol=TOLERANCE):
    from waterfall_runner import run_all_scenarios
    all_pass = True
    for path in paths:
        with open(path) as f: fd = json.load(f)
        fn = fd.get("fund_name","Unknown"); multi = fd.get("classes") is not None
        print(f"\n{'='*60}\n  RUNNING: {fn}\n{'='*60}")
        results = run_all_scenarios(fd)
        print(f"\n  VERIFICATION (tolerance: ${tol:,.2f})")
        checks = verify_multi_class(fd, results, tol) if multi else verify_single_class(fd, results, tol)
        for sc in checks:
            st = "✅ PASS" if sc.get("pass") else "❌ FAIL"
            if sc.get("status")=="MISSING": st = "⚠️  MISSING"
            print(f"    {sc['scenario']}: {st}")
            for fl in [f for f in sc.get("fields",[]) if not f["pass"]]:
                print(f"      ❌ {fl['field']}: {fl['detail']}"); all_pass = False
    print(f"\n{'='*60}\n  OVERALL: {'✅ ALL PASS' if all_pass else '❌ FAILURES DETECTED'}\n{'='*60}\n")
    return all_pass

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--fund-data", action="append", required=True)
    p.add_argument("--tolerance", type=float, default=TOLERANCE)
    a = p.parse_args(); run_verification(a.fund_data, a.tolerance)

if __name__ == "__main__": main()
