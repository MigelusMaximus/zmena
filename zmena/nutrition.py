"""Import nutrition and body data from MacroFactor exports (or any similar CSV/XLSX).

MacroFactor has no public API; its in-app "Export data" produces spreadsheet files. Rather
than hard-coding one layout, columns are matched by name ("Calories (kcal)", "Protein (g)",
"Trend Weight (kg)", "Expenditure", ...), so both the daily summary export and the
per-food log work, and small format changes don't break the import.

  * A sheet with one row per date is treated as daily totals.
  * A sheet with many rows per date (food log) is summed per date, and only fills dates
    that no daily sheet already covers.
"""

import csv
import re
import sqlite3
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

LB = 0.45359237

# (field, include pattern, exclude pattern)
COLUMNS = [
    ("date", r"^(date|day)\b", None),
    ("trend_weight", r"trend\s*weight", None),
    ("weight", r"^(scale\s*)?(body\s*)?weight\b|^weight", r"trend|goal|target"),
    ("body_fat", r"body\s*fat", r"goal|target"),
    ("expenditure", r"expenditure|tdee", r"goal|target"),
    ("target_kcal", r"(target|goal|budget).*(calor|energy|kcal)", None),
    ("target_protein", r"(target|goal).*protein", None),
    ("kcal", r"calor|energy|kcal", r"target|goal|budget|remaining|expenditure|burn"),
    ("protein", r"protein", r"target|goal|remaining|%"),
    ("carbs", r"carb", r"target|goal|remaining|net|%"),
    ("fat", r"\bfat\b|^fat", r"target|goal|remaining|body|saturated|trans|mono|poly|%"),
    ("fiber", r"fib(er|re)", r"target|goal"),
    ("steps", r"^steps?\b", None),
]
NUTRIENTS = ["kcal", "protein", "carbs", "fat", "fiber"]


def _match(header: str):
    h = header.strip().lower()
    for field, inc, exc in COLUMNS:
        if re.search(inc, h) and not (exc and re.search(exc, h)):
            return field
    return None


def _num(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", ".").replace(" ", "")
    s = re.sub(r"[^0-9.\-]", "", s)
    try:
        return float(s) if s not in ("", "-", ".") else None
    except ValueError:
        return None


def _date(v):
    if isinstance(v, datetime):
        return v.date().isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, (int, float)) and 30000 < v < 80000:  # Excel serial date
        return (date(1899, 12, 30) + timedelta(days=int(v))).isoformat()
    s = str(v or "").strip()
    day_part = s.split("T")[0].split(" ")[0] if re.match(r"^\d", s) else s
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y", "%d.%m.%Y", "%d/%m/%Y", "%m/%d/%y",
                "%b %d, %Y", "%d %b %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(day_part, fmt).date().isoformat()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s).date().isoformat()
    except ValueError:
        return None


def _tables(path: Path):
    """Yield (sheet_name, rows) for every sheet/CSV, rows as lists of cell values."""
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        for ws in wb.worksheets:
            yield ws.title, [list(r) for r in ws.iter_rows(values_only=True)]
    else:
        with open(path, newline="", encoding="utf-8-sig") as f:
            sample = f.read(4096)
            f.seek(0)
            dialect = csv.Sniffer().sniff(sample, delimiters=",;\t") if sample else csv.excel
            yield path.stem, list(csv.reader(f, dialect))


def _parse_sheet(rows):
    """Find the header row, map columns, return (mapping, unit_flags, records)."""
    for hi, row in enumerate(rows[:15]):
        headers = [str(c or "") for c in row]
        mapping = {}
        for ci, h in enumerate(headers):
            field = _match(h)
            if field and field not in mapping:
                mapping[field] = ci
        if "date" in mapping and len(mapping) >= 2:
            lbs = {f: "lb" in headers[ci].lower() for f, ci in mapping.items()}
            recs = []
            for row in rows[hi + 1:]:
                if not row or mapping["date"] >= len(row):
                    continue
                d = _date(row[mapping["date"]])
                if not d:
                    continue
                rec = {"date": d}
                for f, ci in mapping.items():
                    if f != "date" and ci < len(row):
                        v = _num(row[ci])
                        if v is not None and f in ("weight", "trend_weight") and lbs.get(f):
                            v *= LB
                        rec[f] = v
                recs.append(rec)
            return mapping, recs
    return None, []


