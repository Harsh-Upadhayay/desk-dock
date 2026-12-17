"""Job hunt status from Gmail, read over IMAP with an app password (read-only use: messages are
fetched with BODY.PEEK so nothing is marked read). Each company keeps the furthest stage its mail
shows: applied -> assessment -> interview -> offer, or rejected.

Also counts today's S/A-ranked postings from the job-hunt app running in the cluster."""
from __future__ import annotations

import email
import email.header
import email.utils
import imaplib
import re
import time

from ..config import Config
from ..http import get_json
from ..store import Store
from ..tiles import OK, WARN, NotConfigured, Tile, ago

RANK = {"rejected": 0, "applied": 1, "assessment": 2, "interview": 3, "offer": 4}

# Most specific first. Matched against subject + the start of the body, lowercased.
RULES = [
    ("offer", r"\boffer letter\b|\bpleased to (?:offer|extend)\b|\bjob offer\b|内定"),
    ("rejected", r"\bunfortunately\b|\bnot (?:be )?moving forward\b|\bnot to proceed\b|\bother candidates\b"
                 r"|\bno longer (?:being )?considered\b|\bdecided not to\b|\bposition has been filled\b"
                 r"|\bregret to inform\b|\bdeclined\b|見送り|不採用"),
    ("interview", r"\binterview\b|\bschedule (?:a )?(?:call|time|chat)\b|\bnext steps?\b|\bphone screen\b"
                  r"|\bcalendly\.com\b|\bmeet the team\b|面接|面談"),
    ("assessment", r"\bcoding (?:test|challenge|assessment)\b|\bassessment\b|\btake[- ]home\b|\bhackerrank\b"
                   r"|\bcodility\b|\bcodesignal\b|\badmission challenge\b"),
    ("applied", r"\bthank(?:s| you) for (?:your )?appl|\bapplication (?:received|submitted|confirmation)\b"
                r"|\bwe(?:'ve| have) received your application\b|\byour application (?:to|for)\b|応募"),
]

# Job boards and newsletters: their mail mentions "interview" and "apply" all the time.
NOISE = re.compile(r"jobalerts|jobs-noreply|linkedin\.com|michaelpage|naukri|indeed\.com|glassdoor|educative"
                   r"|hellointerview|interviewcake|leetcode|crossinghurdles|temu|medium\.com|substack|lounge\.ai"
                   r"|careergrowthcatalyst", re.I)

ATS = re.compile(r"greenhouse|lever\.co|workday|myworkday|ashbyhq|smartrecruiters|icims|hire\.|"
                 r"jobvite|recruitee|workable|bamboohr|hrmos|herp|talentio|no-?reply|notifications?", re.I)

SUBJECT_COMPANY = [
    re.compile(r"(?:applying|application|applied) (?:to|for|at|with) (?:the )?(?:[^,:|]+? (?:role|position) at )?"
               r"([A-Z][\w&.\- ]{1,40}?)(?:[!.,:|]|\s[-–]|\s(?:for|as)\s|$)"),
    re.compile(r"^([A-Z][\w&.\- ]{1,30}?)\s*(?:[-–|:]|’s|'s)\s"),
]

SEARCH = ("newer_than:{days}d -category:promotions -category:social "
          "(application OR applying OR applied OR interview OR assessment OR offer OR unfortunately "
          "OR \"next steps\" OR \"coding test\" OR 面接 OR 応募)")


def classify(text: str) -> str | None:
    t = text.lower()
    for stage, rx in RULES:
        if re.search(rx, t):
            return stage
    return None


def company_of(sender_name: str, sender_addr: str, subject: str) -> str:
    for rx in SUBJECT_COMPANY:
        m = rx.search(subject)
        if m:
            name = m.group(1).strip(" -–")
            if name.lower() not in {"your", "the", "our", "re", "fwd", "next steps", "thank you"}:
                return name
    domain = sender_addr.split("@")[-1].lower()
    name = re.sub(r"\b(?:recruiting|recruitment|talent(?: acquisition)?|careers?|hiring|team|hr|jobs?|"
                  r"admission challenge|via \w+|at)\b", "", sender_name, flags=re.I).strip(" -–|,")
    if name and not ATS.search(sender_addr):
        return name
    if name:
        return name
    parts = [p for p in domain.split(".") if p not in {"co", "ne", "or", "com", "jp", "io", "net", "org", "ai", "dev"}]
    return (parts[-1] if parts else domain).capitalize()


