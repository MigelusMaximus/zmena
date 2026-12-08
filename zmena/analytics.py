"""Per-activity derived metrics and the athlete profile they depend on."""

import sqlite3
import statistics
import time

from . import science as sci
from . import settings as user_settings

RUN_SPORTS = ("running",)
STANDARD_DISTANCES = [400, 1000, 1609.34, 3000, 5000, 10000, 15000, 21097.5, 30000, 42195]
MOVING_SPEED = 0.8  # m/s; below this a running sample counts as stopped
MAX_GAP_S = 10      # sample gaps longer than this are treated as pauses


# ---------------------------------------------------------------- athlete profile


def athlete_profile(conn: sqlite3.Connection) -> dict:
    kv = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM athlete")}

    observed_max = conn.execute(
        "SELECT MAX(max_hr) FROM activities WHERE max_hr BETWEEN 120 AND 225").fetchone()[0]
    hr_max = observed_max or 190

    rhr_rows = [r[0] for r in conn.execute(
        "SELECT rhr FROM daily_rhr WHERE rhr > 25 ORDER BY date DESC LIMIT 30")]
    hr_rest = statistics.median(rhr_rows) if rhr_rows else (kv.get("rhr_setting") or 60)

    lthr = conn.execute(
        "SELECT COALESCE(lthr_watch, lthr_setting) FROM activities "
        "WHERE COALESCE(lthr_watch, lthr_setting) IS NOT NULL ORDER BY start_time_t DESC LIMIT 1"
    ).fetchone()
    lthr = lthr[0] if lthr else round(0.9 * hr_max)

    vo2 = conn.execute("SELECT vo2max FROM activities WHERE vo2max IS NOT NULL "
                       "ORDER BY start_time_t DESC LIMIT 1").fetchone()
    return {
        "male": kv.get("gender") != "female",
        "weight_kg": kv.get("weight_kg"),
        "height_m": kv.get("height_m"),
        "hr_max": hr_max,
        "hr_max_source": "highest HR recorded in an activity" if observed_max else "default",
        "hr_rest": hr_rest,
        "hr_rest_source": "median of last 30 days' resting HR" if rhr_rows else "watch setting",
        "lthr": lthr,
        "vo2max_garmin": vo2[0] if vo2 else None,
        "vo2max_uth": round(sci.uth_vo2max(hr_max, hr_rest), 1),
    }


def current_vdot(conn, days=120):
    """Best VDOT from efforts >= 3 km in the window (falls back to all-time)."""
    since = time.time() - days * 86400
    for cond in ("AND a.start_time_t >= ?", ""):
        args = (since,) if cond else ()
        row = conn.execute(
            f"SELECT b.distance_m, b.time_s, a.start_time_t FROM best_efforts b "
            f"JOIN activities a ON a.id = b.activity_id WHERE b.distance_m >= 3000 {cond}", args,
        ).fetchall()
        if row:
            best = max(row, key=lambda r: sci.vdot(r[0], r[1]))
            return sci.vdot(best[0], best[1]), {"distance_m": best[0], "time_s": best[1],
                                                "t": best[2], "window_days": days if cond else None}
    return None, None


# ---------------------------------------------------------------- per-activity metrics


def _streams(conn, aid):
    rows = conn.execute(
        "SELECT t, hr, speed, distance_m, alt_m FROM records WHERE activity_id=? ORDER BY t", (aid,)
    ).fetchall()
    t = [r[0] for r in rows]
    dt = [0.0] + [0.0 if b - a > MAX_GAP_S else max(b - a, 0.0) for a, b in zip(t, t[1:])]
    return rows, t, dt


