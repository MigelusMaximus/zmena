"""Goals (targets you set) and skills (levelled benchmarks unlocked from your data).

Goals measure progress from where you were when you set them to the target, and, if a deadline is
set, whether you are on pace. Skills are all-time achievements, so they never go down: they are the
"skill tree" of a complete athlete across running, strength, engine, consistency and recovery.
"""

import time
import uuid
from datetime import date, datetime, timedelta

from . import science as sci
from . import settings as user_settings
from .athlete import LIFTS, _ctx, lift_e1rm

DAY = 86400
RACES = {"run_5k": (5000, "5 km"), "run_10k": (10000, "10 km"), "run_half": (21097.5, "Half marathon"),
         "run_marathon": (42195, "Marathon")}

# metric id -> label, unit, area, lower_is_better (None = direction set by the goal itself)
METRICS = {
    **{k: {"label": f"{v[1]} time", "unit": "time", "area": "running", "lower": True} for k, v in RACES.items()},
    **{f"lift_{k}": {"label": f"{v[0]} (est. 1RM)", "unit": "kg", "area": "strength", "lower": False} for k, v in LIFTS.items()},
    "vo2max": {"label": "VO₂max", "unit": "vo2", "area": "engine", "lower": False},
    "train_days": {"label": "Training days per week", "unit": "days", "area": "consistency", "lower": False},
    "weekly_hours": {"label": "Training hours per week", "unit": "h", "area": "volume", "lower": False},
    "body_weight": {"label": "Body weight", "unit": "kg", "area": "body", "lower": None},
}


# ---------------------------------------------------------------- current values


def _since(days):
    return time.time() - days * DAY


def race_time(conn, dist, days=120):
    """Best real effort at the distance in the window; else the time your VDOT predicts."""
    r = conn.execute("SELECT MIN(b.time_s) FROM best_efforts b JOIN activities a ON a.id=b.activity_id "
                     "WHERE abs(b.distance_m - ?) < 0.5 AND a.start_time_t >= ?", (dist, _since(days))).fetchone()[0]
    if r:
        return r, "best effort, last 4 months"
    rows = conn.execute("SELECT b.distance_m, b.time_s FROM best_efforts b JOIN activities a ON a.id=b.activity_id "
                        "WHERE b.distance_m >= 3000 AND a.start_time_t >= ?", (_since(days),)).fetchall()
    if rows:
        v = max(sci.vdot(d, t) for d, t in rows)
        return sci.race_time(v, dist), f"predicted from VDOT {v:.1f}"
    return None, "no runs of 3 km+ in the last 4 months"


def _training_days(conn, t0, t1):
    rows = conn.execute("SELECT start_time_t FROM activities WHERE start_time_t BETWEEN ? AND ? "
                        "AND COALESCE(sub_sport,'') != 'breathing'", (t0, t1)).fetchall()
    return {datetime.fromtimestamp(r[0]).date() for r in rows}


def current(conn, metric, ctx=None):
    ctx = ctx or _ctx(conn)
    now = time.time()
    if metric in RACES:
        return race_time(conn, RACES[metric][0])
    if metric.startswith("lift_"):
        v = lift_e1rm(conn, metric[5:], now - 180 * DAY, now, ctx["weight_kg"])
        return (round(v, 1), "best estimated 1RM, last 6 months") if v else (None, "no logged sets in the last 6 months")
    if metric == "vo2max":
        r = conn.execute("SELECT vo2max FROM activities WHERE vo2max IS NOT NULL ORDER BY start_time_t DESC LIMIT 1").fetchone()
        return (r[0], "latest from the watch") if r else (None, "no VO₂max yet")
    if metric == "train_days":
        return round(len(_training_days(conn, now - 28 * DAY, now)) / 4, 1), "average, last 4 weeks"
    if metric == "weekly_hours":
        s = conn.execute("SELECT SUM(COALESCE(moving_s, elapsed_s)) FROM activities WHERE start_time_t >= ? "
                         "AND COALESCE(sub_sport,'') != 'breathing'", (now - 28 * DAY,)).fetchone()[0] or 0
        return round(s / 3600 / 4, 1), "average, last 4 weeks"
    if metric == "body_weight":
        r = conn.execute("SELECT COALESCE(trend_weight_kg, weight_kg) FROM body WHERE COALESCE(trend_weight_kg, weight_kg) "
                         "IS NOT NULL ORDER BY date DESC LIMIT 1").fetchone()
        if r:
            return round(r[0], 1), "trend weight (nutrition import)"
        return (ctx["weight_kg"], "watch profile") if ctx["weight_kg"] else (None, "no weight yet")
    raise KeyError(metric)


