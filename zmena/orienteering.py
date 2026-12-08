"""Orienteering: a run's laps read as legs between controls.

Orienteers press lap at each control, so each lap is a leg. The control sits where the lap ended; the leg's
straight line is the distance between two controls, and route efficiency is that line divided by what you
actually ran. 100% would mean running through every wall and thicket; 75 to 90% is a clean leg.

Tags (data/activity_tags.json) are keyed by the FIT file's hash, so a database rebuild keeps them. A tag can
be true (this is orienteering) or false (you dismissed the suggestion), so we ask only once.
"""

import math
import threading

from . import DATA_DIR
from . import settings as S

TAGS_PATH = DATA_DIR / "activity_tags.json"
TAGS = ("orienteering",)
LOCK = threading.Lock()


def load_tags() -> dict:
    return {k: v for k, v in S.read_json(TAGS_PATH).items() if isinstance(v, dict)}


def tags_for(file_hash: str) -> dict:
    return {k: v for k, v in load_tags().get(file_hash, {}).items() if k in TAGS and isinstance(v, bool)}


def set_tag(file_hash: str, tag: str, value) -> dict:
    """value True marks it, False remembers a dismissed suggestion, None forgets both."""
    if tag not in TAGS:
        raise ValueError(f"unknown tag '{tag}'")
    if value is not None and not isinstance(value, bool):
        raise ValueError("tag value must be true, false or null")
    with LOCK:
        data = load_tags()
        cur = {**data.get(file_hash, {})}
        if value is None:
            cur.pop(tag, None)
        else:
            cur[tag] = value
        if cur:
            data[file_hash] = cur
        else:
            data.pop(file_hash, None)
        S.write_json(TAGS_PATH, data)
    return {k: v for k, v in cur.items() if k in TAGS}


def tagged(tag: str = "orienteering") -> set:
    """File hashes carrying the tag (true only)."""
    return {h for h, t in load_tags().items() if t.get(tag) is True}


def looks_like_orienteering(sport: str, laps: list, has_track: bool = True) -> bool:
    """Worth suggesting: a GPS run with 4+ laps pressed by hand at uneven distances and a fairly even pace.
    The even pace is what tells it apart from intervals, where fast reps and walking recoveries alternate."""
    if sport != "running" or not has_track:
        return False
    manual = [l for l in laps if l.get("trigger") == "manual" and (l.get("distance_m") or 0) >= 30]
    if len(manual) < 4:
        return False
    d = [l["distance_m"] for l in manual]
    if max(d) - min(d) <= 150:
        return False
    paces = [l["elapsed_s"] / l["distance_m"] for l in manual if l.get("elapsed_s")]
    return bool(paces) and max(paces) / min(paces) < 1.8


def haversine(a, b) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(min(1.0, math.sqrt(h)))


def legs(records: list, laps: list, start_t: int) -> dict | None:
    """Controls and legs from the laps and the GPS records. None when there is no track to place them on."""
    pts = [r for r in records if r["lat"] is not None and r["lon"] is not None]
    if not pts or not laps:
        return None
    start = [pts[0]["lat"], pts[0]["lon"]]
    controls, out, prev, j = [], [], start, 0
    for n, lap in enumerate(laps):
        end_t = lap["start_t"] + (lap["elapsed_s"] or 0)
        while j + 1 < len(pts) and pts[j + 1]["t"] <= end_t:
            j += 1
        here = [pts[j]["lat"], pts[j]["lon"]]
        last = n == len(laps) - 1
        straight = haversine(prev, here)
        run = lap["distance_m"] or 0
        hrs = [r["hr"] for r in records if lap["start_t"] <= r["t"] < end_t and r["hr"]]
        out.append({
            "n": n + 1, "to": "F" if last else n + 1,
            "from_s": round(lap["start_t"] - start_t, 1), "to_s": round(end_t - start_t, 1),
            "time_s": round(lap["elapsed_s"] or 0, 1), "run_m": round(run), "straight_m": round(straight),
            "efficiency": round(min(1.0, straight / run), 3) if run >= 20 else None,
            "pace_s_km": round((lap["elapsed_s"] or 0) / run * 1000) if run >= 20 else None,
            "straight_pace_s_km": round((lap["elapsed_s"] or 0) / straight * 1000) if straight >= 20 else None,
            "hr": round(sum(hrs) / len(hrs)) if hrs else None,
            "climb_m": lap.get("ascent_m"),
        })
        if not last:
            controls.append(here)
        prev = here
    finish = prev
    # the legs that cost the most: slowest against the straight line, among legs long enough to judge.
    # The run-in to the finish is left out: it's short, taped, and the same for everyone
    judged = sorted((l for l in out[:-1] if l["straight_pace_s_km"]), key=lambda l: -l["straight_pace_s_km"])
    if len(judged) >= 4:
        for l in judged[:max(1, len(judged) // 4)]:
            l["costly"] = True
    eff = [l["efficiency"] for l in out if l["efficiency"] is not None]
    total_straight = sum(l["straight_m"] for l in out)
    total_run = sum(l["run_m"] for l in out)
    return {"start": start, "controls": controls, "finish": finish, "legs": out,
            "straight_m": round(total_straight), "run_m": round(total_run),
            "efficiency": round(total_straight / total_run, 3) if total_run else None,
            "median_efficiency": sorted(eff)[len(eff) // 2] if eff else None}
