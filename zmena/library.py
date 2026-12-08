"""The Learn library: curated videos and papers, each graded by the evidence behind it.

The catalogue lives in library.json so it can be edited without touching code. `validate()` runs offline
(tests call it); `check_online()` re-verifies every link against YouTube oEmbed, Crossref and the web.
"""

import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from functools import lru_cache
from pathlib import Path

from . import DATA_DIR

PATH = Path(__file__).parent / "library.json"
THUMBS = DATA_DIR / "cache" / "thumbs"  # preview images, fetched once; never committed (data/ is git-ignored)
THUMB_URL = "https://i.ytimg.com/vi/{}/hqdefault.jpg"  # 480x360; the page crops it to 16:9
_THUMB_FAIL = {}  # id -> time of the last failed fetch, so an offline machine doesn't retry on every view
_THUMB_LOCK = threading.Lock()
YOUTUBE_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
DOI = re.compile(r"^10\.\d{4,9}/\S+$")
KINDS = {"video", "paper"}
LEVELS = {"beginner", "intermediate", "deep"}
UA = {"User-Agent": "zmena-library-check/1.0"}  # generic: no personal details in outbound requests


@lru_cache(maxsize=1)
def _raw():
    with open(PATH, encoding="utf-8") as f:
        return json.load(f)


def source_url(src):
    return f"https://doi.org/{src['doi']}" if src.get("doi") else src["url"]


def item_url(item):
    return f"https://www.youtube.com/watch?v={item['youtube']}" if item.get("youtube") else item["url"]


def load():
    """The catalogue for the app: sources resolved into each item, with links ready to open."""
    d = _raw()
    src = {k: {**v, "url": source_url(v)} for k, v in d["sources"].items()}
    resolve = lambda keys: [{"id": k, **src[k]} for k in keys]
    items = [{**it, "url": item_url(it), "sources": resolve(it["sources"])} for it in d["items"]]
    rules = [{**r, "sources": resolve(r["sources"])} for r in d["zmena_rules"]]
    return {"checked": d["checked"], "how_we_check": d["how_we_check"], "grades": d["grades"],
            "topics": d["topics"], "items": items, "zmena_rules": rules}


def practices():
    """Recovery practices with their evidence resolved: the order-of-impact note and one card per practice."""
    d = _raw()
    src = {k: {**v, "url": source_url(v)} for k, v in d["sources"].items()}
    rp = d.get("recovery_practices", {"order": "", "items": []})
    items = [{**p, "grade_label": d["grades"][p["grade"]]["label"],
              "sources": [{"id": k, **src[k]} for k in p["sources"]]} for p in rp["items"]]
    return {"order": rp["order"], "items": items, "grades": d["grades"]}


def validate(d=None):
    """Problems with the catalogue, as readable strings. Empty means it's consistent."""
    d = d if d is not None else _raw()
    out, grades, topics, sources = [], d["grades"], d["topics"], d["sources"]
    for k, s in sources.items():
        if not s.get("cite") or not s.get("finding"):
            out.append(f"source {k}: needs a citation and a finding")
        if bool(s.get("doi")) == bool(s.get("url")):
            out.append(f"source {k}: needs exactly one of doi or url")
        if s.get("doi") and not DOI.match(s["doi"]):
            out.append(f"source {k}: malformed DOI {s['doi']}")
        if s.get("url") and not s["url"].startswith("https://"):
            out.append(f"source {k}: links must be https")
    seen, used = set(), set()
    for it in d["items"]:
        i = it.get("id", "?")
        if i in seen:
            out.append(f"item {i}: duplicate id")
        seen.add(i)
        for f in ("title", "creator", "takeaway", "grade", "topic", "kind", "level"):
            if not it.get(f):
                out.append(f"item {i}: missing {f}")
        if it.get("grade") not in grades:
            out.append(f"item {i}: unknown grade {it.get('grade')}")
        if it.get("topic") not in topics:
            out.append(f"item {i}: unknown topic {it.get('topic')}")
        if it.get("kind") not in KINDS:
            out.append(f"item {i}: unknown kind {it.get('kind')}")
        if it.get("level") not in LEVELS:
            out.append(f"item {i}: unknown level {it.get('level')}")
        if it.get("kind") == "video" and not YOUTUBE_ID.match(it.get("youtube", "")):
            out.append(f"item {i}: videos need an 11-character YouTube id")
        if it.get("kind") == "video" and not it.get("channel"):
            out.append(f"item {i}: videos need the exact channel that published them")
        if it.get("kind") == "paper" and not str(it.get("url", "")).startswith("https://"):
            out.append(f"item {i}: papers need an https url")
        for s in it.get("sources", []):
            if s not in sources:
                out.append(f"item {i}: unknown source {s}")
            used.add(s)
        # the honesty rules: anything short of strong says what we couldn't check, and nothing
        # above coaching practice goes without a study behind it
        if it.get("grade") != "practice" and not it.get("sources"):
            out.append(f"item {i}: graded {it.get('grade')} but cites no study")
        if it.get("grade") in ("limited", "mixed", "practice") and not it.get("caveat"):
            out.append(f"item {i}: graded {it.get('grade')} needs a caveat saying what is uncertain")
    for r in d["zmena_rules"]:
        if r.get("grade") not in grades:
            out.append(f"rule '{r.get('rule')}': unknown grade")
        for s in r.get("sources", []):
            if s not in sources:
                out.append(f"rule '{r.get('rule')}': unknown source {s}")
            used.add(s)
        if r.get("grade") in ("limited", "mixed", "practice") and not r.get("note"):
            out.append(f"rule '{r.get('rule')}': graded {r.get('grade')} needs a note")
    rp = d.get("recovery_practices", {"order": "", "items": []})
    if not rp.get("order"):
        out.append("recovery practices: missing the order-of-impact note")
    kinds = set()
    for p in rp.get("items", []):
        k = p.get("kind", "?")
        if k in kinds:
            out.append(f"practice {k}: duplicate kind")
        kinds.add(k)
        for f in ("name", "claim", "dose", "timing", "grade"):
            if not p.get(f):
                out.append(f"practice {k}: missing {f}")
        if p.get("grade") not in grades:
            out.append(f"practice {k}: unknown grade {p.get('grade')}")
        for s in p.get("sources", []):
            if s not in sources:
                out.append(f"practice {k}: unknown source {s}")
            used.add(s)
        if p.get("grade") != "practice" and not p.get("sources"):
            out.append(f"practice {k}: graded {p.get('grade')} but cites no study")
        if p.get("grade") != "strong" and not p.get("caveat"):
            out.append(f"practice {k}: graded {p.get('grade')} needs a caveat saying what is uncertain")
    for k in sources:
        if k not in used:
            out.append(f"source {k}: never cited")
    return out


