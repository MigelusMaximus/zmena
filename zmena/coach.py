"""Coach mode: a rolling 7-day training plan and a weekly report.

The plan is rule-based and explains every choice. The rules come from well-supported training principles:
  * progressive overload with small steps: at most +1 training day and ~+10% time per week (ACWR stays < 1.3)
  * hard/easy: no two hard sessions on consecutive days (Seiler; Foster's monotony)
  * the quality slot goes to the athlete's biggest gap (goal shape, else the weakest scored axis)
  * loads come from the athlete's own e1RM at 2 reps in reserve (RIR autoregulation, Zourdos 2016)
  * run intensities come from Daniels' VDOT paces and Friel's LTHR heart-rate zones
  * low readiness today moves hard work later in the week
"""

import statistics
import time
from datetime import date, datetime, timedelta

from . import science as sci
from . import settings as user_settings
from . import trends
from .analytics import athlete_profile, current_vdot
from .athlete import LABELS, _ctx, lift_e1rm, shape
from .fitutil import local_date
from .goals import METRICS, RACES, goal_status, skills

DAY = 86400
WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def _pace(s):
    s = round(s)
    return f"{s // 60}:{s % 60:02d}/km"


def _kg(x):
    return f"{x:g} kg"


# ---------------------------------------------------------------- athlete state


def _state(conn):
    ctx = _ctx(conn)
    s = user_settings.load()
    profile = athlete_profile(conn)
    load = trends.daily_load(conn)
    ready = trends.readiness(conn, profile, load)
    axes = shape(conn, None, ctx)
    vd, _ = current_vdot(conn)
    now = time.time()
    bw = ctx["weight_kg"]
    e1 = {k: lift_e1rm(conn, k, now - 180 * DAY, now, bw) for k in ("squat", "bench_press", "deadlift")}
    pull = conn.execute("SELECT MAX(s.reps) FROM sets s JOIN activities a ON a.id=s.activity_id WHERE s.exercise='pull_up' "
                        "AND s.set_type='active' AND a.start_time_t >= ?", (now - 180 * DAY,)).fetchone()[0]
    rows = conn.execute("SELECT start_time_t, COALESCE(moving_s, elapsed_s) d, sport, sub_sport FROM activities "
                        "WHERE start_time_t >= ? AND COALESCE(sub_sport,'') != 'breathing'", (now - 28 * DAY,)).fetchall()
    days4 = {local_date(r[0]) for r in rows}
    recent = conn.execute(
        "SELECT a.start_time_t, a.sport, a.sub_sport, m.load FROM activities a LEFT JOIN activity_metrics m ON m.activity_id=a.id "
        "WHERE a.start_time_t >= ? AND COALESCE(a.sub_sport,'') != 'breathing' ORDER BY a.start_time_t", (now - 3 * DAY,)).fetchall()
    gs = s.get("goal_shape") or {}
    gaps = {k: gs[k] - v["score"] for k, v in axes.items() if k in gs and v["score"] is not None}
    scored = {k: v["score"] for k, v in axes.items() if v["score"] is not None and v["confidence"] != "low"}
    if gaps and max(gaps.values()) > 0:
        priority = max(gaps, key=gaps.get)
    else:
        priority = min(scored, key=scored.get) if scored else "consistency"
    return {
        "ctx": ctx, "focus": s.get("focus", "hybrid"), "goals": s.get("goals", []), "goal_shape": gs,
        "profile": profile, "readiness": ready, "load": load, "axes": axes, "vdot": vd,
        "paces": sci.daniels_paces(vd) if vd else None, "zones": sci.friel_run_zones(profile["lthr"]),
        "e1rm": e1, "pull_max": pull, "avg_days": len(days4) / 4,
        "avg_min": sum(r[1] or 0 for r in rows) / 60 / 4, "recent": recent,
        "trained_today": any(local_date(r[0]) == date.today().isoformat() for r in recent),
        "priority": priority, "gaps": gaps,
    }


# ---------------------------------------------------------------- session builders


def _lift(st, key, name, sets, reps, note=""):
    one = st["e1rm"].get(key)
    if one:
        return f"{name} {sets} × {reps} @ {_kg(sci.load_for_reps(one, reps))}{note}"
    return f"{name} {sets} × {reps}, a weight you could lift 2 more times{note}"


