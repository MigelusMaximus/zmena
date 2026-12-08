"""Pull FIT files off a Garmin watch connected over USB.

Newer Garmins (Forerunner 255 included) connect as MTP devices, not drive letters,
so normal file APIs can't see them. We use the Windows Shell (the same API Explorer
uses) to browse "This PC\\<watch>\\Internal Storage\\GARMIN\\..." and copy files out.
"""

import re
import sys
import time
from pathlib import Path

DEVICE_PATTERN = re.compile(r"garmin|forerunner|fenix|f[eē]nix|epix|venu|vivoactive|instinct|enduro|edge", re.I)
THIS_PC = 17  # ssfDRIVES

# Folders under GARMIN\ that hold training/health FIT data. Anything else on the
# watch (wallet, apps, debug logs, maps) is deliberately never copied.
SYNC_FOLDERS = {
    "Activity": "activity",         # every recorded activity
    "Monitor": "monitor",           # all-day HR, steps, stress, body battery, respiration
    "Sleep": "sleep",               # sleep stages / score
    "HRVStatus": "hrv",             # overnight HRV
    "Metrics": "metrics",           # VO2max, training status, load, race predictions
    "Debug/MetricsBackup": "metrics_backup",
    "Records": "records",           # personal records
    "Totals": "totals",             # lifetime totals per sport
    "Settings": "settings",         # user profile, zones
    "SUMMARY": "summary",
    "Courses": "courses",
    "Workouts": "workouts",
    "Coach": "coach",               # Garmin Coach plan
}


class WatchNotFound(RuntimeError):
    pass


def _shell():
    if sys.platform != "win32":
        raise RuntimeError("USB import via MTP is Windows-only; use `import <folder>` instead.")
    import win32com.client  # pywin32
    return win32com.client.Dispatch("Shell.Application")


def _child(folder, name):
    for item in folder.Items():
        if item.IsFolder and item.Name.lower() == name.lower():
            return item.GetFolder
    return None


def list_devices() -> list[str]:
    return [item.Name for item in _shell().NameSpace(THIS_PC).Items()]


def find_garmin_folder(device_name: str | None = None):
    pc = _shell().NameSpace(THIS_PC)
    for item in pc.Items():
        name = item.Name
        if device_name and device_name.lower() not in name.lower():
            continue
        if not device_name and not DEVICE_PATTERN.search(name):
            continue
        # Storage is usually "Internal Storage" or "Primary"; try every top-level folder.
        for storage in item.GetFolder.Items():
            if storage.IsFolder:
                garmin = _child(storage.GetFolder, "GARMIN")
                if garmin:
                    return name, garmin
    raise WatchNotFound(
        "No Garmin watch found. Plug it in, unlock it, and check it shows up under "
        "'This PC' in Explorer. Seen devices: " + ", ".join(list_devices())
    )


def _wait_for_copy(target: Path, timeout: float = 60.0) -> bool:
    """MTP CopyHere is asynchronous: wait until the file exists and its size settles."""
    deadline = time.monotonic() + timeout
    last = -1
    while time.monotonic() < deadline:
        if target.exists():
            size = target.stat().st_size
            if size > 0 and size == last:
                return True
            last = size
        time.sleep(0.25)
    return target.exists() and target.stat().st_size > 0


def _copy_folder(folder, dest_dir: Path, shell, overwrite: bool, log) -> list[Path]:
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = shell.NameSpace(str(dest_dir.resolve()))
    copied = []
    for item in folder.Items():
        if item.IsFolder:
            continue
        # Explorer hides the extension on MTP; the copy lands with the real name.
        stem = item.Name[:-4] if item.Name.lower().endswith(".fit") else item.Name
        existing = list(dest_dir.glob(stem + ".*")) + ([dest_dir / stem] if (dest_dir / stem).exists() else [])
        if existing and not overwrite:
            continue
        for e in existing:
            e.unlink()
        dest.CopyHere(item, 4 | 16 | 1024)  # no UI, yes-to-all, no error UI
        target = next(iter(dest_dir.glob(stem + ".*")), dest_dir / stem)
        deadline = time.monotonic() + 60
        while not any(dest_dir.glob(stem + "*")) and time.monotonic() < deadline:
            time.sleep(0.2)
        target = next(iter(dest_dir.glob(stem + "*")), target)
        if _wait_for_copy(target):
            copied.append(target)
            log(f"  copied {target.name}")
        else:
            log(f"  timed out copying {item.Name}")
    return copied


def pull_from_watch(raw_dir: Path, device_name: str | None = None, log=print) -> dict[str, list[Path]]:
    """Copy new files from each SYNC_FOLDERS folder into raw_dir/<key>/.

    Activities are immutable, so existing ones are skipped. Health/metrics files are
    rewritten by the watch in place, so those are always re-copied.
    """
    shell = _shell()
    device, garmin = find_garmin_folder(device_name)
    log(f"Found {device}")
    result = {}
    for src, key in SYNC_FOLDERS.items():
        folder = garmin
        for part in src.split("/"):
            folder = folder and _child(folder, part)
        if not folder:
            continue
        copied = _copy_folder(folder, raw_dir / key, shell, overwrite=(key != "activity"), log=log)
        result[key] = copied
        log(f"{src}: {len(copied)} file(s)")
    return result
