# Green Country Christmas Ticket Scanner

A mobile-first, Dockerized Progressive Web App (PWA) for scanning, tracking, looking up, and live-monitoring **Green Country Christmas** tickets from [Bartlesville Radio](https://www.bartlesvilleradio.com/site/green_country_christmas.html) (`KWON`, `KYFM`, `KRIG`, `KPGM`).

> **Note:** This project was vibe coded using **Antigravity**.

---

## Features

- **Perpendicular & Multi-Ticket OCR Scanner (`Scan` tab)**
  - Built specifically for real Green Country Christmas tickets where the 7-digit number (`0454680` → `0-45-46-80`) is printed perpendicular to the ticket body along the end strip.
  - Detects pale mint-green ticket contours against table/wood backgrounds, deskews angled tickets, normalizes uneven shadows, removes box borders via connected-component filtering, and crops an upright preview thumbnail for review.
  - **Live Camera Viewfinder + Continuous Auto-Scan:** Serialized single-in-flight scanning with blur/no-ticket fast skip, 2-frame consensus locking, audio confirmation beep, and optional one-tap auto-save.
  - **Native Photo / Multi-File Upload:** Snap a photo or upload a fan of multiple tickets even over plain HTTP.

- **Ticket Manager & Instant Quick Lookup (`My Tickets` tab & Top Search Bar)**
  - Normalizes all 7-digit tickets into canonical `X-XX-XX-XX` format (`0-32-80-46`).
  - Supports single entry, sequential roll ranges (`Start` → `End`, up to 500 tickets), bulk paste/import, inline editing, and CSV export.
  - Instant search across your saved tickets and scraped winners (including 6/7-digit close matches).

- **On-Demand & Scheduled Website Checker (`Winners` tab)**
  - Scrapes [Bartlesville Radio's Green Country Christmas page](https://www.bartlesvilleradio.com/site/green_country_christmas.html) on demand or on a configurable background interval.
  - Extracts daily and grand-finale winning numbers, prizes, sponsors, and 3-business-day claim deadlines, and highlights any matching tickets you own.

- **Live Radio Stream & Microphone Listener (`Listen` tab)**
  - **Server-Side Livestream Monitor:** Connects to live audio streams for **KWON**, **KYFM**, **KRIG**, **KPGM** (or a custom stream URL), decodes via `ffmpeg`, and transcribes overlapping 6-second windows with `faster-whisper` (`tiny.en`).
  - **Microphone Room Listener:** Uses your device's microphone (via the Browser Web Speech API or server Whisper audio chunks) when placed near a car or home radio.
  - **Spoken Number Parser & Instant Winner Alert:** Recognizes both digit transcripts (`0-32-80-46`) and spoken English (`"zero thirty-two eighty forty-six"`, `"oh one three double zero eighty-three"`), filters out studio phone numbers (`918-336-1001`) and station frequencies, and triggers a chime + modal alert with a one-tap `tel:9183361001` call button.

---

## Quick Start (Docker Compose)

### Prerequisites
- Docker and Docker Compose v2+

### 1. Configure environment
```bash
cp .env.example .env
```
Edit `.env` and set `CERT_HOST_IP` to your Docker server's LAN IP or hostname (for example `192.168.1.100`):
```env
CERT_HOST_IP=192.168.1.100
HTTP_PORT_HOST=8085
HTTPS_PORT_HOST=8443
WHISPER_MODEL=tiny.en
```

### 2. Build and start
```bash
docker compose up -d --build
```
The image pre-installs `ffmpeg`, `tesseract-ocr`, OpenCV, and downloads the `tiny.en` `faster-whisper` model so scanning and radio transcription work immediately after startup.

### 3. Open in your browser
- **HTTPS (recommended for mobile live camera & microphone):** `https://<SERVER_IP>:8443`
- **HTTP:** `http://<SERVER_IP>:8085`

> **Mobile Camera & Microphone Note:** iOS Safari and Android Chrome require a secure context (`HTTPS`) to access `getUserMedia` (live camera viewfinder and microphone) over a LAN IP. When opening `https://<SERVER_IP>:8443` for the first time, accept the self-signed certificate warning once. Even on plain HTTP (`:8085`), the **"Take Photo / Upload"** button uses native OS camera capture and works without HTTPS.

---

## Configuration

| Variable | Default | Description |
| --- | --- | --- |
| `CERT_HOST_IP` | `127.0.0.1` | IP address or DNS hostname placed in the auto-generated self-signed TLS certificate SAN |
| `HTTP_PORT_HOST` | `8085` | Host port mapped to container port `8080` (HTTP) |
| `HTTPS_PORT_HOST` | `8443` | Host port mapped to container port `8443` (HTTPS) |
| `HTTP_PORT` | `8080` | Internal HTTP listener port inside the container |
| `HTTPS_PORT` | `8443` | Internal HTTPS listener port inside the container |
| `WHISPER_MODEL` | `tiny.en` | `faster-whisper` model size (`tiny.en`, `base.en`, etc.) |
| `OMP_THREAD_LIMIT` | `1` | Limits Tesseract OpenMP threads to prevent CPU contention during continuous scanning |
| `DEFAULT_REFERENCE_URL` | `https://www.bartlesvilleradio.com/site/green_country_christmas.html` | Reference page scraped for winning ticket numbers |
| `DATA_DIR` | `/data` (or `./data` locally) | Persistent storage directory for SQLite (`tickets.db`) and TLS certs (`certs/`) |
| `MODELS_DIR` | `/app/models` | Directory where `faster-whisper` models are cached |

Persistent data (`tickets.db` and generated TLS certificates) is stored in `./data` on the host. If you change `CERT_HOST_IP` later, delete `./data/certs` and restart the container to regenerate the TLS certificate with the new SAN.

---

## Remote Deployment Helper (`deploy.ps1`)

From Windows PowerShell, you can package and deploy directly over OpenSSH to any Linux Docker host:

```powershell
.\deploy.ps1 -ServerHost <SERVER_IP_OR_HOST> -User <SSH_USER>
```

Optional `-RemoteDir` defaults to `/opt/green-country-tickets`.

---

## Architecture & Tech Stack

- **Backend:** Python 3.11, FastAPI, Uvicorn (dual HTTP + HTTPS servers sharing one asyncio event loop), SQLite (WAL mode), BeautifulSoup4, `httpx`, Pillow, OpenCV (`opencv-python-headless`), Tesseract OCR (`pytesseract`), `ffmpeg`, `faster-whisper`, WebSockets.
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, Lucide Icons, Web Audio API, Web Speech API / MediaRecorder.
- **API Reference:** See [docs/API.md](docs/API.md) for all REST endpoints and WebSocket events.

---

## Local Development & Testing

### Backend
```bash
cd backend
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pytest -v tests
python run_server.py
```
> Note: `pytesseract` requires the `tesseract-ocr` system binary and `faster-whisper` audio decoding requires `ffmpeg`. If omitted locally, unit/API tests still pass and OCR/Whisper endpoints report availability via `/api/health`.

### Frontend
```bash
cd frontend
npm install
npm run dev      # Vite dev server with /api & /ws proxy to localhost:8080
npm run build    # TypeScript check + production bundle in frontend/dist/
```

---

## License

Licensed under the [MIT License](LICENSE).
