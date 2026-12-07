"""Livestream & microphone Whisper transcription engine for radio number listening."""

from __future__ import annotations

import asyncio
import contextlib
import shutil
import subprocess
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable

from .config import MODELS_DIR, STATIONS, WHISPER_MODEL
from .database import Database
from .spoken_numbers import extract_ticket_numbers_from_text
from .ticket_utils import find_matches
from .ws_manager import WebSocketManager

try:
    import numpy as np  # type: ignore
    from faster_whisper import WhisperModel  # type: ignore

    _WHISPER_IMPORTED = True
except ImportError:
    np = None
    WhisperModel = None
    _WHISPER_IMPORTED = False

INITIAL_PROMPT = (
    "Green Country Christmas winning ticket numbers on KWON KYFM KRIG KPGM "
    "Bartlesville Radio. Ticket numbers are 7 digits like 0-32-80-46, "
    "0-11-33-67, 0-64-20-01, 0-13-00-83."
)

SAMPLE_RATE = 16000
BYTES_PER_SAMPLE = 2
ONE_SECOND_BYTES = SAMPLE_RATE * BYTES_PER_SAMPLE  # 32000 bytes
WINDOW_SECONDS = 6
STRIDE_SECONDS = 4
COOLDOWN_SECONDS = 15.0

_model_lock = threading.Lock()
_whisper_model: Any = None


def is_ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def is_whisper_available() -> bool:
    return _WHISPER_IMPORTED and is_ffmpeg_available()


def get_whisper_model() -> Any:
    """Lazy-load and cache the faster-whisper model."""
    global _whisper_model
    if not _WHISPER_IMPORTED:
        raise RuntimeError(
            "faster-whisper is not installed in this environment. "
            "Run inside the Docker container or install faster-whisper and numpy."
        )
    with _model_lock:
        if _whisper_model is None:
            MODELS_DIR.mkdir(parents=True, exist_ok=True)
            _whisper_model = WhisperModel(
                WHISPER_MODEL,
                device="cpu",
                compute_type="int8",
                download_root=str(MODELS_DIR),
            )
        return _whisper_model


def _transcribe_float32_sync(samples: Any) -> str:
    model = get_whisper_model()
    with _model_lock:
        segments, _ = model.transcribe(
            samples,
            language="en",
            beam_size=1,
            vad_filter=True,
            initial_prompt=INITIAL_PROMPT,
            condition_on_previous_text=False,
        )
        parts = [seg.text.strip() for seg in segments if seg.text and seg.text.strip()]
        return " ".join(parts).strip()


def _transcribe_audio_bytes_sync(audio_bytes: bytes) -> str:
    if not is_ffmpeg_available():
        raise RuntimeError("ffmpeg binary is not installed in this environment.")
    proc = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            "pipe:0",
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(SAMPLE_RATE),
            "-f",
            "s16le",
            "pipe:1",
        ],
        input=audio_bytes,
        capture_output=True,
        timeout=25,
    )
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"ffmpeg failed to decode audio chunk: {err}")

    pcm = proc.stdout
    if len(pcm) < BYTES_PER_SAMPLE * 800:
        return ""

    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    rms = float(np.sqrt(np.mean(samples * samples)))
    if rms < 0.004:
        return ""
    return _transcribe_float32_sync(samples)


async def transcribe_audio_bytes(audio_bytes: bytes) -> str:
    """Decode uploaded audio bytes (e.g. webm/ogg/wav) and transcribe via Whisper."""
    if not is_whisper_available():
        raise RuntimeError(
            "Server Whisper transcription requires faster-whisper, numpy, and ffmpeg."
        )
    return await asyncio.to_thread(_transcribe_audio_bytes_sync, audio_bytes)


