"""Web scraper for Green Country Christmas winning numbers on bartlesvilleradio.com."""

from __future__ import annotations

import re
from typing import Any

import httpx
from bs4 import BeautifulSoup, Tag

from .config import DEFAULT_REFERENCE_URL
from .ticket_utils import format_ticket_digits

TICKET_PATTERN_RE = re.compile(r"\b(\d-\d{2}-\d{2}-\d{2})\b")
COMPACT_TICKET_RE = re.compile(r"\b(0\d{6})\b")
DAILY_HEADING_RE = re.compile(
    r"(Daily Prize Drawing Numbers.*?|Grand Prize.*?|Winners.*?|Ticket Numbers.*?):?\s*$",
    re.IGNORECASE,
)
DEADLINE_RE = re.compile(
    r"(claimed within\s+.+|New numbers will be selected.+)",
    re.IGNORECASE,
)

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/130.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
}


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def _split_prize_and_sponsor(rest: str) -> tuple[str, str]:
    cleaned = _clean_text(rest)
    if not cleaned:
        return "", ""
    idx = cleaned.lower().rfind(" from ")
    if idx != -1:
        prize = cleaned[:idx].strip(" -–—:")
        sponsor = cleaned[idx + 6 :].strip()
        return prize, sponsor
    return cleaned, ""


def parse_winning_numbers_html(html: str) -> dict[str, Any]:
    """Parse Bartlesville Radio Green Country Christmas HTML into structured winning entries."""
    soup = BeautifulSoup(html, "html.parser")
    root: Tag | None = soup.select_one("#page-content") or soup.body or soup

    entries: list[dict[str, str]] = []
    seen_keys: set[tuple[str, str]] = set()
    current_drawing = "Green Country Christmas Drawing"
    last_group_indices: list[int] = []

    if not root:
        return {"entries": [], "drawings_count": 0}

    # Walk relevant elements in document order
    for el in root.find_all(["p", "li", "h1", "h2", "h3", "h4", "tr"]):
        # Skip containers that have nested <p> or <li> to avoid double-processing
        if el.name == "tr" and el.find(["p", "li"]):
            continue

        text = _clean_text(el.get_text(" ", strip=True))
        if not text:
            continue

        inside_ticketnumbers = el.find_parent(id="ticketnumbers") is not None

        # Check for ticket number match first
        matches = list(TICKET_PATTERN_RE.finditer(text))
        if not matches and inside_ticketnumbers:
            matches = list(COMPACT_TICKET_RE.finditer(text))

        if matches:
            for idx, m in enumerate(matches):
                raw_ticket = m.group(1)
                digits = re.sub(r"\D", "", raw_ticket)
                if len(digits) != 7:
                    continue
                formatted = format_ticket_digits(digits)

                start_after = m.end()
                end_after = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
                remainder = text[start_after:end_after].strip()
                prize, sponsor = _split_prize_and_sponsor(remainder)

                key = (digits, current_drawing)
                if key in seen_keys:
                    continue
                seen_keys.add(key)

                entries.append({
                    "digits": digits,
                    "formatted": formatted,
                    "drawing_label": current_drawing,
                    "prize": prize,
                    "sponsor": sponsor,
                    "claim_deadline": "",
                    "raw_text": text,
                })
                last_group_indices.append(len(entries) - 1)
            continue

        # Check for claim deadline paragraph following a drawing group
        deadline_match = DEADLINE_RE.search(text)
        if deadline_match and last_group_indices:
            deadline_text = text
            # Extract concise deadline phrase if "New numbers will be selected..." exists
            new_num_idx = text.lower().find("new numbers will be selected")
            if new_num_idx != -1:
                deadline_text = text[new_num_idx:].strip()
            for entry_idx in last_group_indices:
                if not entries[entry_idx]["claim_deadline"]:
                    entries[entry_idx]["claim_deadline"] = deadline_text
            continue

        # Check for drawing heading
        if (
            "daily prize drawing" in text.lower()
            or "grand prize" in text.lower()
            or "finale" in text.lower()
            or (el.name in {"h1", "h2", "h3", "h4"} and "ticket" in text.lower())
        ):
            heading = text.rstrip(":").strip()
            if heading:
                current_drawing = heading
                last_group_indices = []

    drawings = {e["drawing_label"] for e in entries}
    return {
        "entries": entries,
        "drawings_count": len(drawings),
    }


async def scrape_winning_numbers(url: str = DEFAULT_REFERENCE_URL) -> dict[str, Any]:
    """Fetch the reference URL and parse all winning ticket numbers."""
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(20.0),
        follow_redirects=True,
        headers=BROWSER_HEADERS,
    ) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        parsed = parse_winning_numbers_html(resp.text)
        parsed["url"] = str(resp.url)
        return parsed


async def resolve_station_stream_url(call: str, fallback_url: str) -> str:
    """Resolve current SurferNetwork stream URL from LightningStream player if needed."""
    player_url = f"http://www.lightningstream.com/Player.aspx?call={call}"
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(10.0),
            follow_redirects=True,
            headers=BROWSER_HEADERS,
        ) as client:
            resp = await client.get(player_url)
            resp.raise_for_status()
            m = re.search(r"https?://stream\.surfernetwork\.com/[A-Za-z0-9_-]+", resp.text)
            if m:
                return m.group(0)
    except Exception:
        pass
    return fallback_url
