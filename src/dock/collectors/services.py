"""Tiles that read one outside service each: Claude, Proxmox, LeetCode, kiroku, GitHub, YouTube,
Tailscale and the weather. Each needs at most a read-only credential."""
from __future__ import annotations

import json
import time
import xml.etree.ElementTree as ET
from datetime import datetime

from ..config import Config
from ..http import fetch, get_json, post_json, qs
from ..tiles import BAD, IDLE, OK, WARN, NotConfigured, Tile, ago, pct, until


# --- Claude ---------------------------------------------------------------------------------
# Not a public API: it is what Claude Code's /usage reads with the same subscription token.
# If Anthropic changes it, the tile goes grey and the rest of the dock carries on.
CLAUDE_USAGE = "https://api.anthropic.com/api/oauth/usage"


def claude(cfg: Config) -> Tile:
    if not cfg.claude_token:
        raise NotConfigured("Claude token secret")
    u = get_json(CLAUDE_USAGE, headers={"Authorization": f"Bearer {cfg.claude_token}",
                                        "anthropic-beta": "oauth-2025-04-20"})
    now = datetime.now(cfg.tz)
    detail, worst = [], 0.0
    for key, label in (("five_hour", "5h"), ("seven_day", "week"), ("seven_day_opus", "Opus wk"),
                       ("seven_day_sonnet", "Sonnet wk")):
        part = u.get(key)
        if not part or part.get("utilization") is None:
            continue
        used = float(part["utilization"]) / 100
        worst = max(worst, used) if key in ("five_hour", "seven_day") else worst
        reset = ""
        if part.get("resets_at"):
            r = datetime.fromisoformat(part["resets_at"].replace("Z", "+00:00"))
            reset = f" · resets {until((r - now).total_seconds())}"
        detail.append(f"{label}: {pct(1 - used)} left{reset}")
    five = float((u.get("five_hour") or {}).get("utilization") or 0) / 100
    status = BAD if worst >= .95 else WARN if worst >= .75 else OK
    return Tile(status=status, value=f"{pct(1 - five)} left", detail=detail, progress=five)


# --- Proxmox --------------------------------------------------------------------------------
def proxmox(cfg: Config) -> Tile:
    if not cfg.pve_token:
        return _proxmox_reachability(cfg)
    h = {"Authorization": f"PVEAPIToken={cfg.pve_token}"}

    def api(path: str):  # the hosts use Proxmox's self-signed certificate
        return get_json(cfg.pve_url + "/api2/json" + path, headers=h, verify=False)["data"]

    status = api("/cluster/status")
    cluster = next((s for s in status if s["type"] == "cluster"), {})
    nodes = [s for s in status if s["type"] == "node"]
    res = api("/cluster/resources")
    vms = [r for r in res if r["type"] in ("qemu", "lxc") and not r.get("template")]
    running = [v for v in vms if v.get("status") == "running"]
    lines = []
    for n in sorted((r for r in res if r["type"] == "node"), key=lambda r: r["node"]):
        if n.get("status") != "online":
            lines.append(f"{n['node']}: OFFLINE")
            continue
        mem = n.get("mem", 0) / (n.get("maxmem") or 1)
        lines.append(f"{n['node'].replace('pve-', '')}  {pct(n.get('cpu', 0))} cpu · {pct(mem)} mem")
    full = [s for s in res if s["type"] == "storage" and s.get("maxdisk") and s.get("disk", 0) / s["maxdisk"] > .85]
    if full:
        lines.append("storage >85%: " + ", ".join(sorted({f"{s['storage']}@{s['node']}" for s in full}))[:60])
    online = sum(1 for n in nodes if n.get("online"))
    quorate = bool(cluster.get("quorate", 1))
    st = BAD if not quorate or online < len(nodes) else WARN if full else OK
    value = f"{online}/{len(nodes)} up · {len(running)} VMs"
    if not quorate:
        value = "NO QUORUM"
    return Tile(status=st, value=value, detail=lines)


