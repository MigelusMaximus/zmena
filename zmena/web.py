"""Local dashboard: a small JSON API plus a static single-page app."""

import contextvars
from datetime import date, timedelta
import threading
import time
import webbrowser
from contextlib import contextmanager
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from . import DATA_DIR, DB_PATH
from . import science as sci
from . import athlete, coach, goals, insights, library, nutrition, orienteering, progress, recovery, trends
from . import settings as user_settings
from .analytics import analyze_activity, athlete_profile, current_vdot, session_rpe
from .db import connect
from .fitutil import local_date

STATIC = Path(__file__).parent / "static"
NUTRITION_IMPORTS = DATA_DIR / "imports" / "nutrition"  # same folder `python -m zmena nutrition` uses
MAX_UPLOAD = 25 * 1024 * 1024  # a year of MacroFactor data is well under 1 MB
app = FastAPI(title="Zmena")
_open = contextvars.ContextVar("open_connections", default=None)


def db():
    """A connection that is closed when the current request (or `connections()` block) ends."""
    conn = connect(DB_PATH)
    tracked = _open.get()
    if tracked is not None:
        tracked.append(conn)
    return conn


@contextmanager
def connections():
    opened = []
    token = _open.set(opened)
    try:
        yield
    finally:
        for c in opened:
            c.close()
        try:
            _open.reset(token)
        except ValueError:  # exited from another context (e.g. a failed test setUp); the list is closed anyway
            pass


@app.middleware("http")
async def close_connections(request: Request, call_next):
    with connections():
        return await call_next(request)


def use_data_dir(folder: Path):
    """Point the whole app at another data folder (the demo, or a test sandbox)."""
    global DB_PATH, NUTRITION_IMPORTS
    DB_PATH, NUTRITION_IMPORTS = folder / "zmena.db", folder / "imports" / "nutrition"
    user_settings.PATH, user_settings.RPE_PATH = folder / "settings.json", folder / "rpe.json"
    coach.PLANS_PATH = folder / "plans.json"
    library.THUMBS = folder / "cache" / "thumbs"
    recovery.LOG_PATH = folder / "recovery_log.json"
    orienteering.TAGS_PATH = folder / "activity_tags.json"


def _rpe_prompt(conn):
    """The most recent lift in the last 3 days that nobody has rated yet: worth one tap on Today."""
    rated = user_settings.load_rpe()
    for r in conn.execute("SELECT id, file_hash, rpe, start_time_t, COALESCE(moving_s, elapsed_s) d FROM activities "
                          "WHERE sub_sport='strength_training' AND start_time_t >= ? ORDER BY start_time_t DESC",
                          (time.time() - 3 * 86400,)):
        if r["file_hash"] not in rated and not r["rpe"]:
            return {"id": r["id"], "start_time_t": r["start_time_t"], "minutes": round((r["d"] or 0) / 60)}
        return None  # only ever ask about the latest lift
    return None


@app.get("/api/overview")
def overview():
    conn = db()
    profile = athlete_profile(conn)
    load = trends.daily_load(conn)
    vd, vd_src = current_vdot(conn)
    recent = conn.execute(
        "SELECT a.id, a.start_time_t, a.sport, a.sub_sport, a.distance_m, a.moving_s, a.avg_hr, "
        "m.load FROM activities a LEFT JOIN activity_metrics m ON m.activity_id=a.id "
        "ORDER BY a.start_time_t DESC LIMIT 8").fetchall()
    ready = trends.readiness(conn, profile, load)
    return {
        "profile": profile,
        "readiness": ready,
        "insights": insights.build(conn, load, ready, profile),
        "load": load,
        "weekly": trends.weekly(conn),
        "vdot": vd, "vdot_source": vd_src,
        "recent": [dict(r) for r in recent],
        "rpe_prompt": _rpe_prompt(conn),
    }


@app.get("/api/activities")
def activities():
    rows = db().execute(
        "SELECT a.id, a.start_time_t, a.sport, a.sub_sport, a.profile_name, a.distance_m, a.moving_s, "
        "a.avg_speed, a.avg_hr, a.ascent_m, a.calories, a.aerobic_te, a.anaerobic_te, a.garmin_load, "
        "m.load, m.trimp, m.vdot, m.volume_kg FROM activities a "
        "LEFT JOIN activity_metrics m ON m.activity_id=a.id ORDER BY a.start_time_t DESC").fetchall()
    o = orienteering.tagged()
    hashes = {r["id"]: r["file_hash"] for r in db().execute("SELECT id, file_hash FROM activities")} if o else {}
    return [{**dict(r), "orienteering": hashes.get(r["id"]) in o} for r in rows]


