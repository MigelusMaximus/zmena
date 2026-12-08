"""Aggregations over time, shaped for the dashboard API (plain JSON-able dicts)."""

import math
import statistics
import time
from collections import defaultdict
from datetime import date, datetime, timedelta

from . import science as sci
from .analytics import STANDARD_DISTANCES, athlete_profile, current_vdot
from .fitutil import local_date

DIST_LABELS = {400: "400 m", 1000: "1 km", 1609.34: "1 mile", 3000: "3 km", 5000: "5 km",
               10000: "10 km", 15000: "15 km", 21097.5: "Half marathon", 30000: "30 km",
               42195: "Marathon"}


def _days(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def _activity_rows(conn):
    return conn.execute(
        "SELECT a.*, m.* FROM activities a LEFT JOIN activity_metrics m ON m.activity_id = a.id "
        "ORDER BY a.start_time_t").fetchall()


# ---------------------------------------------------------------- load / fitness


def daily_load(conn):
    rows = _activity_rows(conn)
    if not rows:
        return {"dates": []}
    load, glo = defaultdict(float), defaultdict(float)
    for r in rows:
        d = local_date(r["start_time_t"])
        load[d] += r["load"] or 0
        glo[d] += r["garmin_load"] or 0
    start = date.fromisoformat(min(load))
    dates = [d.isoformat() for d in _days(start, date.today())]
    series = [load.get(d, 0.0) for d in dates]
    gseries = [glo.get(d, 0.0) for d in dates]
    ctl, atl = sci.ewma(series, 42), sci.ewma(series, 7)
    tsb = [0.0] + [c - a for c, a in zip(ctl[:-1], atl[:-1])]  # form = yesterday's fitness - fatigue
    acute, chronic = sci.ewma_lambda(series, 7), sci.ewma_lambda(series, 28)
    acwr = [a / c if c > 1 else None for a, c in zip(acute, chronic)]
    garmin_acute = [sum(gseries[max(0, i - 6):i + 1]) for i in range(len(gseries))]
    r1 = lambda xs: [None if x is None else round(x, 1) for x in xs]
    return {"dates": dates, "load": r1(series), "ctl": r1(ctl), "atl": r1(atl), "tsb": r1(tsb),
            "acwr": [None if x is None else round(x, 2) for x in acwr],
            "garmin_load": r1(gseries), "garmin_acute_7d": r1(garmin_acute)}


def weekly(conn, weeks=26):
    rows = _activity_rows(conn)
    by_week = defaultdict(lambda: {"hours": defaultdict(float), "run_km": 0.0, "load": 0.0,
                                   "low_s": 0.0, "mid_s": 0.0, "high_s": 0.0, "sessions": 0,
                                   "daily": defaultdict(float)})
    for r in rows:
        d = datetime.fromtimestamp(r["start_time_t"]).date()
        monday = (d - timedelta(days=d.weekday())).isoformat()
        w = by_week[monday]
        sport = r["sub_sport"] if r["sport"] == "training" else r["sport"]
        w["hours"][sport or "other"] += (r["moving_s"] or 0) / 3600
        if r["sport"] == "running":
            w["run_km"] += (r["distance_m"] or 0) / 1000
        w["load"] += r["load"] or 0
        w["daily"][d.weekday()] += r["load"] or 0
        w["low_s"] += (r["z1_s"] or 0) + (r["z2_s"] or 0)
        w["mid_s"] += r["z3_s"] or 0
        w["high_s"] += (r["z4_s"] or 0) + (r["z5_s"] or 0)
        w["sessions"] += 1
    out = []
    today = date.today()
    for i in range(weeks - 1, -1, -1):
        monday = (today - timedelta(days=today.weekday() + 7 * i)).isoformat()
        w = by_week.get(monday)
        if not w:
            out.append({"week": monday, "hours": {}, "run_km": 0, "load": 0, "sessions": 0,
                        "low_s": 0, "mid_s": 0, "high_s": 0, "monotony": None, "strain": None})
            continue
        mono, strain = sci.monotony_strain([w["daily"].get(k, 0.0) for k in range(7)])
        out.append({"week": monday, "hours": {k: round(v, 2) for k, v in w["hours"].items()},
                    "run_km": round(w["run_km"], 1), "load": round(w["load"]), "sessions": w["sessions"],
                    "low_s": w["low_s"], "mid_s": w["mid_s"], "high_s": w["high_s"],
                    "monotony": round(mono, 2) if mono else None,
                    "strain": round(strain) if strain else None})
    return out


# ---------------------------------------------------------------- running


def running(conn):
    since90 = time.time() - 90 * 86400
    efforts = conn.execute(
        "SELECT b.distance_m, b.time_s, b.activity_id, a.start_time_t FROM best_efforts b "
        "JOIN activities a ON a.id = b.activity_id").fetchall()
    prs = []
    for dist in STANDARD_DISTANCES:
        es = [e for e in efforts if abs(e["distance_m"] - dist) < 0.5]
        if not es:
            continue
        best = min(es, key=lambda e: e["time_s"])
        recent = [e for e in es if e["start_time_t"] >= since90]
        rb = min(recent, key=lambda e: e["time_s"]) if recent else None
        prs.append({"label": DIST_LABELS[dist], "distance_m": dist,
                    "best": {"time_s": best["time_s"], "activity_id": best["activity_id"],
                             "date": local_date(best["start_time_t"])},
                    "recent": rb and {"time_s": rb["time_s"], "activity_id": rb["activity_id"],
                                      "date": local_date(rb["start_time_t"])}})

    vd, vd_src = current_vdot(conn)
    paces = sci.daniels_paces(vd) if vd else None
    predictions = []
    garmin = conn.execute("SELECT * FROM race_predictions ORDER BY t DESC LIMIT 1").fetchone()
    ref = None
    if efforts:  # Riegel from the best recent >=5 km effort (or any)
        pool = [e for e in efforts if e["distance_m"] >= 5000 and e["start_time_t"] >= since90] or \
               [e for e in efforts if e["distance_m"] >= 3000]
        if pool:
            ref = max(pool, key=lambda e: sci.vdot(e["distance_m"], e["time_s"]))
    for label, dist, gkey in (("5 km", 5000, "s5k"), ("10 km", 10000, "s10k"),
                              ("Half marathon", 21097.5, "s_half"), ("Marathon", 42195, "s_marathon")):
        predictions.append({
            "label": label,
            "vdot": sci.race_time(vd, dist) if vd else None,
            "riegel": sci.riegel(ref["time_s"], ref["distance_m"], dist) if ref else None,
            "garmin": garmin[gkey] if garmin else None,
        })

    # critical speed from the best effort per distance between 1 and 10 km (last 180 days)
    since180 = time.time() - 180 * 86400
    cs_pts = []
    for dist in (1000, 1609.34, 3000, 5000, 10000):
        es = [e for e in efforts if abs(e["distance_m"] - dist) < 0.5 and e["start_time_t"] >= since180]
        if es:
            b = min(es, key=lambda e: e["time_s"])
            cs_pts.append((dist, b["time_s"]))
    cs, dprime = sci.critical_speed(cs_pts)

    runs = conn.execute(
        "SELECT a.id, a.start_time_t, a.distance_m, a.moving_s, a.avg_speed, a.avg_hr, a.vo2max, "
        "a.avg_vert_osc_mm, a.avg_stance_ms, a.avg_step_len_mm, a.avg_vert_ratio, a.avg_power, "
        "a.aerobic_te, a.anaerobic_te, a.performance_condition, m.* FROM activities a "
        "JOIN activity_metrics m ON m.activity_id=a.id WHERE a.sport='running' AND a.distance_m > 500 "
        "ORDER BY a.start_time_t").fetchall()
    run_list = [{
        "id": r["id"], "date": local_date(r["start_time_t"]), "km": round(r["distance_m"] / 1000, 2),
        "moving_s": r["moving_s"], "speed": r["avg_speed"], "gap": r["gap_speed"], "ngp": r["ngp_speed"],
        "hr": r["avg_hr"], "ef": r["efficiency_factor"], "decoupling": r["decoupling_pct"],
        "cadence": r["cadence_spm"], "vo_mm": r["avg_vert_osc_mm"], "gct_ms": r["avg_stance_ms"],
        "step_mm": r["avg_step_len_mm"], "vr": r["avg_vert_ratio"], "power": r["avg_power"],
        "vo2max": r["vo2max"], "vdot": r["vdot"], "te": r["aerobic_te"], "ate": r["anaerobic_te"],
        "pc": r["performance_condition"], "rtss": r["rtss"], "if": r["intensity_factor"],
    } for r in runs]

    garmin_prs = [dict(r) for r in conn.execute("SELECT * FROM personal_records ORDER BY sport, kind, distance_m")]
    totals = [dict(r) for r in conn.execute("SELECT * FROM lifetime_totals")]
    return {"prs": prs, "garmin_prs": garmin_prs, "lifetime_totals": totals,
            "vdot": vd, "vdot_source": vd_src, "paces": paces, "predictions": predictions,
            "riegel_reference": ref and {"distance_m": ref["distance_m"], "time_s": ref["time_s"]},
            "critical_speed": cs, "d_prime": dprime, "cs_points": cs_pts, "runs": run_list}


# ---------------------------------------------------------------- strength


def strength(conn):
    rows = conn.execute(
        "SELECT s.*, a.start_time_t FROM sets s JOIN activities a ON a.id=s.activity_id "
        "WHERE s.set_type='active' ORDER BY a.start_time_t, s.idx").fetchall()
    ex = defaultdict(lambda: {"sets": 0, "reps": 0, "volume": 0.0, "best_e1rm": None,
                              "best_weight": None, "sessions": {}, "last": None})
    weekly_vol = defaultdict(float)
    weekly_sets = defaultdict(lambda: defaultdict(int))
    for r in rows:
        e = ex[r["exercise"]]
        reps, w = r["reps"] or 0, r["weight_kg"] or 0
        e["sets"] += 1
        e["reps"] += reps
        e["volume"] += reps * w
        d = local_date(r["start_time_t"])
        e["last"] = d
        est = sci.e1rm(w, reps) if reps <= 12 else None
        if est:
            e["best_e1rm"] = max(e["best_e1rm"] or 0, est)
            e["sessions"][d] = max(e["sessions"].get(d, 0), est)
        if w:
            e["best_weight"] = max(e["best_weight"] or 0, w)
        dd = date.fromisoformat(d)
        monday = (dd - timedelta(days=dd.weekday())).isoformat()
        weekly_vol[monday] += reps * w
        weekly_sets[monday][r["exercise"]] += 1
    exercises = sorted(({"name": k, **{kk: vv for kk, vv in v.items() if kk != "sessions"},
                         "e1rm_history": sorted(v["sessions"].items())} for k, v in ex.items()),
                       key=lambda x: -x["sets"])
    sessions = conn.execute(
        "SELECT a.id, a.start_time_t, a.moving_s, a.avg_hr, a.calories, m.volume_kg, m.total_reps, "
        "m.work_sets, m.load FROM activities a JOIN activity_metrics m ON m.activity_id=a.id "
        "WHERE a.sub_sport='strength_training' ORDER BY a.start_time_t").fetchall()
    return {
        "exercises": exercises,
        "weekly_volume": sorted(weekly_vol.items()),
        "weekly_sets": {k: dict(v) for k, v in sorted(weekly_sets.items())},
        "sessions": [{"id": s["id"], "date": local_date(s["start_time_t"]), "min": (s["moving_s"] or 0) / 60,
                      "hr": s["avg_hr"], "kcal": s["calories"], "volume": s["volume_kg"],
                      "reps": s["total_reps"], "sets": s["work_sets"], "load": s["load"]} for s in sessions],
    }


# ---------------------------------------------------------------- health


def health(conn, days=60):
    since = time.time() - days * 86400

    def daily_avg(table, col):
        out = defaultdict(list)
        for t, v in conn.execute(f"SELECT t, {col} FROM {table} WHERE t >= ?", (since,)):
            out[local_date(t)].append(v)
        return {d: sum(v) / len(v) for d, v in out.items()}

    stress, resp, spo2 = daily_avg("stress_samples", "value"), daily_avg("resp_samples", "value"), \
        daily_avg("spo2_samples", "value")
    hr_min = defaultdict(lambda: 999)
    for t, v in conn.execute("SELECT t, hr FROM hr_samples WHERE t >= ?", (since,)):
        d = local_date(t)
        hr_min[d] = min(hr_min[d], v)

    steps = defaultdict(lambda: defaultdict(int))
    for t, typ, s in conn.execute("SELECT t, activity_type, steps FROM step_samples WHERE t >= ?", (since,)):
        d = local_date(t)
        steps[d][typ] = max(steps[d][typ], s or 0)

    stages = defaultdict(lambda: defaultdict(float))
    nights = {r["date"]: dict(r) for r in conn.execute("SELECT * FROM sleep_nights")}
    for n in nights.values():
        lv = conn.execute("SELECT t, level FROM sleep_levels WHERE t BETWEEN ? AND ? ORDER BY t",
                          (n["start_t"] - 3600, n["end_t"])).fetchall()
        for (t0, level), nxt in zip(lv, list(lv[1:]) + [(n["end_t"], None)]):
            stages[n["date"]][level] += (nxt[0] - t0) / 60

    rhr = {r["date"]: dict(r) for r in conn.execute("SELECT * FROM daily_rhr")}
    hrv = {r["date"]: dict(r) for r in conn.execute("SELECT * FROM hrv_nights")}
    all_dates = sorted(set(stress) | set(rhr) | set(hrv) | set(nights) | set(steps))
    table = []
    for d in all_dates:
        n = nights.get(d, {})
        table.append({
            "date": d,
            "rhr": rhr.get(d, {}).get("rhr"), "rhr_7d": rhr.get(d, {}).get("rhr_7d"),
            "min_hr": hr_min[d] if hr_min.get(d, 999) < 999 else None,
            "hrv": hrv.get(d, {}).get("last_night_avg"), "hrv_status": hrv.get(d, {}).get("status"),
            "hrv_weekly": hrv.get(d, {}).get("weekly_avg"),
            "hrv_baseline": [hrv[d]["baseline_balanced_low"], hrv[d]["baseline_balanced_upper"]] if d in hrv else None,
            "sleep_score": n.get("overall_score"),
            "sleep_h": ((n["end_t"] - n["start_t"]) / 3600) if n.get("start_t") else None,
            "sleep_stages": {k: round(v) for k, v in stages.get(d, {}).items()},
            "sleep_scores": {k: n.get(k) for k in ("quality_score", "duration_score", "recovery_score",
                                                   "deep_score", "rem_score", "light_score",
                                                   "restlessness_score")} if n else None,
            "stress": round(stress[d]) if d in stress else None,
            "resp": round(resp[d], 1) if d in resp else None,
            "spo2": round(spo2[d], 1) if d in spo2 else None,
            "steps": sum(steps[d].get(k, 0) for k in ("walking", "running")) if d in steps else None,
        })
    # intraday curves for the most recent day with data
    last_day = all_dates[-1] if all_dates else None
    intraday = {}
    if last_day:
        t0 = datetime.fromisoformat(last_day).timestamp()
        t1 = t0 + 86400
        for key, table_, col in (("hr", "hr_samples", "hr"), ("stress", "stress_samples", "value"),
                                 ("resp", "resp_samples", "value"), ("spo2", "spo2_samples", "value"),
                                 ("hrv", "hrv_samples", "rmssd")):
            intraday[key] = [list(r) for r in conn.execute(
                f"SELECT t, {col} FROM {table_} WHERE t >= ? AND t < ? ORDER BY t", (t0 - 6 * 3600, t1))]
        lv = conn.execute("SELECT t, level FROM sleep_levels WHERE t >= ? AND t < ? ORDER BY t",
                          (t0 - 6 * 3600, t1)).fetchall()
        intraday["sleep"] = [list(r) for r in lv]
    return {"days": table, "intraday_date": last_day, "intraday": intraday}


# ---------------------------------------------------------------- readiness


def _clamp(x, lo=0, hi=100):
    return max(lo, min(hi, x))


def readiness(conn, profile=None, load=None):
    """Transparent 0-100 readiness from HRV, resting HR, sleep and training form.

    Each component is scored on its own and the available ones are averaged with weights
    HRV 0.35, sleep 0.25, resting HR 0.2, form/ACWR 0.2, so the reasoning stays visible.
    """
    profile = profile or athlete_profile(conn)
    load = load or daily_load(conn)
    comps = []

    hrv = conn.execute("SELECT * FROM hrv_nights ORDER BY date DESC LIMIT 1").fetchone()
    if hrv and hrv["last_night_avg"]:
        lo, hi, v = hrv["baseline_balanced_low"], hrv["baseline_balanced_upper"], hrv["last_night_avg"]
        if lo and hi:
            mid = (lo + hi) / 2
            score = 85 + 15 * (1 - abs(v - mid) / ((hi - lo) / 2)) if lo <= v <= hi else \
                _clamp(85 - (lo - v) / lo * 300) if v < lo else 75
        else:
            score = 70
        comps.append({"name": "HRV", "weight": 0.35, "score": round(_clamp(score)),
                      "detail": f"last night {v:.0f} ms, baseline {lo:.0f}-{hi:.0f} ms ({hrv['status']})"
                      if lo else f"last night {v:.0f} ms"})

    sleep = conn.execute("SELECT * FROM sleep_nights ORDER BY date DESC LIMIT 1").fetchone()
    if sleep and sleep["overall_score"] is not None:
        hours = (sleep["end_t"] - sleep["start_t"]) / 3600 if sleep["start_t"] else None
        comps.append({"name": "Sleep", "weight": 0.25, "score": sleep["overall_score"],
                      "detail": f"score {sleep['overall_score']}" + (f", {hours:.1f} h" if hours else "")})

    rhr = conn.execute("SELECT * FROM daily_rhr WHERE rhr IS NOT NULL ORDER BY date DESC LIMIT 31").fetchall()
    if rhr:
        today = rhr[0]["rhr"]
        base = statistics.mean(r["rhr"] for r in rhr[1:]) if len(rhr) > 3 else (rhr[0]["rhr_7d"] or today)
        diff = today - base
        comps.append({"name": "Resting HR", "weight": 0.2, "score": round(_clamp(90 - max(diff, 0) * 10 + min(-diff, 2) * 5)),
                      "detail": f"{today} bpm vs baseline {base:.0f} bpm ({diff:+.0f})"})

    if load.get("dates"):
        tsb, acwr = load["tsb"][-1], load["acwr"][-1]
        score = _clamp(75 + tsb * 1.5)
        if acwr and acwr > 1.5:
            score = min(score, 40)
        comps.append({"name": "Training form", "weight": 0.2, "score": round(score),
                      "detail": f"form (TSB) {tsb:+.0f}, acute:chronic {acwr if acwr else '-'}"})

    last = conn.execute("SELECT start_time_t, elapsed_s, recovery_min FROM activities "
                        "WHERE recovery_min IS NOT NULL ORDER BY start_time_t DESC LIMIT 1").fetchone()
    recovery_left_h = None
    if last:
        end = last["start_time_t"] + (last["elapsed_s"] or 0)
        recovery_left_h = max(0.0, last["recovery_min"] / 60 - (time.time() - end) / 3600)

    if not comps:
        return {"score": None, "components": [], "advice": "Not enough data yet.", "recovery_left_h": recovery_left_h}
    w = sum(c["weight"] for c in comps)
    score = round(sum(c["score"] * c["weight"] for c in comps) / w)
    if score >= 75 and (recovery_left_h or 0) < 12:
        advice = "A quality session (threshold, intervals or a heavy lift) is a good idea today."
    elif score >= 55:
        advice = "Keep it aerobic (zone 1-2) or do technique / accessory strength work."
    else:
        advice = "Rest, mobility, or a very easy walk/jog. Your body is still absorbing recent load."
    return {"score": score, "components": comps, "advice": advice, "recovery_left_h": recovery_left_h}
