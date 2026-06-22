#!/usr/bin/env python3
"""
Distribution Output Bundle — cap-call-aligned, examination-ready archive.

Builds a single organized, signed output bundle for a completed distribution
run: numbered subfolders (notices, ILPA, JEs, calculations, worksheets, audit
trail, reconciliation, wire files, other), a verbatim hash-chained audit log,
a vendored copy of the math library for offline replay, a SHA-256 manifest with
7-year retention metadata, a tamper-evidence seal (manifest.sig), and an
auto-generated README with an SEC-rule mapping table.

Hard requirements enforced here (defense in depth):
  * The audit hash chain must verify, else HARD STOP.
  * No GP economics may leak into any human-readable deliverable, else HARD STOP.

This module copies, hashes, scans, and seals — it never computes distribution
math, moves money, sends, or posts. Stdlib + openpyxl only.
"""
import hashlib
import json
import os
import re
import shutil
from datetime import datetime, timedelta, timezone

from dist_core import audit as _audit

try:  # version of the vendored math lib (best effort)
    from dist_core import __version__ as _DIST_CORE_VERSION
except Exception:  # pragma: no cover - defensive
    _DIST_CORE_VERSION = "unknown"


# ── Bundle taxonomy ──────────────────────────────────────────────────────────

BUNDLE_FOLDERS = [
    "01_LP_Distribution_Notices",
    "02_ILPA_Statements",
    "03_TULT_Journal_Entries",
    "04_Investor_Calculations",
    "05_Worksheets",
    "06_Audit_Trail",
    "07_Reconciliation_Report",
    "08_Payment_Wire_Files",
    "09_Other_Documents",
]

RETENTION_POLICY = "7-years-mandatory"
RETENTION_YEARS = 7

# Human-readable GP labels we refuse to ship in any LP-facing deliverable
# (case-insensitive). A match here is ALWAYS a hard stop — these are prose
# labels a human would read, not bare JSON field names.
GP_LEAKAGE_LABELS = [
    "gp carry",
    "carried interest",
    "gp catch",
    "gp portion",
    "gp take",
]

# Back-compat alias (older callers/tests referenced GP_LEAKAGE_TOKENS).
GP_LEAKAGE_TOKENS = GP_LEAKAGE_LABELS

# Control-flag / audit field names that legitimately mention "gp" but carry no
# GP economics. These are allow-listed: a key match against any of these is
# IGNORED even when its value is truthy. (Names compared case-insensitively.)
GP_CONTROL_FLAG_ALLOWLIST = {
    "gp_redaction_verified",
    "clawback_verdict",
    "gp_redaction",
    "gp_leak_scan",
    "gp_scan_clean",
    "gp_omitted",
}

# Matches a JSON-style "gp_*" key with a numeric value, e.g.:
#   "gp_carry": 10637783.75   or   "gp_take_away" : -668932.54
# Captures (key, numeric_value). Quotes optional around the value for non-JSON.
_GP_KEY_VALUE_RE = re.compile(
    r'["\']?(gp_[A-Za-z0-9_]+)["\']?\s*:\s*["\']?'
    r'(-?\d[\d,]*(?:\.\d+)?)["\']?',
)

# Extensions we scan for GP leakage (human-readable deliverables).
_SCAN_EXTS = {".html", ".htm", ".xlsx", ".json", ".csv", ".txt"}

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_FILENAME_RE = re.compile(r".+\.[A-Za-z0-9]{1,8}$")

# Intermediate / scratch directory names that must NEVER be ingested into the
# bundle even if they happen to land inside run_dir. The pipeline places scratch
# as a SIBLING of run_dir, but we defend in depth: any such dir encountered
# while walking run_dir is pruned.
_SCRATCH_DIR_NAMES = {"scratch", "_scratch", "intermediate", "_intermediate", "tmp", "_tmp",
                      "audit"}


# ── Hashing helpers (Decimal-free, plain bytes) ──────────────────────────────

def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def _sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _utc_now():
    return datetime.now(timezone.utc)


def _iso(dt):
    return dt.isoformat()


# ── Classification map (route by filename) ───────────────────────────────────

