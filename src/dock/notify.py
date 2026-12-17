"""Pushes "start working on X" to every subscribed device through the dock's own ntfy server."""
from __future__ import annotations

import logging

from .config import Config
from .http import fetch

log = logging.getLogger("dock")


def push(cfg: Config, title: str, message: str, click: str = "") -> bool:
    if not cfg.ntfy_url:
        return False
    headers = {"Title": title, "Tags": "desktop_computer", "Priority": "high"}
    if click:
        headers["Click"] = click
        headers["Actions"] = f"view, Open, {click}, clear=true"
    try:
        fetch(f"{cfg.ntfy_url}/{cfg.ntfy_topic}", method="POST", headers=headers,
              body=message.encode(), timeout=5)
        return True
    except Exception as e:
        log.warning("ntfy push failed: %s", e)
        return False