def _goal_note(st, metric):
    g = next((g for g in st["goals"] if g["metric"] == metric), None)
    if not g:
        return ""
    unit = METRICS[metric]["unit"]
    tgt = f"{int(g['target'] // 60)}:{int(g['target'] % 60):02d}" if unit == "time" else f"{g['target']:g} kg"
    return f" This builds toward your {METRICS[metric]['label'].replace(' (est. 1RM)', '')} goal ({tgt})."


def _hr(st, zone):
    z = [round(x) for x in st["zones"]]
    return {1: f"under {z[0]} bpm", 2: f"{z[0]}–{z[1] - 1} bpm", 3: f"{z[1]}–{z[2] - 1} bpm",
            4: f"{z[2]}–{z[3] - 1} bpm", 5: f"{z[3]}+ bpm"}[zone]


def build_session(kind, st, scale=1.0):
    p, pull = st["paces"], st["pull_max"]
    pull_reps = max(3, round((pull or 6) * 0.6))
    easy = f"{_pace(p['easy'][0])}–{_pace(p['easy'][1])}" if p else "conversation pace"
    m = lambda x: int(round(x * scale / 5) * 5)
    S = {
        "lower": dict(title="Strength: lower body", hard=True, minutes=m(50), axis="strength", sport="strength",
                      steps=[_lift(st, "squat", "Squat", 4, 5), _lift(st, "deadlift", "Deadlift", 3, 5),
                             "Bulgarian split squat 3 × 8 per leg", "Hanging knee raise 3 × 12"],
                      why="Heavy lower-body work is the biggest lever on strength and running durability." + _goal_note(st, "lift_squat")),
        "upper": dict(title="Strength: upper body", hard=True, minutes=m(50), axis="strength", sport="strength",
                      steps=[_lift(st, "bench_press", "Bench press", 4, 6), f"Pull-ups 4 × {pull_reps}",
                             "Overhead press 3 × 8, 2 reps in reserve", "Chest-supported row 3 × 10", "Lateral raise 3 × 15"],
                      why="Pressing and pulling in one session keeps shoulders balanced." + _goal_note(st, "lift_bench_press")),
        "full": dict(title="Strength: full body", hard=True, minutes=m(55), axis="strength", sport="strength",
                     steps=[_lift(st, "squat", "Squat", 3, 5), _lift(st, "bench_press", "Bench press", 3, 5),
                            _lift(st, "deadlift", "Deadlift", 2, 5), f"Pull-ups 3 × {pull_reps}"],
                     why="Full-body sessions hit every main lift twice a week, even on a 3-day plan."),
        "threshold": dict(title="Threshold run", hard=True, minutes=m(45), axis="speed", sport="running",
                          steps=["10 min easy", f"3 × 8 min at {_pace(p['threshold']) if p else 'comfortably hard'} "
                                 f"(HR {_hr(st, 4)}), 2 min easy jog between", "10 min easy"],
                          why="Threshold runs raise the pace you can hold for an hour: the fastest way to turn engine into speed."
                              + _goal_note(st, "run_5k")),
        "intervals": dict(title="VO₂max intervals", hard=True, minutes=m(45), axis="engine", sport="running",
                          steps=["12 min easy with 4 short strides", f"5 × 3 min at {_pace(p['interval']) if p else 'hard, 5 km effort'} "
                                 f"(HR {_hr(st, 5)}), 2:30 easy jog between", "10 min easy"],
                          why="Intervals near VO₂max are the strongest stimulus for a bigger engine." + _goal_note(st, "vo2max")),
        "easy": dict(title="Easy run", hard=False, minutes=m(35), axis="engine", sport="running",
                     steps=[f"{m(35)} min at {easy} (HR {_hr(st, 2)})", "Finish with 4 × 20 s relaxed strides"],
                     why="Easy running builds the aerobic base with almost no recovery cost."),
        "long": dict(title="Long run", hard=False, minutes=m(65), axis="volume", sport="running",
                     steps=[f"{m(65)} min at {easy} (HR {_hr(st, 2)})", "Take water if it's over an hour"],
                     why="One longer run a week builds endurance and durability." + _goal_note(st, "run_10k")),
        "zone2": dict(title="Zone 2 cardio", hard=False, minutes=m(40), axis="engine", sport="cardio",
                      steps=[f"{m(40)} min run, bike or row at HR {_hr(st, 2)}", "You should be able to talk in full sentences"],
                      why="Zone 2 builds the engine without taking anything from your lifting."),
    }
    return {"kind": kind, **S[kind]}


