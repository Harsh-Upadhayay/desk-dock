"""Server-rendered HTML. The page is deliberately tiny: no framework, one stylesheet, one short
script that swaps the grid every 30 s. The tablet also runs the face camera, so the page must
cost almost nothing to keep on screen."""
from __future__ import annotations

import html
import time

from .collectors.local import TRACKS
from .tiles import until

E = html.escape


def tile_html(t: dict, kiosk: bool) -> str:
    stale = t["updated"] and time.time() - t["updated"] > 900
    bar = ""
    if t.get("progress") is not None:
        bar = f'<div class="bar"><i style="width:{max(0, min(1, t["progress"])) * 100:.0f}%"></i></div>'
    lines = "".join(f"<li>{E(str(d))}</li>" for d in (t.get("detail") or [])[:4])
    err = f'<div class="err">{E(t["error"])}</div>' if t.get("error") else ""
    attrs = f'data-id="{E(t["id"])}" data-link="{E(t.get("link") or "")}" data-track="{E(t.get("track") or "")}"'
    cls = f'tile {E(t["status"])}{" stale" if stale else ""}{" wide" if t["id"] == "clock" else ""}'
    return (f'<section class="{cls}" {attrs}><h2>{E(t["title"])}</h2>'
            f'<div class="v">{E(t["value"])}</div>{bar}<ul>{lines}</ul>{err}</section>')


def banner(active: dict | None) -> str:
    if not active:
        return '<div id="now" hidden></div>'
    name = TRACKS.get(active["track"], active["track"])
    return (f'<div id="now">Working on <b>{E(name)}</b> · {until(time.time() - active["started"])}'
            f' <button data-stop>Stop</button></div>')


def grid(tiles: list[dict], active: dict | None, kiosk: bool) -> str:
    return banner(active) + '<main id="grid">' + "".join(tile_html(t, kiosk) for t in tiles) + "</main>"


def page(tiles: list[dict], active: dict | None, kiosk: bool) -> str:
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#0b0d10">
<link rel="manifest" href="/manifest.webmanifest">
<title>Desk dock</title><link rel="stylesheet" href="/static/dock.css">
</head><body class="{'kiosk' if kiosk else ''}">
<div id="root">{grid(tiles, active, kiosk)}</div>
<div id="toast" hidden></div>
<script src="/static/dock.js"></script>
</body></html>"""


def sysdesign_page(topics: list[dict]) -> str:
    rows, section = [], None
    for t in topics:
        if t["section"] != section:
            section = t["section"]
            rows.append(f"<h2>{E(section)}</h2>")
        checked = " checked" if t["done"] else ""
        rows.append(f'<label><input type="checkbox" data-topic="{E(t["id"])}"{checked}> {E(t["title"])}</label>')
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>System design</title>
<link rel="stylesheet" href="/static/dock.css"></head><body class="list">
<a href="/" class="back">← dock</a><h1>System design</h1>{''.join(rows)}
<script>
document.querySelectorAll('[data-topic]').forEach(function (b) {{
  b.addEventListener('change', function () {{
    fetch('/api/sysdesign/toggle?id=' + encodeURIComponent(b.dataset.topic), {{method: 'POST'}});
  }});
}});
</script></body></html>"""


MANIFEST = """{"name":"Desk dock","short_name":"Dock","start_url":"/?kiosk=1","display":"fullscreen",
"orientation":"landscape","background_color":"#0b0d10","theme_color":"#0b0d10","icons":[]}"""