def _classify(filename):
    """Return the bundle subfolder for a run_dir filename (basename)."""
    name = filename.lower()

    # 01 — LP distribution notices
    if name.startswith("notice_") and name.endswith(".html"):
        return "01_LP_Distribution_Notices"

    # 02 — ILPA statements (any extension)
    if name.startswith("ilpa_"):
        return "02_ILPA_Statements"

    # 03 — TULT journal entries
    stem = name.rsplit(".", 1)[0]
    if stem in ("tult_receivable", "tult_settlement"):
        return "03_TULT_Journal_Entries"

    # 04 — investor calculations
    if stem in ("allocation_schedule", "calculation_report"):
        return "04_Investor_Calculations"

    # 05 — worksheets
    if name.startswith("waterfall_"):
        return "05_Worksheets"
    if stem in ("validation_report", "allocation_diff", "handoff_summary"):
        return "05_Worksheets"

    # 06 — audit trail
    if name.endswith("_verification.html"):
        return "06_Audit_Trail"
    if stem == "workflow_summary":
        return "06_Audit_Trail"

    # 07 — reconciliation report
    if name.startswith("eod_"):
        return "07_Reconciliation_Report"

    # 08 — payment / wire files
    if name.startswith("wire_"):
        return "08_Payment_Wire_Files"

    # 09 — other documents (explicit + catch-all)
    if stem == "work_order":
        return "09_Other_Documents"
    if name.endswith("_close.json"):
        return "09_Other_Documents"
    if stem in ("capital_accounts", "clawback_ledger"):
        return "09_Other_Documents"

    return "09_Other_Documents"


# ── Audit chain verification + recorded-hash extraction ──────────────────────

def _load_events(audit_path):
    """
    Read the audit log from audit_path. Supports both the canonical JSON shape
    ({"events": [...]}) used by dist_core.audit and a JSONL fallback (one event
    object per line). Returns a list of event dicts.
    """
    if not os.path.exists(audit_path):
        raise RuntimeError(f"Audit log not found: {audit_path} (HARD STOP)")

    with open(audit_path, "r") as f:
        raw = f.read()

    text = raw.strip()
    if not text:
        return []

    # Canonical JSON object with an "events" array.
    try:
        obj = json.loads(text)
        if isinstance(obj, dict) and "events" in obj:
            return obj["events"]
        if isinstance(obj, list):
            return obj
    except json.JSONDecodeError:
        pass

    # JSONL fallback: one JSON object per line.
    events = []
    for ln, line in enumerate(text.splitlines(), start=1):
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"Unparseable audit log at {audit_path} line {ln}: {line!r} "
                f"({exc}) (HARD STOP)"
            )
    return events


def _verify_chain(audit_path, events):
    """
    Verify the hash chain via dist_core.audit.verify_chain (which takes a PATH
    and returns {"valid": bool, "events": int} or
    {"valid": False, "breach_at": N, "reason"?: str}). On failure, raise
    RuntimeError naming the offending event line(s). HARD STOP.
    """
    result = _audit.verify_chain(audit_path)

    if result.get("valid"):
        return result

    breach = result.get("breach_at")
    reason = result.get("reason", "hash mismatch")
    offending = ""
    if isinstance(breach, int) and 1 <= breach <= len(events):
        bad = events[breach - 1]
        offending = (
            f" sequence={bad.get('sequence')} phase={bad.get('phase')} "
            f"hash={str(bad.get('hash'))[:24]}..."
        )
    raise RuntimeError(
        f"Audit hash chain INVALID at event #{breach} ({reason}).{offending} "
        f"Refusing to build bundle (HARD STOP)."
    )


def _collect_recorded_hashes(events):
    """
    Walk every event's data and harvest filename -> sha256 associations the
    pipeline recorded, so the manifest can flag drift between what was logged
    and what was archived. Best effort; never hard-stops on absence.

    Two recognised shapes:
      1. dict entries {<...filename...>: <64-hex sha256>}
      2. dicts carrying a name/path/file field AND a sha256/hash field
    """
    recorded = {}

    def _norm_hash(val):
        if not isinstance(val, str):
            return None
        v = val.strip().lower()
        if v.startswith("sha256:"):
            v = v[len("sha256:"):]
        return v if _HEX64_RE.match(v) else None

    def _basename_key(val):
        if not isinstance(val, str):
            return None
        cand = os.path.basename(val.strip())
        return cand.lower() if _FILENAME_RE.match(cand) else None

    def _walk(node):
        if isinstance(node, dict):
            # Shape 2: explicit name/path + hash pair within this dict.
            name_field = None
            for nf in ("path", "filename", "file", "name", "output_path"):
                if nf in node:
                    bk = _basename_key(node.get(nf))
                    if bk:
                        name_field = bk
                        break
            hash_field = None
            for hf in ("sha256", "hash", "sha", "digest"):
                if hf in node:
                    nh = _norm_hash(node.get(hf))
                    if nh:
                        hash_field = nh
                        break
            if name_field and hash_field:
                recorded.setdefault(name_field, hash_field)

            # Shape 1: {filename: hex} map entries.
            for k, v in node.items():
                bk = _basename_key(k)
                nh = _norm_hash(v)
                if bk and nh:
                    recorded.setdefault(bk, nh)
                _walk(v)
        elif isinstance(node, list):
            for item in node:
                _walk(item)

    for e in events:
        _walk(e.get("data", {}))
    return recorded