def _proxmox_reachability(cfg: Config) -> Tile:
    """Without an API token: is each host's web UI answering, and are its k3s VMs up?"""
    import socket
    if not cfg.pve_hosts:
        raise NotConfigured("PVE_HOSTS")
    lines, down = [], []
    for name, ip in cfg.pve_hosts:
        t = time.perf_counter()
        try:
            socket.create_connection((ip, 8006), timeout=2).close()
            lines.append(f"{name.replace('pve-', '')}  up · {(time.perf_counter() - t) * 1000:.0f} ms")
        except OSError:
            down.append(name)
            lines.append(f"{name.replace('pve-', '')}  NOT ANSWERING")
    lines.append("add a PVEAuditor token for VMs and quorum")
    n = len(cfg.pve_hosts)
    return Tile(status=BAD if down else OK, value=f"{n - len(down)}/{n} hosts up", detail=lines)


# --- LeetCode -------------------------------------------------------------------------------
LC_QUERY = """
query($u: String!, $y: Int) {
  matchedUser(username: $u) {
    submitStatsGlobal { acSubmissionNum { difficulty count } }
    userCalendar(year: $y) { streak totalActiveDays submissionCalendar }
  }
  allQuestionsCount { difficulty count }
  recentAcSubmissionList(username: $u, limit: 15) { title timestamp }
  activeDailyCodingChallengeQuestion { link question { title difficulty } }
}"""


def leetcode(cfg: Config) -> Tile:
    if not cfg.leetcode_user:
        raise NotConfigured("LEETCODE_USER")
    now = datetime.now(cfg.tz)
    d = post_json("https://leetcode.com/graphql",
                  {"query": LC_QUERY, "variables": {"u": cfg.leetcode_user, "y": now.year}},
                  headers={"Referer": "https://leetcode.com"})["data"]
    user = d.get("matchedUser")
    if not user:
        raise RuntimeError(f"no LeetCode user {cfg.leetcode_user!r}")
    solved = {x["difficulty"]: x["count"] for x in user["submitStatsGlobal"]["acSubmissionNum"]}
    cal = user.get("userCalendar") or {}
    days = {int(k): v for k, v in json.loads(cal.get("submissionCalendar") or "{}").items()}
    week = sum(v for k, v in days.items() if k >= time.time() - 7 * 86400)  # keys are UTC midnights
    recent = d.get("recentAcSubmissionList") or []
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    today = sum(1 for r in recent if int(r["timestamp"]) >= midnight)
    daily = d.get("activeDailyCodingChallengeQuestion") or {}
    detail = [f"E {solved.get('Easy', 0)} · M {solved.get('Medium', 0)} · H {solved.get('Hard', 0)}",
              f"{today} today · {week} this week · streak {cal.get('streak', 0)}"]
    if recent:
        detail.append(f"last: {recent[0]['title']} ({ago(time.time() - int(recent[0]['timestamp']))})")
    if daily.get("question"):
        detail.append(f"daily: {daily['question']['title']} ({daily['question']['difficulty']})")
    link = "https://leetcode.com" + daily["link"] if daily.get("link") else "https://leetcode.com/problemset/"
    return Tile(status=OK if today else WARN, value=f"{solved.get('All', 0)} solved",
                detail=detail, link=link)


