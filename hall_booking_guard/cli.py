# SPDX-License-Identifier: MIT
"""Command line interface for hall-booking-guard."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date

from .core import (Policy, audit, draft_messages, parse_bookings,
                   parse_cancel_tiers, parse_capacities)
from .report import render_csv, render_text


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="hall-booking-guard",
        description="Audit a convention/community hall booking CSV for double bookings, "
                    "expired holds, unpaid balances, held deposits and refund dues.")
    p.add_argument("csv_file", help="booking CSV export (see examples/bookings.csv)")
    p.add_argument("--today", default=None, help="audit date YYYY-MM-DD (default: today)")
    p.add_argument("--format", choices=("text", "json", "csv"), default="text")
    p.add_argument("--lang", choices=("en", "bn"), default="en",
                   help="language of client message drafts")
    p.add_argument("--advance-min-pct", type=float, default=50.0,
                   help="minimum advance percent to confirm (default 50)")
    p.add_argument("--catering-due-days", type=int, default=3,
                   help="balance must be clear this many days before the event (default 3)")
    p.add_argument("--deposit-return-days", type=int, default=7,
                   help="security deposit should be returned within this many days (default 7)")
    p.add_argument("--hold-days", type=int, default=2,
                   help="provisional hold length when hold_until is blank (default 2)")
    p.add_argument("--capacity", default="",
                   help='hall capacities, e.g. "Gold Hall:500,Silver Hall:300"')
    p.add_argument("--cancel-tiers", default="",
                   help='refund tiers "days:pct,..." e.g. "180:95,90:90,15:60,1:10,0:0"')
    p.add_argument("--strict", action="store_true",
                   help="exit 1 when any critical finding exists")
    p.add_argument("--out", default=None, help="write the report to this file instead of stdout")
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    with open(args.csv_file, encoding="utf-8-sig") as fh:
        bookings = parse_bookings(fh.read())
    policy = Policy(
        advance_min_pct=args.advance_min_pct,
        catering_due_days=args.catering_due_days,
        deposit_return_days=args.deposit_return_days,
        hold_days=args.hold_days,
        capacities=parse_capacities(args.capacity) if args.capacity else {},
    )
    if args.cancel_tiers:
        policy.cancel_tiers = parse_cancel_tiers(args.cancel_tiers)
    today = date.fromisoformat(args.today) if args.today else date.today()
    report = audit(bookings, today, policy)
    if args.format == "json":
        output = json.dumps(report, ensure_ascii=False, indent=2)
    elif args.format == "csv":
        output = render_csv(report)
    else:
        output = render_text(report, draft_messages(bookings, report, args.lang))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(output + "\n")
    else:
        print(output)
    if args.strict and report["summary"]["critical"]:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
