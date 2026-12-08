"""Core regression tests. Standard library only:  python -m unittest discover -s tests -v

Every test runs against temporary copies of settings.json / plans.json / the database, so your real
data/ folder is never touched.
"""

import json
import shutil
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from zmena import DB_PATH, coach, library, orienteering, recovery, settings, web  # noqa: E402
from zmena import science as sci  # noqa: E402
from zmena.db import connect  # noqa: E402


class Sandbox(unittest.TestCase):
    """Redirect every file the app writes into a temp folder for the duration of a test."""

    db_source = None  # set to a path to start from a copy of that database

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self._saved = (web.DB_PATH, web.NUTRITION_IMPORTS, settings.PATH, settings.RPE_PATH, coach.PLANS_PATH, library.THUMBS,
                       recovery.LOG_PATH, orienteering.TAGS_PATH)
        if self.db_source:
            shutil.copy(self.db_source, self.tmp / "zmena.db")
        web.use_data_dir(self.tmp)
        self._conns = web.connections()
        self._conns.__enter__()

    def tearDown(self):
        self._conns.__exit__(None, None, None)
        (web.DB_PATH, web.NUTRITION_IMPORTS, settings.PATH, settings.RPE_PATH, coach.PLANS_PATH, library.THUMBS,
         recovery.LOG_PATH, orienteering.TAGS_PATH) = self._saved
        shutil.rmtree(self.tmp, ignore_errors=True)


# ---------------------------------------------------------------- science


class Science(unittest.TestCase):
    def test_vdot_matches_daniels_tables(self):
        # Daniels' tables: 5 km in 20:00 ~ VDOT 49.8; 10 km in 40:00 ~ 51.9
        self.assertAlmostEqual(sci.vdot(5000, 20 * 60), 49.8, delta=0.3)
        self.assertAlmostEqual(sci.vdot(10000, 40 * 60), 51.9, delta=0.3)

    def test_race_time_inverts_vdot(self):
        for v in (35, 50, 65):
            self.assertAlmostEqual(sci.vdot(5000, sci.race_time(v, 5000)), v, places=2)

    def test_paces_are_ordered(self):
        p = sci.daniels_paces(50)
        self.assertLess(p["repetition"], p["interval"])
        self.assertLess(p["interval"], p["threshold"])
        self.assertLess(p["threshold"], p["marathon"])
        self.assertLess(p["marathon"], p["easy"][0])

    def test_e1rm(self):
        self.assertEqual(sci.e1rm(100, 1), 100)
        self.assertAlmostEqual(sci.e1rm(100, 5), (100 * (1 + 5 / 30) + 100 * 36 / 32) / 2)
        self.assertIsNone(sci.e1rm(0, 5))

    def test_load_for_reps_leaves_reps_in_reserve(self):
        w = sci.load_for_reps(100, 5)  # 5 reps with 2 in reserve = a 7RM
        self.assertEqual(w % 2.5, 0)
        self.assertTrue(75 <= w <= 85, w)
        self.assertAlmostEqual(sci.e1rm(w, 7), 100, delta=2.5)

    def test_theil_sen_ignores_an_outlier(self):
        pts = [(x, 2 * x + 1) for x in range(10)] + [(5, 100)]
        m, b = sci.theil_sen(pts)
        self.assertAlmostEqual(m, 2, delta=0.01)
        self.assertAlmostEqual(b, 1, delta=0.5)
        self.assertEqual(sci.theil_sen([(1, 1)]), (None, None))

    def test_srpe_load_scale(self):
        self.assertAlmostEqual(sci.srpe_load(60), 56, delta=0.1)  # 60 min at RPE 7
        self.assertEqual(sci.srpe_load(0), 0)

    def test_trimp_increases_with_intensity(self):
        easy = sci.banister_trimp([130] * 60, [60] * 60, 50, 190)
        hard = sci.banister_trimp([170] * 60, [60] * 60, 50, 190)
        self.assertGreater(hard, 2 * easy)


# ---------------------------------------------------------------- planner


def _session(kind, hard):
    return {"kind": kind, "hard": hard}


