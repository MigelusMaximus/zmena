"""Parse a Garmin activity FIT file into plain dicts.

Besides the documented FIT messages this decodes several undocumented Garmin ones
(verified against Forerunner 255 files and the values Garmin Connect shows):

  msg 140  field 7  VO2max * 65536 / 3.5        field 4  aerobic Training Effect * 10
           field 9  recovery time (minutes)     field 17 performance condition
           field 20 anaerobic Training Effect * 10
  msg 79   field 11 lactate-threshold heart rate (watch's current estimate)
  msg 113  best efforts in this activity: field 2 distance (cm), 3 time (ms)
"""

from dataclasses import dataclass, field
from pathlib import Path

from .fitutil import INVALID_U16, deg, fields, first, frames, unix

EXERCISE_CATEGORIES = [
    "bench_press", "calf_raise", "cardio", "carry", "chop", "core", "crunch", "curl",
    "deadlift", "flye", "hip_raise", "hip_stability", "hip_swing", "hyperextension",
    "lateral_raise", "leg_curl", "leg_raise", "lunge", "olympic_lift", "plank", "plyo",
    "pull_up", "push_up", "row", "shoulder_press", "shoulder_stability", "shrug", "sit_up",
    "squat", "total_body", "triceps_extension", "warm_up", "run", "bike", "cardio_sensors",
    "move", "pose", "banded_exercises", "battle_rope", "elliptical", "floor_climb",
    "indoor_bike", "indoor_row", "ladder", "sandbag", "sled", "sledge_hammer", "stair_stepper",
]


@dataclass
class ParsedActivity:
    summary: dict = field(default_factory=dict)
    laps: list[dict] = field(default_factory=list)
    records: list[dict] = field(default_factory=list)
    sets: list[dict] = field(default_factory=list)
    best_efforts: list[dict] = field(default_factory=list)
    profile: dict = field(default_factory=dict)  # athlete settings at the time of the activity


def _tuple(v):
    return v if isinstance(v, tuple) else (v,)


def exercise_name(category, subtype) -> str:
    """Garmin stores up to 3 candidate categories per set; a subtype marks the chosen one."""
    cats, subs = _tuple(category), _tuple(subtype)
    chosen = None
    for i, sub in enumerate(subs):
        if sub is not None and i < len(cats) and cats[i] not in (None, INVALID_U16):
            chosen = cats[i]
            break
    if chosen is None and cats and cats[0] not in (None, INVALID_U16):
        chosen = cats[0]
    if chosen is None:
        return "unlabeled"
    if isinstance(chosen, str):
        return chosen
    return EXERCISE_CATEGORIES[chosen] if chosen < len(EXERCISE_CATEGORIES) else f"exercise_{chosen}"


def _num(v):
    return v if isinstance(v, (int, float)) else None


