"""User settings that are not in the watch files. Kept in data/settings.json so `rebuild` never loses them."""

import json
import os
import threading
import time

from . import DATA_DIR

# The web server answers requests on several threads at once. Every read-modify-write of a JSON file holds
# this lock, and writes are atomic (temp file + rename), so parallel requests never lose or corrupt data.
LOCK = threading.RLock()

PATH = DATA_DIR / "settings.json"
RPE_PATH = DATA_DIR / "rpe.json"  # {fit file hash: 1-10}, keyed by file so rebuilds keep it
FOCUS_MODES = ("hybrid", "running", "strength")
AXES = ("engine", "speed", "strength", "volume", "consistency", "recovery")


def _birth_year(v):
    v = int(v)
    if not 1920 <= v <= 2020:
        raise ValueError("birth year out of range")
    return v


def _focus(v):
    if v not in FOCUS_MODES:
        raise ValueError(f"focus must be one of {FOCUS_MODES}")
    return v


def _goal_shape(v):
    if not isinstance(v, dict):
        raise ValueError("goal_shape must be an object")
    return {k: max(0, min(100, int(x))) for k, x in v.items() if k in AXES and x is not None}


def _weekdays(v):
    days = sorted({int(x) for x in v})
    if any(not 0 <= d <= 6 for d in days) or len(days) > 4:
        raise ValueError("unavailable_weekdays: up to 4 values from 0 (Monday) to 6 (Sunday)")
    return days


def _lift_1rm(v):
    if not isinstance(v, dict):
        raise ValueError("lift_1rm must be an object")
    out = {}
    for k, x in v.items():
        if k not in ("squat", "bench_press", "deadlift"):
            raise ValueError(f"unknown lift {k}")
        if x in (None, "", 0):
            continue
        x = float(x)
        if not 10 <= x <= 500:
            raise ValueError("1RM must be between 10 and 500 kg")
        out[k] = round(x, 1)
    return out


def _bool(v):
    if not isinstance(v, bool):
        raise ValueError("must be true or false")
    return v


VALIDATORS = {"learn_previews": _bool, "lift_1rm": _lift_1rm, "birth_year": _birth_year, "focus": _focus, "goal_shape": _goal_shape, "unavailable_weekdays": _weekdays}
DEFAULTS = {"focus": "hybrid", "goals": [], "learn_previews": True}


def _retry(fn, tries=50):
    """Windows briefly locks a file that another process (antivirus, backup, an editor) has open."""
    for i in range(tries):
        try:
            return fn()
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.02)


def read_json(path) -> dict:
    """A JSON object from disk. A BOM is fine; a file that really is broken is set aside (never overwritten)
    and {} returned, so the user can recover it."""
    with LOCK:
        try:
            data = json.loads(_retry(lambda: path.read_text(encoding="utf-8-sig")))
            if isinstance(data, dict):
                return data
        except FileNotFoundError:
            return {}
        except ValueError:
            pass
        _retry(lambda: path.replace(path.with_name(f"{path.stem}.unreadable-{int(time.time())}.json")))
        return {}


def write_json(path, data):
    """Atomic: readers see the old file or the new one, never half of it."""
    with LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        _retry(lambda: os.replace(tmp, path))


def load() -> dict:
    return {**DEFAULTS, **read_json(PATH)}


def save(s: dict) -> dict:
    write_json(PATH, s)
    return s


# ---------------------------------------------------------------- session RPE (how hard it felt, 1-10)


def load_rpe() -> dict:
    return {k: v for k, v in read_json(RPE_PATH).items() if isinstance(v, (int, float))}


def set_rpe(file_hash: str, rpe):
    """Store (or with None, clear) the athlete's rating of one session on Foster's CR-10 scale."""
    if rpe is not None:
        rpe = int(rpe)
        if not 1 <= rpe <= 10:
            raise ValueError("RPE must be 1-10")
    with LOCK:
        data = load_rpe()
        if rpe is None:
            data.pop(file_hash, None)
        else:
            data[file_hash] = rpe
        write_json(RPE_PATH, data)
    return rpe


def update(values: dict) -> dict:
    with LOCK:
        return _update(values)


def _update(values: dict) -> dict:
    s = load()
    for k, v in values.items():
        if k not in VALIDATORS:
            raise ValueError(f"unknown setting {k}")
        if v is None:
            s.pop(k, None)
        else:
            s[k] = VALIDATORS[k](v)
    return save(s)
