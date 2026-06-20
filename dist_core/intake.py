#!/usr/bin/env python3
"""
Distribution Intake — Receive handoff, normalize into a distribution work order.

This agent NEVER computes the waterfall. It STARTS from a pushed, completed
handoff and validates it against the handoff contract before proceeding.

Three intake modes:
  1. waterfall_handoff: reads a pushed distribution handoff (the completed
     waterfall from a separate agent), validated via handoff.validate_handoff.
  2. manual: fund admin enters distribution parameters directly (JSON)
  3. router_handoff: receives a structured work order from the router agent,
     which may embed a handoff dict that is validated and folded in.

All modes normalize into the same DistributionWorkOrder schema, which is
consumed by dd-validation as the next step.
"""
import json, os, hashlib
from datetime import datetime, timezone
from decimal import Decimal as D

from dist_core import handoff

REQUIRED_FIELDS = {
    "manual": ["distribution_type", "fund_id", "dist_id", "amount", "lp_register_path"],
    "router_handoff": ["source", "intent", "fund_id", "dist_id"],
}


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def intake_waterfall_handoff(handoff_path):
    """
    Ingest a pushed, completed distribution handoff.

    The handoff contract is enforced FIRST via handoff.validate_handoff; on
    failure the run is rejected with the precise contract errors. This agent
    never computes the waterfall — a non-conforming handoff is a hard reject,
    not something to fill in.
    """
    with open(handoff_path) as f:
        data = json.load(f)

    result = handoff.validate_handoff(data)
    if not result["ok"]:
        return {"status": "REJECT", "reason": "; ".join(result["errors"])}

    work_order = {
        "intake_mode": "waterfall_handoff",
        "intake_time": datetime.now(timezone.utc).isoformat(),
        "distribution_type": "waterfall_bifurcation",
        "fund_id": data.get("fund_id"),
        "fund_name": data.get("fund_name"),
        "dist_id": data["dist_id"],
        "deal_ref": data.get("deal_ref"),
        "period": data.get("period"),
        "value_date": data.get("value_date"),
        "total_distributed": data.get("total_distributed"),
        "total_lp": data.get("total_lp"),
        "total_gp": data.get("total_gp"),
        "class_waterfall": data.get("class_waterfall"),
        "class_count": len(data.get("class_waterfall", {})),
        "lp_count": len([lp for lp in data.get("lp_register", [])
                         if not str(lp.get("class", "")).upper().startswith("GP")]),
        "gate_status": data.get("gate_status"),
        "clawback": data.get("clawback"),
        "source_hash": _sha256_file(handoff_path),
        "source_path": handoff_path,
        "raw_data": data,
        "status": "ACCEPTED",
    }
    return work_order


def intake_manual(params):
    """
    Ingest manual distribution parameters from a fund admin.

    Expected params:
      distribution_type: "roc_only" | "waterfall_bifurcation"
      fund_id, fund_name, dist_id, period
      amount: total distribution amount
      fund_size: total fund commitment (for ROC PSP denominator)
      lp_register_path: path to LP register JSON
      value_date: settlement date
    """
    missing = [k for k in REQUIRED_FIELDS["manual"] if k not in params]
    if missing:
        return {"status": "REJECT", "reason": f"Missing fields: {missing}"}

    lp_register = []
    if "lp_register_path" in params:
        with open(params["lp_register_path"]) as f:
            lp_data = json.load(f)
        lp_register = lp_data if isinstance(lp_data, list) else lp_data.get("lp_register", [])

    active_lps = [lp for lp in lp_register
                  if not str(lp.get("class", "")).upper().startswith("GP")]

    work_order = {
        "intake_mode": "manual",
        "intake_time": datetime.now(timezone.utc).isoformat(),
        "distribution_type": params.get("distribution_type", "roc_only"),
        "fund_id": params["fund_id"],
        "fund_name": params.get("fund_name"),
        "dist_id": params["dist_id"],
        "period": params.get("period"),
        "total_distributed": float(params["amount"]),
        "fund_size": float(params.get("fund_size", 0)),
        "lp_count": len(active_lps),
        "value_date": params.get("value_date"),
        "lp_register_path": params.get("lp_register_path"),
        "raw_data": {"params": params, "lp_register": lp_register},
        "status": "ACCEPTED",
    }
    return work_order


