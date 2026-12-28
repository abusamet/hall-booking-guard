# SPDX-License-Identifier: MIT
"""Core audit logic for hall-booking-guard.

Author: Abu Samet Ibna Haque

Everything runs offline on the venue's own booking CSV export. No network,
no accounts, no third-party packages. Money is handled in taka as floats
rounded to two decimals at report time; policy numbers (advance percent,
cancellation tiers, deadlines) are supplied by the venue, never assumed to
be universal rules.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

SHIFTS = ("morning", "evening", "full_day")
STATUSES = ("provisional", "confirmed", "completed", "cancelled")
ACTIVE = ("provisional", "confirmed")

# Example cancellation tiers: (minimum days before event, refund percent).
# Venues must replace these with their own written policy via --cancel-tiers.
DEFAULT_CANCEL_TIERS: Tuple[Tuple[int, float], ...] = (
    (180, 95.0), (90, 90.0), (31, 75.0), (15, 60.0), (8, 25.0), (1, 10.0), (0, 0.0),
)


@dataclass
class Policy:
    advance_min_pct: float = 50.0
    catering_due_days: int = 3
    deposit_return_days: int = 7
    hold_days: int = 2
    cancel_tiers: Tuple[Tuple[int, float], ...] = DEFAULT_CANCEL_TIERS
    capacities: Dict[str, int] = field(default_factory=dict)


@dataclass
class Booking:
    booking_id: str
    hall: str
    event_date: Optional[date]
    shift: str
    status: str
    client: str = ""
    phone: str = ""
    guests_expected: int = 0
    guests_actual: int = 0
    hall_rent: float = 0.0
    plate_rate: float = 0.0
    extras: float = 0.0
    security_deposit: float = 0.0
    paid: float = 0.0
    deposit_returned: float = 0.0
    refund_paid: float = 0.0
    booked_on: Optional[date] = None
    hold_until: Optional[date] = None
    cancelled_on: Optional[date] = None
    shifted_from: str = ""

    @property
    def plates_billed(self) -> int:
        return max(self.guests_expected, self.guests_actual)

    @property
    def estimated_total(self) -> float:
        return self.hall_rent + self.guests_expected * self.plate_rate + self.extras

    @property
    def final_total(self) -> float:
        return self.hall_rent + self.plates_billed * self.plate_rate + self.extras

    @property
    def balance(self) -> float:
        return round(self.final_total + self.security_deposit - self.paid, 2)


@dataclass
class Finding:
    booking_id: str
    code: str
    severity: str  # critical | warning | info
    message: str
    amount: float = 0.0


def _num(value: str) -> float:
    value = (value or "").strip().replace(",", "").replace("Tk", "").strip()
    if not value:
        return 0.0
    return float(value)


def _int(value: str) -> int:
    return int(round(_num(value)))


def _date(value: str) -> Optional[date]:
    value = (value or "").strip()
    if not value:
        return None
    return date.fromisoformat(value)


def parse_bookings(text: str) -> List[Booking]:
    reader = csv.DictReader(io.StringIO(text))
    required = {"booking_id", "hall", "event_date", "shift", "status"}
    if reader.fieldnames is None or not required.issubset({h.strip() for h in reader.fieldnames}):
        raise ValueError("CSV must include columns: " + ", ".join(sorted(required)))
    bookings: List[Booking] = []
    for row in reader:
        row = {(k or "").strip(): (v or "").strip() for k, v in row.items()}
        if not row.get("booking_id"):
            continue
        shift = row["shift"].lower().replace(" ", "_").replace("-", "_")
        if shift in ("fullday", "full"):
            shift = "full_day"
        status = row["status"].lower()
        bookings.append(Booking(
            booking_id=row["booking_id"], hall=row["hall"],
            event_date=_date(row["event_date"]), shift=shift, status=status,
            client=row.get("client", ""), phone=row.get("phone", ""),
            guests_expected=_int(row.get("guests_expected", "")),
            guests_actual=_int(row.get("guests_actual", "")),
            hall_rent=_num(row.get("hall_rent", "")),
            plate_rate=_num(row.get("plate_rate", "")),
            extras=_num(row.get("extras", "")),
            security_deposit=_num(row.get("security_deposit", "")),
            paid=_num(row.get("paid", "")),
            deposit_returned=_num(row.get("deposit_returned", "")),
            refund_paid=_num(row.get("refund_paid", "")),
            booked_on=_date(row.get("booked_on", "")),
            hold_until=_date(row.get("hold_until", "")),
            cancelled_on=_date(row.get("cancelled_on", "")),
            shifted_from=row.get("shifted_from", ""),
        ))
    return bookings


def mask_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) < 7:
        return "***" if digits else ""
    return digits[:4] + "***" + digits[-3:]


def shifts_overlap(a: str, b: str) -> bool:
    return a == b or a == "full_day" or b == "full_day"


def refund_percent(days_before: int, tiers: Sequence[Tuple[int, float]]) -> float:
    for minimum, pct in sorted(tiers, key=lambda t: -t[0]):
        if days_before >= minimum:
            return pct
    return 0.0


def parse_cancel_tiers(text: str) -> Tuple[Tuple[int, float], ...]:
    tiers = []
    for part in text.split(","):
        days, pct = part.split(":")
        tiers.append((int(days.strip()), float(pct.strip())))
    if not tiers:
        raise ValueError("cancel tiers must not be empty")
    return tuple(tiers)


def parse_capacities(text: str) -> Dict[str, int]:
    caps: Dict[str, int] = {}
    for part in text.split(","):
        if not part.strip():
            continue
        hall, cap = part.rsplit(":", 1)
        caps[hall.strip().lower()] = int(cap.strip())
    return caps


def audit(bookings: List[Booking], today: date, policy: Policy) -> dict:
    findings: List[Finding] = []

    def add(b: Booking, code: str, severity: str, message: str, amount: float = 0.0) -> None:
        findings.append(Finding(b.booking_id, code, severity, message, round(amount, 2)))

    # Double bookings: same hall, same date, overlapping shift, both active.
    active = [b for b in bookings if b.status in ACTIVE and b.event_date]
    for i, a in enumerate(active):
        for b in active[i + 1:]:
            if (a.hall.lower() == b.hall.lower() and a.event_date == b.event_date
                    and shifts_overlap(a.shift, b.shift)):
                add(a, "DOUBLE_BOOKING", "critical",
                    f"{a.hall} on {a.event_date} ({a.shift}) clashes with booking "
                    f"{b.booking_id} ({b.shift}). One family must move or be refunded.")
                add(b, "DOUBLE_BOOKING", "critical",
                    f"{b.hall} on {b.event_date} ({b.shift}) clashes with booking "
                    f"{a.booking_id} ({a.shift}). One family must move or be refunded.")

    for b in bookings:
        if b.shift not in SHIFTS:
            add(b, "UNKNOWN_SHIFT", "warning", f"Shift '{b.shift}' is not morning/evening/full_day.")
        if b.status not in STATUSES:
            add(b, "UNKNOWN_STATUS", "warning", f"Status '{b.status}' is not a known booking status.")
        if b.event_date is None:
            add(b, "MISSING_DATE", "critical", "Booking has no event date.")
            continue
        if b.status in ACTIVE and not re.sub(r"\D", "", b.phone):
            add(b, "MISSING_PHONE", "warning", "No client phone on file; confirmation cannot be sent.")
        if b.shifted_from:
            add(b, "DATE_SHIFTED", "info",
                f"Date was shifted from {b.shifted_from}; confirm the old date is released in the diary.")

        capacity = policy.capacities.get(b.hall.lower())
        if capacity and max(b.guests_expected, b.guests_actual) > capacity:
            add(b, "CAPACITY_EXCEEDED", "critical",
                f"{max(b.guests_expected, b.guests_actual)} guests exceed {b.hall} capacity {capacity}.")

        if b.status == "provisional":
            hold_until = b.hold_until or (
                b.booked_on + timedelta(days=policy.hold_days) if b.booked_on else None)
            if hold_until is None:
                add(b, "HOLD_WITHOUT_DEADLINE", "warning",
                    "Provisional hold has no hold_until/booked_on date, so it can block the hall forever.")
            elif hold_until < today:
                add(b, "HOLD_EXPIRED", "critical",
                    f"Provisional hold expired on {hold_until}; release the date or take the advance now.")
            elif hold_until <= today + timedelta(days=1):
                add(b, "HOLD_EXPIRING", "warning",
                    f"Provisional hold expires on {hold_until}; call the client today.")
            if b.event_date < today:
                add(b, "PAST_PROVISIONAL", "warning",
                    f"Provisional booking date {b.event_date} is already past.")

        if b.status == "confirmed":
            required_advance = b.estimated_total * policy.advance_min_pct / 100.0
            if b.paid < required_advance:
                add(b, "UNDER_ADVANCE", "warning",
                    f"Paid Tk {b.paid:,.0f} is below the {policy.advance_min_pct:.0f}% advance "
                    f"of Tk {required_advance:,.0f} on the estimated Tk {b.estimated_total:,.0f}.",
                    required_advance - b.paid)
            days_to_event = (b.event_date - today).days
            if 0 <= days_to_event <= policy.catering_due_days and b.balance > 0:
                add(b, "BALANCE_DUE_SOON", "critical",
                    f"Event in {days_to_event} day(s) and Tk {b.balance:,.0f} is still due "
                    f"(final bill Tk {b.final_total:,.0f} + deposit Tk {b.security_deposit:,.0f} "
                    f"- paid Tk {b.paid:,.0f}).", b.balance)
            if b.event_date < today:
                add(b, "PAST_CONFIRMED", "warning",
                    "Confirmed booking date has passed; mark it completed or cancelled.")

        if b.guests_actual > b.guests_expected and b.guests_expected > 0:
            extra = (b.guests_actual - b.guests_expected) * b.plate_rate
            add(b, "EXTRA_PLATES", "info",
                f"{b.guests_actual - b.guests_expected} extra guest(s) over the booked "
                f"{b.guests_expected}; extra plate charge Tk {extra:,.0f}.", extra)

        if b.status == "completed" or (b.status == "confirmed" and b.event_date < today):
            if b.balance > 0:
                add(b, "OVERDUE_BALANCE", "critical",
                    f"Event is over and Tk {b.balance:,.0f} is still unpaid.", b.balance)
            deposit_held = round(b.security_deposit - b.deposit_returned, 2)
            if deposit_held > 0 and b.event_date + timedelta(days=policy.deposit_return_days) < today:
                add(b, "DEPOSIT_HELD", "warning",
                    f"Security deposit Tk {deposit_held:,.0f} still held "
                    f"{(today - b.event_date).days} days after the event; return it or record damage.",
                    deposit_held)

        if b.paid > b.final_total + b.security_deposit and b.status != "cancelled":
            add(b, "OVERPAID", "warning",
                f"Paid Tk {b.paid:,.0f} exceeds bill plus deposit "
                f"Tk {b.final_total + b.security_deposit:,.0f}.",
                b.paid - b.final_total - b.security_deposit)

        if b.status == "cancelled":
            cancelled_on = b.cancelled_on or today
            days_before = (b.event_date - cancelled_on).days
            pct = refund_percent(days_before, policy.cancel_tiers)
            refund_due = round(b.paid * pct / 100.0 - b.refund_paid, 2)
            if refund_due > 0:
                add(b, "REFUND_DUE", "warning",
                    f"Cancelled {days_before} day(s) before the event: {pct:.0f}% of "
                    f"Tk {b.paid:,.0f} paid is refundable, Tk {refund_due:,.0f} still owed.",
                    refund_due)
            elif b.refund_paid > b.paid * pct / 100.0:
                add(b, "REFUND_OVERPAID", "warning",
                    f"Refund paid Tk {b.refund_paid:,.0f} exceeds the {pct:.0f}% policy refund "
                    f"Tk {b.paid * pct / 100.0:,.0f}.", b.refund_paid - b.paid * pct / 100.0)

    upcoming = [b for b in bookings if b.status in ACTIVE and b.event_date
                and today <= b.event_date <= today + timedelta(days=30)]
    summary = {
        "bookings": len(bookings),
        "critical": sum(1 for f in findings if f.severity == "critical"),
        "warnings": sum(1 for f in findings if f.severity == "warning"),
        "double_bookings": sum(1 for f in findings if f.code == "DOUBLE_BOOKING") // 2,
        "expired_holds": sum(1 for f in findings if f.code == "HOLD_EXPIRED"),
        "balance_due_total": round(sum(f.amount for f in findings
                                       if f.code in ("BALANCE_DUE_SOON", "OVERDUE_BALANCE")), 2),
        "refund_due_total": round(sum(f.amount for f in findings if f.code == "REFUND_DUE"), 2),
        "deposit_held_total": round(sum(f.amount for f in findings if f.code == "DEPOSIT_HELD"), 2),
        "upcoming_30d": len(upcoming),
        "upcoming_30d_value": round(sum(b.estimated_total for b in upcoming), 2),
    }
    return {"today": today.isoformat(), "summary": summary,
            "findings": [f.__dict__ for f in findings],
            "bookings": [_booking_row(b) for b in bookings]}


def _booking_row(b: Booking) -> dict:
    return {
        "booking_id": b.booking_id, "hall": b.hall,
        "event_date": b.event_date.isoformat() if b.event_date else "",
        "shift": b.shift, "status": b.status, "client": b.client,
        "phone_masked": mask_phone(b.phone),
        "estimated_total": round(b.estimated_total, 2),
        "final_total": round(b.final_total, 2),
        "balance": b.balance,
    }


def draft_messages(bookings: List[Booking], report: dict, lang: str = "en") -> List[str]:
    """Ready-to-send client drafts for the findings that need a phone call."""
    by_id = {b.booking_id: b for b in bookings}
    drafts: List[str] = []
    seen = set()
    for f in report["findings"]:
        key = (f["booking_id"], f["code"])
        if key in seen or f["code"] not in (
                "HOLD_EXPIRED", "HOLD_EXPIRING", "BALANCE_DUE_SOON",
                "OVERDUE_BALANCE", "DEPOSIT_HELD", "REFUND_DUE", "UNDER_ADVANCE"):
            continue
        seen.add(key)
        b = by_id[f["booking_id"]]
        amount = f"Tk {f['amount']:,.0f}"
        if lang == "bn":
            text = {
                "HOLD_EXPIRED": f"আসসালামু আলাইকুম {b.client}, {b.event_date} তারিখে {b.hall} হলের অস্থায়ী বুকিংয়ের সময় শেষ হয়ে গেছে। তারিখটি রাখতে চাইলে আজই অগ্রিম জমা দিয়ে নিশ্চিত করুন।",
                "HOLD_EXPIRING": f"আসসালামু আলাইকুম {b.client}, {b.event_date} তারিখে {b.hall} হলের অস্থায়ী বুকিং শীঘ্রই শেষ হচ্ছে। অগ্রিম জমা দিয়ে বুকিং নিশ্চিত করুন।",
                "BALANCE_DUE_SOON": f"আসসালামু আলাইকুম {b.client}, {b.event_date} তারিখের অনুষ্ঠানের জন্য {amount} বাকি আছে। অনুষ্ঠানের আগেই পরিশোধের অনুরোধ রইল।",
                "OVERDUE_BALANCE": f"আসসালামু আলাইকুম {b.client}, {b.event_date} তারিখের অনুষ্ঠানের {amount} এখনো বাকি আছে। দয়া করে পরিশোধ করুন।",
                "DEPOSIT_HELD": f"আসসালামু আলাইকুম {b.client}, আপনার জামানতের {amount} ফেরত দেওয়ার জন্য প্রস্তুত। রসিদ নিয়ে অফিসে আসুন।",
                "REFUND_DUE": f"আসসালামু আলাইকুম {b.client}, বাতিল করা বুকিংয়ের ফেরত {amount} প্রস্তুত। রসিদ নিয়ে অফিসে আসুন।",
                "UNDER_ADVANCE": f"আসসালামু আলাইকুম {b.client}, {b.event_date} তারিখের বুকিং নিশ্চিত করতে আরও {amount} অগ্রিম প্রয়োজন।",
            }[f["code"]]
        else:
            text = {
                "HOLD_EXPIRED": f"Assalamu alaikum {b.client}, your provisional hold on {b.hall} for {b.event_date} has expired. To keep the date, please pay the advance today.",
                "HOLD_EXPIRING": f"Assalamu alaikum {b.client}, your provisional hold on {b.hall} for {b.event_date} expires soon. Please pay the advance to confirm.",
                "BALANCE_DUE_SOON": f"Assalamu alaikum {b.client}, {amount} is still due for your {b.event_date} event at {b.hall}. Please clear it before the function.",
                "OVERDUE_BALANCE": f"Assalamu alaikum {b.client}, {amount} from your {b.event_date} event at {b.hall} is still unpaid. Please settle it soon.",
                "DEPOSIT_HELD": f"Assalamu alaikum {b.client}, your security deposit of {amount} is ready to return. Please bring your receipt to the office.",
                "REFUND_DUE": f"Assalamu alaikum {b.client}, your cancellation refund of {amount} is ready. Please bring your receipt to the office.",
                "UNDER_ADVANCE": f"Assalamu alaikum {b.client}, a further {amount} advance is needed to confirm your {b.event_date} booking at {b.hall}.",
            }[f["code"]]
        drafts.append(f"[{b.booking_id} {f['code']} -> {mask_phone(b.phone)}] {text}")
    return drafts