def import_nutrition(conn: sqlite3.Connection, path: Path, source="macrofactor") -> dict:
    daily, foodlog = {}, defaultdict(lambda: defaultdict(float))
    sheets = []
    for name, rows in _tables(path):
        mapping, recs = _parse_sheet(rows)
        if not recs:
            continue
        dates = [r["date"] for r in recs]
        per_day = len(dates) == len(set(dates))
        sheets.append(f"{name} ({len(recs)} rows, {'daily' if per_day else 'food log'}: "
                      f"{', '.join(k for k in mapping if k != 'date')})")
        for r in recs:
            if per_day:
                daily.setdefault(r["date"], {}).update({k: v for k, v in r.items() if v is not None})
            else:
                for k in NUTRIENTS:
                    if r.get(k) is not None:
                        foodlog[r["date"]][k] += r[k]
    for d, sums in foodlog.items():
        row = daily.setdefault(d, {"date": d})
        for k, v in sums.items():
            row.setdefault(k, v)

    with conn:
        for d, r in daily.items():
            if any(r.get(k) is not None for k in NUTRIENTS + ["expenditure", "target_kcal"]):
                conn.execute(
                    "INSERT INTO nutrition_daily (date, kcal, protein_g, carbs_g, fat_g, fiber_g, "
                    "expenditure_kcal, target_kcal, target_protein_g, source) VALUES (?,?,?,?,?,?,?,?,?,?) "
                    "ON CONFLICT(date) DO UPDATE SET kcal=COALESCE(excluded.kcal, kcal), "
                    "protein_g=COALESCE(excluded.protein_g, protein_g), carbs_g=COALESCE(excluded.carbs_g, carbs_g), "
                    "fat_g=COALESCE(excluded.fat_g, fat_g), fiber_g=COALESCE(excluded.fiber_g, fiber_g), "
                    "expenditure_kcal=COALESCE(excluded.expenditure_kcal, expenditure_kcal), "
                    "target_kcal=COALESCE(excluded.target_kcal, target_kcal), "
                    "target_protein_g=COALESCE(excluded.target_protein_g, target_protein_g), source=excluded.source",
                    (d, r.get("kcal"), r.get("protein"), r.get("carbs"), r.get("fat"), r.get("fiber"),
                     r.get("expenditure"), r.get("target_kcal"), r.get("target_protein"), source))
            if any(r.get(k) is not None for k in ("weight", "trend_weight", "body_fat")):
                conn.execute(
                    "INSERT INTO body (date, weight_kg, trend_weight_kg, body_fat_pct, source) VALUES (?,?,?,?,?) "
                    "ON CONFLICT(date) DO UPDATE SET weight_kg=COALESCE(excluded.weight_kg, weight_kg), "
                    "trend_weight_kg=COALESCE(excluded.trend_weight_kg, trend_weight_kg), "
                    "body_fat_pct=COALESCE(excluded.body_fat_pct, body_fat_pct), source=excluded.source",
                    (d, r.get("weight"), r.get("trend_weight"), r.get("body_fat"), source))
    return {"days": len(daily), "sheets": sheets}


def summary(conn: sqlite3.Connection, days: int = 120) -> dict:
    """Daily nutrition + body series, with a computed trend weight when the export has none."""
    since = (date.today() - timedelta(days=days)).isoformat()
    nut = {r["date"]: dict(r) for r in conn.execute(
        "SELECT * FROM nutrition_daily WHERE date >= ? ORDER BY date", (since,))}
    body = {r["date"]: dict(r) for r in conn.execute("SELECT * FROM body WHERE date >= ? ORDER BY date", (since,))}
    dates = sorted(set(nut) | set(body))

    # exponentially smoothed trend weight (Hacker's Diet style, 10% per day) if not provided
    trend, t = {}, None
    for d in dates:
        w = body.get(d, {}).get("weight_kg")
        if w:
            t = w if t is None else t + 0.1 * (w - t)
        if t is not None:
            trend[d] = body.get(d, {}).get("trend_weight_kg") or t

    out = []
    for d in dates:
        n, b = nut.get(d, {}), body.get(d, {})
        out.append({"date": d, "kcal": n.get("kcal"), "protein": n.get("protein_g"), "carbs": n.get("carbs_g"),
                    "fat": n.get("fat_g"), "fiber": n.get("fiber_g"), "expenditure": n.get("expenditure_kcal"),
                    "target_kcal": n.get("target_kcal"), "weight": b.get("weight_kg"), "trend": trend.get(d),
                    "body_fat": b.get("body_fat_pct")})

    def avg(key, last=7):
        vals = [r[key] for r in out[-last:] if r[key] is not None]
        return sum(vals) / len(vals) if vals else None

    trend_vals = [(r["date"], r["trend"]) for r in out if r["trend"]]
    rate = None
    if len(trend_vals) >= 8:
        d0, w0 = trend_vals[-8]
        d1, w1 = trend_vals[-1]
        span = (date.fromisoformat(d1) - date.fromisoformat(d0)).days or 1
        rate = (w1 - w0) / span * 7
    return {"days": out, "avg7": {k: avg(k) for k in ("kcal", "protein", "carbs", "fat", "expenditure")},
            "weekly_rate_kg": rate, "latest_trend": trend_vals[-1][1] if trend_vals else None}
