"""Application configuration and station definitions."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _resolve_data_dir() -> Path:
    env_dir = os.getenv("DATA_DIR")
    if env_dir:
        return Path(env_dir)
    docker_data = Path("/data")
    if docker_data.exists() and docker_data.is_dir():
        return docker_data
    return BASE_DIR / "data"


def _resolve_models_dir(data_dir: Path) -> Path:
    env_dir = os.getenv("MODELS_DIR")
    if env_dir:
        return Path(env_dir)
    docker_models = Path("/app/models")
    if docker_models.exists() and docker_models.is_dir():
        return docker_models
    return data_dir / "models"


def _resolve_static_dir() -> Path | None:
    env_dir = os.getenv("STATIC_DIR")
    candidates = []
    if env_dir:
        candidates.append(Path(env_dir))
    candidates.extend([
        Path("/app/static"),
        BASE_DIR.parent / "frontend" / "dist",
    ])
    for path in candidates:
        if path.exists() and (path / "index.html").exists():
            return path
    return None


DATA_DIR: Path = _resolve_data_dir()
DB_PATH: Path = Path(os.getenv("DB_PATH", str(DATA_DIR / "tickets.db")))
CERTS_DIR: Path = Path(os.getenv("CERTS_DIR", str(DATA_DIR / "certs")))
MODELS_DIR: Path = _resolve_models_dir(DATA_DIR)
STATIC_DIR: Path | None = _resolve_static_dir()

WHISPER_MODEL: str = os.getenv("WHISPER_MODEL", "tiny.en")
CERT_HOST_IP: str = os.getenv("CERT_HOST_IP", "127.0.0.1")
HTTP_PORT: int = int(os.getenv("HTTP_PORT", "8080"))
HTTPS_PORT: int = int(os.getenv("HTTPS_PORT", "8443"))

DEFAULT_REFERENCE_URL: str = os.getenv(
    "DEFAULT_REFERENCE_URL",
    "https://www.bartlesvilleradio.com/site/green_country_christmas.html",
)

STUDIO_PHONE: str = "918-336-1001"
STUDIO_ADDRESS: str = "1200 SE Frank Phillips Blvd., Bartlesville, OK 74003"

STATIONS: dict[str, dict[str, str]] = {
    "KWON": {
        "id": "KWON",
        "name": "KWON — News/Talk",
        "subtitle": "1400 AM / 93.3 FM / 95.1 FM",
        "call": "KWON-AM",
        "stream_url": "https://stream.surfernetwork.com/ayp3bnotdjzuv",
        "player_url": "http://www.lightningstream.com/Player.aspx?call=KWON-AM",
    },
    "KYFM": {
        "id": "KYFM",
        "name": "KYFM — Your Favorite Music",
        "subtitle": "100.1 FM",
        "call": "KYFM-FM",
        "stream_url": "https://stream.surfernetwork.com/xkwo6qdg3ruvv",
        "player_url": "http://www.lightningstream.com/Player.aspx?call=KYFM-FM",
    },
    "KRIG": {
        "id": "KRIG",
        "name": "KRIG — Real Country",
        "subtitle": "104.9 FM",
        "call": "KRIG-FM",
        "stream_url": "https://stream.surfernetwork.com/muzjodbq04rtv",
        "player_url": "http://www.lightningstream.com/Player.aspx?call=KRIG-FM",
    },
    "KPGM": {
        "id": "KPGM",
        "name": "KPGM — Pawhuska",
        "subtitle": "1500 AM / 99.1 FM",
        "call": "KPGM-AM",
        "stream_url": "https://stream.surfernetwork.com/hyhzdkmrjfcvv",
        "player_url": "http://www.lightningstream.com/Player.aspx?call=KPGM-AM",
    },
}
