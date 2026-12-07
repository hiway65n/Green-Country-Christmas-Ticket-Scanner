"""Dual HTTP + HTTPS launcher running both listeners in one shared event loop."""

from __future__ import annotations

import asyncio
import ipaddress
import shutil
import signal
import subprocess
from pathlib import Path

import uvicorn

from app.config import CERT_HOST_IP, CERTS_DIR, HTTP_PORT, HTTPS_PORT
from app.main import app


def _build_san_entries(host_value: str) -> str:
    entries = ["DNS:localhost", "IP:127.0.0.1"]
    cleaned = host_value.strip()
    if cleaned:
        try:
            ipaddress.ip_address(cleaned)
            entry = f"IP:{cleaned}"
        except ValueError:
            entry = f"DNS:{cleaned}"
        if entry not in entries:
            entries.append(entry)
    return ",".join(entries)


def ensure_self_signed_cert(certs_dir: Path, host_ip: str) -> tuple[Path, Path] | None:
    """Generate a self-signed TLS certificate with SAN for localhost and CERT_HOST_IP if missing."""
    certs_dir.mkdir(parents=True, exist_ok=True)
    cert_file = certs_dir / "server.crt"
    key_file = certs_dir / "server.key"
    if cert_file.exists() and key_file.exists():
        return cert_file, key_file

    openssl = shutil.which("openssl")
    if not openssl:
        print("[TLS] openssl not found; HTTPS listener disabled.")
        return None

    san = _build_san_entries(host_ip)
    cn = host_ip.strip() or "localhost"
    cmd = [
        openssl,
        "req",
        "-x509",
        "-nodes",
        "-newkey",
        "rsa:2048",
        "-days",
        "825",
        "-keyout",
        str(key_file),
        "-out",
        str(cert_file),
        "-subj",
        f"/CN={cn}",
        "-addext",
        f"subjectAltName={san}",
    ]
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
        print(f"[TLS] Generated self-signed certificate for {san} in {certs_dir}")
        return cert_file, key_file
    except subprocess.CalledProcessError as exc:
        print(f"[TLS] Failed to generate certificate: {exc.stderr}")
        return None


class DualUvicornServer(uvicorn.Server):
    """Disable per-server signal handlers so multiple servers share one event loop."""

    def install_signal_handlers(self) -> None:
        return


async def run_dual_servers() -> None:
    cert_pair = ensure_self_signed_cert(CERTS_DIR, CERT_HOST_IP)

    http_config = uvicorn.Config(
        app=app,
        host="0.0.0.0",
        port=HTTP_PORT,
        log_level="info",
        ws="websockets",
    )
    servers: list[DualUvicornServer] = [DualUvicornServer(http_config)]

    if cert_pair is not None:
        cert_file, key_file = cert_pair
        https_config = uvicorn.Config(
            app=app,
            host="0.0.0.0",
            port=HTTPS_PORT,
            ssl_certfile=str(cert_file),
            ssl_keyfile=str(key_file),
            log_level="info",
            ws="websockets",
        )
        servers.append(DualUvicornServer(https_config))
        print(f"[Server] Listening on http://0.0.0.0:{HTTP_PORT} and https://0.0.0.0:{HTTPS_PORT}")
    else:
        print(f"[Server] Listening on http://0.0.0.0:{HTTP_PORT}")

    loop = asyncio.get_running_loop()

    def _request_shutdown() -> None:
        for srv in servers:
            srv.should_exit = True

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _request_shutdown)
        except NotImplementedError:
            signal.signal(sig, lambda *_args: _request_shutdown())

    await asyncio.gather(*(srv.serve() for srv in servers))


if __name__ == "__main__":
    asyncio.run(run_dual_servers())
