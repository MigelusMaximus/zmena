"""User settings that are not in the watch files. Kept in data/settings.json so `rebuild` never loses them."""

import json

from . import DATA_DIR

PATH = DATA_DIR / "settings.json"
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


VALIDATORS = {"birth_year": _birth_year, "focus": _focus, "goal_shape": _goal_shape}
DEFAULTS = {"focus": "hybrid", "goals": []}


def load() -> dict:
    try:
        s = json.loads(PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        s = {}
    return {**DEFAULTS, **s}


def save(s: dict) -> dict:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps(s, indent=2), encoding="utf-8")
    return s


def update(values: dict) -> dict:
    s = load()
    for k, v in values.items():
        if k not in VALIDATORS:
            raise ValueError(f"unknown setting {k}")
        if v is None:
            s.pop(k, None)
        else:
            s[k] = VALIDATORS[k](v)
    return save(s)
