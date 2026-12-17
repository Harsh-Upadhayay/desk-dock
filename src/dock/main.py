"""Entry point: starts the tile refresher and serves the page."""
from __future__ import annotations

import json
import logging
import os
import threading
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import notify, page
from .board import build
from .collectors.local import TRACKS
from .config import Config
from .store import Store

log = logging.getLogger("dock")
STATIC = Path(__file__).parent / "static"


class App:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        os.makedirs(cfg.data_dir, exist_ok=True)
        self.store = Store(os.path.join(cfg.data_dir, "dock.db"))
        self.board = build(cfg, self.store)
        self.links = {s.id: s for s in self.board.specs}

    def link_for(self, tile_id: str) -> str:
        for t in self.board.snapshot():
            if t["id"] == tile_id:
                return t.get("link") or ""
        return ""

    def start(self, track: str, tile_id: str) -> dict:
        if track not in TRACKS:
            raise ValueError(track)
        self.store.start_session(track)
        self.board.refresh(self.links["focus"])
        link = self.link_for(tile_id)
        pushed = notify.push(self.cfg, f"Start: {TRACKS[track]}", "Session started from the desk dock.", link)
        return {"track": track, "link": link, "pushed": pushed}

    def open(self, tile_id: str) -> dict:
        spec = self.links.get(tile_id)
        link = self.link_for(tile_id)
        pushed = bool(spec and link) and notify.push(self.cfg, f"Open: {spec.title}", link, link)
        return {"link": link, "pushed": pushed}


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        server_version = "desk-dock"

        def log_message(self, fmt, *args):  # keep the pod log quiet: no per-request lines
            pass

        def _send(self, body: str | bytes, ctype: str = "text/html; charset=utf-8", status=HTTPStatus.OK,
                  cache: str = "no-store"):
            data = body.encode() if isinstance(body, str) else body
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", cache)
            self.end_headers()
            self.wfile.write(data)

        def _json(self, obj, status=HTTPStatus.OK):
            self._send(json.dumps(obj), "application/json", status)

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            q = urllib.parse.parse_qs(u.query)
            kiosk = q.get("kiosk", ["0"])[0] == "1"
            if u.path == "/":
                return self._send(page.page(app.board.snapshot(), app.store.active_session(), kiosk))
            if u.path == "/fragment":
                return self._send(page.grid(app.board.snapshot(), app.store.active_session(), kiosk))
            if u.path == "/api/tiles":
                return self._json({"tiles": app.board.snapshot(), "session": app.store.active_session()})
            if u.path == "/sysdesign":
                return self._send(page.sysdesign_page(app.store.sysdesign()))
            if u.path == "/manifest.webmanifest":
                return self._send(page.MANIFEST, "application/manifest+json", cache="max-age=3600")
            if u.path == "/healthz":
                return self._send("ok", "text/plain")
            if u.path.startswith("/static/"):
                f = STATIC / u.path.rsplit("/", 1)[-1]
                if f.is_file():
                    ctype = "text/css" if f.suffix == ".css" else "application/javascript"
                    return self._send(f.read_bytes(), ctype, cache="max-age=300")
            self._send("not found", "text/plain", HTTPStatus.NOT_FOUND)

        def do_POST(self):
            u = urllib.parse.urlparse(self.path)
            q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
            try:
                if u.path == "/api/session/start":
                    return self._json(app.start(q.get("track", ""), q.get("tile", "")))
                if u.path == "/api/session/stop":
                    app.store.stop_session()
                    app.board.refresh(app.links["focus"])
                    return self._json({"ok": True})
                if u.path == "/api/open":
                    return self._json(app.open(q.get("tile", "")))
                if u.path == "/api/sysdesign/toggle":
                    app.store.toggle_sysdesign(q.get("id", ""))
                    app.board.refresh(app.links["sysdesign"])
                    return self._json({"ok": True})
            except ValueError:
                return self._json({"error": "bad request"}, HTTPStatus.BAD_REQUEST)
            self._json({"error": "not found"}, HTTPStatus.NOT_FOUND)

    return Handler


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = Config()
    app = App(cfg)
    threading.Thread(target=app.board.run_forever, daemon=True, name="refresher").start()
    srv = ThreadingHTTPServer(("0.0.0.0", cfg.port), make_handler(app))
    log.info("desk-dock on :%d with %d tiles", cfg.port, len(app.board.specs))
    srv.serve_forever()


if __name__ == "__main__":
    main()
