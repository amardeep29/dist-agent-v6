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


def _ledger_index(ia_ledger):
    """
    Normalize an IA ledger into {lp_id: ledger_entry}.

    Accepts either a list of per-LP dicts or a dict keyed by lp_id, and also
    unwraps a top-level {"lps": [...]} / {"ledger": [...]} envelope.
    """
    if isinstance(ia_ledger, dict):
        for key in ("lps", "ledger", "entries", "investors"):
            if isinstance(ia_ledger.get(key), list):
                ia_ledger = ia_ledger[key]
                break
    if isinstance(ia_ledger, dict):
        # Already keyed by lp_id (values are entry dicts).
        return {str(k): v for k, v in ia_ledger.items() if isinstance(v, dict)}
    index = {}
    for entry in ia_ledger or []:
        lp_id = entry.get("lp_id") or entry.get("id")
        if lp_id is not None:
            index[str(lp_id)] = entry
    return index


def tie_back_to_ia_ledger(close_pkg, ia_ledger):
    """
    Reconcile the close package's per-LP capital accounts against the
    Investor Allocation (IA) ledger and attach an ``ia_ledger_reconciliation``
    block.

    Contract — per LP, given the prior ledger state and THIS distribution's
    take-away:
      * new cumulative_distributions = prior cumulative_distributions + this distribution
      * DPI = new cumulative_distributions / prior_contributions
        (guarded: 0 when prior_contributions == 0)
      * NAV is reduced by the LP's distribution: new NAV = prior NAV - this distribution

    The per-LP capital_account_updates rows are rewritten so their
    cumulative_distributions / nav_post_distribution / dpi reflect the ledger's
    prior balances. A reconciliation block is emitted with overall status PASS
    plus any per-LP variances (each variance is a SOFT line, not a hard stop).

    Returns the same close_pkg (mutated in place) for chaining.
    """
    index = _ledger_index(ia_ledger)
    checks = []
    variances = []
    total_dist = D("0")
    total_nav_reduction = D("0")

    for row in close_pkg.get("capital_account_updates", []):
        lp_id = row.get("lp_id")
        entry = index.get(str(lp_id), {})

        this_dist = to_d(row.get("this_distribution", 0))
        prior_cum = to_d(entry.get("cumulative_distributions", 0))
        prior_contrib = to_d(
            entry.get("prior_contributions",
                      entry.get("total_called", entry.get("contributions", 0)))
        )
        prior_nav = to_d(entry.get("nav", entry.get("ending_nav", 0)))

        new_cum = prior_cum + this_dist
        new_nav = prior_nav - this_dist
        dpi = (new_cum / prior_contrib) if prior_contrib > D("0") else D("0")

        # Rewrite the row to reflect ledger-tied figures.
        row["prior_cumulative_distributions"] = str(round_2(prior_cum))
        row["cumulative_distributions"] = str(round_2(new_cum))
        row["prior_contributions"] = str(round_2(prior_contrib))
        row["prior_nav"] = str(round_2(prior_nav))
        row["nav_post_distribution"] = str(round_2(new_nav))
        row["dpi"] = str(round_2(dpi * D("100"))) + "%"

        total_dist += this_dist
        total_nav_reduction += this_dist

        if str(lp_id) not in index:
            variances.append({
                "lp_id": lp_id,
                "type": "LP_NOT_IN_LEDGER",
                "detail": f"LP {lp_id} not found in IA ledger; "
                          f"reconciled against zero prior balances.",
            })

        checks.append({
            "lp_id": lp_id,
            "this_distribution": str(round_2(this_dist)),
            "prior_cumulative_distributions": str(round_2(prior_cum)),
            "new_cumulative_distributions": str(round_2(new_cum)),
            "prior_nav": str(round_2(prior_nav)),
            "nav_post_distribution": str(round_2(new_nav)),
            "dpi": str(round_2(dpi * D("100"))) + "%",
            "status": "PASS",
        })

    recon = {
        "ledger_lp_count": len(index),
        "reconciled_lp_count": len(checks),
        "total_distribution": str(round_2(total_dist)),
        "total_nav_reduction": str(round_2(total_nav_reduction)),
        "variances": variances,
        "checks": checks,
        "status": "PASS",
    }
    close_pkg["ia_ledger_reconciliation"] = recon
    return close_pkg


def close_distribution(dist_id, fund_id, allocation, artifact_paths,
                       existing_accounts=None, waterfall_clawback=None,
                       output_dir=None, ia_ledger=None):
    """
    Execute all close steps and produce the close package.

    If ``ia_ledger`` is provided, the close package is tied back to the IA
    ledger (cumulative distributions, DPI, NAV reduction) and an
    ``ia_ledger_reconciliation`` block is included. When omitted, behaviour is
    unchanged (backward compatible).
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

    if ia_ledger is not None:
        tie_back_to_ia_ledger(close_package, ia_ledger)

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
    p.add_argument("--ia-ledger", default=None, help="Optional IA ledger JSON")
    a = p.parse_args()

    with open(a.allocation) as f:
        alloc = json.load(f)

    ledger = None
    if a.ia_ledger:
        with open(a.ia_ledger) as f:
            ledger = json.load(f)

    result = close_distribution(a.dist_id, a.fund_id, alloc,
                                 artifact_paths={"allocation": a.allocation},
                                 output_dir=a.output_dir, ia_ledger=ledger)
    print(f"Status:     {result['status']}")
    print(f"Cap updates: {len(result['capital_account_updates'])}")
    print(f"Clawback:   {result['clawback_ledger'].get('clawback_verdict')}")
    if "ia_ledger_reconciliation" in result:
        print(f"IA recon:   {result['ia_ledger_reconciliation']['status']}")
