"""SQLite schema. The DB is fully derived from the archived FIT files, so a schema
change just bumps SCHEMA_VERSION and `python -m zmena rebuild` recreates it."""

import sqlite3
from pathlib import Path

SCHEMA_VERSION = 2

ACTIVITY_COLUMNS = {
    "sport": "TEXT", "sub_sport": "TEXT", "profile_name": "TEXT",
    "start_time_t": "INTEGER", "local_offset_s": "INTEGER",
    "elapsed_s": "REAL", "moving_s": "REAL", "distance_m": "REAL",
    "avg_speed": "REAL", "max_speed": "REAL", "avg_hr": "INTEGER", "max_hr": "INTEGER",
    "avg_cadence": "REAL", "avg_power": "REAL", "max_power": "REAL", "normalized_power": "REAL",
    "total_work_j": "REAL", "ascent_m": "REAL", "descent_m": "REAL", "calories": "INTEGER",
    "aerobic_te": "REAL", "anaerobic_te": "REAL", "garmin_load": "REAL",
    "rpe": "REAL", "feel": "INTEGER", "avg_stress": "REAL", "avg_resp": "REAL", "max_resp": "REAL",
    "avg_vert_osc_mm": "REAL", "avg_stance_ms": "REAL", "avg_vert_ratio": "REAL",
    "avg_step_len_mm": "REAL", "total_strides": "INTEGER", "total_strokes": "INTEGER",
    "pool_length_m": "REAL", "start_lat": "REAL", "start_lon": "REAL",
    "hr_max_setting": "INTEGER", "hr_rest_setting": "INTEGER", "lthr_setting": "INTEGER",
    "ftp_setting": "INTEGER", "lthr_watch": "INTEGER",
    "vo2max": "REAL", "recovery_min": "INTEGER", "performance_condition": "INTEGER",
    "device": "TEXT",
}

LAP_COLUMNS = ["idx", "start_t", "elapsed_s", "moving_s", "distance_m", "avg_speed", "avg_hr",
               "max_hr", "avg_power", "avg_cadence", "ascent_m", "intensity", "trigger"]
RECORD_COLUMNS = ["t", "lat", "lon", "alt_m", "hr", "speed", "cadence", "power", "distance_m",
                  "temp_c", "vert_osc_mm", "stance_ms", "step_len_mm", "vert_ratio", "resp", "stress"]
SET_COLUMNS = ["idx", "start_t", "duration_s", "set_type", "reps", "weight_kg", "exercise"]

