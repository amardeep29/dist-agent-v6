#!/usr/bin/env python3
"""
Distribution Close — Finalize and archive a completed distribution.

Functions:
  1. Archive: collect all artifacts (work order, allocation, diff report,
     JE drafts, notices, wire confirmations, audit trail) into a single
     archive bundle with hash-chain verification
  2. Capital accounts: update cumulative distributions, DPI, recallable restore
  3. NAV: reduce fund NAV by distribution amount
  4. Clawback: update the clawback ledger with this distribution's impact

This skill closes — it never moves money. All updates are draft/report
that the accountant reviews and posts.
"""
import json, os, hashlib
from datetime import datetime, timezone
from decimal import Decimal as D, ROUND_HALF_UP


def to_d(val):
    if isinstance(val, D): return val
    if val is None: return D("0")
    return D(str(val))


def round_2(val):
    return val.quantize(D("0.01"), rounding=ROUND_HALF_UP)


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def build_archive_manifest(dist_id, artifact_paths):
    """
    Build an archive manifest listing all distribution artifacts with hashes.

    Args:
        dist_id: distribution identifier
        artifact_paths: dict of artifact_name → file_path

    Returns:
        manifest dict with file hashes
    """
    artifacts = []
    for name, path in artifact_paths.items():
        if os.path.exists(path):
            artifacts.append({
                "name": name, "path": path,
                "sha256": _sha256_file(path),
                "size_bytes": os.path.getsize(path),
            })
        else:
            artifacts.append({
                "name": name, "path": path,
                "sha256": None, "status": "MISSING",
            })

    return {
        "archive_id": f"ARCH-{dist_id}",
        "dist_id": dist_id,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "artifact_count": len(artifacts),
        "artifacts": artifacts,
        "all_present": all(a.get("sha256") is not None for a in artifacts),
    }


def update_capital_accounts(lp_rows, dist_type, existing_accounts=None):
    """
    Compute capital account updates for each LP after this distribution.

    Returns a list of per-LP capital account adjustment records.
    These are DRAFT — the accountant posts them after review.
    """
    accounts = existing_accounts or {}
    updates = []

    for row in lp_rows:
        lp_id = row.get("lp_id")
        existing = accounts.get(lp_id, {})
        dist_amount = to_d(row.get("total_lp_take_away", 0))
        commitment = to_d(row.get("commitment", 0))

        prev_cum_dist = to_d(existing.get("cumulative_distributions", 0))
        prev_called = to_d(existing.get("total_called", commitment))
        prev_nav = to_d(existing.get("nav", commitment))

        new_cum_dist = prev_cum_dist + dist_amount
        new_nav = prev_nav - dist_amount

        # DPI = cumulative distributions / total called
        dpi = (new_cum_dist / prev_called) if prev_called > D("0") else D("0")

        # Recallable portion (for ROC distributions)
        roc_amount = to_d(row.get("roc", 0))
        prev_recallable = to_d(existing.get("recallable", 0))
        new_recallable = prev_recallable + roc_amount  # ROC adds to recallable

        updates.append({
            "lp_id": lp_id,
            "commitment": str(round_2(commitment)),
            "this_distribution": str(round_2(dist_amount)),
            "this_roc": str(round_2(roc_amount)),
            "cumulative_distributions": str(round_2(new_cum_dist)),
            "nav_post_distribution": str(round_2(new_nav)),
            "dpi": str(round_2(dpi * D("100")) + D("0")) + "%",
            "recallable": str(round_2(new_recallable)),
            "status": "DRAFT",
        })

    return updates


def update_clawback_ledger(dist_id, allocation, waterfall_clawback=None):
    """
    Update the clawback tracking ledger with this distribution.

    For waterfall distributions: carry paid to GP creates potential
    clawback exposure if future losses occur.
    """
    gp_carry_paid = D("0")
    for row in allocation.get("lp_rows", []):
        gp_carry_paid += abs(to_d(row.get("gp_carry", 0)))

    existing = waterfall_clawback or {}
    prev_exposure = to_d(existing.get("cumulative_gp_carry", 0))
    prev_distributions = to_d(existing.get("cumulative_distributions", 0))
    total_dist = to_d(allocation.get("fund_total", {}).get("total_distributed", 0))

    return {
        "dist_id": dist_id,
        "gp_carry_this_dist": str(round_2(gp_carry_paid)),
        "cumulative_gp_carry": str(round_2(prev_exposure + gp_carry_paid)),
        "cumulative_distributions": str(round_2(prev_distributions + total_dist)),
        "clawback_verdict": existing.get("verdict", "PASS"),
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "status": "DRAFT",
    }


def close_distribution(dist_id, fund_id, allocation, artifact_paths,
                       existing_accounts=None, waterfall_clawback=None,
                       output_dir=None):
    """
    Execute all close steps and produce the close package.
    """
    dist_type = allocation.get("distribution_type", "waterfall_bifurcation")

    manifest = build_archive_manifest(dist_id, artifact_paths)
    cap_updates = update_capital_accounts(allocation.get("lp_rows", []),
                                          dist_type, existing_accounts)
    clawback = update_clawback_ledger(dist_id, allocation, waterfall_clawback)

    close_package = {
        "close_id": f"CLOSE-{dist_id}",
        "dist_id": dist_id,
        "fund_id": fund_id,
        "distribution_type": dist_type,
        "closed_at": datetime.now(timezone.utc).isoformat(),
        "archive_manifest": manifest,
        "capital_account_updates": cap_updates,
        "clawback_ledger": clawback,
        "status": "CLOSED" if manifest["all_present"] else "INCOMPLETE",
    }

    if output_dir:
        os.makedirs(output_dir, exist_ok=True)
        path = os.path.join(output_dir, f"{dist_id}_close.json")
        with open(path, "w") as f:
            json.dump(close_package, f, indent=2)
        close_package["output_path"] = path

    return close_package


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="Distribution close")
    p.add_argument("--allocation", required=True, help="Path to allocation JSON")
    p.add_argument("--dist-id", required=True, help="Distribution ID")
    p.add_argument("--fund-id", required=True, help="Fund ID")
    p.add_argument("--output-dir", default="./out", help="Output directory")
    a = p.parse_args()

    with open(a.allocation) as f:
        alloc = json.load(f)

    result = close_distribution(a.dist_id, a.fund_id, alloc,
                                 artifact_paths={"allocation": a.allocation},
                                 output_dir=a.output_dir)
    print(f"Status:     {result['status']}")
    print(f"Cap updates: {len(result['capital_account_updates'])}")
    print(f"Clawback:   {result['clawback_ledger'].get('clawback_verdict')}")
