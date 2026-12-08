"""
Usage:
    python -m zmena watch              sync a USB-connected Garmin, import everything, analyze
    python -m zmena import <folder>    import every .fit file under a folder (e.g. a Garmin export)
    python -m zmena nutrition <file>   import a MacroFactor export (.xlsx/.csv): food, weight, expenditure
    python -m zmena rebuild            recreate the database from the archived FIT files
    python -m zmena analyze            recompute derived metrics
    python -m zmena list [-n 20]       show recent activities
    python -m zmena serve [--port N]   open the dashboard
    python -m zmena demo               try Zmena with a made-up athlete (no watch needed)
    python -m zmena devices            list what Windows shows under "This PC"
    python -m zmena check-library      re-verify every video and study link in the Learn library
"""

import argparse
import sys
from datetime import datetime

from . import ARCHIVE_DIR, DATA_DIR, DB_PATH
from .analytics import analyze_all
from .db import connect, schema_outdated
from .health import import_health
from .importer import import_folder
from .nutrition import import_nutrition

RAW_DIR = DATA_DIR / "watch"  # mirror of the watch's GARMIN folders
INBOX_DIR = RAW_DIR / "activity"
IMPORTS_DIR = DATA_DIR / "imports" / "nutrition"  # kept so rebuild can replay them


def _report(result, label="Activities"):
    print(f"{label}: imported {len(result.imported)}, skipped {len(result.skipped)} duplicate(s), "
          f"failed {len(result.failed)}")
    for name, err in result.failed:
        print(f"  ! {name}: {err}")


