"""Plain-language findings, ranked. Each insight: level (critical/warning/good/info), area, title, body.

Thresholds come from the literature cited in science.py plus:
  protein 1.6 g/kg/day for muscle gain/retention (Morton et al. 2018, meta-analysis)
  weight loss above ~1 % body weight/week raises lean-mass loss risk (Helms et al. 2014)
  Foster monotony > 2.0 flags low day-to-day variation (overreaching risk)
"""

import time

from . import nutrition
from .analytics import athlete_profile, current_vdot

LEVEL_ORDER = {"critical": 0, "warning": 1, "good": 2, "info": 3}


def _ins(level, area, title, body):
    return {"level": level, "area": area, "title": title, "body": body}


def build(conn, load, readiness, profile=None) -> list[dict]:
    profile = profile or athlete_profile(conn)
    out = []
    now = time.time()

    # ---------------- training load
    if load.get("dates") and len(load["ctl"]) > 30:
        ctl, ctl28 = load["ctl"][-1], load["ctl"][-29]
        tsb, acwr = load["tsb"][-1], load["acwr"][-1]
        if ctl28 and ctl28 > 3:
            change = (ctl - ctl28) / ctl28 * 100
            if change <= -15:
                out.append(_ins("warning", "training", f"Fitness down {abs(change):.0f}% in 4 weeks",
                                "Your training load has been lower than your body is used to, so fitness is fading. "
                                "A small, steady increase (about 5–10% more weekly training time) reverses this."))
            elif change >= 10:
                out.append(_ins("good", "training", f"Fitness up {change:.0f}% in 4 weeks",
                                "You are building. Keep increases gradual and include an easier week every 3–4 weeks."))
        if acwr and acwr > 1.5:
            out.append(_ins("critical", "training", "Load spike",
                            f"This week's load is {acwr:.1f}× your recent average. Jumps above 1.5× are linked to more "
                            "injuries. Hold or reduce load for a few days."))
        elif acwr and acwr > 1.3:
            out.append(_ins("warning", "training", "Load climbing fast",
                            f"This week is {acwr:.1f}× your 4-week average. Fine for a short block; don't push it further yet."))
        if tsb < -20:
            out.append(_ins("warning", "training", "Carrying a lot of fatigue",
                            "Recent load is well above your fitness. Plan 2–3 easy days before the next hard session."))
        elif tsb > 15:
            out.append(_ins("info", "training", "Very fresh",
                            "You're well rested — a good time for a test, a race or a hard session. "
                            "If it lasts more than ~10 days, fitness starts to drop."))

    # ---------------- running
    last_run = conn.execute("SELECT MAX(start_time_t) FROM activities WHERE sport='running'").fetchone()[0]
    if last_run:
        days = int((now - last_run) / 86400)
        if days >= 14:
            out.append(_ins("info", "running", f"No runs for {days} days",
                            "Running fitness (especially tendons and running economy) fades within a few weeks. "
                            "Restart at about half your previous weekly distance, all at easy pace, and add ~10% per week."))
    vd, _ = current_vdot(conn)
    if vd and profile.get("vo2max_garmin") and profile["vo2max_garmin"] - vd > 6:
        out.append(_ins("info", "running", "Your engine is bigger than your race times",
                        f"Garmin estimates VO₂max {profile['vo2max_garmin']:.0f}, but your best efforts match VDOT {vd:.0f}. "
                        "Threshold runs and consistent easy mileage usually close this gap faster than more intervals."))
    dec = conn.execute(
        "SELECT a.start_time_t, m.decoupling_pct FROM activities a JOIN activity_metrics m ON m.activity_id=a.id "
        "WHERE a.sport='running' AND m.decoupling_pct IS NOT NULL ORDER BY a.start_time_t DESC LIMIT 5").fetchall()
    if len(dec) >= 3:
        high = [r for r in dec if r["decoupling_pct"] > 10]
        if len(high) >= 3:
            out.append(_ins("warning", "running", "Heart rate drifts a lot on longer runs",
                            f"{len(high)} of your last {len(dec)} runs had over 10% aerobic decoupling. "
                            "Run the first half slower — that builds the aerobic base that stops the drift."))

    # ---------------- strength
    since14 = now - 14 * 86400
    n_str = conn.execute("SELECT COUNT(*) FROM activities WHERE sub_sport='strength_training' AND start_time_t>=?",
                         (since14,)).fetchone()[0]
    if n_str >= 4:
        out.append(_ins("good", "strength", f"{n_str} strength sessions in 2 weeks",
                        "Consistent. Two or more sessions per muscle group per week is what drives progress."))
    elif n_str == 0:
        out.append(_ins("info", "strength", "No strength sessions in 2 weeks", "Strength fades slower than endurance, but a pause beyond 3 weeks starts to cost."))
    tot = conn.execute("SELECT COUNT(*), SUM(exercise='unlabeled') FROM sets WHERE set_type='active'").fetchone()
    if tot[0] and tot[1] / tot[0] > 0.4:
        out.append(_ins("info", "strength", f"{tot[1] / tot[0] * 100:.0f}% of your sets have no exercise name",
                        "Importing your workout-app log will label them automatically by matching times."))

    # ---------------- recovery
    hrv = conn.execute("SELECT * FROM hrv_nights ORDER BY date DESC LIMIT 1").fetchone()
    if hrv and hrv["status"] and hrv["status"] not in ("balanced", "None"):
        out.append(_ins("warning", "recovery", f"HRV status: {hrv['status']}",
                        "Your overnight HRV is outside your normal range — a sign of stress, illness or accumulated fatigue."))
    sleep = conn.execute("SELECT * FROM sleep_nights ORDER BY date DESC LIMIT 1").fetchone()
    if sleep and sleep["start_t"]:
        hours = (sleep["end_t"] - sleep["start_t"]) / 3600
        if hours < 6:
            out.append(_ins("warning", "recovery", f"Short night: {hours:.1f} h",
                            "Under 6 hours blunts recovery, strength gains and appetite control. "
                            "Keep today's training moderate and aim for an earlier night."))
    rhr = conn.execute("SELECT rhr, rhr_7d FROM daily_rhr ORDER BY date DESC LIMIT 1").fetchone()
    if rhr and rhr["rhr"] and rhr["rhr_7d"] and rhr["rhr"] - rhr["rhr_7d"] >= 5:
        out.append(_ins("warning", "recovery", "Resting heart rate is up",
                        f"{rhr['rhr']} bpm vs your usual {rhr['rhr_7d']}. Often an early sign of illness or fatigue."))

    # ---------------- nutrition
    nut = nutrition.summary(conn, 30)
    a7 = nut["avg7"]
    weight = nut["latest_trend"] or profile.get("weight_kg")
    if a7.get("protein") and weight:
        gkg = a7["protein"] / weight
        if gkg < 1.6:
            out.append(_ins("warning", "nutrition", f"Protein {gkg:.1f} g/kg — below target",
                            f"For strength gains aim for at least 1.6 g/kg (≈{1.6 * weight:.0f} g/day for you). "
                            f"Your 7-day average is {a7['protein']:.0f} g."))
        else:
            out.append(_ins("good", "nutrition", f"Protein on point: {gkg:.1f} g/kg",
                            "At or above the 1.6 g/kg that maximises muscle gain in studies."))
    if a7.get("kcal") and a7.get("expenditure"):
        bal = a7["kcal"] - a7["expenditure"]
        out.append(_ins("info", "nutrition", f"Energy balance: {bal:+.0f} kcal/day",
                        "7-day average intake vs MacroFactor's expenditure estimate. "
                        + ("A deficit this size on hard training weeks can hurt recovery." if bal < -600 else
                           "A surplus supports muscle gain; keep it modest (200–400 kcal) to limit fat gain." if bal > 150 else
                           "Roughly maintenance.")))
    if nut["weekly_rate_kg"] is not None and weight:
        pct = nut["weekly_rate_kg"] / weight * 100
        if pct < -1:
            out.append(_ins("warning", "nutrition", f"Losing {abs(nut['weekly_rate_kg']):.1f} kg/week",
                            f"That's {abs(pct):.1f}% of body weight per week. Above ~1% raises the risk of losing muscle; "
                            "slow it down or keep protein and lifting volume high."))
    if not nut["days"]:
        out.append(_ins("info", "nutrition", "Connect your nutrition",
                        "Import a MacroFactor export to see energy balance, protein per kg and weight trend next to your training."))

    if readiness.get("score") is not None and readiness["score"] < 55:
        out.insert(0, _ins("critical", "recovery", "Recovery day recommended", readiness["advice"]))

    out.sort(key=lambda i: LEVEL_ORDER[i["level"]])
    return out
