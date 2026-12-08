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
- [x] A/B variation in repeated full-body days

### Sprint 4: "Close the loop" (done 2026-12-08)
- [x] Plan memory (`data/plans.json`, survives rebuilds); today's session is frozen once shown, the rest of the week re-plans around it
- [x] Automatic matching of synced activities: done, partly done (too short, or a hard session done easy), moved (±1 day), swapped (trained, but something else), missed, extra
- [x] Plan vs reality: 4-week calendar, weekly adherence %, adherence in the weekly report, "you missed X" note in the plan
- [x] Real-life controls: "Can't train this day" (re-plans around it), "Done without watch", weekdays you're usually unavailable
- [x] Robustness: plan/settings files with a BOM load fine; an unreadable file is set aside, never overwritten
- [ ] Next: adherence-aware progression (don't add a day if last week was < 60%), adherence trend on Profile, streak of planned weeks hit
- [ ] **Push structured workouts to the watch** (write workout FIT files to `GARMIN/NewFiles`): no Garmin Connect needed
- [ ] Goals (race date, target weight, lift targets) with progress tracking
- [ ] Weekly report: what went well, what to change

### Sprint 5: "Audit" (done 2026-12-08, full report in [AUDIT.md](AUDIT.md))
- [x] First run: welcome page instead of a crash; every API endpoint works on an empty database
- [x] Phone layout: bottom tab bar, no sideways scrolling; tap-to-open tooltips; visible keyboard focus
- [x] One voice on Today: the plan drives the headline, readiness explains it
- [x] Strength load from session-RPE (lifting was underestimated about 4× by heart rate)
- [x] Starter mode for new or returning users; warm-up and rest lines in every lifting session; manual 1RM entry
- [x] Automated tests (`tests/`, standard library only)
- [ ] Next: RPE after each session, deload blocks, interference-aware scheduling, README pitch with demo-data screenshots, close DB connections per request

### Sprint 6: "Train smarter" (done 2026-12-08, audit follow-up)
- [x] Session RPE: a 1–10 rating on Today ("How hard was your last lift?") and on every strength activity; it sets that session's load at once. Order of trust: your rating, then the watch's, then a default of 7
- [x] Deload weeks: after 5 build weeks (3+ training days each), or after 3 when fatigue shows (low readiness, low recovery, load spike, lifts rated 9+). Same weights and paces, ~40% less volume, for 7 days. "I feel fresh, skip it" restarts the count
- [x] Interference-aware placement: no lower-body day in the 48 h before a threshold, interval or long run; no two key runs back to back
- [x] Progression waits for adherence: no extra training day if you completed under 60% of last week's plan
- [x] Demo athlete (`python -m zmena demo`): 20 weeks of synthetic runs, lifts, sleep, HRV and food, analysed by the real pipeline. For screenshots, the README and people without a Garmin
- [x] Engineering: DB connections closed after every request (and safe across threads), 25 MB upload cap, one data-folder switch (`use_data_dir`) for demo and tests
- [x] Tests: 35 (deload, interference, RPE round-trip, connection lifecycle, demo smoke test, parallel-write safety, demo wipe guard)
- [x] Review pass: fixed a race that could wipe the plan history under parallel requests (atomic, locked JSON writes). See AUDIT.md §8
- [ ] Next: README screenshots from the demo, a 3-step tour on first data, RPE for runs without heart rate, weekly-report share card

### Sprint 7: "Design v2: performance instrument" (done 2026-12-08)
- [x] Brand frame: ink sidebar in both themes, nav grouped into Coach / Data / Learn ("Profile" renamed "Shape")
- [x] Type: Barlow Condensed (bundled, OFL) for titles, section headings and key numbers; system sans for reading
- [x] Today: a scoreboard hero that leads with today's session and its steps, with readiness as a ring and its four components beside it. It replaces two separate cards
- [x] Plan: the week's theme on the same ink surface; RPE prompt as one compact row
- [x] Phones: 4 core tabs plus "More" (the data pages as a sheet) instead of a sideways-scrolling bar
- [x] README screenshots, share-card refresh and motion: done in Sprint 8

### Sprint 8: "Show it off" (done 2026-12-08)
- [x] README: a Today / Plan / Shape strip and both share cards, all from the demo athlete (`docs/img/`)
- [x] Share cards redrawn in the ink style with Barlow Condensed embedded, so they look the same in every browser. The shape card has a legend (now, weeks ago, goal)
- [x] New weekly-report card on Plan → Last week: verdict, days, hours and load against your 4-week average, up to 3 wins. Drawn in the browser, nothing uploaded
- [x] First-run tour: 3 steps on Today (session, readiness, Plan), shown once, closes on Esc, Skip or navigation, and stays above the phone tab bar
- [x] Motion: the readiness ring fills, meters grow, pages rise in. All of it is off when the system asks for reduced motion
- [x] Polish: "No data yet" instead of empty chart axes; a "How hard" tile on sessions without a training effect; friendly not-found, offline and error pages instead of raw API errors
- [x] Fixed: Plan hero stats overlapped "Add to calendar" between 1151 and ~1300 px wide
- [x] Demo athlete: cadence now follows pace (167–173 steps/min) instead of a flat 170

### Sprint 9: "Progress you can feel, science you can check" (done 2026-12-08)
- [x] **Progress check**: a full-screen story of the last 4 weeks, 12 weeks, 6 months or 12 months. It shows days trained (a calendar that fills in), hours by sport, km and kg, the fitness curve drawing itself, the hexagon morphing from then to now, records, skills unlocked and plan adherence, then your archetype and a share card. Controls: tap left or right, hold to pause, ←/→/Space/Esc. Reduced motion shows final values with no auto-advance. Open it from Today, from Shape (12 weeks), or at `#/progress/<weeks>`
- [x] Every number in it comes from the same code as the rest of the app (shape, load, records, skills, adherence), and tests check that it agrees. When the history is shorter than the period it says "built from zero since…" instead of a fake percentage. A decline is described neutrally
- [x] **Library** (`#/learn`): 29 free videos and papers across strength, running, hybrid, recovery, breathing and nutrition. Each has an evidence grade (strong, moderate, mixed, limited, or coaching practice) with the studies behind it, and a "what we couldn't check" caveat whenever it falls short of strong. It also shows Zmena's own 8 coaching rules with their grades. You can mark items done (stored locally), and plan sessions link to the relevant item
- [x] Library v2, after feedback that v1 was a wall of text:
  - a hero with the evidence scale as a picture, and the method one click away;
  - six topic tiles with their own line art in the sport's colour;
  - a "Start here" shelf that tours every topic, then one sideways-scrolling shelf per topic;
  - media cards showing only the preview, title, creator and grade; the takeaway, caveat and studies open in a side sheet (a bottom sheet on phones) with a deep link.

  Video previews are fetched by the Zmena server once, cached in `data/cache/thumbs`, and can be switched off. The browser never contacts YouTube. Papers and the no-preview mode get drawn covers.
- [x] `python -m zmena check-library` re-verifies the catalogue: every YouTube video is still published by the channel we credit (oEmbed), and every DOI resolves (Crossref). Tests enforce the honesty rules offline
- [x] **Charts**: time-range chips (4W, 3M, 6M, 1Y, All, remembered per chart), legend entries that show or hide a series, a table view, CSV export, full screen, and on per-run charts a click opens that run. Fitness and form share one range
- [x] Fixed: the sleep timeline was a blank box when there was no data; x-axis dates could collide on narrow cards

### Sprint 10: "Design v3: the whole app at Library quality" (done 2026-12-08)
- [x] One hero per page, on the Library's pattern: an ink surface with the topic's colour glow and line art, a display headline, one line of context and the page's 3–4 headline numbers. Plan, Activities, Running, Strength, Recovery, Nutrition, Goals and Guide all have one; on Shape the archetype card is the hero. The separate tile rows these heroes replace are gone
- [x] Sport identity is colour plus a glyph everywhere a session appears: activity rows, plan cards and Today's session
- [x] **Activities**: grouped by week, with each week's sessions, time, km run and a split bar by sport. Rows are links showing distance, time, pace or volume, average heart rate and load. Eight weeks at first, then "Show older weeks". The always-empty Effect column is gone
- [x] **Plan**: session cards have a sport-coloured header with the day and minutes. Lifts read as exercise · sets × reps · kg, and paces are bold. Warm-up and rest notes are one click away, and "Can't train this day" is a quiet chip. "How this plan is built" starts folded
- [x] **Today**: the four status tiles carry a 6-week trend line, and the lift-RPE prompt has the strength colour
- [x] **Guide**: five zone cards instead of a table, and a searchable glossary grouped by topic (each term expands to show how it's calculated)
- [x] **Recovery**: only the overnight charts that have data are drawn, and one note names what wasn't recorded. Trend charts with fewer than two readings are hidden instead of showing an empty box
- [x] **Goals**: one dense skills grid, each card naming its area in the area's colour, instead of half-empty rows per area
- [x] README screenshots retaken from the demo athlete
- [x] Progress check finale: the archetype name broke mid-word ("AEROBIC ENGIN / E"). Lines now break only between words, and a faint outline of your current shape sits behind the name
- [x] **Activity page**: a hero with the sport badge and the headline numbers (units never wrap). A strength session reads as one card per exercise with its sets as chips, plus estimated 1RM and kg moved; the set-by-set table is folded. Splits show a speed bar and seconds faster or slower than your average pace, and columns the watch never filled are dropped. Fixed: the "how hard was it" buttons on this page saved nothing
- [x] **Running**: training paces as five cards; race predictions without the Garmin column when the watch gave none; personal bests as record tiles linking to their run and marking new ones; form charts only when the watch measures them; all runs folded
- [x] **Strength**: one progress card per lift (best estimated 1RM, change since the first session, trend line, sets, reps, volume); all sessions folded
- [x] Running and Strength with no data show one "how to start" card instead of empty charts

### Sprint 11: "1% better recovery, and maps that work for orienteers" (done 2026-12-08)
- [x] **Recovery practices**: log a sauna, cold water, stretching or mobility, massage or foam rolling, and slow breathing in two taps (practice, minutes, date). Yoga and breathwork recorded on the watch count automatically. An 8-week chart shows minutes per practice; the log can be edited
- [x] **Evidence per practice**, graded under the Library's honesty rules (sauna limited; cold water, stretching, massage and slow breathing moderate), each with dose, timing, what's uncertain and the studies, all checked on Crossref. The page opens with the order of impact: sleep and food first, practices last
- [x] **Timing rules that apply to you**: if you use cold water, lifting days in the plan say to save it for a run or rest day (cold after every lift reduced muscle and strength gains in a 12-week trial). Rest days suggest the practices you actually do
- [x] **Run maps**: streets, topographic and satellite base maps (your choice is remembered); the route coloured by pace or heart rate on the sequential ramp, with a legend; km markers, start and finish; hovering any chart moves a cursor on the map
- [x] **Orienteering**: a run's laps become legs between controls, drawn in IOF overprint purple (triangle start, numbered circles, double-circle finish, leg lines). Each leg shows time, distance run, straight line, route efficiency, pace, HR and climb; the slowest legs per straight-line km are marked costly, and picking a leg zooms the map to your route on it
- [x] Zmena suggests orienteering for GPS runs with 4+ laps pressed by hand at uneven distances and an even pace (interval sessions are excluded by their alternating pace). One tap marks it, or dismisses the suggestion for good. Tags survive a database rebuild
- [x] Demo athlete: a recovery log, Sunday yoga and two forest orienteering events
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
- **2026-12-08** Adherence gives partial credit (moved = full, swapped and partly done = half): punishing life happening makes people stop opening the app. The plan never asks you to make up missed sessions.
- **2026-12-08** Recovery practices are graded by the same rules as the Library, and the page says first that sleep and food matter more. We log minutes, not a "recovery score": there's no evidence base for adding sauna and foam rolling into one number.
- **2026-12-08** Orienteering control positions are taken from where each lap was pressed, so it works from any watch file without importing a course. Importing the planned course (IOF XML) would show the real control sites; that's a later step.
- **2026-12-08** Base maps come from OpenStreetMap, OpenTopoMap and Esri imagery. Like the existing street map, the tile servers see which area you're viewing; your activities never leave your machine.
- **2026-12-08** Share cards are drawn in the browser (SVG to PNG) with the display font embedded; nothing is uploaded. Public images (README, cards) only ever come from the demo athlete.
- **2026-12-08** Lifting load uses session-RPE (Foster 2001) rather than heart rate alone, which misses most of the work of resistance training. The default is RPE 7 until per-session RPE logging exists; HR load wins when it is higher.
- **2026-12-08** New or returning users (no sessions in 28 days) get a starter week: 3 sessions at 70 % volume, no intervals. Habit before intensity.
- **2026-12-08** Today speaks with one voice: the plan decides, and readiness explains. Two cards that disagree make people trust neither.
- **2026-12-08** Deloads are triggered by the athlete's own history, not the calendar: 5 build weeks, or 3 with fatigue signs. A light week the athlete takes on their own counts, so nobody gets a deload right after a holiday.
- **2026-12-08** Interference is a placement cost, not a hard rule. The plan prefers 48 h between heavy legs and key runs, but a tight week can still fit everything.
- **2026-12-08** The demo athlete goes through the real analysis pipeline, so demo screenshots never drift from what users see. Public material never uses real training data.
- **2026-12-08** Design v2: the product had the look of a generic admin template. Zmena now owns an ink frame and a condensed "scoreboard" face for numbers, while body text stays in the system font for readability. Chart colours are unchanged (validated palette). The font is bundled because the app is local-first.
- **2026-12-08** The Library only lists free content, and every item states its evidence grade. "Coaching practice" is an honest grade, not a failure: it means experienced coaches agree but no trial has tested it. We grade our own rules the same way. Two come out weak (readiness-based adjustment: limited; planned deloads: limited, since a 2024 RCT found no benefit), and we say so in the app.
- **2026-12-08** Design v3 applies the Library's rules to every page: one visual hero, colour and imagery that carry identity, short blocks with detail one click away, and no box that only says "no data". Data stays in the validated palette; sport colours are its fixed categorical slots.
- **2026-12-08** The progress check celebrates without inventing: a period that starts before your history shows "built from zero", a drop is described as a fact and a way back, and nothing shames a quiet month.