class Placement(unittest.TestCase):
    HARD = {"lower", "upper", "full", "full_b", "threshold", "intervals", "long"}

    def test_every_template_places_without_back_to_back_hard_days(self):
        monday = date(2026, 12, 7)
        for focus, by_days in coach.TEMPLATES.items():
            for n, kinds in by_days.items():
                kinds = [k if k != "Q" else "threshold" for k in kinds]
                sessions = [_session(k, k in self.HARD) for k in kinds]
                free = [monday + timedelta(days=i) for i in range(7)]
                placed, _ = coach._place(sessions, free, set(), None, None)
                with self.subTest(focus=focus, days=n):
                    self.assertIsNotNone(placed, "no valid placement")
                    hard_days = sorted(d for d, s in placed.items() if s["hard"])
                    for a, b in zip(hard_days, hard_days[1:]):
                        self.assertGreater((b - a).days, 1, f"{a} and {b} are both hard")

    def test_respects_recent_hard_history(self):
        today = date(2026, 12, 8)
        sessions = [_session("full", True), _session("zone2", False)]
        free = [today + timedelta(days=i) for i in range(7)]
        placed, _ = coach._place(sessions, free, {today - timedelta(days=1)}, today - timedelta(days=1), None)
        hard_day = next(d for d, s in placed.items() if s["hard"])
        self.assertNotEqual(hard_day, today)

    def test_keeps_heavy_legs_away_from_key_runs(self):
        monday = date(2026, 12, 7)
        free = [monday + timedelta(days=i) for i in range(7)]
        kinds = ["lower", "threshold", "upper", "easy", "long"]
        placed, _ = coach._place([_session(k, k in self.HARD - {"long"}) for k in kinds], free, set(), None, None)
        by_kind = {s["kind"]: d for d, s in placed.items()}
        for run in ("threshold", "long"):
            self.assertNotIn((by_kind[run] - by_kind["lower"]).days, (1, 2), f"lower body right before {run}")
        self.assertNotEqual(abs((by_kind["long"] - by_kind["threshold"]).days), 1)

    def test_too_many_sessions_returns_none(self):
        free = [date(2026, 12, 7)]
        self.assertEqual(coach._place([_session("full", True)] * 2, free, set(), None, None), (None, []))


def _no_back_to_back(test, days):
    hard = [date.fromisoformat(d["date"]) for d in days if d.get("hard")]
    for a, b in zip(hard, hard[1:]):
        test.assertGreater((b - a).days, 1, f"hard sessions on {a} and {b}")


class PlanOnEmptyDatabase(Sandbox):
    def test_starter_plan_for_every_focus(self):
        for focus in settings.FOCUS_MODES:
            with self.subTest(focus=focus):
                settings.update({"focus": focus})
                p = coach.plan(web.db())
                self.assertEqual(len(p["days"]), 7)
                self.assertTrue(p["starter"])
                self.assertLessEqual(sum(1 for d in p["days"] if d["kind"] not in coach.OFF_KINDS), 3)
                _no_back_to_back(self, p["days"])
                coach.PLANS_PATH.unlink(missing_ok=True)

    def test_unavailable_weekdays_are_respected(self):
        settings.update({"unavailable_weekdays": [0, 2, 4]})
        p = coach.plan(web.db())
        for d in p["days"]:
            if date.fromisoformat(d["date"]).weekday() in (0, 2, 4) and d["date"] != date.today().isoformat():
                self.assertIn(d["kind"], coach.OFF_KINDS, d)


@unittest.skipUnless(DB_PATH.exists(), "needs a synced database in data/")
class PlanOnRealData(Sandbox):
    db_source = DB_PATH

    def test_no_back_to_back_hard_days_in_any_focus(self):
        for focus in settings.FOCUS_MODES:
            for blocked in ([], [5, 6], [0, 1, 2]):
                with self.subTest(focus=focus, blocked=blocked):
                    settings.update({"focus": focus, "unavailable_weekdays": blocked})
                    _no_back_to_back(self, coach.plan(web.db())["days"])
                    coach.PLANS_PATH.unlink(missing_ok=True)


