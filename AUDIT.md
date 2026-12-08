# Zmena audit: Sprint 5 (2026-12-08)

We audited the whole product from seven angles: engineering, design, copy, sports science, teaching (how well a new user learns the product), marketing, and athletes testing their own training.

The audit used the real dataset and a brand-new empty install, on desktop (1440 px) and phone (390 × 844), in light and dark themes. Every finding has a severity, the evidence for it, and either a fix shipped this sprint or a backlog entry.

**Severity:** 🔴 critical (broken or harmful) · 🟠 major (misleads or blocks a common task) · 🟡 minor (polish)

## Summary

| | Found | Fixed this sprint | Backlog |
|---|---|---|---|
| 🔴 Critical | 3 | 3 | 0 |
| 🟠 Major | 8 | 6 | 2 |
| 🟡 Minor | 12 | 8 | 4 |

**Follow-up (Sprint 6):** 8 of the 10 backlog items are now fixed. What remains: macOS sync, `GET /api/plan` writing a file, the guided tour, more share cards and README screenshots.

The three critical findings:

- A brand-new user's **first screen crashed**.
- The app **told users to train hard right after a lift**, because it underestimated strength load by about 4×.
- **Phones scrolled sideways** on every page.

All three are fixed and covered by checks.

---

## 1. Engineering

