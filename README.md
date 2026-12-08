# Zmena

**The free coach for hybrid athletes, from your own Garmin.** Local, no account, no subscription.

Zmena reads the raw FIT files from your watch and turns them into one answer each morning: what to do today, and why.

- **A real plan.** A rolling 7-day week with your weights in kg and your paces. It never puts two hard days in a row and keeps heavy legs away from key runs. A lighter deload week comes when you've earned it.
- **Your athlete shape.** Engine, speed, strength, volume, consistency and recovery, compared with real population norms.
- **Honest progress.** Goals with forecasts, 13 skills to unlock, and a plan-vs-reality calendar that doesn't punish you for moving a session.
- **Lifting counts.** Heart rate can't see strength training, so Zmena uses how hard the session felt (session RPE).
- **Progress check.** Your last 4 weeks, 12 weeks, 6 months or year as a short animated story: days, hours, records, your shape morphing from then to now. Every number is one the rest of the app agrees with.
- **A library you can check.** Free videos and papers on lifting, running, recovery and breathing. Each one is graded by the evidence behind it, cites its studies, and says when we couldn't verify something. Zmena's own coaching rules are graded the same way. Video previews are fetched once by your own Zmena server and cached locally, so your browser never talks to YouTube, and you can switch them off.
- **Recovery, the last 1%.** Log sauna, cold water, stretching, massage and slow breathing in two taps; watch yoga and breathwork count automatically. Each practice shows its evidence grade, dose and timing, and the plan knows your habits (no cold plunge after lifting if you're building muscle).
- **Maps for runners and orienteers.** Street, topographic and satellite maps; the route coloured by pace or heart rate; a map cursor that follows the charts. Orienteering runs show the course in IOF style, with each leg's route efficiency and the legs that cost you time.
- **Charts you can dig into.** Time ranges, show or hide series, a table view, CSV export, full screen, and click a run to open it.

Your data stays in `data/` on your computer.

| Today | Your week | Athlete shape |
|---|---|---|
| [![Today: the session, why, and readiness](docs/img/today.png)](docs/img/today.png) | [![Plan: 7 days with real weights and paces](docs/img/plan.png)](docs/img/plan.png) | [![Athlete shape: six scores against a goal](docs/img/shape.png)](docs/img/shape.png) |

<sub>All screenshots show the built-in demo athlete (`python -m zmena demo`), never a real person's data.</sub>

| Recovery practices | Orienteering course |
|---|---|
| [![Recovery: log a sauna or cold plunge, minutes per week, and timing advice with its evidence grade](docs/img/recovery.png)](docs/img/recovery.png) | [![Orienteering: controls in IOF style over a topographic map, with the route run](docs/img/orienteering.png)](docs/img/orienteering.png) |

**Share what's changing.** One click turns your shape or your week into a 1200×630 card. It's drawn in your browser and nothing is uploaded.

<p><img src="docs/img/share-shape.png" width="49%" alt="Athlete shape share card"> <img src="docs/img/share-week.png" width="49%" alt="Weekly report share card"></p>

**See how far you've come.** The progress check plays your training back as a story and ends with a card you can share.

<p><img src="docs/img/progress-days.png" width="24%" alt="Progress check: training days"> <img src="docs/img/progress-shape.png" width="24%" alt="Progress check: shape then and now"> <img src="docs/img/progress-finale.png" width="24%" alt="Progress check: your archetype"></p>
<p><img src="docs/img/share-progress.png" width="49%" alt="Progress check share card"></p>

## Try it without a watch

```powershell
python -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m zmena demo      # a made-up athlete, 20 weeks of training, opens the dashboard
```

The demo athlete lives in `data/demo/` and never mixes with your own data. Reopen it later with `serve --demo`.

## Use

```powershell
python -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt

.\.venv\Scripts\python -m zmena watch     # plug in the watch: sync, import, analyze
.\.venv\Scripts\python -m zmena serve     # dashboard at http://127.0.0.1:8765
```

Nutrition: drop a MacroFactor export (.xlsx/.csv) on the **Nutrition** page, or run `python -m zmena nutrition <file>`.

Other commands: `import <folder>` (for example a Garmin Connect export), `rebuild`, `analyze`, `list`, `devices`,
`check-library` (re-verifies every Library link: video channels by YouTube oEmbed, papers by Crossref).

**Sync every day or two.** The watch keeps only about the last day of all-day health data
(sleep, HRV, stress, SpO2, resting HR). Zmena accumulates it, so history builds up from your first sync.

## What it reads from the watch (Forerunner 255)

| Watch folder | Contents |
|---|---|
| `Activity` | every activity: GPS, HR, pace, power, cadence, running dynamics, respiration, laps, strength sets |
| `Monitor` | all-day HR, steps, stress, respiration, SpO2, resting HR |
| `Sleep` | sleep window, stages, sleep score and its sub-scores |
| `HRVStatus` | 5-minute overnight rMSSD, nightly average, baseline range, status |
| `Metrics` | Garmin race predictor (undocumented msg 339) |
| `Records`, `Totals` | personal records (undocumented msg 114), lifetime totals |
| `SUMMARY` | activity summaries from older devices and manual entries |

Undocumented values decoded from activity files include VO2max, recovery time, performance
condition, aerobic/anaerobic Training Effect (msg 140), LTHR (msg 79) and best efforts (msg 113).
Wallet, apps and debug files are never read.

## What it computes

The formulas and their sources are in [zmena/science.py](zmena/science.py):

- training load (hrTSS from Banister TRIMP, rTSS), fitness, fatigue and form (CTL/ATL/TSB)
- acute:chronic workload ratio, monotony and strain
- VDOT, Daniels training paces, and race predictions (VDOT, Riegel and Garmin side by side)
- critical speed and D′, grade-adjusted and normalized pace (Minetti), efficiency factor, aerobic decoupling
- best efforts at standard distances from second-by-second data
- strength: volume, estimated 1RM (Epley/Brzycki), progression per exercise
- a transparent readiness score from HRV, sleep, resting HR and training form
- athlete shape: six 0–100 scores (engine, speed, strength, volume, consistency, recovery) on real population norms
- goals with forecasts, 13 levelled skills, and focus modes (hybrid, running, strength)
- coach: a rolling 7-day plan with weights and paces from your own data, a weekly report, and calendar export
- plan vs reality: synced activities are matched to the plan automatically (done, moved, swapped, missed), with weekly adherence

## Layout

`zmena/garmin_mtp.py` handles the USB (MTP) sync · `parser.py` and `health.py` decode FIT files · `db.py` holds the SQLite schema ·
`analytics.py` and `trends.py` compute the metrics · `progress.py` builds the progress check · `recovery.py` keeps the
recovery log · `orienteering.py` turns laps into legs · `library.json` is the
Library catalogue (edit it, then run `check-library`) · `web.py` and `static/` are the dashboard.
The database is derived entirely from the archived originals in `data/fit/`, so `rebuild` is always safe.

Brand: see [BRAND.md](BRAND.md).

## Tests

```
python -m unittest discover -s tests -v
```

The tests use temporary copies of your data and never touch `data/`. The latest audit is in [AUDIT.md](AUDIT.md), and the plans are in [ROADMAP.md](ROADMAP.md).
