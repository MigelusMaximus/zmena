"""Athlete shape: six 0-100 scores that together describe what kind of athlete you are.

Every axis states its reference and its confidence, so the hexagon is honest about what it knows:

  Engine       Garmin VO2max vs Cooper Institute norms for your age and sex (score = percentile)
  Speed        VDOT from your best real efforts, on the same norms (VDOT is "effective VO2max")
  Strength     estimated 1RM / body weight on bench, squat and deadlift vs common strength standards
  Volume       weekly training hours vs the WHO 2020 activity guideline (150-300 min/week)
  Consistency  training days per week over the last 8 weeks (3-4 days is the sweet spot)
  Recovery     sleep score, HRV status and resting HR over the last 14 nights

Scores can be computed "as of" any past date, which is what makes the shape comparable over time.
"""

import statistics
import time
from datetime import date, datetime, timedelta

from . import science as sci
from . import settings as user_settings
from .fitutil import local_date

DAY = 86400
AXES = ["engine", "speed", "strength", "volume", "consistency", "recovery"]
LABELS = {"engine": "Engine", "speed": "Speed", "strength": "Strength", "volume": "Volume",
          "consistency": "Consistency", "recovery": "Recovery"}

# Cooper Institute VO2max norms as published by Garmin: (fair = 40th, good = 60th,
# excellent = 80th, superior = 95th percentile), ml/kg/min
COOPER = {
    "male": {20: (41.7, 45.4, 51.1, 55.4), 30: (40.5, 44.0, 48.3, 54.0), 40: (38.5, 42.4, 46.4, 52.5),
             50: (35.6, 39.2, 43.4, 48.9), 60: (32.3, 35.5, 39.5, 45.7), 70: (29.4, 32.3, 36.7, 42.1)},
    "female": {20: (36.1, 39.5, 43.9, 49.6), 30: (34.4, 37.8, 42.4, 47.4), 40: (33.0, 36.3, 39.7, 45.3),
               50: (30.1, 33.0, 36.7, 41.1), 60: (27.5, 30.0, 33.0, 37.8), 70: (25.9, 28.1, 30.9, 36.7)},
}

# e1RM / body weight at beginner, novice, intermediate, advanced, elite (men; women scaled below)
LIFTS = {
    "bench_press": ("Bench press", (0.50, 0.75, 1.00, 1.50, 2.00), 0.60),
    "squat": ("Squat", (0.75, 1.00, 1.50, 2.00, 2.50), 0.75),
    "deadlift": ("Deadlift", (1.00, 1.25, 1.75, 2.25, 2.75), 0.75),
}
LEVEL_SCORES = (20, 40, 60, 80, 95)
LEVEL_NAMES = ("beginner", "novice", "intermediate", "advanced", "elite")
NOT_TRAINING = ("breathing",)  # breathwork sessions don't count as training volume


def tier(score):
    if score is None:
        return None
    for cut, name in ((20, "Starting"), (40, "Building"), (60, "Solid"), (80, "Strong"), (95, "Excellent")):
        if score < cut:
            return name
    return "Elite"


