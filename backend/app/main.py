"""FastAPI backend for Green Country Christmas Ticket Tracker."""

from __future__ import annotations

import asyncio
import contextlib
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

import httpx
from fastapi import FastAPI, File, HTTPException, Query, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import (
    CERT_HOST_IP,
    DATA_DIR,
    DEFAULT_REFERENCE_URL,
    HTTP_PORT,
    HTTPS_PORT,
    STATIONS,
    STATIC_DIR,
    STUDIO_ADDRESS,
    STUDIO_PHONE,
    WHISPER_MODEL,
)
from .database import Database
from .livestream import LivestreamListener, is_whisper_available, transcribe_audio_bytes
from .ocr_service import is_ocr_available, scan_ticket_image
from .scraper import resolve_station_stream_url, scrape_winning_numbers
from .spoken_numbers import extract_ticket_numbers_from_text
from .ticket_utils import expand_ticket_range, find_matches
from .ws_manager import WebSocketManager


# ── Pydantic Request Models ──────────────────────────────────────────────────


class TicketCreate(BaseModel):
    number: str = Field(..., min_length=1)
    store: str = ""
    note: str = ""
    source: str = "manual"
    pad_six_digits: bool = False


class BulkEntry(BaseModel):
    number: str
    store: str = ""
    note: str = ""
    source: str = "bulk"


class TicketBulkCreate(BaseModel):
    entries: list[BulkEntry] = Field(default_factory=list)
    raw_text: str = ""
    default_store: str = ""
    default_note: str = ""
    default_source: str = "bulk"


class TicketRangeCreate(BaseModel):
    start_number: str
    end_number: str
    store: str = ""
    note: str = ""
    max_count: int = Field(default=500, ge=1, le=500)


class TicketUpdate(BaseModel):
    number: str | None = None
    store: str | None = None
    note: str | None = None


class ScrapeRequest(BaseModel):
    url: str | None = None


class LivestreamStartRequest(BaseModel):
    station: str = "KWON"
    custom_url: str = ""


class TranscriptSubmitRequest(BaseModel):
    text: str
    source: str = "microphone"
    station: str = "MIC"


class SimulateRequest(BaseModel):
    text: str = ""
    number: str = ""
    station: str = "SIMULATOR"


class SettingsUpdateRequest(BaseModel):
    reference_url: str | None = None
    auto_scrape_minutes: int | None = Field(default=None, ge=0, le=1440)
    default_station: str | None = None
    custom_stream_url: str | None = None
    alert_sound: bool | None = None
    close_match_alerts: bool | None = None


# ── App Factory ──────────────────────────────────────────────────────────────


