"""Practice tests: the upload format (language/docs/TESTS.md) and its check.

Usage: python3 language/app/testpacks.py FILE.json [...]   prints the problems of each file ("0 problems" when it's fine).

`problems(pack)` returns a list of strings, empty when the pack is valid; the server's upload runs the same check.
"""
import json
import re
import sys

FORMAT = "language-hub/test@1"
LEVELS = ("A1", "A2", "B1", "B2", "C1")
CHOICE = ("lesen", "sprachbausteine", "hoeren")
PARTS = CHOICE + ("schreiben", "sprechen")
MAX_BYTES = 2 * 1024 * 1024
ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
KEY = re.compile(r"^[a-z]$")
# HTML, or an image in any of Markdown's forms (inline ![](…), or ![…][ref] and ![ref] with a reference elsewhere).
HTML = re.compile(r"<\s*/?\s*[a-zA-Z][^>]*>|!\[")
GAP = re.compile(r"\*\*\((\d{1,3})\)\*\*")  # a gap in a text, as tests.js finds it: **(21)**
MAX_OPTIONS = 26  # a, b … z: a question's options or a task's pool (testbank.options gives plain strings these keys)

TOP = {"format", "id", "title", "exam", "level", "parts"}, {"source", "note"}
PART = {"id", "part", "title", "minutes", "tasks"}, {"prep_minutes"}
CHOICE_TASK = {"title", "instructions", "questions"}, {"text", "lines", "plays", "pool", "pool_once"}
QUESTION = {"prompt", "answer", "explain"}, {"n", "text", "options", "key_source"}
WRITE_TASK = {"title", "instructions", "points", "task_en"}, {"text", "after", "min_words"}
SPEAK_TASK = {"title", "instructions"}, {"sheet", "partner", "minutes"}
KEY_SOURCES = ("official", "marked", "solved")


def _keys(obj, spec, where, out):
    if not isinstance(obj, dict):
        out.append(f"{where}: must be an object")
        return False
    need, opt = spec
    for k in sorted(need - obj.keys()):
        out.append(f"{where}: missing \"{k}\"")
    for k in sorted(obj.keys() - need - opt):
        out.append(f"{where}: unknown key \"{k}\"")
    return True


def _str(v, where, out, md=False):
    if not isinstance(v, str) or not v.strip():
        out.append(f"{where}: must be a non-empty string")
        return
    if md and HTML.search(v):
        out.append(f"{where}: plain Markdown only (no HTML, no images)")


def _int(v, lo, hi, where, out):
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        out.append(f"{where}: must be a whole number from {lo} to {hi}")


def _options(raw, where, out):
    """The keys of a list of options ({"key", "text"} or plain strings), or None when it's malformed."""
    if not isinstance(raw, list) or not raw:
        out.append(f"{where}: must be a non-empty list")
        return None
    if len(raw) > MAX_OPTIONS:
        out.append(f"{where}: at most {MAX_OPTIONS} options")
        return None
    keys = []
    for i, o in enumerate(raw):
        w = f"{where}[{i}]"
        if isinstance(o, str):
            _str(o, w, out)
            keys.append("abcdefghijklmnopqrstuvwxyz"[i])
        elif _keys(o, ({"key", "text"}, set()), w, out):
            k = o.get("key")
            if not isinstance(k, str) or not KEY.fullmatch(k):
                out.append(f"{w}.key: a single lower-case letter")
            _str(o.get("text"), f"{w}.text", out, md=True)
            if isinstance(k, str):  # (anything else is reported above, and can't go in a set)
                keys.append(k)
    if len(set(keys)) != len(keys):
        out.append(f"{where}: keys must be unique")
    return keys