class Deload(Sandbox):
    """Uses the demo athlete: 20 weeks, a light week every fifth week, the last one 4 weeks ago."""

    def setUp(self):
        super().setUp()
        from zmena import demo
        try:
            demo.build(self.tmp, log=lambda *a: None)
        except Exception:
            self.tearDown()
            raise

    def test_counts_build_weeks_since_the_light_week(self):
        self.assertEqual(coach._build_weeks(web.db(), date.today()), 3)

    def test_deload_is_due_after_five_build_weeks(self):
        conn, today = web.db(), date.today()
        st = {"sessions_28d": 10}
        self.assertIsNone(coach._deload(conn, st, today, []))  # 3 weeks, no fatigue: keep building
        d = coach._deload(conn, st, today, ["readiness is low (40)"])  # 3 weeks + fatigue: deload early
        self.assertEqual(d["start"], today.isoformat())
        p = coach.plan(conn)
        self.assertTrue(p["deload"])
        lifts = [x for x in p["days"] if x["kind"] in coach.STRENGTH_KINDS]
        self.assertTrue(lifts and all(x.get("deload") for x in lifts))
        _no_back_to_back(self, p["days"])

    def test_skip_deload_restarts_the_count(self):
        conn, today = web.db(), date.today()
        coach._deload(conn, {"sessions_28d": 10}, today, ["fatigue"])
        coach.skip_deload()
        self.assertEqual(coach._build_weeks(conn, today, coach._last_deload_end()), 0)
        self.assertFalse(coach.plan(conn)["deload"])
        with self.assertRaises(ValueError):
            coach.skip_deload()

    def test_deload_session_has_fewer_sets_same_weight(self):
        st = coach._state(web.db())
        full, light = coach.build_session("lower", st), coach.build_session("lower", st, deload=True)
        self.assertLess(light["minutes"], full["minutes"])
        self.assertIn("Squat 2 × 5", light["steps"][1])
        self.assertEqual(full["steps"][1].split("@")[1], light["steps"][1].split("@")[1])  # same kilograms

    def test_rpe_changes_strength_load(self):
        conn = web.db()
        aid = conn.execute("SELECT id FROM activities WHERE sub_sport='strength_training' ORDER BY start_time_t DESC").fetchone()[0]
        before = conn.execute("SELECT load FROM activity_metrics WHERE activity_id=?", (aid,)).fetchone()[0]
        self.assertIsNotNone(web.overview()["rpe_prompt"])
        out = web.activity_rpe(aid, {"rpe": 9})
        self.assertEqual((out["rpe"], out["rpe_source"]), (9, "you"))
        self.assertGreater(out["load"], before)
        self.assertIsNone(web.overview()["rpe_prompt"])  # rated, so Today stops asking
        self.assertEqual(web.activity(aid)["rpe"], 9)
        self.assertEqual(web.activity_rpe(aid, {"rpe": None})["rpe_source"], "default")
        from fastapi import HTTPException
        with self.assertRaises(HTTPException):
            web.activity_rpe(aid, {"rpe": 11})

    def test_demo_api_smoke(self):
        for fn in (web.overview, web.athlete_api, web.goals_api, web.running, web.strength, web.nutrition_api, web.report_api):
            with self.subTest(fn=fn.__name__):
                self.assertIsNotNone(fn())


# ---------------------------------------------------------------- adherence


class Adherence(unittest.TestCase):
    def test_category(self):
        self.assertEqual(coach._category({"sport": "training", "sub_sport": "strength_training"}), "strength")
        self.assertEqual(coach._category({"sport": "running", "sub_sport": "generic"}), "run")
        self.assertEqual(coach._category({"sport": "cycling", "sub_sport": None}), "cardio")
        self.assertIsNone(coach._category({"sport": "training", "sub_sport": "breathing"}))

    def test_fits(self):
        self.assertTrue(coach._fits("full", "strength"))
        self.assertFalse(coach._fits("full", "run"))
        self.assertTrue(coach._fits("zone2", "cardio"))
        self.assertTrue(coach._fits("zone2", "run"))
        self.assertFalse(coach._fits("threshold", "cardio"))

    def test_quality(self):
        entry = {"kind": "threshold", "minutes": 50}
        self.assertEqual(coach._quality(entry, [{"dur": 3000, "z4": 900, "z5": 0}])[0], "full")
        self.assertEqual(coach._quality(entry, [{"dur": 3000, "z4": 60, "z5": 0}])[0], "partial")
        self.assertEqual(coach._quality({"kind": "full", "minutes": 55}, [{"dur": 600}])[0], "partial")


