"""Recovery practices: sauna, cold, mobility, soft-tissue work and breathwork.

What you log by hand lives in data/recovery_log.json (the watch can't record a sauna). Sessions the watch
does record (yoga, breathwork, mobility) count automatically. Each practice carries an evidence grade from
library.json, under the same honesty rules as the Library: a grade below strong says what is uncertain.

The log is keyed by date, so a database rebuild keeps it.
"""

import re
import threading
import uuid
from datetime import date, timedelta

from . import DATA_DIR
from . import settings as S

LOG_PATH = DATA_DIR / "recovery_log.json"
LOCK = threading.Lock()
KINDS = ("sauna", "cold", "mobility", "soft_tissue", "breathwork")
WATCH_KIND = {"yoga": "mobility", "pilates": "mobility", "flexibility_training": "mobility", "breathing": "breathwork"}
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MAX_ENTRIES = 5000


def _entries():
    data = S.read_json(LOG_PATH)
    return [e for e in data.get("entries", []) if isinstance(e, dict) and e.get("kind") in KINDS]


def log_entries(since: str | None = None):
    out = _entries()
    return sorted([e for e in out if not since or e["date"] >= since], key=lambda e: (e["date"], e.get("created", "")), reverse=True)


def add(kind: str, minutes, day: str | None = None, today: date | None = None) -> dict:
    """Validate and store one practice. Raises ValueError with a readable message."""
    today = today or date.today()
    if kind not in KINDS:
        raise ValueError(f"unknown practice '{kind}'")
    if isinstance(minutes, bool):
        raise ValueError("minutes must be a number")
    try:
        minutes = float(minutes)
    except (TypeError, ValueError):
        raise ValueError("minutes must be a number")
    if not 1 <= minutes <= 240:
        raise ValueError("minutes must be between 1 and 240")
    day = day or today.isoformat()
    if not isinstance(day, str) or not ISO.match(day):
        raise ValueError("date must be YYYY-MM-DD")
    d = date.fromisoformat(day)
    if d > today:
        raise ValueError("that date is in the future")
    if d < today - timedelta(days=365):
        raise ValueError("only the last 12 months can be logged")
    entry = {"id": uuid.uuid4().hex[:12], "date": day, "kind": kind, "minutes": round(minutes, 1),
             "created": f"{today.isoformat()}"}
    with LOCK:
        data = S.read_json(LOG_PATH)
        entries = [e for e in data.get("entries", []) if isinstance(e, dict)]
        if len(entries) >= MAX_ENTRIES:
            raise ValueError("the log is full")
        entries.append(entry)
        S.write_json(LOG_PATH, {"entries": entries})
    return entry


def remove(entry_id: str) -> bool:
    with LOCK:
        data = S.read_json(LOG_PATH)
        entries = [e for e in data.get("entries", []) if isinstance(e, dict)]
        keep = [e for e in entries if e.get("id") != entry_id]
        if len(keep) == len(entries):
            return False
        S.write_json(LOG_PATH, {"entries": keep})
    return True


def watch_sessions(conn, since: str):
    """Recovery sessions the watch recorded: [(date, kind, minutes, activity id)]."""
    from .fitutil import local_date
    rows = conn.execute("SELECT id, start_time_t, sub_sport, COALESCE(moving_s, elapsed_s) s FROM activities "
                        "WHERE sub_sport IN (%s)" % ",".join("?" * len(WATCH_KIND)), tuple(WATCH_KIND)).fetchall()
    out = []
    for r in rows:
        d = local_date(r["start_time_t"])
        if d >= since:
            out.append((d, WATCH_KIND[r["sub_sport"]], round((r["s"] or 0) / 60, 1), r["id"]))
    return out


def summary(conn, today: date | None = None, weeks: int = 8) -> dict:
    """Minutes per practice per week (Monday-first), last 7 and 28 days, from the log and the watch."""
    today = today or date.today()
    mon = today - timedelta(days=today.weekday())
    first = mon - timedelta(weeks=weeks - 1)
    since = first.isoformat()
    rows = [(e["date"], e["kind"], e["minutes"], "you") for e in log_entries(since)]
    rows += [(d, k, m, "watch") for d, k, m, _ in watch_sessions(conn, since)]
    wk = [(first + timedelta(weeks=i)).isoformat() for i in range(weeks)]
    per = {k: [0.0] * weeks for k in KINDS}
    last7 = {k: 0.0 for k in KINDS}
    last28 = {k: 0.0 for k in KINDS}
    days28 = set()
    for d, k, m, _ in rows:
        dd = date.fromisoformat(d)
        i = (dd - first).days // 7
        if 0 <= i < weeks:
            per[k][i] += m
        if (today - dd).days < 7:
            last7[k] += m
        if (today - dd).days < 28:
            last28[k] += m
            days28.add(d)
    r1 = lambda x: round(x, 1)
    return {"weeks": wk, "minutes": {k: [r1(v) for v in vs] for k, vs in per.items()},
            "last7": {k: r1(v) for k, v in last7.items()}, "last28": {k: r1(v) for k, v in last28.items()},
            "days28": len(days28), "watch_kinds": sorted({k for _, k, _, src in rows if src == "watch"})}


def advice(conn, today: date | None = None) -> list[dict]:
    """Timing rules that matter, only when they apply to you. Each carries its grade and sources."""
    today = today or date.today()
    since = (today - timedelta(days=28)).isoformat()
    used = {e["kind"] for e in log_entries(since)}
    out = []
    if "cold" in used:
        out.append({"kind": "cold", "grade": "moderate", "sources": ["roberts2015"],
                    "text": "You use cold water. If you're building muscle, keep it away from lifting days: in a 12-week trial, "
                            "cold water after every session meant smaller gains in muscle and strength."})
    if "sauna" in used:
        out.append({"kind": "sauna", "grade": "limited", "sources": ["scoon2007"],
                    "text": "Sauna after an easy session or on a rest day, and drink to make up the sweat. Before a key "
                            "session it adds heat strain without a known benefit."})
    if "mobility" not in used and not any(k == "mobility" for _, k, _, _ in watch_sessions(conn, since)):
        out.append({"kind": "mobility", "grade": "moderate", "sources": ["behm2016"],
                    "text": "No mobility work in 4 weeks. 10 minutes on a rest day keeps range of motion; just don't "
                            "expect it to cure soreness."})
    return out
