"""Extract 7-digit Green Country Christmas ticket numbers from spoken or transcribed text."""

from __future__ import annotations

import re

from .ticket_utils import format_ticket_digits

UNITS: dict[str, int] = {
    "zero": 0,
    "oh": 0,
    "o": 0,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
}

TEENS: dict[str, int] = {
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
}

TENS: dict[str, int] = {
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fourty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
}

MULTIPLIERS: dict[str, int] = {
    "double": 2,
    "triple": 3,
}

CONNECTORS = {"-", "dash", "and", ",", "."}

EXCLUDED_DIGITS = {
    "9183361001",
    "3361001",  # Bartlesville Radio studio local 7-digit number (918-336-1001)
}

STATION_FREQS_RE = re.compile(
    r"\b(?:1400|93\.3|95\.1|100\.1|104\.9|1500|99\.1|918[-.\s]?336[-.\s]?1001)\b"
)
PHONE_10_RE = re.compile(r"\b\d{3}[-.\s]\d{3}[-.\s]\d{4}\b")
EXPLICIT_HYPHEN_RE = re.compile(r"\b(\d)[-\s.,]+(\d{2})[-\s.,]+(\d{2})[-\s.,]+(\d{2})\b")

TOKEN_RE = re.compile(r"\d+|[a-zA-Z]+|[-.,]")


def _is_numeric_word(tok: str) -> bool:
    return (
        tok.isdigit()
        or tok in UNITS
        or tok in TEENS
        or tok in TENS
        or tok in MULTIPLIERS
    )


def _parse_numeric_tokens(tokens: list[str]) -> str:
    """Convert a contiguous sequence of numeric/spoken tokens into a digit string."""
    out: list[str] = []
    i = 0
    n = len(tokens)

    while i < n:
        tok = tokens[i]
        if tok in CONNECTORS:
            i += 1
            continue

        if tok.isdigit():
            out.append(tok)
            i += 1
            continue

        if tok in MULTIPLIERS:
            repeat = MULTIPLIERS[tok]
            # Look ahead skipping optional connector
            j = i + 1
            if j < n and tokens[j] in CONNECTORS:
                j += 1
            if j < n:
                nxt = tokens[j]
                if nxt.isdigit() and len(nxt) == 1:
                    out.append(nxt * repeat)
                    i = j + 1
                    continue
                if nxt in UNITS:
                    out.append(str(UNITS[nxt]) * repeat)
                    i = j + 1
                    continue
            i += 1
            continue

        if tok in TENS:
            base = TENS[tok]
            j = i + 1
            if j < n and tokens[j] == "-":
                j += 1
            if j < n and tokens[j] in UNITS and UNITS[tokens[j]] > 0:
                val = base + UNITS[tokens[j]]
                out.append(f"{val:02d}")
                i = j + 1
                continue
            if j < n and tokens[j].isdigit() and len(tokens[j]) == 1 and tokens[j] != "0":
                val = base + int(tokens[j])
                out.append(f"{val:02d}")
                i = j + 1
                continue
            out.append(f"{base:02d}")
            i += 1
            continue

        if tok in TEENS:
            out.append(f"{TEENS[tok]:02d}")
            i += 1
            continue

        if tok in UNITS:
            out.append(str(UNITS[tok]))
            i += 1
            continue

        i += 1

    return "".join(out)


def _extract_7digit_windows(digit_seq: str) -> list[str]:
    """Extract plausible 7-digit ticket numbers from a digit stream."""
    if not digit_seq or len(digit_seq) < 7:
        return []
    if digit_seq in EXCLUDED_DIGITS:
        return []
    if len(digit_seq) == 7:
        return [digit_seq]

    # Exact multiple of 7 (e.g. two numbers read back-to-back)
    if len(digit_seq) % 7 == 0:
        chunks = [digit_seq[idx : idx + 7] for idx in range(0, len(digit_seq), 7)]
        return [c for c in chunks if c not in EXCLUDED_DIGITS]

    # Scan for non-overlapping 7-digit tickets starting with '0' first (standard GCC prefix)
    found: list[str] = []
    idx = 0
    while idx <= len(digit_seq) - 7:
        cand = digit_seq[idx : idx + 7]
        if cand.startswith("0") and cand not in EXCLUDED_DIGITS:
            found.append(cand)
            idx += 7
        else:
            idx += 1

    if found:
        return found

    # Fallback: first 7 digits if not an excluded phone number
    head = digit_seq[:7]
    return [head] if head not in EXCLUDED_DIGITS else []


def extract_ticket_numbers_from_text(text: str) -> list[dict[str, str]]:
    """Extract unique candidate ticket numbers from transcript text.

    Returns list of dicts: [{"digits": "0328046", "formatted": "0-32-80-46", "source": ...}]
    """
    if not text or not text.strip():
        return []

    # Mask known studio phone numbers & station frequencies before parsing
    cleaned = PHONE_10_RE.sub(" ", text)
    cleaned = STATION_FREQS_RE.sub(" ", cleaned)

    seen: set[str] = set()
    results: list[dict[str, str]] = []

    def _add(digits: str, source: str) -> None:
        if len(digits) != 7 or digits in EXCLUDED_DIGITS or digits in seen:
            return
        seen.add(digits)
        results.append({
            "digits": digits,
            "formatted": format_ticket_digits(digits),
            "source": source,
        })

    # 1. Explicit X-XX-XX-XX or X XX XX XX digit patterns
    for m in EXPLICIT_HYPHEN_RE.finditer(cleaned):
        digits = "".join(m.groups())
        _add(digits, "pattern")

    # 2. Spoken / mixed token runs
    raw_tokens = [t.lower() for t in TOKEN_RE.findall(cleaned)]
    runs: list[list[str]] = []
    current_run: list[str] = []

    for idx, tok in enumerate(raw_tokens):
        # Treat 'o' as 0 only when adjacent to another numeric token
        if tok == "o":
            prev_num = idx > 0 and _is_numeric_word(raw_tokens[idx - 1])
            next_num = idx + 1 < len(raw_tokens) and _is_numeric_word(raw_tokens[idx + 1])
            if not (prev_num or next_num):
                if current_run:
                    runs.append(current_run)
                    current_run = []
                continue

        if _is_numeric_word(tok):
            current_run.append(tok)
        elif tok in CONNECTORS and current_run:
            # Keep connector only if followed closely by a numeric token
            if idx + 1 < len(raw_tokens) and _is_numeric_word(raw_tokens[idx + 1]):
                current_run.append(tok)
            else:
                runs.append(current_run)
                current_run = []
        else:
            if current_run:
                runs.append(current_run)
                current_run = []

    if current_run:
        runs.append(current_run)

    for run in runs:
        digit_seq = _parse_numeric_tokens(run)
        for cand in _extract_7digit_windows(digit_seq):
            _add(cand, "spoken")

    return results