def _decode(v: str | None) -> str:
    if not v:
        return ""
    return "".join(p.decode(c or "utf-8", "replace") if isinstance(p, bytes) else p
                   for p, c in email.header.decode_header(v))


def _body(msg: email.message.Message) -> str:
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_type() in ("text/plain", "text/html"):
            raw = part.get_payload(decode=True) or b""
            text = raw.decode(part.get_content_charset() or "utf-8", "replace")
            if part.get_content_type() == "text/html":
                text = re.sub(r"<[^>]+>", " ", text)
            return re.sub(r"\s+", " ", text)[:1500]
    return ""


class JobHunt:
    def __init__(self, cfg: Config, store: Store):
        self.cfg, self.store = cfg, store
        self.scanned_once = False

    def scan(self) -> None:
        days = 3 if self.scanned_once else 120
        box = imaplib.IMAP4_SSL("imap.gmail.com", timeout=30)
        try:
            box.login(self.cfg.gmail_user, self.cfg.gmail_app_password)
            box.select('"[Gmail]/All Mail"', readonly=True)
            typ, data = box.uid("SEARCH", "X-GM-RAW", f'"{SEARCH.format(days=days)}"'.encode())
            uids = data[0].split() if typ == "OK" and data and data[0] else []
            for chunk in (uids[i:i + 50] for i in range(0, len(uids), 50)):
                typ, rows = box.uid("FETCH", b",".join(chunk), "(BODY.PEEK[HEADER] BODY.PEEK[TEXT]<0.6000>)")
                self._ingest(rows)
        finally:
            try:
                box.logout()
            except Exception:
                pass
        self.scanned_once = True

    def _ingest(self, rows) -> None:
        parts = [r for r in rows if isinstance(r, tuple)]
        for head, text in zip(parts[0::2], parts[1::2]):
            msg = email.message_from_bytes(head[1] + b"\r\n" + text[1])
            name, addr = email.utils.parseaddr(_decode(msg.get("From")))
            if addr.lower() == self.cfg.gmail_user.lower() or NOISE.search(addr + " " + name):
                continue
            subject = _decode(msg.get("Subject"))
            stage = classify(subject + " " + _body(msg))
            if not stage:
                continue
            try:
                when = email.utils.parsedate_to_datetime(msg.get("Date")).timestamp()
            except (TypeError, ValueError):
                when = time.time()
            self.store.upsert_job(company_of(name, addr, subject), stage, subject[:90], when, RANK)

    def __call__(self) -> Tile:
        if not (self.cfg.gmail_user and self.cfg.gmail_app_password):
            raise NotConfigured("Gmail app password")
        self.scan()
        jobs = self.store.jobs()
        live = [j for j in jobs if j["stage"] != "rejected"]
        count = {s: sum(1 for j in jobs if j["stage"] == s) for s in RANK}
        detail = [f"{count['applied']} applied · {count['assessment']} tests · {count['interview']} intv"
                  + (f" · {count['offer']} offer" if count["offer"] else "") + f" · {count['rejected']} closed"]
        hot = sorted((j for j in live if j["stage"] in ("interview", "assessment", "offer")),
                     key=lambda j: (-RANK[j["stage"]], -j["last_mail"]))
        for j in hot[:2]:
            detail.append(f"{j['company'][:22]}: {j['stage']} · {ago(time.time() - j['last_mail'])}")
        ranked = self._ranked_today()
        if ranked is not None:
            detail.append(f"{ranked} new S/A matches today")
        recent = max((j["last_mail"] for j in jobs), default=0)
        status = OK if hot else WARN if not recent or time.time() - recent > 7 * 86400 else OK
        value = f"{len(live)} active" if jobs else "no applications found"
        return Tile(status=status, value=value, detail=detail[:4], link=self.cfg.links.get("jobhunt", ""))

    def _ranked_today(self) -> int | None:
        if not self.cfg.jobhunt_api:
            return None
        try:
            d = get_json(self.cfg.jobhunt_api + "/api/jobs/today-ranked/?tiers=S,A", timeout=8)
        except Exception:
            return None
        if isinstance(d, dict):
            return int(d.get("count", len(d.get("results", []))))
        return len(d)

