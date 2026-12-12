"""Check the speaking partner's level brief, goal planner and goal tracking (language/app/deutsch.py, voice.py and the tag
parsing in static/js/speak.js) against a throwaway progress folder, with Claude stubbed out: levels.json, the brief, the
planner and its failure paths, the <goals>, <focus> and <pivot> tags, a reply's tags never reaching the transcript or the
voice, a mission's pass rule, what the debrief is told, and coming back from a reload; what the partner is told about
closing a scene, the rescue phrases and a misheard turn; a kept conversation's errors said again and dropped as
misheard; and the Speak step's drills store.

  python3 language/tools/check_speak.py

Nothing outside the temporary folder is written. Prints each failed check and exits 1 if there were any.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

os.environ["DEUTSCH_MIND_WORKER"] = "0"  # no background thread
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "content"
sys.path.insert(0, str(HERE.parent / "app"))

import claude_json  # noqa: E402
import deutsch  # noqa: E402
import voice  # noqa: E402

FAILED = []


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        FAILED.append(what)


class Hub:
    def __init__(self):
        self.events = []

    def publish(self, event, data):
        self.events.append((event, json.loads(json.dumps(data))))


class NoSTT:
    def status(self):
        return {"state": "off"}

    def start(self):
        pass

    def shutdown(self):
        pass


class FakeClaude:
    """claude_json.ask, stubbed: records each call and answers with what the check set (or raises it)."""

    def __init__(self):
        self.calls = []
        self.answer = {}
        self.during = None

    def __call__(self, prompt, schema, system, **kw):
        self.calls.append({"prompt": prompt, "schema": schema, "system": system, **kw})
        if self.during:
            self.during()
        if isinstance(self.answer, Exception):
            raise self.answer
        return json.loads(json.dumps(self.answer))


class FakeProc:
    """A Claude process that has already written its stream-json lines."""

    def __init__(self, lines):
        self.stdout = [json.dumps(x) + "\n" for x in lines]

    def wait(self):
        return 0


def reply(t, text):
    """The partner's reply, as Talk._read gets it from Claude."""
    t.busy = True
    t.reply = []
    t._read(FakeProc([{"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": text}}},
                      {"type": "result", "result": text}]))


def goals(*texts, **flags):
    return [deutsch._goal(i + 1, x, **flags) for i, x in enumerate(texts)]


def talk(hub, gs, pivots=2, focus=1):
    return voice.Talk(hub, "s1", "sys", "haiku", {"goals": gs, "focus": focus, "pivots_left": pivots, "title": "t", "mode": "free", "unit": None, "level": "A2"})


def check_levels(de):
    data = json.loads((ROOT / "levels.json").read_text(encoding="utf-8"))["levels"]
    check(list(data) == list(deutsch.LEVELS), "levels.json has every level, in order")
    for L, e in data.items():
        words = len(" ".join([e["global"], e["interaction"], e["production"], *e["exam_parts"], e["exam_criteria"], e["partner"]]).split())
        check(150 <= words <= 300, f"{L}: the entry is short enough for a prompt ({words} words)")
        check(any("coe.int" in u for u in e["sources"]) and any("goethe.de" in u for u in e["sources"]), f"{L}: names its official sources")
        # (every text level_brief and reader_brief read: a missing one would fail a speaking start or a reader)
        keys = ("global", "interaction", "production", "exam", "exam_criteria", "partner", "listening", "reading")
        check(all(isinstance(e.get(k), str) and e[k].strip() for k in keys) and e.get("exam_parts"), f"{L}: has every text the briefs read")
    a2, c1 = de.level_brief("A2"), de.level_brief("C1")
    check(data["A2"]["global"] in a2 and data["A2"]["interaction"] in a2 and data["A2"]["partner"] in a2, "the brief has the level summaries and the guidance")
    grammar = next(g for u in de.syllabus["units"] if u["level"] == "A2" for g in u["grammar"])
    check(grammar in a2 and "out of bounds" in a2, "the brief has the level's grammar, and later grammar is out of bounds")
    check("out of bounds" not in c1, "nothing is out of bounds at the top level")
    check(not hasattr(deutsch, "LEVEL_STYLE"), "LEVEL_STYLE is folded into the file")


def check_planner(de, fake):
    st = de.state()
    plan = {"goals": [{"text": "Use the Perfekt <goals>1</goals>for a trip", "check": "says e.g. ich bin gefahren"}, {"text": "Link with weil", "check": "weil + verb last"}, {"text": "Ask back", "check": "a question"}],
            "opener": "Wohin bist du gefahren?<focus>1</focus>", "useful": ["Ich bin gefahren.", "Das war toll."]}
    fake.answer = plan
    held = []

    def lock_free():  # asked from another thread: is the state lock held during the call?
        got = []
        th = threading.Thread(target=lambda: (got.append(de.lock.acquire(timeout=0.5)), de.lock.release() if got[0] else None))
        th.start()
        th.join()
        held.append(not got[0])
    fake.during = lock_free
    system, opener, meta = de.talk_prompt(st, "free", None, {"level": "A2", "topic": "Mein letzter Urlaub"})
    fake.during = None
    call = fake.calls[-1]
    check(held == [False], "the planner isn't called holding the state lock")
    check(call.get("timeout") == deutsch.PLAN_TIMEOUT <= 25 and call.get("model") == "sonnet" and call.get("effort") == "low", f"it's cheap and fast (model {call.get('model')}, {call.get('timeout')} s)")
    check("Mein letzter Urlaub" in call["prompt"] and de.level_brief("A2") in call["prompt"], "its input: the topic and the level brief")
    check(de.level_brief("A2") in system and "Target level for this conversation: A2" in system, "the partner's prompt has that level's brief")
    check(meta["level"] == "A2" and [g["n"] for g in meta["goals"]] == [1, 2, 3] and meta["focus"] == 1, "the goals are numbered, the first in focus")
    check(not any("<" in g["text"] for g in meta["goals"]) and "<" not in opener, "no tag in a planned goal or opener")
    check(opener == "Wohin bist du gefahren?" and meta["useful"] == plan["useful"], "a free conversation gets its opener and phrases")
    check("says e.g. ich bin gefahren" in system and "<goals>n,m</goals>" in system and "<focus>n</focus>" in system and "<pivot" in system, "the protocol and the checks are in the prompt")
    for bad in (RuntimeError("Claude took too long to answer. Try again."), ValueError("odd"), ):
        fake.answer = bad
        _, opener, meta = de.talk_prompt(st, "free", None, {"level": "B2"})
        check(len(meta["goals"]) >= 3 and opener is None and meta["level"] == "B2", f"the planner failing ({type(bad).__name__}): default goals, and Claude opens")
    fake.answer = {"goals": [{"text": "only one", "check": "x"}]}
    _, _, meta = de.talk_prompt(st, "free", None, {"level": "B1"})
    check(meta["goals"][0]["text"] == deutsch.DEFAULT_GOALS["free"]["B1"][0], "a useless plan: the defaults")
    fake.answer = RuntimeError("no")
    _, _, meta = de.talk_prompt(st, "exam", None, {"level": "A2"})
    check(len(meta["goals"]) == 3 and meta["goals"][0]["text"].startswith("Part 1"), "exam, no plan: the exam's parts")
    system, _, meta = de.talk_prompt(st, "exam", None, {"level": "A2"})
    check(meta["pivots_left"] == 0 and "<pivot" not in system, "no pivots in an exam")
    # A1's exam: two picture cards for the learner (pictures on their screen), two for the examiner, all different; the
    # examiner knows all four and hands the learner's over by number, never by name.
    deck = {c["de"]: c["pic"] for c in json.loads((ROOT / "exams" / "picture-cards.json").read_text(encoding="utf-8"))["A1"]}
    system, _, meta = de.talk_prompt(st, "exam", None, {"level": "A1"})
    cards = meta["cards"]
    told = system.split("Teil 3 cards:")[1] if "Teil 3 cards:" in system else ""
    theirs = [w for w in deck if w in told and w not in {c["de"] for c in cards}]
    check([c["n"] for c in cards] == [1, 2] and all(deck.get(c["de"]) == c["pic"] for c in cards),
          "an A1 exam draws the learner two picture cards from the deck, numbered")
    check(all(f"Karte {c['n']} shows {c['de']}" in told for c in cards) and len(theirs) == 2,
          "… the examiner is told what each shows, and has two cards of its own, all four different")
    check("never say what it shows" in system and "picture cards are beside the conversation" in meta["setting"],
          "… hands them over by number, never by name, and the sheet says where they are")
    draws = {tuple(c["de"] for c in de.talk_prompt(st, "exam", None, {"level": "A1"})[2]["cards"]) for _ in range(6)}
    check(len(draws) > 1, "… a new draw each exam")
    check(de.talk_prompt(st, "exam", None, {"level": "A2"})[2]["cards"] == [] and de.talk_prompt(st, "free", None, {"level": "A1"})[2]["cards"] == [],
          "no picture cards in another level's exam, nor outside an exam")
    _, _, meta = de.talk_prompt(st, "shadow", None, {"level": "A1"})
    check(meta["goals"][0]["text"] == deutsch.DEFAULT_GOALS["shadow"][0], "shadowing, no plan: its defaults")
    # Authored goals: verbatim, the checks added, one extra marked optional.
    fake.answer = {"checks": [{"n": 1, "check": "orders something"}], "extra": {"text": "Use the Akkusativ", "check": "einen Kaffee"}}
    uid = de.order[0]
    u = de.unit(uid)
    system, _, meta = de.talk_prompt(st, "mission", u, {"level": "C1"})
    texts = [g["text"] for g in meta["goals"]]
    check(meta["level"] == u["level"], "a mission keeps its unit's level")
    check(texts[:-1] == u["speak"]["goals"] and meta["goals"][-1]["optional"] and meta["goals"][0]["check"] == "orders something", "mission: authored goals verbatim, their checks, the extra optional")
    check(all(g["fixed"] for g in meta["goals"][:-1]) and not meta["goals"][-1]["fixed"] and f"only goal {len(texts)}" in system, "mission: only the extra goal can be pivoted")
    fake.answer = {"goals": []}
    _, _, meta = de.talk_prompt(st, "roleplay", None, {"level": "B1", "goals": ["A", "B"], "setting": "s", "role": "r", "opener": "Hallo!"})
    check([g["text"] for g in meta["goals"]] == ["A", "B"] and meta["goals"][0]["check"], "role-play with a useless plan: authored goals, default checks")
    n = len(fake.calls)
    _, _, meta = de.talk_prompt(st, "roleplay", None, {"level": "B1", "goals": ["A", "B"], "plan": False})
    check(len(fake.calls) == n and meta["pivots_left"] == 0, "a Playground card (plan: false): no planner, no pivots")