class LivestreamListener:
    """Background ffmpeg + Whisper listener for Bartlesville Radio live streams."""

    def __init__(
        self,
        db: Database,
        ws_manager: WebSocketManager,
        on_transcript: Callable[..., dict[str, Any]],
    ) -> None:
        self._db = db
        self._ws = ws_manager
        self._on_transcript = on_transcript
        self._task: asyncio.Task[None] | None = None
        self._proc: asyncio.subprocess.Process | None = None
        self._active = False
        self._station = ""
        self._stream_url = ""
        self._started_at = ""
        self._last_transcript = ""
        self._last_error = ""
        self._chunks_processed = 0
        self._recent_digits: dict[str, float] = {}

    def status(self) -> dict[str, Any]:
        return {
            "active": self._active,
            "station": self._station,
            "stream_url": self._stream_url,
            "started_at": self._started_at,
            "last_transcript": self._last_transcript,
            "last_error": self._last_error,
            "chunks_processed": self._chunks_processed,
            "whisper_available": is_whisper_available(),
            "whisper_model": WHISPER_MODEL,
        }

    def should_process_digit(self, digits: str) -> bool:
        now = time.monotonic()
        # Prune expired entries
        expired = [k for k, ts in self._recent_digits.items() if now - ts > COOLDOWN_SECONDS]
        for k in expired:
            self._recent_digits.pop(k, None)
        if digits in self._recent_digits:
            return False
        self._recent_digits[digits] = now
        return True

    async def start(self, station: str = "KWON", custom_url: str = "") -> dict[str, Any]:
        if not is_whisper_available():
            raise RuntimeError(
                "Livestream transcription requires faster-whisper, numpy, and ffmpeg (included in Docker image)."
            )

        await self.stop()

        if custom_url.strip():
            stream_url = custom_url.strip()
            station_label = station or "CUSTOM"
        else:
            st = STATIONS.get(station.upper())
            if not st:
                raise ValueError(f"Unknown station '{station}'.")
            station_label = st["id"]
            stream_url = st["stream_url"]

        self._active = True
        self._station = station_label
        self._stream_url = stream_url
        self._started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self._last_transcript = ""
        self._last_error = ""
        self._chunks_processed = 0
        self._recent_digits.clear()

        self._task = asyncio.create_task(self._run_loop(station_label, stream_url))
        await self._ws.broadcast("status", self.status())
        return self.status()

    async def stop(self) -> dict[str, Any]:
        self._active = False
        if self._proc and self._proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):
                self._proc.terminate()
            try:
                await asyncio.wait_for(self._proc.wait(), timeout=3.0)
            except asyncio.TimeoutError:
                with contextlib.suppress(ProcessLookupError):
                    self._proc.kill()
        self._proc = None

        if self._task and not self._task.done():
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
        self._task = None

        await self._ws.broadcast("status", self.status())
        return self.status()

    async def _run_loop(self, station: str, stream_url: str) -> None:
        while self._active:
            try:
                self._proc = await asyncio.create_subprocess_exec(
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "warning",
                    "-reconnect",
                    "1",
                    "-reconnect_streamed",
                    "1",
                    "-reconnect_delay_max",
                    "5",
                    "-i",
                    stream_url,
                    "-vn",
                    "-ac",
                    "1",
                    "-ar",
                    str(SAMPLE_RATE),
                    "-f",
                    "s16le",
                    "pipe:1",
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                stdout = self._proc.stdout
                assert stdout is not None

                ring: deque[bytes] = deque(maxlen=WINDOW_SECONDS)
                seconds_since_eval = 0

                while self._active:
                    try:
                        frame = await asyncio.wait_for(
                            stdout.readexactly(ONE_SECOND_BYTES),
                            timeout=15.0,
                        )
                    except (asyncio.IncompleteReadError, asyncio.TimeoutError):
                        break

                    ring.append(frame)
                    seconds_since_eval += 1

                    if len(ring) >= 3 and seconds_since_eval >= STRIDE_SECONDS:
                        seconds_since_eval = 0
                        pcm_bytes = b"".join(ring)
                        samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0
                        rms = float(np.sqrt(np.mean(samples * samples)))
                        self._chunks_processed += 1

                        if rms < 0.005:
                            continue

                        text = await asyncio.to_thread(_transcribe_float32_sync, samples)
                        if not text:
                            continue

                        self._last_transcript = text
                        await self._handle_transcript_text(station, text)

                if self._active and self._proc and self._proc.stderr:
                    err_bytes = await self._proc.stderr.read()
                    err_msg = err_bytes.decode("utf-8", errors="replace").strip()
                    if err_msg:
                        self._last_error = err_msg[-240:]

            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._last_error = str(exc)
                await self._ws.broadcast("status", self.status())

            if self._active:
                await asyncio.sleep(3.0)

    async def _handle_transcript_text(self, station: str, text: str) -> None:
        # Filter duplicates within cooldown window before recording/dispatching
        candidates = extract_ticket_numbers_from_text(text)
        filtered_digits = {c["digits"] for c in candidates if self.should_process_digit(c["digits"])}

        result = self._on_transcript("livestream", station, text, allowed_digits=filtered_digits)
        await self._ws.broadcast("transcript", {
            "source": "livestream",
            "station": station,
            "text": text,
            "heard_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "detected_count": len(result.get("detected", [])),
        })
        for item in result.get("detected", []):
            await self._ws.broadcast("number_detected", item)
            if item.get("alert"):
                await self._ws.broadcast("winner_alert", item)
