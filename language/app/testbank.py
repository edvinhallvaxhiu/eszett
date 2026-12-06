"""Practice tests: the mock exams the learner uploads (a telc or Goethe Übungstest typed up as one JSON file; the
format and its check are testpacks.py and language/docs/TESTS.md).

The tests are kept outside the repository and shared by every profile: one file per test, <id>.json, in
$ESZETT_TESTS or ~/.config/eszett/tests/ (beside tts.py's azure.env). Uploading a test with an id that is
already there replaces it; deleting one moves its file to .trash/ in that folder.

Each profile keeps its own attempts, in <progress>/tests/<id>.json:
  {"test": id, "best": {part id: 0-1}, "tasks": {part id: [0-1 or null per task]},
   "attempts": [{ts, part, kind, score, right?, total?, answers?, secs?, record?, task?, part_score?}]}
A Schreiben part with several tasks keeps the best of each task ("tasks"); the part's score is their mean, a task not
written yet counting 0, and that is its best and what counts for the Prüfung (an attempt's score is its task's).
A choice part (Lesen, Sprachbausteine, Hören) is marked here: the page gets its questions without their key (answer,
explain, key_source) and sends the answers when it's finished. Schreiben and Sprechen are marked by Claude on their own
pages (write.js, speak.js), which send the score and the id of their record. Every finished part also counts for its
level's Prüfung (DeutschAPI.level_part: the best is kept). A Sprechen part with prep_minutes opens on a preparation
screen first (speak.js): the Teile that needs_prep, a countdown and the learner's notes, which go with the voice exam
to the page and the session's record, never to Claude.

Routes (DeutschAPI.get and .post hand over every path under tests/):
  GET  tests                          the inventory, with this profile's best and last attempt per part
  GET  tests/format.md, tests/example.json   the format's documentation and its example file
  GET  tests/<id>                     the test without its key or the partner's material, and this profile's attempts
  GET  tests/<id>/<part>/attempts/<n> one attempt at a choice part, marked again
  POST tests/upload {name, text}      checked as testpacks.parse does; 400 with the problems
  POST tests/<id>/delete
  POST tests/<id>/<part>/result       {answers: [[key|null per question] per task], secs} or {score, record, task}
"""
import copy
import json
import os
import re
import tempfile
import time
from pathlib import Path

import testpacks

DOCS = Path(__file__).resolve().parent.parent / "docs"
FORMAT_DOC = DOCS / "TESTS.md"
EXAMPLE = DOCS / "example-test.json"
ATTEMPTS_MAX = 300  # kept per test and profile (the best per part is kept apart, so it outlives them)
PASS = 0.6  # a part passes at 60%, as at telc and Goethe
HIDDEN = ("answer", "explain", "key_source")  # what a question keeps to itself until its part is finished
LETTERS = "abcdefghijklmnopqrstuvwxyz"
RECORD_ID = re.compile(r"[\w-]{1,60}")
# The two people Claude plays in a speaking part.
EXAMINER, PARTNER = "Frau Keller", "Jonas"


def store_dir():
    """Where the tests are: read each time, so a check (or a second server) can point it elsewhere."""
    env = os.environ.get("ESZETT_TESTS") or os.environ.get("LANGUAGE_HUB_TESTS")  # (the second: the app's earlier name)
    if env:
        return Path(env).expanduser()
    new, legacy = (Path.home() / ".config" / d / "tests" for d in ("eszett", "language-hub"))
    return legacy if legacy.is_dir() and not new.is_dir() else new


def _now():
    return time.time()


def _write(path, data):
    """Atomically (a temp file, then a rename): a test is never half there, even with two servers sharing the folder."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix="." + path.name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def options(q, task):
    """A question's options as [{key, text}]: its own (plain strings get a, b, c…) or else its task's pool."""
    raw = q.get("options") if "options" in q else task.get("pool") or []
    return [{"key": LETTERS[i], "text": o} if isinstance(o, str) else {"key": o["key"], "text": o["text"]} for i, o in enumerate(raw)]


def by_task(part):
    """A Schreiben part of several tasks is scored task by task (TestBank.record); Sprechen's Teile are one conversation."""
    return part["part"] == "schreiben" and len(part["tasks"]) > 1