def parse_fit(path: Path) -> ParsedActivity:
    out = ParsedActivity()
    s = out.summary
    zones = {}
    m140 = m79 = None
    local_offset = None

    for frame in frames(path):
        name = frame.name
        f = fields(frame)

        if name == "file_id":
            s["device"] = " ".join(str(x) for x in (f.get("manufacturer"),
                                   first(f, "garmin_product", "product")) if x is not None) or None

        elif name == "activity":
            ts, lts = unix(f.get("timestamp")), unix(f.get("local_timestamp"))
            if ts and lts:
                local_offset = lts - ts

        elif name == "session" and "start_time_t" not in s:
            s.update({
                "sport": _str(f.get("sport")),
                "sub_sport": _str(f.get("sub_sport")),
                "profile_name": f.get("sport_profile_name"),
                "start_time_t": unix(f.get("start_time")),
                "elapsed_s": f.get("total_elapsed_time"),
                "moving_s": f.get("total_timer_time"),
                "distance_m": f.get("total_distance"),
                "avg_speed": first(f, "enhanced_avg_speed", "avg_speed"),
                "max_speed": first(f, "enhanced_max_speed", "max_speed"),
                "avg_hr": f.get("avg_heart_rate"),
                "max_hr": f.get("max_heart_rate"),
                "avg_cadence": first(f, "avg_running_cadence", "avg_cadence"),
                "avg_power": f.get("avg_power"),
                "max_power": f.get("max_power"),
                "normalized_power": f.get("normalized_power"),
                "total_work_j": f.get("total_work"),
                "ascent_m": f.get("total_ascent"),
                "descent_m": f.get("total_descent"),
                "calories": f.get("total_calories"),
                "aerobic_te": f.get("total_training_effect"),
                "anaerobic_te": f.get("total_anaerobic_training_effect"),
                "garmin_load": f.get("training_load_peak"),
                "rpe": (f["workout_rpe"] / 10) if f.get("workout_rpe") is not None else None,
                "feel": f.get("workout_feel"),
                "avg_stress": f.get("avg_stress"),
                "avg_resp": f.get("enhanced_avg_respiration_rate"),
                "max_resp": f.get("enhanced_max_respiration_rate"),
                "avg_vert_osc_mm": f.get("avg_vertical_oscillation"),
                "avg_stance_ms": f.get("avg_stance_time"),
                "avg_vert_ratio": f.get("avg_vertical_ratio"),
                "avg_step_len_mm": f.get("avg_step_length"),
                "total_strides": f.get("total_strides"),
                "total_strokes": f.get("total_strokes"),
                "pool_length_m": f.get("pool_length"),
                "start_lat": deg(f.get("start_position_lat")),
                "start_lon": deg(f.get("start_position_long")),
            })

        elif name == "time_in_zone" and f.get("reference_mesg") == "session":
            zones = {
                "hr_max_setting": f.get("max_heart_rate"),
                "hr_rest_setting": f.get("resting_heart_rate"),
                "lthr_setting": f.get("threshold_heart_rate"),
                "ftp_setting": f.get("functional_threshold_power"),
            }

        elif name == "user_profile":
            out.profile.update({k: v for k, v in {
                "gender": _str(f.get("gender")), "weight_kg": f.get("weight"),
                "height_m": f.get("height"), "rhr_setting": f.get("resting_heart_rate"),
                "birth_year": _birth_year(f.get("unknown_41")),
            }.items() if v is not None})

        elif name == "unknown_140":
            m140 = f
        elif name == "unknown_79":
            m79 = f

        elif name == "lap":
            out.laps.append({
                "idx": len(out.laps),
                "start_t": unix(f.get("start_time")),
                "elapsed_s": f.get("total_elapsed_time"),
                "moving_s": f.get("total_timer_time"),
                "distance_m": f.get("total_distance"),
                "avg_speed": first(f, "enhanced_avg_speed", "avg_speed"),
                "avg_hr": f.get("avg_heart_rate"),
                "max_hr": f.get("max_heart_rate"),
                "avg_power": f.get("avg_power"),
                "avg_cadence": first(f, "avg_running_cadence", "avg_cadence"),
                "ascent_m": f.get("total_ascent"),
                "intensity": _str(f.get("intensity")),
                "trigger": _str(f.get("lap_trigger")),
            })

        elif name == "record":
            t = unix(f.get("timestamp"))
            if t is None:
                continue
            cad = f.get("cadence")
            if cad is not None and f.get("fractional_cadence"):
                cad += f["fractional_cadence"]
            resp = f.get("enhanced_respiration_rate")
            stress = f.get("current_stress")
            out.records.append({
                "t": t,
                "lat": deg(f.get("position_lat")),
                "lon": deg(f.get("position_long")),
                "alt_m": first(f, "enhanced_altitude", "altitude"),
                "hr": f.get("heart_rate"),
                "speed": first(f, "enhanced_speed", "speed"),
                "cadence": cad,
                "power": f.get("power"),
                "distance_m": f.get("distance"),
                "temp_c": f.get("temperature"),
                "vert_osc_mm": f.get("vertical_oscillation"),
                "stance_ms": f.get("stance_time"),
                "step_len_mm": f.get("step_length"),
                "vert_ratio": f.get("vertical_ratio"),
                "resp": resp if resp is not None and resp >= 0 else None,
                "stress": stress if stress is not None and stress >= 0 else None,
            })

        elif name == "set":
            out.sets.append({
                "idx": len(out.sets),
                "start_t": unix(f.get("start_time")) or unix(f.get("timestamp")),
                "duration_s": f.get("duration"),
                "set_type": _str(f.get("set_type")),
                "reps": f.get("repetitions"),
                "weight_kg": f.get("weight"),
                "exercise": exercise_name(f.get("category"), f.get("category_subtype")),
            })

        elif name == "unknown_113":
            dist_cm, time_ms = _num(f.get("unknown_2")), _num(f.get("unknown_3"))
            if dist_cm and time_ms:
                out.best_efforts.append({"distance_m": dist_cm / 100, "time_s": time_ms / 1000,
                                         "start_t": unix(f.get("unknown_4"))})

    s.update(zones)
    if m140:
        vo2 = _num(m140.get("unknown_7"))
        s["vo2max"] = round(vo2 * 3.5 / 65536, 1) if vo2 else None
        s["recovery_min"] = _num(m140.get("unknown_9"))
        pc = _num(m140.get("unknown_17"))
        s["performance_condition"] = pc if pc is not None and -30 < pc < 30 else None
    if m79:
        s["lthr_watch"] = _num(m79.get("unknown_11"))
    s["local_offset_s"] = local_offset

    if not s.get("start_time_t") and out.records:
        s["start_time_t"] = out.records[0]["t"]
    return out


def _birth_year(v):
    """Undocumented user_profile field 41 looks like the birth date as Unix seconds.
    Only the year is kept; implausible values are ignored. Users can override it in settings."""
    if not isinstance(v, int):
        return None
    import datetime
    try:
        year = datetime.datetime.fromtimestamp(v, datetime.timezone.utc).year
    except (OverflowError, OSError, ValueError):
        return None
    return year if 1920 <= year <= datetime.date.today().year - 10 else None


def _str(v):
    return None if v is None else str(v)
