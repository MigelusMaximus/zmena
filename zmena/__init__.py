"""Zmena: local-first training intelligence built on Garmin FIT files."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
ARCHIVE_DIR = DATA_DIR / "fit"  # every original .fit file, kept forever
DB_PATH = DATA_DIR / "zmena.db"