# ---------------------------------------------------------------- goals


def _reached(metric, value, start, target):
    if value is None:
        return False
    lower = METRICS[metric]["lower"]
    if lower is None:
        lower = target < start
    return value <= target if lower else value >= target


def series(conn, metric, ctx, weeks=16):
    """(unix time, value) history of a metric over the last `weeks`, for trend fitting."""
    now = time.time()
    t0 = now - weeks * 7 * DAY
    if metric in RACES:  # rolling best of the previous 120 days, sampled weekly
        dist = RACES[metric][0]
        pts = []
        for w in range(weeks, -1, -1):
            t = now - w * 7 * DAY
            v = conn.execute("SELECT MIN(b.time_s) FROM best_efforts b JOIN activities a ON a.id=b.activity_id "
                             "WHERE abs(b.distance_m-?)<0.5 AND a.start_time_t BETWEEN ? AND ?", (dist, t - 120 * DAY, t)).fetchone()[0]
            if v:
                pts.append((t, v))
        return pts
    if metric.startswith("lift_"):
        rows = conn.execute("SELECT a.start_time_t, s.weight_kg, s.reps FROM sets s JOIN activities a ON a.id=s.activity_id "
                            "WHERE s.exercise=? AND s.set_type='active' AND s.reps BETWEEN 1 AND 12 AND s.weight_kg > 0 "
                            "AND a.start_time_t >= ?", (metric[5:], t0)).fetchall()
        by = {}
        for t, w, r in rows:
            by.setdefault(t, []).append(sci.e1rm(w, r))
        return sorted((t, max(v)) for t, v in by.items() if len(v) >= 2)
    if metric == "vo2max":
        return [tuple(r) for r in conn.execute("SELECT start_time_t, vo2max FROM activities WHERE vo2max IS NOT NULL "
                                               "AND start_time_t >= ? ORDER BY start_time_t", (t0,))]
    if metric in ("train_days", "weekly_hours"):
        pts = []
        for w in range(weeks - 1, -1, -1):
            t1 = now - w * 7 * DAY
            if metric == "train_days":
                v = len(_training_days(conn, t1 - 7 * DAY, t1))
            else:
                v = (conn.execute("SELECT SUM(COALESCE(moving_s, elapsed_s)) FROM activities WHERE start_time_t BETWEEN ? AND ? "
                                  "AND COALESCE(sub_sport,'') != 'breathing'", (t1 - 7 * DAY, t1)).fetchone()[0] or 0) / 3600
            pts.append((t1, v))
        return pts
    if metric == "body_weight":
        return [(datetime.fromisoformat(d).timestamp(), v) for d, v in conn.execute(
            "SELECT date, COALESCE(trend_weight_kg, weight_kg) FROM body WHERE date >= ? AND "
            "COALESCE(trend_weight_kg, weight_kg) IS NOT NULL ORDER BY date", (date.fromtimestamp(t0).isoformat(),))]
    return []


def forecast(conn, g, value, ctx):
    """When the goal is reached at the current rate (Theil-Sen trend over the last 16 weeks)."""
    pts = series(conn, g["metric"], ctx)
    if len(pts) < 4 or pts[-1][0] - pts[0][0] < 21 * DAY or value is None:
        return {"status": "not_enough_data", "text": "Not enough history yet to forecast."}
    slope, _ = sci.theil_sen([(t / DAY, v) for t, v in pts])  # units per day
    unit = METRICS[g["metric"]]["unit"]
    need = g["target"] - value
    per_week = slope * 7
    if slope == 0 or need / slope < 0:
        return {"status": "flat", "per_week": per_week,
                "text": "Your trend is flat or moving away from this goal right now."}
    days = need / slope
    if days > 730:
        return {"status": "slow", "per_week": per_week, "text": "At the current rate this takes more than two years."}
    eta = date.today() + timedelta(days=round(days))
    status = "eta"
    if g.get("deadline"):
        status = "ahead" if eta <= date.fromisoformat(g["deadline"]) else "late"
    return {"status": status, "eta": eta.isoformat(), "per_week": per_week, "unit": unit}


