"""Check the German curriculum: every unit file in language/content/units/ against the schema the app reads. With no
units named, also how a learner's progress files are kept (language/app/deutsch.py, against a throwaway folder): the
daily backup before the day's first write (the 14 newest days kept, a half-made copy cleared), Export my progress, and a
small file that doesn't parse moved aside before an empty one takes its place (state.json keeps its strict read), a
failed save leaving no temporary file. And two pages' logic, in node: "Who's learning?" until a profile is chosen, and
a Settings button whose save failed showing the value the server holds again.

  python3 language/tools/check_deutsch.py            # all units, and the progress files
  python3 language/tools/check_deutsch.py a1-01 a1-02

Prints each problem as `unit: where: what` (`progress: what`), and exits 1 if there were any.
"""

import io
import json
import os
import re
import sys
import tempfile
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "content"
POS = {"noun", "verb", "adj", "adv", "prep", "conj", "pron", "phrase", "num", "other"}
EX_TYPES = {"gap", "choice", "order", "transform", "translate", "fix", "free"}
PRODUCE_FROM = ("b1", "b2", "c1")  # the levels whose points carry production tasks, past the point's own exercises
TOKEN = re.compile(r"[\wäöüÄÖÜß]+|[^\w\s]", re.UNICODE)


def tokens(s):
    return [t for t in TOKEN.findall(s) if t.strip() and t not in ".,!?;:"]


def check_exercise(e, where, out):
    t = e.get("type")
    if t not in EX_TYPES:
        return out.append(f"{where}: unknown type {t!r}")
    if t == "choice":
        opts = e.get("options")
        if not (isinstance(opts, list) and 2 <= len(opts) <= 5 and all(isinstance(o, str) and o for o in opts)):
            out.append(f"{where}: choice needs 2-5 options")
        elif not (isinstance(e.get("answer"), int) and 0 <= e["answer"] < len(opts)):
            out.append(f"{where}: answer must index options")
        if not e.get("prompt"):
            out.append(f"{where}: no prompt")
        return
    if t == "free":  # written freely and judged by Claude against the criteria
        for k in ("prompt", "criteria", "model"):
            if not (isinstance(e.get(k), str) and e[k].strip()):
                out.append(f"{where}: free needs {k}")
        return
    ans = e.get("answers")
    if not (isinstance(ans, list) and ans and all(isinstance(a, str) and a.strip() for a in ans)):
        return out.append(f"{where}: answers must be a non-empty list of strings")
    if t == "order":
        words = e.get("words")
        if not (isinstance(words, list) and len(words) >= 3):
            return out.append(f"{where}: order needs words (3+)")
        if Counter(w.lower() for w in tokens(" ".join(words))) != Counter(w.lower() for w in tokens(ans[0])):
            out.append(f"{where}: words {words} don't make the first answer {ans[0]!r}")
        return
    if not e.get("prompt"):
        out.append(f"{where}: no prompt")
    if t == "gap":
        n = e["prompt"].count("___")
        if n < 1:
            out.append(f"{where}: gap prompt needs ___")
        for a in ans:
            if len(a.split(" | ")) != n:
                out.append(f"{where}: {n} gaps but answer {a!r} has {len(a.split(' | '))} parts (separate with ' | ')")