def _choice_task(t, w, part, out, before=0):
    """Checks one task; its number of questions (for the part's running count: `before` came in the tasks before it)."""
    if not _keys(t, CHOICE_TASK, w, out):
        return 0
    _str(t.get("title"), f"{w}.title", out)
    _str(t.get("instructions"), f"{w}.instructions", out)
    if "text" in t:
        _str(t["text"], f"{w}.text", out, md=True)
    if part == "hoeren":
        lines = t.get("lines")
        if not isinstance(lines, list) or len(lines) < 2:
            out.append(f"{w}.lines: a Hören task needs at least 2 lines")
        else:
            for i, ln in enumerate(lines):
                if _keys(ln, ({"de"}, {"who"}), f"{w}.lines[{i}]", out):
                    _str(ln.get("de"), f"{w}.lines[{i}].de", out)
                    if "who" in ln:
                        _str(ln["who"], f"{w}.lines[{i}].who", out)
        if "plays" in t and t["plays"] not in (1, 2):
            out.append(f"{w}.plays: 1 or 2")
    else:
        for k in ("lines", "plays"):
            if k in t:
                out.append(f"{w}.{k}: only a Hören task has {k}")
        # (adverts to match are the task's pool: they are what's read, so a pool needs no text beside it)
        qs = t.get("questions")
        if "text" not in t and "pool" not in t and not any(isinstance(q, dict) and "text" in q for q in (qs if isinstance(qs, list) else [])):
            out.append(f"{w}: a Lesen or Sprachbausteine task needs something to read (a text, a pool, or texts on its questions)")
    pool = _options(t["pool"], f"{w}.pool", out) if "pool" in t else None
    if "pool_once" in t and not isinstance(t["pool_once"], bool):
        out.append(f"{w}.pool_once: true or false")
    if "pool_once" in t and "pool" not in t:
        out.append(f"{w}.pool_once: only with a pool")
    qs = t.get("questions")
    if not isinstance(qs, list) or not 1 <= len(qs) <= 20:
        out.append(f"{w}.questions: 1-20 questions")
        return 0
    for i, q in enumerate(qs):
        qw = f"{w}.questions[{i}]"
        if not _keys(q, QUESTION, qw, out):
            continue
        _str(q.get("prompt"), f"{qw}.prompt", out, md=True)
        _str(q.get("explain"), f"{qw}.explain", out, md=True)
        if "text" in q:
            _str(q["text"], f"{qw}.text", out, md=True)
        if "n" in q:
            _int(q["n"], 1, 200, f"{qw}.n", out)
        if "key_source" in q and q["key_source"] not in KEY_SOURCES:
            out.append(f"{qw}.key_source: one of {', '.join(KEY_SOURCES)}")
        keys = _options(q["options"], f"{qw}.options", out) if "options" in q else pool
        if keys is None:
            out.append(f"{qw}: no options (give the question options or the task a pool)")
            continue
        if len(keys) < 2:
            out.append(f"{qw}: at least 2 options to choose from")
        if q.get("answer") not in keys:
            out.append(f"{qw}.answer: \"{q.get('answer')}\" is not one of its keys ({', '.join(map(str, keys))})")
    # (only whole numbers: anything else is reported above, and a list can't go in a set)
    ns = [q["n"] for q in qs if isinstance(q, dict) and isinstance(q.get("n"), int)]
    if len(set(ns)) != len(ns):
        out.append(f"{w}: question numbers (n) must be unique")
    if t.get("pool_once") is True and pool is not None:
        # Each pool option fits one question, and the page greys out a taken one: a key that gives one option to two
        # questions can't be answered right in both (an "x", no match, may repeat).
        by = {}
        for i, q in enumerate(qs):
            if isinstance(q, dict) and "options" not in q and isinstance(q.get("answer"), str) and q["answer"] != "x":
                by.setdefault(q["answer"], []).append(i)
        for a, idx in by.items():
            if len(idx) > 1:
                out.append(f"{w}: answer \"{a}\" is given to questions {', '.join(f'[{i}]' for i in idx)}, but pool_once lets each option be used once")
    # A gap **(21)** in the text is matched to the question shown with that number (its n, or else the part's running
    # count): one that matches none stays plain bold text on the page, with nothing to fill in.
    shown = [q["n"] if isinstance(q, dict) and isinstance(q.get("n"), int) and not isinstance(q.get("n"), bool) else before + i + 1
             for i, q in enumerate(qs)]
    if isinstance(t.get("text"), str):
        for n in sorted({int(m) for m in GAP.findall(t["text"])} - set(shown)):
            out.append(f"{w}.text: the gap ({n}) matches none of the task's questions (numbered {', '.join(map(str, shown))})")
    return len(qs)