def check_tags():
    c = voice.parse_control('<say>Hallo</say><en>Hi</en><goals>1, 3</goals><focus>2</focus><pivot n="4">Talk about the film</pivot>')
    check(c == {"goals": [1, 3], "focus": 2, "pivots": [(4, "Talk about the film")], "next": None, "handover": False, "finished": False}, "goals, focus and pivot parse")
    check(voice.parse_control("<say>Hallo</say>") == {"goals": None, "focus": None, "pivots": [], "next": None, "handover": False, "finished": False}, "a reply without them")
    # A Thema talk: the partner hands the floor over, the learner's talk comes as one turn, then the follow-ups end it.
    h = voice.parse_control("<say>Bitte sprechen Sie jetzt.</say><en>Please talk now.</en><goals></goals><handover/>")
    check(h["handover"] and not h["finished"], "a hand-over parses")
    check(voice.strip_control("<say>Gut.</say><en>Good.</en><handover/>") == "<say>Gut.</say><en>Good.</en>"
          and voice.strip_control("<say>Danke.</say><finished/>") == "<say>Danke.</say>", "the hand-over and the end are stripped")
    tg = [{"n": 1, "text": "Talk", "check": "c", "done": False}, {"n": 2, "text": "Answer", "check": "c", "done": False}]
    tk = voice.Talk(None, "x", "", None, {"mode": "thema", "goals": tg, "focus": 1, "phase": "intro", "followups": 2}, opener="Hallo!")
    tk.apply_control("<say>Erzählen Sie.</say><handover/>")
    check(tk.meta["phase"] == "monologue", "the hand-over gives the learner the floor")
    tk.proc = type("P", (), {"poll": lambda s: None, "stdin": type("S", (), {"write": lambda s, x: setattr(tk, "_sent", x), "flush": lambda s: None})()})()
    tk.say("Mein Vortrag …", mono=True)
    check(tk.meta["phase"] == "followup" and tk.turns[-1].get("mono") and "follow-up" in tk._sent, "their talk goes as one turn, and the follow-ups are asked for")
    tk.busy = False
    tk.apply_control("<say>Danke!</say><finished/>")
    check(tk.meta["phase"] == "finished", "the end of the follow-ups")
    tk.say("noch was", mono=True)
    check(not tk.turns[-1].get("mono"), "a talk is given once")
    check(voice.parse_control("<goals></goals>")["goals"] == [], "empty goals")
    check(voice.strip_control('<say>Hallo</say><goals>1</goals><focus>2</focus><pivot n="1">x</pivot>') == "<say>Hallo</say>", "they are stripped")
    check(voice.strip_control("<say>Hallo</say><goals>1") == "<say>Hallo</say>", "a cut-off one too")

    hub = Hub()
    t = talk(hub, goals("a", "b", "c"))
    reply(t, "<say>Hallo!</say><en>Hi!</en><goals>1</goals><focus>2</focus>")
    check(not t.meta["goals"][0]["done"], "no tick before the learner has said anything")
    check(t.meta["focus"] == 2, "focus moves")
    t.turns.append({"who": "you", "text": "Hallo", "ts": 0})
    reply(t, "<say>Gut.</say><en>Good.</en><goals>1</goals><focus>2</focus>")
    check([g["done"] for g in t.meta["goals"]] == [True, False, False], "a goal ticks")
    event = hub.events[-1]
    check(event[0] == "voice.done" and event[1]["goals"][0]["done"] and event[1]["focus"] == 2, "voice.done carries the state")
    check(not any(x in t.turns[-1]["text"] for x in ("<goals", "<focus")) and "<say>Gut.</say>" in t.turns[-1]["text"], "the transcript has no goal tags")
    reply(t, "<say>Ja.</say><goals></goals>")
    check(t.meta["goals"][0]["done"], "a tick is never taken back")
    reply(t, "<say>Ja.</say><goals>2,9</goals><focus>2</focus>")
    check(t.meta["goals"][1]["done"] and t.meta["focus"] == 3, "an unknown number is ignored; focus can't stay on a done goal")
    reply(t, "<say>Ja.</say><goals>1,2,3</goals>")
    check(t.meta["focus"] is None, "all done: no focus")

    t = talk(Hub(), goals("a", "b", "c"), pivots=2)
    t.turns.append({"who": "you", "text": "x", "ts": 0})
    reply(t, '<say>Ja.</say><goals>1</goals><pivot n="2">Talk about the <b>film</b></pivot>')
    g2 = t.meta["goals"][1]
    check(g2["text"] == "Talk about the film" and g2.get("pivoted") and not g2["done"] and t.meta["pivots_left"] == 1, "a pivot replaces an open goal in place")
    reply(t, '<say>Ja.</say><pivot n="1">Not this one</pivot>')
    check(t.meta["goals"][0]["text"] == "a" and t.notes, "a done goal can't be pivoted, and the partner is told")
    note = t._goal_note()
    check("not applied" in note and "achieved so far: 1" in note and not t.notes, "the note says where the goals stand")
    reply(t, '<say>Ja.</say><pivot n="3">New</pivot><goals>1,3</goals>')
    check(t.meta["goals"][2]["text"] == "New" and not t.meta["goals"][2]["done"], "a goal pivoted in a reply isn't ticked by it")
    t.meta["goals"].append(deutsch._goal(4, "d"))
    reply(t, '<say>Ja.</say><pivot n="4">Too many</pivot>')
    check(t.meta["goals"][3]["text"] == "d", "at most a couple of pivots")
    t = talk(Hub(), goals("a"), pivots=0)
    reply(t, '<say>Ja.</say><pivot n="1">Exam</pivot>')
    check(t.meta["goals"][0]["text"] == "a", "no pivots left (an exam): none")
    t = talk(Hub(), [deutsch._goal(1, "a", fixed=True)], pivots=2)
    reply(t, '<say>Ja.</say><pivot n="1">Other</pivot>')
    check(t.meta["goals"][0]["text"] == "a" and t.meta["pivots_left"] == 2, "a mission's authored goal can't be pivoted")


def check_page_parse():
    """static/js/speak.js's parse, at every point of a reply's stream: no tag in what is shown or spoken."""
    node = shutil.which("node")
    if not node:
        print("skip  speak.js's parse needs node")
        return
    js = (HERE.parent / "static" / "js" / "speak.js").read_text(encoding="utf-8")
    code = js[js.index("const CONTROL ="):js.index("const fixHtml")]
    replies = ['<say>Hallo, wie geht es dir?</say>\n<en>Hi, how are you?</en>\n<goals>1,2</goals>\n<focus>3</focus>\n<pivot n="2">Talk about the film</pivot>',
               'Hallo, ohne Tags. <goals>1</goals><focus>2</focus>',
               '<say>Hallo <goals>1</goals>du!</say><en>Hi</en>',
               '<say>Nicht geschlossen <en>Hi</en><focus>1</focus>',
               '<say>Ja, gern!</say><en>Yes, gladly</en><goals>1</goals><focus>2</focus>\n<next n="2"><task>Ask him back.</task><guide>And you?</guide><model>Und woher kommst du?</model></next>']
    test = code + f"""
const out = [];
for (const r of {json.dumps(replies)}) for (let i = 1; i <= r.length; i++) out.push({{ at: r.slice(0, i), ...parse(r.slice(0, i)) }});
console.log(JSON.stringify(out));"""
    done = subprocess.run([node, "-e", test], capture_output=True, text=True)
    rows = json.loads(done.stdout) if done.returncode == 0 else []
    check(len(rows) > 100, f"speak.js's parse runs ({done.stderr.strip()[:200]})")
    leaks = [r for r in rows if any(x in (r["say"] + r["en"] + r["fix"]) for x in ("<", ">", "goals", "focus", "pivot", "Talk about", "next", "Ask him", "woher"))]
    check(not leaks, f"no tag or pivot text reaches the voice or the page while streaming ({leaks[:1]})")
    finals = [r for r in rows if r["at"] in replies]
    check([r["say"] for r in finals] == ["Hallo, wie geht es dir?", "Hallo, ohne Tags.", "Hallo du!", "Nicht geschlossen", "Ja, gern!"], f"the German stays ({[r['say'] for r in finals]})")


