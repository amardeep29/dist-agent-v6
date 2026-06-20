#!/usr/bin/env python3
"""
Business-day date helpers for distribution due dates.

Weekends (Saturday/Sunday) are skipped. Holidays are intentionally out of
scope — there is no holiday calendar.

Public API:
  - to_date(x)               -> datetime.date  (accepts date, datetime, or
                                                'YYYY-MM-DD' ISO string)
  - add_business_days(d, n)  -> datetime.date  (n business days after d)
"""
from datetime import date, datetime


def to_date(x):
    """
    Coerce ``x`` to a ``datetime.date``.

    Accepts:
      - a ``datetime.date`` (returned as-is)
      - a ``datetime.datetime`` (its ``.date()`` is used)
      - an ISO 'YYYY-MM-DD' string (the leading date portion is parsed)

    Raises ``TypeError``/``ValueError`` on anything else.
    """
    if isinstance(x, datetime):
        return x.date()
    if isinstance(x, date):
        return x
    if isinstance(x, str):
        # Tolerate full ISO timestamps ('YYYY-MM-DDTHH:MM:SS') by taking the
        # date portion before any 'T' or space.
        s = x.strip().split("T")[0].split(" ")[0]
        return date.fromisoformat(s)
    raise TypeError(f"Cannot convert {type(x).__name__!r} to a date: {x!r}")


def add_business_days(start_date, n):
    """
    Return the date that is ``n`` business days after ``start_date``,
    skipping Saturdays and Sundays.

    Args:
        start_date: a ``datetime.date`` or ISO 'YYYY-MM-DD' string.
        n:          number of business days to advance (non-negative int).

    Returns:
        ``datetime.date``

    Examples:
        add_business_days('2026-06-24', 3) -> date(2026, 6, 29)  # Wed -> Mon
        add_business_days('2026-06-26', 1) -> date(2026, 6, 29)  # Fri -> Mon
    """
    d = to_date(start_date)
    n = int(n)
    if n < 0:
        raise ValueError("n must be non-negative")

    from datetime import timedelta
    added = 0
    while added < n:
        d = d + timedelta(days=1)
        # Monday=0 .. Friday=4, Saturday=5, Sunday=6
        if d.weekday() < 5:
            added += 1
    return d


if __name__ == "__main__":
    # Tiny self-check when run directly.
    assert add_business_days("2026-06-24", 3) == date(2026, 6, 29)
    assert add_business_days("2026-06-26", 1) == date(2026, 6, 29)
    print("businessdays self-check OK")
