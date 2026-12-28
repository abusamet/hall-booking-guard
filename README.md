<p align="center"><img src="assets/banner.svg" alt="hall-booking-guard" width="100%"></p>

<h1 align="center">hall-booking-guard</h1>

<p align="center"><b>No double-booked Fridays. No forgotten deposits.</b><br>
Offline audit for Bangladesh convention &amp; community hall bookings — the diary and the money, checked together.</p>

<p align="center">
<img src="https://img.shields.io/badge/license-MIT-green" alt="License: MIT">
<img src="https://img.shields.io/github/actions/workflow/status/abusamet/hall-booking-guard/ci.yml?branch=main" alt="CI">
<img src="https://img.shields.io/badge/version-0.1.0-blue" alt="Version 0.1.0">
<img src="https://img.shields.io/badge/python-3.9%2B-yellow" alt="Python 3.9+">
<img src="https://img.shields.io/badge/PRs-welcome-brightgreen" alt="PRs Welcome">
</p>

## Why this exists

Most convention halls and community centres in Dhaka still run on a booking
diary, a phone full of WhatsApp messages, and a separate accounts book. It
works on a quiet week. Then wedding season arrives: two families are promised
the same hall on the same Friday, a provisional hold from last month still
blocks a date nobody paid for, the kitchen learns the guest count changed,
and nobody can say whose security deposit is still sitting in the drawer.

`hall-booking-guard` reads the booking export you already keep and audits it
the way a careful manager would — shifts, holds, advances, plate counts,
deposits, and cancellation refunds — then drafts the client messages in
English or Bangla for you to review and send. It runs 100% offline with zero
dependencies; client phone numbers are masked in every report.

## Key features

- **Double-booking detection** — same hall, same date, overlapping shift
  (`morning` / `evening` / `full_day`); cancelled bookings free the hall.
- **Provisional hold expiry** — holds past their `hold_until` (or booked-on
  plus your hold window) are flagged so the date can be released or sold.
- **Advance & balance checks** — confirmed bookings under your minimum
  advance percent, and balances still due inside the catering deadline.
- **Extra plates** — final bill uses the larger of booked vs actual guests,
  with the extra plate charge spelled out.
- **Security deposits** — deposits still held after your return window.
- **Cancellation refunds** — your own written refund tiers
  (`--cancel-tiers "180:95,90:90,15:60,1:10,0:0"`), refund still owed vs
  refund overpaid.
- **Capacity, missing phones, shifted dates, overpayments** — the small
  diary errors that become wedding-day arguments.
- **EN/BN client drafts** — hold expiry, balance due, deposit return, and
  refund messages with real figures and masked numbers.
- **Text / JSON / CSV reports** and a `--strict` exit code for scheduled runs.

## Architecture

<p align="center"><img src="assets/architecture.svg" alt="Architecture" width="100%"></p>

Booking CSV → audit engine (shift overlap, hold windows, money maths,
refund tiers) → findings by severity → EN/BN drafts you send yourself.
Nothing leaves the machine.

## Quick start

```bash
git clone https://github.com/abusamet/hall-booking-guard.git
cd hall-booking-guard
python -m hall_booking_guard examples/bookings.csv --today 2026-12-28 \
  --capacity "Gold Hall:500,Silver Hall:300"
```

Verified output on the bundled fictional example:

```text
Hall booking audit — 2026-12-28
Bookings: 6  Critical: 5  Warnings: 4
Double bookings: 1  Expired holds: 1
Balance due: Tk 147,000  Refunds due: Tk 60,000  Deposits held: Tk 20,000
Upcoming 30 days: 4 event(s), estimated Tk 1,082,500

[CRITICAL] B-101 DOUBLE_BOOKING: Gold Hall on 2027-01-15 (evening) clashes with booking B-102 (evening). One family must move or be refunded.
[CRITICAL] B-103 HOLD_EXPIRED: Provisional hold expired on 2026-12-26; release the date or take the advance now.
[CRITICAL] B-104 BALANCE_DUE_SOON: Event in 2 day(s) and Tk 132,500 is still due (final bill Tk 202,500 + deposit Tk 10,000 - paid Tk 80,000).
[WARNING] B-105 DEPOSIT_HELD: Security deposit Tk 20,000 still held 10 days after the event; return it or record damage.
[WARNING] B-106 REFUND_DUE: Cancelled 47 day(s) before the event: 75% of Tk 80,000 paid is refundable, Tk 60,000 still owed.
```

Your own diary, with your venue's policy:

```bash
python -m hall_booking_guard bookings.csv \
  --capacity "Gold Hall:500,Silver Hall:300" \
  --advance-min-pct 50 --catering-due-days 3 --deposit-return-days 7 \
  --cancel-tiers "180:95,90:90,31:75,15:60,8:25,1:10,0:0" \
  --lang bn --strict --out report.txt
```

CSV columns are documented by `examples/bookings.csv`
(`booking_id,hall,event_date,shift,status,client,phone,guests_expected,
guests_actual,hall_rent,plate_rate,extras,security_deposit,paid,
deposit_returned,refund_paid,booked_on,hold_until,cancelled_on,shifted_from`).
Only the first five are required; the rest default to zero/blank.

Run the tests:

```bash
python -m pytest -q
```

## Agentic prompts & automation

- [`prompts/system_agent.md`](prompts/system_agent.md) — a booking-desk
  agent prompt that answers only from the audit output, never invents
  availability or rates, and escalates double bookings and refund disputes.
- [`prompts/automation_workflow.md`](prompts/automation_workflow.md) — the
  daily diary-audit routine, including the `--strict` gate before taking
  new bookings.

## Roadmap

- Multi-day event spans and per-hall shift definitions
- Quotation-vs-final-bill variance report
- Optional Bangla-digit CSV input

## Honest limitations

- This is an auditor, not a booking system: it reads a CSV export and
  reports; it does not take bookings, payments, or send messages.
- Default advance percent and refund tiers are examples. Set them to your
  venue's written policy — the tool never treats them as universal rules.
- It is not published on PyPI; clone the repo and run it with Python 3.9+.

## Contributing

Issues and pull requests are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).
Keep it offline and dependency-free, and use fictional sample data only.

## License

MIT © 2026 Abu Samet Ibna Haque — see [LICENSE](LICENSE).
