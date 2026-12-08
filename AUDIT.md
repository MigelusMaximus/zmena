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

## 10. Sprint 9 review

| # | Sev | Finding | Evidence | Status |
|---|---|---|---|---|
| R11 | 🔴 | Progress check finale: "Download card", "Watch again" and the period chips couldn't be clicked; the invisible tap zones sat on top. An animated wrapper creates its own stacking context, so the buttons' z-index didn't help | Browser test: share click timed out; `elementFromPoint` hit the tap zone | **Fixed.** The slide layer sits above the tap zones and only real controls take clicks. Regression check on every finale control |
| R12 | 🟠 | Opening the progress check twice quickly, or closing it while it loaded, could leave an extra overlay | Code review, then a browser test | **Fixed.** Only the latest open survives. Tested |
| R13 | 🟠 | The empty-database progress check couldn't be closed with Esc | Browser test on the empty server | **Fixed** |
| R14 | 🟠 | Copy: "No axis moved by more than a point" even when an axis dropped a lot; a 12-month check on 5 months of history would have said "fitness up 3,950%" | Real-data and demo runs | **Fixed.** Honest wording for a decline; "built from zero since…" when there is no before. Unit tests |
| R15 | 🟡 | Records list overflowed the screen at 7 records; the calendar was transposed for 4 weeks; the "%" sat under the number | Slide screenshots | **Fixed** |
| R16 | 🟡 | Sleep timeline: a blank box when there was no data (pre-existing) | Chart-tools test | **Fixed.** "No data yet" |
| R17 | 🟡 | Full-screen chart stayed small: the animated page wrapper trapped `position: fixed` | Browser test (chart 240 px tall) | **Fixed.** The card moves to the page root while expanded, then goes back |
| R18 | 🟠 | The Library was a wall of 29 text cards: no images, every card carrying its takeaway, caveat and sources, with the grading method on top | Founder feedback; full-page screenshot | **Redesigned.** Tiles, shelves and media cards with previews; details in a sheet. Tested with 24 browser checks on phone, tablet and desktop, on real, empty and demo data |
| R19 | 🟡 | Previews could have leaked a request to YouTube from the browser, or turned the server into an open image proxy | Design review | **Prevented.** The server fetches only ids in the catalogue, caches them, and backs off after a failure. A switch turns previews off. Unit tests stub the network; a browser test asserts no third-party requests |
| E1 | ℹ️ | Evidence check of our own rules: readiness-based adjustment and planned deloads are graded *limited*, and ACWR *mixed* | Library, Coleman 2024 RCT, Impellizzeri 2020 | **Disclosed** in the app. Product decision pending: keep deloads optional? |

Verification:
- 52 unit tests;
- HTTP smoke test plus 60 parallel requests (including progress) on the real, empty and demo servers, with 0 failures;
- the progress story played on desktop and phone, at 4, 12 and 52 weeks, on real and demo data, with 18 control checks each, plus reduced motion and the empty state;
- 30 chart-tool checks at 390, 1024, 1280 and 1440 px;
- screenshots of 12 pages in 5 server, theme and viewport setups, with no JavaScript errors;
- all 64 library links verified online.

## 11. Sprint 10 review (Design v3)

| # | Sev | Finding | Evidence | Status |
|---|---|---|---|---|
| D1 | 🟠 | Outside the Library the app still looked like an admin template: bullet walls on Plan, a 108-row table on Activities, a 28-row text list on Guide | Founder feedback; full-page screenshots of every page | **Redesigned** (see ROADMAP, Sprint 10) |
| D2 | 🟡 | Activities had an "Effect" column that was empty for almost every session | Demo and real screenshots | **Removed** |
| D3 | 🟡 | Recovery showed up to six "No data yet" boxes, and "Sleep stages: No data" above a full set of sleep scores | Demo screenshot | **Fixed.** Only cards with data are drawn; one note lists the rest |
| D5 | 🔴 | Progress check finale broke the archetype mid-word ("AEROBIC ENGIN / E"). Each letter is its own animated inline box, so the browser could wrap between any two letters | Founder screenshot at 1704 px | **Fixed.** Letters are grouped per word and a line only breaks between words; the name is balanced over two lines when needed, and a faint outline of your current shape sits behind it. Regression test: all 9 archetype names at 320, 390, 768, 1280 and 1704 px, on demo and real data |
| D6 | 🔴 | The RPE buttons on the activity page did nothing: the widget was drawn but never wired, so a lift rated there kept the default load | Found while redesigning the page | **Fixed.** Browser test clicks 6, checks the server stored it, then restores |
| D7 | 🟡 | Hero and tile numbers wrapped their unit onto a second line ("11.29 / km") | Screenshot at 1440 px | **Fixed.** Units are set small beside the number; a test checks no hero number wraps |
| D8 | 🟡 | Empty columns and charts: Garmin predictions, split power and cadence, three running-form charts, and empty Running and Strength pages showing a dozen "No data yet" boxes | Demo and empty-database screenshots | **Fixed.** Empty columns and charts are dropped, and an empty page gets one "how to start" card. Tests on every server |
| D4 | 🟡 | Activity rows on Today were clickable `div`s, which can't be reached with the keyboard | Code review | **Fixed.** They are links now, as on Activities |

