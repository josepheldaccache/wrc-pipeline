"""
wrc_scraper/utils/date_utils.py
────────────────────────────────
Date helpers used by the spider and the orchestrator.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Generator, Tuple


def parse_date(value: str) -> date:
    """Parse YYYY-MM-DD or DD-MM-YYYY strings into a date object."""
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"Cannot parse date string: {value!r}")


def date_partitions(
    start: date,
    end: date,
    days: int = 30,
) -> Generator[Tuple[date, date], None, None]:
    """
    Yield (partition_start, partition_end) tuples covering [start, end].
    The last window is clipped to `end` so the caller never requests dates
    beyond the configured range.
    """
    current = start
    while current <= end:
        window_end = min(current + timedelta(days=days - 1), end)
        yield current, window_end
        current = window_end + timedelta(days=1)