TEMPLATES = {  # focus -> training days -> session kinds in priority order (first = most important)
    "hybrid": {3: ["full", "Q", "full"], 4: ["lower", "Q", "upper", "long"], 5: ["lower", "Q", "upper", "easy", "long"]},
    "running": {3: ["Q", "easy", "long"], 4: ["Q", "easy", "full", "long"], 5: ["Q", "easy", "full", "easy", "long"]},
    "strength": {3: ["lower", "upper", "full"], 4: ["lower", "upper", "zone2", "full"], 5: ["lower", "upper", "zone2", "full", "zone2"]},
}


# ---------------------------------------------------------------- plan


def _place(sessions, free, hard_hist, last_train, no_hard_day):
    """Best assignment of sessions to days, or None if every option breaks the hard/easy rule."""
    from itertools import combinations, permutations
    n = len(sessions)
    if n > len(free):
        return None, []
    ideal = 7 / n
    best, best_cost = None, None
    orders = {tuple(s["kind"] for s in perm): perm for perm in permutations(sessions)}.values()
    for combo in combinations(free, n):
        prev = [last_train] if last_train else []
        dates = prev + list(combo)
        spacing = sum(((b - a).days - ideal) ** 2 for a, b in zip(dates, dates[1:]))
        for perm in orders:
            hard = set(hard_hist) | {d for d, s in zip(combo, perm) if s["hard"]}
            ok = all(not s["hard"] or (d - timedelta(days=1) not in hard and d + timedelta(days=1) not in hard
                                       and d != no_hard_day) for d, s in zip(combo, perm))
            if not ok:
                continue
            # prefer the long run at the weekend and the most important session early in the week
            cost = spacing + sum(1.0 for d, s in zip(combo, perm) if s["kind"] == "long" and d.weekday() < 5)
            cost += 0.25 * sum(i * (n - sessions.index(s)) for i, s in enumerate(perm)) / n
            if best_cost is None or cost < best_cost:
                best, best_cost = dict(zip(combo, perm)), cost
    return best, []


