"""Loopback HTTP service or separate radio process writing a sanitized snapshot."""

import argparse
import json
import mimetypes
import os
import signal
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from . import demo, radios
from .traffic import Store

WEB = Path(__file__).resolve().parents[1] / "web"
ASSETS = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/receiver.js": ("receiver.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
}


APP_FILES = frozenset(
    "/" + name
    for name in [
        "skyalarm.html",
        "sw.js",
        "coordinate-tools.js",
        "manifest.json",
        "icon-192x192.png",
        "icon-512x512.png",
        "data/gcg2016v2023-cm.i16",
        "leaflet.js",
        "leaflet.css",
        "leaflet-LICENSE.txt",
        "images/layers.png",
        "images/layers-2x.png",
        "images/marker-icon.png",
        "images/marker-icon-2x.png",
        "images/marker-shadow.png",
    ]
)
ASSETS["/skyalarm-bridge.js"] = ("skyalarm-bridge.js", "text/javascript")


def handler(snapshot, app=None):
    class API(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            if self.headers.get("Host") not in (
                f"127.0.0.1:{self.server.server_port}",
                f"localhost:{self.server.server_port}",
            ):
                return self.send_error(403)
            route = urlsplit(self.path).path
            if route == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            if route in ASSETS:
                file, mime = ASSETS[route]
                body = (WEB / file).read_bytes()
                if app and route == "/":
                    body = body.replace(
                        b"<nav>", b'<nav><a href="/skyalarm.html">SkyAlarm</a> '
                    )
            elif app and route in (
                "/.netlify/functions/adsb",
                "/.netlify/functions/ogn",
            ):
                # Only the two fixed, locally supplied SkyAlarm functions. Do not
                # forward browser credentials, cookies or HTTP headers.
                mime = "application/json"
                try:
                    result = subprocess.run(
                        [
                            "node",
                            str(WEB / "online.cjs"),
                            str(app.resolve()),
                            route.rsplit("/", 1)[1],
                        ],
                        input=urlsplit(self.path).query.encode(),
                        capture_output=True,
                        timeout=9,
                        check=True,
                        env={"PATH": os.environ["PATH"]},
                    )
                    body = result.stdout
                    if not isinstance(json.loads(body).get("ac"), list):
                        raise ValueError("Invalid response")
                except (
                    OSError,
                    ValueError,
                    subprocess.SubprocessError,
                    AttributeError,
                ):
                    return self.send_error(502, "Online feed unavailable")
            elif app and route in APP_FILES:
                mime = mimetypes.guess_type(route)[0] or "application/octet-stream"
                try:
                    body = (app / route[1:]).read_bytes()
                except OSError:
                    return self.send_error(404)
            elif route in ("/api/v1/traffic", "/api/v1/health"):
                mime = "application/json"
                try:
                    data = snapshot()
                    if route.endswith("/health"):
                        data = {k: v for k, v in data.items() if k != "targets"}
                    body = json.dumps(data, allow_nan=False).encode()
                except (OSError, ValueError, TypeError, KeyError):
                    return self.send_error(503, "Receiver unavailable")
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
                "script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: https://*.tile.openstreetmap.org https://server.arcgisonline.com https://uas-betrieb.de https://maps.dwd.de; "
                "connect-src 'self' https://api.brightsky.dev https://api.open-meteo.com https://uas-betrieb.de"
                if route == "/skyalarm.html"
                else "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
            )
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return API


def load(path):
    data = json.loads(path.read_bytes())
    if not -1000 <= time.time() * 1000 - data["generatedAtMs"] <= 3000:
        raise ValueError("Snapshot expired")
    return data


def write(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, allow_nan=False))
    os.replace(temp, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true")
    source.add_argument("--config", type=Path)
    source.add_argument("--snapshot", type=Path, help="read collector snapshots")
    parser.add_argument("--output", type=Path, help="collector only, no HTTP")
    parser.add_argument("--port", type=int, default=8754)
    parser.add_argument("--app", type=Path, help="Local SkyAlarm bundle directory")
    args = parser.parse_args()
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    workers = []
    if args.snapshot:
        if args.output:
            parser.error("Use --output only with --config or --demo")

        def snapshot():
            return load(args.snapshot)
    else:
        config = {} if args.demo else json.loads(args.config.read_text())
        names = (
            ["rid24", "rid5", "ble", "adsb"] if args.demo else radios.validate(config)
        )
        store = Store(names, args.demo)
        snapshot = store.snapshot
        if args.demo:
            demo.tick(store)

            def simulate():
                while not stop.wait(1):
                    demo.tick(store)

            threading.Thread(target=simulate, daemon=True).start()
        else:
            workers = radios.start(config, store, stop)
    try:
        if args.output:
            while not stop.is_set():
                write(args.output, snapshot())
                stop.wait(0.25)
        else:
            with ThreadingHTTPServer(
                ("127.0.0.1", args.port), handler(snapshot, args.app)
            ) as server:
                server.timeout = 0.25
                print(
                    f"SkyAlarm Receiver: http://127.0.0.1:{server.server_port}/",
                    flush=True,
                )
                while not stop.is_set():
                    server.handle_request()
    finally:
        stop.set()
        for worker in workers:
            worker.join(timeout=3)


if __name__ == "__main__":
    main()
