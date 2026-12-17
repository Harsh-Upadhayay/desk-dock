"""All settings come from environment variables (deploy/config.env and the Secret).

A collector whose settings are missing shows its tile as "not set up" instead of failing.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from zoneinfo import ZoneInfo


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


@dataclass(frozen=True)
class Config:
    tz: ZoneInfo = field(default_factory=lambda: ZoneInfo(env("DOCK_TZ", "Asia/Tokyo")))
    data_dir: str = field(default_factory=lambda: env("DOCK_DATA_DIR", "/data"))
    port: int = field(default_factory=lambda: int(env("DOCK_PORT", "8080")))
    public_url: str = field(default_factory=lambda: env("DOCK_PUBLIC_URL", "https://dock.in.neovara.uk"))

    prometheus_url: str = field(default_factory=lambda: env("PROMETHEUS_URL"))
    alertmanager_url: str = field(default_factory=lambda: env("ALERTMANAGER_URL"))

    claude_token: str = field(default_factory=lambda: env("CLAUDE_CODE_OAUTH_TOKEN"))

    pve_url: str = field(default_factory=lambda: env("PVE_URL"))
    pve_token: str = field(default_factory=lambda: env("PVE_TOKEN"))  # user@realm!id=secret

    gmail_user: str = field(default_factory=lambda: env("GMAIL_USER"))
    gmail_app_password: str = field(default_factory=lambda: env("GMAIL_APP_PASSWORD"))
    jobhunt_api: str = field(default_factory=lambda: env("JOBHUNT_API"))
    jobhunt_url: str = field(default_factory=lambda: env("JOBHUNT_URL"))

    kiroku_api: str = field(default_factory=lambda: env("KIROKU_API"))
    kiroku_email: str = field(default_factory=lambda: env("KIROKU_EMAIL"))
    kiroku_url: str = field(default_factory=lambda: env("KIROKU_URL", "https://kiroku.neovara.uk"))

    leetcode_user: str = field(default_factory=lambda: env("LEETCODE_USER"))

    github_repos: tuple = field(default_factory=lambda: tuple(r for r in env("GITHUB_REPOS").split(",") if r))
    github_token: str = field(default_factory=lambda: env("GITHUB_TOKEN"))
    youtube_channel: str = field(default_factory=lambda: env("YOUTUBE_CHANNEL_ID"))
    facecam_rtsp: str = field(default_factory=lambda: env("FACECAM_RTSP"))
    tailscale_api_key: str = field(default_factory=lambda: env("TAILSCALE_API_KEY"))
    tailscale_tailnet: str = field(default_factory=lambda: env("TAILSCALE_TAILNET", "-"))
    calendar_ics_url: str = field(default_factory=lambda: env("CALENDAR_ICS_URL"))
    weather_lat: str = field(default_factory=lambda: env("WEATHER_LAT", "35.6762"))
    weather_lon: str = field(default_factory=lambda: env("WEATHER_LON", "139.6503"))
    weather_place: str = field(default_factory=lambda: env("WEATHER_PLACE", "Tokyo"))

    ntfy_url: str = field(default_factory=lambda: env("NTFY_URL"))          # in-cluster, for publishing
    ntfy_topic: str = field(default_factory=lambda: env("NTFY_TOPIC", "desk"))

    links: dict = field(default_factory=lambda: {
        k[len("LINK_"):].lower(): v for k, v in os.environ.items() if k.startswith("LINK_") and v
    })
