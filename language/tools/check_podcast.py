"""Check the Listen & read page's podcast course (language/content/podcast.json; deutsch.py podcast, podcast_for, "podcast/listened") against
throwaway progress folders: the catalogue itself (three seasons of 40 lessons, ids unique and in order, every unit a
lesson goes with in the syllabus, a link and a topic on each); a lesson ticked as heard is kept in that learner's
state.json with its time counted as input on the day, ticked again replaces the time, taken back takes the time off
again; minutes 0 (heard before) counts nothing; an unknown lesson is a 404; a unit's payload carries its own lessons
only, with the ones heard; another learner's ticks are their own; and the shared catalogue file is never written.
The page's texts (node, common.js textSkill; input.js, unit.js read): a listening text shown before its last answer, or
a unit's text seen with Listen only off, is Lesen evidence, Hören only when heard and hidden to the end; Listen only
keeps the words from being looked up; a dialogue is read with a voice per speaker (common.js dialogueSpeakers). Its
texts (deutsch.py readers, _do_reader, with Claude stubbed): all listed, the writer told what it wrote before, and a
second reader's corrections applied (reader_fixed), or the text kept as not checked.

Run: python3 language/tools/check_podcast.py
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
os.environ.setdefault("DEUTSCH_MIND_WORKER", "0")  # (no Learner Mind worker on a throwaway folder: it calls Claude)

import deutsch  # noqa: E402

failed = 0


def check(name, ok, detail=""):
    global failed
    print(f"{'ok  ' if ok else 'FAIL'}  {name}{f' ({detail})' if detail and not ok else ''}")
    failed += 0 if ok else 1


class Hub:
    def publish(self, *a, **k):
        pass


class NoSTT:
    def status(self):
        return {"state": "off"}

    def start(self):
        pass

    def shutdown(self):
        pass


def learner(tmp, pid):
    return deutsch.DeutschAPI(ROOT / "content", Hub(), prog=Path(tmp) / pid, stt=NoSTT(), profile={"id": pid, "name": pid})


def minutes(de):
    return round(sum(d.get("input", 0) for d in de.state()["time"].values()), 2)


def check_pages():
    """The texts' evidence (common.js textSkill, run in node) and how input.js and unit.js's read step use it."""
    js = {n: (ROOT / "static" / "js" / n).read_text(encoding="utf-8") for n in ("common.js", "input.js", "unit.js")}
    inp, read = js["input.js"], js["unit.js"][js["unit.js"].find("function read(body, ctx)"):js["unit.js"].find("function sounds(body, ctx)")]
    check("a listening text: shown before the last answer, Lesen evidence and the page says so; heard and hidden, Hören",
          "textSkill({ shown: !listen || peeked, heard })" in inp and "if (skill) de(\"evidence\", { skill, band" in inp
          and "if (on && listen && !peeked && n < r.questions.length) {\n      peeked = true;" in inp and "PEEK[1]" in inp and "heard = true;" in inp)
    check("…that it was shown is kept with the text and read back on load, so a reload doesn't make it unseen",
          "peeked = listen && !!r.peeked" in inp and "de(`reader/${r.id}/peek`, {})" in inp and "PEEK[peeked ? 1 : 0]" in inp)
    check("a unit's text: Listen only keeps its words from being looked up, and its answers are Hören only when it stayed hidden",
          "if (w && !hideText) return wordPopup(" in read and "let shown = !hideText, heard = false;" in read
          and "if (!hideText && !reported) shown = true;" in read and "const skill = textSkill({ shown, heard });" in read and 'skill: "lesen"' not in read)
    node = shutil.which("node")
    if not node:
        return print("skip  common.js textSkill needs node")
    reader_answers(node, inp)
    c = js["common.js"]
    if "export const textSkill" not in c:
        return check("common.js has textSkill", False)
    fn = c[c.index("export const textSkill"):]
    fn = fn[:fn.index(";\n") + 1].replace("export ", "")
    cases = [{"shown": True, "heard": True}, {"shown": True, "heard": False}, {"shown": False, "heard": True}, {"shown": False, "heard": False}]
    run = subprocess.run([node, "-e", fn + f"console.log(JSON.stringify({json.dumps(cases)}.map(textSkill)))"], capture_output=True, text=True)
    check("textSkill: seen is Lesen, heard unseen is Hören, neither is nothing", run.stdout.strip() == '["lesen","lesen","hoeren",null]', run.stdout + run.stderr[:300])

    # A dialogue read aloud: a voice per speaker (castVoices), its speakers from the text's own list or guessed by name
    for name, src in (("input.js", inp), ("unit.js read", read)):
        check(f"{name}: each line in its speaker's voice, the next one fetched in it too",
              "cast = castVoices(speakers);" in src and "prefetch(" in src and "voiceOf(" in src[src.find("prefetch("):][:80]
              and "].de, voiceOf(" in src and "dialogueSpeakers(" in src)
    check("input.js: a new text's own speakers come first", "dialogueSpeakers(r.lines, r.speakers)" in inp)
    if "export function dialogueSpeakers" not in c:
        return check("common.js has dialogueSpeakers", False)
    fn = c[c.index("const WOMAN = "):]
    fn = fn[:fn.index("\n}\n") + 2].replace("export ", "")
    lines = lambda *ws: [{"who": w, "de": "x"} for w in ws]
    cases = [[lines("Tim", "Sofia", "Tim"), None], [lines("Frau Kaya", "Herr Demir"), None], [lines("Kellnerin", "Luca", "Malte", "Lea Hoffmann", "Dr. Lange", "Ayşe"), None],
             [lines("Anna", "Kim"), [{"name": "Kim", "gender": "f"}, {"name": "Anna", "gender": "x"}]], [lines("Tim", "Tim"), None], [[{"de": "x"}], None]]
    run = subprocess.run([node, "-e", fn + f"console.log(JSON.stringify({json.dumps(cases)}.map(([l, g]) => dialogueSpeakers(l, g).map((x) => x.name + ':' + x.gender))))"],
                         capture_output=True, text=True)
    want = [["Tim:m", "Sofia:f"], ["Frau Kaya:f", "Herr Demir:m"], ["Kellnerin:f", "Luca:m", "Malte:m", "Lea Hoffmann:f", "Dr. Lange:m", "Ayşe:f"],
            ["Anna:f", "Kim:f"], [], []]
    check("dialogueSpeakers: in order of speaking, the text's genders first, else by name; one speaker or none, the learner's own voice",
          run.stdout.strip() == json.dumps(want, ensure_ascii=False, separators=(",", ":")), run.stdout + run.stderr[:300])


def raises(kind, fn):
    try:
        fn()
    except kind:
        return True
    except Exception:
        return False
    return False


def reader_answers(node, inp):
    """Listen & read's questions (input.js reader, its onResult run in node with the page stubbed): a wrong answer
    disputed (I think mine is right too, common.js exercise calls onResult again) takes its own result's place, so the
    end comes at the last question, once."""
    a = min(i for i in (inp.find("  const results = r.questions"), inp.find("  let right = 0, n = 0")) if i >= 0)
    body = inp[a:inp.index("  pageContext.set(", a)]
    stub = """
