#!/usr/bin/env python3
"""
Tests for dist_core.businessdays — plain asserts, run via:
    python3 tests/test_businessdays.py
"""
import os
import sys
from datetime import date

# Make the repo root importable when run directly.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dist_core.businessdays import add_business_days, to_date


def test_wed_plus_3_over_weekend():
    # 2026-06-24 is a Wednesday. +3 business days:
    #   Thu 25, Fri 26, (skip Sat 27 / Sun 28), Mon 29.
    assert add_business_days("2026-06-24", 3) == date(2026, 6, 29), \
        "Wed + 3 business days should land on the following Monday"


def test_friday_plus_one_is_monday():
    # 2026-06-26 is a Friday. +1 business day skips the weekend -> Mon 29.
    assert add_business_days("2026-06-26", 1) == date(2026, 6, 29), \
        "Fri + 1 business day should be the next Monday"
    # Also accept a date object as input.
    assert add_business_days(date(2026, 6, 26), 1) == date(2026, 6, 29)


def test_no_weekend_crossing():
    # 2026-06-22 is a Monday. +2 business days -> Wed 24 (no weekend).
    assert add_business_days("2026-06-22", 2) == date(2026, 6, 24)


def test_zero_business_days():
    assert add_business_days("2026-06-24", 0) == date(2026, 6, 24)


def test_to_date_helper():
    assert to_date("2026-06-24") == date(2026, 6, 24)
    assert to_date(date(2026, 6, 24)) == date(2026, 6, 24)
    # Tolerates an ISO timestamp.
    assert to_date("2026-06-24T09:30:00") == date(2026, 6, 24)


if __name__ == "__main__":
    test_wed_plus_3_over_weekend()
    test_friday_plus_one_is_monday()
    test_no_weekend_crossing()
    test_zero_business_days()
    test_to_date_helper()
    print("ALL PASS")