def goal_status(conn, g, ctx):
    value, source = current(conn, g["metric"], ctx)
    start, target = g["start"], g["target"]
    progress = None
    if value is not None and start is not None and target != start:
        progress = max(0.0, min(1.0, (value - start) / (target - start)))
    done = _reached(g["metric"], value, start, target)
    if done:
        progress = 1.0
    pace = None
    if g.get("deadline") and progress is not None and not done:
        t0 = date.fromisoformat(g["created"])
        t1 = date.fromisoformat(g["deadline"])
        span = max(1, (t1 - t0).days)
        expected = min(1.0, max(0.0, (date.today() - t0).days / span))
        days_left = (t1 - date.today()).days
        pace = {"expected": round(expected, 2), "days_left": days_left,
                "status": "overdue" if days_left < 0 else "on_track" if progress >= expected - 0.1 else "behind"}
    return {**g, **METRICS[g["metric"]], "current": value, "source": source,
            "progress": None if progress is None else round(progress, 3), "done": done, "pace": pace,
            "forecast": None if done else forecast(conn, g, value, ctx)}


def add_goal(conn, metric, target, deadline=None):
    if metric not in METRICS:
        raise ValueError(f"unknown metric {metric}")
    target = float(target)
    if target <= 0:
        raise ValueError("target must be positive")
    if deadline:
        if date.fromisoformat(deadline) <= date.today():
            raise ValueError("deadline must be in the future")
    start, _ = current(conn, metric)
    g = {"id": uuid.uuid4().hex[:10], "metric": metric, "target": target, "start": start,
         "created": date.today().isoformat(), "deadline": deadline or None}
    with user_settings.LOCK:
        s = user_settings.load()
        s["goals"] = [x for x in s.get("goals", []) if x["metric"] != metric] + [g]  # one goal per metric
        user_settings.save(s)
    return g


def remove_goal(goal_id):
    with user_settings.LOCK:
        s = user_settings.load()
        s["goals"] = [g for g in s.get("goals", []) if g["id"] != goal_id]
        user_settings.save(s)


# ---------------------------------------------------------------- skills

LEVEL_NAMES = ["Locked", "Level 1", "Level 2", "Level 3", "Level 4"]


def _all_time(conn, ctx, t=None):
    """Everything the skills need, using only activities up to time t (default: now)."""
    t = t or time.time()
    bw = ctx["weight_kg"]
    q = lambda sql, *a: conn.execute(sql, (*a, t)).fetchone()[0]
    best = lambda d: q("SELECT MIN(b.time_s) FROM best_efforts b JOIN activities a ON a.id=b.activity_id "
                       "WHERE abs(b.distance_m - ?) < 0.5 AND a.start_time_t <= ?", d)
    e1 = {k: lift_e1rm(conn, k, 0, t, bw) for k in LIFTS}
    ratio = {k: (v / bw if v and bw else None) for k, v in e1.items()}
    pull = q("SELECT MAX(s.reps) FROM sets s JOIN activities a ON a.id=s.activity_id WHERE s.exercise='pull_up' "
             "AND s.set_type='active' AND s.reps BETWEEN 1 AND 50 AND a.start_time_t <= ?")
    longest = q("SELECT MAX(distance_m) FROM activities WHERE sport='running' AND start_time_t <= ?")
    vo2 = q("SELECT MAX(vo2max) FROM activities WHERE start_time_t <= ?")
    sessions = q("SELECT COUNT(*) FROM activities WHERE COALESCE(sub_sport,'') != 'breathing' AND start_time_t <= ?")
    breath = q("SELECT COUNT(*) FROM activities WHERE sub_sport = 'breathing' AND start_time_t <= ?")
    # longest run of consecutive Mon-Sun weeks with >= 3 training days
    first = conn.execute("SELECT MIN(start_time_t) FROM activities").fetchone()[0]
    end = datetime.fromtimestamp(t).date()
    streak = best_streak = 0
    if first and first <= t:
        days = _training_days(conn, 0, t)
        d = datetime.fromtimestamp(first).date()
        monday = d - timedelta(days=d.weekday())
        while monday <= end:
            n = sum((monday + timedelta(days=i)) in days for i in range(7))
            streak = streak + 1 if n >= 3 else (streak if monday + timedelta(days=6) >= end else 0)
            best_streak = max(best_streak, streak)
            monday += timedelta(days=7)
    total = sum(v for v in e1.values() if v) if all(e1.values()) else None
    return {"5k": best(5000), "10k": best(10000), "longest_km": (longest or 0) / 1000, "vo2": vo2,
            "bench": ratio["bench_press"], "squat": ratio["squat"], "deadlift": ratio["deadlift"],
            "total": total, "pullups": pull, "sessions": sessions, "breath": breath, "streak": best_streak}