const calls = [], sits = [], handlers = [], els = {}; let reveals = 0;
const r = {id: "x", title: "t", level: "A1", questions: [1, 2, 3, 4, 5].map((k) => ({prompt: "q" + k, options: ["a", "b"], answer: 0}))};
const listen = true, peeked = false, heard = true, view = {};
const de = (p, b) => { calls.push([p, b]); return Promise.resolve({}); };
const $ = (sel) => (els[sel] ||= {textContent: "", innerHTML: "", appendChild() {}});
const document = {createElement: () => ({})}, pageSecs = () => 0, answerOf = () => ({}), reveal = () => reveals++;
const sittingDone = (x) => sits.push(x), levelBand = () => 2, toast = () => {}, handInSpot = () => "";
const textSkill = ({shown, heard}) => shown ? "lesen" : heard ? "hoeren" : null;
const exercise = (h, ex, opt) => handlers.push(opt.onResult);
""" + body + """
const ev = () => calls.filter((c) => c[0] === "evidence");
const out = {};
handlers[0]({ok: false}); handlers[0]({ok: false, judged: true});
handlers[1]({ok: true}); handlers[2]({ok: true}); handlers[3]({ok: true});
out.at4 = {count: $("#qs-count").textContent, ev: ev().length, reveals, sits: sits.length};
handlers[4]({ok: true});
out.at5 = {count: $("#qs-count").textContent, ev: ev().map((c) => c[1]), reveals, sits: sits.map((x) => [x.n, x.wrong])};
handlers[0]({ok: true, judged: true});
out.after = {ev: ev().length, sits: sits.length};
console.log(JSON.stringify(out));
"""
    run = subprocess.run([node, "-e", stub], capture_output=True, text=True)
    try:
        out = json.loads(run.stdout)
    except ValueError:
        return check("input.js reader: its answers counted in node", False, run.stdout + run.stderr[:400])
    check("input.js reader: a wrong answer disputed and judged again counts once, so 4 of 5 answered is not the end",
          out["at4"] == {"count": "4/5", "ev": 0, "reveals": 0, "sits": 0}, str(out))
    check("…the end comes with the fifth answer, once: Hören booked from 4 of 5 right, the sitting 5 answers with 1 wrong",
          out["at5"]["count"] == "5/5" and out["at5"]["reveals"] == 1 and out["at5"]["sits"] == [[5, 1]]
          and [e["skill"] for e in out["at5"]["ev"]] == ["hoeren"] and out["at5"]["ev"][0]["band"] == 2, str(out))
    check("…and a dispute upheld after the end doesn't end it again", out["after"] == {"ev": 1, "sits": 1}, str(out))


class FakeClaude:
    """claude_json.ask, stubbed: each call kept, answered by the function the check sets (prompt, system) -> dict."""

    def __init__(self):
        self.calls, self.answer = [], None

    def __call__(self, prompt, schema, system, **kw):
        self.calls.append({"prompt": prompt, "system": system, **kw})
        out = self.answer(prompt, system)
        if isinstance(out, Exception):
            raise out
        return json.loads(json.dumps(out))


def check_readers(tmp):
    """Listen & read's texts: all of them listed (the page shows 20, the rest on Show all), and the writer told the titles
    and topics written before."""
    de = learner(tmp, "r")
    real, fake = deutsch.claude_json.ask, FakeClaude()
    deutsch.claude_json.ask = fake
    try:
        (de.prog / "readers").mkdir(parents=True, exist_ok=True)
        for i in range(105):  # (older texts, as the reader writes them)
            rid = f"2026{(i // 28) + 1:02d}{(i % 28) + 1:02d}-120000"
            (de.prog / "readers" / f"{rid}.json").write_text(json.dumps({"id": rid, "ts": 1.7e9 + i, "title": f"Text {i}", "topic": "Im Park" if i == 104 else None,
                                                                          "level": "A1", "kind": "read", "lines": [], "questions": [], "glossary": []}))
        items = de.get("readers", {})[1]["items"]
        check("every text is listed, the oldest too (not the newest 100)", len(items) == 105 and items[0]["title"] == "Text 104" and items[-1]["title"] == "Text 0")
        inp = (ROOT / "static" / "js" / "input.js").read_text(encoding="utf-8")
        check("the page: the newest 20, the rest on Show all", "list.items.map((r, i) =>" in inp and '${i >= 20 ? "hidden" : ""}' in inp
              and "Show all ${list.items.length}" in inp and '$$(".hist-row[hidden]", view).forEach((x) => (x.hidden = false))' in inp)
        text = {"title": "Neu im Park", "lines": [{"de": "Hallo.", "en": "Hello."}], "glossary": [], "questions": []}
        fake.answer = lambda prompt, system: text if system == deutsch.READER_SYSTEM else {"lines": [], "questions": [], "glossary": [], "notes": []}
        de._do_reader({"kind": "read", "level": "A1", "topic": "Im Park"})
        p = next(c["prompt"] for c in fake.calls if c["system"] == deutsch.READER_SYSTEM)
        check("the writer is told the texts before: titles and topics, the newest 30, not to repeat them",
              "Already written for them" in p and '"Text 104" (topic: Im Park)' in p and '"Text 75"' in p and '"Text 74"' not in p, p[-400:])

        # A second reader checks each text before the learner gets it; its corrections are applied.
        text = {"title": "Im Park", "speakers": [{"name": "Anna", "gender": "f"}, {"name": "Ben", "gender": "m"}],
                "lines": [{"who": "Anna", "de": "Ich gehe in die Park.", "en": "I go to the park."}, {"who": "Ben", "de": "Ich auch.", "en": "Me too."}],
                "glossary": [{"de": "Park", "en": "park"}, {"de": "Kino", "en": "cinema"}],
                "questions": [{"prompt": "Wohin geht Anna?", "options": ["In den Park", "Ins Kino"], "answer": 4},
                              {"prompt": "Wer geht auch?", "options": ["Ben", "Anna"], "answer": 0}, {"prompt": "Was?", "options": ["x"], "answer": 0}]}
        fix = {"lines": [{"i": 0, "de": "Ich gehe in den Park.", "en": "I'm going to the park."}, {"i": 9, "de": "x", "en": "x"}],
               "questions": [{"i": 0, "prompt": "Wohin geht Anna?", "options": ["In den Park", "Ins Kino"], "answer": 0}, {"i": 1, "answer": 7}],
               "glossary": [{"i": 0, "de": "der Park", "en": "park"}, {"i": 1, "drop": True}],
               "notes": ["in den Park (Akkusativ)", "Q1's key", "Kino isn't in the text"]}
        fake.calls, fake.answer = [], lambda prompt, system: text if system == deutsch.READER_SYSTEM else fix
        rec = de._do_reader({"kind": "listen", "level": "A1", "topic": "Im Park"})
        second = fake.calls[-1]
        check("the check is a second call, to the background model, with each part of the text by its index",
              len(fake.calls) == 2 and second["system"] == deutsch.READER_CHECK_SYSTEM and second.get("model") == de.background_model() == "sonnet"
              and '"i": 2, "prompt": "Was?"' in second["prompt"] and "Kind: a dialogue to listen to" in second["prompt"], str(second)[:300])
        saved = json.loads((de.prog / "readers" / f"{rec['id']}.json").read_text())
        check("…its corrections applied: a line, a key, a glossary entry corrected or dropped; one for no such index left out",
              saved["lines"][0] == {"who": "Anna", "de": "Ich gehe in den Park.", "en": "I'm going to the park."} and saved["lines"][1]["de"] == "Ich auch."
              and [q["answer"] for q in saved["questions"]][:1] == [0] and saved["glossary"] == [{"de": "der Park", "en": "park"}]
              and saved["speakers"] == text["speakers"], str(saved))
        check("…a question it found wrong whose correction can't be used (its key out of range) is dropped, not kept as written",
              [q["prompt"] for q in saved["questions"]] == ["Wohin geht Anna?"], str(saved["questions"]))
        check("…kept as checked, with what was corrected", saved["checked"] is True and saved["fixes"] == 5 and saved["check_notes"][0] == "in den Park (Akkusativ)", str(saved))
        fix = {"lines": [{"i": 0, "de": "Ich gehe in den Park.", "en": " "}], "questions": [{"i": 0, "prompt": "", "options": ["a", "b"], "answer": 0}],
               "glossary": [{"i": 1, "de": "das Kino", "en": ""}], "notes": ["line 1", "Q1", "Kino"]}
        rec = de._do_reader({"kind": "read", "level": "A1"})
        saved = json.loads((de.prog / "readers" / f"{rec['id']}.json").read_text())
        check("a line it found wrong whose correction can't be used (no English) stays as written, and the text isn't marked checked; "
              "a question or glossary entry so corrected is dropped",
              saved["checked"] is False and saved["lines"][0]["de"] == "Ich gehe in die Park." and [q["prompt"] for q in saved["questions"]] == ["Wer geht auch?"]
              and saved["glossary"] == [{"de": "Park", "en": "park"}], str(saved))
        fake.answer = lambda prompt, system: text if system == deutsch.READER_SYSTEM else RuntimeError("Claude took too long to answer.")
        rec = de._do_reader({"kind": "read", "level": "A1"})
        saved = json.loads((de.prog / "readers" / f"{rec['id']}.json").read_text())
        check("a text that couldn't be checked: kept as written, marked not checked; a question that can't be answered right still dropped",
              saved["checked"] is False and saved["lines"][0]["de"] == "Ich gehe in die Park." and len(saved["glossary"]) == 2
              and [q["prompt"] for q in saved["questions"]] == ["Wer geht auch?"], str(saved))
        code, _ = de.post(f"reader/{rec['id']}/peek", {})
        code2, got = de.get(f"reader/{rec['id']}", {})
        check("a listening text shown before its questions were done: kept with it (peeked), and read back on load",
              code == 200 and code2 == 200 and got.get("peeked") is True and got["lines"] == saved["lines"], str(got)[:200])
        check("…an unknown text: not found", raises(LookupError, lambda: de.post("reader/nope/peek", {})))
        sec = (ROOT / "docs" / "DESIGN.md").read_text(encoding="utf-8").split("## 7. ")[1].split("\n## ")[0]
        check("DESIGN §7 says what the reader writes: four or five multiple-choice questions, plays not limited",
              "questions: 4-5 comprehension questions, multiple choice" in deutsch.READER_SYSTEM and sec.count("four or five multiple-choice") == 2
              and "as many plays as you like" in sec and "three comprehension questions" not in sec and "Goethe Hören format" not in sec)
        check("…its page says so in a small line, and its words aren't offered to Review all at once; the wait says there are two readings",
              'unchecked = r.checked === false' in inp and "Not checked: the second reading failed" in inp and '${unchecked ? "" : `<button class="btn small" id="add-all">' in inp
              and "then a second reader checks it" in inp)
    finally:
        deutsch.claude_json.ask = real
        de.shutdown(stt=False)


def main():
    check_pages()
    with tempfile.TemporaryDirectory() as tmp:
        check_readers(tmp)
    src = ROOT / "content" / "podcast.json"
    before = hashlib.sha256(src.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory() as tmp:
        de, other = learner(tmp, "a"), learner(tmp, "b")
        try:
            code, pod = de.get("podcast", {})
            lessons = [x for s in pod["seasons"] for x in s["lessons"]]
            check("the catalogue: three seasons of 40 lessons", code == 200 and [len(s["lessons"]) for s in pod["seasons"]] == [40, 40, 40])
            check("a season under another name in podcast apps says so, on itself and on its lessons",
                  all(x.get("show") == s.get("show") for s in pod["seasons"] for x in s["lessons"]) and pod["seasons"][2].get("show"))
            check("ids unique, in order, season and number in them",
                  [x["id"] for x in lessons] == [f"s{s['n']}-{i:02d}" for s in pod["seasons"] for i in range(1, 41)]
                  and all(x["season"] == s["n"] and x["n"] == i for s in pod["seasons"] for i, x in enumerate(s["lessons"], 1)))
            bad = [x["id"] for x in lessons if not x["units"] or any(u not in de.meta for u in x["units"]) or len(set(x["units"])) != len(x["units"])]
            check("every lesson goes with units of the syllabus", not bad, bad)
            bad = [x["id"] for x in lessons if not x["url"].startswith("https://") or not x["title"].strip() or not x.get("topic", "x").strip() or not 0 < x["minutes"] <= 240]
            check("a link, a topic and minutes on each", not bad, bad)
            check("the units named come with number, level and title", set(pod["units"]) == {u for x in lessons for u in x["units"]}
                  and all(set(v) == {"n", "level", "title"} for v in pod["units"].values()))
            check("nothing heard at the start", pod["listened"] == {} and minutes(de) == 0)

            x, y = lessons[0], lessons[45]
            code, r = de.post("podcast/listened", {"id": x["id"]})
            rec = r["listened"].get(x["id"]) or {}
            check("ticked: kept with its time, counted as input today", code == 200 and rec.get("minutes") == x["minutes"]
                  and rec.get("day") == deutsch._today() and minutes(de) == x["minutes"] and de.state()["podcast"].keys() == {x["id"]})
            de.post("podcast/listened", {"id": x["id"], "minutes": 35})
            check("ticked again: the time replaced, not added", minutes(de) == 35 and de.state()["podcast"][x["id"]]["minutes"] == 35)
            code, r = de.post("podcast/listened", {"id": y["id"], "minutes": 0})
            check("heard before (minutes 0): ticked, no time", code == 200 and r["listened"][y["id"]]["minutes"] == 0 and minutes(de) == 35)
            check("GET podcast shows both", set(de.get("podcast", {})[1]["listened"]) == {x["id"], y["id"]})

            uid = x["units"][0]
            up = de.get(f"unit/{uid}", {})[1]["podcast"]
            check("a unit's payload: its own lessons only, the heard ones marked",
                  up["lessons"] and all(uid in l["units"] for l in up["lessons"]) and x["id"] in up["listened"]
                  and len(up["lessons"]) == sum(1 for l in lessons if uid in l["units"]) and set(up["listened"]) <= {l["id"] for l in up["lessons"]})

            check("another learner: nothing heard", other.get("podcast", {})[1]["listened"] == {} and minutes(other) == 0)
            check("an unknown lesson: 404, nothing kept", de.post("podcast/listened", {"id": "s9-99"})[0] == 404 and len(de.state()["podcast"]) == 2)

            rows = [r for r in de.done_today(de.state(), {})["rows"] if r["kind"] == "input"]
            check("Done today: one row for the tick that stands (not the replaced one, not the one heard before)",
                  len(rows) == 1 and 35 in rows[0].values(), str(rows))
            check("minutes that are no number: refused, nothing changed", de.post("podcast/listened", {"id": x["id"], "minutes": float("nan")})[0] == 400
                  and de.post("podcast/listened", {"id": x["id"], "minutes": "long"})[0] == 400 and x["id"] in de.state()["podcast"]
                  and minutes(de) == 35)
            code, r = de.post("podcast/listened", {"id": x["id"], "undo": True})
            check("taken back: gone, its time off the day", code == 200 and x["id"] not in r["listened"] and minutes(de) == 0)
            de.post("podcast/listened", {"id": y["id"], "undo": True})
            de.post("podcast/listened", {"id": y["id"], "undo": True})
            check("taken back twice: still nothing, no minus", de.state()["podcast"] == {} and minutes(de) == 0)
            check("Done today: nothing left of them", not [r for r in de.done_today(de.state(), {})["rows"] if r["kind"] == "input"])
        finally:
            de.shutdown(stt=False)
            other.shutdown(stt=False)
    check("the shared catalogue file is untouched", hashlib.sha256(src.read_bytes()).hexdigest() == before)
    print(f"\n{failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