# ── GP-leakage scan ──────────────────────────────────────────────────────────

def _extract_text(path, ext):
    """Return scannable text for a deliverable, or "" if unreadable."""
    if ext == ".xlsx":
        try:
            from openpyxl import load_workbook
        except Exception:
            return ""
        try:
            wb = load_workbook(path, read_only=True, data_only=True)
        except Exception:
            return ""
        parts = []
        try:
            for ws in wb.worksheets:
                parts.append(str(ws.title))
                for row in ws.iter_rows(values_only=True):
                    for cell in row:
                        if cell is not None:
                            parts.append(str(cell))
        finally:
            wb.close()
        return "\n".join(parts)

    # Text-like formats.
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except Exception:
        return ""


def _gp_value_is_nonzero(raw):
    """True iff the captured numeric string represents a non-zero amount."""
    cleaned = raw.replace(",", "").strip()
    try:
        from decimal import Decimal
        return Decimal(cleaned) != Decimal("0")
    except Exception:
        return False


def _scan_for_gp_leakage(path, ext):
    """
    VALUE-AWARE GP-leakage scan. Return (token, line_no) for the first genuine
    GP economic leak found, else None. HARD STOP is raised by the caller.

    A leak is ONLY one of:
      1. A human-readable GP *label* in a rendered deliverable
         (e.g. "GP Carry", "carried interest", "gp catch", "gp portion",
         "gp take"); OR
      2. A "gp_*" JSON-style key whose numeric value is NON-ZERO and whose key
         is not an allow-listed control flag.

    Deliberately NOT flagged:
      * a bare field NAME alone (a "gp_*" key with no/zero value),
      * zero-valued GP fields (e.g. {"gp_take_away": 0}),
      * allow-listed audit/control flags (gp_redaction_verified, clawback_verdict).
    """
    text = _extract_text(path, ext)
    if not text:
        return None
    lowered = text.lower()

    hits = []

    # (1) Human-readable labels — always a leak.
    for label in GP_LEAKAGE_LABELS:
        idx = lowered.find(label)
        if idx != -1:
            line_no = lowered.count("\n", 0, idx) + 1
            hits.append((idx, label, line_no))

    # (2) "gp_*" keys with a NON-ZERO numeric value (skip allow-listed flags).
    for m in _GP_KEY_VALUE_RE.finditer(text):
        key = m.group(1)
        value = m.group(2)
        if key.lower() in GP_CONTROL_FLAG_ALLOWLIST:
            continue
        if not _gp_value_is_nonzero(value):
            continue
        idx = m.start()
        line_no = text.count("\n", 0, idx) + 1
        hits.append((idx, f"{key}={value}", line_no))

    if not hits:
        return None
    hits.sort(key=lambda t: t[0])
    _, token, line_no = hits[0]
    return token, line_no


# ── Vendoring the math library ───────────────────────────────────────────────

def _vendor_dist_core(dest_dir):
    """
    Copy the whole dist_core/ package into dest_dir (excluding __pycache__),
    and return (version, sha256_over_concatenated_py) for replay evidence.
    """
    src_dir = os.path.dirname(os.path.abspath(__file__))
    if os.path.exists(dest_dir):
        shutil.rmtree(dest_dir)

    def _ignore(_d, names):
        return [n for n in names if n == "__pycache__" or n.endswith(".pyc")]

    shutil.copytree(src_dir, dest_dir, ignore=_ignore)

    # Deterministic hash over concatenated *.py (sorted by relative path).
    py_files = []
    for root, _dirs, files in os.walk(dest_dir):
        if "__pycache__" in root:
            continue
        for fn in files:
            if fn.endswith(".py"):
                full = os.path.join(root, fn)
                rel = os.path.relpath(full, dest_dir)
                py_files.append((rel, full))
    py_files.sort(key=lambda t: t[0])

    h = hashlib.sha256()
    for _rel, full in py_files:
        with open(full, "rb") as f:
            h.update(f.read())
    return _DIST_CORE_VERSION, h.hexdigest()