def _running_metrics(rows, t, dt, profile, threshold_speed):
    dist = [r["distance_m"] for r in rows]
    if sum(1 for d in dist if d is not None) < 60:
        return {}
    # forward-fill distance/alt so arrays are aligned
    d_ff, a_ff, last_d, last_a = [], [], 0.0, None
    for r in rows:
        last_d = r["distance_m"] if r["distance_m"] is not None else last_d
        last_a = r["alt_m"] if r["alt_m"] is not None else last_a
        d_ff.append(last_d)
        a_ff.append(last_a)

    # grade over a trailing ~25 m window, then grade-adjusted speed per moving sample
    gap, mov_idx, k = [], [], 0
    for i, r in enumerate(rows):
        sp = r["speed"]
        if sp is None or sp < MOVING_SPEED or dt[i] == 0:
            continue
        while k < i and d_ff[i] - d_ff[k + 1] >= 25:
            k += 1
        run = d_ff[i] - d_ff[k]
        grade = (a_ff[i] - a_ff[k]) / run if run >= 10 and a_ff[i] is not None and a_ff[k] is not None else 0.0
        gap.append(sci.grade_adjust(sp, grade))
        mov_idx.append(i)

    out = {}
    if gap:
        w = [dt[i] for i in mov_idx]
        out["gap_speed"] = sum(g * x for g, x in zip(gap, w)) / sum(w)
        out["ngp_speed"] = sci.normalized_speed(gap)
        if threshold_speed:
            out["intensity_factor"] = out["ngp_speed"] / threshold_speed
            hours = sum(w) / 3600
            out["rtss"] = hours * out["intensity_factor"] ** 2 * 100

        hrs = [(rows[i]["hr"], rows[i]["speed"], dt[i]) for i in mov_idx if rows[i]["hr"]]
        if hrs:
            mean_hr = sum(h * x for h, _, x in hrs) / sum(x for *_, x in hrs)
            out["efficiency_factor"] = out["ngp_speed"] * 60 / mean_hr  # metres/min per bpm
            total = sum(x for *_, x in hrs)
            if total >= 20 * 60:
                half, acc, split = total / 2, 0.0, 0
                for split, (_, _, x) in enumerate(hrs):
                    acc += x
                    if acc >= half:
                        break
                h1, h2 = hrs[:split + 1], hrs[split + 1:]

                def ef(part):
                    tw = sum(x for *_, x in part)
                    return (sum(s * x for _, s, x in part) / tw) / (sum(h * x for h, _, x in part) / tw)

                def avg_speed(part):
                    return sum(s * x for _, s, x in part) / sum(x for *_, x in part)

                # Decoupling is only meaningful for steady efforts (Friel): skip intervals,
                # progression runs and stop-start runs where the halves differ in pace by >12%.
                steady = h2 and abs(avg_speed(h2) - avg_speed(h1)) / avg_speed(h1) <= 0.12
                if steady:
                    out["decoupling_pct"] = (ef(h1) - ef(h2)) / ef(h1) * 100
                    out["hr_drift_bpm"] = (sum(h * x for h, _, x in h2) / sum(x for *_, x in h2)
                                           - sum(h * x for h, _, x in h1) / sum(x for *_, x in h1))

    # best efforts over standard distances
    times = [float(x) for x in t]
    efforts = []
    for target in STANDARD_DISTANCES:
        if d_ff[-1] < target:
            break
        best, start = sci.best_effort(d_ff, times, target)
        if best:
            efforts.append((target, best, start))
    out["_efforts"] = efforts
    vd = [sci.vdot(d, s) for d, s, _ in efforts if d >= 1500]
    out["vdot"] = max(vd) if vd else None
    return out


def session_rpe(a, rpe_map=None):
    """How hard a session felt (CR-10) and where that number came from: the athlete, the watch, or the default."""
    rpe_map = user_settings.load_rpe() if rpe_map is None else rpe_map
    if a["file_hash"] in rpe_map:
        return rpe_map[a["file_hash"]], "you"
    if a["rpe"]:
        return a["rpe"], "watch"
    return sci.SRPE_DEFAULT, "default"


