"""Low-level FIT helpers shared by the activity and health parsers."""

from datetime import datetime, timezone
from pathlib import Path

import fitdecode

FIT_EPOCH = 631065600  # 1989-12-31T00:00:00Z as a unix timestamp
SEMICIRCLE_TO_DEG = 180.0 / 2**31
INVALID_U16 = 65534  # Garmin's "unknown" marker in enum arrays


def frames(path: Path):
    """Yield data messages, tolerating truncated files and CRC errors."""
    with fitdecode.FitReader(
        str(path),
        check_crc=fitdecode.CrcCheck.DISABLED,
        error_handling=fitdecode.ErrorHandling.IGNORE,
    ) as fit:
        for frame in fit:
            if isinstance(frame, fitdecode.FitDataMessage):
                yield frame


def fields(frame) -> dict:
    """Non-null fields keyed by name; undocumented ones keep the `unknown_N` name."""
    out = {}
    for fd in frame.fields:
        v = fd.value
        if v is None or (isinstance(v, tuple) and all(x is None for x in v)):
            continue
        out[fd.name] = v
    return out


def first(d: dict, *names):
    for n in names:
        v = d.get(n)
        if v is not None:
            return v
    return None


def unix(v) -> int | None:
    """datetime or raw FIT timestamp -> unix seconds."""
    if isinstance(v, datetime):
        if v.tzinfo is None:
            v = v.replace(tzinfo=timezone.utc)
        return int(v.timestamp())
    if isinstance(v, (int, float)) and v > 0:
        return int(v) + FIT_EPOCH
    return None


def iso(t: int | None) -> str | None:
    return None if t is None else datetime.fromtimestamp(t, tz=timezone.utc).isoformat()


def deg(semicircles):
    return None if semicircles is None else semicircles * SEMICIRCLE_TO_DEG


def resolve_ts16(last_full: int, ts16: int) -> int:
    """Expand a 16-bit rolling FIT timestamp using the last full timestamp seen (unix)."""
    fit_last = last_full - FIT_EPOCH
    fit_t = fit_last + ((ts16 - (fit_last & 0xFFFF)) & 0xFFFF)
    return fit_t + FIT_EPOCH


def local_date(t: int) -> str:
    """Calendar date in this computer's local time zone (handles DST per timestamp)."""
    return datetime.fromtimestamp(t).date().isoformat()
