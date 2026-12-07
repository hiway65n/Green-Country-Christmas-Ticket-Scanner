# API Reference

All REST endpoints are served on both HTTP (`:8080` internal / `:8085` default host) and HTTPS (`:8443`).

## Health & Metadata

- **`GET /api/health`**
  Returns server status, OCR/Whisper availability, TLS host config, studio contact info, and ticket/winner counts.

## Tickets & Lookup

- **`GET /api/tickets?q=&winners_only=false`** — List saved tickets (filtered by search text/digits or winner status).
- **`POST /api/tickets`** — Add a single ticket:
  ```json
  { "number": "0-45-46-80", "store": "Local Shop", "note": "", "source": "manual", "pad_six_digits": false }
  ```
- **`POST /api/tickets/bulk`** — Bulk add via `entries` array or newline/comma-separated `raw_text`.
- **`POST /api/tickets/range`** — Expand and add an inclusive roll range (up to 500 tickets):
  ```json
  { "start_number": "0-45-46-80", "end_number": "0-45-46-95", "store": "Local Shop", "note": "" }
  ```
- **`PATCH /api/tickets/{ticket_id}`** — Update ticket number, store, or note.
- **`DELETE /api/tickets/{ticket_id}`** — Delete a ticket.
- **`GET /api/tickets/lookup?q=...`** — Instant lookup returning `exact_owned`, `partial_owned`, `close_owned` (6/7 digit Hamming distance 1), and `winning_matches`.
- **`GET /api/tickets/export.csv`** — Download all saved tickets and match details as CSV.

## OCR Scanner

- **`POST /api/ocr/scan?fast=false`** (`multipart/form-data` with `file`)
  - `fast=false` (default): Full multi-stage green-ticket + perpendicular end-strip + whole-image fallback OCR.
  - `fast=true`: Optimized for live continuous camera scanning; returns quickly with `skipped_reason` (`"no_ticket"` or `"blurry"`) when no readable green ticket is framed.
  - Returns `candidates` (`digits`, `formatted`, `confidence`, `bbox`, `crop_base64`, `already_owned`), `count`, `processing_ms`, and `skipped_reason`.

## Website Scraper & Winners

- **`POST /api/scraper/scan`** — Scrape `url` (defaults to `settings.reference_url`) for winning numbers, persist results, and return matched owned tickets.
- **`GET /api/scraper/winners`** — Return cached winning numbers, `matched_user_winners`, and `last_run`.
- **`GET /api/scraper/runs?limit=20`** — Return recent scrape run logs.

## Radio Stations, Stream Proxy & Live Listener

- **`GET /api/stations`** — List configured Bartlesville Radio stations (`KWON`, `KYFM`, `KRIG`, `KPGM`).
- **`GET /api/stream/audio?station=KWON`** — Audio stream proxy (`audio/mpeg`) for browser playback without CORS/mixed-content issues.
- **`GET /api/listen/status`** — Current `LivestreamListener` status and Whisper readiness.
- **`POST /api/listen/livestream/start`** — Start server-side `ffmpeg` + Whisper monitoring (`{"station": "KWON", "custom_url": ""}`).
- **`POST /api/listen/livestream/stop`** — Stop livestream monitoring.
- **`POST /api/listen/transcript`** — Submit browser speech transcript (`{"text": "...", "source": "microphone", "station": "MIC"}`) for number extraction and matching.
- **`POST /api/listen/mic-chunk?station=MIC`** (`multipart/form-data` with `file`) — Decode uploaded audio blob via `ffmpeg` and transcribe with server Whisper.
- **`POST /api/listen/simulate`** — Simulate a spoken announcement (`{"text": "zero forty-five forty-six eighty"}` or `{"number": "0-45-46-80"}`).
- **`GET /api/listen/history?limit=100`** / **`DELETE /api/listen/history`** — View or clear heard number events.

## Settings

- **`GET /api/settings`** / **`PUT /api/settings`** — Read or update `reference_url`, `auto_scrape_minutes`, `default_station`, `custom_stream_url`, `alert_sound`, and `close_match_alerts`.

## WebSocket (`/ws/live`)

Server pushes JSON events of the form `{ "type": "<event>", "payload": ... }`:
- `status` — Listener state updates
- `transcript` — New speech transcript chunk
- `number_detected` — Candidate 7-digit number extracted from speech
- `winner_alert` — Exact or close match found in saved tickets