def _score(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1


def _num(v):
    return v if _score(v) else 0


def count(part):
    """A part's questions (a choice part) or tasks (writing, speaking)."""
    if part["part"] in testpacks.CHOICE:
        return sum(len(t["questions"]) for t in part["tasks"])
    return len(part["tasks"])


def public(pack):
    """The test as the page may have it while a part runs: every option with its key, no answer key; a speaking Teil
    without the partner's material (only Claude has it, as only Teilnehmer/in B does), and with whether it is one to
    prepare ("prep": needs_prep)."""
    out = copy.deepcopy(pack)
    for p in out["parts"]:
        if p["part"] == "sprechen":
            for t in p["tasks"]:
                t.pop("partner", None)
                t["prep"] = needs_prep(t)
            continue
        if p["part"] not in testpacks.CHOICE:
            continue
        for t in p["tasks"]:
            if "pool" in t:
                t["pool"] = options({}, t)
            for q in t["questions"]:
                if "options" in q:
                    q["options"] = options(q, t)
                for k in HIDDEN:
                    q.pop(k, None)
    return out


def mark(part, answers):
    """A choice part's answers marked: (review, right, total, answers as kept). answers: one list per task of the key
    picked for each question, or null; anything that isn't one of the question's keys counts as no answer."""
    answers = answers if isinstance(answers, list) else []
    review, kept, right, total = [], [], 0, 0
    for ti, t in enumerate(part["tasks"]):
        given_t = answers[ti] if ti < len(answers) and isinstance(answers[ti], list) else []
        rows, keys_t = [], []
        for qi, q in enumerate(t["questions"]):
            opts = {o["key"]: o["text"] for o in options(q, t)}
            g = given_t[qi] if qi < len(given_t) else None
            g = g if isinstance(g, str) and g in opts else None
            ok = g == q["answer"]
            right, total = right + ok, total + 1
            keys_t.append(g)
            rows.append({"given": g, "answer": q["answer"], "ok": ok, "explain": q["explain"],
                         "given_text": opts.get(g), "answer_text": opts[q["answer"]],
                         **({"key_source": q["key_source"]} if "key_source" in q else {})})
        review.append({"title": t["title"], "questions": rows, "right": sum(r["ok"] for r in rows)})
        kept.append(keys_t)
    return review, right, total, kept


# -- speaking: the examiner and the partner, from the pack's Teile ------------------------------------------------------

# How each kind of Teil is played, told by its title, or else its instructions (telc B1: Kontaktaufnahme, über ein Thema
# sprechen, gemeinsam etwas planen; Goethe's are the same kinds in another order).
TEIL_KINDS = (
    ("contact", re.compile(r"kontakt|kennen|vorstell|zur person|über sich|sich unterhalten", re.I)),
    ("plan", re.compile(r"planen|organisier|vorbereit|gemeinsam etwas|gemeinsam eine aufgabe|einigen sie sich", re.I)),
    ("topic", re.compile(r"thema|präsent|vortrag|bericht|zusammenfass|meinung|diskut|stellungnahme", re.I)),
)
HOW = {
    "contact": "Getting to know each other: {p} and the learner ask each other about the points in the instructions, "
               "taking turns; {p} answers in two or three sentences and asks back. It's a conversation between two "
               "candidates, not an interview.",
    "topic": "The learner presents what their sheet gives them (its text, opinion or statistic) and what they think "
             "of it. While they talk, reply only with a brief 'Mhm' or 'Sprechen Sie bitte weiter' (a pause may just "
             "be a breath) and ask nothing until they clearly finish. {own}Then the two talk about it: react, ask, "
             "give reasons; {e} may ask each of them one question.",
    "plan": "Planning together: {p} plans it with the learner, point by point: makes suggestions, reacts to theirs, "
            "now and then disagrees with a reason, and they agree on who does what. Every point gets covered.",
    None: "Do what its instructions describe, as the examiner and the partner would in this exam.",
}


def teil_kind(t):
    """The title first: the instructions' wording ("ein Thema vorstellen", "ein Kennenlern-Fest planen") may sound
    like another kind than the Teil the title names."""
    for text in (t.get("title"), t.get("instructions")):
        kind = next((k for k, rx in TEIL_KINDS if rx.search(str(text or ""))), None)
        if kind:
            return kind
    return None


def needs_prep(t):
    """Whether a Teil is one the candidate prepares in the preparation time (telc B1: Teil 2 and 3, not the
    Kontaktaufnahme, which is talked through on the spot)."""
    return teil_kind(t) != "contact"


def md_plain(s):
    """Plain text from the pack (a title, instructions: never checked as Markdown) put into Markdown as the text it is:
    HTML or an image in it is shown, not rendered."""
    return re.sub(r"([\\`*_\[\]<>!#|~])", r"\\\1", str(s))


def speaking(pack, part):
    """A speaking part as the voice exam runs it: {title, level, scenario (the examiner's and partner's script),
    opener, sheet (the learner's, Markdown), goals [(text, check)], one per Teil}."""
    tasks = part["tasks"]
    teile = []
    for i, t in enumerate(tasks):
        kind = teil_kind(t)
        own = (f"Then {PARTNER} presents his own material the same way, briefly (one turn, 5-8 sentences). "
               if t.get("partner") else "")
        lines = [f"{i + 1}. \"{t['title']}\"" + (f" (about {t['minutes']} min)" if t.get("minutes") else "") + ".",
                 f"The learner's instructions: {t['instructions']}"]
        if t.get("sheet"):
            lines.append(f"The learner's sheet: {t['sheet']}")
        if t.get("partner"):
            lines.append(f"{PARTNER}'s material (only he has it; he uses it in his own words, never reads it out): {t['partner']}")
        lines.append("How it goes: " + HOW[kind].format(p=PARTNER, e=EXAMINER, own=own))
        teile.append("\n".join(lines))
    minutes = part["minutes"]
    scenario = (
        f"EXAM SIMULATION, {pack['exam']}, {part['title']} (about {minutes} min), from a practice test the learner "
        f"uploaded (\"{pack['title']}\"). You play two people and make clear who is speaking by starting the turn with "
        f"the name when the speaker changes: (1) {EXAMINER}, the examiner, who announces each Teil by its name, says in a "
        f"sentence or two what it asks, keeps the time and moves on once it is done; and (2) {PARTNER}, the learner's exam "
        f"partner (Teilnehmer/in B; the two candidates say du). The learner is Teilnehmer/in A and has their own sheet: "
        f"don't do their part for them. The Teile, in order:\n\n" + "\n\n".join(teile) +
        f"\n\nNeutral, friendly examiner; {PARTNER} speaks at the exam's level. After the last Teil, {EXAMINER} says the "
        f"exam is over.\n")
    n, first = len(tasks), tasks[0]
    opener = (f"Guten Tag und herzlich willkommen zur mündlichen Prüfung. Ich bin {EXAMINER}, und das ist {PARTNER}, "
              f"Ihr Gesprächspartner. Die Prüfung hat {n} {'Teile' if n > 1 else 'Teil'}. Wir beginnen mit "
              f"{first['title'].rstrip('.')}. {first['instructions']}")
    # (the sheet is the only Markdown here, checked as such; the rest is plain text and goes in escaped)
    sheet = (f"**{md_plain(pack['exam'])} · {md_plain(part['title'])}**, about {minutes} minutes, with {EXAMINER} (the examiner) and "
             f"{PARTNER} (your partner). " +
             ("Your notes from the preparation time, if you made any, are under this sheet.\n\n" if part.get("prep_minutes")
              else "Read your sheet and make notes before you start, as in the preparation time.\n\n") +
             "\n\n".join(f"**{md_plain(t['title'])}**" + (f" (about {t['minutes']} min)" if t.get("minutes") else "") +
                         f"\n\n{md_plain(t['instructions'])}" + (f"\n\n{t['sheet']}" if t.get("sheet") else "") for t in tasks))
    goals = [(t["title"], f"They do all of what this Teil asks of them: {t['instructions'][:200]}") for t in tasks]
    return {"title": f"{pack['title']}: {part['title']}", "level": pack["level"], "scenario": scenario, "opener": opener,
            "sheet": sheet, "goals": goals}


class TestBank:
    """The inventory (global) and one profile's attempts at it (`de` is that profile's DeutschAPI)."""

    def __init__(self, de):
        self.de = de
        self._cache = {}  # file → (mtime, size, pack, problems): a pack is parsed again only when its file changes

    # -- the inventory ------------------------------------------------------------------------------------------------

    @property
    def dir(self):
        return store_dir()

    def path(self, tid):
        """The file of a test id. Never a path from the request as it came: the id must be one testpacks allows, and
        the file must sit in the folder itself."""
        if not isinstance(tid, str) or not testpacks.ID.fullmatch(tid) or not 3 <= len(tid) <= 60:
            raise LookupError("No such test.")
        base = self.dir.resolve()
        p = (base / f"{tid}.json").resolve()
        if p.parent != base:
            raise LookupError("No such test.")
        return p

    def _read(self, p):
        """(pack, problems) of a file in the folder; a file edited by hand into another shape has problems."""
        try:
            s = p.stat()
        except FileNotFoundError:
            return None, ["file: missing"]
        hit = self._cache.get(p)
        if hit and hit[:2] == (s.st_mtime_ns, s.st_size):
            return hit[2], hit[3]
        try:
            pack, found = testpacks.parse(p.read_bytes())
        except OSError as e:
            pack, found = None, [f"file: can't be read ({e})"]
        except Exception as e:  # (the check missing a shape: the file is listed as broken, never the whole folder)
            pack, found = None, [f"file: can't be checked ({type(e).__name__}: {e})"]
        if pack is not None and not found and pack.get("id") != p.stem:
            found = [f"file: named {p.name}, but its id is \"{pack.get('id')}\" (rename it or upload it again)"]
        self._cache[p] = (s.st_mtime_ns, s.st_size, pack, found)
        return pack, found

    def scan(self):
        """[(file, pack, problems)] for every test file in the folder, by name."""
        try:
            files = sorted(f for f in self.dir.iterdir() if f.suffix == ".json" and not f.name.startswith(".") and f.is_file())
        except FileNotFoundError:
            return []
        return [(f, *self._read(f.resolve())) for f in files]

    def load(self, tid):
        p = self.path(tid)
        pack, found = self._read(p)
        if pack is None and found == ["file: missing"]:
            raise LookupError("No such test. It may have been deleted.")
        if found:
            raise RuntimeError(f"{p.name} has problems: {'; '.join(found[:3])}")
        return pack

    @staticmethod
    def find_part(pack, pid):
        part = next((p for p in pack["parts"] if p["id"] == pid), None)
        if not part:
            raise LookupError("No such part in this test.")
        return part

    def upload(self, name, text):
        """A file from the page, checked like `testpacks.py FILE`: (status, result)."""
        name = str(name or "test.json")[:200]
        if not isinstance(text, str):
            return 400, {"error": f"{name}: no file contents", "problems": ["file: empty"]}
        pack, found = testpacks.parse(text)
        if found:
            return 400, {"error": f"{name}: {len(found)} problem{'' if len(found) == 1 else 's'}", "name": name, "problems": found}
        p = self.path(pack["id"])
        replaced = p.exists()
        _write(p, pack)
        self.de.log("tests", f"{'replaced' if replaced else 'added'} {pack['id']}")
        return 200, {"ok": True, "name": name, "id": pack["id"], "title": pack["title"], "level": pack["level"], "replaced": replaced}

    def delete(self, tid):
        p = self.path(tid)
        if not p.exists():
            raise LookupError("No such test.")
        trash = self.dir / ".trash"
        trash.mkdir(parents=True, exist_ok=True)
        os.replace(p, trash / f"{tid}-{int(_now())}.json")  # (a deleted test can be fished out by hand)
        self.de.log("tests", f"deleted {tid}")
        return {"ok": True, "id": tid}

    # -- this profile's attempts --------------------------------------------------------------------------------------

    def attempts_path(self, tid):
        self.path(tid)  # (the same id rules)
        return self.de.prog / "tests" / f"{tid}.json"

    def attempts(self, tid):
        """This profile's attempts. A file that doesn't parse, or isn't in this shape, is an error (409), as the rest of
        the progress files are: read as empty, the next finished part would write over every attempt and best."""
        from deutsch import _read_json
        path = self.attempts_path(tid)
        rec = _read_json(path, {}, strict=True)
        best, tasks, tries = (rec.get("best") or {}, rec.get("tasks") or {}, rec.get("attempts") or []) if isinstance(rec, dict) else (None,) * 3
        if not (isinstance(best, dict) and isinstance(tasks, dict) and isinstance(tries, list)):
            raise RuntimeError(f"{path} isn't a file of attempts. Fix or move it; nothing was saved.")
        return {"test": tid, "best": {k: v for k, v in best.items() if _score(v)},
                "tasks": {k: v for k, v in tasks.items() if isinstance(v, list)},
                "attempts": [a for a in tries if isinstance(a, dict)]}

    def _summary(self, pack, rec):
        """A test as the inventory lists it, with this profile's best and last per part."""
        parts = []
        for p in pack["parts"]:
            mine = [a for a in rec["attempts"] if a.get("part") == p["id"]]
            parts.append({"id": p["id"], "part": p["part"], "title": p["title"], "minutes": p["minutes"],
                          ("questions" if p["part"] in testpacks.CHOICE else "tasks"): count(p),
                          "best": rec["best"].get(p["id"]), "tries": len(mine),
                          "last": {"ts": mine[-1]["ts"], "score": mine[-1]["score"]} if mine else None})
        return {**{k: pack[k] for k in ("id", "title", "exam", "level")}, **{k: pack[k] for k in ("source", "note") if k in pack},
                "parts": parts}

    def listing(self):
        tests, broken = [], []
        for f, pack, found in self.scan():
            if found:
                broken.append({"file": f.name, "problems": found[:30], "more": max(0, len(found) - 30)})
                continue
            try:
                rec = self.attempts(pack["id"])
            except RuntimeError:  # (listed without them; opening the test says what's wrong with the file)
                rec = {"best": {}, "attempts": []}
            tests.append({**self._summary(pack, rec), "uploaded": f.stat().st_mtime})
        tests.sort(key=lambda t: (testpacks.LEVELS.index(t["level"]), t["title"].lower()))
        return {"tests": tests, "broken": broken, "dir": str(self.dir.absolute()), "doc": str(FORMAT_DOC),
                "check": "python3 language/app/testpacks.py FILE.json"}

    def for_level(self, lvl):
        """The tests listed on a level's Prüfung page (never its failure: a folder that can't be read lists none)."""
        try:
            return [t for t in self.listing()["tests"] if t["level"] == lvl]
        except Exception:  # (whatever is in the tests folder, the level's page opens)
            return []

    def record(self, tid, pack, part, attempt):
        """A finished part: kept with this profile's attempts (best per part), and counted for the level's Prüfung."""
        de = self.de
        with de.lock:
            rec = self.attempts(tid)
            attempt = {"ts": _now(), "part": part["id"], "kind": part["part"], **attempt}
            pid, score = part["id"], attempt["score"]
            if by_task(part):  # (the part's score: the mean of its tasks' bests, one not written yet counting 0)
                n, old = len(part["tasks"]), rec["tasks"].get(pid)
                if old is None:  # (bests from before tasks were kept apart: each task's, from its attempts)
                    old = [None] * n
                    for a in rec["attempts"]:
                        i = a.get("task")
                        if a.get("part") == pid and isinstance(i, int) and 0 <= i < n and _score(a.get("score")):
                            old[i] = max(old[i] or 0, a["score"])
                each = (list(old) + [None] * n)[:n]
                each[attempt["task"]] = max(_num(each[attempt["task"]]), score)
                rec["tasks"][pid] = each
                score = attempt["part_score"] = sum(map(_num, each)) / n
                rec["best"][pid] = score  # (it only grows with its tasks' bests; a single task's score never stands for it)
            else:
                rec["best"][pid] = max(_num(rec["best"].get(pid)), score)
            rec["attempts"] = (rec["attempts"] + [attempt])[-ATTEMPTS_MAX:]
            de._write(self.attempts_path(tid), rec)
            st = de.state()
            parts = None
            if pack["level"] in testpacks.LEVELS:  # (every level a test may have is a course level)
                de.level_part(st, pack["level"], part["part"], score, f"practice test {tid}")
                de.save(st)
                parts = de.level_parts(st, pack["level"])
            # (which test, part and attempt, and how it went: Tandem's report names them, and its teacher reads the attempt
            # back by its time, get_result tests:<test>@<ts>)
            de.log("tests", f"{tid} {part['id']}: {round(score * 100)}%", test=tid, part=part["id"], part_kind=part["part"], attempt=len(rec["attempts"]) - 1,
                   at=int(attempt["ts"]),
                   **{k: attempt[k] for k in ("right", "total", "secs", "task") if isinstance(attempt.get(k), int) and not isinstance(attempt.get(k), bool)})
        return {"attempt": len(rec["attempts"]) - 1, "best": rec["best"][part["id"]], "parts": parts,
                **({"part_score": score, "tasks": rec["tasks"][pid]} if by_task(part) else {})}

    def result(self, tid, pid, req):
        pack = self.load(tid)
        part = self.find_part(pack, pid)
        if part["part"] in testpacks.CHOICE:
            review, right, total, kept = mark(part, req.get("answers"))
            secs = req.get("secs")
            score = right / total if total else 0
            out = self.record(tid, pack, part, {"score": score, "right": right, "total": total, "answers": kept,
                                                **({"secs": int(secs)} if isinstance(secs, (int, float)) and secs >= 0 else {})})
            return {**out, "score": score, "right": right, "total": total, "passed": score >= PASS, "review": review}
        # Schreiben and Sprechen: marked by Claude on their own page, which sends the score and its record's id.
        try:
            score = min(1.0, max(0.0, float(req.get("score"))))
        except (TypeError, ValueError):
            raise ValueError("A writing or speaking result needs a score from 0 to 1.")
        rid = req.get("record")
        if rid is not None and not (isinstance(rid, str) and RECORD_ID.fullmatch(rid)):
            raise ValueError("record: the id of a text or a conversation")
        task = req.get("task")
        task = task if isinstance(task, int) and not isinstance(task, bool) and 0 <= task < len(part["tasks"]) else None
        if by_task(part) and task is None:
            raise ValueError("task: which of the part's tasks was written (0, 1 …)")
        out = self.record(tid, pack, part, {"score": score, **({"record": rid} if rid else {}), **({"task": task} if task is not None else {})})
        return {**out, "score": score, "passed": out.get("part_score", score) >= PASS}

    def review(self, tid, pid, n):
        """A past attempt at a choice part, marked again against the test as it is now."""
        pack = self.load(tid)
        part = self.find_part(pack, pid)
        mine = self.attempts(tid)["attempts"]
        if not (0 <= n < len(mine)) or mine[n].get("part") != pid or part["part"] not in testpacks.CHOICE:
            raise LookupError("No such attempt.")
        a = mine[n]
        review, right, total, _ = mark(part, a.get("answers"))
        return {"attempt": a, "review": review, "right": right, "total": total, "score": right / total if total else 0}

    def route_name(self, tid, pid=None):
        """The tutor's name for #/de/tests/<id>[/<part>], or None when there's no such test or part."""
        try:
            pack = self.load(tid)
            return pack["title"] if not pid else f"{pack['title']}: {self.find_part(pack, pid)['title']}"
        except (LookupError, RuntimeError):
            return None

    # -- the routes ---------------------------------------------------------------------------------------------------

    def handle(self, method, path, req):
        req = req if isinstance(req, dict) else {}
        if method == "GET":
            if path == "tests":
                return 200, self.listing()
            if path == "tests/format.md":
                return 200, {"text": FORMAT_DOC.read_text(encoding="utf-8"), "path": str(FORMAT_DOC)}
            if path == "tests/example.json":
                return 200, {"name": EXAMPLE.name, "text": EXAMPLE.read_text(encoding="utf-8")}
            if m := re.fullmatch(r"tests/([a-z0-9-]+)", path):
                pack = self.load(m.group(1))
                return 200, {**self.attempts(pack["id"]), "test": public(pack)}
            if m := re.fullmatch(r"tests/([a-z0-9-]+)/([a-z0-9-]+)/attempts/(\d{1,6})", path):
                return 200, self.review(m.group(1), m.group(2), int(m.group(3)))
            return 404, {"error": "Not found"}
        if path == "tests/upload":
            return self.upload(req.get("name"), req.get("text"))
        if m := re.fullmatch(r"tests/([a-z0-9-]+)/delete", path):
            return 200, self.delete(m.group(1))
        if m := re.fullmatch(r"tests/([a-z0-9-]+)/([a-z0-9-]+)/result", path):
            return 200, self.result(m.group(1), m.group(2), req)
        return 404, {"error": "Not found"}
