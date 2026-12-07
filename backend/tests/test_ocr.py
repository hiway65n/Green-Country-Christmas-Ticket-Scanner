"""Unit tests for OCR line candidate parsing and graceful availability reporting."""

from app.ocr_service import (
    extract_ticket_candidates_from_line,
    fix_ocr_numeric_token,
    is_ocr_available,
)


def test_fix_ocr_numeric_token():
    assert fix_ocr_numeric_token("O-32-8O-46") == "0-32-80-46"
    assert fix_ocr_numeric_token("0-II-33-67") == "0-11-33-67"
    assert fix_ocr_numeric_token("0-32-2B-13") == "0-32-28-13"
    assert fix_ocr_numeric_token("O45468O") == "0454680"


def test_extract_ticket_candidates_from_line():
    assert extract_ticket_candidates_from_line("TICKET NO. O-32-8O-46") == [("0328046", "0-32-80-46")]
    assert extract_ticket_candidates_from_line("0 64 20 01  |  0-11-33-67") == [
        ("0642001", "0-64-20-01"),
        ("0113367", "0-11-33-67"),
    ]
    assert extract_ticket_candidates_from_line("GREEN COUNTRY CHRISTMAS 0130083") == [("0130083", "0-13-00-83")]
    assert extract_ticket_candidates_from_line("0454680") == [("0454680", "0-45-46-80")]
    assert extract_ticket_candidates_from_line("O45468O") == [("0454680", "0-45-46-80")]
    assert extract_ticket_candidates_from_line("NO NUMBERS HERE") == []


def test_ignores_ticket_body_dates_and_frequencies():
    assert extract_ticket_candidates_from_line("GREEN COUNTRY CHRISTMAS") == []
    assert extract_ticket_candidates_from_line("Finale: 12/17/26") == []
    assert extract_ticket_candidates_from_line("1400/93.3/95.1 100.1 104.9 1500/99.1") == []


def test_is_ocr_available_returns_bool():
    assert isinstance(is_ocr_available(), bool)
