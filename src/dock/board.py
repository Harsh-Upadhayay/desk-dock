"""The tiles on the dock, in screen order, and how often each refreshes."""
from __future__ import annotations

from functools import partial

from .collectors import jobhunt, local, prom, services
from .config import Config
from .store import Store
from .tiles import Board, Spec


def build(cfg: Config, store: Store) -> Board:
    L = cfg.links
    c = lambda f: partial(f, cfg)  # noqa: E731
    return Board([
        # Row 1: the things worked on. Tapping one starts a session and sends its link to every device.
        Spec("claude", "Claude limit", "focus", 120, c(services.claude), L.get("claude", "https://claude.ai")),
        Spec("japanese", "Japanese", "focus", 300, c(services.kiroku), cfg.kiroku_url, track="japanese"),
        Spec("leetcode", "LeetCode", "focus", 600, c(services.leetcode), "https://leetcode.com/problemset/",
             track="leetcode"),
        Spec("sysdesign", "System design", "focus", 60, partial(local.sysdesign, cfg, store),
             L.get("sysdesign", cfg.public_url + "/sysdesign"), track="sysdesign"),
        Spec("jobhunt", "Job hunt", "focus", 900, jobhunt.JobHunt(cfg, store), L.get("jobhunt", ""), track="jobhunt"),
        # Row 2: infrastructure.
        Spec("servers", "Homelab servers", "infra", 30, c(prom.servers), L.get("grafana", ""), track="homelab"),
        Spec("proxmox", "Proxmox cluster", "infra", 30, c(services.proxmox), L.get("proxmox", ""), track="homelab"),
        Spec("k8s", "k8s cluster", "infra", 30, c(prom.kubernetes), L.get("argocd", ""), track="homelab"),
        Spec("pipeline", "Content pipeline", "infra", 60, c(prom.pipeline), L.get("pipeline", ""), track="pipeline"),
        Spec("facecam", "Face cam", "infra", 30, c(local.facecam), L.get("facecam", "")),
        # Rows 3-4: the ten extras.
        Spec("storage", "Storage", "extra", 300, c(prom.storage), L.get("longhorn", "")),
        Spec("gpu", "GPU (worker-3)", "extra", 30, c(prom.gpu), L.get("grafana", "")),
        Spec("internet", "Internet", "extra", 60, local.Internet(cfg)),
        Spec("tailscale", "My devices", "extra", 120, c(services.tailscale),
             "https://login.tailscale.com/admin/machines"),
        Spec("github", "GitHub", "extra", 900, c(services.github), "https://github.com/pulls"),
        Spec("youtube", "YouTube channel", "extra", 1800, c(services.youtube)),
        Spec("weather", "Weather", "extra", 900, c(services.weather)),
        Spec("focus", "Focus today", "extra", 15, partial(local.focus, cfg, store)),
        Spec("clock", "Today", "extra", 20, local.Calendar(cfg), "https://calendar.google.com/calendar/r/day"),
    ])
