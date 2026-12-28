# SPDX-License-Identifier: MIT
import os
import sys
from datetime import date

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from hall_booking_guard.core import (Policy, audit, draft_messages,
                                     mask_phone, parse_bookings,
                                     parse_cancel_tiers, refund_percent,
                                     shifts_overlap)

TODAY = date(2026, 12, 28)
HEADER = ("booking_id,hall,event_date,shift,status,client,phone,guests_expected,"
          "guests_actual,hall_rent,plate_rate,extras,security_deposit,paid,"
          "deposit_returned,refund_paid,booked_on,hold_until,cancelled_on,shifted_from\n")


def run(rows, policy=None):
    bookings = parse_bookings(HEADER + rows)
    return bookings, audit(bookings, TODAY, policy or Policy())


def codes(report):
    return [f["code"] for f in report["findings"]]


def test_double_booking_same_shift():
    _, r = run("A,Gold,2027-01-15,evening,confirmed,X,0171,100,0,1000,10,0,0,5000,0,0,2026-12-01,,,\n"
               "B,Gold,2027-01-15,evening,confirmed,Y,0172,100,0,1000,10,0,0,5000,0,0,2026-12-01,,,\n")
    assert codes(r).count("DOUBLE_BOOKING") == 2
    assert r["summary"]["double_bookings"] == 1


def test_morning_evening_no_clash_full_day_clashes():
    assert not shifts_overlap("morning", "evening")
    assert shifts_overlap("full_day", "morning")
    _, r = run("A,Gold,2027-01-15,morning,confirmed,X,0171,100,0,1000,10,0,0,5000,0,0,2026-12-01,,,\n"
               "B,Gold,2027-01-15,evening,confirmed,Y,0172,100,0,1000,10,0,0,5000,0,0,2026-12-01,,,\n")
    assert "DOUBLE_BOOKING" not in codes(r)


def test_cancelled_booking_frees_hall():
    _, r = run("A,Gold,2027-01-15,evening,confirmed,X,0171,100,0,1000,10,0,0,5000,0,0,2026-12-01,,,\n"
               "B,Gold,2027-01-15,evening,cancelled,Y,0172,100,0,1000,10,0,0,0,0,0,2026-12-01,,2026-12-20,\n")
    assert "DOUBLE_BOOKING" not in codes(r)


def test_expired_and_expiring_holds():
    _, r = run("A,Gold,2027-02-01,evening,provisional,X,0171,100,0,1000,10,0,0,0,0,0,2026-12-20,2026-12-22,,\n"
               "B,Silver,2027-02-02,evening,provisional,Y,0172,100,0,1000,10,0,0,0,0,0,2026-12-27,2026-12-29,,\n")
    assert "HOLD_EXPIRED" in codes(r) and "HOLD_EXPIRING" in codes(r)


def test_hold_deadline_from_booked_on():
    _, r = run("A,Gold,2027-02-01,evening,provisional,X,0171,100,0,1000,10,0,0,0,0,0,2026-12-20,,,\n")
    assert "HOLD_EXPIRED" in codes(r)


def test_under_advance_and_balance_due_soon():
    _, r = run("A,Gold,2026-12-30,evening,confirmed,X,0171,100,0,10000,100,0,1000,2000,0,0,2026-12-01,,,\n")
    assert "UNDER_ADVANCE" in codes(r)
    assert "BALANCE_DUE_SOON" in codes(r)
    assert r["summary"]["balance_due_total"] == 19000


def test_extra_plates_billed_on_actual():
    bookings, r = run("A,Gold,2026-12-20,evening,completed,X,0171,100,120,10000,100,0,0,22000,0,0,2026-11-01,,,\n")
    assert bookings[0].final_total == 22000
    assert "EXTRA_PLATES" in codes(r)
    assert "OVERDUE_BALANCE" not in codes(r)


def test_overdue_balance_and_deposit_held():
    _, r = run("A,Gold,2026-12-10,evening,completed,X,0171,100,100,10000,100,0,5000,15000,0,0,2026-11-01,,,\n")
    assert "OVERDUE_BALANCE" in codes(r)
    assert "DEPOSIT_HELD" in codes(r)
    assert r["summary"]["deposit_held_total"] == 5000


def test_cancellation_refund_tiers():
    assert refund_percent(200, Policy().cancel_tiers) == 95
    assert refund_percent(20, Policy().cancel_tiers) == 60
    assert refund_percent(3, Policy().cancel_tiers) == 10
    _, r = run("A,Gold,2027-01-17,evening,cancelled,X,0171,100,0,10000,100,0,0,10000,0,1000,2026-12-01,,2026-12-28,\n")
    # 20 days before -> 60% of 10000 = 6000, minus 1000 already refunded.
    assert r["summary"]["refund_due_total"] == 5000


def test_custom_cancel_tiers():
    tiers = parse_cancel_tiers("30:80,0:0")
    assert refund_percent(45, tiers) == 80
    assert refund_percent(10, tiers) == 0


def test_capacity_and_overpaid_and_missing_phone():
    policy = Policy(capacities={"gold": 300})
    _, r = run("A,Gold,2027-03-01,evening,confirmed,X,,400,0,10000,100,0,0,999999,0,0,2026-12-01,,,\n", policy)
    assert "CAPACITY_EXCEEDED" in codes(r)
    assert "OVERPAID" in codes(r)
    assert "MISSING_PHONE" in codes(r)


def test_phone_masking_and_drafts():
    assert mask_phone("01710000001") == "0171***001"
    bookings, r = run("A,Gold,2027-02-01,evening,provisional,Rahim,01710000001,100,0,1000,10,0,0,0,0,0,2026-12-20,2026-12-22,,\n")
    drafts = draft_messages(bookings, r, "en")
    assert drafts and "0171***001" in drafts[0] and "Rahim" in drafts[0]
    assert draft_messages(bookings, r, "bn")


def test_clean_booking_no_findings():
    _, r = run("A,Gold,2027-03-01,evening,confirmed,X,01710000001,100,0,10000,100,0,1000,21000,0,0,2026-12-01,,,\n")
    assert r["findings"] == []


def test_example_file_runs():
    path = os.path.join(os.path.dirname(__file__), "..", "examples", "bookings.csv")
    bookings = parse_bookings(open(path, encoding="utf-8").read())
    r = audit(bookings, TODAY, Policy(capacities={"gold hall": 500, "silver hall": 300}))
    found = set(codes(r))
    assert {"DOUBLE_BOOKING", "HOLD_EXPIRED", "BALANCE_DUE_SOON",
            "DEPOSIT_HELD", "REFUND_DUE"} <= found
