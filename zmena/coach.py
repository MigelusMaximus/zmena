"""Coach mode: a rolling 7-day training plan and a weekly report.

The plan is rule-based and explains every choice. The rules come from well-supported training principles:
  * progressive overload with small steps: at most +1 training day and ~+10% time per week (ACWR stays < 1.3)
  * hard/easy: no two hard sessions on consecutive days (Seiler; Foster's monotony)
  * the quality slot goes to the athlete's biggest gap (goal shape, else the weakest scored axis)
  * loads come from the athlete's own e1RM at 2 reps in reserve (RIR autoregulation, Zourdos 2016)
  * run intensities come from Daniels' VDOT paces and Friel's LTHR heart-rate zones
  * low readiness today moves hard work later in the week
  * a deload week every 4-6 build weeks, sooner when fatigue shows: same weights, ~40% fewer sets (Bell et al. 2023)
  * no quality run within 48 h after heavy lower-body lifting (Doma & Deakin 2013: residual fatigue hurts run quality)
  * progression waits until you complete most of the current plan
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
    known = user_settings.load().get("lift_1rm", {})  # numbers the athlete knows beat our estimate
    e1_source = {k: "you" if known.get(k) else "estimated" for k in e1}
    e1.update({k: float(v) for k, v in known.items() if v})
    pull = conn.execute("SELECT MAX(s.reps) FROM sets s JOIN activities a ON a.id=s.activity_id WHERE s.exercise='pull_up' "
                        "AND s.set_type='active' AND a.start_time_t >= ?", (now - 180 * DAY,)).fetchone()[0]
    rows = conn.execute("SELECT start_time_t, COALESCE(moving_s, elapsed_s) d, sport, sub_sport FROM activities "
                        "WHERE start_time_t >= ? AND COALESCE(sub_sport,'') != 'breathing'", (now - 28 * DAY,)).fetchall()
    days4 = {local_date(r[0]) for r in rows}
    recent = conn.execute(
        "SELECT a.start_time_t, a.sport, a.sub_sport, m.load FROM activities a LEFT JOIN activity_metrics m ON m.activity_id=a.id "
        "WHERE a.start_time_t >= ? AND COALESCE(a.sub_sport,'') != 'breathing' ORDER BY a.start_time_t", (now - 3 * DAY,)).fetchall()
    rated = user_settings.load_rpe()
    lift_rpe = []
    for r in conn.execute("SELECT file_hash, rpe FROM activities WHERE sub_sport='strength_training' AND start_time_t >= ? "
                          "ORDER BY start_time_t DESC LIMIT 3", (now - 21 * DAY,)):
        v = rated.get(r["file_hash"]) or r["rpe"]
        if v:
            lift_rpe.append(v)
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
        "e1rm": e1, "e1rm_source": e1_source, "pull_max": pull, "avg_days": len(days4) / 4, "sessions_28d": len(rows),
        "avg_min": sum(r[1] or 0 for r in rows) / 60 / 4, "recent": recent,
        "trained_today": any(local_date(r[0]) == date.today().isoformat() for r in recent),
        "priority": priority, "gaps": gaps, "lift_rpe": lift_rpe,
    }


# ---------------------------------------------------------------- session builders


WARMUP = "Warm up: 5 min easy cardio, then 2–3 lighter ramp-up sets before the first lift"
REST = "Rest 2–3 min between heavy sets, 60–90 s on accessories"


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


def build_session(kind, st, scale=1.0, deload=False):
    p, pull = st["paces"], st["pull_max"]
    pull_reps = max(3, round((pull or 6) * 0.6))
    easy = f"{_pace(p['easy'][0])}–{_pace(p['easy'][1])}" if p else "conversation pace"
    vol = 0.65 if deload else 1.0
    m = lambda x: int(round(x * scale * vol / 5) * 5)
    n = (lambda k: max(1, round(k * 0.6))) if deload else (lambda k: k)  # deload: ~40% fewer sets and reps
    S = {
        "lower": dict(title="Strength: lower body", hard=True, minutes=m(50), axis="strength", sport="strength",
                      steps=[WARMUP, _lift(st, "squat", "Squat", n(4), 5), _lift(st, "deadlift", "Deadlift", n(3), 5),
                             f"Bulgarian split squat {n(3)} × 8 per leg", f"Hanging knee raise {n(3)} × 12", REST],
                      why="Heavy lower-body work is the biggest lever on strength and running durability." + _goal_note(st, "lift_squat")),
        "upper": dict(title="Strength: upper body", hard=True, minutes=m(50), axis="strength", sport="strength",
                      steps=[WARMUP, _lift(st, "bench_press", "Bench press", n(4), 6), f"Pull-ups {n(4)} × {pull_reps}",
                             f"Overhead press {n(3)} × 8, 2 reps in reserve", f"Chest-supported row {n(3)} × 10", f"Lateral raise {n(3)} × 15", REST],
                      why="Pressing and pulling in one session keeps shoulders balanced." + _goal_note(st, "lift_bench_press")),
        "full": dict(title="Strength: full body", hard=True, minutes=m(55), axis="strength", sport="strength",
                     steps=[WARMUP, _lift(st, "squat", "Squat", n(3), 5), _lift(st, "bench_press", "Bench press", n(3), 5),
                            _lift(st, "deadlift", "Deadlift", n(2), 5), f"Pull-ups {n(3)} × {pull_reps}", REST],
                     why="Full-body sessions hit every main lift twice a week, even on a 3-day plan."),
        "full_b": dict(title="Strength: full body B", hard=True, minutes=m(55), axis="strength", sport="strength",
                       steps=[WARMUP, _lift(st, "deadlift", "Deadlift", n(3), 5), _lift(st, "squat", "Squat", n(3), 8),
                              f"Overhead press {n(3)} × 6, 2 reps in reserve", f"Pull-ups {n(3)} × {pull_reps}", f"Dumbbell row {n(3)} × 10", REST],
                       why="Same muscles as session A with a different stimulus: heavier pulls, higher-rep squats."),
        "threshold": dict(title="Threshold run", hard=True, minutes=m(45), axis="speed", sport="running",
                          steps=["10 min easy", f"{n(3)} × 8 min at {_pace(p['threshold']) if p else 'comfortably hard'} "
                                 f"(HR {_hr(st, 4)}), 2 min easy jog between", "10 min easy"],
                          why="Threshold runs raise the pace you can hold for an hour: the fastest way to turn engine into speed."
                              + _goal_note(st, "run_5k")),
        "intervals": dict(title="VO₂max intervals", hard=True, minutes=m(45), axis="engine", sport="running",
                          steps=["12 min easy with 4 short strides", f"{n(5)} × 3 min at {_pace(p['interval']) if p else 'hard, 5 km effort'} "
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
    out = {"kind": kind, **S[kind]}
    if deload:
        out["deload"] = True
        out["why"] = "Deload week: same weights and paces, about 40% less volume, so fatigue drops and fitness shows. " + out["why"]
    return out


TEMPLATES = {  # focus -> training days -> session kinds in priority order (first = most important)
    "hybrid": {3: ["full", "Q", "full"], 4: ["lower", "Q", "upper", "long"], 5: ["lower", "Q", "upper", "easy", "long"]},
    "running": {3: ["Q", "easy", "long"], 4: ["Q", "easy", "full", "long"], 5: ["Q", "easy", "full", "easy", "long"]},
    "strength": {3: ["lower", "upper", "full"], 4: ["lower", "upper", "zone2", "full"], 5: ["lower", "upper", "zone2", "full", "zone2"]},
}


# ---------------------------------------------------------------- plan


LOWER_KINDS = ("lower", "full", "full_b")
QUALITY_RUNS = ("threshold", "intervals", "long")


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
            # interference: heavy legs impair run quality for ~48 h, so keep lower body off the 2 days before a key run
            legs = {d for d, s in zip(combo, perm) if s["kind"] in LOWER_KINDS}
            cost += sum(1.5 * (d - timedelta(days=1) in legs) + 0.75 * (d - timedelta(days=2) in legs)
                        for d, s in zip(combo, perm) if s["kind"] in QUALITY_RUNS)
            # two key runs on consecutive days (a long run then threshold) stack running fatigue the same way
            runs = {d for d, s in zip(combo, perm) if s["kind"] in QUALITY_RUNS}
            cost += 1.5 * sum(1 for d in runs if d + timedelta(days=1) in runs)
            if best_cost is None or cost < best_cost:
                best, best_cost = dict(zip(combo, perm)), cost
    return best, []


# ---------------------------------------------------------------- plan memory (outside the DB: rebuilds keep it)

PLANS_PATH = user_settings.DATA_DIR / "plans.json"
OFF_KINDS = ("rest", "done", "unavailable")
STRENGTH_KINDS = ("lower", "upper", "full", "full_b")
RUN_KINDS = ("threshold", "intervals", "easy", "long")


def _load_plans():
    """Plan history. A file that can't be parsed is set aside (never overwritten), so history isn't lost."""
    data = user_settings.read_json(PLANS_PATH)
    if not isinstance(data.get("snapshots"), dict):
        data["snapshots"] = {}
    return data


def _save_snapshot(days):
    """Keep what the plan said each day. Today's entry is frozen at its first save, so later syncs
    mark it done instead of silently replacing it."""
    with user_settings.LOCK:
        store = _load_plans()
        today = date.today().isoformat()
        if store["snapshots"].get(today) == days:
            return
        store["snapshots"][today] = days
        cutoff = (date.today() - timedelta(days=120)).isoformat()
        store["snapshots"] = {k: v for k, v in store["snapshots"].items() if k >= cutoff}
        user_settings.write_json(PLANS_PATH, store)


def planned_for(d: str, store=None):
    """What the plan said for date d: the entry from the latest snapshot made on or before d."""
    store = store or _load_plans()
    gens = [g for g in store["snapshots"] if g <= d]
    for g in sorted(gens, reverse=True):
        e = next((x for x in store["snapshots"][g] if x["date"] == d), None)
        if e:
            return e
    return None


def set_day(d: str, action: str):
    """Per-day override: 'unavailable', 'done' (trained without the watch) or 'clear'."""
    if action not in ("unavailable", "done", "clear"):
        raise ValueError("action must be unavailable, done or clear")
    date.fromisoformat(d)
    with user_settings.LOCK:
        s = user_settings.load()
        ov = s.get("day_overrides", {})
        if action == "clear":
            ov.pop(d, None)
        else:
            ov[d] = action
        cutoff = (date.today() - timedelta(days=60)).isoformat()
        s["day_overrides"] = {k: v for k, v in ov.items() if k >= cutoff}
        # an override today unfreezes today's entry so the plan can react
        store = _load_plans()
        if d == date.today().isoformat() and d in store["snapshots"]:
            del store["snapshots"][d]
            user_settings.write_json(PLANS_PATH, store)
        user_settings.save(s)
    return s["day_overrides"]


DELOAD_AFTER, DELOAD_EARLY = 5, 3  # build weeks before a planned deload / before an early one when fatigued


def _build_weeks(conn, today, since=None):
    """Consecutive completed Monday-Sunday weeks with 3+ training days, counting back from last week.
    A light week or the last deload ends the streak."""
    mon = today - timedelta(days=today.weekday())
    streak = 0
    for k in range(1, 13):
        w0 = mon - timedelta(weeks=k)
        if since and w0 <= since:  # only whole weeks after the last deload count
            break
        t0 = datetime.combine(w0, datetime.min.time()).timestamp()
        rows = conn.execute("SELECT start_time_t FROM activities WHERE start_time_t >= ? AND start_time_t < ? "
                            "AND COALESCE(sub_sport,'') != 'breathing'", (t0, t0 + 7 * DAY)).fetchall()
        if len({local_date(r[0]) for r in rows}) < 3:
            break
        streak += 1
    return streak


def _last_deload_end():
    d = _load_plans().get("deload")
    return date.fromisoformat(d["end"]) if d else None


def _deload(conn, st, today, signals):
    """The current deload window, starting one if it's due. Kept in plans.json so it holds for the whole week."""
    store = _load_plans()
    d = store.get("deload")
    if d and d["start"] <= today.isoformat() <= d["end"] and not d.get("skipped"):
        return d
    if st["sessions_28d"] == 0:
        return None
    since = _last_deload_end()
    weeks = _build_weeks(conn, today, since)
    if weeks >= DELOAD_AFTER:
        why = f"You've trained {weeks} weeks in a row."
    elif weeks >= DELOAD_EARLY and signals:
        why = f"You've trained {weeks} weeks in a row and {signals[0]}."
    else:
        return None
    d = {"start": today.isoformat(), "end": (today + timedelta(days=6)).isoformat(), "weeks": weeks, "why": why}
    with user_settings.LOCK:  # re-read: another request may have saved the plan meanwhile
        store = _load_plans()
        store["deload"] = d
        user_settings.write_json(PLANS_PATH, store)
    return d


