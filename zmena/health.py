"""Import the watch's non-activity FIT files: all-day monitoring, sleep, HRV, metrics,
personal records and lifetime totals.

The watch only keeps roughly the last day of monitoring/sleep/HRV data (older days are
handed to Garmin Connect and pruned), so history builds up by syncing regularly. Every
table here is an upsert keyed by timestamp/date, so re-importing is harmless.

Undocumented messages decoded here (verified against the values the watch displays):
  Metrics  msg 339: race predictor, fields 1-4 = 5k / 10k / half / marathon (seconds)
  Records  msg 114: field 1 sport (1 run, 2 bike, 5 swim), field 0 record kind
                    (0 fastest distance: field 2 distance cm, field 5 time ms;
                     1 longest: field 5 distance cm; 2 most ascent: field 5 metres)
"""

import sqlite3
from pathlib import Path

from .fitutil import fields, frames, local_date, resolve_ts16, unix

RECORD_SPORTS = {1: "running", 2: "cycling", 5: "swimming"}
HEALTH_FOLDERS = ["monitor", "sleep", "hrv", "metrics", "metrics_backup", "records", "totals"]


def _file_type(path: Path):
    for frame in frames(path):
        if frame.name == "file_id":
            return fields(frame).get("type")
    return None


def _monitor(conn, path):
    last = None
    hr, stress, resp, spo2, steps, rhr = [], [], [], [], [], {}
    for fr in frames(path):
        f = fields(fr)
        ts = unix(f.get("timestamp"))
        if ts:
            last = ts
        name = fr.name
        if name == "monitoring":
            t = ts or (resolve_ts16(last, f["timestamp_16"]) if last and "timestamp_16" in f else None)
            if t is None:
                continue
            if 0 < (f.get("heart_rate") or 0) < 250:
                hr.append((t, f["heart_rate"]))
            if "steps" in f and f.get("activity_type") is not None:
                steps.append((t, str(f["activity_type"]), f["steps"], f.get("distance"),
                              f.get("active_calories"), f.get("active_time")))
        elif name == "monitoring_hr_data" and ts:
            rhr[local_date(ts)] = (f.get("current_day_resting_heart_rate"), f.get("resting_heart_rate"))
        elif name == "stress_level":
            t = unix(f.get("stress_level_time"))
            v = f.get("stress_level_value")
            if t and v is not None and v >= 0:
                stress.append((t, v))
        elif name == "respiration_rate" and ts:
            v = f.get("respiration_rate")
            if v is not None and v > 0:
                resp.append((ts, v))
        elif name == "spo2_data" and ts and f.get("reading_spo2"):
            spo2.append((ts, f["reading_spo2"], f.get("reading_confidence")))

    conn.executemany("INSERT OR REPLACE INTO hr_samples VALUES (?,?)", hr)
    conn.executemany("INSERT OR REPLACE INTO stress_samples VALUES (?,?)", stress)
    conn.executemany("INSERT OR REPLACE INTO resp_samples VALUES (?,?)", resp)
    conn.executemany("INSERT OR REPLACE INTO spo2_samples VALUES (?,?,?)", spo2)
    conn.executemany("INSERT OR REPLACE INTO step_samples VALUES (?,?,?,?,?,?)", steps)
    conn.executemany("INSERT OR REPLACE INTO daily_rhr VALUES (?,?,?)",
                     [(d, a, b) for d, (a, b) in rhr.items()])


def _sleep(conn, path):
    start = end = None
    levels, assess = [], {}
    for fr in frames(path):
        f = fields(fr)
        if fr.name == "event" and f.get("event") in (74, "sleep"):
            t = unix(f.get("timestamp"))
            if f.get("event_type") == "start":
                start = t
            elif f.get("event_type") == "stop":
                end = t
        elif fr.name == "sleep_level":
            levels.append((unix(f.get("timestamp")), str(f.get("sleep_level"))))
        elif fr.name == "sleep_assessment":
            assess = f
    conn.executemany("INSERT OR REPLACE INTO sleep_levels VALUES (?,?)", [l for l in levels if l[0]])
    if end:
        a = assess.get
        conn.execute(
            "INSERT OR REPLACE INTO sleep_nights VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (local_date(end), start, end, a("overall_sleep_score"), a("sleep_quality_score"),
             a("sleep_duration_score"), a("sleep_recovery_score"), a("deep_sleep_score"),
             a("light_sleep_score"), a("rem_sleep_score"), a("awake_time_score"),
             a("sleep_restlessness_score"), a("interruptions_score"), a("awakenings_count"),
             a("average_stress_during_sleep")),
        )