def check_unit(path, syllabus):
    out = []
    try:
        u = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        return [f"not JSON: {e}"]
    s = syllabus.get(u.get("id"))
    if not s:
        return [f"id {u.get('id')!r} isn't in the syllabus"]
    if path.stem != u["id"]:
        out.append("file name differs from id")
    for k in ("level", "title", "title_en"):
        if u.get(k) != s[k]:
            out.append(f"{k} {u.get(k)!r} differs from the syllabus {s[k]!r}")
    if not (isinstance(u.get("can_do"), list) and 3 <= len(u["can_do"]) <= 6):
        out.append("can_do: 3-6 items")
    words = u.get("words") or []
    lo = {"A1": 40, "A2": 45, "B1": 50, "B2": 50, "C1": 55}[s["level"]]
    if len(words) < lo:
        out.append(f"words: {len(words)}, want at least {lo}")
    seen = set()
    for i, w in enumerate(words):
        where = f"words[{i}] {w.get('de')!r}"
        check_word(w, where, out)  # (the same rules as a word bank entry's)
        key = w.get("de", "").lower()
        if key in seen:
            out.append(f"{where}: duplicate")
        seen.add(key)
    gram = u.get("grammar") or []
    if not 1 <= len(gram) <= 3:
        out.append("grammar: 1-3 points")
    for g in gram:
        where = f"grammar {g.get('id')!r}"
        if not re.fullmatch(r"[a-z0-9-]+", g.get("id") or ""):
            out.append(f"{where}: id is kebab-case")
        if len(g.get("explain") or "") < 400:
            out.append(f"{where}: explain is too short")
        exs = g.get("exercises") or []
        if len(exs) < 10:
            out.append(f"{where}: {len(exs)} exercises, want 10+")
        if len({e.get('type') for e in exs}) < 3:
            out.append(f"{where}: use at least 3 exercise types")
        for j, e in enumerate(exs):
            check_exercise(e, f"{where} ex[{j}]", out)
            if e.get("type") in ("fix", "free"):
                out.append(f"{where} ex[{j}]: {e['type']} belongs in produce")
        prod = g.get("produce") or []
        if u.get("id", "")[:2] in PRODUCE_FROM and {e.get("type") for e in prod} < {"fix", "gap", "free"}:
            out.append(f"{where}: produce wants a fix, a cloze (gap) and a free task")
        for j, e in enumerate(prod):
            check_exercise(e, f"{where} produce[{j}]", out)
    text = u.get("text") or {}
    if text.get("kind") not in ("dialogue", "text"):
        out.append("text.kind: dialogue or text")
    lines = text.get("lines") or []
    if len(lines) < 6:
        out.append("text.lines: 6+")
    for i, ln in enumerate(lines):
        if not ln.get("de") or not ln.get("en"):
            out.append(f"text.lines[{i}]: de and en")
        if text.get("kind") == "dialogue" and not ln.get("who"):
            out.append(f"text.lines[{i}]: who")
    qs = text.get("questions") or []
    if len(qs) < 3:
        out.append("text.questions: 3+")
    for j, q in enumerate(qs):
        check_exercise(q, f"text.questions[{j}]", out)
    if s.get("sounds"):
        so = u.get("sounds") or {}
        if not so.get("focus") or len(so.get("explain") or "") < 150 or len(so.get("items") or []) < 8:
            out.append("sounds: focus, explain (150+ chars) and 8+ items")
        for i, it in enumerate(so.get("items") or []):
            if not it.get("de") or not it.get("en"):
                out.append(f"sounds.items[{i}]: de and en")
    sp = u.get("speak") or {}
    for k in ("title", "setting_en", "role", "opener"):
        if not sp.get(k):
            out.append(f"speak.{k} missing")
    check_speak(sp, u.get("level"), out)
    if not (isinstance(sp.get("useful"), list) and len(sp["useful"]) >= 4):
        out.append("speak.useful: 4+ phrases")
    wr = u.get("write") or {}
    for k in ("task_en", "task_de"):
        if not wr.get(k):
            out.append(f"write.{k} missing")
    if not isinstance(wr.get("min_words"), int):
        out.append("write.min_words is a number")
    if not isinstance(wr.get("points"), list):
        out.append("write.points is a list")
    return out


def said(t):
    """A line as it is compared with what was heard: lower case, no punctuation, ß as ss."""
    t = re.sub(r"[–—-]", " ", t.lower().replace("ß", "ss"))
    return " ".join(re.sub(r"[^\w\s]", "", t, flags=re.UNICODE).split())