def skip_deload():
    """The athlete feels fresh: end the current deload. The build-week count restarts from today."""
    with user_settings.LOCK:
        store = _load_plans()
        d = store.get("deload")
        if not d or d.get("skipped"):
            raise ValueError("no deload to skip")
        d.update(skipped=True, end=(date.today() - timedelta(days=1)).isoformat())
        store["snapshots"].pop(date.today().isoformat(), None)  # let today's session go back to full volume
        user_settings.write_json(PLANS_PATH, store)
    return d


RECOVERY_IDEA = {"sauna": "sauna, 15–20 min, and drink to replace the sweat", "mobility": "10–15 min mobility or yoga",
                 "soft_tissue": "5–10 min foam rolling"}


def _recovery_habits(conn, today):
    """Recovery practices you've used at least twice in 4 weeks (your log and the watch), so the plan suggests yours."""
    from . import recovery
    since = (today - timedelta(days=28)).isoformat()
    n = {}
    for e in recovery.log_entries(since):
        n[e["kind"]] = n.get(e["kind"], 0) + 1
    for _, k, _, _ in recovery.watch_sessions(conn, since):
        n[k] = n.get(k, 0) + 1
    return {k for k, c in n.items() if c >= 2}


def plan(conn):
    st = _state(conn)
    s_all = user_settings.load()
    overrides = s_all.get("day_overrides", {})
    away = set(s_all.get("unavailable_weekdays", []))
    today_iso = date.today().isoformat()
    if overrides.get(today_iso) == "done":
        st["trained_today"] = True
    frozen = None
    if today_iso not in overrides:
        snap = _load_plans()["snapshots"].get(today_iso)
        frozen = next((x for x in snap if x["date"] == today_iso), None) if snap else None
    ready, load = st["readiness"], st["load"]
    acwr = load["acwr"][-1] if load.get("acwr") else None
    rec = st["axes"]["recovery"]
    rec_low = rec["score"] is not None and rec["score"] < 45 and rec["confidence"] != "low"
    hold = (acwr and acwr > 1.3) or rec_low or (ready["score"] is not None and ready["score"] < 45)
    today = date.today()

    signals = []  # fatigue signs that can bring a deload forward
    if ready["score"] is not None and ready["score"] < 55:
        signals.append(f"readiness is low ({ready['score']})")
    if rec_low:
        signals.append("your recovery score is low")
    if acwr and acwr > 1.3:
        signals.append(f"a load spike (acute:chronic {acwr:.2f})")
    if len(st["lift_rpe"]) >= 2 and statistics.mean(st["lift_rpe"]) >= 9:
        signals.append("your last lifts felt near-maximal")
    deload = _deload(conn, st, today, signals)
    in_deload = (lambda d: deload and deload["start"] <= d.isoformat() <= deload["end"]) if deload else (lambda d: False)

    # progression waits until most of last week's plan got done
    monday = (today - timedelta(days=today.weekday())).isoformat()
    last_wk = next((w for w in reversed(adherence(conn, 14)["weeks"]) if w["week"] < monday and w["planned"] >= 2), None)
    low_adh = last_wk is not None and last_wk["pct"] is not None and last_wk["pct"] < 60

    # training days: one more than you've been doing (max 5), never fewer than 3
    avg = st["avg_days"]
    n_days = max(3, min(5, round(avg) + (0 if hold or low_adh or deload else 1)))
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
    # nothing in 4 weeks (new user or long break): a gentle starter week, never intervals on day one
    starter = st["sessions_28d"] == 0
    if starter:
        n_days, kinds, deload = 3, ["full", "zone2", "full"], None
        in_deload = lambda d: False
    if kinds.count("full") > 1:  # repeated full-body days alternate A / B
        i = len(kinds) - 1 - kinds[::-1].index("full")
        kinds[i] = "full_b"
    if frozen and frozen["kind"] in kinds:  # today's session is already fixed: plan the rest around it
        kinds.remove(frozen["kind"])

    # time budget: about +10% on your recent weekly training time; consistency gap = shorter sessions
    scale = 0.85 if pr == "consistency" else 1.15 if pr == "volume" else 1.0
    if starter:
        scale = 0.7
    sessions = [build_session(k, st, scale) for k in kinds]
    budget = max(150, st["avg_min"] * 1.1 if st["avg_min"] else 180)
    total = sum(s["minutes"] for s in sessions)
    if total > budget * 1.25 and not hold:
        scale *= budget * 1.25 / total
        sessions = [build_session(k, st, scale) for k in kinds]

    # placement: try every way to put the sessions on the next 7 days; reject back-to-back hard days
    # (your real recent sessions count) and hard work today if readiness is low; keep the most even spacing
    days = [today + timedelta(days=i) for i in range(7)]
    blocked = {today} if st["trained_today"] or frozen else set()
    unavailable = {d for d in days if overrides.get(d.isoformat()) == "unavailable" or d.weekday() in away}
    blocked |= unavailable
    low_today = ready["score"] is not None and ready["score"] < 55
    hard_hist = {date.fromisoformat(local_date(r[0])) for r in st["recent"]
                 if (r["load"] or 0) >= 40 or r["sub_sport"] == "strength_training"}
    if frozen and frozen.get("hard"):
        hard_hist.add(today)
    last_train = max((date.fromisoformat(local_date(r[0])) for r in st["recent"]), default=None)
    if frozen and frozen["kind"] not in OFF_KINDS:
        last_train = today
    free = [d for d in days if d not in blocked]
    notes = []
    while len(sessions) > len(free) and sessions:
        dropped = sessions.pop()
        notes.append(f"Only {len(free)} free day{'s' if len(free) != 1 else ''} this week, so “{dropped['title']}” was left out.")
    schedule, _ = _place(sessions, free, hard_hist, last_train, today if low_today else None) if sessions else ({}, [])
    while schedule is None and len(sessions) > 1:
        dropped = sessions.pop()  # least important session goes first
        notes.append(f"No room for “{dropped['title']}” without two hard days in a row, so it was left out this week.")
        schedule, _ = _place(sessions, free, hard_hist, last_train, today if low_today else None)
    schedule = {d: (build_session(s["kind"], st, scale, deload=True) if in_deload(d) else s)
                for d, s in (schedule or {}).items()}
    if low_adh:
        notes.append(f"You completed {last_wk['pct']}% of last week's plan, so this week keeps the same number of days. "
                     "A plan you finish beats a bigger one you don't.")
    if low_today and not st["trained_today"]:
        notes.append(f"Readiness is {ready['score']} today, so no hard session is planned for today.")
    missed = [r for r in adherence(conn, 4)["days"] if r["status"] == "missed"]
    if missed:
        m = missed[-1]
        notes.append(f"You missed “{m['planned']['title']}” on {WEEKDAYS[date.fromisoformat(m['date']).weekday()]}. "
                     "No need to make it up: the plan below already accounts for it.")
    habits = _recovery_habits(conn, today)
    out_days = []
    for d in days:
        s = schedule.get(d)
        if d == today and frozen:
            entry = {k: v for k, v in frozen.items() if k not in ("date", "weekday")}
        elif d in unavailable:
            entry = {"kind": "unavailable", "title": "Not available", "hard": False, "minutes": 0, "steps": [],
                     "why": "You can't train this day, so the week is planned around it."}
        elif d in blocked:
            entry = {"kind": "done", "title": "Already trained today", "hard": False, "minutes": 0,
                     "steps": ["Optional: 10 min breathwork or an easy walk this evening"], "why": "Recovery is part of the plan."}
        elif s:
            entry = s
            if "cold" in habits and s["kind"] in STRENGTH_KINDS:  # Roberts et al. 2015: regular cold after lifting blunts gains
                entry = {**s, "steps": s["steps"] + ["Finish without the cold plunge if muscle is the goal: save it for a run or rest day"]}
        else:
            extra = [f"Optional: {RECOVERY_IDEA[k]}" for k in ("sauna", "mobility", "soft_tissue") if k in habits]
            steps = ["Walk 20–30 min"] + (extra[:2] or ["Optional: 10 min breathwork or mobility"])
            nxt = schedule.get(d + timedelta(days=1))
            if pr in ("speed", "engine") and st["focus"] != "strength" and not starter and not (nxt and nxt["hard"]):
                steps.append("Optional: 20–30 min very easy jog. Extra easy running is the cheapest way to build your engine")
            entry = {"kind": "rest", "title": "Rest day", "hard": False, "minutes": 0, "steps": steps,
                     "why": "Adaptation happens between sessions."}
        out_days.append({"date": d.isoformat(), "weekday": WEEKDAYS[d.weekday()], **entry})

    _save_snapshot(out_days)
    planned_min = sum(x["minutes"] for x in out_days)
    theme = {
        "speed": "Turn your engine into speed", "engine": "Build a bigger engine", "strength": "Get stronger",
        "volume": "Build your training volume", "consistency": "Rebuild consistency: short sessions you'll actually keep",
        "recovery": "Absorb training: recovery first",
    }[pr]
    if deload:
        theme = "Deload week: let the work show"
        reason = (f"{deload['why']} This week keeps the same weights and paces with about 40% less volume, so fatigue drops and the "
                  "fitness you've built comes through. Planned deloads every 4–6 weeks are standard practice.")
    if starter:
        theme = "Start here: three easy sessions"
        reason = ("No training in the last 4 weeks, so this week is gentle on purpose: learn the lifts, "
                  "build the habit, then Zmena starts progressing you.")
    elif deload:
        pass
    elif pr in st["gaps"] and st["gaps"][pr] > 0:
        reason = f"{LABELS[pr]} is your biggest gap to your goal shape ({st['axes'][pr]['score']} vs {st['goal_shape'][pr]})."
    elif st["axes"][pr]["score"] is not None:
        reason = f"{LABELS[pr]} is your lowest score ({st['axes'][pr]['score']})."
    else:
        reason = "Zmena doesn't have enough data on you yet, so the first goal is a steady routine."
    return {
        "focus": st["focus"], "priority": pr, "theme": theme, "reason": reason,
        "training_days": sum(1 for x in out_days if x["kind"] not in OFF_KINDS),
        "unavailable_weekdays": sorted(away), "overrides": {k: v for k, v in overrides.items() if k >= today_iso},
        "recent_days": round(avg, 1), "planned_min": planned_min, "recent_min": round(st["avg_min"]),
        "hold": bool(hold), "notes": notes, "days": out_days,
        "readiness": ready["score"],
        "paces": st["paces"] and {k: (v if isinstance(v, (int, float)) else list(v)) for k, v in st["paces"].items()},
        "e1rm": {k: v and round(v, 1) for k, v in st["e1rm"].items()}, "e1rm_source": st["e1rm_source"], "starter": starter,
        "deload": deload and {k: deload[k] for k in ("start", "end", "why", "weeks")},
        "build_weeks": _build_weeks(conn, today, _last_deload_end()),
        "principles": [
            "At most one extra training day and ~10% more time than your last 4 weeks, so the load spike stays safe.",
            "Never two hard days in a row, and no key run within 48 h of heavy leg work.",
            "A lighter deload week after 4–6 hard weeks, sooner if you show signs of fatigue.",
            "Weights are set from your own estimated 1RM, leaving 2 reps in reserve. Add 2.5 kg when every set feels easy.",
            "Paces come from your VDOT and heart-rate zones from your threshold heart rate.",
        ],
    }


