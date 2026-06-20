#!/usr/bin/env python3
"""
Test: reconcile_to_ia_ledger in dist_core.validation.

  * A register matching the ledger  => status PASS, no SOFT_STOP lines.
  * A tampered commitment           => status SOFT_STOP with the LP flagged.
  * A missing ledger entry          => status SOFT_STOP with the LP flagged.

Run: python3 tests/test_validation_recon.py
"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dist_core.validation import reconcile_to_ia_ledger  # noqa: E402


def base_register():
    return [
        {"lp_id": "LP-A-0001", "name": "Atlantic State", "class": "Class A",
         "commitment": "2390476.29", "prior_contributions": "1500000.00"},
        {"lp_id": "LP-A-0002", "name": "Pacific Endowment", "class": "Class A",
         "commitment": "1912380.95", "prior_contributions": "1200000.00"},
        {"lp_id": "LP-B-0001", "name": "Northern SWF", "class": "Class B",
         "commitment": "5000000.00", "prior_contributions": "3000000.00"},
    ]


def base_ledger():
    return [
        {"lp_id": "LP-A-0001", "commitment": "2390476.29", "prior_contributions": "1500000.00"},
        {"lp_id": "LP-A-0002", "commitment": "1912380.95", "prior_contributions": "1200000.00"},
        {"lp_id": "LP-B-0001", "commitment": "5000000.00", "prior_contributions": "3000000.00"},
    ]


def main():
    failures = 0

    def check(label, cond, extra=""):
        nonlocal failures
        if cond:
            print(f"  PASS  {label}")
        else:
            print(f"  FAIL  {label}  {extra}")
            failures += 1

    # 1) matching register + ledger => PASS
    res = reconcile_to_ia_ledger(base_register(), base_ledger())
    check("Matching register reconciles to PASS", res["status"] == "PASS",
          f"status={res['status']} checks={res['checks']}")
    check("No SOFT_STOP lines when matching",
          not any(c["status"] == "SOFT_STOP" for c in res["checks"]))

    # 2) tampered commitment => SOFT_STOP flagging the LP
    reg = base_register()
    reg[1]["commitment"] = "9999999.99"  # tamper LP-A-0002
    res = reconcile_to_ia_ledger(reg, base_ledger())
    check("Tampered commitment => overall SOFT_STOP",
          res["status"] == "SOFT_STOP", f"status={res['status']}")
    flagged = [c for c in res["checks"]
               if c["lp_id"] == "LP-A-0002" and c["field"] == "commitment"
               and c["status"] == "SOFT_STOP"]
    check("Tampered LP-A-0002 commitment flagged SOFT_STOP", len(flagged) == 1,
          f"flagged={flagged}")
    # other LPs remain PASS on commitment
    others_ok = all(
        c["status"] == "PASS"
        for c in res["checks"]
        if c["field"] == "commitment" and c["lp_id"] != "LP-A-0002"
    )
    check("Untampered LPs still PASS on commitment", others_ok)

    # 3) missing ledger entry => SOFT_STOP flagging the LP
    ledger = base_ledger()[:-1]  # drop LP-B-0001
    res = reconcile_to_ia_ledger(base_register(), ledger)
    check("Missing ledger entry => overall SOFT_STOP",
          res["status"] == "SOFT_STOP", f"status={res['status']}")
    missing = [c for c in res["checks"]
               if c["lp_id"] == "LP-B-0001" and c["field"] == "ledger_entry"
               and c["status"] == "SOFT_STOP"]
    check("Missing LP-B-0001 ledger entry flagged SOFT_STOP", len(missing) == 1,
          f"missing={missing}")

    # 4) dict-keyed ledger also supported
    dict_ledger = {e["lp_id"]: e for e in base_ledger()}
    res = reconcile_to_ia_ledger(base_register(), dict_ledger)
    check("Dict-keyed ledger reconciles to PASS", res["status"] == "PASS",
          f"status={res['status']}")

    print()
    if failures == 0:
        print("ALL PASS")
        return 0
    print(f"{failures} CHECK(S) FAILED")
    return 1


if __name__ == "__main__":
    sys.exit(main())
