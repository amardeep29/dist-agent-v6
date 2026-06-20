#!/usr/bin/env python3
"""
IR / KYC staged-email drafting.

The distribution agent never sends mail. This module renders a STAGED draft
(HTML) summarizing per-LP KYC / validation status for the Investor Relations
team to review, action, and share. The draft carries a prominent
"DRAFT — not sent" banner and is written to disk only. Nothing is transmitted.

Mirrors the cap-call draft-not-send posture.
"""
import os
from datetime import datetime, timezone
from html import escape


# Status → (badge background, badge text colour) for quick visual triage.
_STATUS_COLORS = {
    "PASS": ("#1b7f3b", "#ffffff"),
    "SOFT_STOP": ("#b8860b", "#ffffff"),
    "HARD_STOP": ("#a11", "#ffffff"),
}


def _badge(status):
    bg, fg = _STATUS_COLORS.get(str(status).upper(), ("#555", "#ffffff"))
    return (f'<span style="display:inline-block;padding:2px 8px;border-radius:10px;'
            f'background:{bg};color:{fg};font-size:11px;font-weight:600;">'
            f'{escape(str(status))}</span>')


def _check_rows(checks):
    """Render the individual validation checks for one LP as table rows."""
    if not checks:
        return '<tr><td colspan="3" style="color:#888;">No checks recorded.</td></tr>'
    out = []
    for c in checks:
        name = c.get("check", c.get("field", ""))
        detail = c.get("detail", "")
        status = c.get("status", "")
        out.append(
            f'<tr>'
            f'<td style="padding:3px 10px;border-bottom:1px solid #eee;">{escape(str(name))}</td>'
            f'<td style="padding:3px 10px;border-bottom:1px solid #eee;">{_badge(status)}</td>'
            f'<td style="padding:3px 10px;border-bottom:1px solid #eee;color:#444;">{escape(str(detail))}</td>'
            f'</tr>'
        )
    return "\n".join(out)


def draft_ir_kyc_email(dist_id, fund_name, lp_results, out_path):
    """
    Write a STAGED IR/KYC summary email (HTML) to ``out_path``.

    Args:
        dist_id: distribution identifier (e.g. "DD-04").
        fund_name: fund display name.
        lp_results: list of per-LP validation dicts. Each dict is expected to
            carry ``lp_name`` (or ``name``), ``overall``, and ``checks``
            (a list of {check/field, status, detail}). Other keys are ignored.
        out_path: file path to write the HTML draft to.

    Returns:
        out_path (the file written). Nothing is ever sent.
    """
    lp_results = lp_results or []
    generated = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    total = len(lp_results)
    n_pass = sum(1 for r in lp_results if str(r.get("overall", "")).upper() == "PASS")
    n_soft = sum(1 for r in lp_results if str(r.get("overall", "")).upper() == "SOFT_STOP")
    n_hard = sum(1 for r in lp_results if str(r.get("overall", "")).upper() == "HARD_STOP")

    # Per-LP sections
    lp_blocks = []
    for r in lp_results:
        lp_name = r.get("lp_name", r.get("name", r.get("lp_id", "Unknown LP")))
        overall = r.get("overall", "")
        checks = r.get("checks", [])
        lp_blocks.append(f"""
        <div style="margin:14px 0;border:1px solid #e3e3e3;border-radius:6px;">
          <div style="padding:8px 12px;background:#f6f6f6;border-bottom:1px solid #e3e3e3;
                      display:flex;justify-content:space-between;align-items:center;">
            <strong>{escape(str(lp_name))}</strong>
            <span>Overall: {_badge(overall)}</span>
          </div>
          <table style="width:100%;border-collapse:collapse;font-size:13px;">
            <thead>
              <tr style="text-align:left;color:#666;">
                <th style="padding:4px 10px;">Check</th>
                <th style="padding:4px 10px;">Status</th>
                <th style="padding:4px 10px;">Detail</th>
              </tr>
            </thead>
            <tbody>
              {_check_rows(checks)}
            </tbody>
          </table>
        </div>""")

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>DRAFT IR/KYC Summary — {escape(str(dist_id))}</title>
</head>
<body style="font-family:-apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif;
             color:#222;max-width:840px;margin:0 auto;padding:16px;">

  <div style="background:#fff3cd;border:2px solid #b8860b;border-radius:6px;
              padding:10px 14px;margin-bottom:16px;font-weight:700;color:#7a5b00;
              text-align:center;letter-spacing:0.5px;">
    DRAFT — not sent. For IR team review and distribution only.
  </div>

  <p style="color:#555;margin:4px 0;"><strong>To:</strong> Investor Relations Team</p>
  <p style="color:#555;margin:4px 0;"><strong>Subject:</strong>
     [DRAFT] {escape(str(fund_name))} — Distribution {escape(str(dist_id))} — LP KYC / Validation Status</p>
  <p style="color:#999;margin:4px 0;font-size:12px;">Generated {generated} · This is a staged draft. The agent does not transmit email.</p>

  <hr style="border:none;border-top:1px solid #ddd;margin:14px 0;">

  <p>Team,</p>
  <p>Below is the pre-distribution KYC / validation status per LP for
     <strong>{escape(str(fund_name))}</strong>, distribution
     <strong>{escape(str(dist_id))}</strong>. Please review the flagged items
     (SOFT_STOP / HARD_STOP) and process / share with the relevant LPs as needed
     before notices are released.</p>

  <table style="border-collapse:collapse;margin:12px 0;font-size:14px;">
    <tr>
      <td style="padding:6px 16px;border:1px solid #ddd;">Total LPs</td>
      <td style="padding:6px 16px;border:1px solid #ddd;"><strong>{total}</strong></td>
    </tr>
    <tr>
      <td style="padding:6px 16px;border:1px solid #ddd;">Pass</td>
      <td style="padding:6px 16px;border:1px solid #ddd;">{n_pass}</td>
    </tr>
    <tr>
      <td style="padding:6px 16px;border:1px solid #ddd;">Soft stops</td>
      <td style="padding:6px 16px;border:1px solid #ddd;">{n_soft}</td>
    </tr>
    <tr>
      <td style="padding:6px 16px;border:1px solid #ddd;">Hard stops</td>
      <td style="padding:6px 16px;border:1px solid #ddd;">{n_hard}</td>
    </tr>
  </table>

  {''.join(lp_blocks)}

  <hr style="border:none;border-top:1px solid #ddd;margin:16px 0;">
  <p style="color:#999;font-size:12px;">
    This staged draft was produced by the Distribution Agent. It books nothing,
    moves no money, and sends no email. A human in IR reviews, finalizes, and
    sends. — DRAFT, not sent.
  </p>

</body>
</html>"""

    out_dir = os.path.dirname(out_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(out_path, "w") as f:
        f.write(html)
    return out_path


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description="Draft a staged IR/KYC summary email (never sends)")
    p.add_argument("--dist-id", required=True)
    p.add_argument("--fund-name", required=True)
    p.add_argument("--out", required=True)
    a = p.parse_args()
    demo = [
        {"lp_name": "Sample LP A", "overall": "PASS",
         "checks": [{"check": "kyc_aml", "status": "PASS", "detail": "KYC valid"}]},
        {"lp_name": "Sample LP B", "overall": "SOFT_STOP",
         "checks": [{"check": "tax_withholding", "status": "SOFT_STOP", "detail": "W-8 pending"}]},
    ]
    path = draft_ir_kyc_email(a.dist_id, a.fund_name, demo, a.out)
    print(f"Staged IR draft (NOT sent): {path}")