def _interp(x, pts):
    """Piecewise-linear through sorted (x, y) points, clamped at both ends."""
    if x <= pts[0][0]:
        return pts[0][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return pts[-1][1]


def _age_band(age):
    return min(70, max(20, (age // 10) * 10)) if age else 20


def vo2_percentile(vo2, male, age):
    fair, good, exc, sup = COOPER["male" if male else "female"][_age_band(age)]
    return _interp(vo2, [(fair - 16, 1), (fair - 8, 15), (fair, 40), (good, 60), (exc, 80), (sup, 95), (sup + 6, 99)])


def _ctx(conn):
    kv = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM athlete")}
    s = user_settings.load()
    by = s.get("birth_year") or kv.get("birth_year")
    return {
        "male": kv.get("gender") != "female",
        "weight_kg": kv.get("weight_kg"),
        "birth_year": by,
        "birth_year_source": "you" if s.get("birth_year") else ("watch profile" if by else None),
    }


def _axis(score, value, detail, confidence, reference, **extra):
    s = None if score is None else round(max(0, min(100, score)))
    return {"score": s, "tier": tier(s), "value": value, "detail": detail,
            "confidence": confidence if s is not None else "none", "reference": reference, **extra}


# ---------------------------------------------------------------- axes


def engine(conn, t, ctx):
    row = conn.execute("SELECT vo2max, start_time_t FROM activities WHERE vo2max IS NOT NULL "
                       "AND start_time_t <= ? AND start_time_t >= ? ORDER BY start_time_t DESC LIMIT 1",
                       (t, t - 120 * DAY)).fetchone()
    age = _age(ctx, t)
    ref = f"Cooper Institute norms, {'men' if ctx['male'] else 'women'} {_band_text(age)}"
    if not row:
        return _axis(None, None, "No VO₂max from the watch in the last 4 months. Do a 15+ min outdoor run with GPS and heart rate.", "none", ref)
    vo2, at = row
    p = vo2_percentile(vo2, ctx["male"], age)
    conf = "high" if t - at < 60 * DAY else "medium"
    return _axis(p, vo2, f"VO₂max {vo2:.0f} (Garmin, {local_date(at)}): higher than about {p:.0f}% of "
                         f"{'men' if ctx['male'] else 'women'} {_band_text(age)}.", conf, ref, unit="ml/kg/min")


def speed(conn, t, ctx):
    rows = conn.execute("SELECT b.distance_m, b.time_s, a.start_time_t FROM best_efforts b JOIN activities a "
                        "ON a.id=b.activity_id WHERE b.distance_m >= 3000 AND a.start_time_t BETWEEN ? AND ?",
                        (t - 120 * DAY, t)).fetchall()
    age = _age(ctx, t)
    ref = f"VDOT on the same Cooper norms ({'men' if ctx['male'] else 'women'} {_band_text(age)})"
    if not rows:
        return _axis(None, None, "No run of 3 km or more in the last 4 months.", "none", ref)
    best = max(rows, key=lambda r: sci.vdot(r[0], r[1]))
    v = sci.vdot(best[0], best[1])
    p = vo2_percentile(v, ctx["male"], age)
    conf = "high" if t - best[2] < 60 * DAY else "medium"
    km = best[0] / 1000
    return _axis(p, round(v, 1), f"VDOT {v:.1f} from {km:g} km in {_mmss(best[1])} ({local_date(best[2])}). "
                                 f"Your running shows about {p:.0f}th-percentile aerobic fitness.", conf, ref)


def lift_e1rm(conn, key, t0, t1, bw=None):
    """Best estimated 1RM for a lift between t0 and t1. A session counts only with >= 2 working sets
    of the lift, which guards against a single mislabelled or mistyped set."""
    rows = conn.execute(
        "SELECT s.activity_id, s.weight_kg, s.reps FROM sets s JOIN activities a ON a.id=s.activity_id "
        "WHERE s.exercise=? AND s.set_type='active' AND s.reps BETWEEN 1 AND 12 AND s.weight_kg > 0 "
        "AND s.weight_kg <= ? AND a.start_time_t BETWEEN ? AND ?",
        (key, 3 * bw if bw else 500, t0, t1)).fetchall()
    per_session = {}
    for aid, w, reps in rows:
        per_session.setdefault(aid, []).append(sci.e1rm(w, reps))
    tops = [max(v) for v in per_session.values() if len(v) >= 2]
    return max(tops) if tops else None


def strength(conn, t, ctx):
    ref = "e1RM ÷ body weight vs common strength standards (beginner → elite)"
    bw = ctx["weight_kg"]
    if not bw:
        return _axis(None, None, "Set your weight on the watch so lifts can be compared to body weight.", "none", ref)
    lifts, scores = [], []
    for key, (name, std, fem) in LIFTS.items():
        e1 = lift_e1rm(conn, key, t - 180 * DAY, t, bw)
        if not e1:
            continue
        std = std if ctx["male"] else tuple(x * fem for x in std)
        ratio = e1 / bw
        sc = _interp(ratio, [(0, 0)] + list(zip(std, LEVEL_SCORES)) + [(std[-1] * 1.2, 100)])
        level = LEVEL_NAMES[max(0, sum(ratio >= x for x in std) - 1)] if ratio >= std[0] else "below beginner"
        lifts.append({"lift": name, "e1rm": round(e1, 1), "ratio": round(ratio, 2), "score": round(sc), "level": level})
        scores.append(sc)
    if not scores:
        return _axis(None, None, "No bench press, squat or deadlift sets with weight in the last 6 months.", "none", ref)
    total = conn.execute("SELECT COUNT(*), SUM(s.exercise='unlabeled') FROM sets s JOIN activities a "
                         "ON a.id=s.activity_id WHERE s.set_type='active' AND a.start_time_t BETWEEN ? AND ?",
                         (t - 180 * DAY, t)).fetchone()
    unlabeled = (total[1] or 0) / total[0] if total[0] else 0
    conf = "high" if len(scores) == 3 and unlabeled < 0.3 else "medium" if len(scores) >= 2 else "low"
    parts = ", ".join(f"{x['lift'].lower()} {x['ratio']:.2f}× ({x['level']})" for x in lifts)
    note = f" {unlabeled:.0%} of your sets have no exercise name, so a heavier lift may be missing." if unlabeled >= 0.3 else ""
    return _axis(statistics.mean(scores), round(statistics.mean(x["ratio"] for x in lifts), 2),
                 f"Estimated 1RM per body weight: {parts}.{note}", conf, ref, lifts=lifts)


def _training_sessions(conn, t0, t1):
    return conn.execute("SELECT start_time_t, moving_s, elapsed_s FROM activities WHERE start_time_t BETWEEN ? AND ? "
                        "AND COALESCE(sub_sport,'') NOT IN (%s)" % ",".join("?" * len(NOT_TRAINING)),
                        (t0, t1, *NOT_TRAINING)).fetchall()


def volume(conn, t, ctx):
    ref = "WHO 2020: 150–300 min/week of activity; trained athletes 8+ h"
    first = conn.execute("SELECT MIN(start_time_t) FROM activities").fetchone()[0]
    if not first or first > t - 21 * DAY:
        return _axis(None, None, "Needs at least 3 weeks of history.", "none", ref)
    weeks = min(6, (t - first) / (7 * DAY))
    rows = _training_sessions(conn, t - weeks * 7 * DAY, t)
    hours = sum((r[1] or r[2] or 0) for r in rows) / 3600 / weeks
    sc = _interp(hours, [(0, 0), (1, 15), (2.5, 40), (5, 60), (8, 80), (12, 95), (16, 100)])
    return _axis(sc, round(hours, 1), f"{hours:.1f} h of training per week over the last {weeks:.0f} weeks "
                                      f"(breathwork not counted).", "high" if weeks >= 6 else "medium", ref, unit="h/week")


def consistency(conn, t, ctx):
    ref = "Training days per week, last 8 weeks; 4+ days every week = 100"
    first = conn.execute("SELECT MIN(start_time_t) FROM activities").fetchone()[0]
    if not first or first > t - 21 * DAY:
        return _axis(None, None, "Needs at least 3 weeks of history.", "none", ref)
    n_weeks = int(min(8, (t - first) // (7 * DAY)))
    days_per_week = []
    for w in range(n_weeks):
        t1 = t - w * 7 * DAY
        days_per_week.append(len({local_date(r[0]) for r in _training_sessions(conn, t1 - 7 * DAY, t1)}))
    sc = statistics.mean(min(d, 4) / 4 for d in days_per_week) * 100
    good = sum(d >= 3 for d in days_per_week)
    return _axis(sc, round(statistics.mean(days_per_week), 1),
                 f"{statistics.mean(days_per_week):.1f} training days per week; {good} of the last {n_weeks} "
                 f"weeks had 3 or more.", "high" if n_weeks >= 8 else "medium", ref, unit="days/week",
                 weeks=list(reversed(days_per_week)))


def recovery(conn, t, ctx):
    ref = "Last 14 nights: Garmin sleep score, HRV status, resting HR vs your baseline"
    d1, d0 = local_date(t), local_date(t - 14 * DAY)
    sleep = [r[0] for r in conn.execute("SELECT overall_score FROM sleep_nights WHERE date BETWEEN ? AND ? "
                                        "AND overall_score IS NOT NULL", (d0, d1))]
    hrv = [r[0] for r in conn.execute("SELECT status FROM hrv_nights WHERE date BETWEEN ? AND ? AND status IS NOT NULL", (d0, d1))]
    rhr = conn.execute("SELECT date, rhr FROM daily_rhr WHERE rhr > 25 AND date <= ? ORDER BY date DESC LIMIT 45",
                       (d1,)).fetchall()
    parts, details = [], []
    if sleep:
        parts.append(statistics.mean(sleep))
        details.append(f"sleep score {statistics.mean(sleep):.0f}")
    if hrv:
        status_score = {"balanced": 85, "unbalanced": 60, "low": 35, "poor": 20}
        parts.append(statistics.mean(status_score.get(str(s).lower(), 60) for s in hrv))
        details.append(f"HRV balanced {sum(str(s).lower() == 'balanced' for s in hrv)} of {len(hrv)} nights")
    recent = [r[1] for r in rhr if r[0] >= d0]
    if recent:
        base = [r[1] for r in rhr if r[0] < d0]
        if len(base) >= 7:
            diff = statistics.mean(recent) - statistics.mean(base)
            parts.append(max(0, min(100, 85 - max(diff, 0) * 8 + min(-diff, 3) * 3)))
            details.append(f"resting HR {statistics.mean(recent):.0f} bpm ({diff:+.0f} vs before)")
        else:
            details.append(f"resting HR {statistics.mean(recent):.0f} bpm")
    if not parts:
        return _axis(None, None, "No sleep or HRV data yet. Sync the watch every day or two to build it up.", "none", ref)
    nights = max(len(sleep), len(hrv))
    conf = "high" if nights >= 10 else "medium" if nights >= 4 else "low"
    note = "" if conf != "low" else f" Based on only {nights} night{'s' if nights != 1 else ''}: sync daily to firm this up."
    text = ", ".join(details)
    return _axis(statistics.mean(parts), None, text[0].upper() + text[1:] + "." + note, conf, ref)


AXIS_FN = {"engine": engine, "speed": speed, "strength": strength, "volume": volume,
           "consistency": consistency, "recovery": recovery}


# ---------------------------------------------------------------- shape, archetype, focus


def _age(ctx, t):
    return datetime.fromtimestamp(t).year - ctx["birth_year"] if ctx["birth_year"] else None


def _band_text(age):
    b = _age_band(age)
    return f"aged {b}–{b + 9}" if age else "aged 20–29 (set your birth year)"


def _mmss(s):
    s = round(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def _end_of_day(d: date):
    return int(datetime.combine(d, datetime.max.time()).timestamp())


def shape(conn, t=None, ctx=None):
    t = t or int(time.time())
    ctx = ctx or _ctx(conn)
    return {k: AXIS_FN[k](conn, t, ctx) for k in AXES}


def archetype(axes):
    sc = {k: v["score"] for k, v in axes.items() if v["score"] is not None and v["confidence"] != "low"}
    if len(sc) < 3:
        return {"name": "Getting started", "line": "Zmena needs a few more weeks of data to see your shape."}
    top = max(sc, key=sc.get)
    spread = max(sc.values()) - min(sc.values())
    aerobic = max(sc.get("engine", 0), sc.get("speed", 0))
    if spread < 15:
        return {"name": "All-rounder", "line": "No big strengths or gaps: an even base to build anything on."}
    if sc.get("strength", 0) >= 45 and aerobic >= 45 and top in ("strength", "engine", "speed"):
        return {"name": "Hybrid athlete", "line": "Strong and aerobically fit at the same time, which is rarer than either."}
    return {
        "engine": {"name": "Aerobic engine", "line": "Your heart and lungs are your biggest asset."},
        "speed": {"name": "Runner", "line": "You turn fitness into pace well."},
        "strength": {"name": "Lifter", "line": "Strength is what stands out in your training."},
        "volume": {"name": "Workhorse", "line": "You put in the hours."},
        "consistency": {"name": "Metronome", "line": "You show up week after week, and that is what compounds."},
        "recovery": {"name": "Well rested", "line": "Your body is handling what you give it."},
    }[top]


ADVICE = {
    "engine": "Two zone-2 sessions of 40+ minutes a week (conversation pace) raise VO₂max over 8–12 weeks.",
    "speed": "Run 2–3 times a week, mostly easy, with one tempo or threshold session.",
    "speed_gap": "Your engine is bigger than your race times. One threshold run a week (e.g. 3 × 8 min at T pace) turns it into speed.",
    "strength": "Progressive overload on squat, bench and deadlift: 3–5 hard sets each, twice a week, adding weight when you hit the top of your rep range.",
    "volume": "Add one 30–45 minute session a week; walking and easy cardio count.",
    "consistency": "Fixed training days beat bigger sessions: plan 3–4 days and keep them every week.",
    "recovery": "Protect sleep first: a regular bedtime and 7–9 hours does more than any recovery gadget.",
}


# How much each axis counts in the overall score, per focus mode. Hybrid = everything equally:
# the point of a hybrid athlete is having no weak link.
FOCUS_WEIGHTS = {
    "hybrid": {k: 1 / 6 for k in AXES},
    "running": {"engine": 0.25, "speed": 0.30, "strength": 0.05, "volume": 0.15, "consistency": 0.15, "recovery": 0.10},
    "strength": {"engine": 0.05, "speed": 0.0, "strength": 0.45, "volume": 0.15, "consistency": 0.25, "recovery": 0.10},
}
FOCUS_NAMES = {"hybrid": "Hybrid score", "running": "Runner score", "strength": "Lifter score"}


def overall(axes, mode="hybrid"):
    w = FOCUS_WEIGHTS.get(mode, FOCUS_WEIGHTS["hybrid"])
    known = {k: v["score"] for k, v in axes.items() if v["score"] is not None and w[k] > 0}
    tw = sum(w[k] for k in known)
    return round(sum(w[k] * s for k, s in known.items()) / tw) if tw else None


def focus(axes, mode="hybrid", goal_shape=None):
    """The one thing to work on: the biggest gap to the goal shape if one is set, else the weakest
    well-measured axis that matters for this focus mode."""
    w = FOCUS_WEIGHTS.get(mode, FOCUS_WEIGHTS["hybrid"])
    ok = {k: v["score"] for k, v in axes.items() if v["score"] is not None
          and v["confidence"] in ("high", "medium") and w[k] >= 0.1}
    if goal_shape:
        gaps = {k: goal_shape[k] - s for k, s in ok.items() if k in goal_shape and goal_shape[k] > s}
        if gaps:
            ok = {k: -g for k, g in gaps.items()}  # biggest gap first
    cand = ok
    if not cand:
        return None
    k = min(cand, key=cand.get)
    eng, spd = axes["engine"]["score"], axes["speed"]["score"]
    key = "speed_gap" if k == "speed" and eng is not None and spd is not None and eng - spd >= 15 else k
    return {"axis": k, "label": LABELS[k], "text": ADVICE[key]}


def athlete(conn, weeks_back=8, history_weeks=26):
    ctx = _ctx(conn)
    now = int(time.time())
    today = date.today()
    current = shape(conn, now, ctx)
    then_t = _end_of_day(today - timedelta(weeks=weeks_back))
    then = shape(conn, then_t, ctx)
    hist_dates = [today - timedelta(weeks=w) for w in range(history_weeks - 1, -1, -1)]
    hist = {k: [] for k in AXES}
    for d in hist_dates:
        s = shape(conn, _end_of_day(d) if d != today else now, ctx)
        for k in AXES:
            hist[k].append(s[k]["score"])
    changes = {k: (current[k]["score"] - then[k]["score"]) if current[k]["score"] is not None
               and then[k]["score"] is not None else None for k in AXES}
    age = _age(ctx, now)
    s = user_settings.load()
    mode, goal_shape = s.get("focus", "hybrid"), s.get("goal_shape") or None
    return {
        "axes": AXES, "labels": LABELS,
        "now": current, "then": then, "then_date": local_date(then_t), "weeks_back": weeks_back,
        "changes": changes,
        "mode": mode, "overall_name": FOCUS_NAMES[mode], "weights": FOCUS_WEIGHTS[mode],
        "overall": overall(current, mode), "overall_then": overall(then, mode),
        "goal_shape": goal_shape,
        "archetype": archetype(current), "focus": focus(current, mode, goal_shape),
        "history": {"dates": [d.isoformat() for d in hist_dates], **hist},
        "context": {"male": ctx["male"], "weight_kg": ctx["weight_kg"], "birth_year": ctx["birth_year"],
                    "birth_year_source": ctx["birth_year_source"], "age": age,
                    "age_band": _band_text(age)},
    }
