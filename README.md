# Zmena

**See what's changing.** A local-first, free training analytics app built on the raw FIT files from a Garmin watch.
No cloud and no subscription: your data stays in `data/`.

## Use

```powershell
python -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt

.\.venv\Scripts\python -m zmena watch     # plug in the watch: sync, import, analyze
.\.venv\Scripts\python -m zmena serve     # dashboard at http://127.0.0.1:8765
```

Nutrition: drop a MacroFactor export (.xlsx/.csv) on the **Nutrition** page, or run `python -m zmena nutrition <file>`.

Other commands: `import <folder>` (for example a Garmin Connect export), `rebuild`, `analyze`, `list`, `devices`.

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

## Layout

`zmena/garmin_mtp.py` handles the USB (MTP) sync · `parser.py` and `health.py` decode FIT files · `db.py` holds the SQLite schema ·
`analytics.py` and `trends.py` compute the metrics · `web.py` and `static/` are the dashboard.
The database is derived entirely from the archived originals in `data/fit/`, so `rebuild` is always safe.

Brand: see [BRAND.md](BRAND.md).