def check_speak(sp, level, out):
    """The mission's goals and lines. A goal is one act (the pass rule counts them one by one), so 5-8 short ones and
    none that joins two. A line is said aloud and checked against what was heard: a whole sentence with nothing to
    choose or fill in, short enough to say in one breath; its frame, when it has one, is the pattern with … for each
    gap, and the line has to be one way of completing it."""
    goals = sp.get("goals")
    if not (isinstance(goals, list) and 5 <= len(goals) <= 8 and all(isinstance(g, str) and g.strip() for g in goals)):
        out.append("speak.goals: 5-8 strings")
    else:
        for g in goals:
            if len(re.sub(r"\([^)]*\)", "", g).split()) > 12:
                out.append(f"speak.goals: too long (12 words at most): {g!r}")
            if re.search(r"\b(then|and then)\b|;", g):
                out.append(f"speak.goals: two acts in one goal: {g!r}")
    lines = sp.get("lines")
    if not (isinstance(lines, list) and 6 <= len(lines) <= 10):
        return out.append("speak.lines: 6-10 items")
    limit = 20 if level in ("B2", "C1") else 14
    for i, line in enumerate(lines):
        where = f"speak.lines[{i}]"
        if not isinstance(line, dict) or set(line) - {"de", "en", "frame"}:
            out.append(f"{where}: an object with de, en and maybe frame")
            continue
        if not all(isinstance(v, str) and v.strip() for v in line.values()) or not line.get("de") or not line.get("en"):
            out.append(f"{where}: de and en (and frame, when there) are non-empty strings")
            continue
        de, frame = line["de"], line.get("frame")
        if "…" in de or "..." in de or " / " in de or re.search(r"[\[\]()]", de):
            out.append(f"{where}: de is one whole sentence to say (no …, ' / ' or brackets): {de!r}")
        if len(de.split()) > limit:
            out.append(f"{where}: de has {len(de.split())} words, want at most {limit}")
        if frame is None:
            continue
        if "…" not in frame or "..." in frame or " / " in frame:
            out.append(f"{where}: frame has … for each gap and no ' / ': {frame!r}")
            continue
        parts = [re.escape(said(p)) for p in frame.split("…")]
        if not any(parts):
            out.append(f"{where}: frame has no fixed word: {frame!r}")
        elif not re.fullmatch(" ?(\\S.*?) ?".join(parts), said(de)):  # (the fixed parts in order, a word or more in every gap)
            out.append(f"{where}: de doesn't complete its frame: {de!r} | {frame!r}")


def check_word(w, where, out):
    for k in ("de", "en", "pos", "ex", "ex_en"):
        if not isinstance(w.get(k), str) or not w[k].strip():
            out.append(f"{where}: no {k}")
    if w.get("pos") not in POS:
        out.append(f"{where}: pos {w.get('pos')!r}")
    if w.get("pos") == "noun":
        if not re.match(r"^(der|die|das) [A-ZÄÖÜ]", w.get("de", "")) and not re.match(r"^die [A-ZÄÖÜ].*\(Pl\.\)$", w.get("de", "")):
            out.append(f"{where}: a noun starts with der/die/das and a capital")
        if not isinstance(w.get("plural"), str) or not (w["plural"].startswith("die ") or w["plural"] in ("–", "nur Sg.")):
            out.append(f"{where}: plural is 'die …', '–' or 'nur Sg.'")
    if w.get("pos") == "verb" and w.get("forms") is not None and not isinstance(w["forms"], str):
        out.append(f"{where}: forms is a string")


