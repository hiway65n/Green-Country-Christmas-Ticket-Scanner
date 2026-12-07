"""Ticket number normalization, range expansion, and match helpers."""

from __future__ import annotations

import re
from typing import Iterable


def format_ticket_digits(digits: str) -> str:
    """Format a 7-digit string as X-XX-XX-XX."""
    return f"{digits[0]}-{digits[1:3]}-{digits[3:5]}-{digits[5:7]}"


def normalize_ticket_number(
    raw: str,
    pad_six_digits: bool = False,
) -> tuple[str, str] | None:
    """Normalize a raw ticket string into (7-digit canonical, formatted X-XX-XX-XX).

    Returns None when the input does not represent a valid 7-digit ticket
    (or 6-digit ticket when pad_six_digits=True).
    """
    if not raw:
        return None
    digits = re.sub(r"\D", "", str(raw))
    if len(digits) == 6 and pad_six_digits:
        digits = f"0{digits}"
    if len(digits) != 7:
        return None
    return digits, format_ticket_digits(digits)


def expand_ticket_range(
    start_raw: str,
    end_raw: str,
    max_count: int = 500,
) -> list[tuple[str, str]]:
    """Expand an inclusive ticket number range into [(digits, formatted), ...]."""
    start_norm = normalize_ticket_number(start_raw)
    end_norm = normalize_ticket_number(end_raw)
    if not start_norm or not end_norm:
        raise ValueError("Both start and end ticket numbers must contain 7 digits (e.g. 0-32-80-40).")

    start_int = int(start_norm[0])
    end_int = int(end_norm[0])
    if end_int < start_int:
        raise ValueError("End ticket number must be greater than or equal to start ticket number.")

    count = end_int - start_int + 1
    if count > max_count:
        raise ValueError(f"Range contains {count} tickets, which exceeds the limit of {max_count}.")

    results: list[tuple[str, str]] = []
    for num in range(start_int, end_int + 1):
        d = f"{num:07d}"
        results.append((d, format_ticket_digits(d)))
    return results


def hamming_distance(a: str, b: str) -> int:
    """Return digit-by-digit Hamming distance for equal-length strings."""
    if len(a) != len(b):
        return max(len(a), len(b))
    return sum(1 for ca, cb in zip(a, b) if ca != cb)


def find_matches(
    target_digits: str,
    owned_tickets: Iterable[dict],
) -> dict[str, list[dict]]:
    """Find exact (7/7) and close (6/7, Hamming distance == 1) matches in owned_tickets."""
    norm = normalize_ticket_number(target_digits)
    if not norm:
        return {"exact": [], "close": []}
    canonical = norm[0]

    exact: list[dict] = []
    close: list[dict] = []
    for ticket in owned_tickets:
        ticket_digits = ticket.get("digits", "")
        if len(ticket_digits) != 7:
            continue
        dist = hamming_distance(canonical, ticket_digits)
        if dist == 0:
            exact.append(ticket)
        elif dist == 1:
            close.append(ticket)
    return {"exact": exact, "close": close}
