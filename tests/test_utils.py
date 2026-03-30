"""
tests/test_utils.py
────────────────────
Unit tests for date utilities and storage helpers.
Run with: pytest tests/ -v
"""
from __future__ import annotations

import hashlib
from datetime import date

import pytest

from wrc_scraper.utils.date_utils import date_partitions, parse_date
from wrc_scraper.storage import compute_file_hash


# ── date_partitions ───────────────────────────────────────────────────────────

def test_partitions_single_window():
    partitions = list(date_partitions(date(2024, 1, 1), date(2024, 1, 15), days=30))
    assert len(partitions) == 1
    assert partitions[0] == (date(2024, 1, 1), date(2024, 1, 15))


def test_partitions_exactly_two_months():
    partitions = list(date_partitions(date(2024, 1, 1), date(2024, 2, 29), days=30))
    assert len(partitions) == 2
    # First window: Jan 1 → Jan 30
    assert partitions[0][0] == date(2024, 1, 1)
    assert partitions[0][1] == date(2024, 1, 30)
    # Second window clipped to end
    assert partitions[1][1] == date(2024, 2, 29)


def test_partitions_no_gap_no_overlap():
    partitions = list(date_partitions(date(2024, 1, 1), date(2024, 6, 30), days=30))
    for i in range(len(partitions) - 1):
        end_current = partitions[i][1]
        start_next = partitions[i + 1][0]
        assert (start_next - end_current).days == 1, "Gap or overlap between partitions"


def test_partitions_last_window_clipped():
    partitions = list(date_partitions(date(2024, 1, 1), date(2024, 1, 10), days=30))
    assert partitions[-1][1] == date(2024, 1, 10)


# ── parse_date ────────────────────────────────────────────────────────────────

def test_parse_date_iso():
    assert parse_date("2024-03-15") == date(2024, 3, 15)


def test_parse_date_dmy():
    assert parse_date("15-03-2024") == date(2024, 3, 15)


def test_parse_date_invalid():
    with pytest.raises(ValueError):
        parse_date("not-a-date")


# ── compute_file_hash ─────────────────────────────────────────────────────────

def test_file_hash_deterministic():
    data = b"hello world"
    expected = hashlib.sha256(data).hexdigest()
    assert compute_file_hash(data) == expected


def test_file_hash_different_data():
    assert compute_file_hash(b"aaa") != compute_file_hash(b"bbb")


# ── Spider count parser ───────────────────────────────────────────────────────

def test_parse_count():
    from wrc_scraper.spiders.wrc_spider import WRCSpider
    assert WRCSpider._parse_count("Shows 1 to 10 of 62,789 results") == 62789
    assert WRCSpider._parse_count("1 result") == 1
    assert WRCSpider._parse_count("no results here") == 0