def check_wordbank(syllabus, levels):
    """The word bank: its entries, no repeats of a unit's or another pack's words; each level's cumulative word count."""
    out = []
    key = lambda s: re.sub(r"\s+", " ", s.strip().lower())
    by_level = {L["id"]: set() for L in levels}
    for u in syllabus.values():
        p = ROOT / "units" / f"{u['id']}.json"
        if p.exists():
            by_level[u["level"]] |= {key(w["de"]) for w in json.loads(p.read_text(encoding="utf-8")).get("words") or []}
    upto, sofar = {}, set()
    for L in levels:
        sofar = sofar | by_level[L["id"]]
        upto[L["id"]] = sofar
    seen, ids = set(), set()
    folder = ROOT / "wordbank"
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        d = json.loads(path.read_text(encoding="utf-8"))
        if d.get("level") not in by_level:
            out.append(f"{path.stem}: level {d.get('level')!r}")
            continue
        for pack in d.get("packs") or []:
            where = f"{path.stem}/{pack.get('id')}"
            if not re.fullmatch(r"[a-z0-9-]+", pack.get("id") or "") or pack["id"] in ids:
                out.append(f"{where}: pack id is kebab-case and unique")
            ids.add(pack.get("id"))
            if not pack.get("title") or not pack.get("title_en"):
                out.append(f"{where}: title and title_en")
            if not 25 <= len(pack.get("words") or []) <= 40:  # (AUTHORING.md: a pack holds 25-40 words)
                out.append(f"{where}: {len(pack.get('words') or [])} words, want 25-40")
            for w in pack.get("words") or []:
                check_word(w, f"{where} {w.get('de')!r}", out)
                k = key(w.get("de", ""))
                if k in upto[d["level"]]:  # (one a later unit lists too may come earlier here: the card is the same)
                    out.append(f"{where} {w.get('de')!r}: already in a unit at or below this level")
                if k in seen:
                    out.append(f"{where} {w.get('de')!r}: already in a pack")
                seen.add(k)
                by_level[d["level"]].add(k)
    total, sizes = set(), []
    for L in levels:
        total |= by_level[L["id"]]
        sizes.append(f"{L['id']} {len(total)}/{L['words_target']}")
    return out, " · ".join(sizes)