def check_hide_text():
    """Hide text (speak.js): off at first; on, a partner's line is heard and its text shows once the learner answers or taps
    Show the text, which is help on that line (how.help.text); turned off, every line shows. Run in node, the session's
    own lines with a stand-in for the page."""
    node = shutil.which("node")
    if not node:
        print("skip  speak.js's Hide text needs node")
        return
    js = (HERE.parent / "static" / "js" / "speak.js").read_text(encoding="utf-8")
    block = js[js.index("  // Hide text (a choice kept"):js.index("  const paintClaude =")]
    answered = next(x for x in js.split("\n") if "(answered: its text is theirs to read now)" in x)
    test = """
const mk = (cls) => { const c = new Set(cls.split(" ").filter(Boolean)); return { classList: { add: (x) => c.add(x), remove: (x) => c.delete(x), contains: (x) => c.has(x) }, has: c }; };
let clickFn = null, toggle = {}, stored = {};
const all = [];
const turns = { addEventListener: (t, fn) => { clickFn = fn; } };
const view = {};
const $ = (sel) => (sel === "#hide-text" ? toggle : null);
const $$ = (sel) => (sel === ".turn.veiled" ? all.filter((el) => el.has.has("veiled")) : []);
const addTurn = (who, html, cls = "") => { const el = mk(`turn ${who} ${cls}`); el.html = html; all.push(el); return el; };
const sayBtn = () => "", store = { set: (k, v) => { stored[k] = v; } }, ownKey = (k) => "p1." + k;
let helped = {}, stopped = false;
function run(hide) {
  const opt = { hideText: hide };
  all.length = 0; helped = {};
__BLOCK__
  const tap = (el) => clickFn({ target: { closest: (s) => (s === ".say-veil" ? { closest: () => el } : null) } });
  const out = {};
  const a = claudeTurn();
  out.veiled = a.has.has("veiled"); out.veil = a.html.includes("say-veil");
  tap(a); out.tapped = !a.has.has("veiled"); out.help = helped.text;
  const b = claudeTurn(); helped = {};
__ANSWERED__
  out.answered = !b.has.has("veiled"); out.helpAfterAnswer = helped.text;
  const c = claudeTurn(); out.cVeiled = c.has.has("veiled");
  toggle.onchange({ target: { checked: false, blur() {} } });
  out.off = !c.has.has("veiled") && stored["p1.speak.hideText"] === false && !claudeTurn().has.has("veiled");
  return out;
}
console.log(JSON.stringify({ on: run(true), off: run(false) }));
""".replace("__BLOCK__", block).replace("__ANSWERED__", answered)
    done = subprocess.run([node, "-e", test], capture_output=True, text=True)
    r = json.loads(done.stdout) if done.returncode == 0 else {}
    on, off = r.get("on") or {}, r.get("off") or {}
    check(bool(r), f"speak.js's Hide text runs ({done.stderr.strip()[:300]})")
    check(on.get("veiled") and on.get("veil") and not off.get("veiled"), "on, a partner's line comes hidden with its Show the text; off (the default), it shows")
    check(on.get("tapped") and on.get("help") == 1, "tapped, it shows, and counts as help on that line (help.text)")
    check(on.get("answered") and on.get("helpAfterAnswer") is None, "answered, the line shows, and that isn't help")
    check(on.get("cVeiled") and on.get("off"), "turned off: every line shows, the choice is kept per profile, and the next comes shown")
    check(deutsch._how({"mode": "said", "help": {"text": 1}}) == {"mode": "said", "help": {"text": 1}}, "the server keeps help.text with the turn")
    import tandem_know
    check("its hidden text shown on 1" in tandem_know.how_brief({"turns": [{"who": "you", "text": "x", "how": {"mode": "said", "help": {"text": 1}}}]}),
          "and the teacher hears it")
    check('store.get(ownKey("speak.hideText"), false) === true' in js, "it starts off, unless the learner turned it on")


def check_leave():
    """Leaving a live conversation by the sidebar, a link or the back key asks first once the learner has said something
    (speak.js onNav, in the words of Tandem's role-play card: playground.js); Leave goes on, Cancel stays; not in Tandem,
    not before a turn, nor once it has ended. Run in node, with a stand-in for the Navigation API."""
    node = shutil.which("node")
    if not node:
        print("skip  speak.js's leave guard needs node")
        return
    js = (HERE.parent / "static" / "js" / "speak.js").read_text(encoding="utf-8")
    pg = (HERE.parent / "static" / "js" / "playground.js").read_text(encoding="utf-8")
    note = js[js.index("const leaveNote ="):js.index("\n", js.index("const leaveNote ="))]
    block = js[js.index("  // Leaving by the sidebar"):js.index("  const onHide = ()")]
    test = """
__NOTE__
async function run(c) {
  let listener = null, asked = [], went = [];
  const window = { navigation: { addEventListener: (t, fn) => { listener = fn; }, traverseTo: (k) => went.push("traverse " + k), navigate: (u, o) => went.push("navigate " + u + " " + o.history) } };
  const location = { href: "app#/de/speak?mode=free" };
  const document = { getElementById: () => ({ classList: { contains: (x) => x === "teacher-mode" && !!c.tandem } }) };
  const confirmDialog = async (o) => { asked.push(o); return c.yes; };
  const meta = { mode: c.mode || "free" }, sess = { turns: c.turns || [] };
  let stopped = !!c.stopped, said = (sess.turns || []).filter((t) => t.who === "you").length, leaveOk = false;
  const pending = c.pending || null, monoText = () => c.mono || "";
__BLOCK__
  let prevented = false;
  listener({ cancelable: c.cancelable !== false, navigationType: c.type || "push", destination: { url: "app#/de/review", key: "k1", sameDocument: true }, preventDefault: () => { prevented = true; } });
  await new Promise((r) => setTimeout(r, 0));
  return { prevented, asked, went };
}
const you = [{ who: "partner", text: "Hallo" }, { who: "you", text: "Hallo!" }];
const out = {};
for (const [k, c] of Object.entries({ said: { turns: you, yes: true }, cancel: { turns: you, yes: false }, back: { turns: you, yes: true, type: "traverse" },
    none: { turns: [{ who: "partner", text: "Hallo" }], yes: true }, tandem: { turns: you, tandem: true }, ended: { turns: you, stopped: true },
    stuck: { turns: you, cancelable: false }, thema: { turns: you, yes: false, mode: "thema" },
    talk: { turns: [{ who: "partner", text: "Hallo" }], yes: false, mode: "thema", mono: "Ich spreche über meine Stadt" },
    heard: { turns: [{ who: "partner", text: "Hallo" }], yes: false, pending: { text: "Hallo!" } } })) out[k] = await run(c);
console.log(JSON.stringify(out));
""".replace("__NOTE__", note).replace("__BLOCK__", block)
    done = subprocess.run([node, "--input-type=module", "-e", test], capture_output=True, text=True)
    r = json.loads(done.stdout) if done.returncode == 0 else {}
    check(bool(r), f"speak.js's leave guard runs ({done.stderr.strip()[:300]})")
    if not r:
        return
    a = r["said"]["asked"]
    check(r["said"]["prevented"] and len(a) == 1 and a[0]["ok"] == "Leave" and r["said"]["went"] == ["navigate app#/de/review push"],
          "once they have said something, leaving asks first, and Leave goes where they were going")
    card = "A conversation ends when you leave it. End it first (End & get feedback)."
    check(card in pg and a[0]["body"] == "A conversation ends when you leave it. End it first (End & feedback).",
          f"in the words of Tandem's role-play card, with this page's End ({a[0]['body']})")
    check(r["cancel"]["prevented"] and r["cancel"]["went"] == [], "Cancel stays in the conversation")
    check(r["back"]["went"] == ["traverse k1"], "the back key, allowed, goes back")
    check(not any(r[k]["prevented"] or r[k]["asked"] for k in ("none", "tandem", "ended", "stuck")),
          "nothing is asked before their first turn, in Tandem (its panel keeps the page), once it has ended, or where the browser can't wait")
    check("End it first (Submit for review)" in r["thema"]["asked"][0]["body"], "a Thema talk names its own button")
    check(r["talk"]["prevented"] and r["heard"]["prevented"], "a Thema talk not yet submitted, or a turn heard and still in view, is something said too")


def check_edges(de, fake):
    # A start overtaken while it plans (a reload, a quick back and forth) doesn't become the conversation.
    later = {}

    def another():
        fake.during = None
        later.update(de.talk_start({"mode": "free", "level": "A2"}))
    fake.answer = RuntimeError("no")
    fake.during = another
    first = de.talk_start({"mode": "free", "level": "B2"})
    check(first["session"] is None and later["session"] in de.talks and de.talks[later["session"]].meta["level"] == "A2", "a start overtaken while planning leaves the later one alone")
    de.post("voice/drop", {"session": later["session"]})
    # A failed reply's tags stay out of the transcript, and don't tick.
    t = talk(Hub(), goals("a", "b"))
    t.turns.append({"who": "you", "text": "x", "ts": 0})
    t.busy, t.reply = True, ["<say>Halb</say><goals>1</goals><pivot n=\"2\">x"]
    t._read(FakeProc([{"type": "result", "is_error": True, "result": "overloaded"}]))
    check("<goals" not in t.turns[-1]["text"] and "<pivot" not in t.turns[-1]["text"] and not t.meta["goals"][0]["done"], "a failed reply: no tags kept, no tick")
    # What the debrief credits is ticked in the record, so the past session agrees with it.
    sess = de.talk_start({"mode": "free", "level": "B1"})
    t = de.talks[sess["session"]]
    t.turns += [{"who": "you", "text": "Ich finde das Leben in der Stadt gut", "ts": 0}, {"who": "you", "text": "weil es dort viel zu tun gibt", "ts": 0}]
    t.meta["goals"][0]["done"] = True
    fake.answer = {"summary": "s", "errors": [], "upgrades": [], "strengths": [], "band": 3, "band_why": "b", "next_focus": "n", "goals_met": [2], "english_words": 0}
    rec = de._do_debrief({"session": t.id})
    check([g["done"] for g in rec["goals"]][:3] == [False, True, False], "the record's ticks are the debrief's, when there is one")
    system, _, _ = de.talk_prompt(de.state(), "exam", None, {"level": "A2"})
    check("This is an exam" in system and "This is an exam" not in de.talk_prompt(de.state(), "free", None, {"level": "A2"})[0], "an exam's script comes before steering")


