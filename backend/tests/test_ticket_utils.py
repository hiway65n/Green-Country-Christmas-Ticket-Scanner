"""Unit tests for ticket normalization, range expansion, and matching."""

import pytest

from app.ticket_utils import (
    expand_ticket_range,
    find_matches,
    format_ticket_digits,
    hamming_distance,
    normalize_ticket_number,
)


def test_normalize_formats():
    assert normalize_ticket_number("0-32-80-46") == ("0328046", "0-32-80-46")
    assert normalize_ticket_number("0328046") == ("0328046", "0-32-80-46")
    assert normalize_ticket_number(" 0 64 20 01 ") == ("0642001", "0-64-20-01")
    assert normalize_ticket_number("0.11.33.67") == ("0113367", "0-11-33-67")


def test_normalize_invalid_and_six_digit_pad():
    assert normalize_ticket_number("") is None
    assert normalize_ticket_number("12345") is None
    assert normalize_ticket_number("12345678") is None
    assert normalize_ticket_number("328046", pad_six_digits=False) is None
    assert normalize_ticket_number("328046", pad_six_digits=True) == ("0328046", "0-32-80-46")


def test_expand_ticket_range():
    items = expand_ticket_range("0-32-80-40", "0-32-80-43")
    assert items == [
        ("0328040", "0-32-80-40"),
        ("0328041", "0-32-80-41"),
        ("0328042", "0-32-80-42"),
        ("0328043", "0-32-80-43"),
    ]


def test_expand_ticket_range_validation():
    with pytest.raises(ValueError):
        expand_ticket_range("0-32-80-50", "0-32-80-40")
    with pytest.raises(ValueError):
        expand_ticket_range("0-00-00-00", "0-00-10-00", max_count=500)
    with pytest.raises(ValueError):
        expand_ticket_range("123", "456")


def test_hamming_and_find_matches():
    assert hamming_distance("0328046", "0328046") == 0
    assert hamming_distance("0328046", "0328047") == 1
    assert hamming_distance("0328046", "0328147") == 2

    owned = [
        {"id": 1, "digits": "0328046", "formatted": format_ticket_digits("0328046")},
        {"id": 2, "digits": "0328047", "formatted": format_ticket_digits("0328047")},
        {"id": 3, "digits": "0999999", "formatted": format_ticket_digits("0999999")},
    ]
    res = find_matches("0-32-80-46", owned)
    assert [t["id"] for t in res["exact"]] == [1]
    assert [t["id"] for t in res["close"]] == [2]