def intake_router_handoff(work_order_from_router):
    """
    Receive a structured work order from the centralized router agent.
    The router has already parsed the email and classified the intent.

    If the router work order embeds a `handoff` dict, it is validated via
    handoff.validate_handoff (a non-conforming embedded handoff is a hard
    reject) and its fields are folded into the normalized work order — so a
    routed run starts from the same validated contract as a direct push.
    """
    data = work_order_from_router
    missing = [k for k in REQUIRED_FIELDS["router_handoff"] if k not in data]
    if missing:
        return {"status": "REJECT", "reason": f"Missing fields: {missing}"}

    embedded = data.get("handoff")
    handoff_data = None
    if embedded is not None:
        result = handoff.validate_handoff(embedded)
        if not result["ok"]:
            return {"status": "REJECT", "reason": "; ".join(result["errors"])}
        handoff_data = embedded

    work_order = {
        "intake_mode": "router_handoff",
        "intake_time": datetime.now(timezone.utc).isoformat(),
        "distribution_type": data.get("distribution_type", "unknown"),
        "fund_id": data["fund_id"],
        "fund_name": data.get("fund_name"),
        "dist_id": data["dist_id"],
        "period": data.get("period"),
        "total_distributed": data.get("amount"),
        "router_intent": data["intent"],
        "router_source": data["source"],
        "raw_data": data,
        "status": "ACCEPTED",
    }

    if handoff_data is not None:
        work_order.update({
            "distribution_type": "waterfall_bifurcation",
            "fund_id": handoff_data.get("fund_id", work_order["fund_id"]),
            "fund_name": handoff_data.get("fund_name", work_order["fund_name"]),
            "dist_id": handoff_data.get("dist_id", work_order["dist_id"]),
            "deal_ref": handoff_data.get("deal_ref"),
            "period": handoff_data.get("period", work_order["period"]),
            "value_date": handoff_data.get("value_date"),
            "total_distributed": handoff_data.get("total_distributed"),
            "total_lp": handoff_data.get("total_lp"),
            "total_gp": handoff_data.get("total_gp"),
            "class_waterfall": handoff_data.get("class_waterfall"),
            "class_count": len(handoff_data.get("class_waterfall", {})),
            "lp_count": len([
                lp for lp in handoff_data.get("lp_register", [])
                if not str(lp.get("class", "")).upper().startswith("GP")
            ]),
            "gate_status": handoff_data.get("gate_status"),
        })

    return work_order


def save_work_order(work_order, output_dir):
    """Save the normalized work order to disk."""
    os.makedirs(output_dir, exist_ok=True)
    dist_id = work_order.get("dist_id", "DD-XX")
    path = os.path.join(output_dir, f"{dist_id}_work_order.json")
    with open(path, "w") as f:
        json.dump(work_order, f, indent=2, default=str)
    return path


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="Distribution intake")
    p.add_argument("--mode", required=True, choices=["waterfall", "manual", "router"])
    p.add_argument("--handoff", help="Path to distribution_handoff.json")
    p.add_argument("--params", help="Path to manual params JSON")
    p.add_argument("--output-dir", default="./out", help="Output directory")
    a = p.parse_args()

    if a.mode == "waterfall" and a.handoff:
        wo = intake_waterfall_handoff(a.handoff)
    elif a.mode == "manual" and a.params:
        with open(a.params) as f:
            wo = intake_manual(json.load(f))
    elif a.mode == "router" and a.params:
        with open(a.params) as f:
            wo = intake_router_handoff(json.load(f))
    else:
        p.error("Provide matching --handoff or --params for the selected mode")

    print(f"Status:  {wo['status']}")
    print(f"Mode:    {wo.get('intake_mode')}")
    print(f"Dist ID: {wo.get('dist_id')}")
    print(f"Type:    {wo.get('distribution_type')}")

    if wo["status"] == "ACCEPTED":
        path = save_work_order(wo, a.output_dir)
        print(f"Saved:   {path}")