# id, area, name, what it means, data key, thresholds (level 1-4), unit, lower is better
SKILLS = [
    ("hybrid", "hybrid", "Hybrid athlete", "Fast and strong at once: a 5 km time and lifts relative to body weight, together.",
     None, None, "level", False),
    ("5k", "running", "5 km", "Fastest 5 km within any run.", "5k", [1800, 1500, 1320, 1200], "time", True),
    ("10k", "running", "10 km", "Fastest 10 km within any run.", "10k", [3600, 3000, 2700, 2400], "time", True),
    ("distance", "running", "Distance", "Longest single run.", "longest_km", [5, 10, 21.1, 42.2], "km", False),
    ("bench", "strength", "Bench press", "Estimated 1RM per body weight.", "bench", [0.75, 1.0, 1.25, 1.5], "x", False),
    ("squat", "strength", "Squat", "Estimated 1RM per body weight.", "squat", [1.0, 1.25, 1.5, 2.0], "x", False),
    ("deadlift", "strength", "Deadlift", "Estimated 1RM per body weight.", "deadlift", [1.25, 1.5, 2.0, 2.5], "x", False),
    ("total", "strength", "Big three total", "Bench + squat + deadlift, estimated 1RMs. Level 3 is the 1000-lb club.",
     "total", [250, 350, 453.6, 550], "kg", False),
    ("pullups", "strength", "Pull-ups", "Most reps in one set.", "pullups", [5, 10, 15, 20], "reps", False),
    ("vo2", "engine", "VO₂max", "Highest VO₂max the watch has measured.", "vo2", [45, 50, 55, 60], "vo2", False),
    ("streak", "consistency", "Consistency streak", "Longest run of weeks with 3+ training days.", "streak", [4, 8, 12, 26], "weeks", False),
    ("sessions", "consistency", "Sessions", "Training sessions logged (breathwork not counted).", "sessions", [50, 100, 250, 500], "count", False),
    ("breath", "recovery", "Breathwork", "Breathwork sessions logged.", "breath", [10, 50, 100, 250], "count", False),
]
# hybrid levels: (5 km under, bench x, squat x, deadlift x)
HYBRID_LEVELS = [(1800, 0.75, 1.0, 1.25), (1500, 1.0, 1.25, 1.5), (1320, 1.25, 1.5, 2.0), (1200, 1.5, 2.0, 2.5)]
AREA_ORDER = {
    "hybrid": ["hybrid", "strength", "running", "engine", "consistency", "recovery"],
    "running": ["running", "engine", "consistency", "hybrid", "strength", "recovery"],
    "strength": ["strength", "consistency", "hybrid", "engine", "running", "recovery"],
}


def _level(v, th, lower):
    if v is None:
        return 0
    return sum((v <= t) if lower else (v >= t) for t in th)


def _progress(v, th, lower, level):
    if v is None or level >= 4:
        return 1.0 if level >= 4 else 0.0
    nxt = th[level]
    prev = th[level - 1] if level else (nxt * 1.3 if lower else 0)
    p = (prev - v) / (prev - nxt) if lower else (v - prev) / (nxt - prev)
    return max(0.0, min(1.0, p))