SCHEMA = f"""
CREATE TABLE IF NOT EXISTS activities (
    id          INTEGER PRIMARY KEY,
    file_hash   TEXT NOT NULL UNIQUE,
    file_name   TEXT NOT NULL,
    start_time  TEXT,
    {", ".join(f"{k} {v}" for k, v in ACTIVITY_COLUMNS.items())},
    imported_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS activities_start ON activities(start_time_t);

CREATE TABLE IF NOT EXISTS laps (
    activity_id INTEGER NOT NULL REFERENCES activities(id) ON DELETE CASCADE,
    idx INTEGER NOT NULL, start_t INTEGER, elapsed_s REAL, moving_s REAL, distance_m REAL,
    avg_speed REAL, avg_hr INTEGER, max_hr INTEGER, avg_power REAL, avg_cadence REAL,
    ascent_m REAL, intensity TEXT, trigger TEXT,
    PRIMARY KEY (activity_id, idx)
);

CREATE TABLE IF NOT EXISTS records (
    activity_id INTEGER NOT NULL REFERENCES activities(id) ON DELETE CASCADE,
    t INTEGER NOT NULL, lat REAL, lon REAL, alt_m REAL, hr INTEGER, speed REAL, cadence REAL,
    power INTEGER, distance_m REAL, temp_c REAL, vert_osc_mm REAL, stance_ms REAL,
    step_len_mm REAL, vert_ratio REAL, resp REAL, stress REAL
);
CREATE INDEX IF NOT EXISTS records_activity ON records(activity_id, t);

CREATE TABLE IF NOT EXISTS sets (
    activity_id INTEGER NOT NULL REFERENCES activities(id) ON DELETE CASCADE,
    idx INTEGER NOT NULL, start_t INTEGER, duration_s REAL, set_type TEXT,
    reps INTEGER, weight_kg REAL, exercise TEXT,
    PRIMARY KEY (activity_id, idx)
);

-- Garmin's own best efforts recorded in the file (msg 113)
CREATE TABLE IF NOT EXISTS garmin_best_efforts (
    activity_id INTEGER NOT NULL REFERENCES activities(id) ON DELETE CASCADE,
    distance_m REAL, time_s REAL, start_t INTEGER
);

-- Derived per-activity metrics (zmena.analytics)
CREATE TABLE IF NOT EXISTS activity_metrics (
    activity_id INTEGER PRIMARY KEY REFERENCES activities(id) ON DELETE CASCADE,
    trimp REAL, edwards_trimp REAL, hrtss REAL, rtss REAL, load REAL,
    z1_s REAL, z2_s REAL, z3_s REAL, z4_s REAL, z5_s REAL,
    gap_speed REAL, ngp_speed REAL, intensity_factor REAL,
    efficiency_factor REAL, decoupling_pct REAL, hr_drift_bpm REAL,
    cadence_spm REAL, vdot REAL,
    volume_kg REAL, total_reps INTEGER, work_sets INTEGER
);

CREATE TABLE IF NOT EXISTS best_efforts (
    activity_id INTEGER NOT NULL REFERENCES activities(id) ON DELETE CASCADE,
    distance_m REAL NOT NULL, time_s REAL NOT NULL, start_offset_s REAL,
    PRIMARY KEY (activity_id, distance_m)
);

-- ---------- health / all-day data (upserts keyed by timestamp) ----------
CREATE TABLE IF NOT EXISTS hr_samples      (t INTEGER PRIMARY KEY, hr INTEGER);
CREATE TABLE IF NOT EXISTS stress_samples  (t INTEGER PRIMARY KEY, value INTEGER);
CREATE TABLE IF NOT EXISTS resp_samples    (t INTEGER PRIMARY KEY, value REAL);
CREATE TABLE IF NOT EXISTS spo2_samples    (t INTEGER PRIMARY KEY, value INTEGER, confidence INTEGER);
CREATE TABLE IF NOT EXISTS step_samples    (t INTEGER, activity_type TEXT, steps INTEGER,
                                            distance_m REAL, active_kcal INTEGER, active_s REAL,
                                            PRIMARY KEY (t, activity_type));
CREATE TABLE IF NOT EXISTS daily_rhr       (date TEXT PRIMARY KEY, rhr INTEGER, rhr_7d INTEGER);
CREATE TABLE IF NOT EXISTS sleep_levels    (t INTEGER PRIMARY KEY, level TEXT);
CREATE TABLE IF NOT EXISTS sleep_nights (
    date TEXT PRIMARY KEY, start_t INTEGER, end_t INTEGER,
    overall_score INTEGER, quality_score INTEGER, duration_score INTEGER, recovery_score INTEGER,
    deep_score INTEGER, light_score INTEGER, rem_score INTEGER, awake_score INTEGER,
    restlessness_score INTEGER, interruptions_score INTEGER, awakenings INTEGER, avg_stress REAL
);
CREATE TABLE IF NOT EXISTS hrv_samples     (t INTEGER PRIMARY KEY, rmssd REAL);
CREATE TABLE IF NOT EXISTS hrv_nights (
    date TEXT PRIMARY KEY, last_night_avg REAL, last_night_5min_high REAL, weekly_avg REAL,
    baseline_low_upper REAL, baseline_balanced_low REAL, baseline_balanced_upper REAL, status TEXT
);
CREATE TABLE IF NOT EXISTS race_predictions (
    t INTEGER PRIMARY KEY, s5k REAL, s10k REAL, s_half REAL, s_marathon REAL
);
CREATE TABLE IF NOT EXISTS personal_records (
    sport TEXT, kind TEXT, distance_m REAL, value REAL, t INTEGER,
    PRIMARY KEY (sport, kind, distance_m)
);
CREATE TABLE IF NOT EXISTS lifetime_totals (
    sport TEXT PRIMARY KEY, sessions INTEGER, time_s REAL, distance_m REAL, calories INTEGER
);
-- ---------- nutrition & body (MacroFactor or other exports; not derived from FIT files) ----------
CREATE TABLE IF NOT EXISTS nutrition_daily (
    date TEXT PRIMARY KEY, kcal REAL, protein_g REAL, carbs_g REAL, fat_g REAL, fiber_g REAL,
    expenditure_kcal REAL, target_kcal REAL, target_protein_g REAL, source TEXT
);
CREATE TABLE IF NOT EXISTS body (
    date TEXT PRIMARY KEY, weight_kg REAL, trend_weight_kg REAL, body_fat_pct REAL, source TEXT
);

-- latest athlete settings seen in any file (key -> value, as of timestamp t)
CREATE TABLE IF NOT EXISTS athlete (key TEXT PRIMARY KEY, value, t INTEGER);
CREATE TABLE IF NOT EXISTS health_files (name TEXT PRIMARY KEY, size INTEGER, mtime REAL);
"""


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    # one connection per request; FastAPI may close it on a different thread than the one that opened it
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(SCHEMA)
    if conn.execute("PRAGMA user_version").fetchone()[0] == 0:
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    return conn


def schema_outdated(path: Path) -> bool:
    if not path.exists():
        return False
    conn = sqlite3.connect(path)
    try:
        return conn.execute("PRAGMA user_version").fetchone()[0] != SCHEMA_VERSION
    finally:
        conn.close()
