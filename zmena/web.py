"""Local dashboard: a small JSON API plus a static single-page app."""

import threading
import webbrowser
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from . import DATA_DIR, DB_PATH
from . import science as sci
from . import athlete, coach, goals, insights, nutrition, trends
from . import settings as user_settings
from .analytics import athlete_profile, current_vdot
from .db import connect
from .fitutil import local_date

STATIC = Path(__file__).parent / "static"
NUTRITION_IMPORTS = DATA_DIR / "imports" / "nutrition"  # same folder `python -m zmena nutrition` uses
app = FastAPI(title="Zmena")


def db():
    return connect(DB_PATH)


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
    }


@app.get("/api/activities")
def activities():
    rows = db().execute(
        "SELECT a.id, a.start_time_t, a.sport, a.sub_sport, a.profile_name, a.distance_m, a.moving_s, "
        "a.avg_speed, a.avg_hr, a.ascent_m, a.calories, a.aerobic_te, a.anaerobic_te, a.garmin_load, "
        "m.load, m.trimp, m.vdot, m.volume_kg FROM activities a "
        "LEFT JOIN activity_metrics m ON m.activity_id=a.id ORDER BY a.start_time_t DESC").fetchall()
    return [dict(r) for r in rows]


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
    track = [[r["lat"], r["lon"]] for r in _downsample(recs, 3000) if r["lat"] is not None]
    profile = athlete_profile(conn)
    return {
        "activity": dict(a),
        "metrics": dict(m) if m else {},
        "laps": [dict(r) for r in conn.execute("SELECT * FROM laps WHERE activity_id=? ORDER BY idx", (aid,))],
        "sets": [dict(r) for r in conn.execute("SELECT * FROM sets WHERE activity_id=? ORDER BY idx", (aid,))],
        "best_efforts": [dict(r) for r in conn.execute(
            "SELECT * FROM best_efforts WHERE activity_id=? ORDER BY distance_m", (aid,))],
        "streams": streams,
        "track": track,
        "zones": sci.friel_run_zones(profile["lthr"]),
        "profile": profile,
        "date": local_date(a["start_time_t"]),
    }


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
    dest = NUTRITION_IMPORTS / name
    dest.write_bytes(await file.read())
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


@app.get("/api/report")
def report_api():
    return coach.weekly_report(db())


@app.get("/api/settings")
def settings_get():
    s = user_settings.load()
    return {"focus": s.get("focus"), "birth_year": s.get("birth_year"), "goal_shape": s.get("goal_shape")}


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


def serve(port=8765, open_browser=True):
    import uvicorn
    url = f"http://127.0.0.1:{port}/"
    print(f"Zmena dashboard: {url}  (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