def plan(conn):
    st = _state(conn)
    ready, load = st["readiness"], st["load"]
    acwr = load["acwr"][-1] if load.get("acwr") else None
    rec = st["axes"]["recovery"]
    rec_low = rec["score"] is not None and rec["score"] < 45 and rec["confidence"] != "low"
    hold = (acwr and acwr > 1.3) or rec_low or (ready["score"] is not None and ready["score"] < 45)

    # training days: one more than you've been doing (max 5), never fewer than 3
    avg = st["avg_days"]
    n_days = max(3, min(5, round(avg) + (0 if hold else 1)))
    pr = st["priority"]
    q = "threshold" if pr == "speed" or st["focus"] == "running" else "intervals" if pr == "engine" else "threshold"
    if st["focus"] == "hybrid" and pr == "engine":
        q = "intervals"
    kinds = [q if k == "Q" else k for k in TEMPLATES[st["focus"]][n_days]]
    if pr == "engine" and st["focus"] != "running":
        kinds = ["zone2" if k == "long" else k for k in kinds]
    if pr in ("speed", "engine") and q in kinds:  # the gap-closing session gets the best slot
        kinds.remove(q)
        kinds.insert(0, q)

    # time budget: about +10% on your recent weekly training time; consistency gap = shorter sessions
    scale = 0.85 if pr == "consistency" else 1.15 if pr == "volume" else 1.0
    sessions = [build_session(k, st, scale) for k in kinds]
    budget = max(150, st["avg_min"] * 1.1 if st["avg_min"] else 180)
    total = sum(s["minutes"] for s in sessions)
    if total > budget * 1.25 and not hold:
        f = budget * 1.25 / total
        sessions = [build_session(k, st, scale * f) for k in kinds]

    # placement: try every way to put the sessions on the next 7 days; reject back-to-back hard days
    # (your real recent sessions count) and hard work today if readiness is low; keep the most even spacing
    today = date.today()
    days = [today + timedelta(days=i) for i in range(7)]
    blocked = {today} if st["trained_today"] else set()
    low_today = ready["score"] is not None and ready["score"] < 55
    hard_hist = {date.fromisoformat(local_date(r[0])) for r in st["recent"]
                 if (r["load"] or 0) >= 40 or r["sub_sport"] == "strength_training"}
    last_train = max((date.fromisoformat(local_date(r[0])) for r in st["recent"]), default=None)
    free = [d for d in days if d not in blocked]
    schedule, notes = _place(sessions, free, hard_hist, last_train, today if low_today else None)
    while schedule is None and len(sessions) > 1:
        dropped = sessions.pop()  # least important session goes first
        notes.append(f"No room for “{dropped['title']}” without two hard days in a row, so it was left out this week.")
        schedule, _ = _place(sessions, free, hard_hist, last_train, today if low_today else None)
    schedule = schedule or {}
    if low_today and not st["trained_today"]:
        notes.append(f"Readiness is {ready['score']} today, so no hard session is planned for today.")
    out_days = []
    for d in days:
        s = schedule.get(d)
        if d in blocked:
            entry = {"kind": "done", "title": "Already trained today", "hard": False, "minutes": 0,
                     "steps": ["Optional: 10 min breathwork or an easy walk this evening"], "why": "Recovery is part of the plan."}
        elif s:
            entry = s
        else:
            entry = {"kind": "rest", "title": "Rest day", "hard": False, "minutes": 0,
                     "steps": ["Walk 20–30 min", "Optional: 10 min breathwork or mobility"],
                     "why": "Adaptation happens between sessions."}
        out_days.append({"date": d.isoformat(), "weekday": WEEKDAYS[d.weekday()], **entry})

    planned_min = sum(x["minutes"] for x in out_days)
    theme = {
        "speed": "Turn your engine into speed", "engine": "Build a bigger engine", "strength": "Get stronger",
        "volume": "Build your training volume", "consistency": "Rebuild consistency: short sessions you'll actually keep",
        "recovery": "Absorb training: recovery first",
    }[pr]
    reason = (f"{LABELS[pr]} is your biggest gap to your goal shape ({st['axes'][pr]['score']} vs {st['goal_shape'][pr]})."
              if pr in st["gaps"] and st["gaps"][pr] > 0 else
              f"{LABELS[pr]} is your lowest score ({st['axes'][pr]['score']}).")
    return {
        "focus": st["focus"], "priority": pr, "theme": theme, "reason": reason,
        "training_days": sum(1 for x in out_days if x["kind"] not in ("rest", "done")),
        "recent_days": round(avg, 1), "planned_min": planned_min, "recent_min": round(st["avg_min"]),
        "hold": bool(hold), "notes": notes, "days": out_days,
        "readiness": ready["score"],
        "paces": st["paces"] and {k: (v if isinstance(v, (int, float)) else list(v)) for k, v in st["paces"].items()},
        "e1rm": {k: v and round(v, 1) for k, v in st["e1rm"].items()},
        "principles": [
            "At most one extra training day and ~10% more time than your last 4 weeks, so the load spike stays safe.",
            "Never two hard days in a row.",
            "Weights are set from your own estimated 1RM, leaving 2 reps in reserve. Add 2.5 kg when every set feels easy.",
            "Paces come from your VDOT and heart-rate zones from your threshold heart rate.",
        ],
    }