# ---------------------------------------------------------------- settings


class Settings(Sandbox):
    def test_validators(self):
        self.assertEqual(settings.update({"focus": "running"})["focus"], "running")
        self.assertEqual(settings.update({"lift_1rm": {"squat": "120", "deadlift": ""}})["lift_1rm"], {"squat": 120.0})
        self.assertEqual(settings.update({"goal_shape": {"engine": 150, "bogus": 3}})["goal_shape"], {"engine": 100})
        for bad in ({"focus": "yoga"}, {"birth_year": 1800}, {"unavailable_weekdays": [0, 1, 2, 3, 4]},
                    {"lift_1rm": {"squat": 5}}, {"lift_1rm": {"curl": 50}}, {"nope": 1}):
            with self.subTest(bad=bad):
                with self.assertRaises((ValueError, TypeError)):
                    settings.update(bad)

    def test_reads_a_file_with_a_byte_order_mark(self):
        settings.PATH.write_text(json.dumps({"focus": "strength"}), encoding="utf-8-sig")
        self.assertEqual(settings.load()["focus"], "strength")

    def test_broken_file_is_kept_not_overwritten(self):
        settings.PATH.write_text("{not json", encoding="utf-8")
        self.assertEqual(settings.load()["focus"], "hybrid")
        self.assertTrue(list(self.tmp.glob("settings.unreadable-*.json")))

    def test_broken_plans_file_is_kept(self):
        coach.PLANS_PATH.write_text("garbage", encoding="utf-8")
        self.assertEqual(coach._load_plans(), {"snapshots": {}})
        self.assertTrue(list(self.tmp.glob("plans.unreadable-*.json")))

    def test_parallel_requests_never_lose_plan_history(self):
        """The server handles requests on several threads; reads during a write used to fail on Windows and
        the whole plan history was set aside as 'unreadable'."""
        import threading
        day = [{"date": "2026-12-01", "kind": "rest", "title": "x" * 500, "hard": False, "minutes": 0, "steps": [], "why": ""}]
        settings.write_json(coach.PLANS_PATH, {"snapshots": {f"2026-{m:02d}-{d:02d}": day for m in (10, 11) for d in range(1, 29)}})
        errors = []

        def work(fn, n):
            for _ in range(n):
                try:
                    fn()
                except Exception as exc:  # noqa: BLE001 - collect, assert below
                    errors.append(exc)

        threads = [threading.Thread(target=work, args=(lambda: coach._save_snapshot(day + [{"n": 1}]), 40)) for _ in range(2)]
        threads += [threading.Thread(target=work, args=(coach._load_plans, 120)) for _ in range(3)]
        threads += [threading.Thread(target=work, args=(lambda: settings.update({"focus": "running"}), 40))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(list(self.tmp.glob("*unreadable*")), [])
        self.assertGreaterEqual(len(coach._load_plans()["snapshots"]), 56)

    def test_demo_refuses_to_wipe_a_real_data_folder(self):
        from zmena import demo
        (self.tmp / "zmena.db").write_bytes(b"real data")
        with self.assertRaises(RuntimeError):
            demo.build(self.tmp, log=lambda *a: None)
        self.assertEqual((self.tmp / "zmena.db").read_bytes(), b"real data")

    def test_day_override_roundtrip(self):
        d = date.today().isoformat()
        self.assertEqual(coach.set_day(d, "unavailable"), {d: "unavailable"})
        self.assertEqual(coach.set_day(d, "clear"), {})
        with self.assertRaises(ValueError):
            coach.set_day(d, "explode")


# ---------------------------------------------------------------- API on an empty database


class EmptyDatabaseApi(Sandbox):
    """A brand-new user (nothing synced yet) must never get a server error."""

    def test_every_read_endpoint(self):
        calls = {
            "overview": web.overview, "activities": web.activities, "running": web.running,
            "strength": web.strength, "health": web.health, "nutrition": web.nutrition_api,
            "athlete": web.athlete_api, "plan": web.plan_api, "plan.ics": web.plan_ics,
            "adherence": web.adherence_api, "report": web.report_api, "settings": web.settings_get,
            "goals": web.goals_api, "science": web.science, "library": web.learn_library, "progress": web.progress_api,
        }
        for name, fn in calls.items():
            with self.subTest(endpoint=name):
                out = fn()
                self.assertIsNotNone(out)
                json.dumps(getattr(out, "body", None) and out.body.decode() or out, default=str)

    def test_progress_check_is_empty_not_an_error(self):
        out = web.progress_api(12)
        self.assertTrue(out["empty"])
        self.assertEqual(out["weeks"], 12)
        self.assertIn("Sync", out["message"])

    def test_connections_close_across_threads(self):
        """The web server opens a connection in a worker thread and closes it on the event loop."""
        import threading
        opened = []
        with web.connections():
            import contextvars  # Starlette's threadpool runs endpoints in a copy of the request context
            ctx = contextvars.copy_context()
            t = threading.Thread(target=ctx.run, args=(lambda: opened.append(web.db()),))
            t.start()
            t.join()
        import sqlite3
        with self.assertRaises(sqlite3.ProgrammingError):  # closed
            opened[0].execute("SELECT 1")

    def test_missing_activity_is_404(self):
        from fastapi import HTTPException
        with self.assertRaises(HTTPException) as ctx:
            web.activity(12345)
        self.assertEqual(ctx.exception.status_code, 404)

    def test_bad_input_is_400(self):
        from fastapi import HTTPException
        for fn, body in ((web.settings_api, {"focus": "yoga"}), (web.plan_day, {"date": "x", "action": "done"}),
                         (web.goals_add, {"metric": "nope", "target": 1})):
            with self.subTest(fn=fn.__name__):
                with self.assertRaises(HTTPException) as ctx:
                    fn(body)
                self.assertEqual(ctx.exception.status_code, 400)


class LibraryPreviews(Sandbox):
    """Preview images: fetched by the server, only for catalogue videos, cached in the data folder, and never
    when switched off. No test touches the network: the fetcher is a stub."""

    JPEG = bytes([0xFF, 0xD8, 0xFF, 0xE0]) + b"0" * 100

    def setUp(self):
        super().setUp()
        library._THUMB_FAIL.clear()
        self.calls = []
        self.vid = library._raw()["items"][0]["youtube"]

    def fetch(self, body=JPEG, status=200):
        def f(url, timeout):
            self.calls.append(url)
            return status, body
        return f

    def test_fetches_once_then_serves_from_the_data_folder(self):
        p = library.thumbnail(self.vid, self.fetch())
        self.assertEqual(p, self.tmp / "cache" / "thumbs" / f"{self.vid}.jpg")
        self.assertEqual(p.read_bytes(), self.JPEG)
        self.assertEqual(library.thumbnail(self.vid, self.fetch()), p)
        self.assertEqual(len(self.calls), 1)
        self.assertIn(self.vid, self.calls[0])

    def test_never_an_open_proxy(self):
        for bad in ("dQw4w9WgXcQ", "../../etc/pw", "", "a" * 11, "x" * 40):
            with self.subTest(id=bad):
                self.assertIsNone(library.thumbnail(bad, self.fetch()))
        self.assertEqual(self.calls, [])

    def test_bad_or_failed_download_is_not_cached_and_backs_off(self):
        self.assertIsNone(library.thumbnail(self.vid, self.fetch(b"<html>not an image")))
        self.assertIsNone(library.thumbnail(self.vid, self.fetch()))  # within the back-off: no second request
        self.assertEqual(len(self.calls), 1)
        self.assertFalse((self.tmp / "cache" / "thumbs" / f"{self.vid}.jpg").exists())

    def test_switched_off_means_no_fetch(self):
        from fastapi import HTTPException
        settings.update({"learn_previews": False})
        with self.assertRaises(HTTPException) as ctx:
            web.learn_thumb(self.vid)
        self.assertEqual(ctx.exception.status_code, 404)
        self.assertFalse(web.settings_get()["learn_previews"])
        with self.assertRaises(ValueError):
            settings.update({"learn_previews": "yes"})

    def test_previews_default_on(self):
        self.assertTrue(web.settings_get()["learn_previews"])


class ProgressCheck(Sandbox):
    """The recap must agree with the rest of the app: same activities, same fitness, same records."""

    def setUp(self):
        super().setUp()
        from zmena import demo
        try:
            demo.build(self.tmp, log=lambda *a: None)
        except Exception:
            self.tearDown()
            raise

    def test_unknown_period_falls_back_to_four_weeks(self):
        from zmena import progress
        for bad in (0, 7, -4, 1000):
            self.assertEqual(progress.progress_check(web.db(), bad)["weeks"], 4)

    def test_counts_match_the_database(self):
        from zmena import progress
        from zmena.fitutil import local_date
        conn = web.db()
        d = progress.progress_check(conn, 4)
        self.assertFalse(d["empty"])
        self.assertEqual(len(d["calendar"]), 28)
        self.assertEqual(d["calendar"][-1]["date"], date.today().isoformat())
        days = {c["date"] for c in d["calendar"]}
        rows = conn.execute("SELECT start_time_t t, sport, sub_sport FROM activities").fetchall()
        train = [r for r in rows if local_date(r["t"]) in days and r["sub_sport"] != "breathing"]
        self.assertEqual(d["now"]["sessions"], len(train))
        self.assertEqual(d["now"]["days"], len({local_date(r["t"]) for r in train}))
        self.assertEqual(d["now"]["days"], sum(1 for c in d["calendar"] if c["min"] > 0))

    def test_fitness_matches_the_load_chart(self):
        from zmena import progress, trends
        conn = web.db()
        load = trends.daily_load(conn)
        d = progress.progress_check(conn, 4)
        self.assertEqual(d["fitness"]["to"], load["ctl"][-1])
        self.assertEqual(d["fitness"]["series"][-1], d["fitness"]["to"])
        self.assertEqual(len(d["fitness"]["series"]), 29)  # start day to today

    def test_period_longer_than_history_has_no_before(self):
        """The demo has ~20 weeks: a 12-month check can't claim a percentage change from nothing."""
        from zmena import progress
        d = progress.progress_check(web.db(), 52)
        self.assertIsNone(d["fitness"]["from"])
        self.assertGreater(d["fitness"]["since"], d["start"])
        self.assertEqual(d["changes"], [])
        self.assertEqual(d["prev"]["sessions"], 0)

    def test_changes_sorted_and_records_shared_with_weekly_report(self):
        from zmena import progress
        from zmena.athlete import _ctx
        conn = web.db()
        d = progress.progress_check(conn, 12)
        deltas = [c["change"] for c in d["changes"]]
        self.assertEqual(deltas, sorted(deltas, reverse=True))
        for c in d["changes"]:
            self.assertEqual(c["change"], c["to"] - c["from"])
        start = date.fromisoformat(d["start"])
        t0 = progress._end(start)
        import time as _t
        self.assertEqual(d["records"], coach.period_records(conn, _ctx(conn), t0, int(_t.time())))
        self.assertTrue(d["records"], "the demo athlete sets records in 12 weeks")


class Library(unittest.TestCase):
    """The Learn library's honesty rules are enforced, not just written down."""

    def raw(self):
        from zmena import library
        return json.loads(json.dumps(library._raw()))  # a deep copy we can break

    def test_catalogue_is_valid(self):
        from zmena import library
        self.assertEqual(library.validate(), [])

    def test_every_grade_and_topic_is_used_and_resolved(self):
        from zmena import library
        d = library.load()
        self.assertTrue(all(i["url"].startswith("https://") for i in d["items"]))
        self.assertTrue(all(s["url"].startswith("https://") for i in d["items"] for s in i["sources"]))
        self.assertEqual({i["topic"] for i in d["items"]}, set(d["topics"]))

    def test_uncertain_claims_must_say_so(self):
        from zmena import library
        d = self.raw()
        weak = next(i for i in d["items"] if i["grade"] == "limited")
        weak.pop("caveat")
        self.assertTrue(any("needs a caveat" in x for x in library.validate(d)))

    def test_graded_claims_need_a_study(self):
        from zmena import library
        d = self.raw()
        d["items"][0]["sources"] = []
        self.assertTrue(any("cites no study" in x for x in library.validate(d)))

    def test_videos_name_their_channel_and_sources_exist(self):
        from zmena import library
        d = self.raw()
        v = next(i for i in d["items"] if i["kind"] == "video")
        v.pop("channel")
        v["sources"] = ["no-such-study"]
        problems = library.validate(d)
        self.assertTrue(any("exact channel" in x for x in problems))
        self.assertTrue(any("unknown source" in x for x in problems))

    def test_deload_rule_admits_the_weak_evidence(self):
        """Zmena plans deloads; the catalogue must not oversell them."""
        from zmena import library
        rule = next(r for r in library.load()["zmena_rules"] if "deload" in r["rule"].lower())
        self.assertIn(rule["grade"], ("limited", "mixed"))
        self.assertIn("coleman2024", [s["id"] for s in rule["sources"]])

    def test_recovery_practices_follow_the_same_rules(self):
        from zmena import library
        d = self.raw()
        p = next(x for x in d["recovery_practices"]["items"] if x["grade"] == "moderate")
        p.pop("caveat")
        self.assertTrue(any("needs a caveat" in x for x in library.validate(d)))
        d = self.raw()
        d["recovery_practices"]["items"][0]["sources"] = ["nope"]
        self.assertTrue(any("unknown source nope" in x for x in library.validate(d)))
        self.assertEqual({p["kind"] for p in library.practices()["items"]}, set(recovery.KINDS))
        cold = next(p for p in library.practices()["items"] if p["kind"] == "cold")
        self.assertIn("roberts2015", [s["id"] for s in cold["sources"]])  # the cost to muscle gain is always shown


class RecoveryLog(Sandbox):
    """Sauna, cold, mobility: what you log by hand is validated, kept, and merged with what the watch records."""

    def test_rejects_bad_entries(self):
        today = date(2026, 6, 10)
        bad = [("massage", 10, None), ("sauna", 0, None), ("sauna", 241, None), ("sauna", True, None),
               ("sauna", "ten", None), ("sauna", float("nan"), None), ("sauna", 10, "2026-06-11"),
               ("sauna", 10, "2025-06-01"), ("sauna", 10, "10/06/2026"), ("sauna", None, None)]
        for kind, mins, day in bad:
            with self.subTest(kind=kind, mins=mins, day=day), self.assertRaises(ValueError):
                recovery.add(kind, mins, day, today=today)
        self.assertEqual(recovery.log_entries(), [])

    def test_add_remove_and_api(self):
        from fastapi import HTTPException
        e = web.recovery_log({"kind": "sauna", "minutes": 20})
        self.assertEqual(recovery.log_entries()[0]["id"], e["id"])
        out = web.recovery_api()
        self.assertEqual(out["summary"]["last7"]["sauna"], 20)
        self.assertEqual([p["kind"] for p in out["practices"]["items"]], list(recovery.KINDS))
        self.assertTrue(any(a["kind"] == "sauna" for a in out["advice"]))
        self.assertEqual(web.recovery_unlog(e["id"]), {"ok": True})
        with self.assertRaises(HTTPException):
            web.recovery_unlog(e["id"])
        with self.assertRaises(HTTPException):
            web.recovery_log({"kind": "sauna", "minutes": -5})

    def test_cold_advice_cites_the_lifting_trial(self):
        recovery.add("cold", 10)
        a = next(x for x in web.recovery_api()["advice"] if x["kind"] == "cold")
        self.assertEqual(a["sources"], ["roberts2015"])


class RecoveryAndMaps(Sandbox):
    """On the demo athlete: watch sessions count as recovery, and the forest events read as orienteering."""

    def setUp(self):
        super().setUp()
        from zmena import demo
        try:
            demo.build(self.tmp, log=lambda *a: None)
        except Exception:
            self.tearDown()
            raise

    def test_watch_sessions_count(self):
        s = web.recovery_api()["summary"]
        self.assertIn("mobility", s["watch_kinds"])  # the demo's Sunday yoga
        self.assertIn("breathwork", s["watch_kinds"])
        self.assertEqual(len(s["weeks"]), 8)
        self.assertTrue(all(len(v) == 8 for v in s["minutes"].values()))

    def test_orienteering_course_and_legs(self):
        runs = [a for a in web.activities() if a["orienteering"]]
        self.assertEqual(len(runs), 2)
        d = web.activity(runs[0]["id"])
        c = d["course"]
        self.assertFalse(d["suggest_orienteering"])  # already tagged: don't ask again
        self.assertEqual(len(c["controls"]), len(d["laps"]) - 1)
        self.assertEqual(c["legs"][-1]["to"], "F")
        for leg in c["legs"]:
            self.assertLessEqual(leg["efficiency"], 1.0)
            self.assertLessEqual(leg["straight_m"], leg["run_m"] + 25)  # GPS jitter aside, never shorter than straight
        self.assertTrue(any(l.get("costly") for l in c["legs"]))
        self.assertEqual(len(d["route"][0]), 6)
        self.assertEqual(d["track"], [p[:2] for p in d["route"]])

    def test_tag_endpoint(self):
        from fastapi import HTTPException
        run = next(a for a in web.activities() if a["sport"] == "running" and not a["orienteering"])
        self.assertIsNone(web.activity(run["id"])["course"])
        self.assertEqual(web.activity_tags(run["id"], {"orienteering": True})["tags"], {"orienteering": True})
        self.assertIsNotNone(web.activity(run["id"])["course"])
        self.assertEqual(web.activity_tags(run["id"], {"orienteering": False})["tags"], {"orienteering": False})
        self.assertFalse(next(a for a in web.activities() if a["id"] == run["id"])["orienteering"])
        self.assertEqual(web.activity_tags(run["id"], {"orienteering": None})["tags"], {})
        for bad in ({"orienteering": "yes"}, {"race": True}, {}):
            with self.subTest(bad=bad), self.assertRaises(HTTPException):
                web.activity_tags(run["id"], bad)
        with self.assertRaises(HTTPException):
            web.activity_tags(999999, {"orienteering": True})


class OrienteeringDetection(unittest.TestCase):
    lap = staticmethod(lambda d, s, trig="manual": {"distance_m": d, "elapsed_s": s, "trigger": trig})

    def test_uneven_even_paced_legs_are_suggested(self):
        laps = [self.lap(d, d * 0.45) for d in (420, 180, 610, 250, 330)]
        self.assertTrue(orienteering.looks_like_orienteering("running", laps))
        self.assertFalse(orienteering.looks_like_orienteering("running", laps, has_track=False))
        self.assertFalse(orienteering.looks_like_orienteering("cycling", laps))

    def test_intervals_are_not(self):
        """Real interval sessions: fast reps and walked recoveries alternate, so the pace spread is huge."""
        laps = [self.lap(958, 240), self.lap(373, 245), self.lap(923, 245), self.lap(329, 245), self.lap(896, 243)]
        self.assertFalse(orienteering.looks_like_orienteering("running", laps))
        self.assertFalse(orienteering.looks_like_orienteering("running", [self.lap(1000, 300, "distance")] * 6))

    def test_haversine(self):
        self.assertAlmostEqual(orienteering.haversine((51.5, 0), (51.5 + 1 / 111.32, 0)), 1000, delta=5)


if __name__ == "__main__":
    unittest.main()