def skills(conn, mode="hybrid", ctx=None, t=None):
    ctx = ctx or _ctx(conn)
    d = _all_time(conn, ctx, t)
    out = []
    for sid, area, name, desc, key, th, unit, lower in SKILLS:
        if sid == "hybrid":
            reqs = [(d["5k"], lv[0], True) for lv in HYBRID_LEVELS]
            level = 0
            for five, b, s, dl in HYBRID_LEVELS:
                ok = d["5k"] and d["5k"] <= five and all(x and x >= y for x, y in ((d["bench"], b), (d["squat"], s), (d["deadlift"], dl)))
                if not ok:
                    break
                level += 1
            nxt = HYBRID_LEVELS[level] if level < 4 else None
            missing = []
            if nxt:
                if not (d["5k"] and d["5k"] <= nxt[0]):
                    missing.append(f"5 km under {nxt[0] // 60}:00")
                for lab, k, i in (("bench", "bench", 1), ("squat", "squat", 2), ("deadlift", "deadlift", 3)):
                    if not (d[k] and d[k] >= nxt[i]):
                        missing.append(f"{lab} {nxt[i]:g}× body weight")
            out.append({"id": sid, "area": area, "name": name, "desc": desc, "level": level, "unit": unit,
                        "value": None, "next": None, "progress": None,
                        "next_text": ("Needs " + ", ".join(missing)) if missing else "Maxed out",
                        "levels_text": [f"5 km < {f // 60}:00 + bench {b:g}×, squat {s:g}×, deadlift {dl:g}×" for f, b, s, dl in HYBRID_LEVELS]})
            continue
        v = d[key]
        level = _level(v, th, lower)
        out.append({"id": sid, "area": area, "name": name, "desc": desc, "level": level, "unit": unit,
                    "value": v, "thresholds": th, "lower": lower, "next": th[level] if level < 4 else None,
                    "progress": round(_progress(v, th, lower, level), 3)})
    order = AREA_ORDER.get(mode, AREA_ORDER["hybrid"])
    out.sort(key=lambda s: order.index(s["area"]))
    return out


# metric -> skill that suggests its next target (lifts convert ×BW into kg)
SUGGEST = {"run_5k": "5k", "run_10k": "10k", "lift_bench_press": "bench", "lift_squat": "squat",
           "lift_deadlift": "deadlift", "vo2max": "vo2"}


def suggestions(conn, sk, mode, ctx):
    by_id = {s["id"]: s for s in sk}
    have = {g["metric"] for g in user_settings.load().get("goals", [])}
    order = AREA_ORDER.get(mode, AREA_ORDER["hybrid"])
    out = []
    for metric, sid in SUGGEST.items():
        s = by_id[sid]
        if metric in have or s["next"] is None:
            continue
        target = s["next"] * ctx["weight_kg"] if s["unit"] == "x" and ctx["weight_kg"] else s["next"]
        if s["unit"] == "x":
            target = round(target / 2.5) * 2.5  # plate-friendly
        out.append({"metric": metric, "target": target, "area": METRICS[metric]["area"], "label": METRICS[metric]["label"],
                    "unit": METRICS[metric]["unit"], "why": f"Unlocks {s['name']} {LEVEL_NAMES[s['level'] + 1]}"})
    out.sort(key=lambda x: order.index(x["area"]) if x["area"] in order else 99)
    out.append({"metric": "train_days", "target": 4, "area": "consistency", "label": METRICS["train_days"]["label"],
                "unit": "days", "why": "The base of every other goal"} if "train_days" not in have else None)
    return [x for x in out if x][:5]


def overview(conn):
    s = user_settings.load()
    ctx = _ctx(conn)
    mode = s.get("focus", "hybrid")
    sk = skills(conn, mode, ctx)
    return {"focus": mode, "goals": [goal_status(conn, g, ctx) for g in s.get("goals", [])],
            "skills": sk, "suggestions": suggestions(conn, sk, mode, ctx),
            "metrics": METRICS, "goal_shape": s.get("goal_shape"), "level_names": LEVEL_NAMES}