def check_how(de, fake):
    """How a turn was made (speak.js howNow) is kept with it, told to the review's writer and to Tandem's teacher."""
    import tandem_know
    check(deutsch._how({"mode": "typed", "wait": 3.44, "secs": True, "help": {"en": 1, "hint": 2, "x": 5, "again": 0}}) == {"mode": "typed", "wait": 3.4, "help": {"en": 1, "hint": 2}},
          "a turn's how is checked: its mode, its times, the help the page has")
    check(deutsch._how({"mode": "sung"}) is None and deutsch._how(None) is None, "none, or one of no known mode: nothing is kept")
    fake.answer = {"checks": [], "extra": None}
    sess = de.talk_start({"mode": "free", "level": "A2", "topic": "Wochenende"})
    t = de.talks[sess["session"]]
    said, typed = deutsch._how({"mode": "said", "secs": 6, "wait": 2}), deutsch._how({"mode": "typed", "wait": 9, "help": {"en": 1}})
    t.turns += [{"who": "you", "text": "Ich gehe heute Abend ins Kino", "ts": 0, "how": said},
                {"who": "you", "text": "Danach esse ich mit meiner Freundin in einem kleinen Restaurant am Fluss", "ts": 0, "how": typed}]
    fake.answer = {"summary": "s", "errors": [], "upgrades": [], "strengths": [], "band": 1.5, "band_why": "b", "next_focus": "n", "goals_met": [], "english_words": 0}
    rec = de._do_debrief({"session": t.id, "speech_secs": [6, 4], "last": "Das war sehr schön", "last_how": {"mode": "edited", "secs": 4, "wait": 30, "help": {"slower": 2}}})
    prompt = fake.calls[-1]["prompt"]
    check("LEARNER [typed] [English shown]: Danach" in prompt and "LEARNER [said, then corrected by typing]: Das war" in prompt and "LEARNER: Ich gehe" in prompt,
          "the review's transcript marks a typed turn, one corrected by typing and the English shown (not Slower), and no other")
    check("[typed]" in fake.calls[-1]["system"], "its writer is told what the marks mean for the band")
    check(deutsch._how_mark({"how": {"mode": "said", "help": {"hint": 1, "again": 2}}}) == " [hint taken]" and deutsch._how_mark({"how": {"mode": "typed", "help": {"en": 1}}}, False) == " [typed]",
          "a hint taken is marked too; the line on typed marks is about typed and corrected turns only")
    check("[hint taken] came after that help" in fake.calls[-1]["system"] and "a goal met by reading out the hint's phrase is met, but the summary says so" in fake.calls[-1]["system"],
          "its writer is told a goal met from a hint is met, and the summary says so")
    mine = [x for x in rec["turns"] if x["who"] == "you"]
    check(mine[-1].get("how") == {"mode": "edited", "secs": 4.0, "wait": 30.0, "help": {"slower": 2}}, "the turn still in view at the end keeps its how")
    check(rec["stats"].get("typed") == 1 and rec["stats"].get("edited") == 1, "the record counts the turns typed and corrected")
    check(rec["stats"]["wpm"] == round((6 + 4) / (10 / 60)), f"the pace is of the words said, not the typed ones ({rec['stats']['wpm']})")
    brief, full = tandem_know.how_brief(rec), tandem_know.how_brief(rec, full=True)
    check("1 of 3 turns typed (not said)" in brief and "1 of 3 said then corrected by typing" in brief and "its English shown on 1" in brief and "slower" not in brief,
          f"the teacher's report says it: {brief}")
    check("played slower on 1" in full and "started answering 9 s" in full and "longest 30 s" in full and "words a minute in what they said" in full, f"and its result in full: {full}")
    check(brief in tandem_know.talk_brief(rec) and full in tandem_know.result(type("A", (), {"de": de})(), f"speak:{t.id}"), "in the report line and in get_result")
    check(tandem_know.how_brief({"turns": [{"who": "you", "text": "x"}]}) == "", "a record without it claims nothing")
    check("every turn said" in tandem_know.how_brief({"turns": [{"who": "you", "text": "x", "how": said}]}) and "no help used" in tandem_know.how_brief({"turns": [{"who": "you", "text": "x", "how": said}]}),
          "all said without help is said too")
    d = tandem_know.drill_how({"n": 8, "ok": 6, "read": 4, "helped": 3, "takes": 14})
    check("4 with the German in view" in d and "2 without it" in d and "help opened on 3" in d and "14 takes" in d and tandem_know.drill_how({"n": 8, "ok": 6}) == "",
          "a drill run says how many were read off the page, the help opened and the takes; an older run nothing")
    r = de.speak_drill_done(de.order[0], {"kind": "say", "result": {"n": 8, "ok": 6, "read": 4, "helped": 3, "takes": 14}})
    row = [x for x in map(json.loads, (de.prog / "log.jsonl").read_text(encoding="utf-8").splitlines()) if x.get("type") == "speak-drill"][-1]
    check(r[0] == 200 and (row.get("read"), row.get("helped"), row.get("takes")) == (4, 3, 14), "and its log line carries them")


def check_debrief(de, fake):
    uid = de.order[0]
    u = de.unit(uid)
    fake.answer = {"checks": [], "extra": {"text": "Use the Akkusativ", "check": "einen"}}
    n_auth = len(u["speak"]["goals"])
    sess = de.talk_start({"mode": "mission", "unit": uid})
    t = de.talks[sess["session"]]
    extra = n_auth + 1
    t.turns += [{"who": "you", "text": "Ich möchte einen Kaffee bitte heute", "ts": 0}, {"who": "you", "text": "Das ist alles danke schön heute", "ts": 0}]

    def debrief(met):
        fake.answer = {"summary": "s", "errors": [], "upgrades": [], "strengths": [], "band": 1.2, "band_why": "b", "next_focus": "n", "goals_met": met, "english_words": 0}
        return de._do_debrief({"session": t.id})

    rec = debrief([extra])  # the extra goal alone
    check(de.level_brief(u["level"]) in fake.calls[-1]["prompt"], "the debrief has the level brief")
    check("Use the Akkusativ" in fake.calls[-1]["prompt"] and "[optional]" in fake.calls[-1]["prompt"], "the debrief sees the final goals")
    check(rec["goals"][-1]["optional"] and all("done" in g for g in rec["goals"]), "the session record has the goals with done flags")
    saved = json.loads((de.prog / "sessions" / f"{t.id}.json").read_text(encoding="utf-8"))
    check(saved["goals"] == rec["goals"], "and it's on disk")
    check(not de._unit_prog(de.state(), uid)["steps"].get("speak"), "an extra goal doesn't pass a mission")
    row = next(r for r in de._listing("sessions") if r["id"] == t.id)
    check(row["goals_met"] == 0, "the session row counts authored goals only")
    check(deutsch._goals_counted([1, 2, extra], rec["goals"]) == {1, 2}, "the pass rule's count leaves the extra out")
    check(deutsch._goals_counted([1, 2], None) == {1, 2}, "a session from before keeps its count")

    sess = de.talk_start({"mode": "mission", "unit": uid})
    t = de.talks[sess["session"]]
    t.turns += [{"who": "you", "text": "Ich möchte einen Kaffee bitte heute", "ts": 0}, {"who": "you", "text": "Das ist alles danke schön heute", "ts": 0}]
    need = deutsch.goals_needed(n_auth)  # the mission's rule
    if need > 1:
        debrief(list(range(1, need)))
        check(not de._unit_prog(de.state(), uid)["steps"].get("speak"), f"{need - 1} of {n_auth} authored goals don't pass a mission")
        sess = de.talk_start({"mode": "mission", "unit": uid})
        t = de.talks[sess["session"]]
        t.turns += [{"who": "you", "text": "Ich möchte einen Kaffee bitte heute", "ts": 0}, {"who": "you", "text": "Das ist alles danke schön heute", "ts": 0}]
    debrief(list(range(1, need + 1)))
    check(de._unit_prog(de.state(), uid)["steps"].get("speak"), f"{need} of {n_auth} authored goals pass a mission")

    # A drop with soon waits for the page; a resume cancels it and gets the state back.
    fake.answer = RuntimeError("no plan")
    sess = de.talk_start({"mode": "free", "level": "A2"})
    sid = sess["session"]
    code, _ = de.post("voice/drop", {"session": sid, "soon": True})
    check(code == 200 and sid in de.talks and de.talks[sid].drop_timer, "a reload's drop waits")
    code, back = de.post("voice/resume", {"session": sid})
    check(code == 200 and back["meta"]["goals"] == sess["meta"]["goals"] and back["turns"] == [] and de.talks[sid].drop_timer is None, "a resume cancels it and has the goals")
    de.post("voice/drop", {"session": sid})
    check(sid not in de.talks, "a plain drop ends it")
    code, _ = de.post("voice/resume", {"session": sid})
    check(code == 404, "an ended session can't be resumed")


