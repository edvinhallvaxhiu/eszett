"""Optional grammar videos: which grammar points have one, and the file to play.

A video is language/videos/<unit>/<grammar id>.mp4 (none are in the repository) with its timeline beside
it (<grammar id>.json: title, length, scenes). ESZETT_VIDEOS points somewhere else (for trying the app without
them, or with others). A point without a rendered video simply has none.
"""

import json
import os
import re
from pathlib import Path

ID = re.compile(r"[a-z0-9-]+")


def folder(content_root):
    return Path(os.environ.get("ESZETT_VIDEOS") or os.environ.get("LANGUAGE_HUB_VIDEOS") or Path(content_root).resolve().parent / "videos")


def path(base, uid, gid):
    """The MP4 of a grammar point, or None (also for anything that isn't a plain unit and grammar id)."""
    if not (ID.fullmatch(uid or "") and ID.fullmatch(gid or "")):
        return None
    p = Path(base) / uid / f"{gid}.mp4"
    return p if p.is_file() else None


def version(p):
    """A rendered video's version: its address carries it, and a stale one is refused (server.py), so a player that
    opened the old render never mixes its cached pieces with the new file's (heard as audio sticking and cutting)."""
    st = p.stat()
    return f"{st.st_mtime_ns:x}{st.st_size:x}"


def info(base, uid, gid):
    """What the page needs to offer a point's video: {src, title, seconds, chapters: [{at, label}]}, or None when it
    has none."""
    p = path(base, uid, gid)
    if not p:
        return None
    try:
        tl = json.loads(p.with_suffix(".json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        tl = {}
    return {"src": f"/api/de/video/{uid}/{gid}.mp4?v={version(p)}",  # a new render is a new address
            "title": tl.get("title") or "", "seconds": round(float(tl.get("length") or 0)),
            "chapters": [{"at": float(s.get("at") or 0), "label": s.get("label") or ""} for s in tl.get("scenes") or []]}


def for_unit(base, unit):
    """{grammar id: info} for a unit's points that have a video."""
    out = {}
    for g in (unit or {}).get("grammar") or []:
        if v := info(base, unit["id"], g["id"]):
            out[g["id"]] = v
    return out
