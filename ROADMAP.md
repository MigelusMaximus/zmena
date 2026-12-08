# Zmena: product roadmap

*See what's changing.* Brand: [BRAND.md](BRAND.md).

## Vision
**The training brain for hybrid athletes who want to be complete**: strong, fast, a big engine,
consistent and recovered, with no weak link. It reads everything the Garmin watch,
your nutrition app and your workout app record, and turns that into one honest answer each day:
*what should I do today, and is it working?* Free, local-first, no subscription.

**Why we win against Strava:** Strava is a social feed with analytics behind a paywall. It barely
understands strength training, ignores nutrition, and never tells you what to do next. We compete
on depth (raw FIT decoding), the combined picture (training + recovery + nutrition) and plain-language coaching.

## Who it is for (v1 persona)
**Primary: the hybrid athlete.** Single-sport athletes get the same app tailored by a focus mode (Running / Strength).

A hybrid athlete who lifts 3–4×/week, runs, tracks food in MacroFactor and logs lifts in a workout
app. They want to get stronger and fitter without overreaching, and they don't want to learn the term CTL.

## Product principles
1. **Answer first, data second.** Every screen opens with a plain-language verdict; charts back it up.
2. **Plain words, science underneath.** "Fitness", not "CTL"; the formula is one tap away, never hidden.
3. **Every number has a meaning.** Show whether a value is good, normal or a warning, not just the value.
4. **Your data stays yours.** Local files, open formats, no account.
5. **Honest about uncertainty.** When a model disagrees with Garmin, show both and say why.

## Team hats
| Hat | Owns |
|---|---|
| Product | roadmap, priorities, what "done" means |
| Design | readability, information hierarchy, charts that answer a question |
| Engineering | sync, importers, data model, performance |
| Sports science | formulas, thresholds, advice text, citations |

## Roadmap

### Sprint 1: "Make it readable, add nutrition" (done 2026-12-08; MacroFactor import waiting on a real export to verify)
- [x] Design system v2: bigger type, stronger contrast, one accent colour per chart, full-height nav with icons
- [x] Insights engine: a ranked list of plain-language findings (good / watch out / info) at the top of every page
- [x] Glossary tooltips: every metric gets a plain name, a one-line meaning and the source
- [x] Today page rebuilt around "what should I do today"
- [x] Activity page: verdicts per metric group (effort, efficiency, running form), single-colour charts
- [x] MacroFactor import (export file): calories, macros, weight, trend weight, expenditure
- [x] Nutrition & body page: energy balance, protein per kg, weight trend vs training

### Sprint 1.5: "Athlete shape" (done 2026-12-08)
- [x] Profile page: six-axis hexagon (Engine, Speed, Strength, Volume, Consistency, Recovery), each 0–100 with its reference and a data-confidence label
- [x] Now vs 8 weeks ago overlay, 6-month sparkline per axis, "biggest change" callout
- [x] Athlete type (archetype) and one "focus next" recommendation from the weakest well-measured axis
- [x] Downloadable 1200×630 share card (PNG)
- [x] Birth-year setting (kept in `data/settings.json`, survives rebuilds); default decoded from the watch profile
- [ ] Next: a compact shape card on Today; per-sport shapes (runner vs lifter); goal shape ("where I want to be") overlay

### Sprint 1.6: "Complete athlete" (done 2026-12-08)
- [x] Focus mode (Hybrid / Running / Strength): reweights the overall score (Hybrid, Runner or Lifter score), picks "focus next" from the axes that matter, reorders skills and the nav
- [x] Goals: race times, lift 1RMs, VO₂max, training days/hours, body weight; progress from your starting point, pace vs deadline
- [x] Goal suggestions generated from your next skill level
- [x] Goal shape: target hexagon with presets (Complete / Runner / Lifter), shown on Profile; "focus next" targets the biggest gap
- [x] Skills: 13 levelled benchmarks across hybrid, running, strength, engine, consistency and recovery, unlocked from watch data
- [ ] Next: goal projection ("at this rate you reach it by…"), skill unlock notifications on Today, mobility and body-composition skills, more focus modes (cycling, swimming, team sport)

### Sprint 2: "Close the strength gap"
- [ ] Workout-app import (MacroFactor Workouts / CSV): exercise names, sets, reps, load, RIR
- [ ] Merge app sets with watch sessions by time, so watch HR plus app exercise names gives fully labelled lifts
- [ ] Muscle-group volume per week vs the 10–20 hard-set guideline
- [ ] Progression alerts (stalled lifts, new e1RM PRs)
- [ ] Strength axis uses labelled lifts from the app import: today 55% of sets are unlabelled, so the axis is marked "some data"

### Sprint 3: "Coach mode" (pulled forward; done 2026-12-08 except watch push)
- [x] Rolling 7-day plan from focus, goal-shape gap, readiness, load and history: real prescriptions (weights from your e1RM at 2 RIR, Daniels paces, Friel HR zones)
- [x] Placement search: never two hard days in a row (recent real sessions count), even spacing, long run at the weekend, key session first
- [x] Safe progression: at most +1 training day and ~10% more time; holds steady when the load spike, readiness or recovery say so
- [x] Plan page, "Today's plan" on Today, calendar export (.ics)
- [x] Goal forecast ("at this rate: date"), robust Theil–Sen trend over 16 weeks, vs deadline
- [x] Weekly report: days, hours and load vs 4-week average, shape changes, skills unlocked, PRs
- [x] "Within reach" on Today: nearly unlocked skills and goal forecasts
- [x] Fix: "Today/Yesterday" labels now use calendar days
- [ ] Next: mark planned sessions done automatically by matching synced activities; swap/skip a session; A/B variation in repeated full-body days
- [ ] **Push structured workouts to the watch** (write workout FIT files to `GARMIN/NewFiles`): no Garmin Connect needed
- [ ] Goals (race date, target weight, lift targets) with progress tracking
- [ ] Weekly report: what went well, what to change

### Backlog
- Auto-sync when the watch is plugged in (tray app)
- Garmin Connect / Strava export import for full history
- Body Battery decoding, sleep-need model, HRV trend with smallest worthwhile change
- Route heatmap, gear (shoe) mileage, calendar view
- Phone-friendly view (PWA), notes and tags per activity

## Decisions log
- **2026-12-08** Local-first Python + SQLite + web UI. The DB is derived from archived FIT files, so it can always be rebuilt.
- **2026-12-08** MacroFactor has no public API, so we import its in-app data export. The importer matches columns by name so format changes don't break it.
- **2026-12-08** Renamed fitlog to Zmena (Slovak for *change*). Package `zmena`, command `python -m zmena`, database `data/zmena.db`.
- **2026-12-08** Athlete shape scores are percentiles where real population norms exist (VO₂max and VDOT vs Cooper Institute tables by age and sex) and anchored scales elsewhere (strength standards, WHO activity guideline). Every axis shows its reference and confidence; no axis is invented when data is missing.
- **2026-12-08** Zmena is positioned for hybrid athletes; single-sport users get a focus mode instead of a different app. Hybrid weighting is equal across the six axes, because the hybrid goal is no weak link.
- **2026-12-08** Skills are all-time achievements (they never go down); goals measure from where you started; the hexagon shows current state. Three time frames, three tools.
- **2026-12-08** The coach is rule-based and explains every choice, not a black box: each rule maps to a cited principle, and each session says why it's there. ML can come later once we have outcome data.