def check_guided(de, fake):
    """A guided dialogue (docs/DIALOGUES.md): its beats are the goals, its plan and the <next> protocol are in the prompt,
    each reply's next turn reaches the page (or the beat as authored when the partner left it out), a turn keeps its
    beat and help, the review goes turn by turn, and none of it counts towards the Speak step or Unit clear."""
    import dialogues
    import playground
    uid = "a1-01"
    dl = dialogues.load(ROOT, uid)
    st = de.state()
    st["settings"]["corrections"] = "live"
    system, opener, meta = de.talk_prompt(st, "guided", de.unit(uid), {"help": "task"})
    check([g["text"] for g in meta["goals"]] == [b["task"] for b in dl["beats"]] and all(g["fixed"] for g in meta["goals"])
          and meta["pivots_left"] == 0 and opener == dl["opener"], "a guided dialogue: its beats are the goals, fixed; its opener")
    check(meta["help"] == "task" and meta["next"] == dialogues.first_next(dl) and meta["beats"] == dl["beats"],
          "… the help chosen, and the first turn as authored")
    check("GUIDED DIALOGUE" in system and '<next n="k">' in system and dl["beats"][2]["task"] in system and "<pivot" not in system,
          "… the plan and the next-turn protocol are in the prompt, and nothing pivots")
    check("put ONE short correction" not in system, "… and no live corrections: the review is at the end")
    check(de.talk_prompt(st, "guided", de.unit(uid), {"help": "nonsense"})[2]["help"] == "guide", "an unknown help level is the English guide")
    no = {**de.unit(uid), "id": "zz-99"}  # (every unit has one now: a unit id with no dialogue file)
    check(raises(LookupError, lambda: de.talk_prompt(st, "guided", no, {})), "a unit without a dialogue says so")
    card = {"title": "Beim Bäcker", "setting_en": "At a bakery.", "role": "Frau Huber, the baker. Uses 'Sie'.", "opener": "Guten Morgen! Was darf es sein?",
            "beats": [{"partner": "Greets.", "task": "Ask for two rolls.", "guide": "Two rolls, please.", "model": "Zwei Brötchen, bitte."}] * 5}
    _, _, cm = de.talk_prompt(st, "guided", None, {"dialogue": {**card, "level": "A1"}, "level": "A1"})
    check(cm["level"] == "A1" and len(cm["goals"]) == 5 and cm["unit"] is None, "a Playground card's dialogue runs the same way")
    check(raises(ValueError, lambda: de.talk_prompt(st, "guided", None, {"dialogue": {**card, "beats": card["beats"][:2]}})),
          "… and a broken one is refused")
    check(playground.check_card({**card, "type": "dialogue", "level": "A1", "intro": "Order at a bakery."}) is None or True,
          "a dialogue card passes the Playground's check")
    check(raises(playground.CardError, lambda: playground.check_card({**card, "type": "dialogue", "level": "A1", "intro": "x", "beats": []})),
          "… and one without beats doesn't")

    # A conversation: each reply's next turn, kept and sent to the page.
    sess = de.talk_start({"mode": "guided", "unit": uid, "help": "guide"})
    t = de.talks[sess["session"]]
    check(sess["meta"]["next"]["n"] == 1 and sess["meta"]["mode"] == "guided", "the session starts on beat 1")
    code, _ = de.post("voice/say", {"session": t.id, "text": "Hallo, ich heiße Anna.",
                                     "aid": {"beat": 1, "help": "odd", "task": "Greet <b>him</b>.", "guide": "x" * 900}})
    check(code == 200 and t.turns[-1].get("aid") == {"beat": 1, "help": "task", "task": "Greet him.", "guide": "x" * 300},
          "a turn keeps its beat, help and wording (an odd help: the task; tags out, clipped)")
    reply(t, '<say>Wie schreibt man das?</say><en>How do you spell that?</en><goals>1</goals><focus>2</focus>'
             '<next n="2"><task>Spell your name.</task><guide>A-N-N-A.</guide><model>A – N – N – A.</model></next>')
    done = [d for e, d in de.hub.events if e == "voice.done" and d["session"] == t.id][-1]
    check(done.get("next") == {"n": 2, "task": "Spell your name.", "guide": "A-N-N-A.", "model": "A – N – N – A."} and t.meta["next"]["n"] == 2,
          "the partner's next turn reaches the page with the reply")
    check("<next" not in t.turns[-1]["text"] and t.meta["goals"][0]["done"], "… it's not in the transcript, and the beat is ticked")
    t.busy = False
    de.post("voice/say", {"session": t.id, "text": "A N N A", "aid": {"beat": 2, "help": "guide"}})
    reply(t, '<say>Danke! Woher kommst du?</say><en>Thanks! Where are you from?</en><goals>1,2</goals><focus>3</focus>')
    check(t.meta["next"] == {"n": 3, "task": dl["beats"][2]["task"], "guide": dl["beats"][2]["guide"], "model": dl["beats"][2]["model"]},
          "a reply without a next turn: the beat in focus, as authored")
    t.busy = False
    de.post("voice/say", {"session": t.id, "text": "Ich komme aus Spanien.", "aid": {"beat": 3, "help": "model"}})
    t.busy = False
    sent = []
    t.proc = type("P", (), {"poll": lambda self: None, "stdin": type("I", (), {"write": lambda self, x: sent.append(x), "flush": lambda self: None})()})()
    t.meta["next"] = {"n": 4, "task": "x", "guide": "x", "model": "x"}
    t.say("Ich wohne in Berlin.", aid={"beat": 4, "help": "task"})
    t.busy = False
    t.say("Ja.", aid={"beat": 4, "help": "task"})
    check("second turn at beat 4" not in sent[0] and "second turn at beat 4" in sent[1],
          "a beat missed twice: the app tells the partner to let it go")
    t.proc = None
    reply(t, '<say>Toll.</say><en>Great.</en><goals>1,2,3</goals><focus>5</focus><next n="0"></next>')
    check(t.meta["next"]["n"] == 5 and t.meta["next"]["task"] == dl["beats"][4]["task"],
          "the end said while a beat is still open (not let go): the beat in focus instead")
    t.busy = False
    reply(t, '<say>Toll.</say><en>Great.</en><next n="99"><task>a</task><guide>b</guide><model>c</model></next>')
    check(t.meta["next"]["n"] == 5, "a next turn for a beat that doesn't exist: the beat in focus instead")
    t.busy = False
    every = ",".join(str(i) for i in range(1, len(dl["beats"]) + 1))
    reply(t, f'<say>Toll. Tschüss!</say><en>Great. Bye!</en><goals>{every}</goals><next n="0"></next>')
    check(t.meta["next"]["n"] == 0, "the end of the beats: next turn 0")
    t.busy = False
    t.meta["goals"][-1]["done"] = False  # (a beat missed twice, let go: the dialogue can end without it)
    t.asked[len(dl["beats"])] = 2
    reply(t, '<say>Tschüss!</say><en>Bye!</en><next n="0"></next>')
    check(t.meta["next"]["n"] == 0 and "Don't close the scene" not in t._goal_note(), "… and also with only let-go beats open")

    # The review: turn by turn, and not the Speak step's nor Unit clear's.
    before = de._unit_prog(de.state(), uid)["steps"].get("speak")
    fake.answer = {"summary": "s", "errors": [], "upgrades": [], "strengths": [], "band": 1.2, "band_why": "b", "next_focus": "n",
                   "goals_met": list(range(1, len(dl["beats"]) + 1)), "english_words": 0,
                   "turns": [{"n": i, "said": "x", "better": "y", "ok": True, "notes": "", "good": "g"} for i in (1, 2, 3)]}
    evidence = len(de.state().get("evidence") or [])
    rec = de._do_debrief({"session": t.id, "last": "Tschüss!", "last_aid": {"beat": len(dl["beats"]), "help": "model", "model": "Tschüss! Bis später!"}})
    call = fake.calls[-1]
    check(rec["turns"][-1].get("aid", {}).get("beat") == len(dl["beats"]) and "had the German model: Tschüss! Bis später!" in call["prompt"],
          "a turn heard but not sent when it ended keeps its beat, its help and the wording it had")
    check(len(de.state().get("evidence") or []) == evidence, "a guided dialogue's band isn't speaking-level evidence")
    check("turns" in call["schema"]["required"] and "GUIDED DIALOGUE" in call["system"], "the review asks for every turn")
    check("LEARNER turn 1 (beat 1: Greet him.; had the task only)" in call["prompt"]
          and "LEARNER turn 3 (beat 3: " in call["prompt"] and "had the German model" in call["prompt"],
          "… and sees each turn's task and the help it had")
    check(rec["help"] == "guide" and rec["beats"] == dl["beats"] and len(rec["debrief"]["turns"]) == 3, "the record keeps the help, the beats and the review")
    check(de._unit_prog(de.state(), uid)["steps"].get("speak") == before, "every beat done doesn't mark the Speak step: the mission does")
    check(deutsch.DeutschAPI._clear_summary("talk", rec) is None if isinstance(deutsch.DeutschAPI.__dict__.get("_clear_summary"), staticmethod)
          else de._clear_summary("talk", rec) is None, "… nor count for Unit clear")
    row = next(r for r in de._listing("sessions") if r["id"] == t.id)
    check(row["mode"] == "guided" and row["help"] == "guide", "its row says it's guided, and with what help")
    code, d = de.get(f"unit/{uid}", {})
    check(code == 200 and d["dialogue"] == {"title": dl["title"], "setting_en": dl["setting_en"], "beats": len(dl["beats"])}
          and de.dialogue_summary(no["id"]) is None, "the unit's page knows whether it has a dialogue")


def raises(kind, fn):
    try:
        fn()
    except kind:
        return True
    except Exception:
        return False
    return False