def _hrv(conn, path):
    samples = []
    for fr in frames(path):
        f = fields(fr)
        if fr.name == "hrv_value" and f.get("value"):
            samples.append((unix(f["timestamp"]), f["value"]))
        elif fr.name == "hrv_status_summary":
            conn.execute(
                "INSERT OR REPLACE INTO hrv_nights VALUES (?,?,?,?,?,?,?,?)",
                (local_date(unix(f["timestamp"])), f.get("last_night_average"),
                 f.get("last_night_5_min_high"), f.get("weekly_average"),
                 f.get("baseline_low_upper"), f.get("baseline_balanced_lower"),
                 f.get("baseline_balanced_upper"), str(f.get("status"))),
            )
    conn.executemany("INSERT OR REPLACE INTO hrv_samples VALUES (?,?)", samples)


def _metrics(conn, path):
    for fr in frames(path):
        f = fields(fr)
        if fr.name == "unknown_339" and f.get("unknown_1"):
            conn.execute("INSERT OR REPLACE INTO race_predictions VALUES (?,?,?,?,?)",
                         (unix(f.get("unknown_253")), f.get("unknown_1"), f.get("unknown_2"),
                          f.get("unknown_3"), f.get("unknown_4")))


def _records(conn, path):
    for fr in frames(path):
        f = fields(fr)
        if fr.name != "unknown_114" or f.get("unknown_5") is None:
            continue
        sport = RECORD_SPORTS.get(f.get("unknown_1"), f"sport_{f.get('unknown_1')}")
        kind = f.get("unknown_0")
        if kind == 0:
            row = ("fastest", f["unknown_2"] / 100, f["unknown_5"] / 1000)
        elif kind == 1:
            row = ("longest", None, f["unknown_5"] / 100)
        elif kind == 2:
            row = ("most_ascent", None, f["unknown_5"])
        else:
            continue
        conn.execute("INSERT OR REPLACE INTO personal_records VALUES (?,?,?,?,?)",
                     (sport, row[0], row[1] if row[1] is not None else -1, row[2], unix(f.get("unknown_253"))))


def _totals(conn, path):
    for fr in frames(path):
        f = fields(fr)
        if fr.name == "totals" and f.get("sport") is not None:
            conn.execute("INSERT OR REPLACE INTO lifetime_totals VALUES (?,?,?,?,?)",
                         (str(f["sport"]), f.get("sessions"), f.get("timer_time"),
                          f.get("distance"), f.get("calories")))


HANDLERS = {
    "monitoring_b": _monitor, "monitoring_a": _monitor, 32: _monitor,
    49: _sleep, 68: _hrv, 44: _metrics, 29: _records, "totals": _totals,
}


def import_health(conn: sqlite3.Connection, raw_dir: Path, force: bool = False) -> dict:
    counts = {}
    for folder in HEALTH_FOLDERS:
        for path in sorted((raw_dir / folder).glob("*")):
            if not path.is_file() or path.suffix.lower() != ".fit":
                continue
            st = path.stat()
            key = f"{folder}/{path.name}"
            prev = conn.execute("SELECT size, mtime FROM health_files WHERE name=?", (key,)).fetchone()
            if prev and not force and prev["size"] == st.st_size and prev["mtime"] == st.st_mtime:
                continue
            handler = HANDLERS.get(_file_type(path))
            if handler is None:
                continue
            with conn:
                handler(conn, path)
                conn.execute("INSERT OR REPLACE INTO health_files VALUES (?,?,?)",
                             (key, st.st_size, st.st_mtime))
            counts[handler.__name__.strip("_")] = counts.get(handler.__name__.strip("_"), 0) + 1
    return counts