def _downsample(rows, target=1200):
    step = max(1, len(rows) // target)
    return rows[::step]


@app.get("/api/activity/{aid}")
def activity(aid: int):
    conn = db()
    a = conn.execute("SELECT * FROM activities WHERE id=?", (aid,)).fetchone()
    if not a:
        raise HTTPException(404)
    m = conn.execute("SELECT * FROM activity_metrics WHERE activity_id=?", (aid,)).fetchone()
    recs = conn.execute("SELECT * FROM records WHERE activity_id=? ORDER BY t", (aid,)).fetchall()
    cols = ["t", "lat", "lon", "alt_m", "hr", "speed", "cadence", "power", "distance_m",
            "vert_osc_mm", "stance_ms", "step_len_mm", "resp", "stress"]
    sampled = _downsample(recs)
    streams = {c: [r[c] for r in sampled] for c in cols}
    t0 = a["start_time_t"]
    # the map's route: position plus what the colouring and the chart cursor need
    route = [[r["lat"], r["lon"], r["t"] - t0, r["distance_m"], r["speed"], r["hr"]]
             for r in _downsample(recs, 3000) if r["lat"] is not None]
    track = [p[:2] for p in route]
    laps = [dict(r) for r in conn.execute("SELECT * FROM laps WHERE activity_id=? ORDER BY idx", (aid,))]
    profile = athlete_profile(conn)
    rpe, rpe_source = session_rpe(a)
    tags = orienteering.tags_for(a["file_hash"])
    is_o = tags.get("orienteering") is True
    return {
        "activity": dict(a),
        "rpe": rpe, "rpe_source": rpe_source,
        "metrics": dict(m) if m else {},
        "laps": laps,
        "sets": [dict(r) for r in conn.execute("SELECT * FROM sets WHERE activity_id=? ORDER BY idx", (aid,))],
        "best_efforts": [dict(r) for r in conn.execute(
            "SELECT * FROM best_efforts WHERE activity_id=? ORDER BY distance_m", (aid,))],
        "streams": streams,
        "track": track,
        "route": route,
        "tags": tags,
        "suggest_orienteering": "orienteering" not in tags and orienteering.looks_like_orienteering(a["sport"], laps, bool(track)),
        "course": orienteering.legs(recs, laps, t0) if is_o else None,
        "zones": sci.friel_run_zones(profile["lthr"]),
        "profile": profile,
        "date": local_date(a["start_time_t"]),
    }


@app.post("/api/activity/{aid}/rpe")
def activity_rpe(aid: int, body: dict = Body(...)):
    """Rate how hard a session felt (1-10, or null to clear). The session's load is recomputed at once."""
    conn = db()
    a = conn.execute("SELECT id, file_hash, sport FROM activities WHERE id=?", (aid,)).fetchone()
    if not a:
        raise HTTPException(404)
    try:
        user_settings.set_rpe(a["file_hash"], body.get("rpe"))
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc))
    vd, _ = current_vdot(conn)
    threshold = (1000 / sci.daniels_paces(vd)["threshold"]) if vd and a["sport"] == "running" else None
    with conn:
        analyze_activity(conn, aid, athlete_profile(conn), threshold)
    load = conn.execute("SELECT load FROM activity_metrics WHERE activity_id=?", (aid,)).fetchone()[0]
    full = conn.execute("SELECT * FROM activities WHERE id=?", (aid,)).fetchone()
    rpe, src = session_rpe(full)
    return {"rpe": rpe, "rpe_source": src, "load": load}


@app.post("/api/activity/{aid}/tags")
def activity_tags(aid: int, body: dict = Body(...)):
    """Mark a run as orienteering (true), dismiss the suggestion (false) or forget it (null)."""
    a = db().execute("SELECT file_hash FROM activities WHERE id=?", (aid,)).fetchone()
    if not a:
        raise HTTPException(404)
    if not isinstance(body, dict) or set(body) - set(orienteering.TAGS) or not body:
        raise HTTPException(400, "send {\"orienteering\": true | false | null}")
    try:
        for k, v in body.items():
            out = orienteering.set_tag(a["file_hash"], k, v)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"tags": out}


@app.get("/api/recovery")
def recovery_api():
    conn = db()
    today = date.today()
    return {"practices": library.practices(), "summary": recovery.summary(conn, today),
            "log": recovery.log_entries((today - timedelta(days=56)).isoformat())[:60],
            "advice": recovery.advice(conn, today), "kinds": list(recovery.KINDS)}


@app.post("/api/recovery/log")
def recovery_log(body: dict = Body(...)):
    try:
        return recovery.add(body.get("kind"), body.get("minutes"), body.get("date"))
    except (ValueError, TypeError, AttributeError) as exc:
        raise HTTPException(400, str(exc))