def _write_task(t, w, out):
    if not _keys(t, WRITE_TASK, w, out):
        return
    for k in ("title", "instructions", "task_en"):
        _str(t.get(k), f"{w}.{k}", out)
    for k in ("text", "after"):
        if k in t:
            _str(t[k], f"{w}.{k}", out, md=k == "text")
    pts = t.get("points")
    if not isinstance(pts, list) or not 2 <= len(pts) <= 6:
        out.append(f"{w}.points: 2-6 Leitpunkte")
    else:
        for i, p in enumerate(pts):
            _str(p, f"{w}.points[{i}]", out)
    if "min_words" in t:
        _int(t["min_words"], 10, 1000, f"{w}.min_words", out)


def _speak_task(t, w, out):
    if not _keys(t, SPEAK_TASK, w, out):
        return
    _str(t.get("title"), f"{w}.title", out)
    _str(t.get("instructions"), f"{w}.instructions", out)
    for k in ("sheet", "partner"):
        if k in t:
            _str(t[k], f"{w}.{k}", out, md=True)
    if "minutes" in t:
        _int(t["minutes"], 1, 60, f"{w}.minutes", out)


def problems(pack):
    out = []
    if not _keys(pack, TOP, "test", out):
        return out
    if pack.get("format") != FORMAT:
        out.append(f"test.format: must be \"{FORMAT}\"")
    tid = pack.get("id")
    if not isinstance(tid, str) or not ID.fullmatch(tid) or not 3 <= len(tid) <= 60:
        out.append("test.id: kebab-case, 3-60 characters (a-z, 0-9 and single hyphens)")
    for k in ("title", "exam"):
        _str(pack.get(k), f"test.{k}", out)
    for k in ("source", "note"):
        if k in pack:
            _str(pack[k], f"test.{k}", out)
    if pack.get("level") not in LEVELS:
        out.append(f"test.level: one of {', '.join(LEVELS)}")
    parts = pack.get("parts")
    if not isinstance(parts, list) or not 1 <= len(parts) <= 8:
        out.append("test.parts: 1-8 parts")
        return out
    ids = []
    for i, p in enumerate(parts):
        w = f"parts[{i}]"
        if not _keys(p, PART, w, out):
            continue
        pid = p.get("id")
        if not isinstance(pid, str) or not ID.fullmatch(pid) or len(pid) > 40:
            out.append(f"{w}.id: kebab-case, at most 40 characters")
        else:  # (anything else is reported, and can't go in a set)
            ids.append(pid)
        kind = p.get("part")
        if kind not in PARTS:
            out.append(f"{w}.part: one of {', '.join(PARTS)}")
        _str(p.get("title"), f"{w}.title", out)
        _int(p.get("minutes"), 1, 180, f"{w}.minutes", out)
        if "prep_minutes" in p:  # (the time alone with the sheet before an oral exam: only Sprechen has one)
            if kind == "sprechen":
                _int(p["prep_minutes"], 0, 60, f"{w}.prep_minutes", out)
            else:
                out.append(f"{w}.prep_minutes: only a sprechen part has preparation time")
        tasks = p.get("tasks")
        if not isinstance(tasks, list) or not 1 <= len(tasks) <= 6:
            out.append(f"{w}.tasks: 1-6 tasks")
            continue
        k = 0  # (the running count of the part's questions, as the page numbers those without an n)
        for j, t in enumerate(tasks):
            tw = f"{w}.tasks[{j}]"
            if kind in CHOICE:
                k += _choice_task(t, tw, kind, out, k)
            elif kind == "schreiben":
                _write_task(t, tw, out)
            elif kind == "sprechen":
                _speak_task(t, tw, out)
    if len(set(ids)) != len(ids):
        out.append("parts: ids must be unique")
    return out


def parse(raw):
    """A pack from the bytes or text of an uploaded file: (pack, problems)."""
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    if len(raw) > MAX_BYTES:
        return None, [f"file: larger than {MAX_BYTES // (1024 * 1024)} MB"]
    try:
        pack = json.loads(raw.decode("utf-8-sig"))
    except (ValueError, RecursionError) as e:  # (bad UTF-8 or JSON, a number too long, nesting too deep)
        return None, [f"file: not valid JSON ({e})"]
    return pack, problems(pack)


def main(paths):
    bad = 0
    for p in paths:
        with open(p, "rb") as f:
            _, found = parse(f.read())
        print(f"{p}: {len(found)} problem{'' if len(found) == 1 else 's'}")
        for x in found:
            print("  " + x)
        bad += bool(found)
    return 1 if bad else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__.strip())
        sys.exit(2)
    sys.exit(main(sys.argv[1:]))
