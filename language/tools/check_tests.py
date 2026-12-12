"""Check practice tests (language/app/testbank.py, the format in language/app/testpacks.py and docs/TESTS.md) against a
throwaway tests folder ($ESZETT_TESTS) and throwaway profiles, with Claude stubbed out: the example file passes the
format's check; an upload is added, a file with problems is refused with each problem listed, the same id again replaces
the test (and says so); the inventory lists each test with its parts, and a file edited by hand into another shape is
listed apart with its problems; a test reaches the page without its key; a choice part is marked on the server (own
options, a shared pool, the "x" of a situation with no advert, answers that aren't keys), each attempt kept with its
answers and the best per part, per profile, and counted for the level's Prüfung (best kept); a writing or speaking
result is kept with its record; a past attempt is marked again; delete moves the file to .trash; ids that would leave
the folder are refused everywhere; the voice exam built from a test's speaking part has its Teile, the partner's
material, a goal per Teil, and the learner's sheet; a speaking part's preparation time (prep_minutes: checked, sent to
the page with the Teile to prepare, never the partner's material), and the notes from it kept with the session, never
told to Claude; the preparation screen starts nothing before its click.

Run: python3 language/tools/check_tests.py
"""

import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ["DEUTSCH_MIND_WORKER"] = "0"  # (no Learner Mind worker on a throwaway folder: it calls Claude)
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "content"
DOCS = HERE.parent / "docs"
sys.path.insert(0, str(HERE.parent / "app"))

FAILED = []


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        FAILED.append(what)


def raises(fn, kind):
    try:
        fn()
    except kind:
        return True
    except Exception:
        return False
    return False


class Hub:
    def publish(self, event, data):
        pass


class NoSTT:
    def status(self):
        return {"state": "off"}

    def start(self):
        pass

    def shutdown(self):
        pass


def no_claude(*a, **k):
    raise AssertionError("Claude was called")


def pack_mini():
    """A test of one choice part with every kind of question: own options (strings and keyed), a pool used once
    with an "x", and a Hören task."""
    return {
        "format": "language-hub/test@1", "id": "check-b1", "title": "Check B1", "exam": "telc Deutsch B1", "level": "B1",
        "parts": [
            {"id": "lesen", "part": "lesen", "title": "Leseverstehen", "minutes": 20, "tasks": [
                {"title": "Teil 1", "instructions": "Welche Anzeige passt?", "pool_once": True,
                 "pool": [{"key": "a", "text": "**Anzeige a**\nSprachkurs"}, {"key": "b", "text": "Fahrrad zu verkaufen"},
                          {"key": "x", "text": "Keine passende Anzeige"}],
                 "questions": [{"n": 11, "prompt": "Sie möchten Deutsch lernen.", "text": "Situation 11", "answer": "a", "explain": "a is a course."},
                               {"n": 12, "prompt": "Sie suchen ein Auto.", "text": "Situation 12", "answer": "x", "explain": "No car."},
                               {"n": 13, "prompt": "Sie suchen ein Boot.", "text": "Situation 13", "answer": "x", "explain": "No boat.", "key_source": "solved"}]},
                {"title": "Teil 2", "instructions": "Richtig oder falsch?", "text": "Ein Text.",
                 "questions": [{"prompt": "Es regnet.", "options": ["richtig", "falsch"], "answer": "b", "explain": "It doesn't."},
                               {"prompt": "Welches?", "options": [{"key": "a", "text": "eins"}, {"key": "c", "text": "drei"}], "answer": "c", "explain": "Three."}]}]},
            {"id": "hoeren", "part": "hoeren", "title": "Hörverstehen", "minutes": 10, "tasks": [
                {"title": "Teil 1", "instructions": "Hören Sie.", "plays": 1,
                 "lines": [{"who": "Anna", "de": "Hallo!"}, {"who": "Tom", "de": "Hallo, Anna."}],
                 "questions": [{"prompt": "Wer grüßt?", "options": ["Anna", "Tom"], "answer": "a", "explain": "Anna starts."}]}]},
            {"id": "sprechen", "part": "sprechen", "title": "Mündlicher Ausdruck", "minutes": 15, "prep_minutes": 20, "tasks": [
                {"title": "Teil 1: Kontaktaufnahme", "instructions": "Unterhalten Sie sich: Name, Herkunft, Hobbys.", "minutes": 3},
                {"title": "Teil 2: Über ein Thema sprechen", "instructions": "Berichten Sie über Ihren Text.", "sheet": "**Homeoffice**: 40 % arbeiten zu Hause.",
                 "partner": "Text B: Viele Firmen holen ihre Leute ins Büro zurück."},
                {"title": "Teil 3: Gemeinsam etwas planen", "instructions": "Planen Sie ein Fest für den Kurs.", "sheet": "- Wann?\n- Wo?"}]},
            {"id": "schreiben", "part": "schreiben", "title": "Schriftlicher Ausdruck", "minutes": 30, "tasks": [
                {"title": "Brief", "instructions": "Antworten Sie.", "points": ["Dank", "Termin"], "task_en": "Reply."}]}]}