@app.delete("/api/recovery/log/{entry_id}")
def recovery_unlog(entry_id: str):
    if not recovery.remove(entry_id):
        raise HTTPException(404)
    return {"ok": True}


@app.get("/api/running")
def running():
    return trends.running(db())


@app.get("/api/strength")
def strength():
    return trends.strength(db())


@app.get("/api/health")
def health(days: int = 90):
    return trends.health(db(), days)


@app.get("/api/nutrition")
def nutrition_api(days: int = 120):
    conn = db()
    s = nutrition.summary(conn, days)
    s["profile"] = athlete_profile(conn)
    load = trends.daily_load(conn)
    s["load"] = {"dates": load["dates"][-days:], "load": load["load"][-days:]} if load.get("dates") else {}
    return s


@app.post("/api/import/nutrition")
async def import_nutrition_upload(file: UploadFile):
    """Drag-and-drop import of a MacroFactor export; the file is archived so rebuilds replay it."""
    name = Path(file.filename or "upload.xlsx").name
    if Path(name).suffix.lower() not in (".xlsx", ".xlsm", ".csv"):
        raise HTTPException(400, "Expected an .xlsx or .csv export")
    NUTRITION_IMPORTS.mkdir(parents=True, exist_ok=True)
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "That file is over 25 MB. Is it really a MacroFactor export?")
    dest = NUTRITION_IMPORTS / name
    dest.write_bytes(data)
    try:
        result = nutrition.import_nutrition(db(), dest)
    except Exception as exc:
        dest.unlink(missing_ok=True)
        raise HTTPException(400, f"Could not read {name}: {exc}")
    if not result["sheets"]:
        dest.unlink(missing_ok=True)
    return result


@app.get("/api/athlete")
def athlete_api():
    return athlete.athlete(db())


@app.get("/api/plan")
def plan_api():
    return coach.plan(db())


@app.get("/api/plan.ics")
def plan_ics():
    return Response(coach.plan_ics(coach.plan(db())), media_type="text/calendar",
                    headers={"Content-Disposition": 'attachment; filename="zmena-plan.ics"'})


@app.get("/api/adherence")
def adherence_api(days: int = 28):
    return coach.adherence(db(), max(7, min(days, 120)))


@app.post("/api/plan/day")
def plan_day(body: dict = Body(...)):
    try:
        return coach.set_day(str(body.get("date")), str(body.get("action")))
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc))


@app.post("/api/plan/deload/skip")
def deload_skip():
    try:
        return coach.skip_deload()
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/report")
def report_api():
    return coach.weekly_report(db())


@app.get("/api/settings")
def settings_get():
    s = user_settings.load()
    return {"focus": s.get("focus"), "birth_year": s.get("birth_year"), "goal_shape": s.get("goal_shape"),
            "learn_previews": s.get("learn_previews", True)}


@app.get("/api/goals")
def goals_api():
    return goals.overview(db())


@app.post("/api/goals")
def goals_add(body: dict = Body(...)):
    try:
        return goals.add_goal(db(), body.get("metric"), body.get("target"), body.get("deadline"))
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc))


@app.delete("/api/goals/{goal_id}")
def goals_remove(goal_id: str):
    goals.remove_goal(goal_id)
    return {"ok": True}


@app.post("/api/settings")
def settings_api(values: dict = Body(...)):
    try:
        return user_settings.update(values)
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/progress")
def progress_api(weeks: int = 4):
    return progress.progress_check(db(), weeks)


@app.get("/api/library")
def learn_library():
    return library.load()


@app.get("/api/learn/thumb/{video_id}")
def learn_thumb(video_id: str):
    """A video's preview image, fetched once by this server and kept in the data folder, so the browser
    never talks to YouTube. Only ids in the catalogue are fetched, and only while previews are switched on."""
    if not user_settings.load().get("learn_previews", True):
        raise HTTPException(404, "previews are off")
    path = library.thumbnail(video_id)
    if not path:
        raise HTTPException(404, "no preview")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "max-age=2592000"})


@app.get("/api/science")
def science():
    conn = db()
    p = athlete_profile(conn)
    vd, _ = current_vdot(conn)
    return {
        "profile": p,
        "friel_zones": sci.friel_run_zones(p["lthr"]),
        "karvonen_zones": sci.karvonen_zones(p["hr_rest"], p["hr_max"]),
        "vdot": vd,
        "paces": sci.daniels_paces(vd) if vd else None,
    }


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")


def serve(port=8765, open_browser=True, data_dir=None):
    import uvicorn
    if data_dir:
        use_data_dir(Path(data_dir))
    url = f"http://127.0.0.1:{port}/"
    print(f"Zmena dashboard: {url}  (Ctrl+C to stop)" + (f"  [data: {data_dir}]" if data_dir else ""))
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
