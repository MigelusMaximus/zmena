"""A synthetic athlete for demos, screenshots and trying Zmena without a Garmin.

`python -m zmena demo` writes 20 weeks of a fictional hybrid athlete to data/demo/ and serves it.
The data is generated from simple physiology (HR follows speed with lag and drift, lifts progress in
blocks with a light week every fifth week), then goes through exactly the same analysis as real
watch files. Nothing here comes from a real person.
"""

import math
import random
import shutil
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path

from . import DATA_DIR
from .db import ACTIVITY_COLUMNS, connect

DEMO_DIR = DATA_DIR / "demo"
WEEKS = 20
HR_REST, LTHR, HR_MAX = 50, 172, 192
CENTER = (51.5073, -0.1657)  # a loop in a big city park; any park would do
FOREST = (51.4420, -0.2740)  # the orienteering events: open parkland and woods, south-west of the city
# weekday -> session. A typical 5-day hybrid week.
WEEK = {0: "lower", 1: "easy", 2: "upper", 3: "quality", 5: "long"}
TITLES = {"lower": ("Strength: lower body", True, 50), "easy": ("Easy run", False, 35), "upper": ("Strength: upper body", True, 50),
          "threshold": ("Threshold run", True, 45), "intervals": ("VO₂max intervals", True, 45), "long": ("Long run", False, 65)}


