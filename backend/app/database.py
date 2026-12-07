"""SQLite persistence layer for Green Country Christmas Ticket Tracker."""

from __future__ import annotations

import csv
import io
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import DB_PATH, DEFAULT_REFERENCE_URL
from .ticket_utils import format_ticket_digits, hamming_distance, normalize_ticket_number

DEFAULT_SETTINGS: dict[str, str] = {
    "reference_url": DEFAULT_REFERENCE_URL,
    "auto_scrape_minutes": "0",
    "default_station": "KWON",
    "custom_stream_url": "",
    "alert_sound": "true",
    "close_match_alerts": "true",
}


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    """Thread-safe SQLite database wrapper."""

    def __init__(self, db_path: Path | str = DB_PATH) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA foreign_keys=ON;")

            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS tickets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    digits TEXT NOT NULL UNIQUE,
                    formatted TEXT NOT NULL,
                    store TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT 'manual',
                    created_at TEXT NOT NULL
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS winning_tickets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    digits TEXT NOT NULL,
                    formatted TEXT NOT NULL,
                    drawing_label TEXT NOT NULL DEFAULT '',
                    prize TEXT NOT NULL DEFAULT '',
                    sponsor TEXT NOT NULL DEFAULT '',
                    claim_deadline TEXT NOT NULL DEFAULT '',
                    raw_text TEXT NOT NULL DEFAULT '',
                    source_url TEXT NOT NULL DEFAULT '',
                    is_active_on_site INTEGER NOT NULL DEFAULT 1,
                    first_seen_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL,
                    UNIQUE(digits, drawing_label)
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS scrape_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    url TEXT NOT NULL,
                    status TEXT NOT NULL,
                    total_found INTEGER NOT NULL DEFAULT 0,
                    new_found INTEGER NOT NULL DEFAULT 0,
                    matched_owned INTEGER NOT NULL DEFAULT 0,
                    error_message TEXT NOT NULL DEFAULT '',
                    checked_at TEXT NOT NULL
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS heard_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source TEXT NOT NULL,
                    station TEXT NOT NULL DEFAULT '',
                    raw_transcript TEXT NOT NULL DEFAULT '',
                    detected_digits TEXT NOT NULL DEFAULT '',
                    detected_formatted TEXT NOT NULL DEFAULT '',
                    match_type TEXT NOT NULL DEFAULT 'none',
                    matched_ticket_id INTEGER NULL,
                    heard_at TEXT NOT NULL
                );
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                """
            )
            for k, v in DEFAULT_SETTINGS.items():
                cur.execute(
                    "INSERT OR IGNORE INTO app_settings (key, value) VALUES (?, ?);",
                    (k, v),
                )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    # ── Settings ─────────────────────────────────────────────────────────────

    def get_settings(self) -> dict[str, Any]:
        with self._lock:
            rows = self._conn.execute("SELECT key, value FROM app_settings").fetchall()
            data = dict(DEFAULT_SETTINGS)
            for row in rows:
                data[row["key"]] = row["value"]
            return {
                "reference_url": data["reference_url"],
                "auto_scrape_minutes": int(data["auto_scrape_minutes"] or "0"),
                "default_station": data["default_station"],
                "custom_stream_url": data["custom_stream_url"],
                "alert_sound": data["alert_sound"].lower() == "true",
                "close_match_alerts": data["close_match_alerts"].lower() == "true",
            }

    def update_settings(self, updates: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            for k, v in updates.items():
                if k not in DEFAULT_SETTINGS or v is None:
                    continue
                if isinstance(v, bool):
                    val = "true" if v else "false"
                else:
                    val = str(v)
                self._conn.execute(
                    "INSERT INTO app_settings (key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value;",
                    (k, val),
                )
            self._conn.commit()
        return self.get_settings()

    # ── Tickets CRUD ─────────────────────────────────────────────────────────

    def _attach_wins(self, ticket_rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
        win_rows = self._conn.execute(
            "SELECT * FROM winning_tickets ORDER BY is_active_on_site DESC, last_seen_at DESC"
        ).fetchall()
        wins_by_digits: dict[str, list[dict[str, Any]]] = {}
        for w in win_rows:
            wins_by_digits.setdefault(w["digits"], []).append(dict(w))

        items: list[dict[str, Any]] = []
        for row in ticket_rows:
            item = dict(row)
            wins = wins_by_digits.get(item["digits"], [])
            item["wins"] = wins
            item["is_winner"] = len(wins) > 0
            items.append(item)
        return items

    def list_tickets(
        self,
        q: str = "",
        winners_only: bool = False,
    ) -> list[dict[str, Any]]:
        with self._lock:
            sql = "SELECT * FROM tickets"
            params: list[Any] = []
            q_clean = q.strip()
            if q_clean:
                digits_only = "".join(ch for ch in q_clean if ch.isdigit())
                like_text = f"%{q_clean}%"
                if digits_only:
                    sql += " WHERE digits LIKE ? OR formatted LIKE ? OR store LIKE ? OR note LIKE ?"
                    params.extend([f"%{digits_only}%", like_text, like_text, like_text])
                else:
                    sql += " WHERE store LIKE ? OR note LIKE ? OR formatted LIKE ?"
                    params.extend([like_text, like_text, like_text])
            sql += " ORDER BY created_at DESC, id DESC"
            rows = self._conn.execute(sql, params).fetchall()
            items = self._attach_wins(rows)
            if winners_only:
                items = [item for item in items if item["is_winner"]]
            return items

    def get_all_tickets_raw(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM tickets ORDER BY id DESC").fetchall()
            return [dict(r) for r in rows]

    def add_ticket(
        self,
        number: str,
        store: str = "",
        note: str = "",
        source: str = "manual",
        pad_six_digits: bool = False,
    ) -> tuple[dict[str, Any], bool]:
        norm = normalize_ticket_number(number, pad_six_digits=pad_six_digits)
        if not norm:
            raise ValueError(f"Invalid ticket number '{number}'. Expected 7 digits (e.g. 0-32-80-46).")
        digits, formatted = norm
        now = utc_now_iso()

        with self._lock:
            existing = self._conn.execute(
                "SELECT * FROM tickets WHERE digits = ?", (digits,)
            ).fetchone()
            if existing:
                return self._attach_wins([existing])[0], False

            cur = self._conn.execute(
                """
                INSERT INTO tickets (digits, formatted, store, note, source, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (digits, formatted, store.strip(), note.strip(), source, now),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM tickets WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
            return self._attach_wins([row])[0], True

    def add_tickets_bulk(
        self,
        entries: list[dict[str, Any]],
        default_store: str = "",
        default_note: str = "",
        default_source: str = "bulk",
    ) -> dict[str, Any]:
        added: list[dict[str, Any]] = []
        duplicates: list[str] = []
        invalid: list[str] = []

        for entry in entries:
            raw_num = str(entry.get("number", "")).strip()
            if not raw_num:
                continue
            store = str(entry.get("store", default_store) or default_store).strip()
            note = str(entry.get("note", default_note) or default_note).strip()
            source = str(entry.get("source", default_source) or default_source).strip()
            try:
                item, created = self.add_ticket(raw_num, store=store, note=note, source=source)
                if created:
                    added.append(item)
                else:
                    duplicates.append(item["formatted"])
            except ValueError:
                invalid.append(raw_num)

        return {
            "added": added,
            "added_count": len(added),
            "duplicates": duplicates,
            "duplicate_count": len(duplicates),
            "invalid": invalid,
            "invalid_count": len(invalid),
        }

    def update_ticket(
        self,
        ticket_id: int,
        number: str | None = None,
        store: str | None = None,
        note: str | None = None,
    ) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM tickets WHERE id = ?", (ticket_id,)
            ).fetchone()
            if not row:
                return None

            digits = row["digits"]
            formatted = row["formatted"]
            if number is not None:
                norm = normalize_ticket_number(number)
                if not norm:
                    raise ValueError(f"Invalid ticket number '{number}'. Expected 7 digits.")
                digits, formatted = norm

            new_store = row["store"] if store is None else store.strip()
            new_note = row["note"] if note is None else note.strip()

            self._conn.execute(
                """
                UPDATE tickets
                SET digits = ?, formatted = ?, store = ?, note = ?
                WHERE id = ?
                """,
                (digits, formatted, new_store, new_note, ticket_id),
            )
            self._conn.commit()
            updated = self._conn.execute(
                "SELECT * FROM tickets WHERE id = ?", (ticket_id,)
            ).fetchone()
            return self._attach_wins([updated])[0]

    def delete_ticket(self, ticket_id: int) -> bool:
        with self._lock:
            cur = self._conn.execute("DELETE FROM tickets WHERE id = ?", (ticket_id,))
            self._conn.commit()
            return cur.rowcount > 0

    def lookup(self, q: str) -> dict[str, Any]:
        query = q.strip()
        digits_only = "".join(ch for ch in query if ch.isdigit())

        with self._lock:
            all_tickets = self._attach_wins(
                self._conn.execute("SELECT * FROM tickets ORDER BY id DESC").fetchall()
            )
            all_winners = [
                dict(r)
                for r in self._conn.execute(
                    "SELECT * FROM winning_tickets ORDER BY is_active_on_site DESC, id DESC"
                ).fetchall()
            ]

        exact_owned: list[dict[str, Any]] = []
        partial_owned: list[dict[str, Any]] = []
        close_owned: list[dict[str, Any]] = []

        for t in all_tickets:
            if digits_only:
                if len(digits_only) == 7:
                    if t["digits"] == digits_only:
                        exact_owned.append(t)
                    elif hamming_distance(t["digits"], digits_only) == 1:
                        close_owned.append(t)
                elif digits_only in t["digits"]:
                    partial_owned.append(t)
            elif query:
                ql = query.lower()
                if ql in t["store"].lower() or ql in t["note"].lower():
                    partial_owned.append(t)

        winning_matches: list[dict[str, Any]] = []
        if digits_only:
            for w in all_winners:
                if len(digits_only) == 7 and w["digits"] == digits_only:
                    winning_matches.append(w)
                elif len(digits_only) < 7 and digits_only in w["digits"]:
                    winning_matches.append(w)
        elif query:
            ql = query.lower()
            for w in all_winners:
                if (
                    ql in w["prize"].lower()
                    or ql in w["sponsor"].lower()
                    or ql in w["drawing_label"].lower()
                ):
                    winning_matches.append(w)

        return {
            "query": query,
            "digits": digits_only,
            "formatted": format_ticket_digits(digits_only) if len(digits_only) == 7 else "",
            "exact_owned": exact_owned,
            "partial_owned": partial_owned,
            "close_owned": close_owned,
            "winning_matches": winning_matches,
        }

    def export_tickets_csv(self) -> str:
        items = self.list_tickets()
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["ticket_number", "digits", "store", "note", "source", "is_winner", "prizes", "created_at"])
        for item in items:
            prizes = "; ".join(
                f"{w['drawing_label']}: {w['prize']} ({w['sponsor']})".strip()
                for w in item.get("wins", [])
            )
            writer.writerow([
                item["formatted"],
                item["digits"],
                item["store"],
                item["note"],
                item["source"],
                "YES" if item["is_winner"] else "NO",
                prizes,
                item["created_at"],
            ])
        return buf.getvalue()

    # ── Scraper & Winners ────────────────────────────────────────────────────

    def save_scrape_results(
        self,
        url: str,
        entries: list[dict[str, Any]],
    ) -> dict[str, Any]:
        now = utc_now_iso()
        new_found = 0

        with self._lock:
            self._conn.execute("UPDATE winning_tickets SET is_active_on_site = 0")
            for entry in entries:
                digits = entry["digits"]
                formatted = entry["formatted"]
                drawing_label = entry.get("drawing_label", "").strip()
                prize = entry.get("prize", "").strip()
                sponsor = entry.get("sponsor", "").strip()
                claim_deadline = entry.get("claim_deadline", "").strip()
                raw_text = entry.get("raw_text", "").strip()

                existing = self._conn.execute(
                    "SELECT id FROM winning_tickets WHERE digits = ? AND drawing_label = ?",
                    (digits, drawing_label),
                ).fetchone()

                if existing:
                    self._conn.execute(
                        """
                        UPDATE winning_tickets
                        SET formatted = ?, prize = ?, sponsor = ?, claim_deadline = ?,
                            raw_text = ?, source_url = ?, is_active_on_site = 1, last_seen_at = ?
                        WHERE id = ?
                        """,
                        (
                            formatted,
                            prize,
                            sponsor,
                            claim_deadline,
                            raw_text,
                            url,
                            now,
                            existing["id"],
                        ),
                    )
                else:
                    new_found += 1
                    self._conn.execute(
                        """
                        INSERT INTO winning_tickets
                            (digits, formatted, drawing_label, prize, sponsor, claim_deadline,
                             raw_text, source_url, is_active_on_site, first_seen_at, last_seen_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
                        """,
                        (
                            digits,
                            formatted,
                            drawing_label,
                            prize,
                            sponsor,
                            claim_deadline,
                            raw_text,
                            url,
                            now,
                            now,
                        ),
                    )

            matched_rows = self._conn.execute(
                """
                SELECT DISTINCT t.digits
                FROM tickets t
                INNER JOIN winning_tickets w ON w.digits = t.digits
                WHERE w.is_active_on_site = 1
                """
            ).fetchall()
            matched_owned = len(matched_rows)

            self._conn.execute(
                """
                INSERT INTO scrape_runs (url, status, total_found, new_found, matched_owned, error_message, checked_at)
                VALUES (?, 'success', ?, ?, ?, '', ?)
                """,
                (url, len(entries), new_found, matched_owned, now),
            )
            self._conn.commit()

        return {
            "status": "success",
            "url": url,
            "total_found": len(entries),
            "new_found": new_found,
            "matched_owned": matched_owned,
            "checked_at": now,
        }

    def record_scrape_error(self, url: str, error_message: str) -> dict[str, Any]:
        now = utc_now_iso()
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO scrape_runs (url, status, total_found, new_found, matched_owned, error_message, checked_at)
                VALUES (?, 'error', 0, 0, 0, ?, ?)
                """,
                (url, error_message, now),
            )
            self._conn.commit()
        return {
            "status": "error",
            "url": url,
            "error_message": error_message,
            "checked_at": now,
        }

    def get_winners(self) -> dict[str, Any]:
        with self._lock:
            winner_rows = self._conn.execute(
                """
                SELECT w.*,
                       t.id AS owned_ticket_id,
                       t.store AS owned_store,
                       t.note AS owned_note
                FROM winning_tickets w
                LEFT JOIN tickets t ON t.digits = w.digits
                ORDER BY w.is_active_on_site DESC, w.id ASC
                """
            ).fetchall()
            last_run = self._conn.execute(
                "SELECT * FROM scrape_runs ORDER BY id DESC LIMIT 1"
            ).fetchone()

        winners = []
        matched_user_winners = []
        for row in winner_rows:
            item = dict(row)
            item["is_owned"] = item["owned_ticket_id"] is not None
            winners.append(item)
            if item["is_owned"]:
                matched_user_winners.append(item)

        return {
            "winners": winners,
            "matched_user_winners": matched_user_winners,
            "last_run": dict(last_run) if last_run else None,
        }

    def get_scrape_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM scrape_runs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    # ── Heard Events (Microphone & Livestream) ───────────────────────────────

    def record_heard_event(
        self,
        source: str,
        station: str,
        raw_transcript: str,
        detected_digits: str = "",
        detected_formatted: str = "",
        match_type: str = "none",
        matched_ticket_id: int | None = None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO heard_events
                    (source, station, raw_transcript, detected_digits, detected_formatted,
                     match_type, matched_ticket_id, heard_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source,
                    station,
                    raw_transcript,
                    detected_digits,
                    detected_formatted,
                    match_type,
                    matched_ticket_id,
                    now,
                ),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM heard_events WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
            return dict(row)

    def get_heard_history(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM heard_events ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def clear_heard_history(self) -> int:
        with self._lock:
            cur = self._conn.execute("DELETE FROM heard_events")
            self._conn.commit()
            return cur.rowcount

    # ── Stats ────────────────────────────────────────────────────────────────

    def get_summary_counts(self) -> dict[str, int]:
        with self._lock:
            tickets_count = self._conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
            winning_count = self._conn.execute(
                "SELECT COUNT(*) FROM winning_tickets WHERE is_active_on_site = 1"
            ).fetchone()[0]
            matched_count = self._conn.execute(
                """
                SELECT COUNT(DISTINCT t.digits)
                FROM tickets t
                INNER JOIN winning_tickets w ON w.digits = t.digits
                """
            ).fetchone()[0]
            return {
                "tickets_count": tickets_count,
                "winning_count": winning_count,
                "matched_count": matched_count,
            }