def _fmt_duration(seconds):
    if not seconds:
        return "-"
    s = int(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


def _fmt_pace(speed, sport):
    if not speed:
        return "-"
    if sport in ("running", "walking", "hiking"):
        sec = 1000 / speed
        return f"{int(sec // 60)}:{int(sec % 60):02d}/km"
    return f"{speed * 3.6:.1f} km/h"


def _db():
    if schema_outdated(DB_PATH):
        print("Database schema changed; rebuilding from archived FIT files...")
        return _rebuild()
    return connect(DB_PATH)


def _rebuild():
    for suffix in ("", "-wal", "-shm"):
        p = DB_PATH.with_name(DB_PATH.name + suffix)
        if p.exists():
            p.unlink()
    conn = connect(DB_PATH)
    _report(import_folder(conn, ARCHIVE_DIR, ARCHIVE_DIR))
    _import_extras(conn)
    for f in sorted(IMPORTS_DIR.glob("*")) if IMPORTS_DIR.exists() else []:
        import_nutrition(conn, f)
    analyze_all(conn)
    return conn


def _import_extras(conn):
    """Activity summaries (older devices / manual entries) and all health files."""
    summary = RAW_DIR / "summary"
    if summary.exists():
        _report(import_folder(conn, summary, ARCHIVE_DIR), "Activity summaries")
    counts = import_health(conn, RAW_DIR)
    if counts:
        print("Health files: " + ", ".join(f"{k} {v}" for k, v in counts.items()))


def cmd_list(conn, n):
    rows = conn.execute(
        "SELECT a.*, m.load, m.vdot FROM activities a LEFT JOIN activity_metrics m ON m.activity_id=a.id "
        "ORDER BY start_time_t DESC LIMIT ?", (n,)).fetchall()
    if not rows:
        print("No activities yet. Run `python -m zmena watch` or `python -m zmena import <folder>`.")
        return
    print(f"{'date':16}  {'sport':10}  {'dist':>8}  {'time':>8}  {'pace':>10}  {'HR':>4}  {'load':>5}")
    for r in rows:
        start = datetime.fromtimestamp(r["start_time_t"])
        dist = f"{r['distance_m'] / 1000:.2f} km" if r["distance_m"] else "-"
        sport = r["sport"] or "?"
        if sport == "training" and r["sub_sport"]:
            sport = r["sub_sport"].replace("_training", "")
        print(f"{start:%Y-%m-%d %H:%M}  {sport[:10]:10}  {dist:>8}  "
              f"{_fmt_duration(r['moving_s']):>8}  {_fmt_pace(r['avg_speed'], r['sport']):>10}  "
              f"{r['avg_hr'] or '-':>4}  {round(r['load']) if r['load'] is not None else '-':>5}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="zmena")
    sub = p.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("watch", help="sync a USB-connected Garmin, import and analyze")
    w.add_argument("--device", help="part of the device name, if auto-detect fails")
    i = sub.add_parser("import", help="import .fit files from a folder")
    i.add_argument("folder")
    nu = sub.add_parser("nutrition", help="import a MacroFactor (or similar) export")
    nu.add_argument("file")
    sub.add_parser("rebuild", help="recreate the database from archived files")
    sub.add_parser("analyze", help="recompute derived metrics")
    ls = sub.add_parser("list", help="show recent activities")
    ls.add_argument("-n", type=int, default=20)
    sv = sub.add_parser("serve", help="run the dashboard")
    sv.add_argument("--port", type=int, default=8765)
    sv.add_argument("--no-browser", action="store_true")
    sv.add_argument("--demo", action="store_true", help="serve the demo athlete in data/demo")
    dm = sub.add_parser("demo", help="generate a made-up athlete in data/demo and open it")
    dm.add_argument("--port", type=int, default=8765)
    dm.add_argument("--no-browser", action="store_true")
    sub.add_parser("devices", help="list devices under 'This PC'")
    sub.add_parser("check-library", help="re-verify every link in the Learn library (needs internet)")
    args = p.parse_args(argv)

    if args.cmd == "watch":
        from .garmin_mtp import WatchNotFound, pull_from_watch
        try:
            pull_from_watch(RAW_DIR, args.device)
        except WatchNotFound as exc:
            sys.exit(str(exc))
        conn = _db()
        _report(import_folder(conn, INBOX_DIR, ARCHIVE_DIR))
        _import_extras(conn)
        analyze_all(conn)
    elif args.cmd == "import":
        from pathlib import Path
        folder = Path(args.folder)
        if not folder.is_dir():
            sys.exit(f"Not a folder: {folder}")
        conn = _db()
        _report(import_folder(conn, folder, ARCHIVE_DIR))
        analyze_all(conn)
    elif args.cmd == "nutrition":
        import shutil
        from pathlib import Path
        src = Path(args.file)
        if not src.is_file():
            sys.exit(f"Not a file: {src}")
        IMPORTS_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, IMPORTS_DIR / src.name)
        res = import_nutrition(_db(), src)
        print(f"Imported {res['days']} days from {src.name}")
        for s in res["sheets"]:
            print("  " + s)
        if not res["sheets"]:
            print("  No recognisable columns found - send the file's header row so we can map it.")
    elif args.cmd == "rebuild":
        _rebuild()
    elif args.cmd == "analyze":
        analyze_all(_db())
    elif args.cmd == "list":
        cmd_list(_db(), args.n)
    elif args.cmd == "serve":
        from .web import serve
        if args.demo:
            from .demo import DEMO_DIR
            if not (DEMO_DIR / "zmena.db").exists():
                sys.exit("No demo yet: run  python -m zmena demo")
            serve(args.port, open_browser=not args.no_browser, data_dir=DEMO_DIR)
        else:
            _db().close()
            serve(args.port, open_browser=not args.no_browser)
    elif args.cmd == "demo":
        from .demo import build
        from .web import serve
        serve(args.port, open_browser=not args.no_browser, data_dir=build())
    elif args.cmd == "devices":
        from .garmin_mtp import list_devices
        for name in list_devices():
            print(name)
    elif args.cmd == "check-library":
        from . import library
        problems = library.validate()
        for x in problems:
            print("INVALID", x)
        bad = library.check_online()
        print(f"{len(problems)} catalogue problem(s), {bad} broken link(s)")
        sys.exit(1 if problems or bad else 0)


if __name__ == "__main__":
    main()