# --- kiroku (Japanese) ----------------------------------------------------------------------
def kiroku(cfg: Config) -> Tile:
    if not (cfg.kiroku_api and cfg.kiroku_email):
        raise NotConfigured("KIROKU_EMAIL")
    state = post_json(cfg.kiroku_api + "/api/sync/pull", {"email": cfg.kiroku_email}).get("data")
    if not state:
        return Tile(status=IDLE, value="no synced data", detail=["sign in to sync in kiroku settings"])
    now = datetime.now(cfg.tz)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp() * 1000
    nowms = time.time() * 1000

    def ts(rec: dict) -> float:
        for k in ("reviewedAt", "review", "time", "id"):
            v = rec.get(k)
            if isinstance(v, (int, float)) and v > 1e12:
                return float(v)
            if isinstance(v, str) and v.isdigit() and len(v) >= 13:
                return float(v[:13])
        return 0.0

    def due(card: dict) -> bool:
        v = card.get("due")
        if isinstance(v, str):
            try:
                v = datetime.fromisoformat(v.replace("Z", "+00:00")).timestamp() * 1000
            except ValueError:
                return False
        return isinstance(v, (int, float)) and 1e12 < v <= nowms

    reviews_today = sum(1 for r in state.get("anki_revlogs_list") or [] if ts(r) >= midnight)
    anki_due = sum(1 for c in state.get("anki_cards_list") or [] if due(c))
    n5_due = sum(1 for c in state.get("n5_srs_cards") or [] if due(c))
    kana_due = sum(1 for c in state.get("srs_cards_list") or [] if 1e12 < (c.get("nextReview") or 0) <= nowms)
    n5 = state.get("n5_course_progress") or {}
    streak = state.get("streak_info") or {}
    n5_streak = (n5.get("streak") or {}).get("current", 0)
    detail = []
    if n5:
        detail.append(f"N5 day {n5.get('unlockedDay', 0)} · {len(n5.get('completedDays') or [])} days done")
        detail.append(f"{len(n5.get('learnedVocabIds') or [])} words · "
                      f"{len(n5.get('learnedKanjiIds') or [])} kanji · {len(n5.get('learnedGrammarIds') or [])} grammar")
    detail.append(f"due: anki {anki_due} · N5 {n5_due} · kana {kana_due}")
    detail.append(f"streak {int(max(streak.get('current', 0), n5_streak))} · best {int(streak.get('highest', 0))}")
    total_due = anki_due + n5_due + kana_due
    studied = reviews_today > 0 or (n5.get("streak") or {}).get("lastCompletedDate") == now.date().isoformat()
    return Tile(status=OK if studied else WARN, value=f"{total_due} due" if total_due else f"{reviews_today} reviewed",
                detail=detail, link=cfg.kiroku_url)


# --- GitHub ---------------------------------------------------------------------------------
def github(cfg: Config) -> Tile:
    if not cfg.github_repos:
        raise NotConfigured("GITHUB_REPOS")
    h = {"Accept": "application/vnd.github+json"}
    if cfg.github_token:
        h["Authorization"] = f"Bearer {cfg.github_token}"
    prs, red = [], []
    for repo in cfg.github_repos:
        for pr in get_json(f"https://api.github.com/repos/{repo}/pulls?state=open&per_page=20", headers=h):
            prs.append(f"{repo.split('/')[-1]}#{pr['number']}{' (draft)' if pr.get('draft') else ''}")
        runs = get_json(f"https://api.github.com/repos/{repo}/actions/runs?branch=main&per_page=1",
                        headers=h).get("workflow_runs") or []
        if runs and runs[0].get("conclusion") == "failure":
            red.append(repo.split("/")[-1])
    detail = []
    if prs:
        detail.append("open: " + ", ".join(prs[:5]))
    if red:
        detail.append("main is red: " + ", ".join(red))
    if not detail:
        detail.append("no open PRs, CI green")
    return Tile(status=BAD if red else WARN if prs else OK,
                value=f"{len(prs)} open PR{'s' * (len(prs) != 1)}", detail=detail,
                link="https://github.com/pulls")