def check_progress_files():
    """The progress folder's safety: what goes wrong is listed (the checks in order)."""
    sys.path.insert(0, str(ROOT.parent / "app"))
    os.environ.setdefault("DEUTSCH_MIND_WORKER", "0")  # (no Learner Mind worker on a throwaway folder: it calls Claude)
    import base64
    import deutsch
    out, n = [], 0

    def want(ok, what):
        nonlocal n
        n += 1
        if not ok:
            out.append(what)

    class Hub:
        def publish(self, *a, **k):
            pass
    real_today = deutsch._today
    read = lambda p: p.read_bytes() if p.is_file() else None  # noqa: E731
    with tempfile.TemporaryDirectory() as tmp:
        prog = Path(tmp) / "progress"
        try:
            de = deutsch.DeutschAPI(ROOT, Hub(), None, prog=prog, stt=None)
            # The daily backup: before the day's first write, the small files as they stood; nothing for a new learner.
            deutsch._today = lambda: "2026-01-01"
            st = de.state()
            de.save(st)
            want(not (prog / "backups").exists(), "a learner with nothing saved yet gets no backup")
            de.save_cards({"w:a": {"id": "w:a", "kind": "word", "de": "a", "state": "review"}})
            (prog / "playground").mkdir()
            (prog / "playground" / "drills.json").write_text('{"items": []}')
            before = {f: (prog / f).read_bytes() for f in ("state.json", "cards.json", "playground/drills.json")}
            deutsch._today = lambda: "2026-01-02"
            st["settings"]["daily_minutes"] = 20
            de.save(st)
            day = prog / "backups" / "2026-01-02"
            want(all(read(day / f) == b for f, b in before.items()), "the day's first write backs up state.json, cards.json and the saved drills as they were before it")
            de.save_cards({})
            want(read(day / "cards.json") == before["cards.json"], "…a later write that day leaves the backup as it is")
            # The 14 newest days kept; a copy a crash left half made is cleared.
            for d in range(3, 20):
                deutsch._today = lambda d=d: f"2026-01-{d:02d}"
                de.save(st)
            (prog / "backups" / ".2026-01-05-crash").mkdir(parents=True)
            deutsch._today = lambda: "2026-01-20"
            de.save(st)
            kept = sorted(p.name for p in (prog / "backups").iterdir())
            want(kept == [f"2026-01-{d:02d}" for d in range(7, 21)], f"the 14 newest days are kept, a half-made copy cleared ({kept})")
            # (review2 backup-day-set-before-copy) A write on another thread while the day's copy is being made waits for
            # it: the drills it saves can't land before the copy of them, which would keep the old ones nowhere.
            import threading
            real_copy, drills, other = deutsch.shutil.copy2, prog / "playground" / "drills.json", []
            old = drills.read_bytes()

            def copy_racing(a, b, **k):
                if not other:  # (the first file copied: another writer comes in now)
                    other.append(threading.Thread(target=de._write, args=(drills, {"items": [1]})))
                    other[0].start()
                    other[0].join(0.5)
                return real_copy(a, b, **k)
            deutsch.shutil.copy2, deutsch._today = copy_racing, (lambda: "2026-01-21")
            try:
                de.save(st)
            finally:
                deutsch.shutil.copy2 = real_copy
            other[0].join()
            want(read(prog / "backups" / "2026-01-21" / "playground" / "drills.json") == old and drills.read_bytes() != old,
                 "a write on another thread during the day's copy waits for it: the backup holds the file as it was before")
            # Export my progress: the folder as one zip, without the backups, a dot file, another learner's folder or the
            # list of every learner (profiles.json sits at the top of the first learner's folder in the legacy layout).
            (prog / ".active").touch()
            (prog / "profiles.json").write_text('{"profiles": [{"id": "p-2", "name": "Other"}]}')
            (prog / "profiles" / "p-2").mkdir(parents=True)
            (prog / "profiles" / "p-2" / "state.json").write_text("{}")
            (prog / "writing").mkdir(exist_ok=True)
            (prog / "writing" / "w1.json").write_text("{}")
            code, r = de.get("progress/export", {})
            names = set(zipfile.ZipFile(io.BytesIO(base64.b64decode(r["zip_b64"]))).namelist())
            want(code == 200 and r["name"].endswith(".zip") and {"progress/state.json", "progress/cards.json", "progress/writing/w1.json"} <= names
                 and not any("backups" in x or "/." in x or "profiles" in x for x in names), f"Export my progress: the folder as a zip, only the learner's own ({sorted(names)})")
            # A small file that doesn't parse, read before it is saved again: moved aside, then an empty one in its place.
            (prog / "explainers.json").write_text('{"card-1": {"ex": {"0": tru')
            de._card_answers_drop("card-2")
            moved = list(prog.glob("explainers.json.corrupt-*"))
            want(len(moved) == 1 and moved[0].read_text() == '{"card-1": {"ex": {"0": tru' and de._card_answers() == {},
                 f"a small file that doesn't parse is moved aside as name.corrupt-<time> ({[x.name for x in moved]}), read as empty")
            (prog / "explainers.json").write_text('{"card-1": {"ex": {"0": true}}}')
            de._card_answers_drop("card-2")
            want(len(list(prog.glob("explainers.json.corrupt-*"))) == 1 and de._card_answers() == {"card-1": {"ex": {"0": True}}}, "…one that parses is left alone")
            # A save that fails (a full disk) leaves no temporary file behind, and the file as it was.
            was, real_dump = (prog / "cards.json").read_bytes(), json.dump

            def full(*a, **k):
                raise OSError(28, "No space left on device")
            json.dump = full
            try:
                de.save_cards({"w:b": {}})
                failed = False
            except OSError:
                failed = True
            finally:
                json.dump = real_dump
            want(failed and not list(prog.glob(".cards.json*")) and (prog / "cards.json").read_bytes() == was,
                 f"a failed save removes its temporary file ({[x.name for x in prog.glob('.cards.json*')]})")
            (prog / "state.json").write_text("{not json")
            code, r = de.get("progress/export", {})
            want(code == 200 and "progress/state.json" in zipfile.ZipFile(io.BytesIO(base64.b64decode(r["zip_b64"]))).namelist(),
                 "…also when state.json can't be read")
            try:
                de.state()
                strict = False
            except RuntimeError as e:
                strict = "can't be read" in str(e)
            want(strict and (prog / "state.json").read_text() == "{not json" and not list(prog.glob("state.json.corrupt-*")),
                 "state.json keeps its strict read: an error, the file left where it is")
        finally:
            deutsch._today = real_today
    return out, n