def plan_ics(p):
    """The plan as an iCalendar file (all-day events), so it shows up in any calendar app."""
    stamp = datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    esc = lambda s: s.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Zmena//Coach//EN", "CALSCALE:GREGORIAN"]
    for d in p["days"]:
        if d["kind"] in ("rest", "done"):
            continue
        day = d["date"].replace("-", "")
        nxt = (date.fromisoformat(d["date"]) + timedelta(days=1)).isoformat().replace("-", "")
        desc = "\n".join(f"• {s}" for s in d["steps"]) + f"\n\nWhy: {d['why']}"
        lines += ["BEGIN:VEVENT", f"UID:zmena-{day}-{d['kind']}@zmena.local", f"DTSTAMP:{stamp}",
                  f"DTSTART;VALUE=DATE:{day}", f"DTEND;VALUE=DATE:{nxt}",
                  f"SUMMARY:{esc(d['title'])} ({d['minutes']} min)", f"DESCRIPTION:{esc(desc)}", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


# ---------------------------------------------------------------- weekly report


def _end(d):
    return int(datetime.combine(d, datetime.max.time()).timestamp())


def weekly_report(conn):
    """Last complete Monday-Sunday week compared with the four before it."""
    ctx = _ctx(conn)
    today = date.today()
    mon = today - timedelta(days=today.weekday() + 7)
    sun = mon + timedelta(days=6)
    t0, t1 = _end(mon - timedelta(days=1)), _end(sun)
    rows = conn.execute(
        "SELECT a.id, a.start_time_t, a.sport, a.sub_sport, COALESCE(a.moving_s, a.elapsed_s) d, m.load FROM activities a "
        "LEFT JOIN activity_metrics m ON m.activity_id=a.id WHERE a.start_time_t BETWEEN ? AND ?", (t0 - 28 * DAY, t1)).fetchall()
    week = [r for r in rows if r[1] > t0]
    before = [r for r in rows if r[1] <= t0]
    train = lambda rs: [r for r in rs if (r[3] or "") != "breathing"]
    hours = sum(r[4] or 0 for r in train(week)) / 3600
    hours_avg = sum(r[4] or 0 for r in train(before)) / 3600 / 4
    load_w = sum(r[5] or 0 for r in week)
    load_avg = sum(r[5] or 0 for r in before) / 4
    days = len({local_date(r[1]) for r in train(week)})

    then, now_ = shape(conn, t0, ctx), shape(conn, t1, ctx)
    shape_changes = [{"axis": k, "label": LABELS[k], "from": then[k]["score"], "to": now_[k]["score"],
                      "change": now_[k]["score"] - then[k]["score"]}
                     for k in now_ if now_[k]["score"] is not None and then[k]["score"] is not None
                     and now_[k]["score"] != then[k]["score"]]
    shape_changes.sort(key=lambda x: -abs(x["change"]))

    sk0 = {s["id"]: s for s in skills(conn, "hybrid", ctx, t0)}
    unlocked = [{"name": s["name"], "level": s["level"]} for s in skills(conn, "hybrid", ctx, t1)
                if s["level"] > sk0[s["id"]]["level"]]

    prs = []
    for dist, label in ((1000, "1 km"), (1609.34, "1 mile"), (5000, "5 km"), (10000, "10 km"), (21097.5, "Half marathon")):
        b = conn.execute("SELECT MIN(b.time_s), b.activity_id FROM best_efforts b JOIN activities a ON a.id=b.activity_id "
                         "WHERE abs(b.distance_m-?)<0.5 AND a.start_time_t BETWEEN ? AND ?", (dist, t0, t1)).fetchone()
        prev = conn.execute("SELECT MIN(b.time_s) FROM best_efforts b JOIN activities a ON a.id=b.activity_id "
                            "WHERE abs(b.distance_m-?)<0.5 AND a.start_time_t <= ?", (dist, t0)).fetchone()[0]
        if b[0] and (prev is None or b[0] < prev):
            prs.append({"what": label, "time_s": b[0], "previous_s": prev, "activity_id": b[1]})
    for key, name in (("squat", "Squat"), ("bench_press", "Bench press"), ("deadlift", "Deadlift")):
        w = lift_e1rm(conn, key, t0, t1, ctx["weight_kg"])
        prev = lift_e1rm(conn, key, 0, t0, ctx["weight_kg"])
        if w and (prev is None or w > prev + 0.5):
            prs.append({"what": f"{name} (est. 1RM)", "kg": round(w, 1), "previous_kg": prev and round(prev, 1)})

    # one-line verdict
    if not week:
        verdict = "No training last week. One short session this week restarts the habit."
    elif hours > hours_avg * 1.3 and hours_avg > 0:
        verdict = f"A big week: {hours:.1f} h, {hours / hours_avg - 1:.0%} above your usual. Keep this week steady."
    elif days >= 3:
        verdict = f"A solid week: {days} training days and {hours:.1f} h."
    else:
        verdict = f"A light week: {days} training day{'s' if days != 1 else ''}. Aim for 3 or more this week."
    return {
        "week_start": mon.isoformat(), "week_end": sun.isoformat(), "verdict": verdict,
        "sessions": len(train(week)), "breathwork": len(week) - len(train(week)), "days": days,
        "hours": round(hours, 1), "hours_avg": round(hours_avg, 1), "load": round(load_w), "load_avg": round(load_avg),
        "shape_changes": shape_changes, "unlocked": unlocked, "prs": prs,
    }