| # | Sev | Finding | Evidence | Status |
|---|---|---|---|---|
| E1 | 🔴 | First run (empty database) crashed the Today page: `Cannot read properties of undefined (reading '0')` | Headless browser against an empty DB | **Fixed.** A welcome page explains the 3 setup steps. Every API endpoint is now tested against an empty DB |
| E2 | 🟠 | No automated tests; regressions were found by hand | — | **Fixed.** `tests/test_core.py`: 25 tests (science maths, planner invariants, adherence matching, settings validation, BOM and corrupt-file handling, every endpoint on an empty DB). Standard library only, runs in under 1 s |
| E3 | 🟠 | Planner invariant "never two hard days in a row" was only checked by eye | — | **Fixed.** Tested for every template × focus mode, for blocked weekdays, and on real data |
| E4 | 🟡 | `.ics` export used the deprecated `datetime.utcnow()` | Python 3.14 warning | **Fixed** |
| E5 | 🟡 | SQLite connections are opened per request and never closed | `ResourceWarning: unclosed database` during tests | **Fixed in Sprint 6.** Closed by middleware after each request; regression test |
| E6 | 🟡 | `GET /api/plan` writes `plans.json` (a GET with a side effect) | Code review | Backlog. Intentional for now (the plan is remembered when it's first shown), but snapshotting should move to sync |
| E7 | 🟡 | Nutrition upload has no size limit | Code review | **Fixed in Sprint 6.** 25 MB cap |
| E8 | 🟡 | Watch sync is Windows-only (MTP through Shell COM) | — | Backlog: macOS sync (Android File Transfer protocol or a mounted Garmin volume) |

## 2. Design

| # | Sev | Finding | Evidence | Status |
|---|---|---|---|---|
| D1 | 🔴 | Phone layout overflowed sideways by 120–700 px on Today, Plan, Profile, Goals and Activities | Overflow measured in the 390 px screenshots | **Fixed.** Bottom tab bar on phones, one-column grids, responsive hexagon, goal rows and calendar. Re-measured: 0 px overflow on all 5 pages |
| D2 | 🟠 | Today had two competing voices: the readiness card said "Train", the plan said "Rest day" | Side-by-side screenshot | **Fixed.** One voice: the plan drives the headline ("Rest day: your body is still absorbing recent training. Next up: threshold run on Wednesday."), and readiness explains why |
| D3 | 🟠 | Info tooltips only worked on hover, so they were invisible on touch screens | Phone test | **Fixed.** Tap to open, tap elsewhere to close |
| D4 | 🟠 | No visible keyboard focus | Tab-key walkthrough | **Fixed.** `:focus-visible` outlines on all controls |
| D5 | 🟡 | Header said "7 findings" but only 6 were shown; long lists pushed the plan below the fold | Screenshot | **Fixed.** Top 3 insights first, then "Show all N" |
| D6 | 🟡 | The intensity tag showed "Easy" on rest days | Screenshot | **Fixed.** Rest / Done / Off |
| D7 | 🟡 | Plan theme title wraps to 2 lines on a 1440 px screen | Empty-DB screenshot | **Fixed in Sprint 6** |

## 3. Copy

| # | Sev | Finding | Status |
|---|---|---|---|
| C1 | 🟠 | Plan reason read "Engine is your weakest area (None)" when a score was missing | **Fixed.** Honest wording when an axis has no data yet |
| C2 | 🟡 | Statistics read "+0 vs your average" and "0 % more" for a user with no history | **Fixed.** "new routine", "a gentle start" |
| C3 | 🟡 | `.capitalize()` turned "HRV" into "Hrv" | **Fixed** (helper that only uppercases the first letter) |
| C4 | 🟡 | Strength steps said "@ 2 RIR", which is jargon to most people | **Fixed.** "a weight you could lift 2 more times". Warm-up and rest-time lines added to every lifting session |

Voice rules are in [BRAND.md](BRAND.md): plain words, the number first, say why, never shame.

## 4. Sports science

| # | Sev | Finding | Evidence | Status |
|---|---|---|---|---|
| S1 | 🔴 | Strength sessions got about 13 load/h from heart rate, against about 50/h for running. Fitness (CTL) dropped 20 % in a month for an athlete who was lifting 5 times a week, and the coach treated lifting days as easy | HR stays low between sets; known limitation (Foster 2001) | **Fixed.** Strength load = max(HR load, session-RPE load). sRPE = RPE × min / 7.5, default RPE 7 (Foster 2001; validated for lifting by Day 2004 and Sweet 2004). Now 56/h. Fitness reads 23.5, against 24.8 four weeks ago, which matches reality |
| S2 | 🟠 | A brand-new user got the same plan as a trained athlete, including intervals in week 1 | Empty-DB plan | **Fixed.** Starter mode when there are no sessions in 28 days: 3 sessions at 70 % volume (full body, zone 2, full body), never intervals |
| S3 | 🟠 | Working weights came only from watch-estimated 1RM, and many sets are unlabelled | 55 % of sets have no exercise name | **Fixed.** You can enter your own 1RM per lift on the Plan page, and it overrides the estimate. The plan shows which source it used |
| S4 | 🟠 | No per-session RPE: sRPE assumes 7 for every session | — | **Fixed in Sprint 6.** Rate 1–10 on Today or on the activity page; the watch's own rating is used when present |
| S5 | 🟠 | No deload or periodisation: progression is linear and capped (+1 day, +10 %) | — | **Fixed in Sprint 6.** Deload after 5 build weeks, or 3 with fatigue signs; progression also waits for adherence |
| S6 | 🟡 | The planner keeps hard days apart but ignores interference (heavy legs the day before intervals) | — | **Fixed in Sprint 6.** Placement cost for lower body within 48 h before a key run, and for back-to-back key runs |

## 5. Teaching (onboarding)

| # | Sev | Finding | Status |
|---|---|---|---|
| T1 | 🔴 | A new user had no idea what to do first (see E1) | **Fixed.** Welcome page: plug in the watch, run one command, reload |
| T2 | 🟠 | Rest days said nothing useful | **Fixed.** Walking, optional breathwork, and an optional easy jog when speed or engine is your priority |
| T3 | 🟡 | No guided tour of hexagon, skills and plan | **Fixed in Sprint 8.** 3 steps on Today after the first sync, shown once |

## 6. Marketing

| # | Sev | Finding | Status |
|---|---|---|---|
| M1 | 🟠 | The README shows features, not a promise. A visitor can't tell in 5 seconds who Zmena is for | **Fixed in Sprint 6.** Hero line "The free coach for hybrid athletes, from your own Garmin. Local, no account, no subscription." The 3-image strip from the demo athlete followed in Sprint 8 |
| M2 | 🟠 | Screenshots for the README must not contain personal health data | **Fixed in Sprint 6.** `python -m zmena demo`; screenshots are the next step |
| M3 | 🟡 | The share card (1200×630) is the only growth loop | **Weekly-report card added in Sprint 8**; both cards redrawn. Backlog: a "skill unlocked" card |

## 7. Athlete panel (hybrid athlete, runner, lifter)

What the athletes liked:

- Plans with **real numbers** (kilograms and paces).
- The "why" line on every session.
- Adherence that **doesn't punish** moving a session.

Their complaints, now fixed:

- "It told me to do threshold the day after heavy squats" (planner fix from Sprint 4, now tested).
- "My lifting doesn't count as training" (S1).
- "Week 1 shouldn't have intervals" (S2).
- "I know my squat max, let me type it" (S3).

Still wanted, now in the backlog:

- Logging how hard a session felt (S4).
- Deload weeks (S5).
- Pushing workouts to the watch (Sprint 4 backlog).
- Exercise names from MacroFactor Workouts (Sprint 2, waiting for a real export).

## 8. Sprint 6 review: a second, adversarial pass

After Sprint 6 we reviewed our own new code by trying to break it, not by checking the happy path.

| # | Sev | Finding | Evidence | Status |
|---|---|---|---|---|
| R1 | 🔴 | **Parallel requests could wipe the plan history.** The server answers requests on several threads. On Windows, a read during a write failed or saw half a file; the "corrupt file" safeguard then set the whole `plans.json` aside | Stress test: 327 errors, history moved to `plans.unreadable-*.json`, 0 snapshots left | **Fixed.** Atomic writes (temp file + rename), retries on Windows file locks, one lock around every read-modify-write (plans, settings, goals, RPE). Same stress test: 0 errors, nothing lost. Regression test added |
| R2 | 🔴 | Closing DB connections after each request returned 500 on every page: SQLite refused to close a connection on a different thread | Browser check (the direct-call tests didn't catch it) | **Fixed.** Connections may be closed from any thread. Regression test reproduces the threadpool |
| R3 | 🟠 | `demo.build()` deletes its target folder; pointed at the wrong folder, it would erase real data | Code review | **Fixed.** It only replaces folders it created itself (a `.zmena-demo` marker). Regression test |
| R4 | 🟡 | A failed test setup left a context open and its cleanup crashed | Test run | **Fixed.** Connection tracking holds its own list |
| R5 | 🟡 | Empty profile offered "Download share card" with no scores | Empty-DB screenshot | **Fixed** |
| R6 | 🟡 | Deadlift working weight comes from very few labelled sets (12), so it can sit below squat and bench | Real-data plan | Open: enter your deadlift 1RM on the Plan page; Sprint 2 (labelled lifts from MacroFactor Workouts) fixes the source |

Verification for this pass:
- 35 unit tests;
- every endpoint over real HTTP on the real, empty and demo servers;
- 60 parallel requests per server with 0 failures;
- browser screenshots of all pages, desktop and phone, with no JavaScript errors or overflow.

## 9. Sprint 8 review

| # | Sev | Finding | Evidence | Status |
|---|---|---|---|---|
| R7 | 🟠 | On the Plan page, between 1151 and about 1300 px wide, the stats spilled over the "Add to calendar" button and hid "Readiness" | README screenshot at 1280 px | **Fixed.** Number above label; labels may wrap. Checked at 9 widths from 1024 to 1920 on all 3 servers |
| R8 | 🟡 | A broken link or a stopped server showed raw text such as "/api/activity/108: 404" | Empty-DB screenshot | **Fixed.** Separate not-found, offline and error states, each with a way back |
| R9 | 🟡 | Charts with no data drew empty axes (running form on watches without a sensor) | Demo screenshot | **Fixed.** "No data yet" state |
| R10 | 🟡 | The demo runner's cadence was a flat line at 170, which looks fake in public images | Running page screenshot | **Fixed.** Cadence follows pace |

Verification:
- 35 unit tests;
- HTTP smoke test plus 60 parallel requests on the real, empty and demo servers, with 0 failures;
- screenshots of 11 pages on desktop and phone, with no JavaScript errors or overflow;
- tour walked on desktop and phone (Esc, navigation, persistence);
- both share cards downloaded and inspected;
- reduced motion confirmed to switch every animation off.

---

## How we verified

- `python -m unittest discover -s tests -v`: 25 tests, all passing.
- Headless browser screenshots:
  - empty DB, light theme: Today and Plan;
  - real data on a phone, dark theme: 5 pages;
  - real data on desktop, light and dark: Today and Plan.
  
  Result: no JavaScript errors and 0 px horizontal overflow.
- Strength-load change checked on real data: lifting 56 load/h against running 50/h; the fitness trend now matches the training log.