def _kind(d: date, start: date, today: date):
    """What the demo athlete planned on day d. Yesterday is always a lift, so Today can ask how hard it was."""
    if d == today - timedelta(days=1):
        return "upper" if d.weekday() != 0 else "lower"
    kind = WEEK.get(d.weekday())
    if kind == "quality":
        kind = "threshold" if ((d - start).days // 7) % 2 else "intervals"
    return kind


def _ts(d: date, hour: float) -> int:
    return int(datetime.combine(d, dtime(int(hour), int(hour % 1 * 60))).timestamp())


class _Gen:
    def __init__(self, conn, seed):
        self.c, self.r, self.n = conn, random.Random(seed), 0

    def activity(self, t, sport, sub, elapsed, **cols):
        self.n += 1
        row = {"file_hash": f"demo-{self.n:04d}", "file_name": f"demo_{self.n:04d}.fit",
               "start_time": datetime.fromtimestamp(t, timezone.utc).isoformat(), "sport": sport, "sub_sport": sub,
               "start_time_t": t, "local_offset_s": int(datetime.fromtimestamp(t).astimezone().utcoffset().total_seconds()),
               "elapsed_s": elapsed, "moving_s": elapsed, "device": "demo", "lthr_watch": LTHR,
               "hr_max_setting": HR_MAX, "hr_rest_setting": HR_REST, **cols}
        row = {k: v for k, v in row.items() if k in ACTIVITY_COLUMNS or k in ("file_hash", "file_name", "start_time")}
        cur = self.c.execute(f"INSERT INTO activities ({','.join(row)}) VALUES ({','.join('?' * len(row))})",
                             tuple(row.values()))
        return cur.lastrowid

    # ---------------------------------------------------------------- running

    def run(self, d, kind, p):
        """p: 0..1 progress through the 20 weeks. Threshold pace improves 4:40 -> 4:22 /km (VDOT ~44 -> 48)."""
        r = self.r
        v_thr = 1000 / (280 - 18 * p)
        segs = {"easy": [(35 * 60, 0.78)], "long": [(r.choice([60, 65, 70, 75]) * 60, 0.76)],
                "threshold": [(600, 0.78)] + [(480, 1.0), (120, 0.7)] * 3 + [(600, 0.78)],
                "intervals": [(720, 0.78)] + [(180, 1.1), (150, 0.68)] * 5 + [(600, 0.78)]}[kind]
        t0 = _ts(d, r.choice([7, 17.5, 18]))
        recs, hr, dist, t = [], 95.0, 0.0, 0
        cad = 79 + round(1.5 * p + r.gauss(0, 0.4))  # FIT stores strides/min: 79 + 7 at threshold = 172 steps/min, faster when running faster
        for dur, frac in segs:
            for _ in range(dur):
                v = v_thr * frac * (1 + r.gauss(0, 0.025))
                target = HR_REST + (LTHR - HR_REST) * (v / v_thr) ** 1.3 + max(0, t / 60 - 20) * 0.08
                hr += (min(target, HR_MAX) - hr) / 25
                dist += v
                ang = dist / 600
                recs.append((t0 + t, CENTER[0] + 0.0054 * math.sin(ang), CENTER[1] + 0.0087 * math.cos(ang),
                             30 + 6 * math.sin(dist / 400), round(hr + r.gauss(0, 1.5)), v, cad + round(7 * v / v_thr + r.gauss(0, 0.8)), dist))
                t += 1
        hrs = [x[4] for x in recs]
        aid = self.activity(t0, "running", "generic", float(t), profile_name="Run", distance_m=dist, avg_speed=dist / t,
                            max_speed=max(x[5] for x in recs), avg_hr=round(sum(hrs) / len(hrs)), max_hr=max(hrs),
                            avg_cadence=round(sum(x[6] for x in recs) / len(recs), 1), vo2max=round(48 + 3.5 * p + r.gauss(0, 0.3)),
                            rpe={"easy": 3, "long": 4, "threshold": 7, "intervals": 8}[kind] if r.random() < 0.7 else None,
                            calories=round(dist / 1000 * 70), ascent_m=round(dist / 1000 * 4))
        self.c.executemany("INSERT INTO records (activity_id, t, lat, lon, alt_m, hr, speed, cadence, distance_m) "
                           "VALUES (?,?,?,?,?,?,?,?,?)", [(aid, *x) for x in recs])
        km = 1000
        laps, start, idx = [], 0, 0
        for i, x in enumerate(recs):
            if x[7] >= km or i == len(recs) - 1:
                seg = recs[start:i + 1]
                laps.append((aid, idx, seg[0][0], len(seg), len(seg), x[7] - (recs[start - 1][7] if start else 0),
                             (x[7] - (recs[start - 1][7] if start else 0)) / len(seg),
                             round(sum(s[4] for s in seg) / len(seg)), max(s[4] for s in seg)))
                idx, start, km = idx + 1, i + 1, km + 1000
        self.c.executemany("INSERT INTO laps (activity_id, idx, start_t, elapsed_s, moving_s, distance_m, avg_speed, avg_hr, max_hr) "
                           "VALUES (?,?,?,?,?,?,?,?,?)", laps)

    # ---------------------------------------------------------------- orienteering

    def orienteer(self, d, p, seed):
        """A forest event: 11 controls, a lap pressed at each, and the route choices and small mistakes that
        make real legs longer than the straight line. Its own random stream, so the rest of the demo is unchanged."""
        r = random.Random(seed)
        m_lat, m_lon = 111320.0, 111320.0 * math.cos(math.radians(FOREST[0]))
        to_ll = lambda x, y: (FOREST[0] + y / m_lat, FOREST[1] + x / m_lon)
        ctrl, (x, y), ang = [(0.0, 0.0)], (0.0, 0.0), r.uniform(0, 2 * math.pi)
        for i in range(11):
            ang += r.uniform(-1.6, 1.6)
            dist = r.uniform(180, 520)
            while abs(x + dist * math.cos(ang)) > 1300 or abs(y + dist * math.sin(ang)) > 900:
                ang += 0.7  # turn back into the map
            x, y = x + dist * math.cos(ang), y + dist * math.sin(ang)
            ctrl.append((x, y))
        ctrl.append((ctrl[-1][0] + 60, ctrl[-1][1] - 90))  # a short run-in to the finish
        t0 = _ts(d, 10.5)
        v_thr = 1000 / (280 - 18 * p)
        recs, laps, hr, dist, t, alt = [], [], 100.0, 0.0, 0, 40.0
        for leg, (a, b) in enumerate(zip(ctrl, ctrl[1:])):
            dx, dy = b[0] - a[0], b[1] - a[1]
            L = math.hypot(dx, dy)
            nx, ny = -dy / L, dx / L
            side = r.choice((-1, 1)) * r.uniform(0.05, 0.35)  # the route choice: round one side or the other
            way = [a, (a[0] + dx * 0.5 + nx * L * side, a[1] + dy * 0.5 + ny * L * side)]
            if r.random() < 0.25 and L > 200:  # overshoot the control and come back: the classic mistake
                way.append((b[0] + dx / L * 90 + nx * 60, b[1] + dy / L * 90 + ny * 60))
            way.append(b)
            lap_t, lap_d, hrs = t, dist, []
            terrain = r.uniform(0.5, 0.66)  # forest and rough ground: 7 to 9 min/km
            for (ax, ay), (bx, by) in zip(way, way[1:]):
                seg = math.hypot(bx - ax, by - ay)
                done = 0.0
                while done < seg:
                    v = v_thr * terrain * (1 + r.gauss(0, 0.06))
                    if done < 12 and (ax, ay) == way[0] and leg:  # find and punch the control
                        v *= 0.35
                    done = min(seg, done + v)
                    dist += v
                    f = done / seg
                    lat, lon = to_ll(ax + (bx - ax) * f + r.gauss(0, 1.2), ay + (by - ay) * f + r.gauss(0, 1.2))
                    alt = 40 + 14 * math.sin((ax + (bx - ax) * f) / 260) + 8 * math.cos((ay + (by - ay) * f) / 190)
                    target = HR_REST + (LTHR - HR_REST) * min(1.05, (v / v_thr) ** 1.2 + 0.18)
                    hr += (min(target, HR_MAX) - hr) / 25
                    h = round(hr + r.gauss(0, 1.5))
                    hrs.append(h)
                    recs.append((t0 + t, lat, lon, alt, h, v, 80 + round(r.gauss(0, 1.5)), dist))
                    t += 1
            el = float(t - lap_t)
            asc = sum(max(0, recs[i][3] - recs[i - 1][3]) for i in range(max(1, len(recs) - int(el)), len(recs)))
            laps.append((leg, t0 + lap_t, el, el, dist - lap_d, (dist - lap_d) / el, round(sum(hrs) / len(hrs)), max(hrs),
                         round(asc), "session_end" if leg == len(ctrl) - 2 else "manual"))
        all_hr = [x[4] for x in recs]
        aid = self.activity(t0, "running", "generic", float(t), profile_name="Orienteering", distance_m=dist,
                            avg_speed=dist / t, max_speed=max(x[5] for x in recs), avg_hr=round(sum(all_hr) / len(all_hr)),
                            max_hr=max(all_hr), avg_cadence=80.0, calories=round(dist / 1000 * 75),
                            ascent_m=round(sum(l[8] for l in laps)))
        self.c.executemany("INSERT INTO records (activity_id, t, lat, lon, alt_m, hr, speed, cadence, distance_m) "
                           "VALUES (?,?,?,?,?,?,?,?,?)", [(aid, *x) for x in recs])
        self.c.executemany("INSERT INTO laps (activity_id, idx, start_t, elapsed_s, moving_s, distance_m, avg_speed, avg_hr, "
                           "max_hr, ascent_m, trigger) VALUES (?,?,?,?,?,?,?,?,?,?,?)", [(aid, *l) for l in laps])
        return f"demo-{self.n:04d}"

    # ---------------------------------------------------------------- strength

    def lift(self, d, kind, p, light):
        r = self.r
        one = {"squat": 105 + 15 * p, "bench_press": 82 + 10 * p, "deadlift": 135 + 20 * p}
        plates = lambda x: round(x / 2.5) * 2.5
        if kind == "lower":
            plan = [("squat", 4, 5, plates(one["squat"] * 0.8)), ("deadlift", 3, 5, plates(one["deadlift"] * 0.8)),
                    ("lunge", 3, 8, 20.0), ("crunch", 3, 12, 0.0)]
        else:
            plan = [("bench_press", 4, 6, plates(one["bench_press"] * 0.78)), ("pull_up", 4, round(7 + 4 * p), 0.0),
                    ("shoulder_press", 3, 8, 40.0), ("row", 3, 10, 50.0), ("lateral_raise", 3, 15, 10.0)]
        if light:
            plan = [(e, max(1, round(s * 0.6)), reps, w) for e, s, reps, w in plan]
        t0 = _ts(d, r.choice([17, 18, 18.5]))
        t, hr, idx, sets, recs = 0, 90.0, 0, [], []
        for ex, n, reps, w in plan:
            for _ in range(n):
                for phase, dur, target in (("active", 35 + reps * 2, 145), ("rest", r.randint(100, 170), 100)):
                    sets.append((idx, t0 + t, dur, phase, reps if phase == "active" else None,
                                 w if phase == "active" else None, ex))
                    idx += 1
                    for _ in range(dur):
                        hr += (target + r.gauss(0, 3) - hr) / 20
                        recs.append((t0 + t, round(hr)))
                        t += 1
        hrs = [h for _, h in recs]
        aid = self.activity(t0, "training", "strength_training", float(t), profile_name="Strength",
                            avg_hr=round(sum(hrs) / len(hrs)), max_hr=max(hrs), calories=round(t / 60 * 6))
        self.c.executemany("INSERT INTO sets (activity_id, idx, start_t, duration_s, set_type, reps, weight_kg, exercise) "
                           "VALUES (?,?,?,?,?,?,?,?)", [(aid, *s) for s in sets])
        self.c.executemany("INSERT INTO records (activity_id, t, hr) VALUES (?,?,?)", [(aid, *x) for x in recs])

    # ---------------------------------------------------------------- recovery, body, food

    def day(self, d, p, hard_yesterday):
        r = self.r
        rhr = round(53 - 3 * p + (2 if hard_yesterday else 0) + r.gauss(0, 1))
        hrv = round(70 + 6 * p - (7 if hard_yesterday else 0) + r.gauss(0, 6))
        lo, hi = 62, 82
        self.c.execute("INSERT INTO daily_rhr VALUES (?,?,?)", (d.isoformat(), rhr, round(52 - 3 * p)))
        self.c.execute("INSERT INTO hrv_nights VALUES (?,?,?,?,?,?,?,?)",
                       (d.isoformat(), hrv, hrv + 15, round(70 + 6 * p), 55, lo, hi, "balanced" if lo <= hrv <= hi else "unbalanced"))
        start = _ts(d - timedelta(days=1), 23 + r.random() * 0.75)
        end = _ts(d, 6.75 + r.random())
        score = max(40, min(96, round(78 + r.gauss(0, 8) - (4 if hard_yesterday else 0))))
        sub = [max(30, min(100, score + r.randint(-12, 12))) for _ in range(9)]
        self.c.execute("INSERT INTO sleep_nights VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (d.isoformat(), start, end, score, *sub, r.randint(0, 3), 18.0))
        weight = 80 - 2.5 * p + r.gauss(0, 0.35)
        self.c.execute("INSERT INTO body VALUES (?,?,?,?,?)", (d.isoformat(), round(weight, 1), round(80 - 2.5 * p, 1), None, "demo"))
        kcal = 2650 + r.gauss(0, 220)
        protein = 165 + r.gauss(0, 15)
        fat = 80 + r.gauss(0, 10)
        self.c.execute("INSERT INTO nutrition_daily VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (d.isoformat(), round(kcal), round(protein), round((kcal - protein * 4 - fat * 9) / 4), round(fat),
                        round(30 + r.gauss(0, 5)), round(2800 + r.gauss(0, 60)), 2650, 160, "demo"))


def build(folder: Path = DEMO_DIR, seed: int = 7, log=print) -> Path:
    """(Re)create the demo data folder and analyse it. Returns the folder."""
    from . import coach, settings
    from .analytics import analyze_all
    from .web import use_data_dir
    marker = folder / ".zmena-demo"
    if folder.exists() and any(folder.iterdir()):
        if not marker.exists():  # never wipe a folder the demo didn't create (e.g. your real data/)
            raise RuntimeError(f"{folder} is not empty and is not a demo folder; refusing to overwrite it")
        shutil.rmtree(folder)
    folder.mkdir(parents=True, exist_ok=True)
    marker.write_text("Generated by `python -m zmena demo`. Safe to delete.\n", encoding="utf-8")
    use_data_dir(folder)
    settings.save({"focus": "hybrid", "goals": [], "birth_year": 1995,
                   "goal_shape": {"engine": 80, "speed": 70, "strength": 75, "volume": 70, "consistency": 80, "recovery": 70}})
    conn = connect(folder / "zmena.db")
    g = _Gen(conn, seed)
    today = date.today()
    start = today - timedelta(weeks=WEEKS)
    start -= timedelta(days=start.weekday())
    conn.executemany("INSERT INTO athlete VALUES (?,?,?)",
                     [("gender", "male", 0), ("weight_kg", 78.0, 0), ("height_m", 1.80, 0)])
    planned = {}
    hard_yesterday = False
    total_weeks = (today - start).days // 7
    miss = today - timedelta(days=today.weekday() + 6)  # last week's easy run: one honest miss
    o_days = {start + timedelta(weeks=w, days=6) for w in (total_weeks - 6, total_weeks - 2)}  # two forest events, Sundays
    o_tags, rec_log, rr = {}, [], random.Random(seed + 101)  # own random stream: the rest of the demo is unchanged
    with conn:
        d = start
        while d <= today:
            week = (d - start).days // 7
            p = (d - start).days / (today - start).days
            light = (total_weeks - week) % 5 == 4  # a lighter week every fifth week (the last one 4 weeks ago)
            kind = _kind(d, start, today)
            g.day(d, p, hard_yesterday)
            hard_yesterday = False
            if kind and d < today:
                planned[d] = kind
                skip = d != today - timedelta(days=1) and ((light and kind in ("easy", "upper", "long")) or g.r.random() < 0.08 or d == miss)
                if not skip:
                    if kind in ("lower", "upper"):
                        g.lift(d, kind, p, light)
                    else:
                        g.run(d, kind if not (light and kind in ("threshold", "intervals")) else "easy", p)
                    hard_yesterday = TITLES[kind][1]
            if d.weekday() in (2, 4) and d < today and g.r.random() < 0.6:  # short breathing sessions, like the real watch
                t0 = _ts(d, 21.5)
                g.activity(t0, "training", "breathing", 600.0, profile_name="Breathwork")
            if d < today and d in o_days:
                o_tags[g.orienteer(d, p, seed * 1000 + d.toordinal())] = {"orienteering": True}
            elif d < today and d.weekday() == 6 and rr.random() < 0.4:  # Sunday yoga, recorded on the watch
                g.activity(_ts(d, 9), "training", "yoga", float(rr.choice([30, 40, 45]) * 60), profile_name="Yoga")
            if today - d <= timedelta(weeks=10) and d <= today:  # the recovery habits you log by hand
                wd = d.weekday()
                for kind, mins, chance in (("sauna", (15, 20, 25), 0.75 if wd == 5 else 0),
                                           ("cold", (10, 12), 0.5 if wd == 5 else 0),
                                           ("soft_tissue", (8, 10), 0.6 if wd in (0, 3) else 0),
                                           ("mobility", (10, 15), 0.45 if wd in (1, 4) else 0)):
                    if rr.random() < chance and (d < today or kind == "mobility"):
                        rec_log.append({"id": f"demo{len(rec_log):04d}", "date": d.isoformat(), "kind": kind,
                                        "minutes": float(rr.choice(mins)), "created": d.isoformat()})
            d += timedelta(days=1)
    # a remembered plan for the last 3 weeks, so "Plan vs reality" has something to compare
    snaps = {}
    mon = today - timedelta(days=today.weekday())
    for k in range(3, -1, -1):
        w0 = mon - timedelta(weeks=k)
        days = []
        for i in range(7):
            d = w0 + timedelta(days=i)
            kind = _kind(d, start, today)
            title, hard, minutes = TITLES[kind] if kind else ("Rest day", False, 0)
            days.append({"date": d.isoformat(), "weekday": d.strftime("%A"), "kind": kind or "rest", "title": title,
                         "hard": hard, "minutes": minutes, "steps": [], "why": ""})
        snaps[(w0 - timedelta(days=1)).isoformat()] = days
    settings.write_json(coach.PLANS_PATH, {"snapshots": snaps})
    settings.write_json(folder / "activity_tags.json", o_tags)
    settings.write_json(folder / "recovery_log.json", {"entries": rec_log})
    analyze_all(conn, log=log)
    conn.close()
    log(f"Demo athlete written to {folder}")
    return folder