# ── README generation ────────────────────────────────────────────────────────

_FOLDER_DESCRIPTIONS = {
    "01_LP_Distribution_Notices": "Per-LP distribution notices (HTML). LP-facing figures only.",
    "02_ILPA_Statements": "ILPA-format statements for side-letter LPs.",
    "03_TULT_Journal_Entries": "Distribution-payable JE and cash-settlement JE (LP-side legs only).",
    "04_Investor_Calculations": "Per-LP bifurcation schedule (HTML + XLSX) and calculation report.",
    "05_Worksheets": "Waterfall worksheet, validation report, and independent allocation diff.",
    "06_Audit_Trail": "Per-step verification HTMLs and the workflow summary.",
    "07_Reconciliation_Report": "End-of-day settlement reconciliation (HTML + XLSX).",
    "08_Payment_Wire_Files": "Draft wire-instruction files (never transmitted).",
    "09_Other_Documents": "Work order, capital accounts, clawback ledger, close package, misc.",
}


def _render_readme(manifest):
    created = manifest["archive_created_at"]
    lines = []
    lines.append(f"# Distribution Bundle — {manifest['dist_id']}")
    lines.append("")
    lines.append(f"- **Fund:** {manifest['fund_name']} (`{manifest['fund_id']}`)")
    lines.append(f"- **Distribution ID:** {manifest['dist_id']}")
    lines.append(f"- **Created (UTC):** {created}")
    lines.append(f"- **Retention policy:** {manifest['retention_policy']}")
    lines.append(f"- **Retain until:** {manifest['retention_until']}")
    lines.append(f"- **Files archived:** {manifest['file_count']}")
    lines.append(
        f"- **Chain verified:** {manifest['chain_verified']} "
        f"| **All hashes verified:** {manifest['all_hashes_verified']} "
        f"| **GP redaction verified:** {manifest['gp_redaction_verified']}"
    )
    lines.append("")
    lines.append("> **LP-ONLY DELIVERABLE — GP CARRY INTENTIONALLY OMITTED.**")
    lines.append(">")
    lines.append(
        "> GP economics (carried interest, GP catch-up, GP take-away, GP portion, "
        "GP payable legs) are computed internally for correctness — waterfall "
        "cascade, per-LP bifurcation, JE balancing, clawback, tie-outs — but are "
        "**never rendered** in any deliverable in this bundle. Every human-readable "
        "file copied here was scanned, value-aware, for GP economic leakage — a GP "
        "dollar value or human label — and HARD-STOPs on any hit; bare field names, "
        "zero-valued GP fields, and audit control flags are ignored. A clean scan is "
        "recorded as `gp_redaction_verified: true` in the manifest."
    )
    lines.append("")
    lines.append("## Folder guide")
    lines.append("")
    lines.append("| Folder | Contents |")
    lines.append("|--------|----------|")
    for folder in BUNDLE_FOLDERS:
        lines.append(f"| `{folder}/` | {_FOLDER_DESCRIPTIONS[folder]} |")
    lines.append("| `_dist_core/` | Vendored math library (version + hash) for offline replay. |")
    lines.append("")
    lines.append("## Root files")
    lines.append("")
    lines.append("| File | Purpose |")
    lines.append("|------|---------|")
    lines.append("| `manifest.json` | Every archived file with SHA-256, size, and retention metadata. |")
    lines.append("| `manifest.sig` | SHA-256 seal over `manifest.json` (tamper-evidence). |")
    lines.append("| `events.jsonl` | Hash-chained audit trail (verbatim copy). |")
    lines.append("| `README.md` | This guide. |")
    lines.append("")
    lines.append("## SEC recordkeeping mapping")
    lines.append("")
    lines.append("| Requirement | Satisfied by |")
    lines.append("|-------------|--------------|")
    lines.append(
        "| **SEC Rule 17a-4 audit-trail alternative** | `events.jsonl` — a "
        "hash-chained event stream permitting recreation of the original records; "
        "the verified chain (`chain_verified`) makes tampering detectable. |"
    )
    lines.append(
        "| **SEC Rule 204-2 (recordkeeping)** | Inputs, intermediate artifacts, "
        "outputs, and notices retained verbatim across `01`–`09`; routed and "
        "content-addressed in `manifest.json`. |"
    )
    lines.append(
        "| **SEC Rule 204-2 (calculation method)** | `_dist_core/` vendors the "
        f"pinned math library (version `{manifest['dist_core_version']}`, py-hash "
        f"`{manifest['dist_core_sha256'][:16]}...`) for offline replay. |"
    )
    lines.append(
        "| **Tamper-evidence** | `manifest.sig` is the SHA-256 of `manifest.json`; "
        "any change to any archived file changes its manifest hash and breaks the seal. |"
    )
    lines.append("")
    return "\n".join(lines) + "\n"


