"""Copy activity FIT files into the archive and load them into SQLite, skipping duplicates."""

import hashlib
import shutil
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from .db import ACTIVITY_COLUMNS, LAP_COLUMNS, RECORD_COLUMNS, SET_COLUMNS
from .fitutil import iso
from .parser import parse_fit


@dataclass
class ImportResult:
    imported: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    failed: list[tuple[str, str]] = field(default_factory=list)
    new_ids: list[int] = field(default_factory=list)


def file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _insert_many(conn, table, columns, rows, aid):
    if not rows:
        return
    cols = ["activity_id", *columns]
    conn.executemany(
        f"INSERT INTO {table} ({','.join(cols)}) VALUES ({','.join('?' * len(cols))})",
        [(aid, *(r.get(c) for c in columns)) for r in rows],
    )


def import_file(conn: sqlite3.Connection, path: Path, archive_dir: Path, known: set[str]) -> int | None:
    """Returns the new activity id, or None if the file was already imported."""
    digest = file_hash(path)
    if digest in known:
        return None

    parsed = parse_fit(path)
    s = parsed.summary
    if not s.get("start_time_t"):
        raise ValueError("not an activity file (no session or records)")

    archive_dir.mkdir(parents=True, exist_ok=True)
    archived = archive_dir / (path.name if path.name.startswith(digest[:12]) else f"{digest[:12]}_{path.name}")
    if not archived.exists():
        shutil.copy2(path, archived)

    cols = list(ACTIVITY_COLUMNS)
    with conn:
        cur = conn.execute(
            f"INSERT INTO activities (file_hash, file_name, start_time, {','.join(cols)}) "
            f"VALUES (?,?,?,{','.join('?' * len(cols))})",
            (digest, archived.name, iso(s["start_time_t"]), *(s.get(c) for c in cols)),
        )
        aid = cur.lastrowid
        _insert_many(conn, "laps", LAP_COLUMNS, parsed.laps, aid)
        _insert_many(conn, "records", RECORD_COLUMNS, parsed.records, aid)
        _insert_many(conn, "sets", SET_COLUMNS, parsed.sets, aid)
        _insert_many(conn, "garmin_best_efforts", ["distance_m", "time_s", "start_t"],
                     parsed.best_efforts, aid)
        t = s["start_time_t"]
        for key, value in parsed.profile.items():
            conn.execute(
                "INSERT INTO athlete (key, value, t) VALUES (?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, t=excluded.t "
                "WHERE excluded.t >= athlete.t",
                (key, value, t),
            )
    known.add(digest)
    return aid


def import_folder(conn: sqlite3.Connection, folder: Path, archive_dir: Path) -> ImportResult:
    result = ImportResult()
    known = {row[0] for row in conn.execute("SELECT file_hash FROM activities")}
    files = sorted(p for p in folder.rglob("*") if p.is_file() and p.suffix.lower() == ".fit")
    for path in files:
        try:
            aid = import_file(conn, path, archive_dir, known)
            if aid is None:
                result.skipped.append(path.name)
            else:
                result.imported.append(path.name)
                result.new_ids.append(aid)
        except Exception as exc:  # one bad file shouldn't stop the batch
            result.failed.append((path.name, str(exc)))
    return result
