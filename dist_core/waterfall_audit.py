"""
Waterfall Audit Log — Hash-chained event logging (SEC 17a-4 / 204-2 style).
Separate from capital-call audit — covers distribution/waterfall runs only.
"""
import hashlib, json, os
from datetime import datetime, timezone

ENGINE_VERSION = "waterfall-engine-v1.0.0"

def _sha256(s): return hashlib.sha256(s.encode("utf-8")).hexdigest()

def _load_log(p):
    if os.path.exists(p):
        with open(p, "r") as f: return json.load(f)
    return {"events": [], "chain_valid": True}

def _save_log(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f: json.dump(d, f, indent=2, default=str)

def append_event(log_path, phase, event_data):
    log = _load_log(log_path)
    prev = log["events"][-1]["hash"] if log["events"] else "GENESIS"
    event = {"sequence": len(log["events"]) + 1, "phase": phase,
             "timestamp": datetime.now(timezone.utc).isoformat(),
             "engine_version": ENGINE_VERSION, "data": event_data, "previous_hash": prev}
    event["hash"] = _sha256(prev + json.dumps(event, sort_keys=True, default=str))
    log["events"].append(event)
    _save_log(log_path, log)
    return event

def log_start(p, fid, sc, wo, paths=None):
    return append_event(p, "start", {"fund_id": fid, "scenario": sc, "work_order": wo, "input_paths": paths or []})

def log_compute(p, fid, sc, model, summary):
    return append_event(p, "compute", {"fund_id": fid, "scenario": sc, "model": model, "tier_summary": summary})

def log_verify(p, fid, sc, checks):
    return append_event(p, "verify", {"fund_id": fid, "scenario": sc, "checks": checks})

def log_export(p, fid, sc, exports, paths):
    return append_event(p, "export", {"fund_id": fid, "scenario": sc, "ledger_exports": exports, "output_paths": paths})

def log_clawback(p, fid, sc, result):
    return append_event(p, "clawback", {"fund_id": fid, "scenario": sc, "clawback": result})

def log_end(p, fid, sc, status, gate=None):
    return append_event(p, "end", {"fund_id": fid, "scenario": sc, "status": status, "gate_status": gate, "engine_version": ENGINE_VERSION})

def verify_chain(log_path):
    log = _load_log(log_path)
    if not log["events"]: return {"valid": True, "events": 0}
    for i, e in enumerate(log["events"]):
        ec = {k: v for k, v in e.items() if k != "hash"}
        computed = _sha256(e["previous_hash"] + json.dumps(ec, sort_keys=True, default=str))
        if computed != e["hash"]: return {"valid": False, "breach_at": i + 1}
        if i > 0 and e["previous_hash"] != log["events"][i - 1]["hash"]:
            return {"valid": False, "breach_at": i + 1, "reason": "Chain linkage broken"}
    return {"valid": True, "events": len(log["events"])}