def plan_ics(p):
    """The plan as an iCalendar file (all-day events), so it shows up in any calendar app."""
    from datetime import timezone
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    esc = lambda s: s.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Zmena//Coach//EN", "CALSCALE:GREGORIAN"]
    for d in p["days"]:
        if d["kind"] in OFF_KINDS:
            continue
        day = d["date"].replace("-", "")
        nxt = (date.fromisoformat(d["date"]) + timedelta(days=1)).isoformat().replace("-", "")
        desc = "\n".join(f"• {s}" for s in d["steps"]) + f"\n\nWhy: {d['why']}"
        lines += ["BEGIN:VEVENT", f"UID:zmena-{day}-{d['kind']}@zmena.local", f"DTSTAMP:{stamp}",
                  f"DTSTART;VALUE=DATE:{day}", f"DTEND;VALUE=DATE:{nxt}",
                  f"SUMMARY:{esc(d['title'])}{' (deload)' if d.get('deload') else ''} ({d['minutes']} min)", f"DESCRIPTION:{esc(desc)}", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


# ---------------------------------------------------------------- adherence: plan vs what you did

CARDIO = ("running", "cycling", "rowing", "swimming", "jump_rope", "training", "fitness_equipment", "e_biking")


def _category(a):
    """Which planned kinds an activity can fulfil."""
    sub, sport = a["sub_sport"] or "", a["sport"] or ""
    if sub == "breathing":
        return None
    if sub == "strength_training":
        return "strength"
    if sport == "running":
        return "run"
    if sport in CARDIO or sub in ("cardio_training", "indoor_rowing", "indoor_cycling"):
        return "cardio"
    return "other"


def _fits(kind, cat):
    if kind in STRENGTH_KINDS:
        return cat == "strength"
    if kind in RUN_KINDS:
        return cat == "run"
    if kind == "zone2":
        return cat in ("run", "cardio")
    return False


def _quality(entry, acts):
    """'full' if the session was done roughly as planned, else 'partial' with a reason."""
    minutes = sum((a["dur"] or 0) for a in acts) / 60
    if entry["kind"] in ("threshold", "intervals"):
        hard_min = sum((a["z4"] or 0) + (a["z5"] or 0) for a in acts) / 60
        if hard_min < 8:
            return "partial", f"done, but only {hard_min:.0f} min was hard (zone 4–5)"
    if entry.get("minutes") and minutes < 0.6 * entry["minutes"]:
        return "partial", f"done, but shorter ({minutes:.0f} of {entry['minutes']} min)"
    return "full", f"{minutes:.0f} min"


def adherence(conn, days=28):
    """Day-by-day comparison of plan and reality. Statuses: done, partial, moved, swapped, missed, rest, extra,
    unavailable, today (still to do), no_plan (before Zmena planned for you)."""
    store = _load_plans()
    overrides = user_settings.load().get("day_overrides", {})
    today = date.today()
    start = today - timedelta(days=days - 1)
    rows = conn.execute(
        "SELECT a.id, a.start_time_t, a.sport, a.sub_sport, COALESCE(a.moving_s, a.elapsed_s) dur, m.z4_s z4, m.z5_s z5 "
        "FROM activities a LEFT JOIN activity_metrics m ON m.activity_id=a.id WHERE a.start_time_t >= ? ORDER BY a.start_time_t",
        (datetime.combine(start - timedelta(days=1), datetime.min.time()).timestamp(),)).fetchall()
    acts = {}
    for r in rows:
        cat = _category(r)
        if cat:
            acts.setdefault(local_date(r["start_time_t"]), []).append({**dict(r), "cat": cat})
    used = set()
    out = {}
    dates = [start + timedelta(days=i) for i in range(days)]
    # pass 1: same-day matches
    for d in dates:
        iso = d.isoformat()
        e = planned_for(iso, store)
        day_acts = acts.get(iso, [])
        rec = {"date": iso, "planned": e and {"kind": e["kind"], "title": e["title"], "minutes": e.get("minutes")},
               "activities": [{"id": a["id"], "cat": a["cat"], "min": round((a["dur"] or 0) / 60)} for a in day_acts]}
        if overrides.get(iso) == "unavailable":
            rec.update(status="unavailable", note="marked unavailable")
        elif e is None:
            rec.update(status="no_plan", note="before your first plan" if not day_acts else "trained (no plan yet)")
        elif e["kind"] in OFF_KINDS:
            if e["kind"] == "unavailable":
                rec.update(status="unavailable", note="marked unavailable")
            elif e["kind"] == "done":
                rec.update(status="done", note="trained before the plan was made")
            elif day_acts and any(a["cat"] in ("strength", "run", "cardio") for a in day_acts):
                rec.update(status="extra", note="trained on a rest day")
            else:
                rec.update(status="rest", note="rested as planned")
        else:
            match = [a for a in day_acts if _fits(e["kind"], a["cat"])]
            if overrides.get(iso) == "done":
                rec.update(status="done", note="marked done (no watch)")
            elif match:
                used.update(a["id"] for a in match)
                q, note = _quality(e, match)
                rec.update(status="done" if q == "full" else "partial", note=note)
            else:
                rec.update(status="pending")
        out[iso] = rec
    # pass 2: unmatched sessions done a day early or late count as moved
    for iso, rec in out.items():
        if rec["status"] != "pending":
            continue
        d = date.fromisoformat(iso)
        kind = rec["planned"]["kind"]
        for nd in (d - timedelta(days=1), d + timedelta(days=1)):
            cand = [a for a in acts.get(nd.isoformat(), []) if a["id"] not in used and _fits(kind, a["cat"])]
            if cand and nd <= today:
                used.update(a["id"] for a in cand)
                rec.update(status="moved", note=f"done on {WEEKDAYS[nd.weekday()]} instead")
                other = out.get(nd.isoformat())
                if other and other["status"] == "extra":
                    other.update(status="rest", note="took a moved session")
                break
        else:
            other_work = [a for a in acts.get(iso, []) if a["id"] not in used and a["cat"] in ("strength", "run", "cardio")]
            names = {"strength": "strength", "run": "a run", "cardio": "cardio"}
            if other_work:
                used.update(a["id"] for a in other_work)
                rec.update(status="swapped", note=f"did {names[other_work[0]['cat']]} instead")
            else:
                rec.update(status="today" if d == today else "missed",
                           note="still to do" if d == today else "not done")
    days_out = [out[d.isoformat()] for d in dates]

    # weekly summaries (Monday-Sunday), counting only days that had a planned session
    weeks = {}
    for r in days_out:
        d = date.fromisoformat(r["date"])
        wk = (d - timedelta(days=d.weekday())).isoformat()
        w = weeks.setdefault(wk, {"week": wk, "planned": 0, "done": 0.0, "missed": 0, "extra": 0})
        if r["status"] in ("done", "partial", "moved", "swapped", "missed"):
            w["planned"] += 1
            w["done"] += {"done": 1, "moved": 1, "partial": 0.5, "swapped": 0.5}.get(r["status"], 0)
            w["missed"] += r["status"] == "missed"
        w["extra"] += r["status"] == "extra"
    for w in weeks.values():
        w["pct"] = round(100 * w["done"] / w["planned"]) if w["planned"] else None
    planned = sum(w["planned"] for w in weeks.values())
    done = sum(w["done"] for w in weeks.values())
    return {"days": days_out, "weeks": sorted(weeks.values(), key=lambda w: w["week"]),
            "pct": round(100 * done / planned) if planned else None, "planned": planned,
            "first_plan": min(store["snapshots"]) if store["snapshots"] else None}


# ---------------------------------------------------------------- weekly report


def _end(d):
    return int(datetime.combine(d, datetime.max.time()).timestamp())


def period_records(conn, ctx, t0, t1):
    """Personal records set between t0 and t1: best efforts beaten, and estimated 1RMs above anything before t0."""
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

    return prs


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

    prs = period_records(conn, ctx, t0, t1)

    # one-line verdict
    if not week:
        verdict = "No training last week. One short session this week restarts the habit."
    elif hours > hours_avg * 1.3 and hours_avg > 0:
        verdict = f"A big week: {hours:.1f} h, {hours / hours_avg - 1:.0%} above your usual. Keep this week steady."
    elif days >= 3:
        verdict = f"A solid week: {days} training days and {hours:.1f} h."
    else:
        verdict = f"A light week: {days} training day{'s' if days != 1 else ''}. Aim for 3 or more this week."
    adh = next((w for w in adherence(conn, 21)["weeks"] if w["week"] == mon.isoformat()), None)
    if adh and adh["planned"]:
        verdict += f" You did {adh['done']:g} of {adh['planned']} planned sessions ({adh['pct']}%)."
    return {
        "week_start": mon.isoformat(), "week_end": sun.isoformat(), "verdict": verdict, "adherence": adh,
        "sessions": len(train(week)), "breathwork": len(week) - len(train(week)), "days": days,
        "hours": round(hours, 1), "hours_avg": round(hours_avg, 1), "load": round(load_w), "load_avg": round(load_avg),
        "shape_changes": shape_changes, "unlocked": unlocked, "prs": prs,
    }