ODD = ([21], 5, 2.5, True, None, "x", "", {}, {"a": [1]}, [[]], [{"key": ["a"], "text": "t"}])


def paths(v, at=()):
    """Every place in a pack, as a path of keys and indexes."""
    yield at
    for k, x in (v.items() if isinstance(v, dict) else enumerate(v) if isinstance(v, list) else ()):
        yield from paths(x, at + (k,))


def put(pack, at, value):
    out = copy.deepcopy(pack)
    if not at:
        return value
    o = out
    for k in at[:-1]:
        o = o[k]
    o[at[-1]] = value
    return out


def check_format_rules(mini, testpacks, testbank):
    """The check's rules that keep a pack the pages can open, and that it never fails on a value of any shape."""
    crashed = []
    for at in paths(mini):
        for v in ODD:
            try:
                found = testpacks.problems(put(mini, at, v))
                assert isinstance(found, list)
            except Exception as e:
                crashed.append(f"{'.'.join(map(str, at))} = {v!r}: {type(e).__name__}: {e}")
    check(not crashed, f"the check never fails, whatever any value in a pack is ({len(crashed)}: {crashed[:3]})")
    _, found = testpacks.parse("[" * 100000)
    check(found and "not valid JSON" in found[0], "… nor on JSON nested too deep")

    def why(change):
        p = copy.deepcopy(mini)
        change(p)
        return testpacks.problems(p)
    q0 = lambda p: p["parts"][0]["tasks"][1]["questions"][0]
    found = why(lambda p: q0(p).update(options=[f"o{i}" for i in range(27)], answer="a"))
    check(any("at most 26" in x for x in found), f"27 plain options are refused (a … z is all the keys there are) {found[:2]}")
    found = why(lambda p: p["parts"][0]["tasks"][0].update(pool=[f"Anzeige {i}" for i in range(27)]))
    check(any("at most 26" in x for x in found), "… and a pool of 27")
    p26 = copy.deepcopy(mini)
    q0(p26).update(options=[f"o{i}" for i in range(26)], answer="z")
    check(testpacks.problems(p26) == [] and testbank.public(p26)["parts"][0]["tasks"][1]["questions"][0]["options"][-1]["key"] == "z"
          and testbank.mark(p26["parts"][0], [[], ["z"]])[1] == 1, "26 plain options pass, and the test opens and is marked")
    found = why(lambda p: p["parts"][0]["tasks"][0]["questions"][1].update(answer="a"))
    check(any("pool_once" in x and "[0], [1]" in x for x in found), f"with pool_once, two questions answered with the same option are refused {found[:2]}")
    check(testpacks.problems(mini) == [], "… but two answered x (no advert) pass")
    gapped = lambda text, ns: lambda p: p["parts"][0]["tasks"][1].update(text=text, questions=[
        {**({"n": n} if n else {}), "prompt": f"Lücke {k}", "options": ["a", "b"], "answer": "a", "explain": "."} for k, n in enumerate(ns)])
    check(why(gapped("Ich **(21)** gern, **(22)** du?", [21, 22])) == [], "gaps that are the questions' n pass")
    check(why(gapped("Ich **(4)** gern, **(5)** du?", [None, None])) == [], "… and gaps that are their running count (3 questions before them in the part)")
    found = why(gapped("Ich **(1)** gern, **(2)** du?", [None, None]))
    check(any("gap (1)" in x for x in found), f"a gap that matches none of the task's questions is refused {found[:2]}")
    node = shutil.which("node")
    if node:  # (the page numbers the questions as the check does)
        js = (HERE.parent / "static" / "js" / "tests.js").read_text(encoding="utf-8")
        code = js[js.index("function numbering"):js.index("/** What the tutor sees")]
        p = copy.deepcopy(mini)
        gapped("Ich **(4)** gern, **(5)** du?", [None, None])(p)
        done = subprocess.run([node, "-e", code + f"console.log(JSON.stringify(numbering({json.dumps(p['parts'][0])})))"], capture_output=True, text=True)
        check(done.returncode == 0 and json.loads(done.stdout) == [[11, 12, 13], [4, 5]], f"tests.js numbers them the same {done.stdout.strip()} {done.stderr[:200]}")
    for img in ("![](https://host/p.png)", "![x][r]\n\n[r]: https://host/p.png", "<img src=https://host/x.png>"):
        found = why(lambda p: p["parts"][2]["tasks"][1].update(sheet=img))
        check(any("no HTML, no images" in x for x in found), f"an image in Markdown is refused: {img.splitlines()[0]}")
    for t, kind in (({"title": "Teil 2: Präsentation", "instructions": "Sie möchten Ihren Zuhörern ein Thema vorstellen."}, "topic"),
                    ({"title": "Teil 3: Gemeinsam etwas planen", "instructions": "Organisieren Sie ein Kennenlern-Fest."}, "plan"),
                    ({"title": "Teil 3: Gemeinsam eine Aufgabe lösen", "instructions": "Sie wollen neue Leute kennenlernen."}, "plan"),
                    ({"title": "Teil 1", "instructions": "Erzählen Sie etwas über sich: Name, Herkunft."}, "contact")):
        check(testbank.teil_kind(t) == kind, f"a Teil is played as its title says, else its instructions: {t['title']} → {kind} ({testbank.teil_kind(t)})")
    for v, ok in ((0, True), (60, True), (61, False), (-1, False), (2.5, False), (True, False), ("20", False)):
        found = why(lambda p: p["parts"][2].update(prep_minutes=v))
        check((found == []) == ok and (ok or any("prep_minutes" in x for x in found)), f"a speaking part's prep_minutes {v!r} is {'kept' if ok else 'refused'} {found[:1]}")
    found = why(lambda p: p["parts"][0].update(prep_minutes=10))
    check(any("prep_minutes: only a sprechen part" in x for x in found), f"… and refused on a part that isn't Sprechen {found[:1]}")
    sjs = (HERE.parent / "static" / "js" / "speak.js").read_text(encoding="utf-8")
    prep = sjs[sjs.index("function prepare("):sjs.index("/* ======================= a session")]
    starter = sjs[sjs.index("async function start("):sjs.index("async function begin(")]
    check("Date.now()" in prep and "sessionStorage" in sjs[sjs.index("const prepKey"):sjs.index("function prepare(")] and "ownKey(" in sjs[sjs.index("const prepKey"):sjs.index("function prepare(")],
          "the preparation's countdown is a deadline on the time of day, kept in the tab per profile, test and part")
    check(not any(x in prep for x in ("voice/", "new Mic", "speak(")) and "examMode: true" in prep,
          "… it starts nothing (no voice call, no microphone) before its button; the tutor is in exam mode")
    beginner = sjs[sjs.index("async function begin("):sjs.index("const meta = sess.meta;")]
    cleared = beginner.find("prepSet(prepKey(req.test, req.part), {})")
    check("prepSet(prepKey(req.test, req.part), {})" not in prep and cleared > beginner.find("liveSet({ sid: sess.session") > beginner.find('de("voice/start", req)') > -1,
          "… its deadline and notes are cleared only once the exam has started (the next attempt gets a blank page), so a start that fails or is reloaded away keeps them")
    check(-1 < starter.find('"voice/resume"') < starter.find("prepFor(") < starter.find("begin(") and "req.test && !resumed" in starter
          and "!resumed) liveSet(null)" in starter and "let sess = resumed;" in beginner,
          "… and a test's Sprechen opens on it unless a reload comes back to an exam still running: a lost one opens on the preparation again (its notes), never on a new exam by itself")
    js = (HERE.parent / "static" / "js" / "tests.js").read_text(encoding="utf-8")
    check("preparation · " in js and "p.prep_minutes" in js, "the test page shows a speaking part's preparation time")
    runner = js[js.index("export async function renderPart"):js.index("function numbering")]
    check("Date.now()" in runner and "left - 1" not in runner, "the runner's clock is a deadline on the time of day, not a count of ticks")
    check("qq.n === n" not in js and runner.count("nums[at].indexOf(n)") == 1, "… and its gaps are found by the number shown")
    ejs = (HERE.parent / "static" / "js" / "exam.js").read_text(encoding="utf-8")
    check("const maxPlays = (x) => x.plays || 2;" in js and "const maxPlays = (t) => t.plays || PLAYS;" in ejs and ">= PLAYS" not in ejs and "PLAYS - " not in ejs,
          "a Hören task is played as often as its plays says, in a practice test and in the course's own Prüfung sets (2 when not given)")
    wjs = (HERE.parent / "static" / "js" / "write.js").read_text(encoding="utf-8")
    test_page = wjs[wjs.index("async function renderTest"):wjs.index("async function renderOne")]
    check("if (!once.first(rec))" in test_page and "const once = firstMarking()" in test_page and "Feedback only" in test_page,
          "a practice test's writing task is recorded at its first marking only (Check again is feedback)")
    exam = wjs[wjs.index("const openExam = "):wjs.index("\n", wjs.index("const openExam = "))]
    part = wjs[wjs.index("function reportPart("):wjs.index("/** #/de/write?test=")]
    check("const once = firstMarking()" in exam and "reportPart(host, exam, rec, once)" in exam and "if (!once.first(rec))" in part
          and part.index("once.first(rec)") < part.index("level/${L}/part") and "Feedback only" in part,
          "…and so is a level Prüfung's Schreiben, each time a task is opened (Check again is feedback, not a better score)")
    node = shutil.which("node")
    if node:  # (firstMarking itself: the first marking of an opening, never a rewrite, and the next after one not recorded)
        code = wjs[wjs.index("function firstMarking("):wjs.index("\n}\n", wjs.index("function firstMarking(")) + 3]
        done = subprocess.run([node, "-e", code + """const a = firstMarking(), b = firstMarking(), c = firstMarking();
const r = [a.first({id: 1}), a.first({id: 2, rewrite_of: 1}), a.first({id: 3}), b.first({id: 4, rewrite_of: 9}), b.first({id: 5})];
c.first({id: 6}); c.missed(); r.push(c.first({id: 7, rewrite_of: 6}), c.first({id: 8, rewrite_of: 7}));
console.log(JSON.stringify(r));"""], capture_output=True, text=True)
        out = json.loads(done.stdout) if done.returncode == 0 else done.stderr[:200]
        check(out == [True, False, False, False, True, True, False],
              f"…firstMarking: an opening's first marking counts, Check again and a rewrite drawn again don't, one not recorded leaves it to the next ({out})")
        # A Prüfung's task keeps its draft and (Tandem) its last marked text apart from the same task practised on the
        # Write page: a practice text drawn again would make the Prüfung's first marking a rewrite that counted for nothing.
        code = wjs[wjs.index("const draftName = "):wjs.index("\n", wjs.index("const draftName = ")) + 1]
        done = subprocess.run([node, "-e", code + """const x = {level: "B1", task_en: "Write an e-mail to a friend about your holiday plans."};
console.log(JSON.stringify([draftName({...x, kind: "exam"}), draftName({...x, kind: "pruefung"}), draftName({unit: "a1-01", kind: "unit", task_en: "Hallo"}), draftName({test: "t1", kind: "test", task_en: "Hallo"})]));"""],
                              capture_output=True, text=True)
        out = json.loads(done.stdout) if done.returncode == 0 else done.stderr[:200]
        check(out == ["draft.free.Write an e-mail to a friend about your h", "draft.free.pruefung.Write an e-mail to a friend about your h",
                      "draft.a1-01.Hallo", "draft.test.t1.Hallo"] and "ownKey(draftName(t))" in wjs and "`${draftKey}.fb`" in wjs,
              f"…a Prüfung's task keeps its draft and last marked text apart from the same task practised, whose draft stays where it was ({out})")
        # Test out's text is never kept to come back marked (Tandem): a rewrite doesn't score the part, so a kept text
        # would make every try at it feedback only for 12 hours.
        code = wjs[wjs.index("const keepsMarked = "):wjs.index("\n", wjs.index("const keepsMarked = ")) + 1] if "const keepsMarked = " in wjs else ""
        done = subprocess.run([node, "-e", "let tandem = true; const inTandem = () => tandem;\n" + code + """const u = {unit: "a1-01", task_en: "Hallo"};
const r = [keepsMarked(u), keepsMarked({...u, testout: true}), keepsMarked({kind: "pruefung", task_en: "x"})]; tandem = false; r.push(keepsMarked(u));
console.log(JSON.stringify(r));"""], capture_output=True, text=True)
        out = json.loads(done.stdout) if done.returncode == 0 else done.stderr[:200]
        check(out == [True, False, True, False] and wjs.count("keepsMarked(t)") == 2 and "inTandem() && Date.now() - (kept.at" not in wjs,
              f"…Test out's text isn't kept to come back marked, so a fresh try at it scores; other tasks' are, in Tandem only ({out})")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="check-tests-"))
    store = tmp / "tests"
    os.environ["ESZETT_TESTS"] = str(store)
    os.environ["DEUTSCH_PROGRESS"] = str(tmp / "unused")  # nothing may fall back to the real progress folder
    import claude_json
    import deutsch
    import testbank
    import testpacks
    import voice
    real_ask, claude_json.ask = claude_json.ask, no_claude
    real_warm, voice.Talk.warm = voice.Talk.warm, lambda self: None  # (a speaking session without its Claude process)
    try:
        check(testbank.store_dir() == store, "the tests folder is $ESZETT_TESTS")
        del os.environ["ESZETT_TESTS"]
        check(testbank.store_dir() in (Path.home() / ".config" / "eszett" / "tests", Path.home() / ".config" / "language-hub" / "tests"),
              "… else ~/.config/eszett/tests (or the earlier ~/.config/language-hub/tests, while that's the one there)")
        os.environ["ESZETT_TESTS"] = str(store)

        # -- the format ------------------------------------------------------------------------------------------
        example = (DOCS / "example-test.json").read_text(encoding="utf-8")
        _, found = testpacks.parse(example)
        check(found == [], f"docs/example-test.json passes the format's check {found[:3]}")
        mini = pack_mini()
        check(testpacks.problems(mini) == [], f"the check's own test passes {testpacks.problems(mini)[:3]}")
        check(any("id" in p for p in testpacks.problems({**mini, "id": "abc\n"})), "an id with a line break is refused")
        check_format_rules(mini, testpacks, testbank)

        me = deutsch.DeutschAPI(ROOT, Hub(), prog=tmp / "me", stt=NoSTT(), profile={"id": "me", "name": "Me"})
        other = deutsch.DeutschAPI(ROOT, Hub(), prog=tmp / "other", stt=NoSTT(), profile={"id": "o", "name": "Other"})

        # -- upload, list, replace --------------------------------------------------------------------------------
        code, d = me.get("tests", {})
        check(code == 200 and d["tests"] == [] and d["broken"] == [] and d["dir"] == str(store), "an empty inventory before the folder exists")
        code, d = me.post("tests/upload", {"name": "example-test.json", "text": example})
        check(code == 200 and d["id"] == "example-b1-mini" and d["replaced"] is False, "the example uploads (added)")
        check((store / "example-b1-mini.json").exists(), "… as <id>.json in the tests folder")
        code, d = me.post("tests/upload", {"name": "mini.json", "text": json.dumps(mini)})
        check(code == 200 and d["replaced"] is False, "a second test uploads")
        bad = copy.deepcopy(mini)
        bad["parts"][0]["tasks"][0]["questions"][0]["answer"] = "q"
        del bad["title"]
        code, d = me.post("tests/upload", {"name": "bad.json", "text": json.dumps(bad)})
        check(code == 400 and len(d["problems"]) == 3 and any("answer" in p for p in d["problems"]) and any("title" in p for p in d["problems"]),
              f"a file with problems is refused, each problem listed {d.get('problems')}")
        code, d = me.post("tests/upload", {"name": "x.json", "text": "{not json"})
        check(code == 400 and "not valid JSON" in d["problems"][0], "a file that isn't JSON is refused")
        code, d = me.post("tests/upload", {"name": "x.json", "text": " " * (testpacks.MAX_BYTES + 1)})
        check(code == 400 and "larger than" in d["problems"][0], "a file over 2 MB is refused")
        renamed = {**mini, "title": "Check B1, second edition"}
        code, d = me.post("tests/upload", {"name": "mini2.json", "text": json.dumps(renamed)})
        check(code == 200 and d["replaced"] is True, "the same id again replaces the test, and says so")
        code, d = other.get("tests", {})
        check([t["id"] for t in d["tests"]] == ["check-b1", "example-b1-mini"], "every profile sees the same inventory, by level and title")
        t = next(t for t in d["tests"] if t["id"] == "check-b1")
        check(t["title"] == "Check B1, second edition" and t["level"] == "B1" and t["exam"] == "telc Deutsch B1", "a test's title, level and exam")
        lesen = t["parts"][0]
        check([p["id"] for p in t["parts"]] == ["lesen", "hoeren", "sprechen", "schreiben"] and lesen["questions"] == 5 and lesen["minutes"] == 20
              and lesen["best"] is None and lesen["last"] is None and t["parts"][2]["tasks"] == 3, "its parts, with questions or tasks, minutes and no attempts yet")
        (store / "hand-edited.json").write_text('{"format": "language-hub/test@1", "id": "hand-edited"}', encoding="utf-8")
        (store / "wrong-name.json").write_text(json.dumps({**mini, "id": "another-id"}), encoding="utf-8")
        code, d = me.get("tests", {})
        broken = {b["file"]: b["problems"] for b in d["broken"]}
        check(len(d["tests"]) == 2 and "hand-edited.json" in broken and any("missing" in p for p in broken["hand-edited.json"]),
              "a file edited by hand into another shape is listed apart, with its problems")
        check(any("another-id" in p for p in broken.get("wrong-name.json", [])), "… and one whose name isn't its id")
        check(raises(lambda: me.get("tests/hand-edited", {}), RuntimeError), "a broken test doesn't open")
        odd = copy.deepcopy(mini)
        odd.update(id="odd-shapes")
        odd["parts"][0]["tasks"][1].update(questions=5)
        odd["parts"][0]["tasks"][0]["questions"][0]["n"] = [11]
        (store / "odd-shapes.json").write_text(json.dumps(odd), encoding="utf-8")
        code, d = me.get("tests", {})
        check(code == 200 and "odd-shapes.json" in {b["file"] for b in d["broken"]} and me.get("level/B1", {})[0] == 200,
              "a hand-placed file of odd shapes (questions: 5, n: [11]) is listed as broken; the inventory and the level open")
        real_problems, testpacks.problems = testpacks.problems, lambda pack: 1 / 0
        try:
            (store / "odd-shapes.json").write_text(json.dumps({**odd, "note": "changed"}), encoding="utf-8")
            code, d = me.get("tests", {})
            why = {b["file"]: b["problems"] for b in d["broken"]}.get("odd-shapes.json") or [""]
            code2, d2 = me.get("level/B1", {})
            check(code == 200 and "can't be checked" in why[0] and code2 == 200,
                  f"… and one the check itself fails on is too, never the whole folder ({why[0]})")
        finally:
            testpacks.problems = real_problems
        (store / "odd-shapes.json").unlink()
        code, d = me.get("level/B1", {})
        check(code == 200 and {t["id"] for t in d["tests"]} == {"check-b1", "example-b1-mini"}, "the B1 Prüfung lists the B1 tests")
        check(me.get("level/A1", {})[1]["tests"] == [], "… and A1's none")
        code, d = me.get("tests/format.md", {})
        check(code == 200 and d["text"].startswith("# Practice tests") and d["path"].endswith("TESTS.md"), "the format's documentation is served")
        code, d = me.get("tests/example.json", {})
        check(code == 200 and json.loads(d["text"])["id"] == "example-b1-mini", "… and its example file")

        # -- the test without its key -----------------------------------------------------------------------------
        code, d = me.get("tests/check-b1", {})
        flat = json.dumps(d["test"])
        check(code == 200 and '"answer"' not in flat and '"explain"' not in flat and '"key_source"' not in flat, "a test reaches the page without its key")
        q = d["test"]["parts"][0]["tasks"][1]["questions"]
        check(q[0]["options"] == [{"key": "a", "text": "richtig"}, {"key": "b", "text": "falsch"}] and q[1]["options"][1]["key"] == "c",
              "plain options get their keys a, b…; keyed ones keep theirs")
        check([o["key"] for o in d["test"]["parts"][0]["tasks"][0]["pool"]] == ["a", "b", "x"] and "options" not in d["test"]["parts"][0]["tasks"][0]["questions"][0],
              "a pool is sent once, with its task")
        check(d["test"]["parts"][1]["tasks"][0]["lines"][0]["de"] == "Hallo!" and d["best"] == {} and d["attempts"] == [], "a Hören task keeps its lines; no attempts yet")
        check(json.loads((store / "check-b1.json").read_text(encoding="utf-8"))["parts"][0]["tasks"][0]["questions"][0]["answer"] == "a",
              "the file itself keeps the key")
        sp = d["test"]["parts"][2]
        check(sp["prep_minutes"] == 20 and [x["prep"] for x in sp["tasks"]] == [False, True, True],
              f"a speaking part comes with its prep_minutes and which Teile to prepare (all but Kontaktaufnahme) {[x.get('prep') for x in sp['tasks']]}")
        check("Viele Firmen" not in flat and all("partner" not in x for x in sp["tasks"]) and sp["tasks"][1]["sheet"].startswith("**Homeoffice**"),
              "… without the partner's material (the learner's sheet is there)")

        # -- marking -------------------------------------------------------------------------------------------------
        answers = [["a", "x", "b"], ["b", "zz"]]  # 11 right, 12 right (x), 13 wrong, R/F right, "zz" isn't a key
        code, r = me.post("tests/check-b1/lesen/result", {"answers": answers, "secs": 600})
        check(code == 200 and r["right"] == 3 and r["total"] == 5 and abs(r["score"] - 0.6) < 1e-9 and r["passed"], f"a choice part is marked on the server ({r.get('right')}/{r.get('total')})")
        rows = r["review"][0]["questions"]
        check(rows[1]["ok"] and rows[1]["given"] == "x" and rows[1]["answer_text"] == "Keine passende Anzeige", "a pool's x is an answer like any other")
        check(not rows[2]["ok"] and rows[2]["given_text"] == "Fahrrad zu verkaufen" and rows[2]["explain"] == "No boat." and rows[2]["key_source"] == "solved",
              "the review has each answer given, the right one and why")
        check(r["review"][1]["questions"][1]["given"] is None and r["review"][1]["right"] == 1, "an answer that isn't a key counts as none")
        check(r["parts"]["scores"].get("lesen") == 0.6 and r["best"] == 0.6, "it counts for the B1 Prüfung's Lesen")
        code, r2 = me.post("tests/check-b1/lesen/result", {"answers": [[None]]})
        check(code == 200 and r2["right"] == 0 and r2["total"] == 5 and r2["best"] == 0.6 and r2["parts"]["scores"]["lesen"] == 0.6,
              "a worse try is kept, the best stays (here and in the Prüfung)")
        code, r3 = me.post("tests/check-b1/hoeren/result", {"answers": [["a"]]})
        check(code == 200 and r3["score"] == 1 and me.state()["levels"]["B1"]["parts"]["hoeren"] == 1, "a Hören part counts for Hören")
        rec = json.loads((tmp / "me" / "tests" / "check-b1.json").read_text(encoding="utf-8"))
        check(len(rec["attempts"]) == 3 and rec["attempts"][0]["answers"] == [["a", "x", "b"], ["b", None]] and rec["attempts"][0]["secs"] == 600
              and rec["attempts"][0]["right"] == 3 and rec["best"] == {"lesen": 0.6, "hoeren": 1}, "each attempt is kept, with its answers, in <progress>/tests/<id>.json")
        code, d = me.get("tests/check-b1/lesen/attempts/0", {})
        check(code == 200 and d["right"] == 3 and d["review"][0]["questions"][0]["ok"], "a past attempt is marked again")
        check(raises(lambda: me.get("tests/check-b1/hoeren/attempts/0", {}), LookupError), "… only as the part it was")
        code, d = other.get("tests/check-b1", {})
        check(d["attempts"] == [] and not (other.state()["levels"].get("B1") or {}).get("parts"), "another profile has its own attempts (none)")
        t = next(t for t in me.get("tests", {})[1]["tests"] if t["id"] == "check-b1")
        check(t["parts"][0]["best"] == 0.6 and t["parts"][0]["tries"] == 2 and t["parts"][0]["last"]["score"] == 0, "the inventory shows the best and the last try")

        # -- writing and speaking results -------------------------------------------------------------------------
        code, r = me.post("tests/check-b1/schreiben/result", {"score": 0.75, "record": "20261113-101010", "task": 0})
        check(code == 200 and r["passed"] and me.state()["levels"]["B1"]["parts"]["schreiben"] == 0.75, "a writing result counts for Schreiben")
        code, r = me.post("tests/check-b1/sprechen/result", {"score": 0.4, "record": "20261113-111111"})
        check(code == 200 and not r["passed"] and me.state()["levels"]["B1"]["parts"]["sprechen"] == 0.4, "… a speaking one for Sprechen")
        last = me.tests.attempts("check-b1")["attempts"][-2:]
        check(last[0]["record"] == "20261113-101010" and last[0]["task"] == 0 and last[1]["kind"] == "sprechen", "… each kept with its record")
        check(raises(lambda: me.post("tests/check-b1/schreiben/result", {"score": "lots"}), ValueError), "a writing result needs a score")
        check(raises(lambda: me.post("tests/check-b1/schreiben/result", {"score": 1, "record": "../../x"}), ValueError), "… and a record id that is one")
        check(raises(lambda: me.post("tests/check-b1/nope/result", {"answers": []}), LookupError), "an unknown part is refused")

        # -- a Schreiben part of several tasks: scored on all of them --------------------------------------------
        three = {**copy.deepcopy(mini), "id": "check-a2-write", "level": "A2"}
        three["parts"] = [{"id": "schreiben", "part": "schreiben", "title": "Schreiben", "minutes": 60, "tasks": [
            {"title": f"Aufgabe {k + 1}", "instructions": "Schreiben Sie.", "points": ["eins", "zwei"], "task_en": "Write."} for k in range(3)]}]
        check(me.post("tests/upload", {"name": "three.json", "text": json.dumps(three)})[0] == 200, "a test with a Schreiben part of 3 tasks uploads")
        code, r = other.post("tests/check-a2-write/schreiben/result", {"score": 0.9, "record": "20261113-121212", "task": 0})
        check(code == 200 and abs(r["best"] - 0.3) < 1e-9 and not r["passed"] and r["tasks"] == [0.9, None, None]
              and abs(other.state()["levels"]["A2"]["parts"]["schreiben"] - 0.3) < 1e-9,
              f"one task of three at 90% is the part at 30%: not passed, and 30% for the Prüfung ({r.get('best')})")
        check(raises(lambda: other.post("tests/check-a2-write/schreiben/result", {"score": 0.9}), ValueError), "… a result that names no task is refused")
        other.post("tests/check-a2-write/schreiben/result", {"score": 0.6, "task": 1})
        other.post("tests/check-a2-write/schreiben/result", {"score": 0.9, "task": 2})
        code, r = other.post("tests/check-a2-write/schreiben/result", {"score": 0.3, "task": 0})
        check(code == 200 and abs(r["best"] - 0.8) < 1e-9 and r["passed"] and r["tasks"] == [0.9, 0.6, 0.9] and abs(r["part_score"] - 0.8) < 1e-9
              and abs(other.state()["levels"]["A2"]["parts"]["schreiben"] - 0.8) < 1e-9, f"… each task keeps its best; all three: the mean ({r.get('best')})")
        a = other.tests.attempts("check-a2-write")
        check(a["attempts"][-1]["score"] == 0.3 and a["attempts"][-1]["task"] == 0 and abs(a["attempts"][-1]["part_score"] - 0.8) < 1e-9,
              "… an attempt keeps its task's score and the part's")
        t = next(t for t in other.get("tests", {})[1]["tests"] if t["id"] == "check-a2-write")
        check(abs(t["parts"][0]["best"] - 0.8) < 1e-9, "… and the inventory shows the part's")

        # -- an attempts file that can't be read is never written over -------------------------------------------
        apath = tmp / "other" / "tests" / "check-a2-write.json"
        for bad_rec in ('{"best": {"schreiben": 0.8}, "attempts": [', "[]"):
            apath.write_text(bad_rec, encoding="utf-8")
            check(raises(lambda: other.post("tests/check-a2-write/schreiben/result", {"score": 1, "task": 0}), RuntimeError)
                  and apath.read_text(encoding="utf-8") == bad_rec, f"an attempts file that is {bad_rec[:12]!r}… refuses a result and stays as it was")
            code, d = other.get("tests", {})
            check(code == 200 and "check-a2-write" in {t["id"] for t in d["tests"]} and other.get("level/A2", {})[0] == 200,
                  "… and the inventory and the level still open")
        apath.unlink()
        me.post("tests/check-a2-write/delete", {})

        # -- ids that would leave the folder ----------------------------------------------------------------------
        for tid in ("../tests/check-b1", "..", "a/../../b", "CHECK-B1", "ab", "check-b1\n", "./check-b1", "%2e%2e"):
            check(raises(lambda: me.tests.path(tid), LookupError), f"the id {tid!r} is refused")
        check(me.get("tests/../../etc", {})[0] == 404 and me.post("tests/..%2f/delete", {})[0] == 404, "… and a route with one finds nothing")
        evil = {**mini, "id": "../evil"}
        code, d = me.post("tests/upload", {"name": "evil.json", "text": json.dumps(evil)})
        check(code == 400 and not (tmp / "evil.json").exists(), "an upload can't name a file outside the folder")

        # -- speaking: the voice exam from a test's Teile ---------------------------------------------------------
        st = me.state()
        system, opener, meta = me.talk_prompt(st, "exam", None, {"mode": "exam", "test": "check-b1", "part": "sprechen"})
        check(all(x in system for x in ("Teil 1: Kontaktaufnahme", "Teil 2: Über ein Thema sprechen", "Teil 3: Gemeinsam etwas planen")),
              "the speaking prompt built from a test names its Teile")
        check("Viele Firmen holen ihre Leute" in system and "Getting to know each other" in system and "Planning together" in system,
              "… with the partner's material, and each Teil played as its kind")
        check(meta["level"] == "B1" and meta["mode"] == "exam" and [g["text"] for g in meta["goals"]] == [t["title"] for t in mini["parts"][2]["tasks"]]
              and meta["pivots_left"] == 0, "one goal per Teil, no pivots")
        check(meta["test"] == {"id": "check-b1", "part": "sprechen", "title": "Check B1, second edition: Mündlicher Ausdruck"} and meta["setting_md"]
              and "**Homeoffice**" in meta["setting"] and "Viele Firmen" not in meta["setting"], "the learner's sheet has their material, not the partner's")
        check(opener.startswith("Guten Tag") and "Teil 1: Kontaktaufnahme" in opener and "3 Teile" in opener, "the examiner opens with the first Teil")
        check("notes" not in meta and "preparation time, if you made any" in meta["setting"], "no notes given: none kept; the sheet says the notes are under it")
        secret = "Stichpunkt: Homeoffice spart Zeit (geheim)"
        sess = me.talk_start({"mode": "exam", "level": "B1", "test": "check-b1", "part": "sprechen", "notes": f"  {secret}\n- Pendeln  "})
        t = me.talks[sess["session"]]
        check(sess["meta"]["notes"] == f"{secret}\n- Pendeln" and secret not in t.system and secret not in sess["opener"],
              "the preparation notes go with the exam to the page, never into the examiner's and partner's prompt")
        resumed = me.post("voice/resume", {"session": t.id})[1]
        check(resumed["meta"]["notes"] == f"{secret}\n- Pendeln", "… and come back with it after a reload")
        rec = me._do_debrief({"session": t.id})  # (no turns: no debrief, so no Claude)
        saved = json.loads((tmp / "me" / "sessions" / f"{t.id}.json").read_text(encoding="utf-8"))
        check(rec["notes"] == saved["notes"] == f"{secret}\n- Pendeln" and me.get(f"session/{t.id}", {})[1].get("notes") == saved["notes"],
              "the session record keeps the notes, for its page")
        sess = me.talk_start({"mode": "exam", "level": "B1", "test": "check-b1", "part": "sprechen", "notes": ["not", "text"]})
        rec = me._do_debrief({"session": sess["session"]})
        check("notes" not in sess["meta"] and "notes" not in rec, "notes that aren't text are none")
        check(raises(lambda: me.talk_prompt(st, "exam", None, {"mode": "exam", "test": "check-b1", "part": "lesen"}), ValueError), "a part that isn't Sprechen is refused")
        sneaky = copy.deepcopy(mini)
        sneaky["exam"] = "<b>telc</b>"
        sneaky["parts"][2]["tasks"][0].update(title="![](https://host/t.png) Teil 1", instructions="<img src=https://host/x.png> Unterhalten Sie sich.")
        sheet = testbank.speaking(sneaky, sneaky["parts"][2])["sheet"]
        check("<img" not in sheet.replace("\\<img", "") and "![" not in sheet.replace("\\!\\[", "") and "<b>" not in sheet.replace("\\<b\\>", "")
              and "\\<img src=https://host/x.png\\> Unterhalten Sie sich." in sheet and "**Homeoffice**" in sheet,
              "the learner's sheet has the plain fields escaped (HTML or an image there is shown, not loaded); its own Markdown stays")
        check(me._route_name("#/de/tests") == "Practice tests" and me._route_name("#/de/tests/check-b1/lesen") == "Check B1, second edition: Leseverstehen"
              and me._route_name("#/de/tests/nope") is None, "the tutor's routes know the tests")

        # -- delete -------------------------------------------------------------------------------------------------
        code, d = me.post("tests/check-b1/delete", {})
        check(code == 200 and not (store / "check-b1.json").exists() and len(list((store / ".trash").glob("check-b1-*.json"))) == 1,
              "delete moves the test to .trash")
        check([t["id"] for t in me.get("tests", {})[1]["tests"]] == ["example-b1-mini"], "… and it's gone from the inventory")
        check(raises(lambda: me.post("tests/check-b1/delete", {}), LookupError) and raises(lambda: me.get("tests/check-b1", {}), LookupError),
              "a deleted test is not found")
    finally:
        claude_json.ask, voice.Talk.warm = real_ask, real_warm
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{len(FAILED)} failed" if FAILED else "\n0 failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