# --- YouTube --------------------------------------------------------------------------------
def youtube(cfg: Config) -> Tile:
    if not cfg.youtube_channel:
        raise NotConfigured("YOUTUBE_CHANNEL_ID")
    ns = {"a": "http://www.w3.org/2005/Atom", "media": "http://search.yahoo.com/mrss/",
          "yt": "http://www.youtube.com/xml/schemas/2015"}
    root = ET.fromstring(fetch(qs("https://www.youtube.com/feeds/videos.xml", channel_id=cfg.youtube_channel)))
    entries = root.findall("a:entry", ns)
    link = f"https://studio.youtube.com/channel/{cfg.youtube_channel}"
    if not entries:
        return Tile(status=IDLE, value="no videos yet", link=link)
    views = []
    for e in entries:
        st = e.find("media:group/media:community/media:statistics", ns)
        views.append(int(st.get("views", 0)) if st is not None else 0)
    first = entries[0]
    published = datetime.fromisoformat(first.find("a:published", ns).text)
    week = time.time() - 7 * 86400
    this_week = sum(1 for e in entries if datetime.fromisoformat(e.find("a:published", ns).text).timestamp() > week)
    detail = [f"latest: {first.find('a:title', ns).text[:46]}",
              f"{views[0]:,} views · {ago(time.time() - published.timestamp())}",
              f"{this_week} uploads this week · {sum(views):,} views on last {len(views)}"]
    return Tile(status=OK, value=f"{views[0]:,} views", detail=detail, link=link)


# --- YouTube live --------------------------------------------------------------------------
def live(cfg: Config) -> Tile:
    """Is the channel streaming right now? Reads the public /live page; no key needed."""
    if not cfg.youtube_channel:
        raise NotConfigured("YOUTUBE_CHANNEL_ID")
    page = fetch(f"https://www.youtube.com/channel/{cfg.youtube_channel}/live",
                 headers={"Accept-Language": "en", "Cookie": "CONSENT=YES+1"}, timeout=15).decode("utf-8", "replace")
    on = '"isLiveNow":true' in page
    upcoming = '"isUpcoming":true' in page or "upcomingEventData" in page
    title = ""
    i = page.find('<meta name="title" content="')
    if i >= 0:
        title = page[i + 28:page.find('"', i + 28)][:48]
    viewers = ""
    j = page.find('"concurrentViewers":"')
    if on and j >= 0:
        viewers = page[j + 21:page.find('"', j + 21)]
    if on:
        return Tile(status=OK, value="LIVE now", detail=[title, f"{viewers} watching" if viewers else ""],
                    link=f"https://www.youtube.com/channel/{cfg.youtube_channel}/live")
    return Tile(status=IDLE, value="scheduled" if upcoming else "offline",
                detail=[title] if upcoming and title else ["press Broadcast on the PS5 to go live"],
                link=f"https://studio.youtube.com/channel/{cfg.youtube_channel}/livestreaming")


# --- Weather --------------------------------------------------------------------------------
WMO = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy", 45: "fog", 48: "fog", 51: "drizzle",
       53: "drizzle", 55: "drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 71: "light snow",
       73: "snow", 75: "heavy snow", 80: "showers", 81: "showers", 82: "heavy showers", 95: "thunderstorm"}


def weather(cfg: Config) -> Tile:
    d = get_json(qs("https://api.open-meteo.com/v1/forecast", latitude=cfg.weather_lat, longitude=cfg.weather_lon,
                    current="temperature_2m,weather_code,apparent_temperature",
                    daily="temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
                    timezone=str(cfg.tz), forecast_days=2))
    cur, day = d["current"], d["daily"]
    detail = [f"{WMO.get(cur['weather_code'], '?')} · feels {cur['apparent_temperature']:.0f}°",
              f"today {day['temperature_2m_min'][0]:.0f}–{day['temperature_2m_max'][0]:.0f}° · "
              f"rain {day['precipitation_probability_max'][0]}%",
              f"tomorrow {day['temperature_2m_min'][1]:.0f}–{day['temperature_2m_max'][1]:.0f}° · "
              f"{WMO.get(day['weather_code'][1], '?')}"]
    return Tile(status=OK, value=f"{cur['temperature_2m']:.0f}° {cfg.weather_place}", detail=detail,
                link=f"https://weather.com/weather/today/l/{cfg.weather_lat},{cfg.weather_lon}")
