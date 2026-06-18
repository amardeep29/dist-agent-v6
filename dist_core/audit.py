"""
Distribution Audit Log — Hash-chained event logging (SEC 17a-4 / 204-2 style).
Distribution-specific audit trail covering the full DD lifecycle.
Same hash-chain architecture as the waterfall/capital-call audit modules,
but with distribution-specific phases.
"""
import hashlib, json, os
from datetime import datetime, timezone

ENGINE_VERSION = "dist-engine-v1.0.0"

VALID_PHASES = {
    "start", "intake", "validate", "allocate", "je_book",
    "diff_review", "notice_draft", "notice_review", "approval",
    "payment", "payment_monitor", "reconcile", "close", "end",
    "exception", "hard_stop",
}


def _sha256(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _load_log(p):
    if os.path.exists(p):
        with open(p, "r") as f:
            return json.load(f)
    return {"events": [], "chain_valid": True}


def _save_log(p, d):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w") as f:
        json.dump(d, f, indent=2, default=str)


def append_event(log_path, phase, event_data):
    """Append a hash-chained event to the distribution audit log."""
    if phase not in VALID_PHASES:
        raise ValueError(f"Invalid phase '{phase}'. Must be one of {VALID_PHASES}")

    log = _load_log(log_path)
    prev = log["events"][-1]["hash"] if log["events"] else "GENESIS"

    event = {
        "sequence": len(log["events"]) + 1,
        "phase": phase,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "engine_version": ENGINE_VERSION,
        "data": event_data,
        "previous_hash": prev,
    }
    event["hash"] = _sha256(prev + json.dumps(event, sort_keys=True, default=str))
    log["events"].append(event)
    _save_log(log_path, log)
    return event


# ── Convenience loggers per distribution phase ───────────────

def log_start(p, fund_id, dist_id, work_order, paths=None):
    return append_event(p, "start", {
        "fund_id": fund_id, "distribution_id": dist_id,
        "work_order": work_order, "input_paths": paths or [],
    })


def log_intake(p, fund_id, dist_id, intake_mode, work_order_summary):
    return append_event(p, "intake", {
        "fund_id": fund_id, "distribution_id": dist_id,
        "intake_mode": intake_mode, "summary": work_order_summary,
    })


def log_validate(p, fund_id, dist_id, checks):
    return append_event(p, "validate", {
        "fund_id": fund_id, "distribution_id": dist_id,
        "validation_checks": checks,
    })


def log_allocate(p, fund_id, dist_id, dist_type, summary, script_hash=None):
    return append_event(p, "allocate", {
        "fund_id": fund_id, "distribution_id": dist_id,
        "distribution_type": dist_type, "allocation_summary": summary,
        "script_hash": script_hash,
    })


def log_je_book(p, fund_id, dist_id, je_shape, je_summary):
    return append_event(p, "je_book", {
        "fund_id": fund_id, "distribution_id": dist_id,
        "je_shape": je_shape, "journal_entry": je_summary,
    })


def log_diff_review(p, fund_id, dist_id, reviewer_report):
    return append_event(p, "diff_review", {
        "fund_id": fund_id, "distribution_id": dist_id,
        "reviewer_report": reviewer_report,
    })


def log_notice_draft(p, fund_id, dist_id, notice_count, ilpa_count):
    return append_event(p, "notice_draft", {
        "fund_id": fund_id, "distribution_id": dist_id,
        "notices_drafted": notice_count, "ilpa_statements": ilpa_count,
    })


def log_approval(p, fund_id, dist_id, stage, action, actor):
    return append_event(p, "approval", {
        "fund_id": fund_id, "distribution_id": dist_id,
        "stage": stage, "action": action, "actor": actor,
    })


def log_payment(p, fund_id, dist_id, payment_summary):
    return append_event(p, "payment", {
        "fund_id": fund_id, "distribution_id": dist_id,
        "payment": payment_summary,
    })


def log_reconcile(p, fund_id, dist_id, recon_summary):
    return append_event(p, "reconcile", {
        "fund_id": fund_id, "distribution_id": dist_id,
        "reconciliation": recon_summary,
    })


def log_close(p, fund_id, dist_id, close_summary):
    return append_event(p, "close", {
        "fund_id": fund_id, "distribution_id": dist_id,
        "close": close_summary,
    })


def log_end(p, fund_id, dist_id, status, gate=None):
    return append_event(p, "end", {
        "fund_id": fund_id, "distribution_id": dist_id,
        "status": status, "gate_status": gate,
        "engine_version": ENGINE_VERSION,
    })


def log_hard_stop(p, fund_id, dist_id, step, reason):
    return append_event(p, "hard_stop", {
        "fund_id": fund_id, "distribution_id": dist_id,
        "step": step, "reason": reason,
    })


# ── Chain verification ───────────────────────────────────────

def verify_chain(log_path):
    """Verify the hash chain integrity of the audit log."""
    log = _load_log(log_path)
    if not log["events"]:
        return {"valid": True, "events": 0}
    for i, e in enumerate(log["events"]):
        ec = {k: v for k, v in e.items() if k != "hash"}
        computed = _sha256(e["previous_hash"] + json.dumps(ec, sort_keys=True, default=str))
        if computed != e["hash"]:
            return {"valid": False, "breach_at": i + 1}
        if i > 0 and e["previous_hash"] != log["events"][i - 1]["hash"]:
            return {"valid": False, "breach_at": i + 1, "reason": "Chain linkage broken"}
    return {"valid": True, "events": len(log["events"])}