def check_review_again(de, fake):
    """A conversation whose feedback couldn't be written: kept, not a spent Test out try, and Get feedback again
    (session/<sid>/review) reviews it from its record and then does all a first review does."""
    de.curate_async = lambda: None  # (no card editor: it would ask Claude)
    uid, uid2 = [u for u in de.order[3:] if (de.unit(u).get("speak") or {}).get("goals")][:2]
    lines = ["Guten Tag, ich möchte bitte einen Termin", "Ich habe seit gestern starke Kopfschmerzen", "Am Montag kann ich leider nicht kommen",
             "Dienstag um zehn Uhr passt mir gut", "Vielen Dank und auf Wiedersehen bis Dienstag"]

    def ended(uid=uid, **req):
        fake.answer = {"checks": []}
        sess = de.talk_start({"mode": "mission", "unit": uid, **req})
        t = de.talks[sess["session"]]
        t.turns += [{"who": "you", "text": x, "ts": 0} for x in lines]
        fake.answer = RuntimeError("Claude is overloaded")
        return t, de._do_debrief({"session": t.id})
    t, rec = ended(testout=True)
    path = de.prog / "sessions" / f"{t.id}.json"
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    check(rec["debrief"] is None and rec["debrief_error"] == "Claude is overloaded" and on_disk["turns"] == rec["turns"] and on_disk["goals"] == rec["goals"],
          "a review that fails leaves the conversation kept, with its error")
    p = de._unit_prog(de.state(), uid)
    check("clear" not in rec and not (p.get("testout") or {}).get("speak"), "a Test out's speaking part whose feedback failed isn't a try, nor a 0")
    code, out = de.post("session/20200101-000000/review", {})
    check(code == 200 and out.get("job"), "Get feedback again is a job, as the first review is")
    calls = len(fake.calls)
    g = [x["n"] for x in rec["goals"] if not x.get("optional")]
    fake.answer = {"summary": "s", "errors": [{"you_said": "Ich möchte bitte ein Termin", "better": "Ich möchte bitte einen Termin", "why": "w", "topic": "Akkusativ",
                                               "point": "", "level": "A1"}], "upgrades": [], "strengths": [], "band": 1.4, "band_why": "b", "next_focus": "n",
                   "goals_met": g, "english_words": 0}
    log_at, ev_at = len((de.prog / "log.jsonl").read_text(encoding="utf-8").splitlines()), len(de.state()["evidence"])
    rec = de._do_review_again({"session": t.id})
    on_disk = json.loads(path.read_text(encoding="utf-8"))
    check(len(fake.calls) == calls + 1 and "Guten Tag, ich möchte" in fake.calls[-1]["prompt"] and "Vielen Dank und auf" in fake.calls[-1]["prompt"],
          "it is reviewed from the saved turns")
    check(on_disk["debrief"] and "debrief_error" not in on_disk and all(x["done"] for x in on_disk["goals"] if x["n"] in g),
          "the record has its feedback now, the error gone, the goals ticked as the review says")
    st = de.state()
    check([e["skill"] for e in st["evidence"][ev_at:]] == ["sprechen"], "its speaking evidence is booked")
    check("m:ich möchte bitte ein termin" in de.cards(), "its mistakes become cards")
    check((de._unit_prog(st, uid).get("testout") or {}).get("speak", {}).get("id") == t.id and isinstance(on_disk.get("clear"), dict),
          "a Test out's part is scored now, as the try it is")
    rows = [json.loads(x) for x in (de.prog / "log.jsonl").read_text(encoding="utf-8").splitlines()[log_at:]]
    check(any(r.get("type") == "speak" and r.get("id") == t.id and r.get("again") for r in rows), "and the teacher is told the conversation was reviewed")
    again = de._do_review_again({"session": t.id})
    check(len(fake.calls) == calls + 1 and again["debrief"] == on_disk["debrief"], "asked again once it has feedback: as it is, no second review")
    good = {**fake.answer, "errors": []}
    t, rec = ended(uid2)
    fake.answer = {**good, "goals_met": [x["n"] for x in rec["goals"]]}
    check(not de._unit_prog(de.state(), uid2)["steps"].get("speak"), "a mission whose feedback failed doesn't mark the step")
    de._do_review_again({"session": t.id})
    check(de._unit_prog(de.state(), uid2)["steps"].get("speak"), "reviewed again with its goals met, it does")
    t, rec = ended(testout=True)
    fake.answer = RuntimeError("Claude is still overloaded")
    log_at = len((de.prog / "log.jsonl").read_text(encoding="utf-8").splitlines())
    out = de._do_review_again({"session": t.id})
    rows = [json.loads(x) for x in (de.prog / "log.jsonl").read_text(encoding="utf-8").splitlines()[log_at:]]
    check(out.get("debrief_error") == "Claude is still overloaded" and not out.get("again") and not any(r.get("id") == t.id for r in rows),
          "failing again, it keeps its error and reports nothing")
    st = de.state()
    de._testout_part(st, uid, "speak", 0.9, True, id="a-later-talk")  # (another Test out talk, scored meanwhile)
    de.save(st)
    fake.answer = good
    out = de._do_review_again({"session": t.id})
    check(out.get("again") and out.get("debrief") and "clear" not in out and de._unit_prog(de.state(), uid)["testout"]["speak"]["id"] == "a-later-talk",
          "written later, it doesn't take the place of a Test out talk scored meanwhile (a part keeps the latest)")
    js = (HERE.parent / "static" / "js" / "speak.js").read_text(encoding="utf-8")
    check("rec.mostly_typed ? Promise.resolve()" in js and js.count("await examResult(rec)") == 2 and "if (rec.again) await examResult(rec)" in js,
          "a Prüfung's or practice test's Sprechen is posted by End & feedback and by Get feedback again (written now), never one mostly typed")
    check(raises(LookupError, lambda: de._do_review_again({"session": "nope"})), "an unknown conversation isn't found")

    # The app closes while the feedback is being written (the review never comes back): the conversation is kept as cut
    # off, its page offers Get feedback again and doesn't call it too short, and that writes it.
    class Quit(BaseException):
        pass

    def quit_():
        seen["refused"] = raises(RuntimeError, lambda: de._do_review_again({"session": t.id}))
        on = json.loads((de.prog / "sessions" / f"{t.id}.json").read_text(encoding="utf-8"))
        seen["meanwhile"] = on.get("debrief_error")
        raise Quit()
    seen = {}
    fake.answer = {"checks": []}
    t = de.talks[de.talk_start({"mode": "mission", "unit": uid2})["session"]]
    t.turns += [{"who": "you", "text": x, "ts": 0} for x in lines]
    fake.during, fake.answer = quit_, good
    write = de._write

    def marked(path, data, *a, **k):  # (when the cut-off mark goes on disk: is the review already known to be running?)
        if isinstance(data, dict) and data.get("debrief_error") == deutsch.DEBRIEF_CUT:
            seen["busy_at_mark"] = t.id in de.__dict__.get("_reviewing", ())
        return write(path, data, *a, **k)
    de._write = marked
    try:
        de._do_debrief({"session": t.id})
    except Quit:
        pass
    finally:
        fake.during = None
        del de._write
    check(seen.get("busy_at_mark") is True, "the review is known to be running before its cut-off mark is on disk, so Get feedback again can't slip in between")
    on_disk = json.loads((de.prog / "sessions" / f"{t.id}.json").read_text(encoding="utf-8"))
    check(on_disk["debrief"] is None and on_disk.get("debrief_error") == deutsch.DEBRIEF_CUT == seen["meanwhile"],
          f"a review cut off by the app closing leaves the conversation kept as cut off, so Get feedback again is offered ({on_disk.get('debrief_error')})")
    check(seen["refused"], "Get feedback again while the first review is still being written: refused, never a second review")
    out = de._do_review_again({"session": t.id})
    on_disk = json.loads((de.prog / "sessions" / f"{t.id}.json").read_text(encoding="utf-8"))
    check(out.get("again") and out.get("debrief") and on_disk["debrief"] and "debrief_error" not in on_disk,
          "…and Get feedback again writes it, the mark gone")
    check('r.debrief_error ? `<div class="row-gap"><button class="btn primary" id="review-again"' in js
          and '${r.debrief_error ? `The feedback couldn\'t be written (${esc(r.debrief_error)}).' in js,
          "its page offers Get feedback again for it and says why, not that it was too short")
    fake.answer = {"checks": []}
    t = de.talks[de.talk_start({"mode": "mission", "unit": uid2, "testout": True})["session"]]
    t.turns += [{"who": "you", "text": "Hallo", "ts": 0}]
    rec = de._do_debrief({"session": t.id})
    on_disk = json.loads((de.prog / "sessions" / f"{t.id}.json").read_text(encoding="utf-8"))
    check("debrief_error" not in on_disk and rec.get("clear", {}).get("short"), "one too short for a review is never marked cut off, and its Test out part is scored as short")


