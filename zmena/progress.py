"""Progress check: a recap of the last N weeks compared with the N weeks before, for the story view.

Every number here also appears elsewhere in the app (shape, load, records, skills, adherence); this module
only lines them up for one period so the recap never shows a figure the rest of Zmena would disagree with.
"""

import time
from collections import defaultdict
from datetime import date, datetime, timedelta

from . import settings as user_settings
from . import trends
from .athlete import AXES, FOCUS_NAMES, LABELS, _ctx, archetype, overall, shape
from .coach import adherence, period_records
from .fitutil import local_date
from .goals import skills

PERIODS = (4, 12, 26, 52)


def _end(d):
    return int(datetime.combine(d, datetime.max.time()).timestamp())


def _group(sport, sub):
    if sub == "breathing":
        return "breathing"
    if sport == "running":
        return "running"
    if sub == "strength_training":
        return "strength"
    if sport == "cycling":
        return "cycling"
    return "other"


def _stats(rows):
    train = [r for r in rows if r["group"] != "breathing"]
    hours = defaultdict(float)
    for r in train:
        hours[r["group"]] += (r["dur"] or 0) / 3600
    return {
        "sessions": len(train),
        "breathwork": len(rows) - len(train),
        "days": len({r["day"] for r in train}),
        "hours": round(sum(hours.values()), 1),
        "run_km": round(sum((r["dist"] or 0) for r in train if r["group"] == "running") / 1000, 1),
        "lifted_kg": round(sum((r["vol"] or 0) for r in train if r["group"] == "strength")),
        "hours_by_group": {k: round(v, 1) for k, v in sorted(hours.items(), key=lambda kv: -kv[1])},
    }


def _week_streak(days_by_week, this_monday):
    """Consecutive weeks with 3+ training days, counting back from last complete week (this week still counts
    if it already has 3)."""
    streak, wk = 0, this_monday
    if days_by_week.get(wk, 0) < 3:
        wk -= timedelta(weeks=1)
    while days_by_week.get(wk, 0) >= 3:
        streak += 1
        wk -= timedelta(weeks=1)
    return streak


def _fitness(load, ctl, start, today, fit_then, fit_now):
    """Daily fitness over the period. `since` is the first day it covers: later than `start` when the
    history begins inside the period, and then `from` is None (there was nothing to compare against)."""
    days = [d for d in load.get("dates", []) if start.isoformat() <= d <= today.isoformat()]
    return {"from": fit_then, "to": fit_now, "since": days[0] if days else None, "series": [ctl[d] for d in days]}


def progress_check(conn, weeks=4):
    weeks = weeks if weeks in PERIODS else 4
    ctx, now, today = _ctx(conn), int(time.time()), date.today()
    start = today - timedelta(weeks=weeks)
    t0, prev_t0 = _end(start), _end(start - timedelta(weeks=weeks))
    rows = [dict(r) for r in conn.execute(
        "SELECT a.start_time_t t, a.sport, a.sub_sport, COALESCE(a.moving_s, a.elapsed_s) dur, a.distance_m dist, "
        "m.volume_kg vol FROM activities a LEFT JOIN activity_metrics m ON m.activity_id=a.id ORDER BY a.start_time_t")]
    for r in rows:
        r["day"], r["group"] = local_date(r["t"]), _group(r["sport"], r["sub_sport"] or "")
    cur = [r for r in rows if t0 < r["t"] <= now]
    prev = [r for r in rows if prev_t0 < r["t"] <= t0]
    if not cur:
        return {"weeks": weeks, "empty": True,
                "message": f"No training in the last {weeks} weeks yet. Sync your watch, then come back for your progress check."}

    s_now, s_prev = _stats(cur), _stats(prev)
    # every day of the period, for the calendar that fills in on screen
    trained = defaultdict(float)
    for r in cur:
        if r["group"] != "breathing":
            trained[r["day"]] += (r["dur"] or 0) / 60
    cal = [{"date": (start + timedelta(days=i + 1)).isoformat(),
            "min": round(trained.get((start + timedelta(days=i + 1)).isoformat(), 0))} for i in range(weeks * 7)]

    by_week = defaultdict(set)
    for r in rows:
        if r["group"] != "breathing":
            d = date.fromisoformat(r["day"])
            by_week[d - timedelta(days=d.weekday())].add(r["day"])
    days_by_week = {k: len(v) for k, v in by_week.items()}
    week_hours = defaultdict(float)
    for r in cur:
        if r["group"] != "breathing":
            d = date.fromisoformat(r["day"])
            week_hours[d - timedelta(days=d.weekday())] += (r["dur"] or 0) / 3600
    best_week = max(week_hours.items(), key=lambda kv: kv[1]) if week_hours else None

    load = trends.daily_load(conn)
    ctl = dict(zip(load.get("dates", []), load.get("ctl", [])))
    fit_then, fit_now = ctl.get(start.isoformat()), ctl.get(today.isoformat())

    then, now_ = shape(conn, t0, ctx), shape(conn, now, ctx)
    mode = user_settings.load().get("focus", "hybrid")
    changes = sorted(({"axis": k, "label": LABELS[k], "from": then[k]["score"], "to": now_[k]["score"],
                       "change": now_[k]["score"] - then[k]["score"]}
                      for k in AXES if now_[k]["score"] is not None and then[k]["score"] is not None),
                     key=lambda c: -c["change"])

    sk0 = {s["id"]: s for s in skills(conn, "hybrid", ctx, t0)}
    unlocked = [{"name": s["name"], "level": s["level"], "icon": s.get("icon")} for s in skills(conn, "hybrid", ctx, now)
                if s["level"] > sk0[s["id"]]["level"]]
    adh = adherence(conn, min(weeks * 7, 120))

    return {
        "weeks": weeks, "empty": False, "start": start.isoformat(), "end": today.isoformat(),
        "now": s_now, "prev": s_prev, "calendar": cal,
        "best_week": best_week and {"week": best_week[0].isoformat(), "hours": round(best_week[1], 1)},
        "streak_weeks": _week_streak(days_by_week, today - timedelta(days=today.weekday())),
        "fitness": _fitness(load, ctl, start, today, fit_then, fit_now),
        "shape": {"axes": AXES, "labels": LABELS,
                  "then": {k: then[k]["score"] for k in AXES}, "now": {k: now_[k]["score"] for k in AXES}},
        "overall_name": FOCUS_NAMES.get(mode, FOCUS_NAMES["hybrid"]),
        "overall": {"from": overall(then, mode), "to": overall(now_, mode)},
        "archetype": {"then": archetype(then), "now": archetype(now_)},
        "changes": changes, "records": period_records(conn, ctx, t0, now), "unlocked": unlocked,
        "adherence": {"pct": adh.get("pct"), "planned": adh.get("planned")},
    }