def create_app(db_path: str | None = None) -> FastAPI:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    db = Database(db_path) if db_path else Database()
    ws_manager = WebSocketManager()

    def process_transcript_sync(
        source: str,
        station: str,
        text: str,
        record_empty: bool = False,
        allowed_digits: set[str] | None = None,
    ) -> dict[str, Any]:
        candidates = extract_ticket_numbers_from_text(text)
        if allowed_digits is not None:
            candidates = [c for c in candidates if c["digits"] in allowed_digits]
        owned = db.get_all_tickets_raw()
        settings = db.get_settings()
        close_alerts_enabled = bool(settings.get("close_match_alerts", True))

        detected_items: list[dict[str, Any]] = []
        alerts: list[dict[str, Any]] = []

        for cand in candidates:
            matches = find_matches(cand["digits"], owned)
            exact_matches = matches["exact"]
            close_matches = matches["close"]

            if exact_matches:
                match_type = "exact"
                primary = exact_matches[0]
                matched_id = primary["id"]
                alert = True
            elif close_matches:
                match_type = "close"
                primary = close_matches[0]
                matched_id = primary["id"]
                alert = close_alerts_enabled
            else:
                match_type = "none"
                primary = None
                matched_id = None
                alert = False

            event = db.record_heard_event(
                source=source,
                station=station,
                raw_transcript=text,
                detected_digits=cand["digits"],
                detected_formatted=cand["formatted"],
                match_type=match_type,
                matched_ticket_id=matched_id,
            )
            payload = {
                **event,
                "digits": cand["digits"],
                "formatted": cand["formatted"],
                "exact_matches": exact_matches,
                "close_matches": close_matches,
                "matched_ticket": primary,
                "alert": alert,
                "studio_phone": STUDIO_PHONE,
                "studio_address": STUDIO_ADDRESS,
            }
            detected_items.append(payload)
            if alert:
                alerts.append(payload)

        if not candidates and record_empty and text.strip():
            db.record_heard_event(
                source=source,
                station=station,
                raw_transcript=text.strip(),
            )

        return {
            "source": source,
            "station": station,
            "text": text,
            "detected": detected_items,
            "alerts": alerts,
        }

    listener = LivestreamListener(db=db, ws_manager=ws_manager, on_transcript=process_transcript_sync)

    async def _run_scrape(url: str | None = None) -> dict[str, Any]:
        settings = db.get_settings()
        target_url = (url or settings["reference_url"] or DEFAULT_REFERENCE_URL).strip()
        try:
            parsed = await scrape_winning_numbers(target_url)
            summary = db.save_scrape_results(parsed.get("url", target_url), parsed["entries"])
            summary["drawings_count"] = parsed.get("drawings_count", 0)
            return summary
        except Exception as exc:
            err = db.record_scrape_error(target_url, str(exc))
            raise HTTPException(status_code=502, detail=err["error_message"]) from exc

    async def _auto_scrape_loop() -> None:
        while True:
            try:
                settings = db.get_settings()
                interval_min = int(settings.get("auto_scrape_minutes") or 0)
                if interval_min > 0:
                    await asyncio.sleep(interval_min * 60)
                    with contextlib.suppress(Exception):
                        parsed = await scrape_winning_numbers(settings["reference_url"])
                        db.save_scrape_results(parsed.get("url", settings["reference_url"]), parsed["entries"])
                else:
                    await asyncio.sleep(30)
            except asyncio.CancelledError:
                raise
            except Exception:
                await asyncio.sleep(30)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        bg_task = asyncio.create_task(_auto_scrape_loop())
        try:
            yield
        finally:
            bg_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await bg_task
            await listener.stop()
            db.close()

    app = FastAPI(
        title="Green Country Christmas Ticket Tracker",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Health & Metadata ────────────────────────────────────────────────────

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        counts = db.get_summary_counts()
        return {
            "status": "ok",
            "ocr_available": is_ocr_available(),
            "whisper_available": is_whisper_available(),
            "whisper_model": WHISPER_MODEL,
            "livestream_active": listener.status()["active"],
            "cert_host_ip": CERT_HOST_IP,
            "http_port": HTTP_PORT,
            "https_port": HTTPS_PORT,
            "studio_phone": STUDIO_PHONE,
            "studio_address": STUDIO_ADDRESS,
            **counts,
        }

    # ── Tickets CRUD & Lookup ────────────────────────────────────────────────

    @app.get("/api/tickets")
    def list_tickets(
        q: str = Query(default=""),
        winners_only: bool = Query(default=False),
    ) -> dict[str, Any]:
        items = db.list_tickets(q=q, winners_only=winners_only)
        counts = db.get_summary_counts()
        return {"items": items, "count": len(items), **counts}

    @app.post("/api/tickets")
    def create_ticket(body: TicketCreate) -> dict[str, Any]:
        try:
            item, created = db.add_ticket(
                number=body.number,
                store=body.store,
                note=body.note,
                source=body.source,
                pad_six_digits=body.pad_six_digits,
            )
            return {"item": item, "created": created}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/tickets/bulk")
    def create_tickets_bulk(body: TicketBulkCreate) -> dict[str, Any]:
        entries = [e.model_dump() for e in body.entries]
        if body.raw_text.strip():
            for line in body.raw_text.replace(",", "\n").splitlines():
                line = line.strip()
                if line:
                    entries.append({
                        "number": line,
                        "store": body.default_store,
                        "note": body.default_note,
                        "source": body.default_source,
                    })
        return db.add_tickets_bulk(
            entries=entries,
            default_store=body.default_store,
            default_note=body.default_note,
            default_source=body.default_source,
        )

    @app.post("/api/tickets/range")
    def create_ticket_range(body: TicketRangeCreate) -> dict[str, Any]:
        try:
            pairs = expand_ticket_range(
                body.start_number,
                body.end_number,
                max_count=body.max_count,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        entries = [
            {
                "number": formatted,
                "store": body.store,
                "note": body.note,
                "source": "range",
            }
            for _digits, formatted in pairs
        ]
        return db.add_tickets_bulk(entries=entries, default_source="range")

    @app.get("/api/tickets/lookup")
    def lookup_ticket(q: str = Query(default="")) -> dict[str, Any]:
        return db.lookup(q)

    @app.get("/api/tickets/export.csv")
    def export_csv() -> Response:
        csv_text = db.export_tickets_csv()
        return Response(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=green_country_tickets.csv"},
        )

    @app.patch("/api/tickets/{ticket_id}")
    def patch_ticket(ticket_id: int, body: TicketUpdate) -> dict[str, Any]:
        try:
            updated = db.update_ticket(
                ticket_id=ticket_id,
                number=body.number,
                store=body.store,
                note=body.note,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(status_code=409, detail="Another ticket already uses that number.") from exc
        if not updated:
            raise HTTPException(status_code=404, detail="Ticket not found.")
        return {"item": updated}

    @app.delete("/api/tickets/{ticket_id}")
    def remove_ticket(ticket_id: int) -> dict[str, Any]:
        ok = db.delete_ticket(ticket_id)
        if not ok:
            raise HTTPException(status_code=404, detail="Ticket not found.")
        return {"deleted": True, "id": ticket_id}

    # ── OCR Scanner ──────────────────────────────────────────────────────────

    @app.post("/api/ocr/scan")
    async def ocr_scan(
        file: UploadFile = File(...),
        fast: bool = Query(default=False),
    ) -> dict[str, Any]:
        if not is_ocr_available():
            raise HTTPException(
                status_code=503,
                detail="OCR engine (Tesseract + OpenCV) is not available in this environment.",
            )
        image_bytes = await file.read()
        if not image_bytes:
            raise HTTPException(status_code=400, detail="Uploaded image file is empty.")

        try:
            result = await asyncio.to_thread(scan_ticket_image, image_bytes, fast)
        except Exception as exc:
            raise HTTPException(status_code=422, detail=f"Could not process image: {exc}") from exc

        owned_digits = {t["digits"] for t in db.get_all_tickets_raw()}
        for cand in result["candidates"]:
            cand["already_owned"] = cand["digits"] in owned_digits
        return result

    # ── Bartlesville Radio Scraper ───────────────────────────────────────────

    @app.post("/api/scraper/scan")
    async def run_scraper(body: ScrapeRequest | None = None) -> dict[str, Any]:
        target_url = body.url if body else None
        summary = await _run_scrape(target_url)
        winners_payload = db.get_winners()
        return {**summary, **winners_payload}

    @app.get("/api/scraper/winners")
    def get_winners() -> dict[str, Any]:
        return db.get_winners()

    @app.get("/api/scraper/runs")
    def get_scrape_runs(limit: int = Query(default=20, ge=1, le=100)) -> dict[str, Any]:
        return {"runs": db.get_scrape_runs(limit=limit)}

    # ── Radio Stations & Audio Stream Proxy ──────────────────────────────────

    @app.get("/api/stations")
    def get_stations() -> dict[str, Any]:
        return {"stations": list(STATIONS.values())}

    @app.get("/api/stream/audio")
    async def proxy_audio_stream(
        station: str = Query(default="KWON"),
        url: str = Query(default=""),
    ) -> StreamingResponse:
        if url.strip():
            target_url = url.strip()
        else:
            st = STATIONS.get(station.upper())
            if not st:
                raise HTTPException(status_code=404, detail=f"Unknown station '{station}'.")
            target_url = await resolve_station_stream_url(st["call"], st["stream_url"])

        client = httpx.AsyncClient(timeout=httpx.Timeout(15.0, read=None), follow_redirects=True)
        try:
            req = client.build_request("GET", target_url)
            upstream = await client.send(req, stream=True)
            if upstream.status_code >= 400:
                await upstream.aclose()
                await client.aclose()
                raise HTTPException(status_code=502, detail=f"Stream returned HTTP {upstream.status_code}")
        except HTTPException:
            raise
        except Exception as exc:
            await client.aclose()
            raise HTTPException(status_code=502, detail=f"Failed to connect to audio stream: {exc}") from exc

        content_type = upstream.headers.get("content-type", "audio/mpeg")

        async def iter_audio():
            try:
                async for chunk in upstream.aiter_bytes(chunk_size=8192):
                    yield chunk
            finally:
                await upstream.aclose()
                await client.aclose()

        return StreamingResponse(
            iter_audio(),
            media_type=content_type,
            headers={"Cache-Control": "no-store"},
        )

    # ── Listener (Livestream, Microphone, Simulation) ────────────────────────

    @app.get("/api/listen/status")
    def listen_status() -> dict[str, Any]:
        return listener.status()

    @app.post("/api/listen/livestream/start")
    async def start_livestream(body: LivestreamStartRequest) -> dict[str, Any]:
        try:
            return await listener.start(station=body.station, custom_url=body.custom_url)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

    @app.post("/api/listen/livestream/stop")
    async def stop_livestream() -> dict[str, Any]:
        return await listener.stop()

    async def _broadcast_transcript_result(result: dict[str, Any]) -> None:
        if result["text"].strip():
            await ws_manager.broadcast("transcript", {
                "source": result["source"],
                "station": result["station"],
                "text": result["text"],
                "heard_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "detected_count": len(result["detected"]),
            })
        for item in result["detected"]:
            await ws_manager.broadcast("number_detected", item)
            if item.get("alert"):
                await ws_manager.broadcast("winner_alert", item)

    @app.post("/api/listen/transcript")
    async def submit_transcript(body: TranscriptSubmitRequest) -> dict[str, Any]:
        result = process_transcript_sync(
            source=body.source,
            station=body.station,
            text=body.text,
            record_empty=False,
        )
        await _broadcast_transcript_result(result)
        return result

    @app.post("/api/listen/mic-chunk")
    async def transcribe_mic_chunk(
        file: UploadFile = File(...),
        station: str = Query(default="MIC"),
    ) -> dict[str, Any]:
        audio_bytes = await file.read()
        if not audio_bytes:
            raise HTTPException(status_code=400, detail="Audio chunk is empty.")
        try:
            text = await transcribe_audio_bytes(audio_bytes)
        except RuntimeError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc

        result = process_transcript_sync(
            source="microphone",
            station=station,
            text=text,
            record_empty=False,
        )
        await _broadcast_transcript_result(result)
        return result

    @app.post("/api/listen/simulate")
    async def simulate_announcement(body: SimulateRequest) -> dict[str, Any]:
        raw = body.text.strip() or body.number.strip()
        if not raw:
            raise HTTPException(status_code=400, detail="Provide 'text' or 'number' to simulate.")
        result = process_transcript_sync(
            source="simulator",
            station=body.station,
            text=raw,
            record_empty=True,
        )
        await _broadcast_transcript_result(result)
        return result

    @app.get("/api/listen/history")
    def listen_history(limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
        return {"events": db.get_heard_history(limit=limit)}

    @app.delete("/api/listen/history")
    def clear_history() -> dict[str, Any]:
        deleted = db.clear_heard_history()
        return {"deleted": deleted}

    # ── Settings ─────────────────────────────────────────────────────────────

    @app.get("/api/settings")
    def get_settings() -> dict[str, Any]:
        return db.get_settings()

    @app.put("/api/settings")
    def update_settings(body: SettingsUpdateRequest) -> dict[str, Any]:
        return db.update_settings(body.model_dump(exclude_none=True))

    # ── WebSocket Live Feed ──────────────────────────────────────────────────

    @app.websocket("/ws/live")
    async def ws_live(websocket: WebSocket) -> None:
        await ws_manager.connect(websocket)
        try:
            await websocket.send_json({"type": "status", "payload": listener.status()})
            while True:
                # Keep socket open; ignore ping/keepalive payloads from client
                await websocket.receive_text()
        except WebSocketDisconnect:
            await ws_manager.disconnect(websocket)
        except Exception:
            await ws_manager.disconnect(websocket)

    # ── Static Frontend SPA ──────────────────────────────────────────────────

    if STATIC_DIR is not None:
        assets_dir = STATIC_DIR / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str) -> Response:
            if full_path.startswith("api/") or full_path.startswith("ws/"):
                return JSONResponse({"detail": "Not found"}, status_code=404)
            candidate = (STATIC_DIR / full_path).resolve()
            if full_path and candidate.is_file() and str(candidate).startswith(str(STATIC_DIR.resolve())):
                return FileResponse(str(candidate))
            return FileResponse(str(STATIC_DIR / "index.html"))

    return app


app = create_app()