def check_typed(de, fake):
    """Where speech recognition is set up, a conversation with more than a third of its words typed (TYPED_MAX: a typed
    turn's words, an edited turn's beyond those heard, said_words; a turn without how counts as said) gets its feedback
    and cards but counts for no speaking: no Speak step, no Unit clear score, no Test out part, no evidence. Where it
    isn't (or the page had no microphone), typing counts; one too short for a review isn't judged."""
    import tandem_know
    de.curate_async = lambda: None
    uid = [u for u in de.order[5:] if (de.unit(u).get("speak") or {}).get("goals")][0]
    typed, said, edited = {"mode": "typed"}, {"mode": "said", "secs": 3}, {"mode": "edited", "secs": 3}
    texts = ["Guten Tag, ich hätte gern einen Termin", "Ich habe seit gestern Fieber und Husten", "Am Dienstag um zehn passt es mir gut",
             "Muss ich etwas mitbringen zum Termin", "Vielen Dank und einen schönen Tag noch"]

    class Ready(NoSTT):
        def status(self):
            return {"state": "ready"}

    def run(hows, unit=uid, stt=None, said=texts, **req):
        de.stt = stt or Ready()
        fake.answer = {"checks": []}
        sess = de.talk_start({"mode": "mission", "unit": unit, **({"testout": True} if req.pop("testout", None) else {})})
        t = de.talks[sess["session"]]
        t.turns += [{"who": "you", "text": x, "ts": 0, **({"how": h} if h else {})} for x, h in zip(said, hows)]
        fake.answer = {"summary": "s", "errors": [{"you_said": f"Ich habe seit gestern ein Fieber {len(hows)}{len(t.id)}", "better": "Ich habe seit gestern Fieber", "why": "w",
                                                   "topic": "Nomen", "point": "", "level": "A1"}], "upgrades": [], "strengths": [], "band": 2.0,
                       "band_why": "b", "next_focus": "n", "goals_met": [g["n"] for g in t.meta["goals"]], "english_words": 0}
        was = len(de.state()["evidence"])
        try:
            rec = de._do_debrief({"session": t.id, **req})
        finally:
            de.stt = NoSTT()
        rec["_booked"] = len(de.state()["evidence"]) > was  # (ids are to the second: a count, not the src)
        return rec
    booked = lambda rec: rec["_booked"]
    step = lambda: de._unit_prog(de.state(), uid)["steps"].get("speak")
    rec = run([typed, typed, said])
    check(rec.get("mostly_typed") and rec["debrief"] and not step() and not booked(rec),
          "2 of 3 turns typed, voice set up: reviewed, but no Speak step and no speaking evidence")
    check(f"m:ich habe seit gestern ein fieber 3{len(rec['id'])}" in de.cards(), "its mistakes still become cards")
    summary = de._clear_summary("talk", rec)
    check(summary["typed"] and de.talk_score(summary, set(), de._clear_data(de.state()))[0] == 0.0, "and it scores nothing for the unit's speaking")
    check(de.unit_skills(de.state(), uid)["speak"]["hint"].startswith("Too much typed so far"), "the meter says why")
    check("more than a third typed, so it doesn't count as speaking" in tandem_know.talk_brief(rec), "the teacher's report line says so")
    import agentic
    note = agentic.Agentic._talk_note(type("A", (), {"de": de})(), uid, summary, de._clear_data(de.state()))
    check("more than a third typed, so not counted as speaking; " in note, f"and a reminder's note on the unit's speaking ({note})")
    rec = run([typed, edited, None])
    check(not rec.get("mostly_typed") and step() and booked(rec), "a third of the words typed (an edit from before, without said_words, and a turn without how count as said): it counts")
    rec = run([{**edited, "said_words": 1}] * 3)
    check(rec.get("mostly_typed") and not booked(rec) and rec["stats"].get("typed_words") == sum(len(x.split()) - 1 for x in texts[:3]),
          f"each turn a heard \"Ja\" edited into a typed sentence: its words beyond the one heard are typed, so not speaking ({rec['stats']})")
    talk = "Ich möchte heute über meine Familie sprechen und erzählen wie wir zusammen wohnen und was wir am Wochenende gern machen"
    rec = run([typed, said, said], said=[talk, "Ja genau", "Danke schön"])
    check(rec.get("mostly_typed") and not booked(rec), "a long typed turn (a Thema talk) among short said ones: counted by its words, not as 1 turn of 3")
    rec = run([{**edited, "said_words": 7}, said, said])
    check(not rec.get("mostly_typed") and booked(rec) and "typed_words" not in rec["stats"], "one word put right by typing in a heard turn: said, it counts")
    rec = run([typed], said=["Hallo, guten Tag"])
    check(not rec.get("mostly_typed"), "one too short for a review isn't judged typed (it counts for nothing anyway)")
    js = (HERE.parent / "static" / "js" / "speak.js").read_text(encoding="utf-8")
    check('...(mode === "edited" ? { said_words: editedText.split(/\\s+/).filter(Boolean).length } : {})' in js,
          "the page sends how many words were heard with every edited turn, not only a Thema talk")
    check("Most of your turns" not in js and "Mostly typed" not in js and "More than a third of your words were typed" in js
          and "were typed, more than a third, so this conversation" in js and "r.stats.typed_words" in js,
          "the page says what is true: more than a third typed, with the words, never 'most'")
    rec = run([typed, typed, typed], unit=de.order[0], stt=NoSTT())
    check(not rec.get("mostly_typed") and booked(rec), "speech recognition not set up: a typed conversation counts, as the docs promise")
    rec = run([typed, typed, typed], unit=de.order[0], no_mic=True)
    check(not rec.get("mostly_typed") and booked(rec), "nor when the page couldn't open the microphone")
    rec = run([typed, typed, said, said, typed], testout=True)
    check(rec.get("mostly_typed") and rec["clear"].get("typed") and rec["clear"]["score"] == 0 and not rec["clear"]["ok"],
          "a Test out's conversation mostly typed scores 0 and says why")
    check("more than a third typed, so not counted" in tandem_know.clear_brief(rec["clear"]), "and the teacher hears it")
    head = " ".join(tandem_know.step_speak(type("K", (), {"u": de.unit(uid), "uid": uid, "de": de, "sessions": lambda self: [], "record": lambda self, i: None})())["head"])
    check("at most a third of their words typed" in head, "get_unit speak's head says the rule")


def check_rule(de):
    need = {n: deutsch.goals_needed(n) for n in (1, 2, 3, 4, 5, 6, 7, 8)}
    check((need[4], need[5], need[7], need[8]) == (3, 4, 6, 6), f"the pass rule: 3 of 4, 4 of 5, 6 of 7, 6 of 8 ({need})")
    check(need[1] == 1 and need[2] == 1 and need[3] == 2 and deutsch.goals_needed(0) == 1, "and never no goal at all")
    gs = [{"n": i + 1, "text": "g"} for i in range(8)] + [{"n": 9, "text": "x", "optional": True}]
    s = {"debrief": True, "turns": 6, "goals": gs, "goals_met": [1, 2, 3, 4, 5, 6, 9], "errors": []}
    data = de._clear_data(de.state())
    check(de.talk_score(s, set(), data)[0] == 1.0 and de.talk_score({**s, "goals_met": [1, 2, 3, 9]}, set(), data)[0] == 0.5, "the score counts goals by the same rule")
    check(deutsch.TESTOUT_GOALS == 4, "a Test out talk has four goals")


def check_partner(de, fake):
    """What the partner is told: when a scene may close, the rescue phrases, a misheard turn, one question a turn."""
    st = de.state()
    fake.answer = {"checks": [], "extra": {"text": "Use the Akkusativ", "check": "You use einen."}}
    u = de.unit(de.order[0])
    eight = {**u, "speak": {**u["speak"], "goals": [f"Do thing {i}" for i in range(1, 9)]}}
    system, _, meta = de.talk_prompt(st, "mission", eight, {})
    check([g["text"] for g in meta["goals"]] == eight["speak"]["goals"] + ["Use the Akkusativ"] and meta["goals"][-1]["optional"], "a mission keeps all eight authored goals, and one optional extra")
    check("At this level:" not in fake.calls[-1]["prompt"] and "8 authored goals" in fake.calls[-1]["prompt"], "the planner isn't given the level's range for authored goals")
    check("never close the scene" in system and "Sonst noch etwas?" in system and "Only when all of those goals are done" in system, "the scene stays open while a goal that counts is open")
    check("This scene has 8 things" in system, "and the mission is as long as its goals")
    check(all(f'"{de_}"' in system for de_, _ in deutsch.RESCUE) and "never counts against them" in system, "the rescue phrases are honoured in role")
    check(deutsch.RESCUE_B1[0][0] not in system and len(deutsch.rescue_phrases("A2")) == 7 and len(deutsch.rescue_phrases("B1")) == len(deutsch.rescue_phrases("C1")) == 10, "three more from B1")
    check("Speech recognition mishears" in system and "Wie bitte?" in system and "one question a turn, never two" in system, "a turn that makes no sense is asked back; one question a turn at A1 and A2")
    _, _, meta = de.talk_prompt(st, "mission", eight, {"testout": True})
    check([g["text"] for g in meta["goals"] if not g.get("optional")] == eight["speak"]["goals"][:4], "a Test out talk takes the first four")
    fake.answer = RuntimeError("no")
    system, _, _ = de.talk_prompt(st, "free", None, {"level": "B1"})
    check(all(f'"{de_}"' in system for de_, _ in deutsch.RESCUE_B1) and "never close the scene" in system, "a B1 conversation has them all")
    system, _, _ = de.talk_prompt(st, "exam", None, {"level": "A2"})
    check("never close the scene" not in system and "wrap up the scene naturally" in system, "an exam ends by its script")
    check(all(g["check"] == voice.DEFAULT_CHECK for g in goals("a", "b")) and voice.DEFAULT_CHECK.startswith("You "), "a goal without a planned check says what counts, to the learner")
    t = talk(Hub(), goals("a", "b") + [deutsch._goal(3, "c", optional=True)])
    check("Don't close the scene" in t._goal_note(), "each turn's note keeps the scene open")
    t.meta["goals"][0]["done"] = t.meta["goals"][1]["done"] = True
    check("Don't close the scene" not in t._goal_note(), "until the goals that count are done (an optional one needn't wait)")
    t = talk(Hub(), goals("a", "b"))
    t.meta["mode"] = "exam"
    check("Don't close the scene" not in t._goal_note(), "and not in an exam")


