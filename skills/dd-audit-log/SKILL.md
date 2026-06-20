---
name: dd-audit-log
description: "Append a hash-chained audit event to the distribution event log — called by every other dist-agent skill at the start and end of its execution to record inputs, scripts, outputs, actor, and result status. Produces an examination-ready audit trail under SEC Rule 17a-4 audit-trail alternative and SEC Rule 204-2 recordkeeping. Use whenever any distribution workflow step begins or ends. Foundational — every dd-* and wf-* skill calls this."
---

# Distribution Audit Log

Hash-chained event logging for the distribution workflow. Every sub-skill calls this at start and end.

> **This skill logs only — it never computes, moves money, or sends anything.**
> **This skill must always succeed.** If logging fails, the calling skill halts.

## Why this exists

SEC Rule 17a-4 (post-2023 amendments) permits an **audit-trail alternative** that permits recreation of original records. SEC Rule 204-2 requires the **calculation method** be retained. This produces an event stream where tampering breaks the hash chain, every executed script is captured byte-perfect, and every input/output is content-addressed.

## How to invoke

```python
import sys, os
sys.path.insert(0, os.environ.get("DIST_AGENT_ROOT", "."))
from dist_core.audit import (
    log_start, log_intake, log_validate, log_allocate, log_je_book,
    log_diff_review, log_notice_draft, log_approval, log_payment,
    log_reconcile, log_close, log_end, log_hard_stop, verify_chain
)

# At step start:
log_start(audit_path, fund_id, dist_id, work_order, input_paths)

# At step end:
log_allocate(audit_path, fund_id, dist_id, "waterfall_bifurcation", summary, script_hash)

# At workflow end:
log_end(audit_path, fund_id, dist_id, "COMPLETE", gate_status)

# Verify integrity:
result = verify_chain(audit_path)  # {"valid": True, "events": N}
```

## Phases

`start`, `intake`, `validate`, `allocate`, `je_book`, `diff_review`, `notice_draft`, `notice_review`, `approval`, `payment`, `payment_monitor`, `reconcile`, `close`, `end`, `exception`, `hard_stop`

## Event schema

```json
{
  "sequence": 1,
  "phase": "start",
  "timestamp": "2026-06-18T10:30:00.000Z",
  "engine_version": "dist-engine-v1.0.0",
  "data": { "fund_id": "OVC-I", "distribution_id": "DD-04", ... },
  "previous_hash": "GENESIS",
  "hash": "sha256:..."
}
```

## Hash chain

Each event: `hash = SHA-256(previous_hash + canonical_json(event))`. First event's `previous_hash` = `"GENESIS"`. `verify_chain()` walks the log and returns `{valid, events}`. Any tampering breaks the chain.

## Output

`./out/<dist_id>/audit/dd_audit.json` — collected by `dd-close` into the archive bundle.



## HTML Verification Report (MANDATORY)

Every execution MUST also produce `<output_dir>/<dist_id>_dd_audit_log_verification.html`:

```python
from dist_core.report import generate_step_verification_html

generate_step_verification_html(
    step_name="dd-audit-log",
    dist_id=dist_id,
    fund_name=fund_name,
    inputs={"phase": phase, "actor": actor, "event_type": event_type},
    outputs={"sequence": event["sequence"], "hash": event["hash"][:24], "chain_length": chain_length},
    checks=[
        {"name": "Hash chain integrity", "status": chain_result["valid"] and "PASS" or "FAIL", "detail": f"{chain_result['events']} events, chain {'valid' if chain_result['valid'] else 'BROKEN'}"},
        {"name": "Schema validation", "status": "PASS" if schema_valid else "FAIL", "detail": "All required fields present" if schema_valid else "Missing fields"},
        {"name": "Timestamp monotonic", "status": "PASS" if ts_monotonic else "FAIL", "detail": "Timestamps strictly increasing"},
    ],
    gate_status="PASS" if chain_result["valid"] else "FAIL",
    output_path=f"{output_dir}/{dist_id}_dd_audit_log_verification.html",
    audit_hash=event["hash"]
)
```

This report is the **human-readable verification artifact** for this step. It must be generated even when the step ends in HARD_STOP — inspectors need to see what failed and why.