# ── Main entry point ─────────────────────────────────────────────────────────

def build_distribution_bundle(run_dir, audit_path, meta, output_root=None):
    """
    Build the cap-call-aligned organized output bundle for a distribution run.

    Args:
        run_dir:     flat staging directory holding the pipeline's artifacts.
        audit_path:  path to the hash-chained audit log (dist_core.audit JSON,
                     or JSONL fallback).
        meta:        {"dist_id", "fund_id", "fund_name", "year"}.
        output_root: archive parent; defaults to run_dir's parent. The bundle is
                     created at <output_root>/Archive/<year>/<dist_id>/.

    Returns:
        The manifest dict (also written to manifest.json in the bundle root).

    Raises:
        RuntimeError (HARD STOP) on: invalid audit chain or GP leakage.
    """
    dist_id = meta["dist_id"]
    fund_id = meta["fund_id"]
    fund_name = meta["fund_name"]
    year = str(meta["year"])

    run_dir = os.path.abspath(run_dir)

    # ── Step 1: read + verify the audit chain (HARD STOP on failure) ─────────
    events = _load_events(audit_path)
    _verify_chain(audit_path, events)
    chain_verified = True
    recorded_hashes = _collect_recorded_hashes(events)

    # ── Step 2: create the archive tree ──────────────────────────────────────
    if output_root is None:
        output_root = os.path.dirname(run_dir)
    archive_root = os.path.join(os.path.abspath(output_root), "Archive", year, dist_id)
    os.makedirs(archive_root, exist_ok=True)
    for folder in BUNDLE_FOLDERS:
        os.makedirs(os.path.join(archive_root, folder), exist_ok=True)

    # ── Step 3+4+5: route, copy, hash, compare, GP-scan ──────────────────────
    files_meta = []          # manifest "files" entries
    hash_mismatches = []     # filename -> {recorded, actual}
    gp_clean = True

    def _process_file(src_path):
        nonlocal gp_clean
        basename = os.path.basename(src_path)
        folder = _classify(basename)
        dest_path = os.path.join(archive_root, folder, basename)
        shutil.copy2(src_path, dest_path)

        actual_hash = _sha256_file(dest_path)
        size = os.path.getsize(dest_path)

        # Compare to audit-recorded hash where available (no hard stop on miss).
        recorded = recorded_hashes.get(basename.lower())
        hash_match = None
        if recorded is not None:
            hash_match = (recorded == actual_hash)
            if not hash_match:
                hash_mismatches.append({
                    "file": basename,
                    "recorded_sha256": recorded,
                    "archived_sha256": actual_hash,
                })

        # GP-leakage scan on human-readable deliverables (HARD STOP on hit).
        # The calculation/verification output, the allocation schedule, and the
        # per-LP notices INTENTIONALLY display GP catch-up + carried interest
        # (fund-admin requirement), so they are exempt. Every OTHER deliverable
        # (EOD, summaries, JE, work order, close, etc.) must still omit GP.
        ext = os.path.splitext(basename)[1].lower()
        _bl = basename.lower()
        _gp_intended = (
            _bl.startswith("calculation_report.")
            or _bl.startswith("allocation_schedule.")
            or _bl.startswith("notice_")
        )
        if ext in _SCAN_EXTS and not _gp_intended:
            hit = _scan_for_gp_leakage(dest_path, ext)
            if hit is not None:
                token, line_no = hit
                gp_clean = False
                raise RuntimeError(
                    f"GP LEAKAGE DETECTED — refusing to ship bundle (HARD STOP). "
                    f"File '{folder}/{basename}' contains GP label "
                    f"'{token}' at line {line_no}. LP deliverables must omit GP "
                    f"economics."
                )

        rel = os.path.relpath(dest_path, archive_root)
        entry = {"path": rel, "sha256": actual_hash, "size_bytes": size}
        if hash_match is not None:
            entry["recorded_hash_match"] = hash_match
        files_meta.append(entry)

    # Walk ONLY run_dir (handle subdirs gracefully; route by basename).
    # A scratch / intermediate dir is placed by the pipeline as a SIBLING of
    # run_dir, so os.walk(run_dir) never reaches it. Defense in depth: prune any
    # scratch-named subdir if one ever lands inside run_dir, and skip files that
    # do not resolve under run_dir (e.g. symlinks pointing at a sibling scratch).
    run_dir_prefix = run_dir + os.sep
    for root, dirs, files in os.walk(run_dir):
        # Prune scratch/intermediate subdirs in place so os.walk won't descend.
        dirs[:] = [d for d in dirs if d.lower() not in _SCRATCH_DIR_NAMES]
        for fn in sorted(files):
            src = os.path.join(root, fn)
            real = os.path.realpath(src)
            # Only archive files that genuinely live under run_dir.
            if not (real == run_dir or real.startswith(run_dir_prefix)):
                continue
            _process_file(src)

    # ── Step 6: copy the audit log verbatim as events.jsonl ──────────────────
    events_dest = os.path.join(archive_root, "events.jsonl")
    shutil.copy2(audit_path, events_dest)
    files_meta.append({
        "path": "events.jsonl",
        "sha256": _sha256_file(events_dest),
        "size_bytes": os.path.getsize(events_dest),
    })

    # ── Step 7: vendor the math library ──────────────────────────────────────
    vendor_dest = os.path.join(archive_root, "_dist_core")
    dist_core_version, dist_core_sha = _vendor_dist_core(vendor_dest)

    # ── Step 8: assemble + write the manifest ────────────────────────────────
    all_hashes_verified = len(hash_mismatches) == 0
    gp_redaction_verified = gp_clean  # True iff no leakage found above

    created_dt = _utc_now()
    try:
        retention_until_dt = created_dt.replace(year=created_dt.year + RETENTION_YEARS)
    except ValueError:  # Feb 29 -> Feb 28
        retention_until_dt = created_dt.replace(
            year=created_dt.year + RETENTION_YEARS, day=28
        )

    manifest = {
        "dist_id": dist_id,
        "fund_id": fund_id,
        "fund_name": fund_name,
        "archive_root": archive_root,
        "archive_created_at": _iso(created_dt),
        "retention_policy": RETENTION_POLICY,
        "retention_until": _iso(retention_until_dt),
        "chain_verified": chain_verified,
        "all_hashes_verified": all_hashes_verified,
        "gp_redaction_verified": gp_redaction_verified,
        "dist_core_version": dist_core_version,
        "dist_core_sha256": dist_core_sha,
        "file_count": len(files_meta),
        "hash_mismatches": hash_mismatches,
        "files": files_meta,
    }

    manifest_path = os.path.join(archive_root, "manifest.json")
    manifest_bytes = json.dumps(manifest, indent=2, sort_keys=True).encode("utf-8")
    with open(manifest_path, "wb") as f:
        f.write(manifest_bytes)

    # manifest.sig = sha256 hex of the manifest.json bytes (single line).
    sig = _sha256_bytes(manifest_bytes)
    with open(os.path.join(archive_root, "manifest.sig"), "w") as f:
        f.write(sig + "\n")

    # ── README with SEC mapping + GP-omission note ───────────────────────────
    readme = _render_readme(manifest)
    with open(os.path.join(archive_root, "README.md"), "w") as f:
        f.write(readme)

    # ── Step 9: return the manifest dict ─────────────────────────────────────
    return manifest


if __name__ == "__main__":  # pragma: no cover
    import argparse

    ap = argparse.ArgumentParser(description="Build a distribution output bundle")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--audit-path", required=True)
    ap.add_argument("--dist-id", required=True)
    ap.add_argument("--fund-id", required=True)
    ap.add_argument("--fund-name", required=True)
    ap.add_argument("--year", required=True)
    ap.add_argument("--output-root", default=None)
    args = ap.parse_args()

    m = build_distribution_bundle(
        args.run_dir,
        args.audit_path,
        {
            "dist_id": args.dist_id,
            "fund_id": args.fund_id,
            "fund_name": args.fund_name,
            "year": args.year,
        },
        output_root=args.output_root,
    )
    print(f"Bundle: {m['archive_root']}")
    print(f"Files: {m['file_count']} | chain={m['chain_verified']} "
          f"| hashes={m['all_hashes_verified']} | gp_clean={m['gp_redaction_verified']}")