def check_pages():
    """Two pages' logic, run in node: "Who's learning?" (profiles.js choose) and a Settings button's save (settings.js segSaves)."""
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        print("skip  the pages' logic needs node")
        return [], 0
    js = ROOT.parent / "static" / "js"
    cut = lambda src, start: src[src.index(start):src.index("\n}\n", src.index(start)) + 2]  # noqa: E731
    choose = cut((js / "profiles.js").read_text(encoding="utf-8"), "async function choose(")
    test = choose + r"""
const all = [{ id: "me", name: "Me" }, { id: "p-2", name: "B" }], esc = (s) => s, avatar = () => "";
let calls = 0, xs = 0;
const answers = [null, null, "p-2"];  // Escape, a click outside, then a profile
const modal = async (o) => { calls++; o.onMount({ querySelector: () => ({ remove() { xs++; } }), querySelectorAll: () => [] }, () => {}); return answers[calls - 1]; };
choose().then((id) => console.log(JSON.stringify({ id, calls, xs })));
"""
    done = subprocess.run([node, "-e", test], capture_output=True, text=True)
    out, n = [], 2
    got = json.loads(done.stdout) if done.returncode == 0 else {"error": done.stderr.strip()[:200]}
    if got != {"id": "p-2", "calls": 3, "xs": 3}:
        out.append(f"Who's learning? stays until a profile is chosen: Escape or a click outside asks again, no X ({got})")
    seg = cut((js / "settings.js").read_text(encoding="utf-8"), "function segSaves(")
    test = seg + r"""
let toasts = 0;
const toast = () => toasts++;
const seg = (vs, on) => {
  const bs = vs.map((v) => ({ dataset: { v }, on: v === on, classList: { toggle(c, on) { this.self.on = on; }, contains() { return this.self.on; } } }));
  bs.forEach((b) => (b.classList.self = b));
  return bs;
};
const buttons = seg(["30", "50", "80"], "50"), models = seg(["", "opus", "sonnet"], "sonnet");
const shown = (bs = buttons) => bs.filter((b) => b.on).map((b) => b.dataset.v).join(",");
const set = { daily_reviews: 50 }, held = { ...set }, out = {};
(async () => {
  let fail = true;
  segSaves(buttons, "daily_reviews", Number, set, held, async () => { if (fail) throw new Error("gone"); });
  segSaves(models, "background_model", String, set, held, async () => { if (fail) throw new Error("gone"); });
  await buttons[2].onclick();
  out.failed = [shown(), set.daily_reviews, held.daily_reviews, toasts];
  await models[1].onclick();  // (a setting the server holds none of, drawn as its default)
  out.unset = [shown(models), set.background_model ?? null];
  fail = false;
  await buttons[0].onclick();
  out.saved = [shown(), set.daily_reviews, held.daily_reviews];
  console.log(JSON.stringify(out));
})();
"""
    done = subprocess.run([node, "-e", test], capture_output=True, text=True)
    got = json.loads(done.stdout) if done.returncode == 0 else {"error": done.stderr.strip()[:200]}
    if got != {"failed": ["50", 50, 50, 1], "unset": ["sonnet", None], "saved": ["30", 30, 30]}:
        out.append(f"Settings: a button whose save failed shows the value the server holds again (its default when it holds none); one saved stays ({got})")
    return out, n


def main(ids):
    full = json.loads((ROOT / "syllabus.json").read_text(encoding="utf-8"))
    syllabus = {u["id"]: u for u in full["units"]}
    paths = [ROOT / "units" / f"{i}.json" for i in ids] if ids else sorted((ROOT / "units").glob("*.json"))
    bad = 0
    for p in paths:
        if not p.exists():
            print(f"{p.stem}: missing")
            bad += 1
            continue
        for problem in check_unit(p, syllabus):
            print(f"{p.stem}: {problem}")
            bad += 1
    if not ids:
        problems, sizes = check_wordbank(syllabus, full["levels"])
        for problem in problems:
            print(f"wordbank: {problem}")
            bad += 1
        print(f"Words, cumulative: {sizes}")
        problems, n = check_progress_files()
        for problem in problems:
            print(f"progress: {problem}")
            bad += 1
        print(f"Progress files: {n - len(problems)} of {n} checks hold")
        problems, n = check_pages()
        for problem in problems:
            print(f"pages: {problem}")
            bad += 1
        print(f"Pages: {n - len(problems)} of {n} checks hold")
    print(f"{len(paths)} unit(s), {bad} problem(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