def analyze_activity(conn, aid, profile, threshold_speed, rpe_map=None):
    a = conn.execute("SELECT * FROM activities WHERE id=?", (aid,)).fetchone()
    rows, t, dt = _streams(conn, aid)
    m = {}

    hr = [r["hr"] for r in rows]
    if any(hr):
        m["trimp"] = sci.banister_trimp(hr, dt, profile["hr_rest"], profile["hr_max"], profile["male"])
        m["edwards_trimp"] = sci.edwards_trimp(hr, dt, profile["hr_max"])
        ref = sci.trimp_per_hour_at(profile["lthr"], profile["hr_rest"], profile["hr_max"], profile["male"])
        m["hrtss"] = m["trimp"] / ref * 100 if ref else None
        z = sci.time_in_zones(hr, dt, sci.friel_run_zones(profile["lthr"]))
        m.update({f"z{i + 1}_s": z[i] for i in range(5)})

    efforts = []
    if a["sport"] in RUN_SPORTS and rows:
        rm = _running_metrics(rows, t, dt, profile, threshold_speed)
        efforts = rm.pop("_efforts", [])
        m.update(rm)
        if a["avg_cadence"]:
            m["cadence_spm"] = a["avg_cadence"] * 2

    sets = conn.execute("SELECT reps, weight_kg FROM sets WHERE activity_id=? AND set_type='active'",
                        (aid,)).fetchall()
    if sets:
        m["volume_kg"] = sum((s["reps"] or 0) * (s["weight_kg"] or 0) for s in sets)
        m["total_reps"] = sum(s["reps"] or 0 for s in sets)
        m["work_sets"] = len(sets)

    m["load"] = m.get("hrtss") if m.get("hrtss") is not None else m.get("rtss", 0.0)
    if a["sub_sport"] == "strength_training":  # heart rate can't see lifting: use session-RPE, keep HR if higher
        minutes = (a["moving_s"] or a["elapsed_s"] or 0) / 60
        m["load"] = max(m["load"] or 0.0, sci.srpe_load(minutes, session_rpe(a, rpe_map)[0]))

    cols = ["trimp", "edwards_trimp", "hrtss", "rtss", "load", "z1_s", "z2_s", "z3_s", "z4_s",
            "z5_s", "gap_speed", "ngp_speed", "intensity_factor", "efficiency_factor",
            "decoupling_pct", "hr_drift_bpm", "cadence_spm", "vdot", "volume_kg", "total_reps",
            "work_sets"]
    conn.execute(f"INSERT OR REPLACE INTO activity_metrics (activity_id, {','.join(cols)}) "
                 f"VALUES (?, {','.join('?' * len(cols))})", (aid, *(m.get(c) for c in cols)))
    conn.execute("DELETE FROM best_efforts WHERE activity_id=?", (aid,))
    conn.executemany("INSERT INTO best_efforts VALUES (?,?,?,?)",
                     [(aid, d, s, st) for d, s, st in efforts])


def analyze_all(conn: sqlite3.Connection, log=print):
    """Two passes: efforts first (to get current VDOT -> threshold pace), then rTSS/IF."""
    profile = athlete_profile(conn)
    ids = [r[0] for r in conn.execute("SELECT id FROM activities ORDER BY start_time_t")]
    rpe_map = user_settings.load_rpe()
    with conn:
        for aid in ids:
            analyze_activity(conn, aid, profile, None, rpe_map)
    vd, _ = current_vdot(conn)
    threshold = (1000 / sci.daniels_paces(vd)["threshold"]) if vd else None
    if threshold:
        run_ids = [r[0] for r in conn.execute(
            "SELECT id FROM activities WHERE sport IN ('running')")]
        with conn:
            for aid in run_ids:
                analyze_activity(conn, aid, profile, threshold, rpe_map)
    log(f"Analyzed {len(ids)} activities  (HRmax {profile['hr_max']}, HRrest {profile['hr_rest']}, "
        f"LTHR {profile['lthr']}, VDOT {vd:.1f})" if vd else f"Analyzed {len(ids)} activities")
    return profile