def thumbnail(video_id, fetch=None):
    """Path to a cached preview image for a catalogue video, fetching it the first time. None when the id
    isn't in the catalogue (so this is never an open proxy) or the image can't be had right now."""
    if not YOUTUBE_ID.match(video_id or "") or video_id not in {it.get("youtube") for it in _raw()["items"]}:
        return None
    path = THUMBS / f"{video_id}.jpg"
    if path.exists():
        return path
    if time.time() - _THUMB_FAIL.get(video_id, 0) < 600:
        return None
    with _THUMB_LOCK:  # one download per image, even when the page asks for all of them at once
        if path.exists():
            return path
        try:
            status, body = (fetch or _get)(THUMB_URL.format(video_id), 10)
            if status != 200 or not body.startswith(b"\xff\xd8") or len(body) > 400_000:  # a JPEG of sane size
                raise ValueError("not a preview image")
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f".{video_id}.{os.getpid()}.tmp")
            tmp.write_bytes(body)
            os.replace(tmp, path)
            return path
        except (urllib.error.URLError, ValueError, TimeoutError, OSError):
            _THUMB_FAIL[video_id] = time.time()
            return None


def _get(url, timeout=20):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout) as r:
        return r.status, r.read()


def check_online(log=print):
    """Re-verify every link. Returns the number of problems (0 = all links resolve)."""
    d, bad = _raw(), 0
    for it in d["items"]:
        try:
            if it.get("youtube"):
                q = urllib.parse.quote(item_url(it), safe="")
                meta = json.loads(_get(f"https://www.youtube.com/oembed?format=json&url={q}")[1])
                if meta["author_name"] != it["channel"]:  # a re-upload or a changed owner: credit must match
                    bad += 1
                    log(f"FAIL video  {it['id']}: published by '{meta['author_name']}', catalogue says '{it['channel']}'")
                    continue
                log(f"ok   video  {it['id']}: {meta['author_name']} | {meta['title'][:60]}")
            elif it["url"].startswith("https://doi.org/"):  # publishers block scripts; Crossref doesn't
                doi = it["url"][len("https://doi.org/"):]
                meta = json.loads(_get("https://api.crossref.org/works/" + urllib.parse.quote(doi), 30)[1])["message"]
                log(f"ok   paper  {it['id']}: {meta['title'][0][:60]}")
            else:
                _get(it["url"])
                log(f"ok   page   {it['id']}")
        except (urllib.error.URLError, ValueError, KeyError, TimeoutError) as e:
            bad += 1
            log(f"FAIL item   {it['id']}: {e}")
    for k, s in d["sources"].items():
        try:
            if s.get("doi"):
                meta = json.loads(_get("https://api.crossref.org/works/" + urllib.parse.quote(s["doi"]), 30)[1])["message"]
                log(f"ok   doi    {k}: {meta['title'][0][:70]}")
            else:
                _get(s["url"])
                log(f"ok   page   {k}")
        except (urllib.error.URLError, ValueError, KeyError, TimeoutError) as e:
            bad += 1
            log(f"FAIL source {k}: {e}")
    return bad
