# SPDX-License-Identifier: MIT
"""Text and CSV rendering for hall-booking-guard reports."""
from __future__ import annotations

import csv
import io
from typing import List


def render_text(report: dict, drafts: List[str]) -> str:
    s = report["summary"]
    lines = [
        f"Hall booking audit — {report['today']}",
        f"Bookings: {s['bookings']}  Critical: {s['critical']}  Warnings: {s['warnings']}",
        f"Double bookings: {s['double_bookings']}  Expired holds: {s['expired_holds']}",
        f"Balance due: Tk {s['balance_due_total']:,.0f}  Refunds due: Tk {s['refund_due_total']:,.0f}"
        f"  Deposits held: Tk {s['deposit_held_total']:,.0f}",
        f"Upcoming 30 days: {s['upcoming_30d']} event(s), estimated Tk {s['upcoming_30d_value']:,.0f}",
        "",
    ]
    if not report["findings"]:
        lines.append("No problems found. The diary and the money agree.")
    for f in report["findings"]:
        lines.append(f"[{f['severity'].upper()}] {f['booking_id']} {f['code']}: {f['message']}")
    if drafts:
        lines += ["", "Client message drafts (review before sending):"] + drafts
    return "\n".join(lines)


def render_csv(report: dict) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["booking_id", "code", "severity", "amount_tk", "message"])
    for f in report["findings"]:
        writer.writerow([f["booking_id"], f["code"], f["severity"], f["amount"], f["message"]])
    return out.getvalue()
