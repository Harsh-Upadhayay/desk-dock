"""Small HTTP helpers on top of urllib, so the image needs nothing beyond the stdlib."""
from __future__ import annotations

import json
import ssl
import urllib.parse
import urllib.request

USER_AGENT = "desk-dock/1"


def _ctx(verify: bool) -> ssl.SSLContext | None:
    if verify:
        return None
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def fetch(url: str, *, method: str = "GET", headers: dict | None = None, body: bytes | None = None,
          timeout: float = 10, verify: bool = True) -> bytes:
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("User-Agent", USER_AGENT)
    for k, v in (headers or {}).items():
        req.add_header(k, v)
    with urllib.request.urlopen(req, timeout=timeout, context=_ctx(verify)) as resp:
        return resp.read()


def get_json(url: str, **kw):
    return json.loads(fetch(url, **kw))


def post_json(url: str, payload, *, headers: dict | None = None, **kw):
    h = {"Content-Type": "application/json", **(headers or {})}
    return json.loads(fetch(url, method="POST", headers=h, body=json.dumps(payload).encode(), **kw))


def qs(url: str, **params) -> str:
    return url + "?" + urllib.parse.urlencode(params)