Verification:
- 52 unit tests;
- HTTP smoke test plus 60 parallel requests on the real, empty and demo servers, with 0 failures;
- 52 Design v3 browser checks (39 at first, 13 added for the activity, Running and Strength pages) on demo and real data at desktop width and on the empty and demo servers on a phone. They cover one hero per page, week grouping and filters, links, lift parsing, the glossary covering every term, and no empty Recovery boxes;
- the Library, chart-tool and progress-check suites rerun with 0 failures;
- screenshots of 11 pages in 6 server, theme and viewport setups, with no JavaScript errors and no horizontal overflow.

## 12. Sprint 11 review (recovery practices, maps, orienteering)

| # | Sev | Finding | Evidence | Status |
|---|---|---|---|---|
| S1 | 🟠 | Any JavaScript error while drawing a page showed "Zmena isn't running", because the error screen treated every `TypeError` as a failed connection | Found when the Recovery page hit a stale server | **Fixed.** Only a failed request counts as offline |
| S2 | 🟠 | In dark mode the orienteering route took the theme's near-white text colour and vanished against its white outline on the light map | Phone screenshot, dark theme | **Fixed.** Map ink is fixed dark, because the tiles are always light. Browser regression test |
| S3 | 🟡 | The dark theme's palest pace colour was almost invisible on the light map tiles | Same screenshots | **Fixed.** The map uses the light theme's ramp in both themes. Browser regression test |
| S4 | 🟡 | A naive "uneven manual laps = orienteering" rule flagged all 5 of the founder's interval sessions | Real data: fast reps and walked recoveries alternate | **Fixed** before shipping: the suggestion also needs an even pace. 0 false suggestions on 207 real activities |
| S5 | 🟡 | The 5-colour practice chart first failed the colour-blindness check (pink next to teal) | Palette validator | **Fixed.** Stacking order chosen so every neighbour passes in light and dark |
| S6 | 🟢 | "Costly" legs included the short taped run-in to the finish | Demo course | **Fixed.** The finish leg is not ranked |

Verification:
- 62 unit tests (10 new: log validation and API, watch sessions counting, honesty rules on practices, orienteering detection on real interval laps, course geometry, tag endpoint);
- HTTP smoke test plus a 70-request parallel burst on the real, empty and demo servers, with 0 failures. Adversarial checks of the new endpoints: 15 malformed bodies rejected with 400/422 and never 500, path tricks in ids, and 40 parallel logs then 40 parallel deletes with none lost;
- 39 Sprint 11 browser checks on demo (desktop and phone), the empty server and real data (logging and deleting, every map, the course, leg selection, chart-to-map cursor, tagging, dark-mode inks);
- Design v3, Library, chart-tool, progress-check and finale suites rerun, all passing.

---

## How we verified

- `python -m unittest discover -s tests -v`: 25 tests, all passing.
- Headless browser screenshots:
  - empty DB, light theme: Today and Plan;
  - real data on a phone, dark theme: 5 pages;
  - real data on desktop, light and dark: Today and Plan.
  
  Result: no JavaScript errors and 0 px horizontal overflow.
- Strength-load change checked on real data: lifting 56 load/h against running 50/h; the fitness trend now matches the training log.