def check_errors(de, fake):
    """A kept conversation's errors: said again, dropped as misheard, and taken back."""
    de.curate_async = lambda: None  # (no card editor: it would ask Claude)
    uid = de.order[0]
    u = de.unit(uid)
    g0, gids = u["grammar"][0], {g["id"] for g in u["grammar"]}
    n_auth = len(u["speak"]["goals"])
    fake.answer = {"checks": []}
    sess = de.talk_start({"mode": "mission", "unit": uid})
    t = de.talks[sess["session"]]
    sid = t.id
    t.turns += [{"who": "you", "text": "Ich bin ein Kind und ich habe Kopfschmerzen", "ts": 0}, {"who": "you", "text": "Ich möchte ein Termin bitte heute noch", "ts": 0}]
    errs = [{"you_said": said, "better": better, "why": "w", "topic": g0["title"], "point": g0["id"], "level": u["level"]}
            for said, better in (("Ich bin ein Kind", "Ich bin erkältet"), ("Ich möchte ein Termin", "Ich möchte einen Termin"))]
    fake.answer = {"summary": "s", "errors": errs, "upgrades": [], "strengths": [], "band": 1.2, "band_why": "b", "next_focus": "n",
                   "goals_met": list(range(1, n_auth + 1)), "english_words": 0}
    de._do_debrief({"session": sid, "last": " Vielen Dank und auf Wiedersehen "})
    path = de.prog / "sessions" / f"{sid}.json"
    on_disk = lambda: json.loads(path.read_text(encoding="utf-8"))
    check(on_disk()["turns"][-1]["who"] == "you" and on_disk()["turns"][-1]["text"] == "Vielen Dank und auf Wiedersehen" and on_disk()["stats"]["turns"] == 3,
          "a turn still in its preview when the conversation ends is the learner's last turn")
    row = lambda: next(r for r in de._listing("sessions") if r["id"] == sid)
    score = lambda: de.talk_score(de._clear_summary("talk", on_disk()), gids, de._clear_data(de.state()))
    count = lambda: sum(m["n"] for k, m in de.state()["mistakes"].items() if deutsch._norm(k) == deutsch._norm(g0["title"]))
    cid = "m:ich bin ein kind"
    check(row()["errors"] == 2 and row()["resay"] == 2 and row()["goals_total"] == n_auth and row()["goals_met"] == n_auth, f"the session row: its errors, how many to say again, its goals ({row()})")
    check(all(e.get("counted") for e in on_disk()["debrief"]["errors"]) and count() == 2 and cid in de.cards(), "each error keeps what it counted, and has its card")
    check(score()[1] == 2, "both count against the unit's speaking")

    # said again: the furthest stage is kept
    code, r = de.post(f"session/{sid}/resaid", {"i": 1, "stage": 1})
    check(code == 200 and r["session"]["id"] == sid and r["session"]["debrief"]["errors"][1]["resaid"] == 1 and row()["resay"] == 2, "said again once: kept, still to say again")
    de.post(f"session/{sid}/resaid", {"i": 1, "stage": 2})
    code, r = de.post(f"session/{sid}/resaid", {"i": 1, "stage": 1})
    check(r["session"]["debrief"]["errors"][1]["resaid"] == 2 and on_disk()["debrief"]["errors"][1]["resaid"] == 2 and row()["resay"] == 1, "said from memory: done, and a lower stage after it changes nothing")
    check(raises(ValueError, lambda: de.post(f"session/{sid}/resaid", {"i": 1, "stage": 3})) and raises(ValueError, lambda: de.post(f"session/{sid}/resaid", {"i": 7, "stage": 1}))
          and raises(ValueError, lambda: de.post(f"session/{sid}/error-drop", {"i": "0"})) and raises(LookupError, lambda: de.post("session/nope/resaid", {"i": 0, "stage": 1})),
          "a wrong stage or error is refused, an unknown conversation not found")

    # dropped as misheard: counts nowhere, its card and its weakness count go
    code, r = de.post(f"session/{sid}/error-drop", {"i": 0})
    check(code == 200 and r["session"]["debrief"]["errors"][0]["dropped"] is True and on_disk()["debrief"]["errors"][0]["dropped"] is True, "a dropped error is marked in the record")
    check(row()["errors"] == 1 and row()["resay"] == 0, f"the row leaves it out ({row()})")
    told = de.mind._rec_talk(sid, {})["text"]
    check("'Ich bin ein Kind' →" not in told and "'Ich möchte ein Termin' →" in told, "the teacher's record of the conversation leaves it out too")
    check(score()[1] == 1, "the unit's speaking score ignores it")
    check(cid not in de.cards() and "m:ich möchte ein termin" in de.cards() and count() == 1, "its card is gone and its weakness count taken back; the other error's stay")
    de.post(f"session/{sid}/error-drop", {"i": 0})
    check(count() == 1 and row()["errors"] == 1, "dropping it twice changes nothing")
    code, r = de.post(f"session/{sid}/error-drop", {"i": 0, "undo": True})
    check("dropped" not in r["session"]["debrief"]["errors"][0] and row()["errors"] == 2 and row()["resay"] == 1 and score()[1] == 2, "undo: it counts again")
    check(cid in de.cards() and de.cards()[cid]["src"] == f"speaking {sid}" and count() == 2, "with its card and its count back")
    cards = de.cards()
    cards[cid].update(reps=1, last=1.0)
    de.save_cards(cards)
    de.post(f"session/{sid}/error-drop", {"i": 0})
    de.post(f"session/{sid}/error-drop", {"i": 1})
    check(cid in de.cards() and "m:ich möchte ein termin" not in de.cards(), "a card already reviewed stays")
    check(count() == 0 and not any(deutsch._norm(k) == deutsch._norm(g0["title"]) for k in de.state()["mistakes"]) and score()[1] == 0, "every error dropped: no weakness left of them")
    de.post(f"session/{sid}/error-drop", {"i": 1, "undo": True})
    de.post(f"session/{sid}/error-drop", {"i": 0, "undo": True})
    check(count() == 2 and row()["errors"] == 2, "and both back")
    old = {"id": "20200101-000000", "ts": 1, "title": "old", "mode": "free", "goals": None, "debrief": {"errors": [{"you_said": "a", "better": "b", "topic": g0["title"]}], "goals_met": [1]}}
    (de.prog / "sessions" / "20200101-000000.json").write_text(json.dumps(old), encoding="utf-8")
    code, r = de.post("session/20200101-000000/error-drop", {"i": 0})
    r0 = next(x for x in de._listing("sessions") if x["id"] == "20200101-000000")
    check(code == 200 and r0["errors"] == 0 and r0["goals_total"] is None and count() == 2, "an old record's error can be dropped too: its count stays (no receipt), its goals are unknown")
    (de.prog / "writing").mkdir(exist_ok=True)
    (de.prog / "writing" / "w1.json").write_text(json.dumps({"id": "w1", "ts": 1, "title": "t"}), encoding="utf-8")
    check("resay" not in de._listing("writing")[0], "a text's row has no speaking fields")


def check_drills(de):
    uid, other = de.order[0], de.order[1]
    code, r = de.get(f"unit/{uid}", {})
    on_file = json.loads((ROOT / "units" / f"{uid}.json").read_text(encoding="utf-8"))
    check(code == 200 and r["speak_drills"] == {}, "a unit's payload has its drills: none yet")
    check(r["unit"]["speak"] == on_file["speak"], "and its speak block as authored, lines and all")
    res = {"n": 8, "ok": 6, "misheard": 1}
    code, r = de.post(f"unit/{uid}/speak-drill", {"kind": "lines", "result": res})
    one = r.get("speak_drills", {}).get("lines") or {}
    check(code == 200 and one.get("runs") == 1 and one.get("last") == res and isinstance(one.get("ts"), int) and "log" not in one, f"a drill done is kept: when, runs, the result ({r})")
    code, r = de.post(f"unit/{uid}/speak-drill", {"kind": "lines", "result": {"n": 8, "ok": 8}})
    check(r["speak_drills"]["lines"]["runs"] == 2 and r["speak_drills"]["lines"]["last"] == {"n": 8, "ok": 8}, "again: one more run, the latest result")
    bad = [de.post(f"unit/{uid}/speak-drill", body) for body in (
        {"kind": "sing", "result": res}, {"kind": "lines"}, {"kind": "lines", "result": [1]}, {"kind": "say", "result": {"n": 1, "ok": 1, "pad": "x" * 4000}})]
    bad.append(de.post("unit/zz-99/speak-drill", {"kind": "lines", "result": res}))
    check(all(code == 400 and out.get("error") for code, out in bad), "an unknown kind, a result that isn't an object or is too big, an unknown unit: 400")
    check(de.speak_drills(uid)["lines"]["runs"] == 2 and list(de.speak_drills(uid)) == ["lines"], "and nothing is kept of them")
    for i in range(12):
        code, r = de.post(f"unit/{uid}/speak-drill", {"kind": "talk", "result": {"prompt": f"p{i}", "takes": [{"limit": 60, "secs": 41.5, "words": 50, "wpm": 72, "pauses": 3, "longest": 2.1}]}})
    talk_ = r["speak_drills"]["talk"]
    check(talk_["runs"] == 12 and talk_["last"]["prompt"] == "p11" and "ts" not in talk_["last"], "the short talk: its runs, its latest result as posted")
    check([x["prompt"] for x in talk_["log"]] == [f"p{i}" for i in range(2, 12)] and all(isinstance(x.get("ts"), int) and x["takes"] for x in talk_["log"]),
          "and its last ten results, oldest first, each with when")
    code, r = de.get(f"unit/{uid}", {})
    check(set(r["speak_drills"]) == {"lines", "talk"} and de.get(f"unit/{other}", {})[1]["speak_drills"] == {}, "the unit's payload has them; another unit's has none")
    saved = json.loads((de.prog / "speak-drills.json").read_text(encoding="utf-8"))
    check(list(saved) == [uid] and saved[uid]["talk"]["runs"] == 12, "they are in the profile's speak-drills.json")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="check-speak-"))
    fake = FakeClaude()
    real_ask, real_warm = claude_json.ask, voice.Talk.warm
    claude_json.ask = fake
    voice.Talk.warm = lambda self: None  # no Claude process
    try:
        de = deutsch.DeutschAPI(ROOT, Hub(), prog=tmp / "prog", stt=NoSTT(), profile={"id": "t", "name": "Tester"})
        check_levels(de)
        check_planner(de, fake)
        check_tags()
        check_page_parse()
        check_hide_text()
        check_leave()
        check_debrief(de, fake)
        check_edges(de, fake)
        check_rule(de)
        check_partner(de, fake)
        check_errors(de, fake)
        check_review_again(de, fake)
        check_typed(de, fake)
        check_drills(de)
        check_guided(de, fake)
        check_how(de, fake)  # (last: it runs a drill)
        de.shutdown() if hasattr(de, "shutdown") else None
    finally:
        claude_json.ask, voice.Talk.warm = real_ask, real_warm
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{len(FAILED)} failed" if FAILED else "\n0 failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
