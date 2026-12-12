"""Check Teacher mode's server core (language/app/agentic.py and its wiring) against a throwaway progress folder, with
Claude stubbed out: the private store (locking, atomic writes, an unparseable or misshapen file never overwritten, two
processes at once); every timeline rule (in_days / on / when, due on or after and never moved, expiry, notes on work
done on a target, the limits, lateness); every `plan` op and its refusals; the gate (refused with its reason, done,
slipped, the unit done) and the unit payload's `teacher`; the container session for the teacher's cards; the server's
context sections through the Coach (hashed, since_last_time once, recent_chat for a lost session, the cap); report and the
learner's Submit; the
conversation's log and its pages; the privacy rules in every other Claude process's arguments; the Learner Mind's
ingest of the conversation without the teacher's tool calls (or an older log's plan blocks); a system prompt that stays
the same all day; the assistant's hooks and the tools' lines in the log; the thread's profile and its deletion; the
launch link's cookie that Tandem's routes ask for; what outlives a reset (a reply in flight, a window's old session, an
old card's photo search); the de.activity event (reviews and vocabulary too) and the background_model setting. And
each fixed edge: a point's running count, the log read once, the learner's own next activity, a misshapen entry, a unit
done only while it is, a report handed out once, what a reset keeps, moves and tells every window, the cap, sections
that say "none", two servers on one conversation, a card's photo names and searches, saved drills of a changed card,
the refusals' words, the Learner Mind's chunks of Tandem's conversation and its remember calls, the shim behind a proxy,
and a teacher without its tools. Stage 2, the daily planner: once a day, the claim (a second caller doesn't run it, a
stale one is taken over, the app quitting gives it back), the 7-day skip and that opening Teacher mode plans, stable ids
across days, every check on a bad answer, failure back-off, the background thread, the model passed, the de.agentic
event, that a failure leaves ag/state and the context sections working, who closed a task it drops, a deferred task the
next day, and closed reminders forgotten after a month.

  python3 language/tools/check_agentic.py

Nothing outside the temporary folder is written. Prints each failed check and exits 1 if there were any.
"""

import contextlib
import datetime as dt
import io
import json
import multiprocessing as mp
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

os.environ["DEUTSCH_MIND_WORKER"] = "0"  # no background thread: the checks run the worker's steps themselves
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "content"
sys.path.insert(0, str(HERE.parent / "app"))
sys.path.insert(0, str(HERE.parent.parent / "app"))

FAILED = []
UID = "a1-01"  # (the course's first unit: every check below works on it)


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        FAILED.append(what)


def answer(fn):
    """fn's result, or the exception it raised (a check that reports what went wrong instead of stopping the run)."""
    try:
        return fn()
    except Exception as e:
        return e


def raises(fn, kind=Exception, has=""):
    """The exception fn raises (of `kind`, its message containing `has`), else None."""
    try:
        fn()
    except kind as e:
        return e if has.lower() in str(e).lower() else None
    return None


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
    """claude_json.ask, stubbed: records each call and answers with what the check set."""

    def __init__(self):
        self.calls = []
        self.answer = {"ops": []}
        self.error = None  # raised instead of answering (Claude failing)
        self.gate = None   # a threading.Event the call waits for ("Claude" thinking while a request goes on)

    def __call__(self, prompt, schema, system, **kw):
        self.calls.append({"prompt": prompt, "schema": schema, "system": system, **kw})
        if self.gate:
            self.gate.wait(10)
        if self.error:
            raise self.error
        return json.loads(json.dumps(self.answer))

    def planner_calls(self):
        import agentic
        return [c for c in self.calls if c["schema"] is agentic.PLAN_SCHEMA]


class Day:
    """agentic._day, moved by the checks."""

    def __init__(self):
        self.d = dt.date.today()

    def __call__(self):
        return self.d

    def go(self, n):
        self.d += dt.timedelta(days=n)


def api(prog, name="Tester", pid="t", hub=None):
    import tutor_base
    from deutsch import DeutschAPI
    return DeutschAPI(ROOT, hub or Hub(), tutor_module=tutor_base, prog=prog, stt=NoSTT(), profile={"id": pid, "name": name})


def remind(de, **op):
    return de.agentic.apply_plan([{"op": "remind", "text": op.pop("text", "Bring it back"), **op}])


def item(de, iid):
    return next(x for x in de.agentic.data()["timeline"] if x["id"] == iid)


def logline(de, kind, detail, ts=None, **extra):
    """A log line, as DeutschAPI.log writes it, at a chosen time."""
    with open(de.prog / "log.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": ts or time.time(), "type": kind, "detail": detail, **extra}) + "\n")


@contextlib.contextmanager
def progress_at(path):
    """DEUTSCH_PROGRESS for one check (the Profiles and server Apps it makes), put back after it."""
    old = os.environ.get("DEUTSCH_PROGRESS")
    os.environ["DEUTSCH_PROGRESS"] = str(path)
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("DEUTSCH_PROGRESS", None)
        else:
            os.environ["DEUTSCH_PROGRESS"] = old


def _hammer(prog, who, n):
    """One of two processes writing the same plan at once."""
    de = api(Path(prog))
    for i in range(n):
        de.agentic.apply_plan([{"op": "remind", "text": f"process {who} reminder {i}", "in_days": 2}])


def main():
    tmp = Path(tempfile.mkdtemp(prefix="check-agentic-"))
    os.environ["DEUTSCH_PROGRESS"] = str(tmp / "unused")  # nothing may fall back to the real progress folder
    import claude_json
    import mind as M
    fake = FakeClaude()
    real_ask = claude_json.ask
    claude_json.ask = fake
    minds, real_init = [], M.Mind.__init__

    def init(self, de):  # (every Mind the run makes: its render timer is stopped before the folder goes)
        real_init(self, de)
        minds.append(self)
    M.Mind.__init__ = init
    try:
        run(tmp, fake)
    finally:
        claude_json.ask = real_ask
        M.Mind.__init__ = real_init
        for m in minds:  # (closed: a render waiting or running writes nothing more)
            m.de.closed = True
            t = m._render_timer
            if t:
                t.cancel()
                t.join(5)
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"{len(FAILED)} failed check(s)")
    return 1 if FAILED else 0


def run(tmp, fake):
    import agentic as A
    day = Day()
    A._day = day
    # The daily planner runs in place, not on a thread, so every check below is deterministic (planner() checks the
    # thread itself). Its stubbed answer ({"ops": []}) makes an empty plan.
    real_spawn = A.Agentic._spawn
    A.Agentic._spawn = lambda self, fn, *args: fn(*args)
    store(tmp, A)
    timeline(tmp, A, day)
    notes_and_triggers(tmp, A, day)
    store_and_reset(tmp, A, day)
    plan_ops(tmp, A, day)
    gate(tmp, A, day)
    signoff(tmp, A, day)
    plan_memory(tmp, A, day)
    chat_rendering(A)
    chat_tables()
    container(tmp, A, day)
    context(tmp, A, day)
    context_more(tmp, A, day)
    report_and_chat(tmp, A, day)
    completions(tmp, A, day, fake)
    handin_spans(tmp, A)
    handin_reach(tmp, A, day)
    with progress_at(tmp / "pv"):  # (each check that makes Profiles or a server App gets its own folder, put back after)
        privacy(tmp, A, fake)
    mind_more(tmp, A, fake)
    with progress_at(tmp / "pt"):
        prompt_and_threads(tmp, A, day)
    with progress_at(tmp / "hk"):
        hooks(tmp, A, fake)
    with progress_at(tmp / "as"):
        assistant_more(tmp, A)
    settings_and_events(tmp, A)
    planner(tmp, A, day, fake, real_spawn)
    cards_rule(tmp, A, day, fake, real_spawn)
    teacher_plan(tmp, A, day, fake)
    planner_more(tmp, A, day, fake, real_spawn)
    cards_more(tmp, A, day)
    page_cards(tmp, A, day)
    panel_wiring(A)
    page_logic(A)
    cards_canvas(tmp, A, day)
    review_round(tmp, A, day)
    with progress_at(tmp / "tl-srv"):
        tools(tmp, A, day, fake)
    with progress_at(tmp / "mr-srv"):
        memory_and_reset(tmp, A, day, fake, real_spawn)
    with progress_at(tmp / "sr"):
        after_reset(tmp, A, day)
    time_aware(tmp, A, day)
    knowledge(tmp, A, day)
    speak_area(tmp, A, day)
    words_review(tmp, A, day)
    grammar_area(tmp, A, day)
    read_listen_area(tmp, A, day)
    write_area(tmp, A, day)
    check_tests_area(tmp, A, day)
    playground_cards_area(tmp, A, day)
    repair_round(tmp, A, day)
    with progress_at(tmp / "kb"):
        budgets(tmp, A, day)
    with progress_at(tmp / "lt"):
        lost_turns(tmp, A)
    compaction(tmp, A)
    the_day(tmp, A, day, fake, real_spawn)


# ----------------------------------------------------------------------------- the store

def store(tmp, A):
    prog = tmp / "s1"
    de = api(prog)
    ag = de.agentic
    check(de.get("ag/state", {})[0] == 200 and not ag.path.exists(), "GET ag/state before Teacher mode is used writes no plan")
    check(ag.used() is None and de.unit_status(de.state(), UID).get("teacher") is None, "nothing says Teacher mode was used yet")
    st = de.post("ag/enter", {})[1]
    check(ag.path.exists() and isinstance(st["used"], float), "POST ag/enter sets used")
    keys = {"thread", "used", "container", "course", "tasks", "timeline", "waiting", "next_due", "planning", "planned", "gap_days", "reviews_due"}
    check(keys <= set(st) and st["thread"] == "ag:t", f"ag/state has its fields ({sorted(keys - set(st))} missing)")
    remind(de, in_days=3)
    check(sorted(p.name for p in ag.dir.iterdir()) == [".lock", "plan.json"], f"writes are atomic: no temporary file left ({sorted(p.name for p in ag.dir.iterdir())})")
    check(json.loads(ag.path.read_text())["v"] == A.V, "the plan is versioned")

    # A plan that can't be read is never overwritten, and never breaks anything else.
    good = ag.path.read_bytes()
    ag.path.write_text("{not json", encoding="utf-8")
    check(bool(raises(lambda: remind(de, in_days=2), RuntimeError, "can't be read")), "a plan that doesn't parse: a write is refused")
    check(ag.path.read_text() == "{not json", "…and the file is left as it was")
    check(bool(raises(lambda: de.get("ag/state", {}), RuntimeError)), "…GET ag/state says so")
    check("app_note" in ag.sections() and "can't be read" in ag.sections()["app_note"], "…the teacher is told, the conversation goes on")
    check(de.unit_status(de.state(), UID).get("teacher") is None and de.get(f"unit/{UID}", {})[0] == 200, "…the unit page still works")
    ag.path.write_text("[1, 2]", encoding="utf-8")
    check(bool(raises(lambda: ag.apply_plan([{"op": "scratch", "text": "x"}]), RuntimeError, "isn't a Tandem plan")) and ag.path.read_text() == "[1, 2]",
          "a file of another shape isn't overwritten either")
    ag.path.write_bytes(good)
    ag._cache = (None, None)
    check(len(ag.data()["timeline"]) == 1, "put back, the plan reads again")

    # Two processes writing at once (the Mac app and ./run.sh): nothing lost.
    prog2 = tmp / "s2"
    api(prog2).post("ag/enter", {})
    ctx = mp.get_context("spawn")
    ps = [ctx.Process(target=_hammer, args=(str(prog2), w, 12)) for w in ("a", "b")]
    for p in ps:
        p.start()
    for p in ps:
        p.join(120)
    items = api(prog2).agentic.data()["timeline"]
    check(len(items) == 24 and len({x["id"] for x in items}) == 24, f"two processes at once: every reminder kept, ids unique ({len(items)})")
    check(all(re.fullmatch(r"t[0-9a-f]{6}", x["id"]) for x in items), "reminder ids are t + 6 hex")


# ----------------------------------------------------------------------------- the timeline

def timeline(tmp, A, day):
    prog = tmp / "t1"
    de = api(prog)
    ag = de.agentic
    de.post("ag/enter", {})
    d0 = day.d
    iso = lambda n: (d0 + dt.timedelta(days=n)).isoformat()

    out = remind(de, text="Re-test the words", in_days=3, target={"unit": UID, "section": "read"})
    rid = out["applied"][0]["id"]
    check(item(de, rid)["due"] == iso(3) and item(de, rid)["status"] == "waiting", "in_days: a fixed date from today's")
    check(out["applied"][0]["said"].startswith("Reminder set for "), f"…said as the page shows it ({out['applied'][0]['said']})")
    day.go(2)
    ag.sweep()
    check(item(de, rid)["status"] == "waiting", "not due the day before")
    day.go(1)
    res = ag.sweep()
    check(item(de, rid)["status"] == "due" and item(de, rid)["fired"] and rid in [x["id"] for x in res["due"]], "due on its day (sweep fires it)")
    fired = item(de, rid)["fired"]
    day.go(7)
    ag.sweep()
    x = item(de, rid)
    check(x["status"] == "due" and x["due"] == iso(3) and x["fired"] == fired, "still due a week later: the date never moves, it fires once")
    check(ag._item_view(x)["late_days"] == 7, "…and it is 7 days late")
    check("7 days late" in json.dumps(ag.sections()["timeline"]), "the teacher sees how late it is")
    day.d = d0

    # on: a date; today's is due at once; a date that has passed or is too far isn't one.
    rid = remind(de, on=iso(5))["applied"][0]["id"]
    check(item(de, rid)["due"] == iso(5), "on: that date")
    rid = remind(de, on=iso(0))["applied"][0]["id"]
    check(item(de, rid)["status"] == "due", "on today: due at once")
    for bad, why in (({"on": iso(-1)}, "has passed"), ({"on": iso(400)}, "at most 365"), ({"on": "5.12.2026"}, "YYYY-MM-DD"),
                     ({"in_days": 0}, "1 to 365"), ({"in_days": 366}, "1 to 365"), ({"in_days": "3"}, "1 to 365"), ({"in_days": True}, "1 to 365"),
                     ({"in_days": 2, "on": iso(3)}, "exactly one"), ({}, "exactly one"),
                     ({"when": {"unit_done": "z9-99"}}, "no unit"), ({"when": {"section_ready": [UID, "dance"]}}, "no section"),
                     ({"when": {"activity": "sleep"}}, "one of"), ({"when": {"unit_done": UID, "activity": "speak"}}, "one of"),
                     ({"in_days": 3, "until": iso(2)}, "before the reminder is due"), ({"in_days": 3, "until": iso(-1)}, "has passed"),
                     ({"in_days": 3, "target": {"unit": "z9-99"}}, "no unit"), ({"in_days": 3, "target": {"section": "read"}}, "needs its \"unit\""),
                     ({"in_days": 3, "target": {"unit": UID, "section": "dance"}}, "no section"),
                     ({"in_days": 3, "target": {"point": "not-a-point"}}, "isn't a grammar point"), ({"in_days": 3, "target": "a1-01"}, "an object")):
        r = remind(de, **bad)
        check(not r["applied"] and r["refused"] and why.lower() in r["refused"][0]["why"].lower(), f"refused: {bad} ({r['refused'][0]['why'] if r['refused'] else 'applied!'})")
    r = de.agentic.apply_plan([{"op": "remind", "text": "x" * 241, "in_days": 2}, {"op": "remind", "text": "  ", "in_days": 2}])
    check(len(r["refused"]) == 2 and "240" in r["refused"][0]["why"], "a reminder's text: 1 to 240 characters")
    gid = de.unit(UID)["grammar"][0]["id"]
    r = remind(de, in_days=2, target={"unit": UID, "section": "grammar", "point": gid})
    check(r["applied"] and item(de, r["applied"][0]["id"])["target"] == {"unit": UID, "section": "grammar", "point": gid}, "a target with a unit, a section and a grammar point")

    # when: an event.
    t_ud = remind(de, when={"unit_done": UID})["applied"][0]["id"]
    t_sr = remind(de, when={"section_ready": [UID, "read"]})["applied"][0]["id"]
    t_sp = remind(de, when={"activity": "speak"})["applied"][0]["id"]
    t_rv = remind(de, when={"activity": "review"})["applied"][0]["id"]
    created = item(de, t_sp)["created"]
    logline(de, "speak", "Before it was set · 5 min", ts=created - 60)
    ag.sweep()
    check(all(item(de, i)["status"] == "waiting" for i in (t_ud, t_sr, t_sp, t_rv)), "events that haven't happened: waiting (an activity before it was set doesn't count)")
    logline(de, "speak", "Im Café · 6 min", ts=time.time() + 1)
    with open(prog / "reviews.jsonl", "a") as f:
        f.write(json.dumps({"ts": time.time() + 1, "id": "w:x", "grade": 3}) + "\n")
    ag.sweep()
    check(item(de, t_sp)["status"] == "due" and item(de, t_rv)["status"] == "due", "activity: due after their next speak, their next review")
    de.post(f"unit/{UID}/step", {"step": "read"})
    ag.sweep()
    check(item(de, t_sr)["status"] == "due" and item(de, t_ud)["status"] == "waiting", "section_ready: due once the section reaches its bar")
    st = de.state()
    st["units"][UID]["tested_out"] = {"ts": time.time()}
    de.save(st)
    ag.sweep()
    check(item(de, t_ud)["status"] == "due", "unit_done: due once the unit is clear")
    view = ag._item_view(item(de, t_ud))
    check(view["late_days"] == 0 and "it happened" in ag._item_line(view), "an event's reminder says what happened")

    # until: dropped after that day, with a note; a due one too.
    t_x = remind(de, in_days=1, until=iso(2))["applied"][0]["id"]
    day.go(2)
    ag.sweep()
    check(item(de, t_x)["status"] == "due", "due within its expiry")
    day.go(1)
    res = ag.sweep()
    x = item(de, t_x)
    check(x["status"] == "dropped" and t_x in res["expired"] and any(n["text"] == "expired" for n in x["notes"]), "past until: dropped, noted \"expired\"")
    day.d = d0

    # Notes: work on the target since it was set, once per piece of work.
    prog = tmp / "t2"
    de = api(prog)
    ag = de.agentic
    de.post("ag/enter", {})
    u2 = de.order[1]
    rid = remind(de, in_days=5, target={"unit": UID, "section": "read"})["applied"][0]["id"]
    rall = remind(de, in_days=5, target={"unit": UID})["applied"][0]["id"]
    rnow = remind(de, on=day.d.isoformat(), target={"unit": UID, "section": "read"})["applied"][0]["id"]
    de.post(f"unit/{UID}/step", {"step": "read"})
    de.post(f"unit/{UID}/step", {"step": "words"})
    de.post(f"unit/{u2}/step", {"step": "read"})
    logline(de, "playground", "Teacher's card · exercises · 80%", src="playground ag-20261205 #1")
    ag.sweep()
    notes = [n["text"] for n in item(de, rid)["notes"]]
    check(any(f"{UID} · read" in n for n in notes) and not any("words" in n for n in notes) and not any(u2 in n for n in notes),
          f"a reminder on a section is noted with work on that section only ({notes})")
    check(any("reached its bar" in n for n in notes), "…and when the section reaches its bar")
    nall = [n["text"] for n in item(de, rall)["notes"]]
    check(any("words" in n for n in nall) and any("read" in n for n in nall) and not any("Teacher's card" in n for n in nall),
          "a reminder on a unit: all its work (the teacher's own cards aren't the learner's work alone)")
    n1 = len(item(de, rid)["notes"])
    ag.sweep()
    ag.sweep()
    check(len(item(de, rid)["notes"]) == n1, "each piece of work is noted once, however often the sweep runs")
    check(item(de, rnow)["status"] == "due" and "note: " in json.dumps(ag.sections()["timeline"]), "a due reminder's notes reach the teacher with it")

    # The limit: 60 waiting; 12 ops a call.
    prog = tmp / "t3"
    de = api(prog)
    ag = de.agentic
    for k in range(5):
        ag.apply_plan([{"op": "remind", "text": f"r{k}-{i}", "in_days": 5} for i in range(12)])
    r = remind(de, in_days=3)
    check(not r["applied"] and "60 reminders" in r["refused"][0]["why"], "at most 60 waiting reminders")
    r = ag.apply_plan([{"op": "scratch", "text": f"n{i}"} for i in range(14)])
    check(len(r["applied"]) == 12 and len(r["refused"]) == 2 and r["refused"][0]["why"] == "At most 12 ops in one call." and ag.data()["scratch"] == "n11",
          "at most 12 ops a call: the rest refused, the first 12 applied")
    check(bool(raises(lambda: ag.apply_plan("scratch"), ValueError)) and bool(raises(lambda: ag.apply_plan([]), ValueError)), "a call that isn't a list of ops is an error")
    check(bool(raises(lambda: ag.apply_plan({"ops": [{"op": "scratch", "text": "wrapped"}]}), ValueError)) and ag.data()["scratch"] == "n11",
          "an {\"ops\": […]} dict isn't a list of ops: refused, nothing applied")


def noon(d, h=12):
    """A time on day d (a fixed hour: the same whenever the run is)."""
    return dt.datetime.combine(d, dt.time(h)).timestamp()


def notes_and_triggers(tmp, A, day):
    """The notes on a reminder (a running count kept as one line, the log read once) and the triggers that wait for the
    learner's own next activity."""
    y = dt.date.today() - dt.timedelta(days=1)  # (the reminders made yesterday noon: their work all on one known day)
    # Answers on a point: one note a day, its count kept current; the other notes stay.
    de = api(tmp / "n1")
    ag = de.agentic
    de.post("ag/enter", {})
    gid = de.unit(UID)["grammar"][0]["id"]
    rid = remind(de, in_days=5, target={"unit": UID, "section": "read", "point": gid})["applied"][0]["id"]
    ag._mutate(lambda d: item_in(d, rid).update(created=noon(y)))
    logline(de, "step", f"{UID} · read", ts=noon(y) + 60)
    ag.sweep()
    for i in range(13):
        st = de.state()
        st["mistakes"].setdefault("Akkusativ", {"n": 0, "last": 0}).setdefault("tries", []).append([noon(y, 13) + i, i % 2, gid])
        de.save(st)
        ag.sweep()
    x = item(de, rid)
    pts = [n for n in x["notes"] if str(n.get("key") or "").startswith("point:")]
    check(len(pts) == 1 and pts[0]["key"] == f"point:{y.isoformat()}" and pts[0]["text"].startswith(f"13 answers on {gid}"),
          f"answers on a reminder's point: one note for the day, its count kept current ({[n['text'][:24] for n in pts]})")
    check([k for k in x["noted"] if k.startswith("point:")] == [f"point:{y.isoformat()}"], "…one key for the day in noted")
    check(any("Unit step" in n["text"] for n in x["notes"]), "…and the note on their step before is still there")

    # The log is read once: apply_plan doesn't annotate, a sweep starts after what it read last.
    de = api(tmp / "n2")
    ag = de.agentic
    for k in range(5):
        ag.apply_plan([{"op": "remind", "text": f"r{k}-{i}", "in_days": 5, "target": {"unit": UID}} for i in range(12)])
    ag._mutate(lambda d: [x.update(created=noon(y)) for x in d["timeline"]])
    with open(de.prog / "log.jsonl", "a", encoding="utf-8") as f:
        f.writelines(json.dumps({"ts": noon(y, 13) + i / 100, "type": "levels", "detail": "levelled 1 card"}) + "\n" for i in range(5000))
    ag.sweep()
    marks = [x.get("log_ts") or 0 for x in ag.data()["timeline"]]
    calls = {"annotate": 0, "since": []}
    real_ann, real_since = A.Agentic._annotate, A.Agentic._log_since

    def ann(self, *a):
        calls["annotate"] += 1
        return real_ann(self, *a)

    def since(self, t0):
        calls["since"].append(t0)
        return real_since(self, t0)
    A.Agentic._annotate, A.Agentic._log_since = ann, since
    try:
        ag.apply_plan([{"op": "scratch", "text": "x"}])
        check(calls["annotate"] == 0, f"apply_plan only fires and expires: no notes looked for ({calls['annotate']} _annotate calls)")
        ag.sweep()
        check(min(marks) >= noon(y, 13) + 49.99 and calls["since"] and min(calls["since"]) >= min(marks),
              "a sweep reads the log only after what each reminder read last (60 reminders, 5000 old lines)")
    finally:
        A.Agentic._annotate, A.Agentic._log_since = real_ann, real_since
    de = api(tmp / "n3")
    ag = de.agentic
    rid = remind(de, in_days=5, target={"unit": UID})["applied"][0]["id"]
    ag._mutate(lambda d: item_in(d, rid).update(created=noon(y)))
    with open(de.prog / "log.jsonl", "a", encoding="utf-8") as f:
        f.writelines(json.dumps({"ts": noon(y, 13) + i, "type": "step", "detail": f"{UID} · words"}) + "\n" for i in range(150))
    ag.sweep()
    x = item(de, rid)
    check(len(x["notes"]) == A.NOTES_MAX and not any(str(k).startswith("log:") for k in x["noted"]),
          "150 lines on the target: noted (the newest kept), no key per line")
    raw, mtime = ag.path.read_bytes(), ag.path.stat().st_mtime_ns
    ag.sweep()
    check(ag.path.read_bytes() == raw and ag.path.stat().st_mtime_ns == mtime, "…a second sweep changes nothing (plan.json not written)")

    # "Their next X" is the learner's own, from when it was set.
    de = api(tmp / "n4")
    ag = de.agentic
    de.post("ag/enter", {})
    rp = remind(de, when={"activity": "playground"})["applied"][0]["id"]
    logline(de, "playground", "Teacher's card · exercises · 80%", ts=time.time() + 1, src="playground ag-20261205 #1")
    ag.sweep()
    check(item(de, rp)["status"] == "waiting", "after their next Playground card: the teacher's own card in the container isn't it")
    logline(de, "playground", "Im Café · lesson", ts=time.time() + 2, src="playground 20261204-ab12x #2")
    ag.sweep()
    check(item(de, rp)["status"] == "due", "…a card of a Playground session of theirs is")
    rw = ag.tool("add_reminder", {"text": "Ask about the letter", "in_days": 10})["text"].split("(")[-1].rstrip(")")
    c = item(de, rw)["created"]
    ag._mutate(lambda d: item_in(d, rw).update(created=c - 100, when_set=c - 100))  # (made 100 s ago)
    logline(de, "write", "A letter · 80 words", ts=c - 50)
    r = ag.tool("update_reminder", {"id": rw, "when": {"activity": "write"}})
    ag.sweep()
    check(not r["isError"] and r["text"].startswith("Reminder updated") and item(de, rw)["status"] == "waiting",
          f"update_reminder to wait for their next writing: what they wrote before doesn't fire it ({r['text']})")
    logline(de, "write", "Another letter · 90 words", ts=time.time() + 3)
    ag.sweep()
    check(item(de, rw)["status"] == "due", "…their next writing does")
    # Closing and moving at once is refused whole; a move with a refused edit is an error, though the move applied.
    rm = ag.tool("add_reminder", {"text": "Bring back sein", "in_days": 10})["text"].split("(")[-1].rstrip(")")
    before = item(de, rm)
    r = ag.tool("update_reminder", {"id": rm, "status": "done", "in_days": 2})
    check(r["isError"] and "not both" in r["text"] and item(de, rm) == before, f"update_reminder: status and a move together are refused, nothing changed ({r['text'][:60]})")
    r = ag.tool("update_reminder", {"id": rm, "text": "", "in_days": 2})
    check(r["isError"] is True and "Not done:" in r["text"] and item(de, rm)["due"] == (day.d + dt.timedelta(days=2)).isoformat(),
          "…a move with a refused edit: an error result, saying what wasn't done (the move applied)")
    check(ag.tool("update_reminder", {"id": rm, "text": "y", "in_days": 3})["isError"] is False, "…both fine: no error")


def item_in(d, iid):
    return next(x for x in d["timeline"] if x["id"] == iid)


def skills_stub(de, ok):
    """de.unit_skills for every unit, from `ok` ({section: whether it reaches its bar}, changed by the check)."""
    de.unit_skills = lambda st, uid, data=None: {k: {"score": 1.0 if v else 0.2, "bar": 0.8, "ok": v, "hint": "do it", "step": k}
                                                 for k, v in ok.items()}


def store_and_reset(tmp, A, day):
    """The store's own edges: a misshapen entry, a unit done and slipped, the units since_last_time follows, a report
    handed out once, and what a reset keeps, moves and never shares."""
    trash = tmp / "sx-trash"
    # One misshapen entry: Tandem says so; the course's pages work as without Tandem.
    de = api(tmp / "sx1")
    de.post("ag/enter", {})
    de.agentic.path.write_text(json.dumps({"confirmed": {UID: ["words"]}, "used": time.time()}), encoding="utf-8")
    said = [str(answer(lambda: de.get(p, {}))) for p in ("ag/state", "ag/memory")]
    check(all("isn't a Tandem plan" in s for s in said), f"a confirmed entry that isn't an object: ag/state and ag/memory say the plan isn't one (409) ({said})")
    got = [answer(lambda: de.get(p, {})[0]) for p in (f"unit/{UID}", "state", "syllabus", "review", "progress")]
    check(got == [200] * 5 and "teacher" not in de.get(f"unit/{UID}", {})[1], f"…the unit, Today, the course map, Review and Progress still work ({got})")

    # A unit done with the teacher is done while every section still is; its first date comes back when it recovers.
    de = api(tmp / "sx2")
    ag = de.agentic
    de.post("ag/enter", {})
    ok = {"words": True, "grammar": True, "read": True}
    skills_stub(de, ok)
    first = ag.confirm(UID)["unit_done"]
    check(first and ag.data()["units_done"].get(UID) == first, "(every section confirmed: the unit is done)")
    ok["read"] = False
    rid = remind(de, when={"unit_done": UID})["applied"][0]["id"]
    ag.sweep()
    check(de.get("ag/state", {})[1]["course"]["done_at"] is None and de.get("ag/memory", {})[1]["units"][0]["done_at"] is None
          and "units_done_with_you" not in ag.sections()["course"], "a section slipped: the unit isn't done (ag/state, ag/memory, the course section)")
    check(item(de, rid)["status"] == "waiting", "…and a reminder for when it's done waits")
    ok["read"] = True
    ag.sweep()
    check(de.get("ag/state", {})[1]["course"]["done_at"] == first and item(de, rid)["status"] == "due", "recovered: done again, with its first date")
    de = api(tmp / "sx3")
    ag = de.agentic
    de.post("ag/enter", {})
    ok = {"words": True, "grammar": True, "read": True}
    skills_stub(de, ok)
    ag.confirm(UID, ["words"])
    ok["words"] = False
    ag.confirm(UID, ["grammar", "read"])
    check(not ag.data()["units_done"].get(UID), "(the rest confirmed while one has slipped: not done)")
    ok["words"] = True
    ag.sweep()
    check(bool(ag.data()["units_done"].get(UID)), "…it recovers: the next sweep records the unit done")

    # since_last_time follows the units confirmed most lately (and the current one): 20 of them.
    de = api(tmp / "sx4")
    ag = de.agentic
    de.post("ag/enter", {})
    ok = {"read": True}
    skills_stub(de, ok)
    units = [u for u in de.order if u != UID][:25]
    ag._mutate(lambda d: d["confirmed"].update({u: {"read": 1000 + i} for i, u in enumerate(units)}))
    ag.seen_turn()
    ok["read"] = False
    changed = (ag.sections().get("since_last_time") or {}).get("sections_changed") or []
    check(f"{units[-1]} read: done → open" in changed, f"with 25 units confirmed, the one confirmed last is followed ({len(changed)} changed)")

    # A report is handed out once; after a reset, new work is reported again.
    de = api(tmp / "sx5")
    ag = de.agentic
    de.post("ag/enter", {})
    t0 = time.time() - 1
    logline(de, "check", f"{UID}: 85% · passed")
    r1, r2 = ag.report(t0), ag.report(t0)
    check(r1["text"] and r2["text"] == "" and r2["upto"] >= r1["upto"], "a second window asking for the same report gets nothing (the teacher hears it once)")
    check(ag._reported == 0, "…handing it out isn't telling the teacher (since_last_time keeps it until a message carries it)")
    ag.reset(False, trash)
    de.post(f"unit/{UID}/step", {"step": "write", "end": True})
    check("write step is done" in ag.report(t0)["text"], "after a reset, new work is reported again")

    # A reset of the conversation only: the days stay (when they last talked), nothing else of what it had seen.
    de = api(tmp / "sx6")
    ag = de.agentic
    de.post("ag/enter", {})
    day.go(-2)
    ag.seen_turn()
    day.go(2)
    ag.seen_turn()
    ag.reset(False, trash)
    seen = ag.data()["seen"]
    last = ag.sections()["today"]["last_teacher_mode_day"]
    check(set(seen) == {"day", "prev_day"} and last.startswith((day.d - dt.timedelta(days=2)).isoformat()) and "first day" not in last,
          f"reset, conversation only: the teacher still knows when they last talked ({last})")
    check("since_last_time" not in ag.sections(), "…and gets no since_last_time from before")

    # A plan that can't be read: the conversation alone isn't reset (nothing moved); with memory, it goes to the trash as it is.
    de = api(tmp / "sx7")
    ag = de.agentic
    de.post("ag/enter", {})
    ag.append_turn("user", "hi")
    ag.path.write_text("{not json", encoding="utf-8")
    check(bool(raises(lambda: ag.reset(False, trash), RuntimeError)) and ag.chat_path.exists(),
          "reset, conversation only, with a plan that can't be read: refused, the chat left where it was")
    r = answer(lambda: ag.reset(True, trash))
    d = answer(lambda: json.loads(ag.path.read_text()))
    check(isinstance(r, dict) and (Path(r["trash"]) / "agentic" / "plan.json").read_text() == "{not json" and isinstance(d, dict)
          and d["timeline"] == [] and d.get("epoch"),
          "…with memory: the unreadable plan moved to the trash as it is, a new empty plan with its epoch")

    # Two resets in the same second: two trash folders, the first one's plan kept.
    de = api(tmp / "sx8")
    ag = de.agentic
    de.post("ag/enter", {})
    remind(de, text="Keep me in the trash", in_days=3)

    class Frozen(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 5, 10, 0, 0)
    real_dt = A.dt
    A.dt = type(dt)("dt_frozen")  # (agentic's datetime module, with now() stopped at one second)
    A.dt.__dict__.update({k: getattr(dt, k) for k in dir(dt) if not k.startswith("__")}, datetime=Frozen)
    try:
        r1 = ag.reset(True, trash)
        r2 = ag.reset(True, trash)
    finally:
        A.dt = real_dt
    kept = json.loads((Path(r1["trash"]) / "agentic" / "plan.json").read_text())
    check(r1["trash"] != r2["trash"] and any(x["text"] == "Keep me in the trash" for x in kept["timeline"]),
          "two resets in the same second: two trash folders, the first one's plan kept")

    # A saved drill of a card a reset moved away no longer points at it: today's new card 1 is another card.
    de = api(tmp / "sx9")
    de.post("settings", {"auto_cards": False})
    ag = de.agentic
    de.post("ag/enter", {})
    sid = ag.add_card({"type": "lesson", "title": "sein", "level": "A1", "body": "ich bin, du bist"})["sid"]
    d1 = de.post("pg/drills/save", {"sid": sid, "n": 1})[1]["drill"]
    ag.reset(True, trash)
    out = ag.add_card({"type": "lesson", "title": "haben", "level": "A1", "body": "ich habe, du hast"})
    r = de.post("pg/drills/save", {"sid": sid, "n": 1})[1]
    drills = {x["id"]: x for x in de.get("pg/drills", {})[1]["drills"]}
    check(out["sid"] == sid and out["card"]["n"] == 1 and not r.get("existing") and r["drill"]["id"] != d1["id"]
          and r["drill"]["spec"]["title"] == "haben", "after a reset with memory (the same day): the new card 1 saves as a new drill")
    check(drills[d1["id"]].get("from") is None, "…the old drill kept, no longer pointing at the card")

    # cards.md is read and written under the store's lock.
    held = []
    real_containers = ag.containers
    ag.containers = lambda: (held.append(ag._held), real_containers())[1]
    try:
        ag.write_index()
    finally:
        del ag.containers
    check(held and all(h > 0 for h in held), f"write_index reads the cards under the lock it writes cards.md with ({held})")


# ----------------------------------------------------------------------------- plan ops

def plan_ops(tmp, A, day):
    prog = tmp / "o1"
    de = api(prog)
    ag = de.agentic
    de.post("ag/enter", {})
    out = ag.apply_plan([{"op": "remind", "text": "a", "in_days": 2}, {"op": "remind", "text": "b", "in_days": 2},
                         {"op": "remind", "text": "c", "when": {"activity": "write"}}, {"op": "fly"}, "nope"])
    check(len(out["applied"]) == 3 and len(out["refused"]) == 2, "apply_plan: a bad op is refused, the rest apply")
    check("remind, reminder, reschedule, task, scratch" in out["refused"][0]["why"] and "object" in out["refused"][1]["why"], "…with why")
    a, b, c = (x["id"] for x in out["applied"])
    r = ag.apply_plan([{"op": "reminder", "id": a, "status": "done"}, {"op": "reminder", "id": a, "status": "done"},
                       {"op": "reminder", "id": "t000000", "status": "done"}, {"op": "reminder", "id": b, "status": "later"}])
    check(item(de, a)["status"] == "done" and [x["i"] for x in r["refused"]] == [1, 2, 3], "reminder: closed once; unknown ids and statuses refused")
    check("done already" in r["refused"][0]["why"] and "No reminder" in r["refused"][1]["why"], "…each with why")
    r = ag.apply_plan([{"op": "reminder", "id": b, "status": "dropped"}])
    check(item(de, b)["status"] == "dropped" and r["applied"][0]["said"] == "Reminder dropped", "reminder: dropped")
    r = ag.apply_plan([{"op": "reschedule", "id": c, "in_days": 4}])
    x = item(de, c)
    check(x["due"] == (day.d + dt.timedelta(days=4)).isoformat() and x["when"] is None and x["status"] == "waiting" and r["applied"][0]["said"].startswith("Reminder moved to"),
          "reschedule: an event's reminder becomes a date")
    r = ag.apply_plan([{"op": "reschedule", "id": c, "when": {"activity": "speak"}}, {"op": "reschedule", "id": c, "on": "2000-01-01"}])
    check(len(r["refused"]) == 2, "reschedule: to a day only, not to the past")
    # A reminder closed (by mistake, or wanted again) comes back by moving it (55); one the learner removed doesn't.
    r = ag.apply_plan([{"op": "reschedule", "id": a, "in_days": 2}])
    x = item(de, a)
    check(not r["refused"] and x["status"] == "waiting" and x.get("closed") is None and x["due"] == (day.d + dt.timedelta(days=2)).isoformat()
          and r["applied"][0]["said"].startswith("Reminder reopened for"), f"a closed reminder is reopened by moving it (55) ({r})")
    r = ag.apply_plan([{"op": "reminder", "id": b, "text": "changed"}])
    check(r["refused"] and "move it (in_days or on) to bring it back" in r["refused"][0]["why"], "…an edit of a closed one says how to bring it back")
    ag._mutate(lambda d: next(x for x in d["timeline"] if x["id"] == b).update(removed_by="learner"))
    r = ag.apply_plan([{"op": "reschedule", "id": b, "in_days": 2}])
    check(r["refused"] and "removed by the learner" in r["refused"][0]["why"] and item(de, b)["status"] == "dropped", "…one the learner removed stays removed")
    ag.apply_plan([{"op": "reminder", "id": a, "status": "done"}])
    e = remind(de, in_days=2, until=(day.d + dt.timedelta(days=3)).isoformat())["applied"][0]["id"]
    r = ag.apply_plan([{"op": "reschedule", "id": e, "in_days": 9}])
    check(r["refused"] and "expires" in r["refused"][0]["why"], "reschedule: not past its expiry")

    # Tasks (phase 2 makes them; the ops work on any in the store).
    ag._mutate(lambda d: d["tasks"].extend([
        {"id": "k111111", "text": "Words of unit 1", "why": "next", "status": "open", "day": day.d.isoformat(), "created": time.time()},
        {"id": "k222222", "text": "Speak", "why": "avoided", "status": "open", "day": day.d.isoformat(), "created": time.time()}]))
    r = ag.apply_plan([{"op": "task", "id": "k111111", "status": "done"}, {"op": "task", "id": "k222222", "status": "deferred"},
                       {"op": "task", "id": "k999999", "status": "done"}, {"op": "task", "id": "k111111", "status": "dropped"},
                       {"op": "task", "id": "k222222", "status": "nope"}])
    ts = {t["id"]: t["status"] for t in ag.data()["tasks"]}
    check(ts == {"k111111": "done", "k222222": "deferred"} and [x["i"] for x in r["refused"]] == [2, 3, 4], "task: done, deferred; unknown, closed, bad status refused")
    check(ag.apply_plan([{"op": "task", "id": "k222222", "status": "done"}])["applied"], "a deferred task can still be done")
    sec = ag.sections().get("tasks", "")
    check(sec[0] == "none open today" and "Done today: k111111: Words of unit 1; k222222: Speak" in json.dumps(sec),
          f"no open task: none open today; then what was done today, by id (8: a summary may have lost it) ({sec})")

    # The scratchpad: replaced whole, at most 2000 characters.
    ag.apply_plan([{"op": "scratch", "text": "first"}])
    ag.apply_plan([{"op": "scratch", "text": "second"}])
    check(ag.data()["scratch"] == "second", "scratch replaces the whole scratchpad")
    r = ag.apply_plan([{"op": "scratch", "text": "x" * 2001}])
    check(r["refused"] and "2000" in r["refused"][0]["why"] and ag.data()["scratch"] == "second", "a scratchpad over 2000 characters is refused, the old one kept")
    check(ag.apply_plan([{"op": "scratch", "text": ""}])["applied"][0]["said"] == "Notes cleared" and ag.sections().get("scratchpad") == "empty", "an empty scratchpad clears it")


# ----------------------------------------------------------------------------- the gate

def gate(tmp, A, day):
    prog = tmp / "g1"
    de = api(prog)
    ag = de.agentic
    st0 = de.get(f"unit/{UID}", {})[1]
    check("teacher" not in st0 and "teacher" not in st0["status"], "the unit payload has no teacher before Teacher mode is used")
    check("teacher" not in de.get("syllabus", {})[1]["units"][0], "…nor the course map")
    de.post("ag/enter", {})
    p = de.get(f"unit/{UID}", {})[1]
    check(p.get("teacher") and p["status"].get("teacher") == p["teacher"] and set(p["teacher"]) == {"skills", "done_at"}, "after: the unit payload's teacher {skills, done_at}")
    check(all(set(v) == {"state", "at"} and v["state"] == "open" for v in p["teacher"]["skills"].values()), "…each section {state, at}, open at first")
    clear0, mastered0 = p["status"]["clear"], p["status"]["mastered"]

    out = de.agentic.confirm(UID, ["read"])
    check(not out["marked"] and out["refused"][0]["section"] == "read", "done on a section that isn't ready: refused")
    check("0% against a bar of 100%" in out["refused"][0]["why"] and "Read the text" in out["refused"][0]["why"], f"…saying its score, its bar and what to do ({out['refused'][0]['why']})")
    out = ag.confirm(UID, ["dance"])
    check(out["refused"] and "no section 'dance'" in out["refused"][0]["why"], "an unknown section is refused")
    check(bool(raises(lambda: ag.confirm("z9-99", ["read"]), LookupError)), "an unknown unit is an error")
    out = ag.confirm(UID)
    check(not out["marked"] and "No section" in out["refused"][0]["why"], "done with no sections and none ready: says so")

    de.post(f"unit/{UID}/step", {"step": "read"})
    out = ag.confirm(UID, ["read"])
    s = out["sections"]["read"]
    check(out["marked"] == ["read"] and s["state"] == "done" and s["confirmed_at"], "ready: marked done")
    check(ag.confirm(UID, ["read"])["already"] == ["read"], "…again: already done, nothing changes")
    p = de.get(f"unit/{UID}", {})[1]
    check(p["teacher"]["skills"]["read"]["state"] == "done" and p["teacher"]["skills"]["read"]["at"] == s["confirmed_at"], "the unit payload shows the confirmation and when")
    check(p["status"]["clear"] == clear0 and p["status"]["mastered"] == mastered0, "clear and mastered don't change")

    de.post(f"unit/{UID}/step", {"step": "read", "done": False})
    s = ag.section_states(de.state(), UID)["read"]
    check(s["state"] == "open" and s["slipped"], "the measure drops: no longer done, slipped")
    check(de.get(f"unit/{UID}", {})[1]["teacher"]["skills"]["read"] == {"state": "open", "at": s["confirmed_at"]}, "…the page sees it open, with when it was confirmed")
    check(any(x["section"] == "read" for x in ag.sweep()["slipped"]), "stage 1 lists what slipped")
    check("slipped since you confirmed it" in json.dumps(ag.sections()["course"]), "the teacher is told it slipped")
    de.post(f"unit/{UID}/step", {"step": "read"})

    st = de.state()
    st["units"][UID]["tested_out"] = {"ts": time.time()}
    de.save(st)
    out = ag.confirm(UID)
    check(set(out["marked"]) == set(de.unit_skills(de.state(), UID)) - {"read"} and out["unit_done"], "every section ready, done with none named: all marked, the unit done")
    check(ag.data()["units_done"].get(UID) == out["unit_done"], "…kept in units_done")
    p = de.get(f"unit/{UID}", {})[1]
    check(p["teacher"]["done_at"] == out["unit_done"], "the unit payload says when it was done with the teacher")
    check(UID in json.dumps(ag.sections()["course"].get("units_done_with_you", "")), "the teacher sees the units done with it")

# ----------------------------------------------------------------------------- the teacher's sign-off after the Check

def unit_stub(de, ok, uid=UID):
    """de.unit_skills from `ok` ({section: reaches its bar}) for one unit; every other unit's sections open."""
    de.unit_skills = lambda st, u, data=None: {k: {"score": 1.0 if (v and u == uid) else 0.2, "bar": 0.8, "ok": bool(v and u == uid),
                                                   "hint": "do it", "step": k} for k, v in ok.items()}


def signoff(tmp, A, day):
    """A Check passed moves the course on, not the teacher's sign-off (43, 44): the Plan overview keeps the unit (and
    crosses its Check off once the teacher marks it), the teacher keeps hearing of its open sections, the dossier says
    "Check passed"; a mark taken back (55); words that need days (46)."""
    import playground as P
    prog = tmp / "so1"
    de = api(prog)
    ag = de.agentic
    de.post("ag/enter", {})
    ok = {"words": True, "grammar": True, "read": True, "speak": True, "write": True, "check": True}
    unit_stub(de, ok)
    ag.confirm(UID, ["words", "grammar", "read", "speak", "write"])
    de.post(f"unit/{UID}/check", {"score": 0.9})
    st = de.state()
    check(de.current_unit(st) != UID, "the Check passed: the course's current unit moves on by itself (as before)")
    s = ag.state()
    check(s["course"]["unit"] != UID and [c["unit"] for c in s["earlier"]] == [UID] and s["earlier"][0]["sections"]["check"]["state"] == "ready"
          and not s["earlier"][0]["done_at"], f"ag/state keeps the unit the teacher was working on, its Check ready to cross off (43) ({s.get('earlier')})")
    course = ag.sections()["course"]
    nf = course.get("not_finished_with_you") or []
    check(len(nf) == 1 and UID in nf[0] and "ready to mark: check" in nf[0] and "done with you: words, grammar, read, speak, write" in nf[0],
          f"…and the teacher is told it isn't finished with it, with what's left to mark (44) ({nf})")
    r = ag.tool("mark_done", {"unit": UID, "sections": ["check"]})
    s2 = ag.state()
    e = next((c for c in s2["earlier"] if c["unit"] == UID), None)
    check(not r["isError"] and "is done with you" in r["text"] and e and e["sections"]["check"]["state"] == "done" and e["done_at"],
          f"mark_done of the Check: the overview still shows the unit, its Check done and the unit done with the teacher, that day (43) ({r['text']})")
    check("not_finished_with_you" not in ag.sections()["course"], "…and it is no longer listed as not finished")
    tj = (HERE.parent / "static" / "js" / "teacher.js").read_text(encoding="utf-8")
    fn = tj[tj.find("function justDone("):]
    fn = fn[:fn.find("\n}\n") + 2]
    js = fn + "\nconst r = justDone(%s, %s); console.log(JSON.stringify([[...r.secs], [...r.units]]));" % (json.dumps(s), json.dumps(s2))
    import subprocess
    try:
        got = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30).stdout)
    except Exception as ex:
        got = repr(ex)
    check(got == [[f"{UID}:check"], [UID]], f"the overview crosses the Check off and says the unit is done, in its place (teacher.js justDone, run in node) ({got})")
    check('(s.earlier || []).map((c) => course(c, fresh, "Earlier unit"))' in tj and "fresh?.secs.has(`${c.unit}:${k}`)" in tj,
          "…every unit the overview shows, the earlier ones above the current one")
    day.go(1)
    try:
        check(not ag.state()["earlier"], "the next day the unit done with the teacher is no longer shown")
    finally:
        day.go(-1)

    # 44: the Check passed with sections open: the teacher keeps seeing them, a section ready later is news.
    prog = tmp / "so2"
    de = api(prog)
    ag = de.agentic
    coach = ag.coach()
    de.post("ag/enter", {})
    ok = {"words": True, "grammar": True, "read": True, "speak": False, "write": False, "check": True}
    unit_stub(de, ok)
    ag.confirm(UID, ["words", "read"])
    de.post(f"unit/{UID}/check", {"score": 0.9})
    nf = ag.sections()["course"].get("not_finished_with_you") or []
    check(nf and UID in nf[0] and "open: speak 20% of 80%, write 20% of 80%" in nf[0] and "ready to mark: grammar" in nf[0] and "done with you: words, read" in nf[0],
          f"the Check passed with speak and write open: course lists the unit and what's open (44) ({nf})")
    check("not_finished_with_you" in ag._planner_prompt(day.d.isoformat(), ag.sweep()), "…the planner's THE COURSE too")
    page = {"page": {"route": "chat"}}
    _, _, _, _, h = coach.context_block(page, "Tandem", "", {}, "", session="s1")
    coach.on_turn(f"ag:{de.profile['id']}", "user", "Hallo", None)
    ok["speak"] = True
    block, _, sent, _, _ = coach.context_block(page, "Tandem", "", h, "", session="s1")
    check(f"{UID} speak: open → ready" in block, "…a section of it getting ready later is told (sections_changed)")
    # (the same on a store where the teacher confirmed nothing: the unit is still watched for what it has open)
    de_b = api(tmp / "so2b")
    ag_b = de_b.agentic
    coach_b = ag_b.coach()
    de_b.post("ag/enter", {})
    ok_b = {"words": True, "grammar": True, "read": True, "speak": False, "write": False, "check": True}
    unit_stub(de_b, ok_b)
    de_b.post(f"unit/{UID}/check", {"score": 0.9})
    _, _, _, _, h_b = coach_b.context_block(page, "Tandem", "", {}, "", session="s1")
    coach_b.on_turn(f"ag:{de_b.profile['id']}", "user", "Hallo", None)
    ok_b["speak"] = True
    block_b, _, _, _, _ = coach_b.context_block(page, "Tandem", "", h_b, "", session="s1")
    check(f"{UID} speak: open → ready" in block_b and not ag_b.data().get("confirmed"),
          "…with none of it confirmed, a section of it getting ready later is told too (44, finding 56)")
    dossier = coach._dossier(de.state())
    check("Check passed (taught; whether it is done with you is in course)" in dossier and "- Completed:" not in dossier,
          "the dossier calls a unit whose Check passed that, not Completed (44)")
    check("- Completed:" in "\n".join(de.playground._coverage(de.state())), "…the Playground's own dossier as before")
    for t in ("not_finished_with_you", "isn't your sign-off", "Units they passed on their own before you met"):
        check(t in A.AG_PROMPT, f"the prompt: {t!r}")
    check("not_finished_with_you" in A.PLAN_SYSTEM and "reminders_expired" in A.PLAN_SYSTEM, "…and the planner's")
    # An existing learner with many units passed: the nearest few, the rest counted.
    st = de.state()
    for u in de.order[1:9]:
        st["units"].setdefault(u, {"steps": {}, "ex": {}, "check": {}, "words_seen": 0})["check"] = {"passed": time.time() - 90 * 86400, "best": 0.9}
    de.save(st)
    nf = ag.sections()["course"].get("not_finished_with_you") or []
    check(len(nf) == A.UNFINISHED_SHOWN + 1 and nf[0].find(de.order[8]) > 0 and nf[-1].startswith("+5 earlier units"),
          f"many units passed on their own: the nearest {A.UNFINISHED_SHOWN}, the rest counted ({nf[:1]} … {nf[-1:]})")
    s = ag.state()
    check([c["unit"] for c in s["earlier"]] == [UID], f"…the overview shows only the one worked on with the teacher ({[c['unit'] for c in s['earlier']]})")

    # 55: a mark taken back.
    r = ag.tool("mark_done", {"unit": UID, "sections": ["read"], "undo": True})
    st3 = ag.section_states(de.state(), UID)
    check(not r["isError"] and "no longer marked done" in r["text"] and st3["read"]["state"] == "ready" and not st3["read"]["confirmed_at"],
          f"mark_done undo: the teacher's mark taken back, the measure untouched (55) ({r['text']})")
    r = ag.tool("mark_done", {"unit": UID, "sections": ["grammar"], "undo": True})
    check(r["isError"] and "isn't marked done by you" in r["text"], "…one it never marked: refused, with why")
    unit_stub(de, {k: True for k in ok})
    ag.confirm(UID)
    check(ag.data()["units_done"].get(UID), "(every section done: the unit done)")
    ag.confirm(UID, ["speak"], undo=True)
    check(not ag.data()["units_done"].get(UID) and ag.teacher_view(UID, de.unit_skills(de.state(), UID))["done_at"] is None,
          "…a unit no longer all done loses its date (done again later is a new one)")
    check(bool(raises(lambda: ag.confirm(UID, None, undo=True), ValueError)), "…undo names its sections")

    # 46: words that need days, said where the teacher meets it.
    unit_stub(de, {"words": False, "grammar": True})
    r = ag.tool("mark_done", {"unit": UID, "sections": ["words"]})
    check(r["isError"] and "only once Review has asked it on a later day than it was learnt" in r["text"] and "section_ready" in r["text"], f"words refused: what it needs and what to do meanwhile (46) ({r['text'][:160]})")
    check("no amount of work today gets there" in A.AG_PROMPT and "share right of the unit's" in A.AG_PROMPT and "best mission conversation" in A.AG_PROMPT
          and "never the guided dialogue" in A.AG_PROMPT,
          "the prompt says what moves each section's measure (46)")


def plan_memory(tmp, A, day):
    """Reminders fire with the work, not at the next sweep (45); the store's file is never the way to read more (47);
    a reminder that expired while away is told (50); the overview without doubles (54); tasks set aside listed (55);
    the Learner Mind's change reaches the teacher the same day (48)."""
    prog = tmp / "pmem1"
    de = api(prog)
    ag = de.agentic
    coach = ag.coach()
    de.post("ag/enter", {})
    ok = {"words": False, "grammar": True, "read": False, "check": False}
    unit_stub(de, ok)
    ids = [remind(de, text=t, when=w)["applied"][0]["id"] for t, w in (
        ("Probe the reading", {"section_ready": [UID, "read"]}), ("Ask how the review felt", {"activity": "review"}),
        ("Offer the mixed review", {"unit_done": UID}))]
    page = {"page": {"route": "chat"}}
    _, _, _, _, h = coach.context_block(page, "Tandem", "", {}, "", session="s1")
    coach.on_turn(f"ag:{de.profile['id']}", "user", "Hallo", None)
    ok["read"] = True
    with open(prog / "reviews.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.time() + 1, "id": "w:x", "grade": 3}) + "\n")
    hub = de.hub
    n0 = len(hub.events)
    block, _, sent, _, _ = coach.context_block(page, "Tandem", "", h, "", session="s1")
    check([item(de, i)["status"] for i in ids] == ["due", "due", "waiting"] and "timeline" in sent and "Probe the reading" in block
          and "Ask how the review felt" in block, "the work's own message makes its event reminders due, no sweep in between (45)")
    check(any(e == "de.agentic" and d.get("do") == "refresh" for e, d in hub.events[n0:]), "…and the windows hear of it")
    ok.update(words=True)
    ag.confirm(UID, ["words", "grammar", "read"])
    ok["check"] = True  # (the Check passes; the teacher's mark_done is the first thing to look at the plan after it)
    r = ag.tool("mark_done", {"unit": UID, "sections": ["check"]})
    check(item(de, ids[2])["status"] == "due" and f"Now due: {ids[2]}: Offer the mixed review" in r["text"],
          f"mark_done that finishes the unit: its unit_done reminder is due at once, and the result says so (45) ({r['text']})")
    w = remind(de, text="After their next text", when={"activity": "write"})["applied"][0]["id"]
    logline(de, "write", f"{UID}: a text", ts=time.time() + 2)
    mv = ag.memory_view()
    check(item(de, w)["status"] == "due" and any(x["id"] == w for x in mv["reminders"]["due"]), "the Memories page sees it due too, without a sweep (45)")

    # 54: a due reminder made a task is the task, not twice; the overview's list is short.
    t = ag.tool("add_task", {"from": ids[0]})
    s = ag.state()
    check(any(x.get("from") == ids[0] for x in s["tasks"]) and all(x["id"] != ids[0] for x in s["timeline"]),
          f"a due reminder a task was made from isn't listed again under Coming up, nor counted twice on Today (54) ({t['text']})")
    tj = (HERE.parent / "static" / "js" / "teacher.js").read_text(encoding="utf-8")
    check("const COMING_SHOWN = 5;" in tj and "more due" in tj, "…and Coming up lists the first few, the rest counted")

    # 47: past what timeline shows, list_reminders (paged), never the store's file; list_tasks for tasks set aside.
    for i in range(A.DUE_SHOWN + 3):
        remind(de, text=f"Due one {i}", on=day.d.isoformat())
    tl = ag.sections()["timeline"]
    check(tl["due"][-1].startswith("+") and "list_reminders with status due" in tl["due"][-1] and "plan.json" not in json.dumps(tl),
          f"more due than shown: the line points at list_reminders (47) ({tl['due'][-1]})")
    check("all of them are in agentic/plan.json" not in " ".join(A.AG_PROMPT.split()) and "list_reminders (status due or waiting)" in " ".join(A.AG_PROMPT.split())
          and "Don't Read agentic/plan.json" in A.AG_PROMPT,
          "…and the prompt's timeline says so too")
    r1 = ag.tool("list_reminders", {"status": "due", "limit": 5})
    r2 = ag.tool("list_reminders", {"status": "due", "limit": 5, "offset": 5})
    check(len(r1["text"].splitlines()) == 6 and "more (offset 5)" in r1["text"] and r2["text"].splitlines()[0] not in r1["text"],
          "list_reminders pages: a limit and an offset")
    check(ag.tool("list_reminders", {"limit": 99})["isError"], "…a limit past its most is refused")
    k = ag.data()["tasks"][0]["id"]
    ag.tool("update_task", {"id": k, "status": "deferred"})
    lt = ag.tool("list_tasks", {})
    check(not lt["isError"] and f"{k} · deferred" in lt["text"] and ag.tool("list_tasks", {"status": "deferred"})["text"].startswith(k),
          f"list_tasks: the tasks set aside, with their ids (55) ({lt['text'][:120]})")
    check("list_tasks" in A.TOOL_NAMES and "list_tasks" in A.AG_PROMPT, "…a tool of the teacher's, which the prompt names")
    asst = (HERE.parent.parent / "static" / "js" / "assistant.js").read_text(encoding="utf-8")
    check(all(f"{n}:" in asst[asst.find("const TANDEM_ACTION"):][:900] for n in A.TOOL_NAMES if n not in A.MARK_TOOLS),
          "every tool that makes no card has its words in the thinking line")

    # 50: a reminder whose until passed while they were away: told once, in since_last_time and to the planner.
    prog = tmp / "pmem2"
    de = api(prog)
    ag = de.agentic
    coach = ag.coach()
    de.post("ag/enter", {})
    x = remind(de, text="Come back to the reading", in_days=2, until=(day.d + dt.timedelta(days=3)).isoformat())["applied"][0]["id"]
    coach.context_block(page, "Tandem", "", {}, "", session="s1")
    coach.on_turn(f"ag:{de.profile['id']}", "user", "Tschüss", None)
    real_now = A._now
    day.go(5)
    A._now = lambda: real_now() + 5 * 86400
    try:
        pp = ag._planner_prompt(day.d.isoformat(), ag.sweep())
        check(f"{x}: Come back to the reading" in pp and "never due while they were here" in pp and "reminders_expired" in pp,
              "a reminder that expired while they were away is in the planner's prompt (50)")
        check(re.search(r"\nNOW: [^\n]*; studied today \d+ of their 60 min\n", pp) and 'filling about their daily goal (in NOW): 2 for 20 min, 3 or 4 for an hour' in A.PLAN_SYSTEM, "the planner is given their daily goal and fits the day's tasks, their number and minutes, to it")
        import deutsch
        de.mind.set_exam("Goethe", "B1", (dt.date.today() + dt.timedelta(days=20)).isoformat(), ["Sprechen"])
        pp = ag._planner_prompt(day.d.isoformat(), ag.sweep())
        de.mind.set_exam("none", None, None)  # (the checks below know no exam)
        check("\n- Exam: Goethe B1 on " in pp and "(20 days left); focus Sprechen" in pp and f"In the {deutsch.EXAM_WEEKS} weeks before their exam (its Exam line), "
              "one of its parts first, a focus part first: its Prüfung, #/de/level/<L>." in A.PLAN_SYSTEM, "the planner is given the exam, and puts its parts first in its last weeks")
        since = ag.sections()["since_last_time"]
        check(any(x in l for l in since.get("reminders_expired") or []), f"…and in the teacher's since_last_time (50) ({since.get('reminders_expired')})")
        mv = ag.memory_view()
        check(any(c["id"] == x and c["expired"] for c in mv["reminders"]["closed"]), "…and Memories calls it expired")
        mj = (HERE.parent / "static" / "js" / "mind.js").read_text(encoding="utf-8")
        check('x.expired ? "Expired"' in mj, "…in words")
        r = ag.tool("update_reminder", {"id": x, "in_days": 1})
        check(not r["isError"] and item(de, x)["status"] == "waiting", "…and the teacher can bring it back by moving it (55)")
    finally:
        day.go(-5)
        A._now = real_now

    # 48: what the course knows changed during the day: the teacher hears it with the next message, once.
    prog = tmp / "pmem3"
    de = api(prog)
    ag = de.agentic
    coach = ag.coach()
    de.post("ag/enter", {})
    coach.system_prompt()
    _, _, sent, _, h = coach.context_block(page, "Tandem", "", {}, "", session="s1")
    check("learner_mind_now" not in sent, "the Learner Mind as in today's instructions: nothing extra")
    de.post("mind/add", {"type": "preference", "text": "Correct me only at the end of a conversation."})
    block, _, sent, _, h2 = coach.context_block(page, "Tandem", "", h, "", session="s1")
    check("learner_mind_now" in sent and "Correct me only at the end of a conversation." in block, "a memory added during the day comes with the next message (48)")
    _, _, sent, _, _ = coach.context_block(page, "Tandem", "", h2, "", session="s1")
    check("learner_mind_now" not in sent, "…once (hashed like the rest)")
    check("learner_mind_now" in A.AG_PROMPT and "mind_rev" in A.AG_PROMPT, "the prompt says what mind_rev and learner_mind_now mean (48)")


def chat_rendering(A):
    """No raw markdown while a reply streams (59, R10), run in node over every prefix of replies with a table, nested
    spans, strike, underscores, lists, code and links; the model button's name (66); the explainer frame's scrollbars
    (69); and the classes the panel hides still in the pages' markup (71)."""
    import subprocess
    root = HERE.parent.parent
    samples = [
        "So konjugierst du **sein**:\n\n| Person | sein | Beispiel |\n|---|---|---|\n| ich | bin | Ich bin müde. |\n| du | bist | Du bist hier. |\n\nAlles klar?",
        "Sag: **Ich komme aus *Berlin***, nicht *aus Berlin kommen*.", "Nicht ~~Ich bin gehen~~, sondern **Ich gehe**.",
        "Das ist __wichtig__ und _sehr_ einfach.", "Heute:\n\n1. **Wörter** lernen\n2. *Grammatik* üben\n\n---\n\nBis gleich!",
        "Schreib `ich bin` und nicht `ich bist`.", "Mehr dazu [hier](#/de/grammar/a1-01/sein).", "## Das Verb sein\n\nEs ist **unregelmäßig**.",
        "Liebe Lehrer*innen, das ist _ok_.", "Sag **`ich bin`** laut.", "Ein Satz.\nNoch einer mit **fett *und kursiv* zusammen**.",
        "* eins\n* zwei\n\nRechne 3 * 4 = 12.", "Text davor\n\n| Fall | Artikel |\n|------|---------|\n| Nom. | der |\n| Akk. | den |",
        "***Ganz wichtig***: so.", "__Wichtig:__ *du* bist dran."]
    js = r"""
const fs = require("fs"), root = process.argv[1];
const src = fs.readFileSync(root + "/static/js/assistant.js", "utf8");
const a = src.indexOf("const CELLS = "), b = src.indexOf("\n}\n", src.indexOf("function settleStream(")) + 3;
eval(src.slice(a, b) + "\nglobalThis.settle = settleStream;");
const { marked } = require(root + "/static/vendor/marked_12.0.2_marked.min.js");
marked.setOptions({ gfm: true, breaks: false });
const text = (h) => h.replace(/<[^>]+>/g, "").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
const tags = (h) => new Set((h.match(/<([a-z0-9]+)/g) || []).map((t) => t.slice(1)));
const cnt = (t, c) => t.split(c).length - 1, bad = [];
for (const s of JSON.parse(process.argv[2])) {
  const fin = marked.parse(s), ft = text(fin), ftags = tags(fin);
  for (let i = 1; i <= s.length; i++) {
    const html = marked.parse(settle(s.slice(0, i))), t = text(html), why = [];
    for (const c of ["*", "_", "~", "|", "`", "#", "\\", "[", "]"]) if (cnt(t, c) > cnt(ft, c)) why.push(c);
    if (/(^|\n)\s*(\d+\.|-{2,}|={2,})\s*($|\n)/.test(t)) why.push("a marker line");
    for (const g of tags(html)) if (!ftags.has(g)) why.push("<" + g + ">");
    if (why.length) bad.push(JSON.stringify(s.slice(0, i).slice(-24)) + ": " + why.join(" "));
  }
}
console.log(JSON.stringify(bad));
"""
    try:
        out = subprocess.run(["node", "-e", js, str(root), json.dumps(samples)], capture_output=True, text=True, timeout=60)
        bad = json.loads(out.stdout)
    except Exception as e:
        bad = [repr(e)]
    check(bad == [], f"no raw markdown in any prefix of a streamed reply: tables, nested spans, strike, underscores, lists, code, links (59) ({bad[:4]})")
    asst = (root / "static" / "js" / "assistant.js").read_text(encoding="utf-8")
    fn = asst[asst.find("function modelName("):]
    fn = fn[:fn.find("\n}\n") + 2]
    js = ("const MODELS = " + re.search(r"const MODELS = (\[.*?\]);\n", asst).group(1) + ";\nlet SEL = '', T = {};\nconst $ = () => ({ value: SEL });"
          "const shown = 'x'; const thread = () => T;\n" + fn +
          "\nconst out = [modelName()]; T = {model: 'claude-opus-4-5-20251101'}; out.push(modelName()); T = {lastTurn: {model: 'claude-sonnet-4-5'}}; out.push(modelName());"
          " SEL = 'haiku'; out.push(modelName()); SEL = ''; T = {model: 'claude-fable-5-2'}; out.push(modelName());"
          " T = {lastTurn: {model: 'us.anthropic.claude-mythos-1'}}; out.push(modelName()); T = {model: 'claude-haiku-5-5'}; out.push(modelName());"
          " T = {model: 'gpt-x'}; out.push(modelName()); console.log(JSON.stringify(out));")
    try:
        got = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30).stdout)
    except Exception as e:
        got = repr(e)
    check(got == ["Default", "Opus", "Sonnet", "Haiku", "Fable", "Mythos", "Haiku", "Default"],
          f"the model button names the model: the one picked, else the one the last reply ran on, any family (66) ({got})")
    check("if (key === shown) paintModelName();" in asst and "renderWho(); renderBusyNote(); paintModelName();" in asst, "…painted when a reply starts and when the chat changes")
    kit = (root / "language" / "static" / "explainers" / "kit.css").read_text(encoding="utf-8")
    fr = (root / "language" / "static" / "js" / "explainer-frame.js").read_text(encoding="utf-8")
    check("scrollbar-width: thin" in kit and "::-webkit-scrollbar-thumb" in kit and '"--scroll-thumb"' in fr and 'class="classic-scroll"' in fr,
          "an explainer card's frame has the app's thin scrollbars (69)")
    css = (root / "static" / "app.css").read_text(encoding="utf-8")
    pages = "".join(p.read_text(encoding="utf-8") for d in (root / "language" / "static" / "js", root / "static" / "js") for p in sorted(d.glob("*.js")))
    hidden = set()
    for rule in re.findall(r"#app\.teacher-mode #main[^{]*\{ display: none", css):
        hidden |= set(re.findall(r"\.([a-z][\w-]+)", rule.split("#main", 1)[1]))
    hidden -= {"teacher-mode"}
    missing = sorted(c for c in hidden if not re.search(r'class="[^"]*\b' + re.escape(c) + r'\b', pages) and f"'{c}'" not in pages and f'"{c}"' not in pages)
    check(len(hidden) > 8 and not missing, f"every class the panel hides is still in a page's markup: a renamed one would show again (71) ({missing})")
    tm = (root / "static" / "js" / "teacher-mode.js").read_text(encoding="utf-8")
    unit = (root / "language" / "static" / "js" / "unit.js").read_text(encoding="utf-8")
    check("tm-pane-done" in tm and "Done with your teacher" in tm and "done with your teacher` : \"\"].filter(Boolean)" in unit and "with your teacher` : \"\"}${ICONS.chevron}" in unit,
          "a section the teacher marked done is said in words: the panel's head, the unit's header and its narrow summary (53)")


TABLES_HARNESS = r'''// A streamed reply's tables, run in node (check_agentic.py chat_tables): every prefix through settleStream and marked
// with the chat's table (core.js chatTable), and each draw patched onto the one before as syncChat does (assistant.js
// patchMd and morph) in a small fake DOM.
const fs = require("fs"), root = process.argv[1];
const src = fs.readFileSync(root + "/static/js/assistant.js", "utf8"), core = fs.readFileSync(root + "/static/js/core.js", "utf8");
const cut = (s, start) => { const a = s.indexOf(start); return s.slice(a, s.indexOf("\n}\n", a) + 3); };
eval(src.slice(src.indexOf("const CELLS = "), src.indexOf("\n}\n", src.indexOf("function settleStream(")) + 3) + "\nglobalThis.settle = settleStream;");
const { marked } = require(root + "/static/vendor/marked_12.0.2_marked.min.js");
marked.setOptions({ gfm: true, breaks: false });
eval(cut(core, "function chatTable(") + "\nglobalThis.chatTable = chatTable;");
const R = new marked.Renderer(); R.table = chatTable;
const chat = (s) => marked.parse(s, { renderer: R });
let entered = [];
const matchMedia = () => ({ matches: false });
eval(cut(src, "function entrance(") + cut(src, "function morph(") + cut(src, "function patchMd(") + "\nglobalThis.patchMd = patchMd;");
// The fake DOM: what morph uses, over marked's well-formed markup.
const VOID = new Set(["br", "hr", "img", "input"]);
class N {
  constructor(nodeType, tag, attrs, data) { Object.assign(this, { nodeType, tag, attrs: attrs || [], _data: data, kids: [], parentNode: null }); }
  get childNodes() { return this.kids; }
  get data() { return this._data; } set data(v) { this._data = v; }
  appendChild(c) { if (c.parentNode) c.remove(); c.parentNode = this; this.kids.push(c); return c; }
  remove() { const p = this.parentNode; if (p) { p.kids.splice(p.kids.indexOf(this), 1); this.parentNode = null; } }
  replaceWith(c) { const p = this.parentNode, i = p.kids.indexOf(this); if (c.parentNode) c.remove(); p.kids[i] = c; c.parentNode = p; this.parentNode = null; }
  cloneNode() { return new N(this.nodeType, this.tag, this.attrs, this._data); }
  // (what assistant.js entrance asks of an element: is it a table or a table's row, the tables in it, and its fade)
  get isTable() { return this.tag === "div" && this.attrs.some(([k, v]) => k === "class" && v.split(" ").includes("md-table")); }
  matches(sel) {
    if (sel !== ".md-table tbody > tr") throw new Error("selector " + sel);
    let p = this.parentNode;
    if (this.tag !== "tr" || p?.tag !== "tbody") return false;
    while (p && !p.isTable) p = p.parentNode;
    return !!p;
  }
  querySelectorAll(sel) { if (sel !== ".md-table") throw new Error("selector " + sel); return wrapsOf(this); }
  animate() { entered.push(this); }
  isEqualNode(o) { return this.html() === o.html(); }
  html() {
    if (this.nodeType === 3) return this._data;
    if (this.nodeType === 11) return this.kids.map((k) => k.html()).join("");
    const open = "<" + this.tag + this.attrs.map(([k, v]) => ` ${k}="${v}"`).join("") + ">";
    return VOID.has(this.tag) ? open : open + this.kids.map((k) => k.html()).join("") + "</" + this.tag + ">";
  }
}
function parse(html) {
  const top = new N(11), stack = [top];
  for (const m of html.matchAll(/<(\/?)([a-z0-9]+)((?:\s+[\w:-]+(?:="[^"]*")?)*)\s*\/?>|[^<]+/g)) {
    const cur = stack[stack.length - 1];
    if (!m[2]) { cur.appendChild(new N(3, null, null, m[0])); continue; }
    if (m[1]) { stack.pop(); continue; }
    const el = cur.appendChild(new N(1, m[2], [...m[3].matchAll(/([\w:-]+)(?:="([^"]*)")?/g)].map((a) => [a[1], a[2] || ""])));
    if (!VOID.has(m[2])) stack.push(el);
  }
  return top;
}
const find = (n, tag, out = []) => { for (const k of n.kids) { if (k.tag === tag) out.push(k); find(k, tag, out); } return out; };
const bodyRows = (n) => find(n, "table").map((t) => find(t, "tbody").flatMap((b) => b.kids.filter((k) => k.tag === "tr")));
const wrapsOf = (n) => find(n, "div").filter((d) => d.isTable);
const text = (h) => h.replace(/<[^>]+>/g, "");
const bad = [];
for (const s of JSON.parse(process.argv[2])) {
  const name = JSON.stringify(s.slice(0, 18)), fin = chat(s), finRows = bodyRows(parse(fin)).map((t) => t.map((r) => r.html()));
  const finHead = find(parse(fin), "thead").map((h) => h.html());
  let dom = null, seen = [], wraps = [];
  entered = [];
  for (let i = 1; i <= s.length + 1; i++) {
    const html = i > s.length ? fin : chat(settle(s.slice(0, i))), fresh = parse(html), at = i > s.length ? "the finished reply" : JSON.stringify(s.slice(0, i).slice(-16));
    // (the draw itself: rows whole and final, never fewer, no raw pipe line, each table's head its final head)
    const rows = bodyRows(fresh);
    rows.forEach((t, k) => t.forEach((r, j) => { if (!finRows[k] || r.html() !== finRows[k][j]) bad.push(`${name} at ${at}: table ${k} row ${j} is not its final row: ${text(r.html()).trim().replace(/\s+/g, " ")}`); }));
    find(fresh, "thead").forEach((h, k) => { if (h.html() !== finHead[k]) bad.push(`${name} at ${at}: table ${k}'s head is not its final head`); });
    const outside = text(html.replace(/<table>[\s\S]*?<\/table>/g, "").replace(/<code>[\s\S]*?<\/code>/g, ""));
    if (/(^|\n)[ \t]*\|/.test(outside)) bad.push(`${name} at ${at}: a raw pipe line`);
    // (patched onto the draw before: the same markup, and what was shown is the same element)
    if (!dom) { dom = fresh; entered.push(...wrapsOf(dom)); } else patchMd(dom, fresh, true);
    if (dom.html() !== parse(html).html()) bad.push(`${name} at ${at}: the patched reply is not the new draw`);
    const now = bodyRows(dom), w = wrapsOf(dom);
    seen.forEach((t, k) => t.forEach((r, j) => { if (!now[k] || now[k][j] !== r) bad.push(`${name} at ${at}: table ${k} row ${j} was shown and is gone or drawn anew`); }));
    wraps.forEach((d, k) => { if (w[k] !== d) bad.push(`${name} at ${at}: table ${k} was drawn anew`); });
    seen = now.map((t) => t.slice()); wraps = w;
  }
  if (dom.html() !== parse(fin).html()) bad.push(`${name}: the streamed reply's end is not the finished reply`);
  // (each table fades in once as it comes, with its first row; each row after that once, as it comes)
  const tables = wrapsOf(dom), rows = tables.flatMap((t) => find(t, "tbody").flatMap((b) => b.kids.filter((k) => k.tag === "tr")));
  const times = (n) => entered.filter((e) => e === n).length;
  tables.forEach((t, k) => {
    if (times(t) !== 1) bad.push(`${name}: table ${k} faded in ${times(t)} times`);
    find(t, "tbody").flatMap((b) => b.kids.filter((r) => r.tag === "tr")).forEach((r, j) => { if (times(r) !== (j ? 1 : 0)) bad.push(`${name}: table ${k} row ${j} faded in ${times(r)} times`); });
  });
  if (!rows.length) bad.push(`${name}: no table`);
}
// A block put in place of another (not added at the end) does not fade: a table that is drawn anew is not new to the
// reader. And an explainer's slot is there, hidden, from its block's end, then holds its card: the table after it stays.
{
  entered = [];
  const a = parse("<p>a</p>\n" + chat("| a | b |\n|---|---|\n| 1 | 2 |\n")), b = parse("<ul><li>x</li></ul>\n" + chat("| a | b |\n|---|---|\n| 1 | 2 |\n| 3 | 4 |\n").replace("md-table", "md-table mt-x"));
  patchMd(a, b, true);
  if (entered.length) bad.push(`a table drawn anew in place of another faded in (${entered.length})`);
}
eval(src.match(/^const EX_RX = .*$/m)[0] + cut(src, "function explainerSlots(") + "\nglobalThis.explainerSlots = explainerSlots;");
{
  const card = "```explainer\n<!-- card {\"id\":\"x1\",\"level\":\"A1\",\"title\":\"Sein\",\"summary\":\"s\"} -->\n<section>hi</section>\n```";
  const s = "Schau:\n\n" + card + "\n\nDie Formen:\n\n| | sein | |\n|---|---|---|\n| ich | **bin** | I am |\n| du | **bist** | you are |\n\nFertig.";
  // (as mountExplainers leaves the slot: hidden until its card is saved, then the card's row)
  const draw = (text, saved) => chat(explainerSlots(text)).replace(/<div data-ex-slot="(\d+)"><\/div>/g, (_, i) => saved ? `<div data-ex-slot="${i}" class="ex-chat">Sein</div>` : `<div data-ex-slot="${i}" hidden=""></div>`);
  let dom = null, table = null;
  entered = [];
  const steps = [];
  for (let i = s.indexOf("| ich"); i <= s.length; i++) steps.push([settle(s.slice(0, i)), false]);
  steps.push([s, false], [s, true]);
  for (const [text, saved] of steps) {
    const fresh = parse(draw(text, saved));
    if (!dom) { dom = fresh; continue; }
    patchMd(dom, fresh, true);
    const t = wrapsOf(dom)[0];
    if (table && t !== table) { bad.push(`explainer above a table: the table was drawn anew (${saved ? "card saved" : "reply caught up"})`); break; }
    table = t || table;
  }
  if (entered.filter((e) => e.isTable).length !== 1) bad.push(`explainer above a table: the table faded in ${entered.filter((e) => e.isTable).length} times`);
}
// A number alone at the end (a numbered list's start) is held, not shown as a paragraph for a frame.
for (const s of ["Zwei Dinge:\n\n1. Die Formen von **haben**: ich habe, du hast.\n2. Dann üben.", "Schritte:\n\n12. Zuerst die Formen"])
  for (let i = 1; i <= s.length; i++) { const h = chat(settle(s.slice(0, i))); if (/<p>\d+<\/p>/.test(h)) { bad.push(`${JSON.stringify(s.slice(0, i).slice(-12))}: a number alone shows as a paragraph`); break; } }
// The chat's markup: a header with nothing in it is no band; alignment kept; pages' markdown keeps the plain table.
const t1 = chat("| | sein | |\n|:--|:-:|--:|\n| ich | **bin** | I am |\n"), t2 = chat("| | |\n|---|---|\n| ich | bin |\n"), page = marked.parse("| a | b |\n|---|---|\n| c | d |\n");
console.log(JSON.stringify({ bad, wrap: /^<div class="md-table"><div class="md-table-scroll"><table>\n<thead>/.test(t1) && /<th align="center">sein<\/th>/.test(t1) && /<td align="right" class="mt-short">I am<\/td>/.test(t1),
  emptyHead: !t2.includes("<thead>") && t2.includes("<tbody>"), page: page.startsWith("<table>") && !page.includes("md-table"),
  // (nothing in its header and no row: no empty box; a cell's class by its length, the box's by its header's columns)
  emptyTable: chatTable("<tr>\n<th></th>\n<th></th>\n</tr>\n", "") === "",
  sizes: /class="md-table mt-few"/.test(t2) && !/mt-few/.test(t1) && /<td class="mt-long">/.test(chat("| a | b |\n|---|---|\n| " + "wort ".repeat(12) + "| x |\n")) }));
'''


def chat_tables():
    """The chat's tables (assistant.js settleStream and patchEntry/morph, core.js chatTable, app.css .md-table): over every
    prefix of replies with tables, a row shows only whole (it is its final row: never fewer cells), never goes once shown
    and is never drawn anew (patched in place, a new row appended), no raw pipe line shows, the head is the final head,
    each table and row fades in once, and the end of the stream is the finished reply; the chat wraps a table in the
    component and other pages' markdown does not."""
    import subprocess
    root = HERE.parent.parent
    sein = "| | sein | |\n|---|---|---|\n| ich | **bin** | I am |\n| du | **bist** | you are |\n| er / sie / es | **ist** | he / she / it is |"
    samples = [
        "Hier ist **sein** im Präsens:\n\n" + sein + "\n\nMerk dir: *ich bin*, nicht *ich bist*.",
        "Hier ist **sein** im Präsens:\n\n" + sein, "Hier ist **sein** im Präsens:\n\n" + sein + "\n",
        "Die Artikel:\n\n| Fall | maskulin | feminin | neutral |\n|:-----|:--------:|:-------:|--------:|\n| Nominativ | der | die | das |\n| Akkusativ | **den** | die | das |\n| Dativ | **dem** | **der** | **dem** |\n\nDer Akkusativ ändert nur *der*.",
        "Alle vier Fälle:\n\n| Fall | maskulin | feminin | neutral | Plural |\n|---|---|---|---|---|\n| Nominativ | der Mann | die Frau | das Kind | die Kinder |\n| Dativ | dem Mann | der Frau | dem Kind | den Kindern |\n\nFertig.",
        "Ein paar Muster:\n\n| Muster | Beispiel | Mehr |\n|---|---|---|\n| `a \\| b` | **entweder** a *oder* b | [Konnektoren](#/de/grammar/a2-03) |\n| `nicht` | Ich bin **nicht** müde | – |\n\nOkay?",
        "Zuerst **sein**:\n\n" + sein + "\n\nUnd jetzt **haben**:\n\n| | haben | |\n|---|---|---|\n| ich | **habe** | I have |\n| du | **hast** | you have |\n\nBeide sind unregelmäßig.",
        "Schau:\n\n" + sein + "\nMerk dir das.",
        "Zwei Dinge:\n\n- Das Verb **sein**:\n\n  | | sein | |\n  |---|---|---|\n  | ich | **bin** | I am |\n  | du | **bist** | you are |\n\n- Und dann üben.",
        "Lücken:\n\n| Person | sein | haben |\n|---|---|---|\n| ich | | habe |\n| du | bist | |\n| | ist | hat |\n\nFüll sie aus.",
        "| | |\n|---|---|\n| ich | bin |\n| du | bist |\n\nOhne Kopf.",
        # (a row with more cells than the header, and a pipe in a code span: whole at the pipe after the header's last cell)
        "X:\n\n| a | b |\n|---|---|\n| 1 | 2 | 3 | 4 |\n| 5 | 6 |\n| 7 | 8 | 9 |\n\nY.",
        "Muster:\n\n| Muster | Wort |\n|---|---|\n| `a | b` | oder |\n| c | d |\n\nEnde.",
        # (lines straight after a table are its rows: each one whole when it shows)
        "Schau:\n\n| a | b |\n|---|---|\n| 1 | 2 |\nMerk dir das.\nUnd noch eine Zeile dazu.\n\nEnde.",
        # (a table in a quote, and one on a list marker's line)
        "Merke:\n\n> | Person | Form |\n> |---|---|\n> | ich | **bin** |\n> | du | **bist** |\n\nGut.",
        "Dinge:\n\n- | Person | Form |\n  |---|---|\n  | ich | bin |\n  | du | bist |\n\nEnde."]
    try:
        out = subprocess.run(["node", "-e", TABLES_HARNESS, str(root), json.dumps(samples)], capture_output=True, text=True, timeout=120)
        got = json.loads(out.stdout)
    except Exception as e:
        got = {"bad": [repr(e)]}
    bad = got.get("bad", [])
    check(bad == [], f"a streamed table: every row whole and final when it shows, never gone or drawn anew once shown, no raw pipe line, its head the final one, each row fading in once, its end the finished reply ({len(bad)}: {bad[:4]})")
    check(got.get("emptyTable") and got.get("sizes"),
          f"a table with an empty header and no row is no empty box; a cell's width class is its own length's, the box's its header's column count ({ {k: v for k, v in got.items() if k != 'bad'} })")
    check(got.get("wrap") and got.get("emptyHead") and got.get("page"),
          f"the chat's table is the component (a rounded box, a scroller, alignment kept, no band for an empty header); pages' markdown keeps the plain table ({ {k: v for k, v in got.items() if k != 'bad'} })")
    core = (root / "static" / "js" / "core.js").read_text(encoding="utf-8")
    css = (root / "static" / "app.css").read_text(encoding="utf-8")
    pages = {p.name: p.read_text(encoding="utf-8") for d in (root / "language" / "static" / "js", root / "static" / "js") for p in d.rglob("*.js")}
    chat_callers = sorted(n for n, s in pages.items() if 'codeActions: "chat"' in s)
    check('opts.codeActions === "chat" ? { renderer: CHAT_MD } : undefined' in core and chat_callers == ["assistant.js"],
          f"only the chat's replies get the table component: renderMarkdown with codeActions \"chat\", which only assistant.js passes ({chat_callers})")
    check(".md table { border-collapse: collapse; display: block;" in css and ".md-table table { display: table; width: 100%;" in css
          and "animation-timeline: scroll(self inline)" in css,
          "the component's styles are its own (.md-table), and pages keep `.md table`; the scroller's edges fade by its scroll")
    tcss = css.split("/* The chat's tables", 1)[1].split("@property", 1)[0]
    check(".md-table :is(th, td):last-child { width: 100%; }" in tcss and not re.search(r"border(-top|-bottom)?:\s*1px", tcss)
          and ".md-table:has(.md-table-scroll:focus-visible) { outline: 2px solid var(--focus)" in tcss,
          "the chat's table: the spare width in its last column (the others never move back as rows come), no lines, the app's focus ring on its box")
    asst = (root / "static" / "js" / "assistant.js").read_text(encoding="utf-8")
    sync = asst.split("function syncChat(", 1)[1].split("\n}\n", 1)[0]
    render = asst.split("function renderEntry(", 1)[1].split("\n}\n", 1)[0]
    check("|| !!entry.parts?.some((p) => streaming.has(p))" in sync
          and 'const cutOff = (entry.meta === "Stopped" || entry.meta === "Interrupted")' in render and "|| part === cutOff) src = settleStream(src)" in render,
          "a reply's last rows still fade in while the reveal drains after its done; a reply stopped or interrupted is settled (no half row, no header alone)")
    check("patchEntry(node, fresh, live)" in asst and 'matchMedia("(prefers-reduced-motion: reduce)").matches' in asst.split("function entrance(", 1)[1].split("\n}\n", 1)[0],
          "a live reply is patched where it stands, not swapped each frame; a row's fade is still with reduced motion")


# ----------------------------------------------------------------------------- the container

def container(tmp, A, day):
    import playground as P
    prog = tmp / "c1"
    de = api(prog)
    de.post("settings", {"auto_cards": False})  # (no card editor thread calling the stub meanwhile)
    ag = de.agentic
    pg = de.playground
    de.post("ag/enter", {})
    check(de.get("ag/state", {})[1]["container"] is None, "no container until the teacher writes a card")
    lesson = {"type": "lesson", "title": "Akkusativ", "level": "A1", "body": "den, einen, keinen"}
    check(ag.sections().get("open_card", "").startswith("none"), "no open card: says there's none")
    out = ag.add_card(dict(lesson))
    sid = "ag-" + day.d.strftime("%Y%m%d")
    before = ag.data()
    check("Card 1 (lesson · Akkusativ)" in ag.sections().get("open_card", "") and ag.data() == before,
          "an unfinished card of the teacher's goes with the next message (and saying so writes nothing)")
    check(out["sid"] == sid and out["card"]["n"] == 1, f"add_card: into today's container ({out.get('sid')})")
    check(ag.data()["container"] == sid and de.get("ag/state", {})[1]["container"] == sid, "plan.json names the current container")
    check(sid not in [s["id"] for s in de.get("pg/sessions", {})[1]["sessions"]], "the container isn't listed on the Playground page")
    check(pg.thread(sid) == "ag:t" and de.get(f"pg/session/{sid}", {})[1]["thread"] == "ag:t", "its thread is the teacher's own")
    for t in ("plan", "choice", "wrap"):
        spec = {"type": t, "title": "x", "level": "A1", "body": "x", "question": "x", "options": [{"label": "a"}, {"label": "b"}], "summary": "x"}
        e = raises(lambda: ag.add_card(spec), P.CardError, "steer in the chat")
        check(bool(e), f"a {t} card is refused in the container")
    ex = {"type": "exercises", "title": "den, einen", "level": "A1", "intro": "Fill the gaps.", "items": [
        {"type": "gap", "prompt": "Ich trinke ___ Kaffee.", "answers": ["einen"]},
        {"type": "gap", "prompt": "Siehst du ___ Tisch?", "answers": ["den"]},
        {"type": "gap", "prompt": "Wir haben ___ Garten.", "answers": ["keinen"]}]}
    check(bool(raises(lambda: ag.add_card(dict(ex)), P.CardError, "still open")), "one card at a time, as in the Playground")
    pg.submit(sid, 1, {"summary": "read"})
    check(ag.sections().get("open_card", "").startswith("none"), "…and none once it's submitted")
    ag.add_card(dict(ex))
    ev0 = len(de.state()["evidence"])
    pg.submit(sid, 2, {"score": 0.5, "summary": "2 of 3", "errors": [{"wrong": "ein Kaffee", "right": "einen Kaffee", "topic": "Akkusativ"}]})
    st = de.state()
    check(len(st["evidence"]) == ev0 + 1 and st["evidence"][-1]["src"] == f"playground {sid} #2", "a submitted card is recorded as usual (evidence)")
    check("Akkusativ" in st["mistakes"], "…and its mistakes")
    last = de.recent(1)[0]
    check(last["type"] == "playground" and last.get("src") == f"playground {sid} #2", "its log line names the container")
    check(pg.ingest_record(sid) is None, "the Learner Mind doesn't learn from the container as a session (the conversation covers it)")
    check(bool(raises(lambda: pg.delete(sid), ValueError)) and bool(raises(lambda: pg.end(sid), ValueError)), "the container can't be deleted or ended")
    rows = de.done_today(de.state(), de.cards())["rows"]
    check(any(r.get("title") == "Tandem" and sid in r.get("href", "") for r in rows), "Today's Done today shows the teacher's cards")

    # Playground.new() ends open sessions, never a container (one with 2+ cards, the case new() ends).
    pg.add_card(sid, dict(lesson))
    new = pg.new({})
    check(pg.session(sid)["status"] == "open" and new["id"] != sid, "Playground.new() never ends the container")
    other = pg.new({})
    check(pg.session(new["id"])["status"] == "open" and other["id"] in [s["id"] for s in pg.sessions()], "(the Playground's own sessions are as before)")

    pg.submit(sid, 3, {"summary": "read"})  # (a card left open past midnight stays the one in play: finished first)
    day.go(1)
    sid2 = ag.add_card(dict(lesson))["sid"]
    check(sid2 != sid and sid2 == "ag-" + day.d.strftime("%Y%m%d") and ag.data()["container"] == sid2, "a new container each local day")
    day.go(-1)


# ----------------------------------------------------------------------------- context sections

def context(tmp, A, day):
    prog = tmp / "x1"
    de = api(prog)
    ag = de.agentic
    coach = ag.coach()
    de.post("ag/enter", {})
    ag.apply_plan([{"op": "scratch", "text": "Watch the endings."}, {"op": "remind", "text": "Today's", "on": day.d.isoformat()}])
    page = {"page": {"route": "unit"}, "course": {"x": 1}}
    block, kind, sent, gone, h = coach.context_block(page, "Unit", "", {}, "", session="s1")
    check(kind == "full" and sent[:8] == ["today", "now", "course", "open_card", "tasks", "timeline", "scratchpad", "reviews"],
          f"server sections first, in order ({sent})")
    check("page_course" in sent and "page" in sent, "a page section named like a server one is kept apart (page_course)")
    check("since_last_time" not in sent and "recent_chat" not in sent and "none open today" in block,
          "transient sections with nothing to say are left out; the plan's say there's nothing")
    check("Watch the endings." in block and "due today" in block and "weekday" in block, "the scratchpad, due reminders and today are in the block")
    block2, kind2, sent2, _, h2 = coach.context_block(page, "Unit", "", h, "", session="s1")
    check(kind2 == "unchanged" and "unchanged" in block2, "nothing changed: one short line (hashed like the page's)")
    ag.apply_plan([{"op": "scratch", "text": "New note."}])
    block3, kind3, sent3, _, h3 = coach.context_block(page, "Unit", "", h2, "", session="s1")
    check(kind3 == "changes" and sent3 == ["scratchpad"] and "New note." in block3, "only what changed is sent")
    _, kind4, sent4, _, _ = coach.context_block(page, "Unit", "", {}, "", session="s1")
    check(kind4 == "full" and "course" in sent4, "after a compaction (no hashes): all of it again")

    # since_last_time: what happened since the teacher's last turn, then not again.
    coach.on_turn("ag:t", "user", "Hallo!", None)
    _, _, sent5, gone5, h5 = coach.context_block(page, "Unit", "", h3, "", session="s1")
    check("since_last_time" not in sent5, "right after a turn, nothing has happened since")
    de.post(f"unit/{UID}/step", {"step": "words", "end": True})
    logline(de, "levels", "levelled 3 cards")
    logline(de, "playground", "Card · exercises", src=f"playground ag-{day.d:%Y%m%d} #1")
    block6, kind6, sent6, gone6, h6 = coach.context_block(page, "Unit", "", h5, "", session="s1")
    check("since_last_time" in sent6 and re.search(rf"Words, .*\({UID}\): done", block6), "since_last_time: their work since the last turn")
    check("levelled" not in block6 and "Card · exercises" not in block6, "…not housekeeping, nor the teacher's own cards")
    coach.on_turn("ag:t", "user", "Weiter.", None)
    block7, kind7, sent7, gone7, h7 = coach.context_block(page, "Unit", "", h6, "", session="s1")
    check("since_last_time" not in sent7 and "since last time" not in block7 and not gone7, "seen once: gone, without a \"no longer on screen\" line")
    check("since_last_time" not in h7, "…and dropped from the hashes")
    logline(de, "check", f"{UID}: 85% · passed", ts=time.time() + 1)
    upto = ag.report(ag.data()["seen"]["ts"])["upto"]
    check(upto > 0, "(a report covers it)")
    _, _, sent8, _, _ = coach.context_block(page, "Unit", "", h7, "", session="s1")
    check("since_last_time" in sent8, "a report fetched but never sent moves nothing")
    b8, _, sent8, _, _ = coach.context_block({**page, "reported_upto": upto}, "Unit", "", h7, "", session="s1")
    check("since_last_time" not in sent8 and "reported_upto" not in sent8 and "reported_upto" not in b8,
          "work an [App] report already told isn't told again (the message carries reported_upto, never a section)")
    seen = ag.data()["seen"]
    away = day.d - dt.timedelta(days=3)  # (noon of the frozen day three days back: the same gap whenever the run is)
    ag._mutate(lambda d: d["seen"].update(ts=dt.datetime.combine(away, dt.time(12)).timestamp(), day=away.isoformat()))
    block9, _, _, _, _ = coach.context_block(page, "Unit", "", {}, "", session="s1")
    check("3 days since your last turn" in block9, "days away are in since_last_time")
    ag._mutate(lambda d: d.update(seen=seen))

    # Sections that changed state.
    ag._mutate(lambda d: d["seen"]["states"].update({UID: {**d["seen"]["states"][UID], "read": "open"}}))
    de.post(f"unit/{UID}/step", {"step": "read"})
    block10, _, _, _, _ = coach.context_block(page, "Unit", "", {}, "", session="s1")
    check(f"{UID} read: open → ready" in block10, "since_last_time names sections whose state changed")

    # recent_chat: only for a lost session (none yet, but the log has turns).
    coach.on_turn("ag:t", "assistant", "Gut! ```plan\n{\"ops\": [{\"op\": \"scratch\", \"text\": \"SECRET\"}]}\n``` Weiter so.", None)
    coach.on_turn("ag:t", "assistant", "Gut!\n\n[write_notes: Notes saved]\n\n[give_card refused]\n\nJetzt die Wörter.", None)
    b_lost, _, sent_lost, _, _ = coach.context_block(page, "Unit", "", {}, "", session=None)
    check("recent_chat" in sent_lost and "Jetzt die Wörter." in b_lost and "Weiter." in b_lost, "a lost session: recent_chat carries the last turns")
    check("[write_notes: Notes saved]" in b_lost and "[give_card refused]" in b_lost, "…with what the teacher did (its tool lines)")
    check("SECRET" not in b_lost and "[plan block]" in b_lost, "…and an older log's blocks as one word each, without their content")
    _, _, sent_ok, _, _ = coach.context_block(page, "Unit", "", {}, "", session="s1")
    check("recent_chat" not in sent_ok, "a live session: no recent_chat")
    fresh = api(tmp / "x2")
    _, _, sent_new, _, _ = fresh.agentic.coach().context_block(page, "Unit", "", {}, "", session=None)
    check("recent_chat" not in sent_new, "a first conversation (an empty log): no recent_chat")

    # The cap: 14000 for the Coach; the tutor's stays 8000.
    # (each page section has its own cap, A.PAGE_CAP and A.PAGE_BIG_CAP: only several texts being worked on reach 14000)
    big = {k: "Wort " * 1000 for k in ("text", "draft", "block", "content", "sheet", "says")}
    b, _, _, _, _ = coach.context_block(big, "Unit", "", {}, "", session="s1")
    check(len(b) <= A.CONTEXT_CAP + 300 and len(b) > 9000 and "(cut)" in b, f"the Coach's block is capped at {A.CONTEXT_CAP} ({len(b)})")
    check("Didn't fit this time: " in b and "says (they come with the next message" in b, f"…and it ends saying what didn't fit (critic 148) ({b[-200:]!r})")
    b, _, _, _, _ = de.context_block({"page": {"text": "Wort " * 5000}}, "Unit", "", {}, "")
    check(len(b) <= 8000 + 60, f"the tutor's cap is unchanged ({len(b)})")
    # A since_last_time past its cap isn't cut and lost (tandem-context:2): its last lines wait for the next message, which
    # brings them first; the sections that come once always fit, so "Didn't fit" (they come next time) is true of all.
    check(A.PAGE_BIG_CAP + A.SINCE_CAP + A.RECAP_CHARS + 1000 <= A.CONTEXT_CAP
          and list(A.SECTION_ORDER[:5]) == ["today", "now", "since_last_time", "missed_chat", "recent_chat"],
          "exam_mode, since_last_time and a recap at their caps fit in the block, before everything else")
    real_since = ag._since
    work = [f"Mon 10:{i:02d}: Grammar exercise {i}, " + "ein langer Satz " * 12 for i in range(30)]
    ag._since = lambda st, data, held: {"their_work": list(work), "where_they_stand": [f"A1 unit {i} (a1-{i:02d}): words open; " + "grammar open, 40% of 80%; " * 20 for i in range(2, 9)]}
    b1, _, sent1, _, _ = coach.context_block(page, "Unit", "", {}, "", session="s1")
    s1 = b1[b1.find("since last time:"):b1.find("\ncourse:")]
    coach.on_turn("ag:t", "user", "erst", None)
    ag._coach = None  # (review2 F8: the app restarts before the next message; what didn't fit is kept in the store)
    coach = ag.coach()
    ag._since = lambda st, data, held: {"where_they_stand": ["A1 unit 8 (a1-08): words ready"]}
    b2, _, _, _, _ = coach.context_block(page, "Unit", "", {}, "", session="s1")
    coach.on_turn("ag:t", "user", "zweit", None)
    ag._since = lambda st, data, held: {}
    b3, _, sent3, _, _ = coach.context_block(page, "Unit", "", {}, "", session="s1")
    ag._since = real_since
    told = [w[:15] for w in work if w[:15] in b1 or w[:15] in b2]
    check("since_last_time" in sent1 and len(s1) <= A.SINCE_CAP and "didn't fit: they come with the next message" in s1
          and "(cut)" not in b1 and "Mon 10:00" in s1 and "Mon 10:29" not in s1,
          f"a since_last_time past its cap: its first lines go, the rest named as coming with the next message ({len(s1)})")
    check(len(told) == 30 and "Mon 10:29" in b2 and not any(w[:15] in b1 and w[:15] in b2 for w in work)
          and "a1-08): words open" not in b1 + b2 and "a1-08): words ready" in b2 and "a1-07): words open" in b2 and "since_last_time" not in sent3,
          f"…the next message brings them first, also after a restart, none twice, a unit's newer standing in place of its older; then nothing is left ({len(told)})")
    ag._mutate(lambda d: d.__setitem__("since_rest", {"their_work": "a hand edit", "where_they_stand": ["A1 unit 3 (a1-03): words ready"]}))
    check(coach._since_rest == {"where_they_stand": ["A1 unit 3 (a1-03): words ready"]},
          f"…kept in the plan store, where a hand edit that isn't a list of lines is left out ({coach._since_rest})")
    coach._since_rest = {}
    b, kind_off, _, _, _ = coach.context_block(None, "Unit", "", {}, "", session="s1")
    check("course" in b and kind_off == "full", "page context switched off: the server's sections still go")


def context_more(tmp, A, day):
    """The sections at their edges: past the cap, with nothing to say, across midnight, from two servers, and the
    teacher's tool lines in the log."""
    import tutor_base as TB
    # Past the cap: a running test first; the due list capped; what was cut goes again with the next message.
    de = api(tmp / "xc1")
    ag = de.agentic
    coach = ag.coach()
    de.post("ag/enter", {})
    for k in range(5):
        ag.apply_plan([{"op": "remind", "text": f"Due {k}-{i} " + "x" * 200, "on": day.d.isoformat()} for i in range(12)])
    ag._mutate(lambda d: [x.update(notes=[{"ts": time.time(), "text": f"note {j} " + "y" * 190, "key": None} for j in range(3)])
                          for x in d["timeline"]])
    due = ag.sections()["timeline"]["due"]
    check(len(due) == A.DUE_SHOWN + 1 and due[-1].startswith("+50 more due"), f"60 due reminders: the first {A.DUE_SHOWN} listed, the rest counted ({due[-1][:20]})")
    exam = "A practice test is running: no hints, no answers."
    alone = len(coach.context_block({"exam_mode": exam}, "Test", "", {}, "", session="s1")[0])
    # (too much with the rest, not alone: texts being read, each within its own cap, A.PAGE_BIG_CAP)
    page = {"exam_mode": exam, **{k: "Wort " * (A.PAGE_BIG_CAP // 5) for k in ("text", "draft", "block", "content", "sheet")}}
    b, _, sent, _, h = coach.context_block(page, "Test", "", {}, "", session="s1")
    check(exam in b.split("(cut)")[0] and b.index(exam) < b.index("today"), "a running test's exam_mode comes first, never past the cap")
    check("sheet" not in sent and "sheet" not in h, "a section the cap cut isn't sent, nor hashed")
    _, kind2, sent2, _, _ = coach.context_block(page, "Test", "", h, "", session="s1")
    check(kind2 == "changes" and "sheet" in sent2, "…so it goes again with the next message")
    secs = {"a": "a" * 50, "b": "b" * 100, "c": "c" * 30}
    block, _, sent, _, h = TB.context_block(secs, "here", "", {}, cap=120)
    check(sent == ["a"] and set(h) == {"a"} and "(cut)" in block, f"tutor_base: only the sections that fit whole are sent and hashed ({sent})")
    _, _, _, _, h2 = TB.context_block(secs, "here", "", {"a": "x", "b": "OLDB", "c": "OLDC"}, cap=120)
    check(h2["b"] == "OLDB" and h2["c"] == "OLDC", "…a cut one keeps its old hash")
    block, kind, sent, gone, h = TB.context_block(secs, "here", "", {})
    check(sent == ["a", "b", "c"] and set(h) == set(secs) and "(cut)" not in block and kind == "full", "…under the cap, as before")

    # Nothing to say is said: the plan's sections are always sent, and none ever reads "no longer on screen".
    de = api(tmp / "xc2")
    de.post("settings", {"auto_cards": False})
    ag = de.agentic
    coach = ag.coach()
    de.post("ag/enter", {})
    sec = ag.sections()
    check(sec.get("tasks") == "none open today" and sec.get("timeline") == "nothing due or waiting" and sec.get("scratchpad") == "empty"
          and sec.get("open_card", "").startswith("none") and sec.get("reviews") in ("none due", "couldn't be counted this time"),
          f"with nothing open: tasks, timeline, open_card, scratchpad and reviews say so ({sec.get('reviews')})")
    _, _, sent, _, h = coach.context_block({"page": "x"}, "P", "", {}, "", session="s1")
    check(all(k in sent for k in ("tasks", "timeline", "open_card", "scratchpad", "reviews")), "…and are sent")
    sid = ag.add_card({"type": "lesson", "title": "sein", "level": "A1", "body": "ich bin"})["sid"]
    _, _, _, _, h = coach.context_block({"page": "x"}, "P", "", h, "", session="s1")
    de.playground.submit(sid, 1, {"summary": "read"})
    b, _, sent, gone, _ = coach.context_block({"page": "x"}, "P", "", h, "", session="s1")
    check("open_card" in sent and gone == [] and "No longer on screen" not in b, "a card submitted: open_card says none, never \"no longer on screen\"")

    # Tandem's panel (teacher-mode.js tandemContext): the card on stage, first among the page's sections and after the
    # server's, cut to its length; no line about something "closed" any more (going on from a card is never that), and
    # an older window's "closed" going isn't "no longer on screen".
    panel = 'card 2 of today on stage: your card "den, einen".'
    page = {"page": "Eszett Tandem: the canvas", "canvas": "1. exercises · den", "panel": panel}
    b, _, sent, _, h = coach.context_block(page, "Card 2", "", {}, "", session="s1")
    order = [b.find(x) for x in ("reviews:", "panel:", "page:", "canvas:")]
    check(all(i >= 0 for i in order) and order == sorted(order), f"the panel line comes after the server's sections and before the page's own ({order})")
    check(panel in b and "panel" in sent and list(A.PAGE_FIRST) == ["panel"], "…whole, and sent; the panel's line is the page's only first line")
    _, _, sent2, _, h2 = coach.context_block(page, "Card 2", "", h, "", session="s1")
    check("panel" not in sent2, "…once: the same card on stage again is unchanged")
    b3, _, sent3, gone3, _ = coach.context_block({**page, "panel": "closed: the chat alone."}, "Nothing open", "", {**h2, "closed": "x"}, "", session="s1")
    check("panel" in sent3 and "closed" not in gone3 and "No longer on screen: closed" not in b3, "…a change of stage is sent; an old window's closed going isn't \"no longer on screen\"")
    b4, _, _, _, _ = coach.context_block({"page": "x", "panel": "p" * 5000, "stage_scope": "nope:"}, "P", "", {}, "", session="s1")
    check("p" * A.PAGE_FIRST["panel"] in b4 and "p" * (A.PAGE_FIRST["panel"] + 1) not in b4 and "stage_scope" not in b4,
          "…a panel line from the page is cut to its length, and the card's page (stage_scope) is never a section")

    # Across midnight: a chat that goes on isn't days away.
    de = api(tmp / "xc3")
    ag = de.agentic
    de.post("ag/enter", {})
    d0, real_now = day.d, A._now
    at = lambda d, h, m: dt.datetime.combine(d, dt.time(h, m)).timestamp()
    try:
        A._now = lambda: at(d0, 0, 3)
        ag._mutate(lambda d: d["seen"].update(ts=at(d0 - dt.timedelta(days=1), 23, 58), day=(d0 - dt.timedelta(days=1)).isoformat()))
        check("away" not in (ag.sections().get("since_last_time") or {}), "3 minutes across midnight: not a day away")
        ag._mutate(lambda d: d["seen"].update(ts=at(d0 - dt.timedelta(days=1), 17, 0)))
        away = (ag.sections().get("since_last_time") or {}).get("away") or ""
        check(away.startswith("1 day since your last turn"), f"7 hours, yesterday: a day away ({away})")
    finally:
        A._now = real_now

    # Two servers, one conversation: each teacher hears the work and the turns that went to the other since its own turn.
    prog = tmp / "xc4"
    a, b = api(prog).agentic, api(prog).agentic
    a.de.post("ag/enter", {})
    a.seen_turn()
    a._my_ts -= 10  # (its turn 10 s ago, their step 5 s ago: then the other server's turn)
    a._mutate(lambda d: d["seen"].update(ts=d["seen"]["ts"] - 10))
    logline(a.de, "step", f"{UID} · write", ts=a._my_ts + 5, end=True)
    b.append_turn("user", "hi")
    b.seen_turn()
    b.append_turn("assistant", "B says hallo")
    sa, sb = a.sections(session=True), b.sections(session=True)
    work = " ".join((sa.get("since_last_time") or {}).get("their_work") or [])
    check(f"({UID}): done" in work and "B says hallo" in str(sa.get("missed_chat")),
          f"two servers: one hears the work since its own turn, and the turns it missed ({work}, {' '.join(str(sa.get('missed_chat')).split())[:60]})")
    check("missed_chat" not in sb, "…the other, which had them, gets no missed_chat")

    # The teacher's tool lines: in the log and the recap, not in "Earlier messages".
    de = api(tmp / "xc5")
    ag = de.agentic
    ag.append_turn("user", "Grammatik?")
    ag.append_turn("assistant", "Here is unit 1's grammar.\n\n[open_page: Opened: Hallo! · Grammar]\n\n[give_card refused: card 2 is open]\n\nGo on.")
    check(ag.chat_page()["turns"][-1]["text"] == "Here is unit 1's grammar.\n\nGo on.", "Earlier messages: the words without the tool lines")
    rc = str(ag.sections(session=False).get("recent_chat"))
    check("[open_page: Opened: Hallo! · Grammar]" in rc and "[give_card refused: card 2 is open]" in rc, "recent_chat keeps what the teacher did")


# ----------------------------------------------------------------------------- report and the conversation's log

def report_and_chat(tmp, A, day):
    prog = tmp / "r1"
    de = api(prog)
    ag = de.agentic
    de.post("ag/enter", {})
    t0 = time.time() - 1
    status, out = de.get("ag/report", {"after": str(t0)})
    check(status == 200 and out == {"text": "", "upto": t0, "receipts": []}, "nothing finished: empty text")
    de.post(f"unit/{UID}/step", {"step": "read", "end": True})
    logline(de, "levels", "levelled 3 cards")
    logline(de, "playground", "Teacher's card · lesson", src="playground ag-x #1")
    logline(de, "tests", "added pack-1")
    with open(prog / "reviews.jsonl", "a") as f:
        for g in (3, 1, 3):
            f.write(json.dumps({"ts": time.time(), "id": "w:x", "grade": g}) + "\n")
    check(de.get("ag/report", {"after": str(t0)})[1]["text"] == "", "practice alone (a step marked done, review answers): no report")
    logline(de, "check", f"{UID}: 85% · passed")
    out = de.get("ag/report", {"after": str(t0)})[1]
    text = out["text"]
    check(text.startswith("[App] ") and re.search(rf"Check, .*\({UID}\): 85%, passed\.", text), "a report: each submission with what it was")
    check("review answer" not in text and "Read and listen" not in text and "Also since" not in text,
          "…without the practice on the way, which waits for a submission or the next message")
    check([r["kind"] for r in out["receipts"]] == ["check"] and out["receipts"][0]["href"] == f"#/de/unit/{UID}/check",
          f"…one receipt, for the check, that opens it ({out['receipts']})")
    check("levelled" not in text and "Teacher's card" not in text and "pack-1" not in text, "…not housekeeping, not the teacher's own cards (the canvas reports those)")
    check("Where it stands now" not in text and "read done" not in text, "…without the current unit's whole standing, which course carries (R45)")
    check(out["upto"] > t0, "upto: where the next report starts")
    check(de.get("ag/report", {"after": str(out["upto"])})[1]["text"] == "", "the next report starts after it")
    check(bool(raises(lambda: de.get("ag/report", {"after": "soon"}), ValueError)), "a bad after is an error (400)")

    # The log: every turn, and its pages for "Earlier messages".
    coach = ag.coach()
    for i in range(60):
        coach.on_turn("ag:t", "user", f"Frage {i}", "app" if i == 0 else None)
        coach.on_turn("ag:t", "assistant", f"Antwort {i}", None)
    rows = ag.chat_turns()
    check(len(rows) == 120 and rows[0] == {**rows[0], "role": "user", "text": "Frage 0", "origin": "app"} and set(rows[0]) == {"ts", "role", "text", "origin", "srv"},
          "chat.jsonl: {ts, role, text, origin, srv} per turn")
    status, page = de.get("ag/chat", {})
    check(status == 200 and [t["n"] for t in page["turns"]] == list(range(70, 120)) and page["more"] and page["total"] == 120, "ag/chat: the latest 50 by default")
    page = de.get("ag/chat", {"before": "70", "limit": "50"})[1]
    check([t["n"] for t in page["turns"]] == list(range(20, 70)) and page["more"], "ag/chat?before=70: the 50 before")
    page = de.get("ag/chat", {"before": "20"})[1]
    check([t["n"] for t in page["turns"]] == list(range(0, 20)) and not page["more"], "…down to the first")
    check(len(de.get("ag/chat", {"limit": "1000"})[1]["turns"]) == 120 and len(de.get("ag/chat", {"limit": "0"})[1]["turns"]) == 1, "the limit is kept in bounds")
    with open(ag.chat_path, "ab") as f:
        f.write(b'{"ts": 1, "role": "user", "te')  # (a crash mid-append)
    coach.on_turn("ag:t", "user", "Nach dem Absturz", None)
    check(ag.chat_turns()[-1]["text"] == "Nach dem Absturz" and len(ag.chat_turns()) == 121, "a torn last line: the next turn starts on its own line")
    check(de.get("ag/nothing", {})[0] == 404 and de.post("ag/nothing", {})[0] == 404, "unknown ag/ routes: 404")


# ----------------------------------------------------------------------------- privacy

class Spawned(Exception):
    pass


def privacy(tmp, A, fake):
    import assistant as AS
    import claude_json
    import mind as M
    from profiles import Profiles
    import tutor_base
    profiles = Profiles(ROOT, Hub(), tutor_module=tutor_base)  # (on DEUTSCH_PROGRESS: run() points it at tmp/pv)
    de = profiles.api(None)
    pid = de.profile["id"]
    deny = A.deny_rules(de.prog)
    check(any(r.endswith("/agentic/**)") and r.startswith("Read(/") for r in deny) and len(deny) >= 1, f"the deny rule names the private folder ({deny})")
    check(set(deny) == set(de.tutor.deny_rules()) and any(r.startswith(f"Read(/{de.prog}/") for r in de.tutor.read_rules()), "the tutor's allow covers the progress folder, its deny the plan")

    # Each process's arguments (assistant.py _spawn), captured instead of started.
    cmds = {}

    def popen(cmd, **kw):
        cmds[thread] = cmd
        raise Spawned()
    import deutsch
    a = AS.Assistant(Hub(), None, str(tmp / "pv-threads.json"), profiles={"de": profiles, "pg": profiles, "ag": profiles})
    a.claude = "claude"
    real, real_pinned = AS.subprocess.Popen, deutsch._pinned_settings
    AS.subprocess.Popen = popen
    deutsch._pinned_settings = lambda module: None  # (the user's own sign-in isn't read for this)
    try:
        sid = de.playground.new({})["id"]
        for thread in ("de", f"pg:{pid}:{sid}", f"ag:{pid}"):
            a._enter(thread)
            try:
                a._spawn()
            except Spawned:
                pass
    finally:
        AS.subprocess.Popen, deutsch._pinned_settings = real, real_pinned
        a._enter("main")

    def arg(cmd, flag):
        return cmd[cmd.index(flag) + 1] if flag in cmd else ""
    for thread in ("de", f"pg:{pid}:{sid}"):
        check(set(arg(cmds[thread], "--disallowedTools").split(",")) == set(deny) and f"Read(/{de.prog}/**)" in arg(cmds[thread], "--allowedTools"),
              f"{thread.split(':')[0]}: the progress folder allowed, the private plan denied")
    ag_cmd = cmds[f"ag:{pid}"]
    check(set(arg(ag_cmd, "--disallowedTools").split(",")) == set(A._profiles_rules(de.prog)) and f"Read(/{de.prog}/**)" in arg(ag_cmd, "--allowedTools"),
          "the Coach may read the plan (denied only other learners' folders and the trash)")
    check(not (tmp / "nowhere" / "profiles").exists() and len(A._profiles_rules(tmp / "nowhere")) == 2,
          "the profiles/ deny is there before the folder is (a process started before the first reset keeps its rules)")
    import fnmatch
    legacy = tmp / "pv-legacy"  # (the legacy layout: the first learner's folder is the base, other learners and the trash inside)
    (legacy / "profiles" / ".trash").mkdir(parents=True)
    rules = A.deny_rules(legacy)
    inside = [legacy / "profiles" / ".trash" / "tandem-t-x" / "agentic" / "chat.jsonl", legacy / "profiles" / "p-2" / "agentic" / "plan.json"]
    check(f"Read(/{legacy}/profiles/**)" in rules and f"Read(/{legacy.resolve()}/profiles/**)" in rules
          and all(any(fnmatch.fnmatch(str(f), r[len("Read(/"):-1]) for r in rules) for f in inside),
          "every other process: other learners' folders and the trash inside the folder are denied (both spellings)")
    check(set(A._profiles_rules(de.prog)) <= set(deny) and set(A._profiles_rules(de.prog)) == set(de.agentic.coach().tutor.deny_rules()),
          "…the tutor's too; the Coach's deny is only that")
    check(not any(r.startswith("Skill(") for r in arg(ag_cmd, "--allowedTools").split(",")) and arg(ag_cmd, "--tools") == AS.TOOLS,
          "the Coach has the Playground teacher's tools (no explainer skill)")

    # claude_json.ask passes a deny on; the Learner Mind's calls carry it.
    seen = {}

    def run(cmd, **kw):
        seen["cmd"] = cmd
        return type("Done", (), {"stdout": json.dumps({"structured_output": {}}), "stderr": "", "returncode": 0})()
    import importlib
    import subprocess
    real_run = subprocess.run
    importlib.reload(claude_json)  # (its real ask, not the stub; put back below)
    subprocess.run, claude_json.CLAUDE = run, "claude"
    try:
        claude_json.ask("q", {"type": "object"}, "s", tools=("Read",), allow=["Read(//x/**)"], deny=deny)
        cmd = seen["cmd"]
        check(arg(cmd, "--disallowedTools") == ",".join(deny) and arg(cmd, "--allowedTools") == "Read(//x/**)", "claude_json.ask: --disallowedTools from deny")
        claude_json.ask("q", {"type": "object"}, "s")
        check("--disallowedTools" not in seen["cmd"], "…and none without")
    finally:
        subprocess.run = real_run
        importlib.reload(claude_json)
        claude_json.ask = fake
    check(de.mind._deny_rules() == deny, "the Learner Mind's maintainer denies the plan")

    # The mind's ingest of the Teacher-mode conversation: plan blocks left out, "[App]" is the app's.
    cfg = tmp / "claude-config"
    os.environ["CLAUDE_CONFIG_DIR"] = str(cfg)
    sess = "0b5c7a1e-1111-2222-3333-444455556666"
    folder = cfg / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(de.cwd))
    folder.mkdir(parents=True)
    lines = [{"type": "user", "message": {"role": "user", "content": "<app-context>\nwhere: Today\n</app-context>\n\nIch möchte heute sprechen."}},
             {"type": "assistant", "message": {"content": [{"type": "text", "text": "Gut, wir sprechen!\n```plan\n{\"ops\": [{\"op\": \"scratch\", \"text\": \"PRIVATE-NOTE\"}]}\n```\n```show\n{\"href\": \"#/de/speak\"}\n```"}]}},
             # (the tools' era: the plan goes through tool calls, and a Read's result comes back in a user line)
             {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "tu1", "name": "mcp__tandem__write_notes", "input": {"text": "SCRATCH-SECRET"}},
                                                           {"type": "tool_use", "id": "tu2", "name": "Read", "input": {"file_path": "x"}}]}},
             {"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "tu1", "content": "Notes saved"},
                                                                      {"type": "tool_result", "tool_use_id": "tu2", "content": [{"type": "text", "text": "FILE-CONTENTS"}]}]}},
             {"type": "user", "message": {"role": "user", "content": "[App] The learner finished:\n- Speaking: Im Café · 6 min"}},
             {"type": "assistant", "message": {"content": [{"type": "text", "text": "Super gemacht."}]}}]
    (folder / f"{sess}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    profiles.chat_left(f"ag:{pid}", sess)
    jobs = [j for j in de.mind.jobs() if j.get("ref") == f"chat:ag:{pid}@{sess}"]
    check(len(jobs) == 1, "a paused Teacher-mode conversation queues the Learner Mind's chat ingest")
    fake.calls.clear()

    def due(q):
        for j in q["jobs"]:
            if j["state"] == "queued":
                j["next_at"] = 0
    for _ in range(4):  # (decay first, then the ingest)
        de.mind._queue(due)
        de.mind._step()
    prompts = [c for c in fake.calls if "Ich möchte heute sprechen" in c["prompt"]]
    check(prompts and "PRIVATE-NOTE" not in prompts[0]["prompt"] and "Super gemacht" in prompts[0]["prompt"], "the mind's ingest leaves the plan blocks out")
    check(prompts and "Tandem chat" in prompts[0]["prompt"] and set(prompts[0].get("deny") or ()) == set(deny), "…labelled as Teacher mode's, its Claude call denied the plan")
    turns = de.mind._turns(sess, private=True)
    check(any(who == "APP" and t.startswith("[App] The learner finished") for who, t in turns), "\"[App]\" messages are the app's, not the learner's")
    check(not any("SCRATCH-SECRET" in t or "FILE-CONTENTS" in t for _, t in turns) and prompts
          and "SCRATCH-SECRET" not in prompts[0]["prompt"] and "FILE-CONTENTS" not in prompts[0]["prompt"],
          "…the teacher's tool calls (its plan) and a file it read stay out of the ingest")
    check(any("PRIVATE-NOTE" in t for _, t in de.mind._turns(sess)), "(a tutor's chat is read as before)")
    os.environ.pop("CLAUDE_CONFIG_DIR")


def transcript(de, cfg, sess, turns):
    """A Claude Code transcript for de's folder: turns are (role, content), content a string or a list of blocks."""
    folder = cfg / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(de.prog))
    folder.mkdir(parents=True, exist_ok=True)
    lines = [{"type": r, "message": {"role": r, "content": c}} for r, c in turns]
    (folder / f"{sess}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")


def mind_more(tmp, A, fake):
    """What the Learner Mind learns from Tandem: the app's card reports between typed messages, a long stretch in
    chunks, the teacher's remember calls (noted once), and where its memories come from; and the answers that tell
    the teacher something happened."""
    cfg = tmp / "mm-config"
    old_cfg = os.environ.get("CLAUDE_CONFIG_DIR")
    os.environ["CLAUDE_CONFIG_DIR"] = str(cfg)
    try:
        de = api(tmp / "mm1")
        mind = de.mind
        rec = lambda thread, sess: mind._rec_chat(f"{thread}@{sess}", {"data": {"session": sess}})
        learn = lambda r: mind._mutate(lambda d: d.setdefault("chat_marks", {}).update({r["mark"][0]: r["mark"][1]}), "process:ingest", "ingest")
        text = lambda s: [{"type": "text", "text": s}]
        sess = "1b5c7a1e-1111-2222-3333-444455556666"
        talk = [("user", "Hallo, ich bin Anna."), ("assistant", text("Hallo Anna!"))]
        transcript(de, cfg, sess, talk)
        learn(rec("ag:t", sess))
        talk += [("user", "[App] Card 1 (exercises · den, einen) done: 2 of 3. Their errors: ein Kaffee → einen Kaffee"),
                 ("assistant", text("Fast alles richtig."))]
        transcript(de, cfg, sess, talk)
        r = rec("ag:t", sess)
        n = len(mind._turns(sess, private=True))
        check(r and "[App] Card 1" in r["text"] and r["mark"][1].get("t") == n, "a card report with no typed message after it is still learnt from (its mark: a turn index)")
        talk += [("user", "Noch eine Frage."), ("assistant", text("Ja?"))]
        transcript(de, cfg, sess, talk)
        mind._mutate(lambda d: d["chat_marks"].update({f"ag:t@{sess}": {"session": sess, "n": 1}}), "process:ingest", "ingest")
        r = rec("ag:t", sess)
        body = r["text"].split("\n", 1)[1] if r else ""
        check(body.startswith("LEARNER: Noch eine Frage.") and "Hallo, ich bin Anna." not in body,
              "an older mark (n learner messages) starts at the next learner message, as it did")
        sd = "2b5c7a1e-1111-2222-3333-444455556666"
        transcript(de, cfg, sd, talk)
        r = rec("de", sd)
        turns = mind._turns(sd)
        nl = sum(1 for who, _ in turns if who == "LEARNER")
        want = {"ref": "chat:de", "key": f"chat:de@{sd}:{nl}", "label": f"Tutor chat ({nl} new messages)",
                "text": "\n".join(f"{who}: {t}" for who, t in turns)[-mind_rc():], "mark": (f"de@{sd}", {"session": sd, "n": nl})}
        check(r and {**r, "mark": (r["mark"][0], {k: v for k, v in r["mark"][1].items() if k != "at"})} == want, "a tutor's chat: its record as before")

        # A long stretch of card reports: in chunks from where it was learnt, each marked as far as it went.
        sl = "3b5c7a1e-1111-2222-3333-444455556666"
        talk = [("user", "Hallo"), ("assistant", text("Hi"))]
        for i in range(20):
            talk += [("user", f"[App] Card {i + 1} (exercises) done: 3 of 5. Their errors: " + "ein → einen; " * 50), ("assistant", text(f"Weiter {i}"))]
        transcript(de, cfg, sl, talk)
        turns = mind._turns(sl, private=True)
        mind._mutate(lambda d: d["chat_marks"].update({f"ag:t@{sl}": {"session": sl, "t": 2}}), "process:ingest", "ingest")
        r = rec("ag:t", sl)
        lines = r["text"].split("\n")
        end = r["mark"][1].get("t") or 0
        check(lines[1].startswith(f"APP: {turns[2][1][:30]}") and len(r["text"]) <= mind_rc() and 2 < end < len(turns),
              f"a long stretch: its head first, at most {mind_rc()} characters, marked as far as it went ({end} of {len(turns)})")
        learn(r)
        r.get("after", lambda *a: None)(None, None)
        check(any(j.get("ref") == f"chat:ag:t@{sl}" and j["state"] == "queued" for j in mind.jobs()), "…the rest queued after it")
        r2 = rec("ag:t", sl)
        check(r2 and end < len(turns) and r2["text"].split("\n")[1].startswith(f"{turns[end][0]}: {turns[end][1][:30]}"),
              "…the next chunk starts where it stopped")

        # The teacher's remember calls: one line saying what was noted already; its other tools never.
        sr = "4b5c7a1e-1111-2222-3333-444455556666"
        transcript(de, cfg, sr, [("user", "Ich vergesse immer den Akkusativ."),
                                 ("assistant", [{"type": "text", "text": "Das merke ich mir."},
                                                {"type": "tool_use", "id": "u1", "name": "mcp__tandem__remember", "input": {"op": "add", "type": "gap", "text": "Forgets the accusative"}},
                                                {"type": "tool_use", "id": "u2", "name": "mcp__tandem__write_notes", "input": {"text": "SCRATCH-SECRET"}}]),
                                 ("user", [{"type": "tool_result", "tool_use_id": "u1", "content": "Noted: Forgets the accusative"}])])
        tt = mind._turns(sr, private=True)
        check(any(who == "TUTOR" and '(already noted: gap "Forgets the accusative")' in t for who, t in tt) and "SCRATCH-SECRET" not in json.dumps(tt),
              "the teacher's remember call: a line saying it was noted already (its other tools left out)")
        r = rec("ag:t", sr)
        check(r and r["text"].startswith('(Lines "(already noted: …)"'), "…and the Tandem record says not to note it again")
        rd = rec("de", sr)
        check(rd and "already noted" not in rd["text"] and "SCRATCH-SECRET" not in rd["text"], "a tutor's chat: neither")
    finally:
        if old_cfg is None:
            os.environ.pop("CLAUDE_CONFIG_DIR", None)
        else:
            os.environ["CLAUDE_CONFIG_DIR"] = old_cfg

    # remember: an asked memory names its id (Undo), says when it was there already; all of it credited to Tandem.
    ag = de.agentic
    r = ag.tool("remember", {"asked": True, "type": "gap", "text": "Mixes up der and den"})
    m = re.fullmatch(r"Remembered: Mixes up der and den \((m[0-9a-f]+)\)", r["text"])
    items = {x["id"]: x for x in mind.data()["items"]}
    check(m and m.group(1) in items and items[m.group(1)]["text"] == "Mixes up der and den", f"remember, asked: the new memory's id for Undo ({r['text']})")
    check(m and any(e.get("src") == "chat:ag:t" for e in items[m.group(1)]["evidence"]), "…credited to Tandem's conversation (chat:ag:t)")
    check(ag.tool("remember", {"asked": True, "type": "gap", "text": "Mixes up der and den"})["text"] == "Already remembered: Mixes up der and den",
          "…the same again: already remembered (nothing for Undo to take away)")
    # (review mind:5, tandem-prompt-tools:5: Memories shows the teacher made it, with Undo; a forget retires, Undo brings it back)
    hist = mind.history(m.group(1)) if m else []
    check(m and items[m.group(1)]["generated"]["by"] == "teacher:tandem" and hist and hist[-1]["by"] == "teacher:tandem" and hist[-1]["before"] is None
          and any(str(v.get("by")).startswith("human:") for v in items[m.group(1)]["verified"]),
          "…its history line and its making are the teacher's (Memories: \"Your teacher in Tandem\", with Undo), still the learner's word")
    r = ag.tool("remember", {"op": "forget", "id": m.group(1) if m else ""})
    x = mind.item(m.group(1)) if m else {}
    h = mind.history(m.group(1))[0] if m else {}
    check(r["text"].startswith("Retired: ") and "can undo it" in r["text"] and x.get("status") == "deprecated" and x.get("reason") == "rejected"
          and h.get("by") == "teacher:tandem" and h.get("op") == "retire" and h["before"]["status"] == "stable" and not h.get("redacted"),
          f"the teacher's forget retires the memory, with a history line that is the teacher's, never deleting it ({r['text']})")
    mind.undo(h.get("hid"))
    check(mind.item(m.group(1))["status"] == "stable" and not mind._blocked(mind.data(), "Mixes up der and den"),
          "…and its Undo on Memories brings it back as it was, unblocked (review2 F5: the forget blocks it)")
    # (review2 F5, F6) While it is forgotten the maintainer can't learn it again; Restore brings a confirmed one back confirmed.
    ag.tool("remember", {"op": "forget", "id": m.group(1) if m else ""})
    check(mind.propose([{"type": "gap", "text": "Mixes up der and den"}], "pg:q", "ingest") == []
          and not any(x["text"] == "Mixes up der and den" and x["status"] != "deprecated" for x in mind.data()["items"]),
          "…a memory the teacher forgot isn't learnt again by the maintainer while it is forgotten (blocked)")
    mind.restore(m.group(1) if m else "")
    x = mind.item(m.group(1)) if m else {}
    check(x.get("status") == "stable" and not mind._blocked(mind.data(), "Mixes up der and den"),
          f"…and Restore under Recently retired brings a memory the learner had confirmed back confirmed, unblocked ({x.get('status')})")
    check(ag.tool("remember", {"op": "forget", "id": "mnothing"})["isError"], "…a forget of no such memory is refused")
    check(ag.tool("remember", {"type": "works", "text": "Short cards"})["text"] == "Noted: Short cards", "a note: noted")
    de.post("action/remember", {"type": "goal", "text": "B1 by June"})
    x = next(x for x in mind.data()["items"] if x["text"] == "B1 by June")
    check(any(e.get("src") == "chat" for e in x["evidence"]), "a memory from a tutor's chat is credited as before (chat)")

    # Review and Vocabulary answers tell an open Tandem page (de.activity), without a log line; the report counts them.
    hub = Hub()
    de = api(tmp / "mm2", hub=hub)
    lines = lambda: (de.prog / "log.jsonl").read_text().count("\n") if (de.prog / "log.jsonl").exists() else 0
    n0 = lines()
    de.log_review({"id": "w:x"}, 3, "review", {})
    key = next(iter(de.vocab_catalog()["entries"]))
    de.post("vocab/answer", {"key": key, "singular": "zzz", "plural": "zzz"})
    kinds = [(d["type"], d["profile"], isinstance(d["ts"], float)) for e, d in hub.events if e == "de.activity"]
    check(kinds == [("review", "t", True), ("vocab", "t", True)] and lines() == n0
          and all(d.get("signal") == "progress" for e, d in hub.events if e == "de.activity"),
          f"a review answer and a vocabulary answer publish de.activity (no log line) ({kinds})")
    t0 = time.time() - 10
    (de.prog / "vocab.json").write_text(json.dumps({"words": {"k1": [{"t": t0 + 1, "s": 2, "word": 1}],
                                                              "k2": [{"t": t0 + 2, "s": 3, "word": 1, "article": 0}]}}))
    out = de.agentic.report(t0)
    check(out["text"] == "" and out["upto"] == t0, f"vocabulary answers alone are progress: no report ({out['text'][:80]!r})")
    de.post("sitting", {"what": "vocab", "n": 2, "wrong": 1, "secs": 95, "href": "#/de/vocab"})
    check(de.agentic.report(t0)["text"] == "", "the exercise's end: no report by itself")
    out = de.agentic.handin("vocab")
    check(re.search(r"Vocabulary: 2 answers, 1 wrong: articles 1; the sitting reached its end\.", out["text"]) and "(active 2 min)" in out["text"] and out["upto"] >= t0 + 2
          and out["receipts"][0]["title"] == "Vocabulary", f"the exercise submitted: its answers and its end ({out['text'][:120]!r})")


# ----------------------------------------------------------------------------- reports: only real completions

def completions(tmp, A, day, fake):
    """The one table (Agentic.ACTIVITY): every kind the app logs is in it; practice on a page sends nothing by itself,
    however far the learner gets (a set or a batch finished, a sitting ended, a section crossing its bar); the learner's
    Submit sends that page's work once, with one receipt and the section's state; what they never submit goes with
    their next message, seen in passing, and isn't repeated after a later submission; a submission (a Check, a writing
    task's feedback, a conversation ended, a test part) still reports itself once; a card's conversation is the card's;
    durations are active time, or nothing."""
    import assistant
    app_dir = HERE.parent / "app"
    kinds = set()
    for f in app_dir.glob("*.py"):
        kinds |= set(re.findall(r'\b(?:self|de|self\.de)\.log\("([\w-]+)"', f.read_text(encoding="utf-8")))
    missing = sorted(k for k in kinds | {"review", "vocab", "answer", "sitting"} if k not in A.Agentic.ACTIVITY)
    check(len(kinds) >= 15 and not missing, f"ACTIVITY classes every kind the app logs ({len(kinds)} kinds; missing: {missing})")
    cls = A.Agentic.activity_class
    got = [cls({"type": "words", "detail": "x"}), cls({"type": "words", "end": True}), cls({"type": "step", "detail": f"{UID} · grammar"}),
           cls({"type": "step", "detail": f"{UID} · words", "end": True}), cls({"type": "step", "detail": f"{UID} · read", "end": True}),
           cls({"type": "step", "detail": f"{UID} · sounds", "end": True}), cls({"type": "step", "detail": f"{UID} · write", "end": True}),
           cls({"type": "sitting"}), cls({"type": "check", "detail": f"mixed review after {UID}: 80%"}), cls({"type": "check", "detail": f"{UID}: 80%"}),
           cls({"type": "input", "detail": "x · 20 min"}), cls({"type": "leech"}), cls({"type": "speak", "turns": 0}), cls({"type": "speak", "turns": 3}),
           cls({"type": "speak", "turns": 3, "src": "playground ag-20261205 #1"}), cls({"type": "write"}), cls({"type": "tests", "detail": "added p1"}),
           cls({"type": "tests", "detail": "p1 lesen: 80%"}), cls({"type": "level", "detail": "A1 test: 80%"}), cls({"type": "nope"})]
    check(got == ["progress", "handin", "progress", "handin", "handin", "handin", "done", "handin", "handin", "done", "handin", "progress", "none",
                  "done", "card", "done", "none", "done", "done", "none"],
          f"…each line's class: practice is handin or progress (a batch, a set, a sitting, a step, a mixed review, listening), a submission done ({got})")

    hub = Hub()
    de = api(tmp / "cp1", hub=hub)
    ag = de.agentic
    coach = ag.coach()
    de.post("ag/enter", {})
    coach.on_turn("ag:t", "user", "Hallo!", None)  # (since_last_time is from the teacher's last turn)
    u = de.meta[UID]
    gid = de.unit(UID)["grammar"][0]["id"]
    words = [w["de"] for w in de.unit(UID)["words"]][:12]
    t0 = time.time() - 1
    unit = f"unit:{UID}"
    # Words saved every 5 (the page's chunks), grammar answers, a review answer: progress, no report.
    de.post(f"unit/{UID}/words", {"results": [{"de": w, "grade": 3} for w in words[:5]]})
    de.post(f"unit/{UID}/words", {"results": [{"de": w, "grade": 3} for w in words[5:10]]})
    for i, ok in enumerate((True, False, True)):
        de.post(f"unit/{UID}/answer", {"key": f"{gid}:{i}", "ok": ok})
    de.log_review({"id": "w:x"}, 1, "review", {})
    sig = [(d["type"], d["signal"]) for e, d in hub.events if e == "de.activity"]
    check(sig[:2] == [("words", "progress"), ("words", "progress")] and ("answer", "progress") in sig and sig[-1] == ("review", "progress"),
          f"de.activity says progress for a chunk of words, an answer, a review answer ({sig[:3]}…)")
    out = ag.report(t0)
    check(out["text"] == "" and out["receipts"] == [] and out["upto"] == max(t0, ag.data()["seen"]["ts"]) and ag._claimed < out["upto"] + 1e-6,
          "progress alone: no report, and nothing claimed (the cursor stays at the teacher's last turn)")
    # The learner writes mid-batch: the practice goes with that message, summed up, seen in passing (not submitted).
    page = {"page": {"route": "unit"}}
    block, _, sent, _, h = coach.context_block(page, "Unit", "", {}, "", session="s1")
    check("seen in passing:" in block and f"10 words learnt in {u['title']} ({UID})" in block and f"3 exercises in {u['title']} ({UID}), 1 wrong" in block
          and "1 review answer, 1 Again" in block and "their work" not in block,
          f"a message mid-batch carries the practice since the teacher's last turn, seen in passing ({block[block.find('since last'):][:300]!r})")
    check(re.search(r"1 Again \(\d\d:\d\d(?: to \d\d:\d\d)?\)", block), "…with when it was done (10)")
    coach.on_turn("ag:t", "user", "Wie geht's weiter?", None)
    # The batch ends, the set ends, the read step is marked done (its section crosses its bar): nothing is sent by itself.
    n_ev = len(hub.events)
    de.post(f"unit/{UID}/words", {"results": [{"de": w, "grade": 3} for w in words[10:12]], "end": True, "batch": 12, "secs": 340})
    rows = [json.loads(x) for x in (de.prog / "log.jsonl").read_text().splitlines()]
    check(rows[-1]["type"] == "words" and rows[-1].get("end") is True and rows[-1].get("batch") == 12 and rows[-1].get("secs") == 340,
          "the batch's last save is a line that says end, with the batch's count and active seconds")
    de.post("sitting", {"what": "exercises", "n": 3, "wrong": 1, "title": "Verben", "where": unit, "href": f"#/de/unit/{UID}/grammar", "secs": 120})
    read_was = ag.section_states(de.state(), UID)["read"]["state"]
    de.post(f"unit/{UID}/step", {"step": "read", "end": True})
    sig = [(d["type"], d["signal"]) for e, d in hub.events[n_ev:] if e == "de.activity"]
    check(sig == [("words", "handin"), ("sitting", "handin"), ("step", "handin")], f"…their lines say handin, not done ({sig})")
    check(read_was == "open" and ag.section_states(de.state(), UID)["read"]["state"] == "ready", "…the read section crossed its bar meanwhile")
    out = ag.report(t0)
    check(out["text"] == "" and out["receipts"] == [], f"a finished batch, a finished set, a step marked done and a section crossing its bar: no report ({out['text'][:120]!r})")
    # Submit: the tab in front's page, everything since it was last submitted, once.
    status, peek = de.get("ag/handin", {"scope": unit})
    check(status == 200 and peek["n"] > 0 and peek["label"] == "3 exercises, 12 words", f"the Submit's count: what it would send ({peek})")
    check(de.get("ag/handin", {"scope": "review"})[1]["label"] == "1 card" and de.get("ag/handin", {"scope": "plan"})[1]["n"] == 0,
          "…each page its own (Review's answer isn't the unit's; a page with no practice has nothing)")
    status, out = de.post("ag/handin", {"scope": unit, "secs": 600, "href": f"#/de/unit/{UID}/grammar"})
    text, rc = out["text"], out["receipts"]
    check(status == 200 and text.startswith(f"[App] The learner submitted their work on {u['title']} ({UID}) (active 10 min):\n")
          and "Grammar exercises, Verben: 3 exercises, 2 right (67%); 1 set finished" in text
          and "- Words: 12 words learnt, the batch finished; none missed the first time." in text and "The read & listen step is done" in text,
          f"a submission: everything done on the page, finished or not, with its results and the page's active time ({text[:400]!r})")
    check(re.search(r"- Sections: .*read 100% of 100%, ready", text) and re.search(r"words \d+% of \d+%, open", text)
          and "Where it stands now" not in text and "review" not in text.split("- Sections:")[0].lower() and len(text) < HANDIN_REPORT,
          f"…the sections it counts for against their bar in one line (ready said here, not on its own); no unit's whole standing, not another page's work ({len(text)}: {text!r})")
    check(len(rc) == 1 and rc[0]["kind"] == "handin" and rc[0]["title"] == u["title"] and rc[0]["what"] == "Practice" and rc[0]["secs"] == 600
          and rc[0]["href"] == f"#/de/unit/{UID}/grammar" and rc[0]["result"] == "2 of 3 right" and rc[0].get("score") is None,
          f"…one receipt for it (no one kind's score as the badge of several, and no section state the learner would have to look up: finding 36) ({rc})")
    check(de.post("ag/handin", {"scope": unit})[1]["text"] == "" and de.get("ag/handin", {"scope": unit})[1]["n"] == 0,
          "submitting again with nothing new: nothing, and the count says so")
    check(api(de.prog).agentic.handin(unit)["text"] == "", "…from another window or the other server too (the claim is the store's)")
    check(bool(raises(lambda: de.post("ag/handin", {"scope": "<script>"}), ValueError)), "a scope that is no tab's key is refused")
    block, _, sent, _, h = coach.context_block({**page, "handed_in": [{"scope": out["scope"], "upto": out["upto"]}]}, "Unit", "", h, "", session="s1")
    check("seen in passing" not in block and "words learnt" not in block and "handed_in" not in block and "submitted:" not in block,
          "the message that carries a submission doesn't repeat its work (nor shows its cursor)")
    coach.on_turn("ag:t", "user", text, "app", rc)
    # Not submitted: it rides with the next message, in passing, and isn't repeated once a later submission took it.
    for i, ok in ((3, False), (4, True)):
        de.post(f"unit/{UID}/answer", {"key": f"{gid}:{i}", "ok": ok})
    de.log_answer(f"grammar:{UID}/{gid}", True)  # (a rule's own page: another tab)
    block, _, sent, _, h = coach.context_block(page, "Unit", "", h, "", session="s1")
    check("seen in passing:" in block and f"2 exercises in {u['title']} ({UID}), 1 wrong" in block and "1 exercise in the grammar rule " in block,
          f"practice not submitted goes with the next message, seen in passing ({block[block.find('since last'):][:200]!r})")
    coach.on_turn("ag:t", "user", "Noch zwei.", None)
    out = de.post("ag/handin", {"scope": unit})[1]
    check(f"2 exercises, 1 right (50%)" in out["text"] and "no set finished" not in out["text"] and "active" not in out["text"].split("\n")[0]
          and out["receipts"][0]["result"].startswith("1 of 2 right"),
          f"…a later submission still submits it (since the page's last submission), with no time it can't tell ({out['text'][:200]!r})")
    g = de.post("ag/handin", {"scope": f"grammar:{UID}/{gid}"})[1]
    check(g["text"].startswith("[App] The learner submitted their work on ") and ": 1 exercise, 1 right (100%)" in g["text"]
          and g["receipts"][0]["what"] == "Grammar" and g["receipts"][0]["href"] == f"#/de/grammar/{UID}/{gid}",
          f"a rule's page submits its own work, not the unit's ({g['text'][:160]!r})")
    coach.context_block({**page, "handed_in": [{"scope": out["scope"], "upto": out["upto"]}, {"scope": g["scope"], "upto": g["upto"]}]}, "Unit", "", h, "", session="s1")
    coach.on_turn("ag:t", "user", out["text"], "app")
    block, _, sent, _, h = coach.context_block(page, "Unit", "", h, "", session="s1")
    check("since_last_time" not in sent, "…and the next message doesn't repeat what the submission took")
    coach.on_turn("ag:t", "user", "Gut.", None)

    # A submission reports itself, once; a message before the page asks told it, and the report has nothing left.
    logline(de, "check", f"{UID}: 40%")
    coach.context_block(page, "Unit", "", h, "", session="s1")
    first = ag.report(t0)["text"]
    check("Check, " in first and "40%" in first and ag.report(t0)["text"] == "",
          f"a message whose since_last_time told a submission but never reached the teacher (its write failed: no on_turn) claims nothing; a report still tells it, once (finding 35) ({first[:80]!r})")
    logline(de, "check", f"{UID}: 45%")
    coach.context_block(page, "Unit", "", h, "", session="s1")
    coach.on_turn("ag:t", "user", "ok", None)
    check(ag.report(t0)["text"] == "", "work a message's since_last_time told isn't reported again by a late report")

    # The teacher's dialogue or role-play card: its conversation is the card's (src), reported once, by the canvas.
    sid = f"ag-{day.d:%Y%m%d}"
    logline(de, "speak", "Der neue Nachbar · 6 min", turns=5, mins=6.2, mode="guided", id="s1", src=f"playground {sid} #1")
    logline(de, "playground", "Der neue Nachbar · roleplay · 62%", src=f"playground {sid} #1")
    check(ag.report(t0)["text"] == "", "a card's conversation and its card line: no ag/report (the canvas sends the card's one report)")
    # A conversation where the learner never spoke is no completion; one where they did is, with its own minutes.
    logline(de, "speak", "Im Café · 1 min", turns=0, mins=0.6, mode="free", id="s2")
    check(ag.report(t0)["text"] == "", "a conversation with no turn of the learner's: nothing to report")
    logline(de, "speak", "Im Café · 4 min", turns=6, mins=4.4, mode="free", id="s3")
    out = ag.report(t0)
    check("Speaking (a conversation): Im Café, ended, 6 turns of theirs (active 4 min). (details: get_result speak:s3)" in out["text"]
          and out["receipts"][0]["secs"] == 264
          and out["receipts"][0]["href"] == "#/de/speak/s3", f"a conversation ended with its feedback: one report, its own minutes ({out['text'][:120]!r})")
    # A check with its Test out: one piece of work, one receipt; no secs known, no time said.
    logline(de, "testout", f"{UID}: tested out · 30 words into Review as known")
    logline(de, "check", f"{UID}: 90% · passed")
    out = ag.report(t0)
    check(len(out["receipts"]) == 1 and out["receipts"][0]["kind"] == "check" and out["receipts"][0]["score"] == 0.9
          and out["receipts"][0]["what"] == "Test out" and "active" not in out["text"], f"a check and its Test out: one receipt, no time said ({out['receipts']})")
    # A practice test part (level + tests lines from one call): one.
    logline(de, "level", "A1 lesen: 80%")
    logline(de, "tests", "p1 lesen: 80%")
    out = ag.report(t0)
    check(len(out["receipts"]) == 1 and out["receipts"][0]["kind"] == "tests", f"a practice test part: one receipt ({out['receipts']})")
    # A writing task's feedback and its step: one report, by itself.
    logline(de, "write", "Über mich", id="w1", words=40, unit=UID)
    de.post(f"unit/{UID}/step", {"step": "write", "end": True})
    out = ag.report(t0)
    check(len(out["receipts"]) == 1 and f"Writing, the writing task of {de.meta[UID]['title']} ({UID}) (\"Über mich\"): 40 words, feedback given; the write step is done." in out["text"],
          f"asking for feedback on a writing task: one report, with its step ({out['text'][:120]!r})")
    check(ag.report(t0)["text"] == "", "…once")

    # The sitting route: Tandem's pages say a sitting ended; nothing answered, nothing logged.
    n = (de.prog / "log.jsonl").read_text().count("\n")
    check(de.post("sitting", {"what": "review", "n": 0})[1] == {"ok": False} and (de.prog / "log.jsonl").read_text().count("\n") == n,
          "a sitting with nothing answered isn't one")
    check(de.post("sitting", {"what": "nope", "n": 3})[0] == 400, "…an unknown sitting is refused")
    for ok in (True, False):
        de.log_review({"id": "w:z"}, 1 if not ok else 3, "review", {})
    de.post("sitting", {"what": "review", "n": 24, "wrong": 3, "secs": 300, "href": "#/de/review"})
    check(ag.report(t0)["text"] == "", "Review's queue empty: no report by itself")
    out = de.post("ag/handin", {"scope": "review"})[1]
    rc = out["receipts"][0] if out["receipts"] else {}
    check(re.search(r"Review: \d+ answers on \d+ cards?, \d+ Again; the sitting reached its end\.", out["text"]) and "(active 5 min)" in out["text"]
          and rc.get("title") == "Review" and rc.get("href") == "#/de/review" and "Where it stands now" not in out["text"],
          f"Review submitted: its answers and its end, the sitting's active time, one receipt ({out['text'][:200]!r})")

    # Receipts travel with the message: checked by the assistant, kept in the log, in Earlier messages.
    good = assistant.receipts_of([{"kind": "card", "title": " Der  neue Nachbar ", "what": "Guided dialogue", "result": "5 of 8 turns", "score": 0.62,
                                   "secs": 372, "href": "#/de/tandem/cards/2026-12-05/2", "evil": "x"},
                                  {"title": "x", "href": "javascript:alert(1)", "score": 7}, "nope"] + [{"title": "y"}] * 9)
    check(good[0] == {"kind": "card", "title": "Der neue Nachbar", "what": "Guided dialogue", "result": "5 of 8 turns", "href": "#/de/tandem/cards/2026-12-05/2",
                      "score": 0.62, "secs": 372} and "href" not in good[1] and "score" not in good[1] and len(good) == 7,
          f"receipts_of keeps a receipt's few fields, an app address only, at most 8 ({good[:2]})")
    coach.on_turn("ag:t", "user", "[App] Card 2 (dialogue · Der neue Nachbar) done.", "canvas", good[:1])
    last = ag.chat_page()["turns"][-1]
    check(last.get("receipts") == good[:1] and last["origin"] == "canvas", "…kept with the turn in the log, and in its pages (Earlier messages)")
    completions_more(de, A, fake, sid)


def completions_more(de, A, fake, sid):
    """The paths a review of the completions found open: a card's conversation outside Tandem's canvas, a mixed review's
    unit, a word bank pack, the grammar step's mark, the same progress twice, and the canvas's card context."""
    ag, coach = de.agentic, de.agentic.coach()
    t0 = time.time() - 1
    coach.on_turn("ag:t", "user", "Weiter.", None)
    # A saved drill's or a Playground card's conversation is its card's: the card's own line reports it, once.
    cls = A.Agentic.activity_class
    check([cls({"type": "speak", "turns": 3, "src": "drill d1"}), cls({"type": "speak", "turns": 3, "src": "playground pg-20261205-1 #2"})] == ["none", "none"],
          "a conversation run for a saved drill or a Playground card isn't a completion of its own")
    logline(de, "speak", "Im Café · 4 min", turns=4, mins=4.0, mode="roleplay", id="s9", src="drill d1")
    logline(de, "playground", "Im Café · roleplay · 70%", src="drill d1")
    out = ag.report(t0)
    check([r["kind"] for r in out["receipts"]] == ["playground"] and "Speaking:" not in out["text"],
          f"a drill's role-play: one report, the card's ({out['text'][:120]!r})")
    # The wiring: the page's src goes with voice/start, and the conversation's line carries it (only a card's own form).
    import voice
    real_warm, voice.Talk.warm = voice.Talk.warm, lambda self: None  # (no Claude process)
    try:
        got = []
        for src in (f"playground {sid} #3", "drill d1", "playground x #1; rm"):
            fake.error, fake.answer = RuntimeError("no plan"), None
            sess = de.talk_start({"mode": "roleplay", "title": "Im Café", "setting": "Ein Café", "role": "Kellner", "goals": ["Bestellen", "Zahlen"],
                                  "opener": "Hallo!", "level": "A2", "plan": False, "src": src})
            t = de.talks[sess["session"]]
            t.turns += [{"who": "you", "text": "Ich möchte einen Kaffee, bitte.", "ts": 0}]
            fake.error, fake.answer = None, {"summary": "s", "errors": [], "upgrades": [], "strengths": [], "band": 2, "band_why": "b",
                                             "next_focus": "n", "goals_met": [1], "english_words": 0}
            de._do_debrief({"session": t.id})
            row = next(r for r in de.recent(5) if r["type"] == "speak")
            got.append((row.get("src"), cls(row)))
        check(got == [(f"playground {sid} #3", "card"), ("drill d1", "none"), (None, "done")],
              f"voice/start keeps a card's src and the conversation's line carries it; anything else is left out ({got})")
    finally:
        voice.Talk.warm = real_warm
        fake.error, fake.answer = None, {}
    ag.report(t0)  # (the plain conversation just made: told, out of the way)
    # A mixed review is practice: its end sends nothing; submitted, it names the unit it followed, by its page.
    u = de.meta[UID]
    de.post(f"mix/{UID}", {"score": 0.8})
    check(ag.report(t0)["text"] == "", "a mixed review's end: no report by itself")
    out = de.post("ag/handin", {"scope": f"mix:{UID}"})[1]
    rc = out["receipts"][0] if out["receipts"] else {}
    check(f"Mixed review after {u['title']} ({UID}): 80%" in out["text"] and "None" not in out["text"] and re.fullmatch(rf"#/de/mix/{UID}\?try=\d+", rc.get("href") or "")
          and rc.get("what") == f"After {u['title']}" and rc.get("score") == 0.8, f"a mixed review submitted names the unit it followed ({out['text'][:100]!r}, {rc})")
    # A word bank pack: its title and its own page (the tab's), never its id.
    lvl, pack = next((lvl, p) for lvl, packs in de.wordbank().items() for p in packs)
    de.post(f"wordbank/{pack['id']}/words", {"results": [{"de": w["de"], "grade": 3} for w in pack["words"][:2]], "end": True, "batch": 2})
    check(ag.report(t0)["text"] == "" and de.get("ag/handin", {"scope": f"words:{lvl}"})[1]["label"] == "2 words",
          "a word bank batch: no report by itself; its level's tab has 2 words to submit")
    out = de.post("ag/handin", {"scope": f"words:{lvl}", "href": f"#/de/words/{lvl}/{pack['id']}"})[1]
    rc = out["receipts"][0] if out["receipts"] else {}
    check(rc.get("title") == pack["title"] and rc.get("href") == f"#/de/words/{lvl}/{pack['id']}" and pack["id"] not in out["text"]
          and pack["title"] in out["text"], f"a word bank batch submitted: the pack's title and page, not its id ({rc}, {out['text'][:120]!r})")
    # The grammar step's 80% mark, reached during a point's set: submitted with the set.
    logline(de, "step", f"{UID} · grammar")
    de.post("sitting", {"what": "exercises", "n": 6, "wrong": 1, "title": "Verben", "where": f"unit:{UID}", "href": f"#/de/unit/{UID}/grammar"})
    out = de.post("ag/handin", {"scope": f"unit:{UID}"})[1]
    check("6 exercises, 5 right (83%); 1 set finished." in out["text"] and "The grammar step counts as done (80% of its exercises answered" in out["text"],
          f"the grammar step's mark goes with the set it was reached in ({out['text'][:300]!r})")
    # A cheat sheet's practice: its answers count for its own tab, midway too.
    de.log_answer("sheet:a1/b1", False)
    check(de.get("ag/handin", {"scope": "sheet:a1"})[1]["label"] == "1 exercise", "a cheat sheet's practice is its tab's to submit")
    # The same progress twice, a message each time: each message carries its own (a transient section is never "unchanged").
    page, h = {"page": {"route": "review"}}, {}
    sent_twice = []
    for card in ("w:p1", "w:p2"):
        de.log_review({"id": card}, 3, "review", {})
        block, _, sent, _, h = coach.context_block(page, "Review", "", h, "", session="s1")
        sent_twice.append("since_last_time" in sent and "1 review answer, 0 Again" in block)
        coach.on_turn("ag:t", "user", "Noch eine.", None)
    check(sent_twice == [True, True], f"progress that reads the same as last time is still sent with the next message ({sent_twice})")
    # The canvas's card context (playground.js ctxFor): assess, tell and submit are code, not lost in a comment.
    js = (HERE.parent / "static" / "js" / "playground.js").read_text(encoding="utf-8")
    body = js[js.find("const ctxFor = (card) => ({"):][:1500]
    body = body[:body.find("\n  });")]
    code = "\n".join(re.sub(r"(^|\s)//.*$", "", line) for line in body.splitlines())
    check(all(re.search(rf"\b{k}:", code) for k in ("assess", "tell", "submit", "src")),
          "the canvas gives each card assess, tell, submit and src (none of them commented out)")
    # The teacher knows the difference, and the page asks for nothing on practice: only Submit sends it.
    prompt = A.AG_PROMPT
    check("Submitted means: judge it and react" in prompt and "Seen in passing isn't submitted" in prompt and "Don't ask them to hand" in prompt
          and "End your turn and wait: for the learner to submit it" in prompt, "AG_PROMPT: submitted is judged, seen in passing isn't; after opening a page, wait")
    tm = (HERE.parent.parent / "static" / "js" / "teacher-mode.js").read_text(encoding="utf-8")
    on = tm[tm.find("function onActivity(data)"):][:700]
    check('if (data.signal === "handin" || data.signal === "progress") { loadRailSoon(1500); return refreshHandIn(' in on and 'if (data.signal !== "done") return;' in on,
          "teacher-mode.js asks for a report only on a submission; practice only brings the Submit's count up to date")
    common = (HERE.parent / "static" / "js" / "common.js").read_text(encoding="utf-8")
    spot = common[common.find("export function handInSpot"):][:300]
    check('if (!inTandem()) return "";' in spot, "the page's own Submit offer is Tandem's only: the manual course's buttons stay as they are")


def handin_spans(tmp, A):
    """What a review of Submit found open: practice from before a submission's span is never dropped from since_last_time
    (older than HANDIN_SPAN, or done before the page's window entered Tandem); a submission is the page's, whichever window
    or server; a claim stands once a message carried it, or for HANDIN_HOLD while it may still go, and one that never
    went takes nothing and comes back; a podcast lesson ticked on a unit's step is that unit's; and the page's wiring."""
    de = api(tmp / "hs1")
    ag, coach = de.agentic, de.agentic.coach()
    de.post("ag/enter", {})
    real_now, now = A._now, time.time()
    unit, page = f"unit:{UID}", {"page": {"route": "unit"}}
    try:
        A._now = lambda: now - 2 * 86400
        coach.on_turn("ag:t", "user", "Hallo!", None)  # (the teacher's last turn: two days ago)
    finally:
        A._now = real_now
    rows = [{"ts": now - 14 * 3600 + i, "where": unit, "ok": True} for i in range(5)] + [{"ts": now - 5, "where": unit, "ok": False}]
    (de.prog / "answers.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    check(ag.handin(unit, peek=True)["n"] == 1, "a submission reaches back HANDIN_SPAN at most: the answers 14 hours ago aren't in it")
    out = ag.handin(unit)
    check(": 1 exercise, 0 right (0%)" in out["text"] and out["from"] >= now - A.HANDIN_SPAN - 5 and out["upto"] == now - 5,
          f"…the submission covers the one answer, and says the span it took ({out['text'][:160]!r})")
    block, _, _, _, h = coach.context_block({**page, "handed_in": [{"scope": out["scope"], "from": out["from"], "upto": out["upto"]}]},
                                            "Unit", "", {}, "", session="s1")
    check("seen in passing:" in block and "5 exercises in " in block and "6 exercises" not in block,
          f"…the older answers, never submitted, still go in passing: only the span a submission took is left out ({block[block.find('since last'):][:240]!r})")
    claim = ag.data()["handed"][unit][-1]
    check(claim["sent"] is False, f"…its claim isn't sent while the message hasn't reached the teacher's process (finding 35) ({claim})")
    coach.on_turn("ag:t", "user", out["text"], "app")
    claim = ag.data()["handed"][unit][-1]
    check(claim["sent"] is True and claim["from"] == out["from"], f"the message that carried it marks its claim sent, in the store, once it went ({claim})")

    # The page's, not the window's: practice from any window (or before Tandem) is in one submission, from any of them.
    for i in range(3):
        de.log_answer(unit, True)
    other = api(de.prog).agentic
    check(other.handin(unit, peek=True)["n"] == 3 and ag.handin(unit, peek=True)["n"] == 3, "every window and server counts the page's work alike")
    out = other.handin(unit)
    check(": 3 exercises, 3 right (100%)" in out["text"] and ag.handin(unit, peek=True)["n"] == 0, "…and one submission, from any of them, takes it all")

    # Claimed, not carried (the page reloaded with the message queued): it takes nothing, and comes back after HANDIN_HOLD.
    for ok in (True, False):
        de.log_answer(unit, ok)
    lost = ag.handin(unit)
    check(lost["text"] and ag.handin(unit, peek=True)["n"] == 0, "a submission just claimed holds the count at nothing while its message may still go")
    block, _, _, _, h = coach.context_block(page, "Unit", "", h, "", session="s1")
    check("seen in passing:" in block and "exercises in " in block,
          f"…but a submission no message carried takes nothing out of since_last_time ({block[block.find('since last'):][:200]!r})")
    try:
        A._now = lambda: time.time() + A.HANDIN_HOLD + 1
        check(ag.handin(unit, peek=True)["n"] == 5, "…after HANDIN_HOLD, unsent, it is let go: its work (with the other window's 3, also never carried) counts again")
        again = ag.handin(unit)
        claims = ag.data()["handed"][unit]
        check(": 5 exercises, 4 right (80%)" in again["text"], f"…and can be submitted again ({again['text'][:160]!r})")
        check(sum(1 for c in claims if not c.get("sent")) == 1, f"…the lapsed claim gone, the new one in its place ({claims})")
    finally:
        A._now = real_now
    coach.on_turn("ag:t", "user", "Weiter.", None)

    # A sent claim stands for good: HANDIN_HOLD is only for one still on its way.
    de.log_answer(unit, True)
    sent = ag.handin(unit)
    coach.context_block({**page, "handed_in": [{"scope": sent["scope"], "from": sent["from"], "upto": sent["upto"]}]}, "Unit", "", h, "", session="s1")
    coach.on_turn("ag:t", "user", sent["text"], "app")
    try:
        A._now = lambda: time.time() + A.HANDIN_HOLD + 1
        check(ag.handin(unit, peek=True)["n"] == 0, "a submission a message carried never comes back")
    finally:
        A._now = real_now

    # A podcast lesson ticked on a unit's Real German step is that unit's to submit; on Listen & read, its own.
    lessons = [x for s in de.podcast()["seasons"] for x in s["lessons"]]
    if lessons:
        de.post("podcast/listened", {"id": lessons[0]["id"], "unit": UID, "minutes": 10})
        if len(lessons) > 1:
            de.post("podcast/listened", {"id": lessons[1]["id"], "unit": ["x"], "minutes": 10})
        lines = [json.loads(x) for x in (de.prog / "log.jsonl").read_text().splitlines() if '"input"' in x]
        check(lines[0].get("unit") == UID and (len(lines) < 2 or "unit" not in lines[1]), f"a tick on a unit's step says its unit; anything else isn't kept ({lines})")
        check(ag.handin(unit, peek=True)["label"] == "1 item logged" and (len(lessons) < 2 or ag.handin("input", peek=True)["n"] == 1),
              "…and its Submit counts it (\"1 item logged\"); Listen & read's tick is Listen & read's")
    else:
        check(False, "the course has podcast lessons to tick")

    # The page's wiring (source checks: what the steps above can't reach).
    tm = (HERE.parent.parent / "static" / "js" / "teacher-mode.js").read_text(encoding="utf-8")
    hand = tm[tm.find("async function handIn()"):][:2400]
    paint = tm[tm.find("function paintHandIn()"):][:2400]
    check("from: r.from, upto: r.upto" in hand and "noteReported" not in tm and "lastReportAt" not in tm and "href: cardHref(card) || card.href" in hand,
          "teacher-mode.js: a submission sends the span it took, and its receipt opens the card it came from")
    check('setAttribute("aria-disabled"' in paint and ".disabled =" not in paint, "…its controls are aria-disabled while it goes, so a keyboard press keeps the focus")
    check("handState.key === boxKey(card)" in tm, "…whose submission is going or just went: the card's own, not every card's")
    check("without submitting it" not in tm and "leftBehind" not in tm and "closed" not in A.PAGE_FIRST,
          "going on from a card (a link inside it, another card) is never told as \"closed without submitting it\"")
    css = (HERE.parent.parent / "static" / "app.css").read_text(encoding="utf-8")
    check("@container tm-head (max-width: 460px)" in css and ".tm-back-label" in css, "narrow: Back to chat keeps its arrow alone, so the card's name keeps its room")
    unit_js = (HERE.parent / "static" / "js" / "unit.js").read_text(encoding="utf-8")
    read_js = unit_js[unit_js.find("function read(body, ctx)"):unit_js.find("function sounds(body, ctx)")]
    check(read_js.count("handInSpot(") == 1 and 'markDone("read", { right, n: answered, end: true });\n        $(".side-foot", body)?.insertAdjacentHTML("beforeend", handInSpot())' in read_js
          and "afterBatch(`unit:${ctx.id}`) ? handInSpot(" in unit_js,
          "unit.js offers Submit only at an end: the text's questions through, Sounds marked done, a batch just ended")


def handin_reach(tmp, A, day):
    """What reaches the teacher from a submission, a report and a receipt (the review's group C): what was missed, not only
    how many (C4, C3); one exercise disputed is one exercise (C1); no claim the rows can't make (C2); every practice page
    submits, midway too (28, 33: a Listen & read text, a mixed review, the unit's text, a grammar card), by one table of
    pages, rows and scopes (42); where a unit stands after a Check on their own (34); a submission that never went is let go
    at once (35); other windows hear of a submission (39); a reset with memory starts the submissions over (40); work done in a
    window of the manual course is never a report (11); receipts open their result (C14); Retry keeps what a message
    carried (12); and the teacher is told to say once how Submit works (C11)."""
    hub = Hub()
    de = api(tmp / "hr1", hub=hub)
    ag, coach = de.agentic, de.agentic.coach()
    de.post("ag/enter", {})
    coach.on_turn("ag:t", "user", "Hallo!", None)
    u, unit = de.meta[UID], f"unit:{UID}"
    g0 = de.unit(UID)["grammar"][0]
    gid = g0["id"]

    # C1: wrong, then "I think mine is right too" upheld: one exercise, right once; on a rule's page and a sheet too.
    de.post(f"unit/{UID}/answer", {"key": f"{gid}:0", "ok": False, "item": "Ich ___ aus Berlin.", "answer": "bin", "expected": "komme", "topic": "Verben"})
    de.post(f"unit/{UID}/answer", {"key": f"{gid}:0", "ok": True, "judged": True, "item": "Ich ___ aus Berlin.", "answer": "bin", "expected": "komme"})
    peek = de.get("ag/handin", {"scope": unit})[1]
    check(peek["n"] == 1 and peek["label"] == "1 exercise", f"C1: an exercise disputed and upheld is one exercise ({peek})")
    out = de.post("ag/handin", {"scope": unit})[1]
    check("1 exercise, 1 right (100%)" in out["text"] and "Missed" not in out["text"] and out["receipts"][0]["result"] == "1 of 1 right",
          f"…submitted as one, right ({out['text'][:160]!r})")
    coach.context_block({"page": "x", "handed_in": [{"scope": out["scope"], "from": out["from"], "upto": out["upto"]}]}, "U", "", {}, "", session="s")
    coach.on_turn("ag:t", "user", out["text"], "app")
    de.log_answer(f"grammar:{UID}/{gid}", False, {"item": "Du ___ Anna.", "answer": "bist", "expected": "heißt"}, key="0:3")
    de.log_answer(f"grammar:{UID}/{gid}", False, {"judged": True}, key="0:3")  # (Claude disagreed: still one, still wrong)
    de.log_answer(f"grammar:{UID}/{gid}", True, {"judged": True}, key="0:4")  # (a free answer Claude checked first: one of its own)
    g = ag.handin(f"grammar:{UID}/{gid}")
    import tandem_know as K
    gd = K.result(ag, re.search(r"get_result (handin:\S+)", g["text"]).group(1))
    check(": 2 exercises, 1 right (50%)" in g["text"] and '"Du ___ Anna."' not in g["text"] and '"Du ___ Anna.": they wrote "bist", key "heißt"' in gd,
          f"…a dispute Claude turned down is one wrong exercise; a judged answer with none before it counts once ({g['text'][:240]!r})")
    sp = (HERE.parent / "app" / "sheet_practice.py").read_text(encoding="utf-8")
    check('if not req.get("judged")' not in sp and 'key=f"{q[\'id\']}:{run}"' in sp,
          "…a cheat sheet's practice logs Claude's word too, as that question's verdict in its run (it was dropped: an upheld answer stayed wrong)")
    js = {n: (HERE.parent / "static" / "js" / n).read_text(encoding="utf-8") for n in ("unit.js", "grammar-practice.js", "sheet-practice.js", "explainers.js", "mix.js", "input.js", "common.js", "path.js")}
    check("...answerOf(r), key, ok: r.ok" in js["unit.js"] and "...answerOf(r), i, ok: r.ok, topic" in js["grammar-practice.js"]
          and "judged: !!r.judged, run: d.run.id, item: r.item, expected: r.expected" in js["sheet-practice.js"]
          and "judged: !!r.judged" in js["common.js"] and "item, expected: right" in js["common.js"],
          "…every page sends judged with its answer, and what was asked, answered and the key (common.js answerOf)")

    # C4: what was missed: the items with their answers and keys by point, the words missed the first time, the cards Again.
    coach.on_turn("ag:t", "user", g["text"], "app")
    for i in range(9):
        de.post(f"unit/{UID}/answer", {"key": f"{gid}:{i}", "ok": i < 2, "item": f"Satz {i} ___.", "answer": f"a{i}", "expected": f"k{i}", "topic": "Verben" if i % 2 else "Artikel"})
    words = de.unit(UID)["words"]
    de.post(f"unit/{UID}/words", {"results": [{"de": w["de"], "grade": 1 if k < 2 else 3} for k, w in enumerate(words[:5])], "end": True, "batch": 5})
    out = de.post("ag/handin", {"scope": unit})[1]
    t = out["text"]
    det = K.result(ag, re.search(r"get_result (handin:\S+)", t).group(1))
    check("missed: Artikel 4, Verben 3" in t and '"Satz 2 ___."' not in t and '"Satz 2 ___.": they wrote "a2", key "k2" (Artikel)' in det
          and '"Satz 3 ___.": they wrote "a3", key "k3" (Verben)' in det, f"C4, R45: a submission names the points missed by name with how many; each wrong answer, asked, "
          f"written and its key, is its get_result ({t[:600]!r}; {det[:400]!r})")
    check(f"missed the first time: {words[0]['de']}, {words[1]['de']}" in t, "…and the words missed the first time in a batch")
    rows = [json.loads(x) for x in (de.prog / "log.jsonl").read_text().splitlines() if '"words"' in x]
    check(rows[-1].get("missed") == [words[0]["de"], words[1]["de"]], "…which the batch's line keeps (deutsch.py _missed_words)")
    coach.on_turn("ag:t", "user", t, "app")
    cards = de.cards()
    cid = next(iter(cards))
    de.log_review(cards[cid], 1, "review", {})
    de.log_review(cards[cid], 3, "review", {})
    r = ag.handin("review")
    check(f"Review: 2 answers on 1 card, 1 Again ({_clip_de(cards[cid])})" in r["text"] and "stopped midway" not in r["text"],
          f"…Review names the cards answered Again, and says nothing of an end it didn't see (C2) ({r['text'][:160]!r})")

    # C2: practice done without a sitting line (the manual course writes none): no "no set finished", no "stopped midway".
    for i in range(3):
        de.log_answer(unit, True, key=f"x:{i}")
    out = ag.handin(unit)
    check("no set finished" not in out["text"] and "set finished" not in out["text"] and ": 3 exercises, 3 right (100%)." in out["text"],
          f"C2: no set said finished or not when no sitting line says so ({out['text'][:160]!r})")
    coach.on_turn("ag:t", "user", out["text"], "app")

    # C3, C14: a Check's report says the points it missed, and its receipt opens that try's result; the level test too.
    t0 = time.time() - 1
    de.post(f"unit/{UID}/check", {"score": 0.6, "missed_topics": ["Verben", "Artikel"]})
    rep = ag.report(t0)
    rc = rep["receipts"][0] if rep["receipts"] else {}
    tries = de.state()["units"][UID]["check"]["tries"]
    check("points it missed: Verben, Artikel" in rep["text"] and rc.get("href") == f"#/de/unit/{UID}/check?try={int(tries[-1]['ts'])}"
          and tries[-1].get("missed") == ["Verben", "Artikel"],
          f"C3/C14: the Check's report says the points it missed; its receipt opens that try, which keeps them ({rep['text'][:200]!r}, {rc.get('href')})")
    de.post("level/A1/test", {"score": 0.5, "missed_topics": ["Perfekt"]})
    rep = ag.report(t0)
    rc = rep["receipts"][0] if rep["receipts"] else {}
    check("points it missed: Perfekt" in rep["text"] and re.fullmatch(r"#/de/level/A1\?try=\d+", rc.get("href") or ""),
          f"…the level test's too ({rep['text'][:160]!r}, {rc.get('href')})")
    main = (HERE.parent.parent / "static" / "js" / "main.js").read_text(encoding="utf-8")
    check("try=(\\d+)" in main and "m.render(v, id, step, g, at, part || gpart, help)" in main and "m.render(v, id, at)" in main and "m.renderLevelTest(v, L, at, part)" in main
          and "pastResult(" in js["unit.js"] and "pastResult(" in js["mix.js"] and "pastResult(" in js["path.js"],
          "…the Check, the mixed review and the level test draw the result a receipt opens (?try=), not a new start")
    check('The learner finished the check: ${Math.round(score * 100)}%' in js["unit.js"] and "The learner finished the written test" in js["path.js"],
          "C3: once the check is over, its page tells the teacher its result, not \"is taking the unit check\"")

    # 34: a Check passed on their own moves the current unit on: since_last_time says where that unit stands.
    st = de.state()
    st["current"] = UID
    de.save(st)
    coach.on_turn("ag:t", "user", "ok", None)
    de.post(f"unit/{UID}/check", {"score": 0.9})
    block, *_ = coach.context_block({"page": "x"}, "U", "", {}, "", session="s")
    check(de.current_unit(de.state()) != UID and "where they stand" in block and f"({UID}): {u['title']}" in block.split("where they stand")[1][:400],
          f"34: a Check passed on their own: since_last_time says where that unit stands now, course being on the next ({block[block.find('where they'):][:200]!r})")
    coach.on_turn("ag:t", "user", "ok", None)

    # 28, 33, 42: every practice page submits, midway too: one table of its address, a row of its practice and its scope.
    rid = "rtest1"
    (de.prog / "readers").mkdir(parents=True, exist_ok=True)
    (de.prog / "readers" / f"{rid}.json").write_text(json.dumps({"id": rid, "title": "Im Park", "level": "A1", "kind": "listen", "lines": [],
                                                                  "questions": [{"prompt": f"F{i}", "options": ["a", "b"], "answer": 0} for i in range(4)]}))
    exp = next(c["id"] for c in de.explainer_list() if c.get("exercises"))
    lvl, pack = next((lvl, p) for lvl, packs in de.wordbank().items() for p in packs)
    mx = next(iter(de.mix_points()))  # (a mixed review that exists: after every fourth unit)
    table = [  # (an address, a request that writes its practice, the scope its rows and the address are)
        (f"#/de/unit/{UID}/grammar", lambda: de.post(f"unit/{UID}/answer", {"key": f"{gid}:1", "ok": True}), f"unit:{UID}/grammar"),
        (f"#/de/unit/{UID}/read", lambda: de.post(f"unit/{UID}/read/answer", {"i": 0, "ok": False, "item": "Wo wohnt Anna?", "answer": "Bonn", "expected": "Berlin"}), f"unit:{UID}/read"),
        (f"#/de/unit/{UID}/words", lambda: de.post(f"unit/{UID}/words", {"results": [{"de": next(w["de"] for w in words if not __import__("deutsch")._known(de.cards(), w)), "grade": 3}]}), f"unit:{UID}/words"),  # (a word not learnt yet: one learnt already is a save sent again, taken once)
        (f"#/de/grammar/{UID}/{gid}/practice", lambda: de.log_answer(f"grammar:{UID}/{gid}", True, key="9:0"), f"grammar:{UID}/{gid}"),
        ("#/de/grammar/sheets/a1/b1/practice", lambda: de.log_answer("sheet:a1/b1", True, key="q:1"), "sheet:a1"),
        (f"#/de/grammar/cards/{exp}/practice", lambda: de.post(f"explainers/{exp}/answer", {"i": 0, "ok": False, "item": "x ___", "answer": "a", "expected": "b"}), f"explainer:{exp}"),
        (f"#/de/words/{lvl}/{pack['id']}", lambda: de.post(f"wordbank/{pack['id']}/words", {"results": [{"de": pack["words"][0]["de"], "grade": 3}]}), f"words:{lvl}"),
        ("#/de/review", lambda: de.log_review(cards[cid], 3, "review", {}), "review"),
        (f"#/de/mix/{mx}", lambda: de.post(f"mix/{mx}/answer", {"i": 0, "ok": False, "item": "y ___", "answer": "c", "expected": "d", "topic": "Verben"}), f"mix:{mx}"),
        (f"#/de/input/{rid}", lambda: de.post(f"reader/{rid}/answer", {"i": 1, "ok": True}), f"input:{rid}"),
        ("#/de/refresh", lambda: de.log_answer("refresh", False, {"point": f"{UID}/{gid}", "topic": "t"}, key="d:0"), "refresh"),
        ("#/de/input", lambda: de.post("time", {"kind": "input", "minutes": 5, "what": "a podcast"}), "input"),
    ]
    got = []
    for href, do, scope in table:
        before = ag.handin(scope, peek=True)["n"]
        do()
        after = ag.handin(scope, peek=True)
        got.append((href, A.page_key(href) == scope, A.page_kind(scope) in A.HANDIN_PAGES, after["n"] > before))
    bad = [x for x in got if not all(x[1:])]
    check(not bad, f"42: every practice page's address is its scope, a page with a Submit, and its practice counts there midway ({bad})")
    check(ag.handin(unit, peek=True)["n"] >= 3, "…and a unit's card from before section cards (unit:<id>) still has every section's work")
    hk = re.search(r"const HANDIN_KINDS = new Set\((\[[^\]]*\])\)", (HERE.parent.parent / "static" / "js" / "teacher-mode.js").read_text(encoding="utf-8"))
    check(hk and set(json.loads(hk.group(1))) == set(A.HANDIN_PAGES), "…teacher-mode.js's HANDIN_KINDS are agentic.py's HANDIN_PAGES")
    de.post("sitting", {"what": "exercises", "n": 6, "wrong": 1, "title": "Grammar refresh", "where": "refresh", "href": "#/de/refresh"})
    rf = ag.handin("refresh", peek=True)
    check(ag.page_label("#/de/refresh") == ("#/de/refresh", "Grammar refresh") and ag._page_title("refresh", [])[0] == "Grammar refresh"
          and ag._where_name("refresh") == "the Grammar refresh" and rf["n"] >= 1,
          f"…the Grammar refresh: its address opens as a card, its answers and its finished set are its card's to submit, named ({rf})")
    r = ag.handin(f"input:{rid}")
    check(r["text"].startswith("[App] The learner submitted their work on Listen & read · Im Park:") and "Questions on Listen & read · Im Park: 1 of 4 answered, 1 right" in r["text"]
          and r["receipts"][0]["href"] == f"#/de/input/{rid}", f"28: a Listen & read text submits midway, how far through its questions ({r['text'][:200]!r})")
    m = ag.stage_work(f"mix:{mx}")
    check("1 exercise in the mixed review after " in m and "1 wrong" in m, f"33: a mixed review under way: its page card tells the teacher how far ({m!r})")
    r = ag.handin(f"mix:{mx}")
    check('Exercises in the mixed review after ' in r["text"] and "missed: Verben 1" in r["text"]
          and '"y ___": they wrote "c", key "d" (Verben)' in K.result(ag, re.search(r"get_result (handin:\S+)", r["text"]).group(1)),
          f"…and submits midway, with the points it missed (each answer: get_result) ({r['text'][:200]!r})")
    r = ag.handin(unit)
    check(f"Questions on the text of {u['title']} ({UID}): 1 of " in r["text"] and "1 wrong" in r["text"]
          and '"Wo wohnt Anna?": they wrote "Bonn", key "Berlin"' in (rd := K.result(ag, re.search(r"get_result (handin:\S+)", r["text"]).group(1))),
          f"…the unit's text, three questions in (33) ({r['text'][:300]!r}; {rd[:300]!r})")
    r = ag.handin(f"explainer:{exp}")
    check("Exercises of the explainer " in r["text"] and r["receipts"][0]["href"] == f"#/de/grammar/cards/{exp}", f"…a grammar card's exercises (33) ({r['text'][:160]!r})")
    check("handInSpot(" in js["input.js"] and "sittingDone({" in js["input.js"] and "reader/${r.id}/answer" in js["input.js"]
          and "unit/${id}/read/answer" in js["unit.js"] and "mix/${uid}/answer" in js["mix.js"] and "where: `explainer:${cid}`" in js["explainers.js"],
          "…the pages send each answer (a text's question, a mixed review's), a Listen & read text offers Submit at its end, a grammar card's set ends as a sitting")
    check("a Listen & read text's questions" in A.AG_PROMPT and "an explainer's exercises" in A.AG_PROMPT
          and "a Listen & read text's questions" in next(t for t in A.TOOLS if t["name"] == "open_page")["description"],
          "…and the prompt and open_page name them among the pages with a Submit")

    # 35, 39: a submission claimed publishes for every window; one whose message never went is let go at once; a sent one stays.
    de.log_answer(unit, True, key="z:1")
    n_ev = len(hub.events)
    h = ag.handin(unit)
    ev = [x for e, x in hub.events[n_ev:] if e == "de.agentic" and x.get("do") == "handed"]
    check(ev == [{"profile": "t", "do": "handed", "scope": unit}], f"39: a submission tells every window its page's count changed ({ev})")
    check(de.post("ag/handin/release", {"scope": unit, "upto": h["upto"]})[1] == {"released": True} and ag.handin(unit, peek=True)["n"] == 1,
          "35: a submission whose message never reached the teacher is let go at once: its work is offered again")
    h = ag.handin(unit)
    coach.context_block({"page": "x", "handed_in": [{"scope": unit, "from": h["from"], "upto": h["upto"]}]}, "U", "", {}, "", session="s")
    coach.on_turn("ag:t", "user", h["text"], "app")
    check(de.post("ag/handin/release", {"scope": unit, "upto": h["upto"]})[1] == {"released": False} and ag.handin(unit, peek=True)["n"] == 0,
          "…one a message carried stays")
    tm = (HERE.parent.parent / "static" / "js" / "teacher-mode.js").read_text(encoding="utf-8")
    asst = (HERE.parent.parent / "static" / "js" / "assistant.js").read_text(encoding="utf-8")
    hand = tm[tm.find("async function handIn()"):][:2600]
    check("const went = tell(" in hand and 'ag("ag/handin/release"' in hand and 'data.do === "handed"' in tm
          and "return send(typeof text" in asst and "prev.done.push(done)" in asst and "went(false)" in asst and "return true;" in asst[asst.find("async function send("):][:3000],
          "…the page learns whether its message went (tell's promise) and lets an unsent submission go; every window refreshes on \"handed\"")
    check("send(asked.text, asked.origin, asked.extra ||" in asst and "extra: sentExtra.extra" in asst, "12: Retry sends an app's message again with its receipts and what it carried")

    # 40: a reset with its memory starts the submissions over: practice before it isn't the new teacher's to submit.
    de.log_answer(unit, True, key="r:1")
    check(ag.handin(unit, peek=True)["n"] == 1, "…(practice not submitted yet)")
    ag.reset(True, tmp / "hr-trash")
    check(ag.handin(unit, peek=True)["n"] == 0 and isinstance(ag.data().get("fresh_from"), float), "40: after a reset with its memory, earlier practice isn't offered to submit")
    de.log_answer(unit, True, key="r:2")
    check(ag.handin(unit, peek=True)["n"] == 1, "…what comes after it is")

    # C11: the first practice page the teacher opens says to tell them once how Submit works; not once they submitted.
    r = ag.tool("open_page", {"href": "#/de/review"})
    check("you see their work when they press Submit" in r["text"] and "isn't asking" in A.AG_PROMPT and "press Submit on its card, whenever they like" in A.AG_PROMPT,
          "C11: the first message and the first practice page tell the teacher to say once how Submit works (the rule against asking stays)")
    ag.handin(unit)
    r = ag.tool("open_page", {"href": "#/de/vocab"})
    check("Submit" not in r["text"], "…not once they have submitted something")
    check(".replace(/\\. They haven't (?:submitted anything|handed anything in) yet: .*$/, \"\")" in asst, "…and the card's pill leaves that line out")

    # 11: a submission made in a window of the manual course is never a report: it goes with the next message, in silence.
    coach.on_turn("ag:t", "user", "ok", None)
    t0 = time.time() - 0.5
    n_ev = len(hub.events)
    with de.window(False):
        de.post(f"unit/{UID}/check", {"score": 0.7})
    with de.window(True):
        logline(de, "write", "Über mich", id="w9", words=30)
        de.log("write", "Mein Tag", id="w8", words=30)
    ev = [x.get("tandem") for e, x in hub.events[n_ev:] if e == "de.activity"]
    rep = ag.report(t0)
    check(ev == [False, True] and "Check, " not in rep["text"] and "Mein Tag" in rep["text"],
          f"11: de.activity says which window the work was done in; a report leaves out a Check made in the manual course ({ev}, {rep['text'][:120]!r})")
    coach.context_block({"page": "x", "reported_upto": rep["upto"]}, "U", "", {}, "", session="s")
    block = coach.context_block({"page": "x"}, "U", "", {}, "", session="s")[0]
    check("Check, " in block and "70%" in block, f"…it goes with the next message (their_work), whatever a later report covered ({block[block.find('their work'):][:160]!r})")
    check("if (data.tandem === false) return refreshHandIn(600);" in tm and 'apiHeaders["X-Tandem"]' in tm
          and 'self.headers.get("X-Tandem")' in (HERE.parent.parent / "app" / "server.py").read_text(encoding="utf-8"),
          "…every request says whether its window is in Tandem, and a Tandem window asks for a report only for its own")


def _clip_de(card):
    return card.get("de") or card.get("front")


def mind_rc():
    import mind as M
    return M.RECORD_CHARS


# ----------------------------------------------------------------------------- the prompt, the thread, deletion

def prompt_and_threads(tmp, A, day):
    from profiles import Profiles
    import tutor_base
    import server
    profiles = Profiles(ROOT, Hub(), tutor_module=tutor_base)  # (tmp/pt: run())
    created = profiles.create("Zweite")
    pid = created["id"]
    coach = profiles.for_thread(f"ag:{pid}")
    check(coach is profiles.for_thread(f"ag:{pid}") and type(coach).__name__ == "Coach", "for_thread(\"ag:<pid>\"): that learner's Coach, one per learner")
    check(coach.de is profiles.api(pid) and profiles.for_thread("ag:").de is profiles.api(None), "…\"ag:\" alone is the first learner's")
    check(bool(raises(lambda: profiles.for_thread("ag:p-nobody"), LookupError)), "a removed learner's thread is no one's")
    de = coach.de
    p1 = coach.system_prompt()
    de.agentic.apply_plan([{"op": "scratch", "text": "changes all the time"}])
    st = de.state()
    de._mistake(st, "Akkusativ")
    de.save(st)
    de.post(f"unit/{UID}/step", {"step": "words"})
    p2 = coach.system_prompt()
    check(p1 == p2, "the system prompt stays the same all day, whatever changes (the process isn't restarted)")
    check(day.d.isoformat() in p1 and "changes all the time" not in p1, "…it has today's date, not the plan")
    for must in ("open_page", "give_card", "mark_done", "add_reminder", "add_task", "remember", "search_cards", "[App]", "since_last_time",
                 "recent_chat", "Stay inside what they've been taught", "How the course measures them", "exam_mode", "testout", "Card catalog"):
        check(must in p1, f"AG_PROMPT teaches {must}")
    check("```" not in p1 and "fenced block" not in p1, "the teacher's prompt has no block syntax left (its tools instead)")
    check("[From the app, not the" not in p1, "…nor the fix loop's \"[From the app, not the learner]\" messages (a tool's refusal is its result)")
    check("Going to another card or closing the panel sends you nothing" in p1 and "left something unfinished" not in p1,
          "the teacher's prompt: leaving a card or closing the panel isn't reported")
    # Everything the learner works on is a card of the day, in one list: a page the teacher opens too.
    check("Everything the learner works on beside it is a card of the day, in one list" in p1 and "the rule is still there, card 2" in p1
          and not re.search(r"\btabs?\b", p1),
          "the teacher's prompt: cards of the day, a page card among them, a card coming on stage beside the rule; no tabs")
    check("One exercise at a time" in p1 and "A reference page (a rule, a cheat sheet) may be a card of the day beside it" in p1
          and "One thing open at a time" not in p1, "…one exercise at a time, a reference page may be another card beside it")
    check("one click away for them: say so rather than opening it again" in p1, "…and it doesn't reopen what is already a card of today")
    check("panel (the card on stage, what it is and who opened it, and for a page card where they stand in it" in p1
          and "which are the card on stage's" in p1 and "closed (something you opened" not in p1,
          "…and it is told what the panel's line says (R12: where they stand in the card on stage)")
    tool = {t["name"]: t["description"] for t in A.TOOLS}
    check("as a card of today (a page card, one per page a day" in tool["open_page"] and "Card 3 (ag-YYYYMMDD#3) opened beside the chat" in tool["open_page"]
          and "tab" not in tool["open_page"], "open_page says it makes a card of today and how its result names it")
    check("page card" in tool["open_card"] and "page card" in tool["repeat_card"] and "page card" in tool["search_cards"] and "page card" in tool["get_card"],
          "open_card, repeat_card, search_cards and get_card say what they do with a page card")
    check("The learner sees only what they can open" in p1 and "read only by you" in p1 and "which the learner also sees" not in p1,
          "the teacher's prompt: only a card or a page shows in the chat, every other result is the teacher's to put in words")
    check("STEERING THE SESSION" not in p1 and "- wrap:" not in p1, "the catalog has no plan, choice or wrap cards")
    day.go(1)
    p3 = coach.system_prompt()
    check(p3 != p1 and day.d.isoformat() in p3, "a new day renders it again")
    day.go(-1)
    check(coach.tutor.COMPACT.startswith("/compact") and "plan" in coach.tutor.COMPACT and coach.tutor.COMPACT != de.tutor.COMPACT,
          "the Coach's /compact is Teacher mode's")

    # Deleting a profile drops its threads, the Teacher-mode one too.
    (tmp / "pt-workspace").mkdir()
    app = server.App(str(tmp / "pt-workspace"))
    app.deutsch.create("Dritte")
    pid3 = app.deutsch.listing()["profiles"][-1]["id"]
    app.assistant.threads[f"ag:{pid3}"] = {"session_id": "x"}
    app.assistant.threads[f"de:{pid3}"] = {"session_id": "y"}
    app.delete_profile(pid3)
    check(f"ag:{pid3}" not in app.assistant.threads and f"de:{pid3}" not in app.assistant.threads, "deleting a profile drops its ag: thread")


# ----------------------------------------------------------------------------- the assistant's hooks

class FakeProc:
    pid = -1

    def __init__(self):
        self.stdin = io.StringIO()

    def poll(self):
        return None


def hooks(tmp, A, fake):
    import assistant as AS
    from profiles import Profiles
    import tutor_base
    hub = Hub()  # (DEUTSCH_PROGRESS is tmp/hk: run())
    profiles = Profiles(ROOT, hub, tutor_module=tutor_base)
    de = profiles.api(None)
    pid = de.profile["id"]
    a = AS.Assistant(hub, None, str(tmp / "hk-threads.json"), profiles={"de": profiles, "pg": profiles, "ag": profiles})
    thread = f"ag:{pid}"
    a._enter(thread)
    a.proc = FakeProc()
    a.prompt = a.learn.system_prompt()
    a.seen_init = True
    NOTE3 = "Card 3 (ag-20261206#3) opened beside the chat: Hallo! · Grammar (no window of the app is open right now: it shows when they come back)"
    try:
        a.send("Hallo!", {"context": {"page": {"route": "teacher"}}, "label": "Teacher"}, thread=thread)
        sent = json.loads(a.proc.stdin.getvalue().splitlines()[-1])["message"]["content"]
        check("<app-context>" in sent and "course:" in sent and sent.rstrip().endswith("Hallo!"), "a message to the Coach carries the server's sections")
        rows = de.agentic.chat_turns()
        check(rows and rows[-1]["role"] == "user" and rows[-1]["text"] == "Hallo!" and de.agentic.data()["seen"].get("ts"), "on_turn: the user's message is logged, seen moves")
        # A reply with Tandem's tools in it (and a Read): the events, and what is logged.
        k = len(hub.events)
        a._handle({"type": "stream_event", "event": {"type": "content_block_start", "content_block": {"type": "tool_use", "id": "t1", "name": "mcp__tandem__write_notes"}}})
        a._handle({"type": "assistant", "message": {"id": "m1", "content": [{"type": "text", "text": "Hallo! Fangen wir an."}]}})
        a._handle({"type": "assistant", "message": {"id": "m2", "content": [
            {"type": "tool_use", "id": "t1", "name": "mcp__tandem__write_notes", "input": {"text": "SCRATCH-SECRET"}},
            {"type": "tool_use", "id": "t2", "name": "Read", "input": {"file_path": "x"}}]}})
        a._handle({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": "Notes saved"},
                                                           {"type": "tool_result", "tool_use_id": "t2", "content": [{"type": "text", "text": "FILE-CONTENTS"}]}]}})
        a._handle({"type": "assistant", "message": {"id": "m3", "content": [{"type": "tool_use", "id": "t3", "name": "mcp__tandem__open_page", "input": {"href": "#/de"}}]}})
        a._handle({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t3", "content": [{"type": "text", "text": NOTE3}]}]}})
        a._handle({"type": "assistant", "message": {"id": "m4", "content": [{"type": "tool_use", "id": "t4", "name": "mcp__tandem__give_card", "input": {}}]}})
        a._handle({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t4", "is_error": True,
                                                            "content": "<tool_use_error>InputValidationError: mcp__tandem__give_card</tool_use_error>"}]}})
        a._handle({"type": "assistant", "message": {"id": "m5", "content": [{"type": "text", "text": "Los geht's."}]}})
        a._handle({"type": "result", "result": "only the last part", "is_error": False})
        ev = hub.events[k:]
        check(("assistant.tool_start", {"id": "t1", "name": "mcp__tandem__write_notes", "thread": thread}) in ev,
              "assistant.tool_start: a tool's line from the moment its call starts")
        res = {d["id"]: d for e, d in ev if e == "assistant.tool_result"}
        check(res["t1"].get("text") == "Notes saved" and "text" not in res["t2"] and res["t3"]["text"] == NOTE3,
              "assistant.tool_result: a Tandem tool's line, never a Read's result")
        check(res["t4"]["isError"] and res["t4"]["text"] == "", "…the CLI's own refusal: no text (its markup isn't the app's line)")
        rows = de.agentic.chat_turns()
        check(rows[-1]["role"] == "assistant" and rows[-1]["text"] == "Hallo! Fangen wir an.\n\n[write_notes: Notes saved]\n\n[open_page: Card 3 (ag-20261206#3) opened beside the chat: Hallo! · Grammar]"
              "\n\n[give_card refused]\n\nLos geht's.", f"on_turn: the reply's whole text, a line per Tandem tool call in its place, its result without the notes after the card's name (finding 19) ({rows[-1]['text']!r})")
        check("FILE-CONTENTS" not in json.dumps(rows) and "SCRATCH-SECRET" not in json.dumps(rows), "…no file read, no tool's input")
        page = de.agentic.chat_page()["turns"]
        check(page[-1]["text"] == "Hallo! Fangen wir an.\n\nLos geht's.", "ag/chat (Earlier messages): the words, without the tool lines")
        n = len(rows)
        a.busy = False
        a.session_id = "0b5c7a1e-1111-2222-3333-444455556666"
        a.compact(thread=thread)
        a._handle({"type": "system", "subtype": "compact_boundary", "compact_metadata": {"pre_tokens": 10, "post_tokens": 2}})
        a._handle({"type": "result", "result": "Summary of it all", "is_error": False})
        queued = lambda: any(j.get("ref") == f"chat:{thread}@{a.session_id}" for j in de.mind.jobs())
        until = time.monotonic() + 5  # (on_compacted runs on a thread of its own)
        while not queued() and time.monotonic() < until:
            time.sleep(0.02)
        check(len(de.agentic.chat_turns()) == n, "a compaction's summary isn't logged as a reply")
        check(queued(), "on_compacted: the Learner Mind's chat ingest is queued")
        a.busy = False
        a.session_id = None
        a.send("Weiter", {"context": {}, "label": "Teacher"}, thread=thread)
        sent = json.loads(a.proc.stdin.getvalue().splitlines()[-1])["message"]["content"]
        check("recent_chat" in sent.replace(" ", "_") and "Fangen wir an" in sent and "[open_page: Card 3 (ag-20261206#3) opened beside the chat: Hallo! · Grammar]" in sent,
              "WANTS_SESSION: a lost session gets recent_chat, with what the teacher did")
        a.busy = False
        a._enter("de")
        a.proc = FakeProc()
        a.prompt = a.learn.system_prompt()
        a.send("Hi tutor", {"context": {"page": {"x": 1}}, "label": "Today"}, thread="de")
        a._handle({"type": "assistant", "message": {"id": "m9", "content": [{"type": "text", "text": "Hi!"}]}})
        a._handle({"type": "result", "result": "Hi!", "is_error": False})
        check(not any(r["text"] in ("Hi tutor", "Hi!") for r in de.agentic.chat_turns()), "the tutor's thread is untouched (no hooks)")
    finally:
        if a.idle:
            a.idle.cancel()
        a.proc = None
        a.busy = False


class Spawn:
    """subprocess.Popen for the assistant, recording each command: a process that reads nothing and says nothing until
    closed, whose group is a sleeper of the check's own (what _kill signals)."""

    def __init__(self):
        import subprocess
        self.popen, self.cmds, self.procs = subprocess.Popen, [], []  # (the real one: the check puts this in its place)

    def __call__(self, cmd, **kw):
        self.cmds.append(cmd)
        p = type("Proc", (), {})()
        p.sleeper = self.popen(["sleep", "60"], start_new_session=True)
        p.pid, p.stdin, p.stderr = p.sleeper.pid, io.StringIO(), io.StringIO("")
        r, p.w = os.pipe()
        p.stdout = os.fdopen(r)
        p.poll = lambda: None
        p.wait = lambda timeout=None: 0
        self.procs.append(p)
        return p

    def close(self):
        for p in self.procs:
            if p.sleeper.poll() is None:
                p.sleeper.kill()
            p.sleeper.wait()
            try:
                os.close(p.w)
            except OSError:
                pass


def assistant_more(tmp, A):
    """The assistant with Tandem: a reset elsewhere forgets the session everywhere, a teacher without its tools, the
    CLI's own tool errors, a refusal's line, and a reply's hooks running while it's still the turn's."""
    import assistant as AS
    from profiles import Profiles
    import tutor_base
    hub = Hub()
    profiles = Profiles(ROOT, hub, tutor_module=tutor_base)  # (DEUTSCH_PROGRESS is tmp/as: run())
    de = profiles.api(None)
    ag = de.agentic
    de.post("ag/enter", {})
    thread = ag.thread()
    old, other = "0b5c7a1e-1111-2222-3333-444455556666", "1c5c7a1e-1111-2222-3333-444455556666"
    spawn = Spawn()
    real = AS.subprocess.Popen
    AS.subprocess.Popen = spawn
    mk = lambda name: AS.Assistant(hub, None, str(tmp / f"as-{name}.json"), profiles={"de": profiles, "pg": profiles, "ag": profiles})
    a, b = mk("a"), mk("b")
    page = {"context": {}, "label": "Tandem"}
    resumed = lambda: "--resume" in spawn.cmds[-1] and spawn.cmds[-1][spawn.cmds[-1].index("--resume") + 1]
    try:
        for x in (a, b):
            x.claude = "claude"
        # Before a reset: a window's session is resumed (by this server and the other).
        a.send("Hallo", page, thread=thread)
        a.session_id, a.busy = old, False
        a._store()
        b.send("Hallo", page, thread=thread, session=old, epoch=ag.epoch())
        b.busy = False
        check(resumed() == old, "(the other server takes up the window's session)")
        # A reset (another window, the other server): neither resumes the old conversation, whatever a window holds.
        ag.reset(False, tmp / "as-trash")
        a.send("Neu", page, thread=thread, session=old, epoch=None)
        a.busy = False
        check(not resumed() and a.session_id is None and a.threads[thread]["epoch"] == ag.epoch(),
              "after a reset: a new conversation, not the old session (the thread keeps the reset's epoch)")
        b.send("Neu", page, thread=thread, session=old, epoch=None)
        b.busy = False
        check(not resumed() and b.session_id is None, "…on the other server too, which held the old session")
        a.send("Hi tutor", page, thread="de", session=other)
        a.busy = False
        check(resumed() == other, "the tutor's thread still takes up a window's session")

        # A teacher whose tools didn't load says so, and starts again on the next message.
        a._enter(thread)
        a.prompt = "x"
        k = len(hub.events)
        a._handle({"type": "system", "subtype": "init", "session_id": other, "tools": ["Read"]})
        check(any(e == "assistant.error" for e, _ in hub.events[k:]) and a.prompt is None, "Tandem's process without its tools: an error, and a new process next time")
        a.prompt, k = "x", len(hub.events)
        a._handle({"type": "system", "subtype": "init", "session_id": other, "tools": ["Read", "mcp__tandem__open_page"]})
        check(not any(e == "assistant.error" for e, _ in hub.events[k:]) and a.prompt == "x", "…with them: nothing said")
        a._enter("de")
        a.prompt, k = "x", len(hub.events)
        a._handle({"type": "system", "subtype": "init", "session_id": other, "tools": ["Read"]})
        check(not any(e == "assistant.error" for e, _ in hub.events[k:]) and a.prompt == "x", "…the tutor has none to load")

        # A reply's tool lines: the CLI's own error (either markup) is no line of the app's; the app's refusal is.
        a._enter(thread)
        a.proc = None
        a.send("Weiter", page, thread=thread)  # (its process started for it)
        k = len(hub.events)
        a._handle({"type": "assistant", "message": {"id": "q1", "content": [{"type": "tool_use", "id": "o1", "name": "mcp__tandem__open_page", "input": {}}]}})
        a._handle({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "o1", "is_error": True,
                                                           "content": "<\\tool_use_error>Error: No such tool available<\\/tool_use_error>"}]}})
        a._handle({"type": "assistant", "message": {"id": "q2", "content": [{"type": "tool_use", "id": "g1", "name": "mcp__tandem__give_card", "input": {}}]}})
        a._handle({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "g1", "is_error": True,
                                                           "content": [{"type": "text", "text": "card 2 (lesson) is still open: wait"}]}]}})
        res = {d["id"]: d for e, d in hub.events[k:] if e == "assistant.tool_result"}
        check(res["o1"]["isError"] and res["o1"]["text"] == "", "the CLI's error markup (<\\tool_use_error>) isn't shown as the tool's line")

        # The reply's hooks run while the turn is still busy: a send meanwhile is refused; done is the turn's own.
        coach, tried = a.learn, []

        def on_turn(*x, _real=coach.on_turn):
            try:
                a.send("Hi", page, thread="de")
                tried.append("sent")
            except RuntimeError as e:
                tried.append(str(e))
            return _real(*x)
        coach.on_turn = on_turn
        try:
            a._handle({"type": "assistant", "message": {"id": "q3", "content": [{"type": "text", "text": "Gut."}]}})
            a._handle({"type": "result", "result": "Gut.", "is_error": False})
        finally:
            del coach.on_turn
        done = [d for e, d in hub.events[k:] if e == "assistant.done"]
        check(tried and "still answering" in tried[0] and done and done[-1]["thread"] == thread and not a.busy,
              f"a send while a reply's hooks run is refused; its done is the teacher's ({tried})")
        last = ag.chat_turns()[-1]["text"]
        check(last.endswith("Gut.") and "[give_card refused: card 2 (lesson) is still open: wait]" in last and "[open_page refused]" in last,
              f"the reply logged with its tool lines: the app's refusal with why, the CLI's without ({last!r})")
    finally:
        AS.subprocess.Popen = real
        for x in (a, b):
            if x.idle:
                x.idle.cancel()
            x.proc, x.busy = None, False
        spawn.close()


# ----------------------------------------------------------------------------- the activity event, the setting

def settings_and_events(tmp, A):
    hub = Hub()
    de = api(tmp / "e1", hub=hub)
    de.log("step", f"{UID} · words")
    ev = [d for e, d in hub.events if e == "de.activity"]
    check(ev and ev[-1]["type"] == "step" and ev[-1]["profile"] == "t" and isinstance(ev[-1]["ts"], float) and ev[-1]["signal"] == "progress",
          "DeutschAPI.log publishes de.activity {profile, type, ts, signal}")
    check(ev[-1]["ts"] == de.recent(1)[0]["ts"], "…with the log line's own time (what ag/report reads after)")
    st = de.get("state", {})[1]
    check(st["settings"]["background_model"] == "sonnet", "background_model: sonnet by default")
    check(de.post("settings", {"background_model": "haiku"})[1]["settings"]["background_model"] == "haiku", "…set to haiku")
    check(de.post("settings", {"background_model": "--dangerously-skip"})[1]["settings"]["background_model"] == "haiku", "…a value that isn't a model is refused (the last one kept)")
    check(de.post("settings", {"background_model": ""})[1]["settings"]["background_model"] == "", "…\"\" is Claude Code's own default")

    # Stage 1 runs when the app starts (used set), and at midnight while it lives.
    prog = tmp / "e2"
    de = api(prog)
    de.post("ag/enter", {})
    rid = remind(de, in_days=1)["applied"][0]["id"]
    A._day.go(1)
    de2 = api(prog)
    check(item(de2, rid)["status"] == "due", "the sweep runs when the app starts")
    A._day.go(-1)
    t = de2.agentic._timer
    check(t is not None and t.daemon and t.is_alive(), "a daemon timer waits for the next midnight")
    de2.shutdown(stt=False)
    t.join(1)
    check(not t.is_alive(), "…and stops with the profile")


# ----------------------------------------------------------------------------- stage 2: the daily planner

def plan(*adds, keep=(), drop=(), note=""):
    """A planner's answer."""
    return {"keep": list(keep), "drop": list(drop), "add": [a if isinstance(a, dict) else {"text": a, "why": f"why {a}"} for a in adds], "note": note}


def open_tasks(de):
    return [t for t in de.agentic.data()["tasks"] if t["status"] == "open"]


def planner(tmp, A, day, fake, real_spawn):
    d0 = day.d
    iso = d0.isoformat()
    hub = Hub()
    prog = tmp / "p1"
    de = api(prog, hub=hub)
    ag = de.agentic
    fake.calls.clear()
    check(de.get("ag/state", {})[1]["planned"] is None and not fake.planner_calls(), "never used: no plan, no call")

    # The first plan: when Teacher mode is opened, from stage 1, the scratchpad and the course.
    r_due = remind(de, text="Re-test the words of unit 1", on=iso, target={"unit": UID, "section": "words"})["applied"][0]["id"]
    r_wait = remind(de, text="Ask about the trip", in_days=3)["applied"][0]["id"]
    ag.apply_plan([{"op": "scratch", "text": "Working on: articles. Fast with words."}])
    fake.answer = plan({"text": "Warm-up: three articles in the chat", "why": "first day"},
                       {"text": "Re-test the words", "why": "due today", "from": r_due},
                       {"text": "Unit 1 grammar", "why": "next open section", "target": {"unit": UID, "section": "grammar"}},
                       note="Start gently.")
    st = de.post("ag/enter", {})[1]
    calls = fake.planner_calls()
    check(len(calls) == 1, f"opening Teacher mode starts today's plan: one Claude call ({len(calls)})")
    c = calls[0]
    check(c["system"] == A.PLAN_SYSTEM and not c.get("tools") and not c.get("allow"), "the planner's call: its own system prompt, no tools")
    check(c["model"] == "sonnet", f"…with the background model, sonnet by default ({c['model']})")
    p = c["prompt"]
    check(all(s in p for s in (iso, day.d.strftime("%A"), r_due, "Re-test the words of unit 1", "due today", "Working on: articles.",
                                UID, "REVIEW CARDS DUE", "Waiting, not due yet: 1", "OPEN TASKS")), "the prompt: today, due reminders with ids, the scratchpad, the course, reviews")
    check(r_wait not in p, "…not the reminders still waiting (only how many)")
    tasks = st["tasks"]
    check(st["planned"] == iso and st["planning"] is False and len(tasks) == 3, f"the plan lands: planned today, 3 open tasks ({st['planned']}, {len(tasks)})")
    check([t["text"] for t in tasks] == ["Warm-up: three articles in the chat", "Re-test the words", "Unit 1 grammar"], "…in the planner's order")
    check(all(re.fullmatch(r"k[0-9a-f]{6}", t["id"]) and t["day"] == iso and t["status"] == "open" and t["why"] for t in tasks), "tasks: k + 6 hex, today's, open, with why")
    check(tasks[1]["from"] == r_due and tasks[1]["target"] == {"unit": UID, "section": "words"}, "a task from a reminder takes the reminder's target")
    ev = [d for e, d in hub.events if e == "de.agentic"]
    check(ev == [{"profile": "t", "planned": iso, "tasks": 3}], f"the de.agentic event {{profile, planned, tasks}} ({ev})")
    sec = ag.sections()["tasks"]
    check(isinstance(sec, list) and all(t["id"] in json.dumps(sec) for t in tasks) and "why: due today" in json.dumps(sec)
          and "Start gently." in json.dumps(sec), "the tasks reach the teacher with ids, why and the planner's note")

    # Once a day, in this server and another.
    de.get("ag/state", {})
    de.post("ag/enter", {})
    other = api(prog)
    other.get("ag/state", {})
    check(len(fake.planner_calls()) == 1, "once a day: ag/state again, ag/enter again, another server: no second call")

    # The next day: kept ones keep their ids; one not mentioned is carried over (room); one done stays done.
    ids = [t["id"] for t in tasks]
    ag.apply_plan([{"op": "task", "id": ids[0], "status": "done"}])
    day.go(1)
    fake.answer = plan("Unit 1 read", keep=[ids[1]])
    st = de.get("ag/state", {})[1]
    now = [t["id"] for t in st["tasks"]]
    check(len(fake.planner_calls()) == 2 and st["planned"] == day.d.isoformat(), "a new day: a new plan")
    check(now[1:] == [ids[1], ids[2]] and now[0] not in ids, f"stable ids across days: kept and carried over keep theirs, after the new one ({now})")
    p = fake.planner_calls()[-1]["prompt"]
    check(ids[1] in p and ids[2] in p and "Unit 1 grammar" in p and f"made {iso}" in p, "the prompt has yesterday's open tasks with ids")
    check(f"(from {iso})" in json.dumps(ag.sections()["tasks"]) and next(t for t in ag.data()["tasks"] if t["id"] == ids[0])["status"] == "done",
          "a task from an earlier day says so to the teacher; a done one stays done")

    # No room: five new ones; those it didn't mention are dropped.
    day.go(1)
    fake.answer = plan("A", "B", "C", "D", "E")
    de.get("ag/state", {})
    left = {t["id"]: t for t in ag.data()["tasks"]}
    check([t["text"] for t in open_tasks(de)] == ["A", "B", "C", "D", "E"], "five new ones fill the day")
    check(all(left[i]["status"] == "dropped" and "no room" in (left[i].get("closed_by") or "") for i in now), "…the ones it didn't mention are dropped when there's no room")

    # A bad answer: every part checked.
    day.go(1)
    five = [t["id"] for t in open_tasks(de)]
    fake.answer = plan({"text": "x" * 400, "why": "y" * 400},
                       {"text": "Bad unit", "why": "w", "target": {"unit": "z9-99"}},
                       {"text": "Bad section", "why": "w", "target": {"unit": UID, "section": "dance"}},
                       {"text": "Bad point", "why": "w", "target": {"unit": UID, "point": "not-a-point"}},
                       {"text": "Bad from", "why": "w", "from": "t000000"},
                       {"text": "   ", "why": "empty"},
                       {"text": "Good target", "why": "w", "target": {"unit": UID, "section": "grammar", "point": ""}},
                       {"text": "B", "why": "the same as a kept one"},
                       "One", "Two", "Three", "Four",
                       keep=[five[1], five[1], "k000000", 7], drop=[five[0], "kzzzzzz"], note="n" * 900)
    fake.answer["add"].insert(6, "not an object")
    res = ag.plan_day()
    tl = open_tasks(de)
    texts = [t["text"] for t in tl]
    check(res and len(tl) == 5 and res["tasks"] == 5, f"at most 5 open tasks, whatever it answers ({len(tl)})")
    check(five[1] in [t["id"] for t in tl] and texts.count("B") == 1, "a kept id once, with its id; the same text isn't added again")
    check(len(texts[0]) == A.TEXT_MAX and len(tl[0]["why"]) == A.WHY_MAX and len(ag.data()["plan_note"]["text"]) == A.NOTE_MAX, "texts, why and the note clipped")
    check(not any(t.startswith("Bad") for t in texts) and "" not in texts, "a target or a from that doesn't exist, or no text: refused")
    check(next(t for t in tl if t["text"] == "Good target")["target"] == {"unit": UID, "section": "grammar"}, "…an empty target field is no field")
    why = " ".join(res["refused"])
    check("'k000000'" in why and "'kzzzzzz'" in why and "z9-99" in why and "dance" in why and "t000000" in why and "at most 5" in why,
          "unknown ids ignored; every refusal said (for the log)")
    gone = {t["id"]: t["status"] for t in ag.data()["tasks"]}
    check(gone[five[0]] == "dropped" and all(gone[i] == "dropped" for i in five[2:]), "a drop drops; the rest had no room")
    fake.answer = {"keep": "x", "drop": None, "add": "nope", "note": 5}
    day.go(1)
    res = ag.plan_day()
    check(res and not res["added"] and not res["kept"] and res["tasks"] == 5 and ag.data()["planned"] == day.d.isoformat(),
          "an answer of the wrong shape: nothing added or kept, what was open carried over, no error")
    day.d = d0

    # The claim: a second caller doesn't run it; a stale claim is taken over and the stale planner's answer discarded.
    held = []
    A.Agentic._spawn = lambda self, fn, *args: held.append((fn, args))
    try:
        prog = tmp / "p2"
        a, b = api(prog), api(prog)
        fake.calls.clear()
        st = a.post("ag/enter", {})[1]
        check(len(held) == 1 and st["planning"] is True and isinstance(a.agentic.data()["planning"], float), "the claim: planning set in the store, ag/state says planning")
        check(a.agentic.sections()["tasks"] == "Today's plan is being prepared.", "…and the teacher is told the plan is being prepared")
        check(b.get("ag/state", {})[1]["planning"] is True and len(held) == 1, "another server: no second planner while the claim is fresh")
        a.agentic._mutate(lambda d: d.update(planning=d["planning"] - A.PLANNING_STALE - 60))
        check(b.get("ag/state", {})[1]["planning"] is True and len(held) == 2, "a stale claim (10 minutes) is taken over")
        fake.answer = plan("From the second server")
        held[1][0](*held[1][1])
        fake.answer = plan("From the stale planner")
        out = held[0][0](*held[0][1])
        check(out is None and [t["text"] for t in open_tasks(a)] == ["From the second server"], "…the stale planner's answer is discarded, the new one stands")
        check(len(fake.planner_calls()) == 2, "(each claim made one call)")
        a.agentic._mutate(lambda d: d.update(planned=None, planning=time.time() - A.PLANNING_STALE - 60))
        check(a.get("ag/state", {"peek": "1"})[1]["planning"] is False and len(held) == 2, "a stale claim isn't \"planning\"; ?peek=1 starts nothing")
    finally:
        A.Agentic._spawn = lambda self, fn, *args: fn(*args)

    # On a thread: ag/state answers while Claude thinks.
    import threading
    A.Agentic._spawn = real_spawn
    try:
        hub = Hub()
        de = api(tmp / "p3", hub=hub)
        fake.gate = threading.Event()
        fake.answer = plan("Threaded")
        t0 = time.time()
        st = de.post("ag/enter", {})[1]
        check(time.time() - t0 < 3 and st["planning"] is True and not st["tasks"], "the call runs in the background: ag/state answers at once, planning")
        fake.gate.set()
        de.agentic._plan_thread.join(10)
        st = de.get("ag/state", {})[1]
        check(st["planning"] is False and [t["text"] for t in st["tasks"]] == ["Threaded"] and ("de.agentic", {"profile": "t", "planned": d0.isoformat(), "tasks": 1}) in hub.events,
              "…then the plan lands and is published")
    finally:
        fake.gate = None
        A.Agentic._spawn = lambda self, fn, *args: fn(*args)

    # Idle for a week: no plan until Teacher mode is opened again.
    de = api(tmp / "p4")
    de.post("ag/enter", {})
    de.agentic._mutate(lambda d: d.update(used=time.time() - 8 * 86400, seen={"ts": time.time() - 8 * 86400}))
    day.go(1)
    n = len(fake.planner_calls())
    st = de.get("ag/state", {})[1]
    check(len(fake.planner_calls()) == n and st["planned"] == d0.isoformat() and st["planning"] is False, "unused for 7 days: ag/state makes no plan")
    de.agentic._midnight()
    check(len(fake.planner_calls()) == n, "…nor the midnight sweep")
    st = de.post("ag/enter", {})[1]
    check(len(fake.planner_calls()) == n + 1 and st["planned"] == day.d.isoformat(), "opening Teacher mode again plans the day")
    day.go(1)
    de.agentic._mutate(lambda d: d.update(used=time.time() + 86400))  # (used yesterday, as the moved day sees it)
    de.agentic._midnight()
    check(len(fake.planner_calls()) == n + 2 and de.agentic.data()["planned"] == day.d.isoformat(), "while it's in use, the midnight sweep plans the new day")
    de.shutdown(stt=False)
    day.d = d0

    # Failures back off (10 min, 1 h, 4 h, then the next day) and never reach a request.
    hub = Hub()
    de = api(tmp / "p5", hub=hub)
    ag = de.agentic
    ag.apply_plan([{"op": "scratch", "text": "Still here."}])
    fake.error = RuntimeError("Claude didn't answer: overloaded")
    try:
        n = len(fake.planner_calls())
        status, st = de.post("ag/enter", {})
        f = ag.data()["plan_fail"]
        check(status == 200 and st["planned"] is None and st["planning"] is False and f["n"] == 1 and "overloaded" in f["error"],
              "a failed plan: ag/state answers, the failure is kept")
        sec = ag.sections()
        check("course" in sec and sec.get("scratchpad") == "Still here." and sec.get("tasks", [""])[0] == "none open today" and "app_note" not in sec,
              "…the teacher's context sections work without it")
        check("Today's plan couldn't be made (RuntimeError: Claude didn't answer: overloaded): plan the day yourself with add_task" in json.dumps(sec["tasks"]),
              f"…and its tasks say the plan couldn't be made, and that it plans the day itself (7) ({sec['tasks']})")
        back = lambda s: ag._mutate(lambda d: d["plan_fail"].update(at=d["plan_fail"]["at"] - s))
        tries = []
        for wait, runs in ((0, False), (9 * 60, False), (2 * 60, True), (50 * 60, False), (11 * 60, True), (3 * 3600, False), (3700, True),
                           (86400, False)):
            back(wait)
            f = ag.data()["plan_fail"]
            before = len(fake.planner_calls())
            de.get("ag/state", {})
            tries.append(len(fake.planner_calls()) > before)
            check(tries[-1] == runs, f"back-off: {'a retry' if runs else 'no retry'} {round((time.time() - f['at']) / 60)} min after failure {f['n']}")
        check(ag.data()["plan_fail"]["n"] == 4 and len(fake.planner_calls()) == n + 4, "four tries in a day at most")
        check(all(d.get("failed") and d["planned"] is None for e, d in hub.events if e == "de.agentic"), "without a plan, only failed events")
        day.go(1)
        fake.error = None
        fake.answer = plan("After a bad day")
        st = de.get("ag/state", {})[1]
        check(st["planned"] == day.d.isoformat() and ag.data()["plan_fail"] is None and st["tasks"][0]["text"] == "After a bad day", "the next day it tries again; success clears the failures")
    finally:
        fake.error = None
        day.d = d0

    # The model: the learner's background_model setting; "" is Claude Code's own default (no --model).
    de = api(tmp / "p6")
    de.post("settings", {"background_model": "haiku"})
    de.post("ag/enter", {})
    check(fake.planner_calls()[-1]["model"] == "haiku", "the setting's model is passed (haiku)")
    de.post("settings", {"background_model": ""})
    day.go(1)
    de.get("ag/state", {})
    check(fake.planner_calls()[-1]["model"] is None, "…\"\" passes model=None (the CLI's default)")
    check(de.background_model() is None and api(tmp / "p7").background_model() == "sonnet", "DeutschAPI.background_model: the setting, sonnet by default")
    day.d = d0


# ----------------------------------------------------------------------------- exercises are cards; the cards' history

def cards_rule(tmp, A, day, fake, real_spawn):
    import fnmatch
    import threading
    import playground as P
    # The prompts: every exercise is a page or a card, never questions in the chat.
    chat_work = re.compile(r"(questions|sentences|quiz|probe|warm-up|exercise)s?[^.\n]{0,40}\bin the chat\b", re.I)
    allowed = re.compile(r"never (ask )?(exercise )?questions in the chat", re.I)
    for name, text in (("AG_PROMPT", A.AG_PROMPT), ("PLAN_SYSTEM", A.PLAN_SYSTEM)):
        bad = [m.group(0) for m in chat_work.finditer(text) if not allowed.search(text[max(0, m.start() - 20):m.end()])]
        check(not bad, f"{name} never sets work in the chat ({bad})")
    check("Every exercise is a page of the course or a card: never ask exercise questions in the chat." in A.AG_PROMPT
          and "the chat records nothing" in A.AG_PROMPT, "AG_PROMPT states the rule, with its reason")
    check("A quick check is the course's own practice for it, or \"a short card\" when the course has none" in A.PLAN_SYSTEM
          and "never questions in the chat" in A.PLAN_SYSTEM,
          "PLAN_SYSTEM: tasks never ask for work in the chat; a quick check is the course's own practice, a short card when it has none")
    # (R19, finding 20: the planner names the course's own page for a re-check or a probe, as the teacher's "Reuse first")
    check("Reuse first, as the teacher does" in A.PLAN_SYSTEM and "with a short card\"" not in A.PLAN_SYSTEM
          and "a short card only when the course has nothing for it" in A.PLAN_SYSTEM,
          "PLAN_SYSTEM: reuse first; the warm-up and the probes name the course's page, a short card only when it has nothing")
    check("Tandem has no start button" in A.AG_PROMPT and "propose where to start" in A.AG_PROMPT, "AG_PROMPT: the first message, with no start button")

    # Waiting for the day's plan: plan_wait while a planner is on it, and an event when a run ends either way.
    hub = Hub()
    de = api(tmp / "w1", hub=hub)
    A.Agentic._spawn = real_spawn
    try:
        fake.gate = threading.Event()
        fake.answer = plan("Waited for")
        st = de.post("ag/enter", {})[1]
        check(st["plan_wait"] is True and st["planning"] is True, "ag/enter starts the planner at once: plan_wait while it's on it")
        check(de.get("ag/state", {"peek": "1"})[1]["plan_wait"] is True, "…peek says so too")
        fake.gate.set()
        de.agentic._plan_thread.join(10)
        st = de.get("ag/state", {"peek": "1"})[1]
        check(st["plan_wait"] is False and st["tasks"], "…and not once the plan is there")
    finally:
        fake.gate = None
        A.Agentic._spawn = lambda self, fn, *args: fn(*args)
    d0 = day.d
    hub2 = Hub()
    de2 = api(tmp / "w2", hub=hub2)
    fake.error = RuntimeError("overloaded")
    try:
        st = de2.post("ag/enter", {})[1]
        check(st["plan_wait"] is False, "a failed run: nothing to wait for")
        ev = [d for e, d in hub2.events if e == "de.agentic"]
        check(ev == [{"profile": "t", "planned": None, "failed": True}], f"…and de.agentic says it failed ({ev})")
        check(de2.get("ag/state", {})[1]["plan_wait"] is False, "backing off: nothing to wait for")
    finally:
        fake.error = None
    check(api(tmp / "w3").get("ag/state", {})[1]["plan_wait"] is False, "never used: nothing to wait for")
    day.d = d0

    # The index of the teacher's cards.
    de = api(tmp / "i1")
    de.post("settings", {"auto_cards": False})
    ag, pg = de.agentic, de.playground
    de.post("ag/enter", {})
    sid = "ag-" + day.d.strftime("%Y%m%d")
    ex = {"type": "exercises", "title": "den, einen", "level": "A1", "intro": "Fill the gaps.", "items": [
        {"type": "gap", "prompt": "Ich trinke ___ Kaffee.", "answers": ["einen"]},
        {"type": "gap", "prompt": "Siehst du ___ Tisch?", "answers": ["den"]},
        {"type": "gap", "prompt": "Wir haben ___ Garten.", "answers": ["keinen"]}]}
    ag.add_card(dict(ex))
    idx = ag.index_path.read_text()
    check(f"{sid}#1 · {day.d.isoformat()} · exercises · den, einen · A1 · open" in idx, "cards.md: a line for a card when it's added")
    ag.add_card({**ex, "title": "den, einen, keinen", "replace": True})
    check(f"{sid}#1 · {day.d.isoformat()} · exercises · den, einen, keinen" in ag.index_path.read_text(), "…written again when it's replaced")
    pg.submit(sid, 1, {"score": 0.5, "summary": "1 of 2 right", "errors": [{"wrong": "ein", "right": "einen", "topic": "Akkusativ"}]})
    idx = ag.index_path.read_text()
    check(f"{sid}#1" in idx and "done 50% · 1 of 2 right · missed: Akkusativ" in idx, "…and when it's submitted: score, result, missed topics")
    day.go(1)
    sid2 = "ag-" + day.d.strftime("%Y%m%d")
    ag.add_card({"type": "lesson", "title": "Dativ", "level": "A1", "body": "dem, einem"})
    lines = [ln for ln in ag.index_path.read_text().splitlines() if ln.startswith("ag-")]
    check([ln.split(" · ")[0] for ln in lines] == [f"{sid2}#1", f"{sid}#1"], f"newest first, refs stable across days ({[ln[:14] for ln in lines]})")
    check(all(len(ln) < 400 for ln in lines), "short lines (grep-able)")
    days = de.get("ag/cards", {})[1]
    check(days["today"] == day.d.isoformat() and [d["sid"] for d in days["days"]] == [sid2, sid] and days["days"][1]["done"] == 1
          and days["days"][0]["open"] == 1, "GET ag/cards: the days with cards, newest first, with counts")
    deny = A.deny_rules(de.prog)
    check(any(fnmatch.fnmatch(str(ag.index_path), r[len("Read(/"):-1]) for r in deny) and set(deny) == set(de.tutor.deny_rules()),
          "the other tutors' deny rule covers agentic/cards.md")
    check("agentic/cards.md" in ag.coach()._render() and "search_cards finds any card" in A.AG_PROMPT, "the teacher is told how to find its cards")

    # Again: an old card copied onto today's container as a new card.
    pg.submit(sid2, 1, {"summary": "read"})
    status, out = de.post("ag/again", {"ref": f"{sid}#1"})
    s2 = pg.session(sid2)
    check(status == 200 and out["sid"] == sid2 and out["card"]["n"] == 2 and out["again"] == f"{sid}#1", "again: a new card on today's container, on top")
    check(s2["cards"][1]["spec"]["title"] == "den, einen, keinen" and s2["cards"][1]["state"] == "open" and s2["cards"][1]["again"] == f"{sid}#1",
          "…a copy of the card's spec, open, saying what it copies")
    check(pg.session(sid)["cards"][0]["state"] == "done", "…the old card is left as it was")
    check(f"{sid2}#2" in ag.index_path.read_text() and f"again of {sid}#1" in ag.index_path.read_text(), "…and in the index")
    check(bool(raises(lambda: ag.again(f"{sid}#1"), P.CardError, "still open")), "again: one open card at a time")
    ev0 = len(de.state()["evidence"])
    pg.submit(sid2, 2, {"score": 1, "summary": "2 of 2"})
    check(len(de.state()["evidence"]) == ev0, "(a card done again is no new evidence of their level)")
    check(bool(raises(lambda: ag.again("ag-19990101#1"), P.CardError, "no cards on that day")), "again refuses a day without cards")
    check(bool(raises(lambda: ag.again(f"{sid}#9"), P.CardError, "no card")), "…a number that day hasn't")
    check(bool(raises(lambda: ag.again("pg-1#1"), P.CardError, "ag-YYYYMMDD#n")), "…and anything that isn't a ref")
    meta_sid = "ag-20200101"
    pg._save({"id": meta_sid, "title": "x", "focus": "", "minutes": 0, "created": time.time(), "status": "open", "container": True,
              "cards": [{"n": 1, "spec": {"type": "plan", "title": "x", "level": "A1", "body": "x"}, "state": "done"}], "memo": None})
    check(bool(raises(lambda: ag.again(f"{meta_sid}#1"), P.CardError, "can't be done again")), "…and a meta card")
    check(bool(raises(lambda: de.post("ag/again", {"ref": "nope"}), ValueError, "ag-YYYYMMDD#n")), "ag/again refuses with why (a 400)")
    # A picture card done again: its photo copied while the file is there; when it's gone, found again.
    pic = {"type": "picture", "title": "Am Bahnhof", "level": "A1", "intro": "Describe it.", "tasks": ["What do you see?"],
           "image": {"query": "train station", "want": "a station", "file": f"{meta_sid}/1-0.jpg", "description": "a station"}}
    img = pg.dir / "img" / meta_sid
    img.mkdir(parents=True, exist_ok=True)
    (img / "1-0.jpg").write_bytes(b"jpg")
    s = pg.session(meta_sid)
    s["cards"].append({"n": 2, "spec": pic, "state": "done"})
    pg._save(s)
    try:
        P.check_card(json.loads(json.dumps(pic)))
        ok_pic = True
    except P.CardError:
        ok_pic = False
    if ok_pic:
        out = ag.again(f"{meta_sid}#2")
        n = out["card"]["n"]
        f = out["card"]["spec"]["image"].get("file")
        check(out["card"]["state"] == "open" and f == f"{sid2}/{n}-0.jpg" and (pg.dir / "img" / f).read_bytes() == b"jpg",
              "again: a picture card's photo is copied, the card open at once")
        w = {"query": "x", "want": "y", "file": "gone/1-0.jpg", "credit": "c"}
        check(pg._copy_pictures({"type": "picture", "image": w}, sid2, 9) is False and "file" not in w and "credit" not in w,
              "…a missing photo: the found fields go, so it's searched again")
    else:
        check(False, "the picture card for the again check is valid")
    day.d = d0


def a_day_ago(ag):
    """The checks move the day (agentic._day), not the clock: what the teacher did to the plan a moment ago is put a day
    back, as if it were yesterday's (the planner leaves what the teacher touched in the last hours alone)."""
    ag._mutate(lambda d: [t.update(created=(t.get("created") or time.time()) - 86400, **({"touched": t["touched"] - 86400} if t.get("touched") else {}))
                          for t in d["tasks"]])


def planner_more(tmp, A, day, fake, real_spawn):
    """The planner and what it leaves: who made a task it drops, a deferred task the next day, closed reminders after a
    month, its claim when the app quits, and opening Tandem after a week away."""
    import threading
    d0 = day.d
    try:
        # A teacher's task the planner drops stays the teacher's: closed_by says who closed it.
        de = api(tmp / "pm1")
        ag = de.agentic
        fake.answer = plan()
        de.post("ag/enter", {})
        t1 = ag.tool("add_task", {"text": "A card on sein"})["text"].split("(")[-1].rstrip(")")
        t2 = ag.tool("add_task", {"text": "A card on haben"})["text"].split("(")[-1].rstrip(")")
        day.go(1)
        a_day_ago(ag)
        fake.answer = plan("A", "B", "C", "D", "E", drop=[t1])
        de.get("ag/state", {})
        ts = {t["id"]: t for t in ag.data()["tasks"]}
        check(ts[t1]["by"] == "teacher" and ts[t1].get("closed_by") == "planner" and ts[t1]["status"] == "dropped",
              "a task of the teacher's the planner drops: still the teacher's, closed by the planner")
        check(ts[t2]["by"] == "teacher" and ts[t2].get("closed_by") == "planner: no room in the day", "…dropped for want of room: the same")

        # A task deferred on an earlier day: carried like an open one, or dropped when there's no room.
        de = api(tmp / "pm2")
        ag = de.agentic
        day.d = d0
        fake.answer = plan("Speak about the weekend", "Words of unit 1")
        de.post("ag/enter", {})
        a, b = [t["id"] for t in ag.data()["tasks"]]
        ag.tool("update_task", {"id": a, "status": "deferred"})
        day.go(1)
        a_day_ago(ag)
        fake.answer = plan()
        de.get("ag/state", {})
        ts = {t["id"]: t for t in ag.data()["tasks"]}
        check(ts[a]["status"] == "open" and "closed" not in ts[a] and a in [t["id"] for t in de.get("ag/state", {})[1]["tasks"]],
              "a task deferred yesterday that the planner doesn't mention: open again in today's list")
        ag.tool("update_task", {"id": b, "status": "deferred"})
        check(next(t for t in ag.data()["tasks"] if t["id"] == b)["status"] == "deferred", "(deferred today by the teacher: it stays so today)")
        day.go(1)
        a_day_ago(ag)
        fake.answer = plan("A", "B", "C", "D", "E")
        de.get("ag/state", {})
        x = next(t for t in ag.data()["tasks"] if t["id"] == b)
        check(x["status"] == "dropped" and x.get("closed_by") == "planner: no room in the day", "…the next day, with no room: dropped, saying why")

        # Closed reminders are forgotten after a month (the Memories page lists the last 14 days).
        de = api(tmp / "pm3")
        ag = de.agentic
        day.d = d0
        de.post("ag/enter", {})
        old, recent = (remind(de, text=t, in_days=2)["applied"][0]["id"] for t in ("Closed long ago", "Closed lately"))
        ag._mutate(lambda d: (item_in(d, old).update(status="done", closed=time.time() - 40 * 86400),
                              item_in(d, recent).update(status="done", closed=time.time() - 10 * 86400)))
        day.go(1)
        de.get("ag/state", {})
        ids = [x["id"] for x in ag.data()["timeline"]]
        check(ag.data()["planned"] == day.d.isoformat() and old not in ids and recent in ids, "a reminder closed 40 days ago is gone once the day's plan lands")
        check(recent in [x["id"] for x in de.get("ag/memory", {})[1]["reminders"]["closed"]], "…one closed 10 days ago stays, on the Memories page")

        # The app quits while its planner waits for Claude: its claim is given back (another server's is left alone).
        day.d = d0
        A.Agentic._spawn = real_spawn
        fake.gate = threading.Event()
        de = de2 = None
        try:
            de = api(tmp / "pm4")
            de.post("ag/enter", {})
            check(isinstance(de.agentic.data()["planning"], float), "(a planner waits for Claude)")
            de.agentic.shutdown()
            check(de.agentic.data()["planning"] is None, "the app quits mid-plan: its claim is given back")
            de3 = api(tmp / "pm4")  # (the next start plans by itself, at once: not held for 10 minutes by a dead claim)
            check(de3.agentic._plan_thread is not None and de3.agentic._plan_thread.is_alive() and de3.agentic.data()["planning"],
                  "…the next start of the app plans the day at once (4: the plan starts when the app does)")
            de2 = api(tmp / "pm5")
            de2.post("ag/enter", {})
            other = time.time() + 1
            de2.agentic._mutate(lambda d: d.update(planning=other))
            de2.agentic.shutdown()
            check(de2.agentic.data()["planning"] == other, "…a claim another server took over is left as it is")
        finally:
            fake.gate.set()
            for x in (de, de2, locals().get("de3")):
                if x and x.agentic._plan_thread:
                    x.agentic._plan_thread.join(10)
            fake.gate = None

        # Opening Tandem after 8 days away plans the day (and the page waits for it).
        held = []
        A.Agentic._spawn = lambda self, fn, *args: held.append(fn)
        de = api(tmp / "pm6")
        de.post("ag/enter", {})
        de.agentic._mutate(lambda d: d.update(used=time.time() - 8 * 86400, seen={"ts": time.time() - 8 * 86400}, planned=None, planning=None))
        held.clear()
        st = de.post("ag/enter", {})[1]
        check(st["plan_wait"] is True and len(held) == 1, "POST ag/enter after 8 days away: a planner starts, the first message waits for it")
    finally:
        A.Agentic._spawn = lambda self, fn, *args: fn(*args)
        fake.gate = None
        fake.answer = {"ops": []}
        day.d = d0


# ----------------------------------------------------------------------------- the teacher owns the day's plan

def teacher_plan(tmp, A, day, fake):
    d0 = day.d
    iso = d0.isoformat()
    de = api(tmp / "own1")
    ag = de.agentic
    fake.answer = plan("Planner one", "Planner two")
    de.post("ag/enter", {})
    open_ = lambda: [t for t in ag.data()["tasks"] if t["status"] == "open"]
    p1, p2 = [t["id"] for t in open_()]
    # Adding a task, any time.
    r = ag.apply_plan([{"op": "task", "text": "A short card on sein", "why": "they hesitated on bist",
                        "target": {"unit": UID, "section": "grammar"}}])
    t = next(t for t in ag.data()["tasks"] if t["id"] == r["applied"][0]["id"])
    check(r["applied"][0]["said"] == "Task added" and t["by"] == "teacher" and t["status"] == "open" and t["day"] == iso
          and t["target"] == {"unit": UID, "section": "grammar"}, "task without id: added, the teacher's, today's")
    check([x["id"] for x in open_()][-1] == t["id"], "…after the open ones")
    check("(added by you)" in json.dumps(ag.sections()["tasks"]), "…and the teacher sees it as its own")
    # From the backlog: a waiting reminder brought forward; its text when none is given.
    rid = remind(de, text="Re-test du bist / Sie sind", in_days=6, target={"unit": UID})["applied"][0]["id"]
    r = ag.apply_plan([{"op": "task", "from": rid}])
    tf = next(x for x in ag.data()["tasks"] if x["id"] == r["applied"][0]["id"])
    check(r["applied"][0]["said"] == "Task added from a reminder" and tf["text"] == "Re-test du bist / Sie sind" and tf["from"] == rid
          and tf["target"] == {"unit": UID}, "task with from: the reminder's text and target")
    r = ag.apply_plan([{"op": "task", "from": "t000000"}, {"op": "task"}, {"op": "task", "text": "x" * 300}])
    check(len(r["refused"]) == 3, "adding refuses an unknown reminder, no text, a text too long")
    # Editing a task; a task from a reminder that is done closes the reminder.
    r = ag.apply_plan([{"op": "task", "id": p1, "text": "Planner one, shorter", "why": "less time today"}])
    check(r["applied"][0]["said"] == "Task updated" and next(x for x in ag.data()["tasks"] if x["id"] == p1)["text"] == "Planner one, shorter",
          "task with id: its text and why changed")
    r = ag.apply_plan([{"op": "task", "id": tf["id"], "status": "done"}])
    rem = next(x for x in ag.data()["timeline"] if x["id"] == rid)
    check("its reminder closed" in r["applied"][0]["said"] and rem["status"] == "done" and any("done with today's task" in n["text"] for n in rem["notes"]),
          "a task from a reminder, done: the reminder is done too, with a note")
    rid2 = remind(de, text="Bring back Akkusativ", in_days=3)["applied"][0]["id"]
    r = ag.apply_plan([{"op": "task", "from": rid2}])
    t2 = r["applied"][0]["id"]
    ag.apply_plan([{"op": "task", "id": t2, "status": "dropped"}])
    check(next(x for x in ag.data()["timeline"] if x["id"] == rid2)["status"] == "waiting", "…dropping the task leaves the reminder as it was")
    r = ag.apply_plan([{"op": "task", "id": t2, "status": "open"}, {"op": "task", "id": t2, "status": "open"},
                       {"op": "task", "id": p2, "status": "nope"}, {"op": "task", "id": p2}])
    check([x["said"] for x in r["applied"]] == ["Task reopened"] and len(r["refused"]) == 3, "reopen a task; refused: open already, a bad status, nothing to change")
    # The Plan overview: what the teacher closed as done today, in the day's order; not what it dropped or deferred.
    moved, day.d = day.d, dt.date.today()  # (done_today goes by the day a task was closed on the clock)
    ra = ag.apply_plan([{"op": "task", "text": "Cross me off"}, {"op": "task", "text": "Put me away"}])["applied"]
    ag.apply_plan([{"op": "task", "id": ra[0]["id"], "status": "done"}, {"op": "task", "id": ra[1]["id"], "status": "dropped"}])
    st = de.get("ag/state", {})[1]
    check([t["id"] for t in st["done_today"]] == [tf["id"], ra[0]["id"]] and st["done_today"][1]["text"] == "Cross me off",
          f"ag/state done_today: the tasks done today, in order ({[t['id'] for t in st['done_today']]})")
    check(not {ra[0]["id"], ra[1]["id"]} & {t["id"] for t in st["tasks"]} and ra[1]["id"] not in [t["id"] for t in st["done_today"]],
          "…tasks stays the open ones; a dropped one is in neither")
    day.d = moved
    # The cap on open tasks.
    n_open = len(open_())
    r = ag.apply_plan([{"op": "task", "text": f"Extra {i}"} for i in range(A.TASKS_OPEN_MAX - n_open + 1)])
    check(len(open_()) == A.TASKS_OPEN_MAX and len(r["refused"]) == 1 and "open already" in r["refused"][0]["why"], f"at most {A.TASKS_OPEN_MAX} open tasks")
    # Reminders: edit one waiting, move one to today, waiting ones too.
    rid3 = remind(de, text="Ask about the trip", in_days=10)["applied"][0]["id"]
    r = ag.apply_plan([{"op": "reminder", "id": rid3, "text": "Ask how the trip went", "until": (d0 + dt.timedelta(days=20)).isoformat()}])
    x = next(x for x in ag.data()["timeline"] if x["id"] == rid3)
    check(r["applied"][0]["said"] == "Reminder updated" and x["text"] == "Ask how the trip went" and x["status"] == "waiting", "reminder: a waiting one edited")
    r = ag.apply_plan([{"op": "reschedule", "id": rid3, "in_days": 0}])
    x = next(x for x in ag.data()["timeline"] if x["id"] == rid3)
    check(r["applied"][0]["said"] == "Reminder moved to today" and x["due"] == iso and x["status"] == "due", "reschedule in_days 0: due now")
    r = ag.apply_plan([{"op": "reminder", "id": rid3, "when": {"activity": "speak"}}])
    x = next(x for x in ag.data()["timeline"] if x["id"] == rid3)
    check(x["when"] == {"activity": "speak"} and x["due"] is None and x["status"] == "waiting", "reminder: made to wait for an event")
    r = ag.apply_plan([{"op": "reminder", "id": rid3}, {"op": "reminder", "id": rid3, "status": "maybe"},
                       {"op": "reminder", "id": rid3, "text": ""}, {"op": "remind", "text": "x", "in_days": 0}])
    check(len(r["refused"]) == 4, "reminder edits refused: nothing to change, a bad status, empty text; a new one isn't due now (in_days 1+)")
    # The backlog in the context section: soonest first, capped, the rest counted.
    for i in range(A.BACKLOG_SHOWN + 3):
        remind(de, text=f"Backlog {i:02d}", in_days=20 + i)
    wl = ag.sections()["timeline"]["waiting"]
    check(len(wl) == A.BACKLOG_SHOWN + 1 and wl[-1].startswith("+") and "list_reminders with status waiting" in wl[-1] and "plan.json" not in wl[-1],
          f"the backlog: {A.BACKLOG_SHOWN} lines and the rest counted, pointing at list_reminders, not the store's file (47)")
    dues = [re.search(r"due (\d{4}-\d{2}-\d{2})", ln).group(1) for ln in wl[:-1] if "due " in ln]
    check(dues == sorted(dues) and "Bring back Akkusativ" in wl[0], "…soonest first, with ids and days")
    # The planner the next day leaves the teacher's tasks of that day alone.
    day.go(1)
    a_day_ago(ag)
    iso2 = day.d.isoformat()
    ag._mutate(lambda d: d["tasks"].append({"id": "kfeed01", "text": "Teacher's own, today", "why": "", "status": "open", "day": iso2,
                                             "by": "teacher", "created": time.time()}))
    defer = open_()[0]["id"]
    ag._mutate(lambda d: next(t for t in d["tasks"] if t["id"] == defer).update(status="deferred", by_teacher=iso2))
    fake.answer = plan("New one", keep=[defer], drop=["kfeed01"])
    de.get("ag/state", {})
    ts = {t["id"]: t for t in ag.data()["tasks"]}
    check(ts["kfeed01"]["status"] == "open" and ts["kfeed01"]["text"] == "Teacher's own, today", "the planner leaves the teacher's task of today as it is (not dropped, not rewritten)")
    check(ts[defer]["status"] == "deferred", "…and doesn't reopen what the teacher deferred today")
    check([t["text"] for t in open_()][0] == "Teacher's own, today", "…which comes first in the day")
    check("owns the plan as the day goes" in A.PLAN_SYSTEM and "The plan is yours to change" in A.AG_PROMPT, "both prompts say who owns the day")
    day.d = d0


# ----------------------------------------------------------------------------- the teacher's cards at their edges

def wait_for(cond, s=10):
    until = time.monotonic() + s
    while not cond() and time.monotonic() < until:
        time.sleep(0.02)
    return cond()


def stub_pictures(pg, gate=None, fail=False):
    """The photo search without the web: a photo file (or a failure), once `gate` is set. -> the searches ended."""
    ended, real = [], pg._find_pictures

    def picture(sid, want, stem, card=None):
        if gate:
            gate.wait(10)
        if fail:
            raise RuntimeError("no photo found")
        f = pg.dir / "img" / sid / f"{stem}.jpg"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(b"jpg")
        return {"file": f"{sid}/{f.name}", "credit": "c", "license": "l", "source": "s", "description": "d"}

    def find(sid, n):
        try:
            real(sid, n)
        finally:
            ended.append((sid, n))
    pg.picture, pg._find_pictures = picture, find
    return ended


PIC = {"type": "picture", "title": "Am Bahnhof", "level": "A1", "intro": "Describe it.", "tasks": ["What do you see?"],
       "image": {"query": "station", "want": "a station"}}
LESSON = {"type": "lesson", "title": "sein", "level": "A1", "body": "ich bin, du bist"}
EX = {"type": "exercises", "title": "den, einen", "level": "A1", "intro": "Fill the gaps.", "items": [
    {"type": "gap", "prompt": "Ich trinke ___ Kaffee.", "answers": ["einen"]}, {"type": "gap", "prompt": "Siehst du ___ Tisch?", "answers": ["den"]},
    {"type": "gap", "prompt": "Wir haben ___ Garten.", "answers": ["keinen"]}]}


def cards_more(tmp, A, day):
    """The teacher's cards: a stored card's photo names, a photo search the other server runs, saved drills of a card
    that changed, the refusals' words, a repeat replaced, a failed search's number."""
    import subprocess
    import threading
    import playground as P
    card = lambda: json.loads(json.dumps(EX))
    today = "ag-" + day.d.strftime("%Y%m%d")

    def profile(name):
        de = api(tmp / name)
        de.post("settings", {"auto_cards": False})
        de.post("ag/enter", {})
        return de, de.agentic, de.playground

    # A stored card's photo is copied only from this learner's card pictures, never from any other file.
    for name, bad in (("cm1", "../../state.json"), ("cm2", None)):
        de, ag, pg = profile(name)
        bad = bad or str(de.prog / "state.json")
        de.save(de.state())
        (pg.dir / "img").mkdir(parents=True, exist_ok=True)  # (as it is once any card had a photo: "img/../.." then resolves)
        old = "ag-20200101"
        pg._save({"id": old, "title": "x", "focus": "", "minutes": 0, "created": time.time(), "status": "open", "container": True,
                  "cards": [{"n": 1, "created": time.time(), "spec": {**PIC, "image": {**PIC["image"], "file": bad, "credit": "c"}}, "state": "done"}],
                  "memo": None})
        gate = threading.Event()
        ended = stub_pictures(pg, gate)
        try:
            out = ag.again(f"{old}#1")
            img = pg.dir / "img" / today
            check(out["card"]["state"] == "preparing" and "file" not in out["card"]["spec"]["image"] and not (img.exists() and any(img.iterdir())),
                  f"repeat_card of a card naming {'a path out of its folder' if name == 'cm1' else 'an absolute path'}: nothing copied, its photo found again")
        finally:
            gate.set()
            wait_for(lambda: ended)
    de, ag, pg = profile("cm2b")
    ended = stub_pictures(pg)
    out = ag.add_card({**PIC, "image": {**PIC["image"], "file": f"{today}/1-0.jpg", "credit": "c"}})
    wait_for(lambda: ended)
    check(not ({"file", "credit"} & set(out["card"]["spec"]["image"])), "a card the teacher writes never names a photo of its own (file, credit)")

    # The other server's photo search: its card stays while that server lives.
    prog = tmp / "cm3"
    a, b = api(prog), api(prog)
    a.post("settings", {"auto_cards": False})
    a.post("ag/enter", {})
    gate = threading.Event()
    ended = stub_pictures(a.playground, gate)
    live = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        sid = a.agentic.add_card(dict(PIC))["sid"]
        s = a.playground.session(sid)
        s["cards"][0]["finding"]["pid"] = live.pid  # (stamped by another process that runs the search)
        a.playground._save(s)
        check(b.get(f"pg/session/{sid}", {})[1]["cards"], "a picture card the other server is finding a photo for: this server keeps it")
        live.kill()
        live.wait()
        check(not b.get(f"pg/session/{sid}", {})[1]["cards"], "…once that server is gone, its card goes")
    finally:
        if live.poll() is None:
            live.kill()
            live.wait()
        gate.set()
        wait_for(lambda: ended)
    # A search that fails after its card was replaced by another with its number: the other card stays.
    de = api(tmp / "cm4")
    pg = de.playground
    sid = pg.new({})["id"]
    pg.add_card(sid, dict(LESSON))
    pg.submit(sid, 1, {"summary": "read"})
    gate = threading.Event()
    ended = stub_pictures(pg, gate, fail=True)
    hub = de.hub
    k = len(hub.events)
    pg.add_card(sid, dict(PIC))
    s = pg.session(sid)
    s["cards"][1] = {"n": 2, "created": time.time() + 5, "spec": dict(LESSON), "state": "open", "skill": "lesen"}
    pg._save(s)
    gate.set()
    wait_for(lambda: ended)
    cards = pg.session(sid)["cards"]
    check(len(cards) == 2 and cards[1]["spec"]["type"] == "lesson" and not any(d.get("state") == "failed" for e, d in hub.events[k:]),
          "a failed search whose card was replaced meanwhile: the new card stays, no \"failed\"")

    # Saving and removing a drill isn't work on the session; a changed card is another card.
    de, ag, pg = profile("cm5")
    sid = ag.add_card(card())["sid"]
    p = pg._path(sid)
    os.utime(p, (1_000_000, 1_000_000))
    upd = pg.session(sid).get("updated")
    r1 = de.post("pg/drills/save", {"sid": sid, "n": 1})[1]
    check(p.stat().st_mtime == 1_000_000 and pg.session(sid).get("updated") == upd and pg.session(sid)["cards"][0].get("drill") == r1["drill"]["id"],
          "saving a card as a drill: the card marked, the session not made newer")
    de.post("pg/drills/delete", {"id": r1["drill"]["id"]})
    check(p.stat().st_mtime == 1_000_000 and pg.session(sid).get("updated") == upd and "drill" not in pg.session(sid)["cards"][0],
          "…removing it: the same")
    r1 = de.post("pg/drills/save", {"sid": sid, "n": 1})[1]
    ag.tool("replace_card", {"card": {**card(), "title": "den, einen, keinen"}})
    check("drill" not in pg.session(sid)["cards"][0], "a replaced card isn't marked saved (the drill was the card before)")
    r2 = de.post("pg/drills/save", {"sid": sid, "n": 1})[1]
    r3 = de.post("pg/drills/save", {"sid": sid, "n": 1})[1]
    check(not r2.get("existing") and r2["drill"]["id"] != r1["drill"]["id"] and r2["drill"]["from"].get("rev") == 1,
          "…saving it: a new drill, of this version")
    check(r3.get("existing") and r3["drill"]["id"] == r2["drill"]["id"], "…saving the same version again: the one saved")

    # The refusals' words: the tools the teacher has.
    r = ag.tool("give_card", {"card": card()})
    check(r["isError"] and "replace_card" in r["text"] and '"replace": true' not in r["text"], f"give_card while a card is open: names replace_card ({r['text'][-50:]})")
    psid = pg.new({})["id"]
    pg.add_card(psid, dict(LESSON))
    e = raises(lambda: pg.add_card(psid, dict(LESSON)), P.CardError, "still open")
    check(e and '"replace": true' in str(e), "…the Playground's teacher keeps its own wording")
    r = ag.tool("repeat_card", {"ref": f"{sid}#1"})
    check(r["isError"] and "replace_card" in r["text"], "repeat_card while today's card is open: refused, naming replace_card")
    check(bool(raises(lambda: de.post("ag/again", {"ref": f"{sid}#1"}), P.CardError, "Finish card 1 first")),
          "the page's Do it again while today's card is open: refused in the learner's words (a 400)")
    idx = ag.index_path.read_text()
    check("open_card" in idx and "repeat_card" in idx and "show block" not in idx and "card block" not in idx, "cards.md names the tools, not blocks")
    r = ag.tool("repeat_card", {"ref": "x"})
    check(r["isError"] and r["text"].startswith("ref is"), f"repeat_card with a bad ref: says what a ref is ({r['text'][:40]})")
    pg.submit(sid, 1, {"score": 1, "summary": "3/3"})
    n0 = len(pg.session(sid)["cards"])
    r = ag.tool("replace_card", {"card": card()})
    check(r["isError"] and "no card is open to replace" in r["text"] and len(pg.session(sid)["cards"]) == n0,
          "replace_card with no card open: refused, no card added")
    pg.submit(psid, 1, {"summary": "read"})
    check(pg.add_card(psid, {**LESSON, "replace": True})["card"]["n"] == 2, "…in the Playground, a replace with none open is a new card (as before)")

    # A repeat replaced is a new card: no longer a repeat (its evidence counts, the index says nothing of a copy).
    r = ag.tool("repeat_card", {"ref": f"{sid}#1"})
    n = len(pg.session(sid)["cards"])
    ag.tool("replace_card", {"card": {**card(), "title": "Neue Lücken"}})
    c = pg.session(sid)["cards"][-1]
    check(not r["isError"] and c["n"] == n and "again" not in c, "a repeat replaced: the new card isn't a repeat")
    ev0 = len(de.state()["evidence"])
    pg.submit(sid, n, {"score": 1, "summary": "3/3"})
    line = next(ln for ln in ag.index_path.read_text().splitlines() if ln.startswith(f"{sid}#{n} "))
    check(len(de.state()["evidence"]) == ev0 + 1 and "again of" not in line, "…its result is evidence, and cards.md doesn't call it a copy")

    # A failed photo search: the card leaves the index, and its number isn't given again.
    ended = stub_pictures(pg, fail=True)
    nf = ag.add_card(dict(PIC))["card"]["n"]
    wait_for(lambda: ended)
    check(f"{sid}#{nf} " not in ag.index_path.read_text(), "a container card whose photo wasn't found: gone from cards.md")
    nxt = ag.add_card(card())["card"]["n"]
    check(nxt == nf + 1, f"…and its number isn't given to the next card (a ref is the card's for good: {nf}, {nxt})")
    psid = pg.new({})["id"]
    ended = stub_pictures(pg, fail=True)
    pg.add_card(psid, dict(PIC))
    wait_for(lambda: ended)
    check(pg.add_card(psid, dict(LESSON))["card"]["n"] == 1, "…a Playground session's next card takes the next place, as before")


# ----------------------------------------------------------------------------- the teacher's tools

# ----------------------------------------------------------------------------- page cards: a page of the course is a card

def page_cards(tmp, A, day):
    """The panel's rebuild around cards (R20): a page of the course opened beside the chat is a card of its day (one per
    page a day, numbered with the teacher's cards), made by open_page or by the learner going on to it (ag/page), never a
    second card for the same page; the day's list for the rail (ag/day) with each page card's state (to submit, handed
    in, its section ready or done); the calendar's days; the teacher's index, search_cards, get_card, open_card and
    repeat_card on a page card; where the learner stands in the page card on stage (R12, with the panel's line); and old
    containers without pages."""
    hub = Hub()
    de = api(tmp / "pc1", hub=hub)
    de.post("settings", {"auto_cards": False})
    ag = de.agentic
    de.post("ag/enter", {})
    sid, d0 = "ag-" + day.d.strftime("%Y%m%d"), day.d.isoformat()
    call = lambda name, **inp: ag.tool(name, inp)
    opened = lambda: [x for e, x in hub.events if e == "de.agentic" and x.get("do") == "open"]

    # The same rules for a page's key, on the server and in the page (teacher-mode.js pageKey).
    hrefs = ["#/de", f"#/de/unit/{UID}", f"#/de/unit/{UID}/read", f"#/de/grammar/{UID}/sein", f"#/de/grammar/{UID}/sein/practice",
             "#/de/grammar/sheets/a1", "#/de/grammar/sheets/a1/b2/practice", "#/de/grammar/sheets", "#/de/grammar/cards/x1",
             "#/de/words/A1/p1", "#/de/review", "#/de/review/cards", "#/de/vocab", "#/de/speak", "#/de/speak/s9",
             f"#/de/speak?mode=mission&unit={UID}", "#/de/write/w1", "#/de/input/t1", f"#/de/mix/{UID}", "#/de/level/A1",
             "#/de/level/A1/exam/h1", "#/de/tests/t1/p2", "#/de/dict/Haus", "#/de/mind", "#/de/settings", "#/de/path",
             "#/de/tandem", "#/de/tandem/plan", "#/de/tandem/cards/2026-12-05/2", "#/de/playground/ag-20261205",
             "#/de/speak?mode=guided&help=guide&card=2026-12-05.2", "#/de/speak?mode=guided&help=guide", "#/de/write?unit=a1-01",
             "#/de/drills", "#/de/tests", f"#/de/unit/{UID}/grammar?g=sein", f"#/de/unit/{UID}/speak?part=lines", f"#/de/unit/{UID}/real",
             "#/de/speak?show=roleplay&level=A2&rp=1", "#/de/speak?show=free&topic=Hobbys", f"#/de/unit/{UID}/speak?part=guided&help=model",
             "#/de/refresh"]
    tm = (HERE.parent.parent / "static" / "js" / "teacher-mode.js").read_text(encoding="utf-8")
    fn = tm[tm.find("export function pageKey(hash)"):]
    fn = fn[:fn.find("\n}\n") + 2].replace("export function", "function")
    talk = re.search(r"const CARD_TALK = .*;", tm)  # (a card's guided dialogue: the canvas's)
    start = re.search(r"const START_TALK = .*;", tm)  # (what starts a conversation; the lobby set to a kind doesn't)
    fn = (talk.group(0) if talk else "") + "\n" + (start.group(0) if start else "") + "\n" + fn
    kinds = re.search(r"const CARD_KINDS = new Set\((\[[^\]]*\])\)", tm)
    import subprocess
    js = f"{fn}\nconst kindOf = (key) => String(key).split(/[:?]/)[0];\nconst CARD = new Set({kinds.group(1) if kinds else '[]'});\n" \
         f"console.log(JSON.stringify({json.dumps(hrefs)}.map((h) => [pageKey(h), CARD.has(kindOf(pageKey(h)))])));"
    try:
        out = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30).stdout)
    except Exception as e:
        out = repr(e)
    want = [[A.page_key(h), A.is_card_page(h)] for h in hrefs]
    check(out == want, f"the page's pageKey and CARD_KINDS say what agentic.py's page_key and CARD_PAGES say, for every kind of address ({out if out != want else ''})")
    check(A.page_kind(f"speak?mode=mission&unit={UID}") == "speak" and not A.is_card_page("#/de/dict") and not A.is_card_page("#/de/tandem/plan")
          and A.is_card_page(f"#/de/unit/{UID}/words"), "a speaking session started from a step is a speak page (finding 68); the Dictionary and the Plan aren't cards")

    # open_page makes a card of today; again on the same page brings that one forward, at the new address. Each section
    # of a unit is a card of its own (R20, R27: the grammar doesn't go when the next section opens).
    title, gid = de.meta[UID]["title"], de.unit(UID)["grammar"][0]["id"]
    r = call("open_page", href=f"#/de/unit/{UID}/grammar")
    check(not r["isError"] and r["text"].split(". They haven't")[0] == f"Card 1 ({sid}#1) opened beside the chat: {title} · Grammar", f"open_page: card 1 of today ({r['text']})")
    check("you see their work when they press Submit" in r["text"],
          "…a practice page opened before the learner ever submitted anything: the teacher is told to say once how Submit works (finding C11)")
    r = call("open_page", href=f"#/de/unit/{UID}/grammar?g={gid}")
    s = de.playground.session(sid)
    check(r["text"].startswith(f"Card 1 ({sid}#1) brought forward beside the chat") and len(s["pages"]) == 1
          and s["pages"][0]["href"] == f"#/de/unit/{UID}/grammar?g={gid}" and s["pages"][0]["by"] == "teacher", "…the same page again is the same card, at the address given")
    check(opened()[-1]["card"] == {"day": d0, "n": 1, "scope": f"unit:{UID}/grammar", "page": True}, "…and the page is told which card it is")
    r = call("open_page", href=f"#/de/unit/{UID}/words")
    check(r["text"].split(". They haven't")[0] == f"Card 2 ({sid}#2) opened beside the chat: {title} · Words" and len(de.playground.session(sid)["pages"]) == 2,
          "another section of the unit is a card of its own: the grammar's card stays card 1 (R20, R27)")
    # The learner going on to another page from a card: today's card for it, theirs; the same page: the same card.
    st, out = de.post("ag/page", {"href": "#/de/review", "title": "Review"})
    check(st == 200 and out["page"]["n"] == 3 and out["page"]["by"] == "learner" and out["made"] and out["day"] == d0, f"ag/page: the learner's page is card 3 of today ({out})")
    st, out = de.post("ag/page", {"href": f"#/de/unit/{UID}/read", "title": f"{title} · Read & listen"})
    check(out["page"]["n"] == 4 and out["made"] and out["page"]["by"] == "learner" and out["page"]["scope"] == f"unit:{UID}/read",
          "…the unit's next section, gone on to from a card: a card of its own, the learner's")
    st, out = de.post("ag/page", {"href": f"#/de/unit/{UID}/words", "title": f"{title} · Words"})
    check(out["page"]["n"] == 2 and not out["made"] and out["page"]["by"] == "teacher" and out["page"]["title"] == f"{title} · Words",
          "…a section with a card already: that card, still the teacher's, named as its page says")
    check(ag.page_card(f"#/de/unit/{UID}")["page"]["scope"] == f"unit:{UID}/words" and A.page_key(f"#/de/unit/{UID}") == f"unit:{UID}"
          and A.page_key(f"#/de/unit/{UID}/grammar?g={gid}") == f"unit:{UID}/grammar",
          "the unit's bare address is the section it shows (its first open step): no card of the whole unit")
    check(call("open_page", href=f"#/de/unit/{UID}")["text"].startswith(f"Card 2 ({sid}#2) brought forward beside the chat: {title} · Words"),
          "…the teacher's open_page of it too, named as that section")
    check(raises(lambda: ag.page_card("#/de/dict/Haus"), ValueError, "isn't a page of the course to work on") is not None
          and raises(lambda: ag.page_card("https://example.com"), ValueError) is not None, "…a page that isn't something to work on is no card")
    check(raises(lambda: ag.page_card(f"#/de/speak?mode=mission&unit={UID}"), ValueError, "starts a speaking session") is not None
          and ag.page_card("#/de/speak/s9")["page"]["scope"] == "speak:s9",
          "an address that starts a speaking session is no card (opened again it would start another); its review is one")
    # Numbered with the teacher's cards: a number never comes back.
    ex = {"type": "exercises", "title": "sein", "level": "A1", "intro": "Fill the gaps.", "items": [
        {"type": "gap", "prompt": "Ich ___ Anna.", "answers": ["bin"]}, {"type": "gap", "prompt": "Du ___ Tom.", "answers": ["bist"]},
        {"type": "gap", "prompt": "Er ___ Max.", "answers": ["ist"]}]}
    r = call("give_card", card=ex)
    check(r["text"].startswith(f"Card 6 ({sid}#6) on the canvas"), f"give_card after five page cards: card 6 ({r['text']})")
    r = call("open_page", href="#/de/vocab")
    check(r["text"].startswith(f"Card 7 ({sid}#7)") and not r["isError"], "a page card while a card of the teacher's is open: allowed (a page is no exercise card in the way)")

    # The rail's day: the teacher's cards and the page cards, each page card's state, each section its own.
    de.log_answer(f"unit:{UID}", True)
    de.log_answer(f"unit:{UID}", False)
    de.log_answer(f"read:{UID}", True)
    st, dd = de.get("ag/day", {})
    pg = {p["n"]: p for p in dd["pages"]}
    check(st == 200 and dd["day"] == d0 and [c["n"] for c in dd["cards"]] == [6] and sorted(pg) == [1, 2, 3, 4, 5, 7]
          and pg[1]["kind"] == "unit" and pg[1]["status"].get("pending") == 2 and pg[1]["status"].get("label") == "2 exercises"
          and pg[4]["status"].get("pending") == 1 and pg[4]["status"].get("label") == "1 question" and pg[2]["status"].get("pending") == 0,
          f"ag/day: the day's cards and pages, each section's card with its own work to submit ({pg.get(1)}, {pg.get(4)})")
    check(pg[1]["status"]["section"] == {"unit": UID, "key": "grammar", "state": "open"} and pg[4]["status"]["section"]["key"] == "read"
          and "section" not in pg[3]["status"], "…and the unit section each counts for (its step), a page with none says none")
    out = ag.handin(f"unit:{UID}/grammar", href=f"#/de/tandem/cards/{d0}/1")
    check(out["receipts"][0]["href"] == f"#/de/tandem/cards/{d0}/1", "a submission's receipt opens the card it came from")
    check("Grammar exercises" in out["text"] and "Questions on" not in out["text"] and out["receipts"][0]["title"] == f"{title} · Grammar",
          f"the grammar section's Submit sends its exercises only, not the text's questions (R20: each section card its own Submit) ({out['text'][:200]!r})")
    ag.note_handed(out["scope"], out["upto"], out["from"])
    pg = {p["n"]: p for p in de.get("ag/day", {})[1]["pages"]}
    check(pg[1]["status"].get("pending") == 0 and pg[1]["status"].get("handed") == 1 and pg[4]["status"].get("pending") == 1 and not pg[4]["status"].get("handed"),
          f"…then that card's tick says submitted, the read card's work is still its own ({pg[1]['status']}, {pg[4]['status']})")
    check(ag.handin(f"unit:{UID}", peek=True)["n"] == 1, "a unit's card from before section cards (unit:<id>) submits what no section card took")
    de.post(f"unit/{UID}/step", {"step": "read"})
    pg = {p["n"]: p for p in de.get("ag/day", {})[1]["pages"]}
    check(pg[4]["status"]["section"]["state"] == "ready" and pg[1]["status"]["section"]["state"] == "open", "…the read section ready, on its own card")
    check(call("mark_done", unit=UID, sections=["read"])["isError"] is False, "mark_done on the ready section")
    pg = {p["n"]: p for p in de.get("ag/day", {})[1]["pages"]}
    check(pg[4]["status"]["section"]["state"] == "done", "…and marked done by the teacher (finding 53: a confirmed section shows on its card's tick)")
    check(de.get("ag/day", {"day": "1999-01-01"})[1]["pages"] == [] and raises(lambda: ag.day_cards("x"), ValueError) is not None,
          "a day without cards has none; a bad day is refused")
    cd = de.get("ag/cards", {})[1]
    check(cd["days"][0]["day"] == d0 and cd["days"][0]["cards"] == 7 and cd["days"][0]["pages"] == 6, f"the calendar counts a day's page cards with its cards ({cd['days'][0]})")

    # Where the learner stands in the page card on stage (R12): its work since its last submission, with the panel's line.
    coach = ag.coach()
    de.log_answer(f"unit:{UID}", True)
    b, _, _, _, _ = coach.context_block({"page": "x", "panel": "card 1 of today on stage: a page.", "stage_scope": f"unit:{UID}/grammar"}, "P", "", {}, "", session="s1")
    line = b[b.find("panel:"):][:400]
    check("Not submitted yet since their last submission: " in line and "1 exercise" in line, f"the panel's line says the work on the card on stage since its last submission ({line!r})")
    b, _, _, _, _ = coach.context_block({"page": "x", "panel": "card 3 of today on stage: a page.", "stage_scope": "review"}, "P", "", {}, "", session="s1")
    check("Nothing done on it yet." in b[b.find("panel:"):][:300], "…or that nothing was done on it")
    check(ag.stage_work("today") == "" and ag.stage_work("nope:x") == "", "…and nothing for a page with no Submit")

    # The teacher's history: the index, search_cards, get_card; open_card and repeat_card bring a page back.
    idx = ag.index_path.read_text()
    check(f"{sid}#1 · {d0} · page · " in idx and f"unit:{UID}/grammar · #/de/unit/{UID}/grammar?g={gid} · opened by you" in idx and f"{sid}#3 · {d0} · page · Review" in idx
          and "opened by the learner" in idx, "cards.md lists the page cards, their page and who opened them")
    r = call("search_cards", type="page")
    check(f"{sid}#1" in r["text"] and f"{sid}#3" in r["text"] and f"{sid}#6" not in r["text"], "search_cards finds page cards (type page)")
    check(f"{sid}#1" in call("search_cards", type="unit")["text"] and f"{sid}#3" in call("search_cards", query="review")["text"], "…by their page's kind, and by words")
    r = call("get_card", ref=f"{sid}#4")
    check(not r["isError"] and "page" in r["text"] and f"#/de/unit/{UID}/read" in r["text"] and "Opened by the learner" in r["text"]
          and "is done" in r["text"], f"get_card on a page card ({r['text'][:200]!r})")
    check("Submitted that day: 1 time" in call("get_card", ref=f"{sid}#1")["text"], "…its submissions that day")
    r = call("open_card", ref=f"{sid}#3")
    check(r["text"] == f"Card 3 ({sid}#3) opened beside the chat: Review" and opened()[-1]["card"]["n"] == 3, "open_card on today's page card: it comes on stage")
    # A speaking session's start kept by an older build: never opened again (it would start another), never named by its key.
    with de.lock:
        s = de.playground.session(sid)
        s["pages"].append({"n": 90, "href": f"#/de/speak?mode=mission&unit={UID}", "scope": f"speak?mode=mission&unit={UID}", "title": "", "by": "learner", "created": 1})
        de.playground._save(s)
    r = call("open_card", ref=f"{sid}#90")
    check(r["isError"] and "start of a speaking session" in r["text"] and call("repeat_card", ref=f"{sid}#90")["isError"]
          and 90 not in [p["n"] for p in de.get("ag/day", {})[1]["pages"]],
          f"open_card and repeat_card refuse a session's start (the scope is never its name), and the rail doesn't list it ({r['text'][:80]!r})")
    day.go(1)
    try:
        sid2 = "ag-" + day.d.strftime("%Y%m%d")
        r = call("repeat_card", ref=f"{sid}#1")
        check(not r["isError"] and r["text"].startswith(f"Card 1 ({sid2}#1) opened beside the chat again (the page of card 1 of "),
              f"repeat_card on yesterday's page card: its page again, a card of today ({r['text']})")
        r = call("open_card", ref=f"{sid}#7")
        check(r["text"].startswith(f"Card 2 ({sid2}#2) opened beside the chat again") and opened()[-1]["href"] == "#/de/vocab", "…open_card on one: the same")
        check(len(de.playground.session(sid)["pages"]) == 7, "…yesterday's cards stay as they were")
    finally:
        day.go(-1)
    # An old container, without pages, works as before.
    old = de.playground.session(sid)
    old.pop("pages")
    de.playground._save(old)
    st, dd = de.get("ag/day", {})
    check(st == 200 and dd["pages"] == [] and [c["n"] for c in dd["cards"]] == [6] and "No card matches." != call("search_cards", query="sein")["text"],
          "a container from before page cards: its cards as they were, no pages")


def panel_wiring(A):
    """The page's side of the rebuild, read from the source where a check can't run it: no tabs anywhere; the top bar's
    order; one rail in both states; the Submit inside the card; the Plan a view; the card a page keeps (sleeping);
    nothing in the panel moving its own scroll (R43: the read aloud loop, the canvas's next card, scroll put back late,
    a live transcript); the teacher's actions in the thinking line (R26); and the findings fixed with it."""
    js = HERE.parent.parent / "static" / "js"
    tm = (js / "teacher-mode.js").read_text(encoding="utf-8")
    html = (HERE.parent.parent / "static" / "index.html").read_text(encoding="utf-8")
    css = (HERE.parent.parent / "static" / "app.css").read_text(encoding="utf-8")
    asst = (js / "assistant.js").read_text(encoding="utf-8")
    lj = HERE.parent / "static" / "js"
    pg = (lj / "playground.js").read_text(encoding="utf-8")
    unit = (lj / "unit.js").read_text(encoding="utf-8")
    inp = (lj / "input.js").read_text(encoding="utf-8")
    check(not any(x in tm + html + css for x in ("tm-tabs", "tabKey", "tm-tab-", "tm-kept", "tm-show", "#tm-handin", 'id="tm-handin"', "Show exercise")),
          "no tab strip, tab state, Show exercise or header Submit left in the page, its markup or its styles")
    head = html[html.find('<header class="as-head">'):html.find("</header>")]
    ids = re.findall(r'id="([\w-]+)"', head)
    i = ids.index("tm-model")
    check(ids[i:i + 3] == ["tm-model", "tm-plan", "tm-days"] and ":is(#tm-model, #tm-plan, #tm-days) { order: 1; }" in css,
          "the top bar: [model][Plan][calendar], nothing between, the calendar last (narrow too: the chat's close comes before them)")
    check("#app.teacher-mode #tm-rail-box:not([hidden]) {" in css and ":not(.tm-open) #tm-rail-box" not in css and "right: 12px" in css[css.find("#app.teacher-mode #tm-rail-box:not([hidden])"):][:300],
          "one rail on the chat's right edge under the calendar, the panel open or closed (findings 24, 62)")
    check("tm-card-foot" in tm and ':scope > .tm-card-foot .tm-handin' in tm and ".tm-card-foot" in css, "a page card's Submit is in the card's own foot")
    check("if (planShowing()) return backToCard();" in tm and "function backToCard()" in tm, "the Plan is a view: pressed again, back to the card on stage (or the chat)")
    check("const CARD_KINDS = new Set(" in tm and 'next = { key: key === "plan" ? "plan" : "view", kind: "view" }' in tm,
          "a page that isn't something to work on is a plain view in the panel, not a card")
    check("samePage(stage.scope, key)" in tm and "pageCardOf(key)" in tm and "pointCard(card, hash)" in tm,
          "a link inside a page card: the same page stays that card, another page is its card of today (made when there's none)")
    check("cardOnStage" in pg and "offer(hash)" in pg and "!hasFeedback(viewing)" in pg[pg.find("offer(hash)"):][:500] and 'frontPage()?.offer?.(href)' in tm,
          "the teacher's next card waits while the learner reads the feedback of the one on stage (finding 58)")
    check("setCardNav" not in pg and "setCardNav" not in tm and '${box ? "" : `<a class="back top" href="#/de/playground">' in pg,
          "Tandem's canvas: no head, rail or keys of its own (the panel's head, the chat's rail and its keys)")
    rs = tm[tm.find("function restoreScroll"):][:1400]
    check("put(true); requestAnimationFrame(() => put(false)); setTimeout(() => put(false), 300);" in rs and "if (!first && was" in rs,
          "a card's scroll is put back once, and the late puts leave what the learner scrolled meanwhile (finding 65)")
    read = unit[unit.find("function read(body, ctx)"):unit.find("function sounds(body, ctx)")]
    check("scrollIntoView" not in read and "followLine(reader, lines[i], !hideText)" in read and "scrollIntoView" not in inp[inp.find("const playFrom"):][:600]
          and "followLine(reader, lines[i], revealed)" in inp, "the text read aloud follows its line only within its own scroller, never the page's (finding 57)")
    fl = unit[unit.find("export function followLine"):][:900]
    check("overflowY" in fl and "dataset.followed" in fl and "if (!visible" in fl, "…not while hidden (Listen only), nor once the learner scrolled it away")
    check('park: () => { if (step === "speak") return false;' in unit and "ctx.onPark = () => { playing = false; stopSpeaking(); };" in read
          and "park() { playing = false; stopSpeaking(); return true; }" in inp, "a unit's steps (the text and its answers included) and a Listen & read text sleep behind another card (findings 61, C5)")
    for f in ("path.js", "mix.js", "exam.js", "tests.js"):
        check("park" in (lj / f).read_text(encoding="utf-8"), f"{f}: a test, a review or an exam part under way sleeps behind another card (C5)")
    sp = (lj / "speak.js").read_text(encoding="utf-8")
    check("followEnd(scroll" in sp and "log.scrollTop = log.scrollHeight" not in (lj / "cards" / "speak.js").read_text(encoding="utf-8"),
          "a conversation's transcript follows its newest turn only while the learner is at its end")
    check("TANDEM_ACTION" in asst and '"Saving a note…"' in asst and '"Setting a reminder…"' in asst and '"Looking through earlier cards…"' in asst
          and "quietLine" not in asst and "tm-line" not in asst + css and "if (TANDEM_ACTION[tt]) return last.done ? \"Thinking…\" : TANDEM_ACTION[tt];" in asst,
          "the teacher's actions show in the thinking line, in plain words, and leave nothing (R26)")
    check("open_page: \"Opening a page…\"" in asst and "pageResult" in asst, "open_page makes a card, and has its pill (R25)")
    check("String(key).split(/[:?]/)[0]" in tm, "a speaking session's card has its kind (finding 68)")
    check('e.target.closest("#nav-kbd-k")' in tm, "the ⌘K badge opens the lookup without leaving Tandem (finding 67)")
    check('if (isOpenRoute(hash)) ses.set(own("screen"), String(Date.now() / 1000));' in tm, "a window that enters on a panel address doesn't bring back what the teacher opened before (finding 70)")
    check("rec.exam = exam;" in tm and "[...asleep.values()].some((rec) => rec.exam)" in tm and "exam_mode:" in tm[tm.find("export function tandemContext"):][:900],
          "a test under way asleep behind another card (or the panel closed) still keeps the teacher from helping with it (exam_mode)")
    check(".gr-tabs:has(> [data-tab^=\"#\"])" in css and ".sh-tools" in css and ".gr-nav" in css and 'class="btn next-step' in unit,
          "the panel shows the section or exercise alone: no hub switches, levels, topic list, previous and next rule, or the Check's onward buttons (finding 60)")


# The panel's rules and the chat's Tandem pieces, run in node: teacher-mode.js whole, with a small fake page around it,
# and assistant.js's functions as written, their surroundings stubbed (fix group "cards", B-C, D-E: what a source grep
# can't catch).
TM_HARNESS = r'''// teacher-mode.js run in node with a small fake page around it: the panel's rules, exercised (check_agentic.py page_logic).
const fs = require("fs"), root = process.argv[2];
let src = fs.readFileSync(root + "/static/js/teacher-mode.js", "utf8");
src = src.replace(/^import .*$/mg, "").replace(/^export /mg, "")
  .replace('import("/language/js/common.js")', "Promise.resolve({ pageSecs: () => 0 })")
  .replace('import("/language/js/playground.js")', 'Promise.resolve({ railHtml: () => "", wireRail() {} })');
const mkEl = (id) => ({ id, hidden: false, inert: false, dataset: {}, style: { setProperty() {}, removeProperty() {} }, attrs: {}, children: [], innerHTML: "", textContent: "", title: "",
  classList: { s: new Set(), add(...c) { c.forEach((x) => this.s.add(x)); }, remove(...c) { c.forEach((x) => this.s.delete(x)); },
    toggle(c, on) { on = on === undefined ? !this.s.has(c) : !!on; if (on) this.s.add(c); else this.s.delete(c); return on; }, contains(c) { return this.s.has(c); } },
  setAttribute(k, v) { this.attrs[k] = String(v); }, getAttribute(k) { return this.attrs[k] ?? null; }, querySelector() { const c = mkEl(""); c.parentElement = this; return c; }, querySelectorAll() { return []; },
  appendChild(c) { this.children.push(c); c.parentElement = this; return c; }, prepend(c) { this.children.unshift(c); c.parentElement = this; },
  remove() {}, replaceChildren() { this.children = []; }, contains() { return false; }, focus() {}, addEventListener() {}, closest() { return null; },
  isConnected: true, getBoundingClientRect() { return { top: 0, bottom: 0 }; }, after() {} });
const els = {};
const $ = (sel) => (sel.startsWith("#") ? (els[sel.slice(1)] ||= mkEl(sel.slice(1))) : null);
globalThis.document = { createElement: () => mkEl(""), getElementById: (id) => $("#" + id), addEventListener() {}, removeEventListener() {}, activeElement: null,
  querySelector: () => null, querySelectorAll: () => [], documentElement: { dataset: { profile: "t" } } };
globalThis.window = { addEventListener() {}, dispatchEvent() {}, navigation: null };
globalThis.CustomEvent = class { constructor(t, o) { this.type = t; this.detail = o?.detail; } };
globalThis.Event = class { constructor(t) { this.type = t; } };
const ss = new Map();
globalThis.sessionStorage = { getItem: (k) => ss.get(k) ?? null, setItem: (k, v) => ss.set(k, String(v)), removeItem: (k) => ss.delete(k) };
let NARROW = false;
globalThis.matchMedia = () => ({ matches: NARROW });
globalThis.location = { hash: "#/de/tandem", href: "http://x/#/de/tandem" };
const gone = [], calls = [], toasts = [];
const go = (h) => { gone.push(h); location.hash = h; };
let FRONT = null;
const frontPage = () => FRONT;
const api = async (path, body) => { calls.push([path, body]); return path.includes("ag/page") ? { page: { n: 9, scope: "x", by: "learner" }, day: "1999-01-01" } : {}; };
const apiHeaders = {}, store = { get: (k, d) => d, set() {} }, pageContext = { get: () => null }, isMac = true, esc = (s) => String(s);
const ICONS = new Proxy({}, { get: () => "" });
const toast = (t) => toasts.push(t);
const setHolder = () => {}, sleepPage = () => null, dropPage = () => {}, leavingNote = () => "", routing = () => false, onPark = () => {};
const tell = () => true, updateContextChip = () => {}, failedCards = () => {};
eval(src + `
globalThis.T = { openInPanel, holder, openItem, boxKey, days, asleep, planShowing,
  set: (o) => { if ("stage" in o) stage = o.stage; if ("shown" in o) shown = o.shown; if ("offered" in o) offered = o.offered; if ("fresh" in o) fresh = o.fresh; },
  get: () => ({ stage, shown, offered, fresh, intent }) };`);
const D = "2026-12-06";
$("#app").classList.add("teacher-mode", "show-assistant");
const day = { today: D, day: D, live: null, cards: [{ n: 5, state: "open", spec: { title: "x" } }, { n: 20, state: "done", spec: { title: "y" } }],
  pages: [{ n: 3, href: "#/de/grammar/sheets/a1", scope: "sheet:a1", title: "A1 cheat sheet" }, { n: 7, href: "#/de/unit/a1-01/speak", scope: "unit:a1-01/speak", title: "Hallo! · Speak" }] };
T.days.set("today", day); T.days.set(D, day);
const out = {};
const reset = (hash, front) => { location.hash = hash; gone.length = 0; calls.length = 0; FRONT = front; T.set({ offered: null, fresh: null }); };

// 1. The teacher's open while a result is read on stage (the canvas's feedback): the stage stays, the card is offered.
reset(`#/de/tandem/cards/${D}/20`, { reading: () => true, offer: () => false });
T.set({ stage: { day: D, n: 20 }, shown: { key: "canvas", kind: "canvas", card: { day: D, n: 20 } } });
out.page_held = [T.openInPanel("#/de/grammar/sheets/a1", { by: "teacher", card: { day: D, n: 3, page: true, scope: "sheet:a1" }, label: "A1" }), gone.slice(), T.get().offered?.card?.n, T.get().fresh];
reset(`#/de/tandem/cards/${D}/20`, { reading: () => true, offer: () => false });
out.card_held = [T.openInPanel(`#/de/tandem/cards/${D}/5`, { by: "teacher", card: { day: D, n: 5 } }), gone.slice(), T.get().offered?.card?.n];
// …a Check's result on a page card: the same
reset("#/de/unit/a1-01/check", { reading: () => true });
T.set({ stage: { day: D, n: 8, page: true, scope: "unit:a1-01/check", href: "#/de/unit/a1-01/check" }, shown: { key: `p:${D}|unit:a1-01/check`, kind: "page", card: { day: D, n: 8, page: true, scope: "unit:a1-01/check" } } });
out.check_held = [T.openInPanel("#/de/grammar/sheets/a1", { by: "teacher", card: { day: D, n: 3, page: true, scope: "sheet:a1" } }), gone.slice()];
// …nothing being read: it opens; the learner's own click always opens
reset("#/de/unit/a1-01/check", { reading: () => false });
out.not_reading = [T.openInPanel("#/de/grammar/sheets/a1", { by: "teacher", card: { day: D, n: 3, page: true, scope: "sheet:a1" } }), gone.slice()];
reset("#/de/unit/a1-01/check", { reading: () => true });
out.learner = [T.openInPanel("#/de/grammar/sheets/a1", { by: "learner", card: { day: D, n: 3, page: true, scope: "sheet:a1" } }), gone.slice()];

// 2. A page card of another day comes on stage as today's card for its page (the server makes or points it).
reset(`#/de/tandem/cards/${D}/20`, null);
T.set({ stage: null, shown: null });
const old = { day: "2026-12-04", n: 2, page: true, scope: "unit:a1-01/grammar", href: "#/de/unit/a1-01/grammar", title: "Hallo! · Grammar", by: "learner" };
T.openInPanel(old.href, { card: old });
location.hash = old.href;
T.holder.place(old.href);
out.past = [T.get().stage.day, T.get().stage.n, calls.filter(([p]) => p === "/api/de/ag/page").map(([, b]) => b.href)];

// 3. A speaking session started from a card runs in that card's box; the card keeps its own address; no card of its own.
reset("#/de/unit/a1-01/speak", null);
const sp = { day: D, n: 7, page: true, scope: "unit:a1-01/speak", href: "#/de/unit/a1-01/speak", title: "Hallo! · Speak" };
T.openInPanel(sp.href, { card: sp });
const box1 = T.holder.place(sp.href).box;
calls.length = 0;
location.hash = "#/de/speak?mode=mission&unit=a1-01";
const box2 = T.holder.place(location.hash).box;
out.starts = [box1 === box2, T.get().stage.href, T.get().stage.n, calls.filter(([p]) => p === "/api/de/ag/page").length];

// 4. A unit's bare address is no card: a plain view for the moment unit.js takes to name its step.
location.hash = "#/de/unit/a1-01";
calls.length = 0;
T.holder.place(location.hash);
out.bare = [T.get().shown.kind, calls.filter(([p]) => p === "/api/de/ag/page").length];

// 5. A card picked on the rail opens where its page itself last was (asleep at the rule's Exercises half).
const g = { n: 4, href: "#/de/grammar/a1-01/sein", scope: "grammar:a1-01/sein", title: "sein" };
T.asleep.set(T.boxKey({ day: D, page: true, scope: g.scope }), { href: "#/de/grammar/a1-01/sein/practice", page: {} });
reset("#/de/unit/a1-01/check", null);
T.openItem(g, D);
out.own = gone.slice();

// 7. The panel's head says "Done with your teacher" for a section the teacher marked done (finding 53).
day.pages.push({ n: 11, href: "#/de/unit/a1-01/read", scope: "unit:a1-01/read", title: "Hallo! · Read & listen", status: { section: { unit: "a1-01", key: "read", state: "done" } } });
reset("#/de/unit/a1-01/read", null);
T.openInPanel("#/de/unit/a1-01/read", { card: { day: D, n: 11, page: true, scope: "unit:a1-01/read", href: "#/de/unit/a1-01/read" } });
T.holder.place("#/de/unit/a1-01/read");
out.done_head = $("#tm-pane-title").innerHTML.includes("Done with your teacher");

// 6. The Plan pressed in a narrow window: pressed only while the plan is the column showing.
NARROW = true;
location.hash = "#/de/tandem/plan";
T.set({ shown: { key: "plan", kind: "view" } });
$("#app").classList.remove("tm-pane");
const a = T.planShowing();
$("#app").classList.add("tm-pane");
out.plan = [a, T.planShowing()];
console.log(JSON.stringify(out));
setTimeout(() => process.exit(0), 50);
'''
ASST_HARNESS = r'''// assistant.js's Tandem pieces run in node (check_agentic.py page_logic): each function as written, its surroundings stubbed.
const fs = require("fs"), root = process.argv[2];
const src = fs.readFileSync(root + "/static/js/assistant.js", "utf8");
const fn = (head) => { const i = src.indexOf(head); if (i < 0) throw new Error("missing " + head); return src.slice(i, src.indexOf("\n}\n", i) + 2).replace(/^export /, ""); };
const line = (head) => { const i = src.indexOf(head); if (i < 0) throw new Error("missing " + head); return src.slice(i, src.indexOf(";\n", i) + 2); };
const out = {};
(async () => {
  // A stray block: the learner's line is a neutral one; the instruction is the teacher's alone (finding 22).
  {
    const told = [];
    const isAg = () => true, shown = "ag:t", tell = (t) => told.push(t), setTimeout = (f) => f();
    let fixTries = 0;
    eval(line("const AG_STRAY_RX") + line("const AG_STRAY_OPEN_RX") + fn("function strayFence(") + `
      strayFence({ parts: [{ kind: "text", text: "Hier:\\n\`\`\`card\\n{\\"type\\": \\"exercises\\"}\\n\`\`\`" }] }, "ag:t");`);
    out.stray = told.map((t) => t.split("\n").filter((l) => l.startsWith("- ")).map((l) => l.slice(2)));
    out.stray_says = told.map((t) => /give_card/.test(t) && /Don't mention it/.test(t));
  }
  // Two queued reports merged: the earlier's where lines stay, but for one the later repeats (review tandem-context:1).
  {
    eval(line("const whereKey") + fn("function mergeReports(") + `
      out.merged = mergeReports("[App] The learner finished:\\n- Check a1-02\\nWhere it stands now:\\n- A1 unit 2 (a1-02): Check done\\n- Prüfung A1: 1 of 5 parts passed (written 80%); not yet: Lesen",
                                "[App] The learner finished:\\n- Lesen\\nWhere it stands now:\\n- Prüfung A1: 2 of 5 parts passed (written 80%, Lesen 70%); not yet: Hören");
      out.merged_bare = mergeReports("[App] The learner finished:\\n- a\\nWhere it stands now:\\n- A1 unit 2 (a1-02): x", "[App] The learner finished:\\n- b");`);
  }
  // The event stream back after a server restart (review frontend-ux:4): a reply whose end it missed is over, Tandem's
  // filled in from the log and the queue going on; one the server still gives is taken up again; nothing while a message
  // is on its way. And events.js: onReconnect once a dropped stream is back, a stream given up on opened again.
  {
    let busy = true, status = { assistant: { busy: false, thread: null } };
    const calls = [], chat = { get busy() { return busy; }, sentHere: true };
    const api = async (u) => { calls.push(u); return status; };
    const cur = { role: "assistant", parts: [{ kind: "text", text: "Hal" }], pending: true, live: true };
    const T = { entries: [{ role: "user", text: "hi" }, cur], current: cur }, thread = () => T, shown = "ag:t", isAg = (k) => String(k).startsWith("ag:");
    let busyThread = "ag:t", planHold = null, sending = 1;
    const dirtyEntries = new Set(), clearPending = () => calls.push("clear"), persist = () => {}, renderChat = () => {}, sendQueued = () => calls.push("queued");
    const recoverReplies = async (k) => calls.push("recover " + k), setBusy = (b) => { busy = b; if (!b) busyThread = null; };
    eval(fn("export async function resyncAssistant(") + `globalThis.R = resyncAssistant; globalThis.RS = (n) => { sending = n; };`);
    await R();
    const whileSending = [busy, calls.length];
    RS(0);
    await R();
    out.resync = [whileSending, busy, cur.meta, !!cur.live, !!cur.pending, T.current, calls.filter((c) => c !== "/api/status")];
    const cur2 = { role: "assistant", parts: [], pending: true, live: true };
    T.entries.push({ role: "user", text: "noch" }, cur2); T.current = cur2; busy = true; busyThread = "ag:t";
    status = { assistant: { busy: true, thread: "ag:t" } };
    await R();
    out.resync_live = [busy, !!cur2.resumed, cur2.meta || null];
    const ev = fs.readFileSync(root + "/static/js/events.js", "utf8"), made = [];
    let reconnects = 0;
    class EventSource { constructor() { this.readyState = 0; made.push(this); } addEventListener() {} static CLOSED = 2; }
    const document = { dispatchEvent() {} }, later = (f) => f();
    eval(ev.slice(ev.indexOf("export function connectEvents("), ev.indexOf("\n}\n", ev.indexOf("export function connectEvents(")) + 2).replace(/^export /, "").replace(/setTimeout\(/g, "later(")
      + `connectEvents(() => {}, () => reconnects++);`);
    made[0].onopen();
    made[0].onerror(); made[0].onopen();
    made[0].readyState = 2; made[0].onerror(); made[1].onopen();
    out.reconnect = [reconnects, made.length];
  }
  // A clipped note on a pill's title goes (finding 19).
  {
    eval(line("const bareTitle") + `out.bare = bareTitle("Ein Tag in der Stadt (no window of the app is open right now: it shows");`);
  }
  // A failed card's pill goes, in this window's entries and in what Earlier messages drew (finding C6).
  {
    const persist = () => {}, scheduleFrame = () => {}, renderEarlier = () => {}, agThread = () => "ag:t", shown = "ag:t", dirtyEntries = new Set(), isoDate = () => "2026-12-06";
    const pill = (n) => ({ kind: "tool", id: "t" + n, name: "mcp__tandem__give_card", done: true, isError: false, text: `Card ${n} (ag-20261206#${n}) on the canvas: X` });
    const T = { entries: [{ role: "assistant", parts: [pill(40), pill(1)] }] }, drawn = { role: "assistant", parts: [pill(40)] };
    const thread = () => T, earlier = new Map([["ag:t", { drawn: new Map([[3, drawn]]) }]]);
    eval(line("const TANDEM_TOOL") + line("const tandemTool") + line("const leavesMark") + fn("function toolHref(") + fn("export function failedCards(") + `
      failedCards("2026-12-06", [40]);`);
    out.failed = [T.entries[0].parts.map((p) => p.isError), drawn.parts[0].isError];
  }
  // A window that came back while a reply was coming trims the compaction it missed once the reply ends (finding 26).
  {
    let busy = true;
    const chat = { get busy() { return busy; } }, E = {}, earlierOf = () => E, pruneMarks = () => {}, persist = () => {}, renderChat = () => {}, renderEarlier = () => {};
    let pinnedEntry = null;
    const shown = "x", api = async () => ({ start: 4, start_users: 1, total: 7 }), recoverReplies = async () => true;
    const localTurns = (t) => t.entries.length;
    const mk = () => ["u1", "a1", "u2", "a2", "u3", "a3"].map((x) => (x[0] === "u" ? { role: "user", text: x } : { role: "assistant", parts: [{ kind: "text", text: x }] }));
    const T = { entries: mk() }, thread = () => T;
    eval(fn("function missedCompaction(") + fn("async function recheckEarlier(") + `
      out.trim_busy = missedCompaction("x", T, { start: 4, start_users: 1 });
      E.recheck = true;`);
    out.trim_entries_busy = T.entries.length;
    busy = false;
    await recheckEarlier("x");
    out.trim_after = [T.entries.map((e) => (e.compact ? "|" : e.text || e.parts[0].text)).join(" "), E.recheck];
  }
  // The day's first message waits for the plan: held (the app's too), a submission's event doesn't end it, the plan's does;
  // a failed run ends it; Stop puts the text back; once ready, the next message isn't held (findings 5, 13, 38).
  {
    const listeners = new Set(), calls = [];
    let planState = { plan_wait: true };
    const api = async (url) => { calls.push(url); return planState; };
    const document = { addEventListener: (t, f) => listeners.add(f), removeEventListener: (t, f) => listeners.delete(f), documentElement: { dataset: { profile: "t" } } };
    const fire = (type, data) => [...listeners].forEach((f) => f({ detail: { type, data } }));
    const prompt = { value: "", dispatchEvent() {} }, $ = () => prompt;
    const T = { entries: [] }, thread = () => T, shown = "ag:t", isoDate = () => "D", isTeacherMode = () => true;
    let planReadyDay = null, pinnedEntry = null, scrollOnNextSync = false, busyThread = null, planHold = null;
    const setBusy = () => {}, scheduleFrame = () => {}, renderChat = () => {}, PLAN_WAIT_MAX = 60000;
    const setInterval = () => 0, clearInterval = () => {};
    const Event = class {};
    eval(fn("async function waitForPlan(") + `
      globalThis.W = { waitForPlan, ready: () => planReadyDay, reset: () => { planReadyDay = null; }, hold: () => planHold };`);
    const tick = () => new Promise((r) => setTimeout(r, 5));
    let done = null;
    const p1 = W.waitForPlan("[App] submitted", "app").then((v) => { done = v; });
    await tick();
    const held = T.entries.some((e) => e.held && e.origin === "app");
    fire("de.agentic", { profile: "t", do: "handed", scope: "review" });
    await tick();
    const afterHandin = done;
    fire("de.agentic", { profile: "t", planned: "D", tasks: [] });
    await p1;
    out.wait = [held, afterHandin, done, W.ready(), T.entries.length];
    W.reset();
    done = null;
    const p2 = W.waitForPlan("hallo");
    await tick();
    fire("de.agentic", { profile: "t", planned: null, failed: true });
    out.wait_failed = await p2;
    W.reset();
    const p3 = W.waitForPlan("mein Text");
    await tick();
    W.hold().cancel();
    out.wait_cancel = [await p3, prompt.value];
    planState = { plan_wait: false };
    W.reset();
    const n = calls.length;
    out.wait_none = [await W.waitForPlan("x"), calls.length - n, await W.waitForPlan("y"), calls.length - n];
  }
  // The assistant's events for Tandem's thread: a compaction trims the chat (compactedAg), a reset makes the next message
  // wait for the plan again and lets go of what the window kept, a reply's end runs what waited for it (findings 5, 6, 13, 26).
  {
    const spy = [];
    const T = { entries: [], current: null }, thread = () => T, shown = "ag:t", isAg = (k) => String(k).startsWith("ag:"), agThread = () => "ag:t";
    let askedIn = null, busyThread = null, pinnedEntry = null, scrollOnNextSync = false, lastSaved = 0, planReadyDay = "D";
    const readingBack = () => false, dirtyEntries = new Set(), setBusy = () => {}, persist = () => {}, scheduleFrame = () => {}, streaming = new Set(), revealed = new WeakMap(), threads = new Map();
    const compactedAg = (k) => spy.push("compacted " + k), clearPending = () => {}, sendQueued = () => {}, renderEarlier = () => {}, pruneMarks = () => {};
    const forgetTandemWindow = () => spy.push("forgot"), renderModeChip = () => {}, paintModelName = () => spy.push("model"), hasPending = () => false, ownThread = () => true;
    const recheckEarlier = (k) => spy.push("recheck " + k), setTimeout = (f) => f(), isoDate = () => "D", toast = () => {};
    const chat = { sentHere: false }, earlier = new Map([["ag:t", { recheck: true }]]);
    eval(fn("export function onAssistantEvent(") + `
      onAssistantEvent("assistant.init", { thread: "ag:t", session: "s", model: "claude-fable-5-2" });
      onAssistantEvent("assistant.compacted", { thread: "ag:t", before: 9, after: 2 });
      onAssistantEvent("assistant.done", { thread: "ag:t" });
      onAssistantEvent("assistant.reset", { thread: "ag:t" });
      out.events = [spy, planReadyDay, earlier.has("ag:t")];`);
  }
  console.log(JSON.stringify(out));
})().catch((e) => { console.log(JSON.stringify({ error: String(e && e.stack || e) })); });
'''


def page_logic(A):
    """The panel's rules run in node (teacher-mode.js): what the teacher opens while a result is read on stage waits,
    offered in the head (R43, finding 58, problem 1); a page card of another day comes on stage as today's card for its
    page (walk-through 13); a speaking session runs in the card it was started from, which keeps its own address (no card
    of its own); a unit's bare address is no card; a card picked on the rail opens where its page last was (a rule's
    Exercises half); the head says a section done with the teacher; the Plan in a narrow window. And assistant.js's: a
    stray block's line for the learner; a clipped note on a pill; a failed card's pill gone from saved and Earlier
    messages; a compaction missed while a reply came, trimmed when it ends; the first message's hold (waitForPlan); the
    events of Tandem's thread (compaction, reset, a reply's end, the model's name)."""
    import subprocess
    root = HERE.parent.parent
    run = lambda js: json.loads(subprocess.run(["node", "-e", js, "x", str(root)], capture_output=True, text=True, timeout=60).stdout or "null")
    try:
        t = run(TM_HARNESS) or {}
    except Exception as e:
        t = {"error": repr(e)}
    check(t.get("page_held") == [True, [], 3, "2026-12-06/3"] and t.get("card_held") == [True, [], 5] and t.get("check_held") == [True, []],
          f"the teacher's open_page or open_card while the card on stage shows a result just submitted (a card's feedback, a Check's result): the stage stays, the card marked on the rail and offered (R43, 58) ({t.get('page_held')}, {t.get('card_held')}, {t.get('check_held')})")
    check(t.get("not_reading") == [True, ["#/de/grammar/sheets/a1"]] and t.get("learner") == [True, ["#/de/grammar/sheets/a1"]],
          "…nothing being read, it comes on stage; the learner's own click always does")
    check(t.get("past") == ["2026-12-06", None, ["#/de/unit/a1-01/grammar"]],
          f"a page card of another day (the calendar, an old receipt) comes on stage as today's card for its page, made or pointed by the server (walk-through 13) ({t.get('past')})")
    check(t.get("starts") == [True, "#/de/unit/a1-01/speak", 7, 0],
          f"a speaking session started from a card runs in that card's box, the card keeping its own address, and makes no card of its own ({t.get('starts')})")
    check(t.get("bare") == ["view", 0], "a unit's bare address makes no card (unit.js puts its step's address in its place)")
    check(t.get("own") == ["#/de/grammar/a1-01/sein/practice"], f"a card picked on the rail opens where its page last was, a rule's Exercises half ({t.get('own')})")
    check(t.get("done_head") is True, "the panel's head says a section is done with the teacher (53)")
    check(t.get("plan") == [False, True], "a narrow window: Plan is pressed only while the plan is the column showing, so one press shows it (problem 9)")
    if t.get("error"):
        check(False, f"(the teacher-mode harness ran: {t['error'][:300]})")
    try:
        a = run(ASST_HARNESS) or {}
    except Exception as e:
        a = {"error": repr(e)}
    check(a.get("stray") == [["Your teacher is putting that on a card"]] and a.get("stray_says") == [True],
          f"a stray block: the learner's chat shows a neutral line, the instruction to give_card is the teacher's alone (22) ({a.get('stray')})")
    check(a.get("merged") == "[App] The learner finished:\n- Check a1-02\nThe learner finished:\n- Lesen\nWhere it stands now:\n- A1 unit 2 (a1-02): Check done\n- Prüfung A1: 2 of 5 parts passed (written 80%, Lesen 70%); not yet: Hören"
          and a.get("merged_bare") == "[App] The learner finished:\n- a\nThe learner finished:\n- b\nWhere it stands now:\n- A1 unit 2 (a1-02): x",
          f"two reports queued behind one answer go as one: the earlier's \"Where it stands now\" lines stay, only one the later repeats goes by the later's (tandem-context:1) ({a.get('merged')!r}, {a.get('merged_bare')!r})")
    check(a.get("resync") == [[True, 0], False, "Interrupted", False, False, None, ["clear", "recover ag:t", "queued"]]
          and a.get("resync_live") == [True, True, None] and a.get("reconnect") == [2, 2],
          f"the event stream back after a server restart: a reply whose end it missed is over (Tandem's filled in from the log, the queue goes on), one still coming is taken up again, nothing while a message is on its way; a dropped stream says it's back, one given up on is opened again (frontend-ux:4) ({a.get('resync')}, {a.get('resync_live')}, {a.get('reconnect')})")
    check(a.get("bare") == "Ein Tag in der Stadt", "a pill's title loses a note an older log clipped mid-way (19)")
    check(a.get("failed") == [[True, False], True], "a picture card that never showed: its pill goes from the window's saved replies and from Earlier messages (C6)")
    check(a.get("trim_busy") is False and a.get("trim_entries_busy") == 6 and a.get("trim_after") == ["| u3 a3", False],
          f"a window back while a reply came: the compaction it missed is trimmed once the reply ends (R9) ({a.get('trim_after')})")
    check(a.get("wait") == [True, None, True, "D", 0] and a.get("wait_failed") is True and a.get("wait_cancel") == [False, "mein Text"]
          and a.get("wait_none") == [True, 1, True, 1],
          f"the day's first message waits for the plan (the app's too); a submission's event doesn't end it, the plan's or a failed run's does; Stop puts the text back; once ready none is held (5, 13, 38) ({a.get('wait')}, {a.get('wait_none')})")
    check(a.get("events") == [["model", "compacted ag:t", "recheck ag:t", "forgot"], None, False],
          f"Tandem's thread events: the model's name painted, a compaction trims the chat, a reply's end runs what waited, a reset makes the next message wait again and lets go (6, 13, 66) ({a.get('events')})")
    if a.get("error"):
        check(False, f"(the assistant harness ran: {a['error'][:300]})")
    # Coming up lists the first few, the rest counted (54), run.
    tj = (root / "language" / "static" / "js" / "teacher.js").read_text(encoding="utf-8")
    fn = tj[tj.find("const COMING_SHOWN"):]
    fn = fn[:fn.find("\n}\n") + 2]
    js = ("const esc = (s) => String(s); const day = (d) => d;\n" + fn +
          "\nconst h = coming({timeline: Array.from({length: 8}, (_, i) => ({text: 'r' + i, late_days: 0})), waiting: 2});"
          "\nconsole.log(JSON.stringify([(h.match(/<li>/g) || []).length, h.includes('3 more due')]));")
    try:
        got = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30).stdout)
    except Exception as e:
        got = repr(e)
    check(got == [5, True], f"Coming up lists the first due reminders, the rest counted (54) ({got})")
    # The page's own focus and lookups (problems 2, 5): run.
    core = (root / "static" / "js" / "core.js").read_text(encoding="utf-8")
    d = core[core.find("export const $ = "):]
    d = d[:d.find(";\n") + 2].replace("export ", "")
    mf = core[core.find("export const mayFocus"):]
    mf = mf[:mf.find(";\n") + 2].replace("export ", "")
    js = ("const sleeping = {getAttribute: () => null}; const root = {querySelector: (s) => s === '[data-sleep-id=\"play\"]' ? sleeping : null};"
          "const app = {dataset: {}}; let typing = false; const document = {querySelector: () => null, getElementById: () => app, get activeElement() { return {closest: () => typing} }};\n"
          + d + mf + "\nconst out = [$('#play', root) === sleeping, $('#play', document) === null, mayFocus()];"
          " typing = true; out.push(mayFocus()); typing = false; app.dataset.tmBy = 'teacher'; out.push(mayFocus()); console.log(JSON.stringify(out));")
    try:
        got = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30).stdout)
    except Exception as e:
        got = repr(e)
    check(got == [True, True, True, False, False],
          f"a page asleep finds its own elements by id in its own box; a page drawn while the learner types to the teacher, or brought by the teacher, leaves the keyboard alone (R13) ({got})")
    lj = root / "language" / "static" / "js"
    src = {f: (lj / f).read_text(encoding="utf-8") for f in ("grammar-practice.js", "write.js", "review.js", "unit.js", "input.js", "path.js", "wordbank.js",
                                                              "vocab.js", "explainers.js", "speak.js", "mix.js", "playground.js")}
    check("if (mayFocus()) m.api.focus();" in src["grammar-practice.js"] and "if (mayFocus()) { host.scrollIntoView" in src["write.js"] and "if (mayFocus()) toAnswer();" in src["review.js"],
          "…a rule's practice, a mixed review, a unit's writing task and Review ask before they take the focus (problem 2)")
    check("reset = $(\"#gp-reset\", host);" in src["grammar-practice.js"] and "play = $(\"#play\", body)" in src["unit.js"] and "play = $(\"#play\", view)" in src["input.js"]
          and "$(\"#lt-count\", view)" in src["path.js"] and "countEl.textContent" in src["unit.js"],
          "…and what a page paints after an await is taken at render or looked up in its own view (problem 5)")
    check("park() { stopSpeaking(); return true; }" in src["wordbank.js"] and "park() { stopSpeaking(); return true; }" in src["vocab.js"]
          and "park() { stopSpeaking(); return true; }" in src["explainers.js"] and "reroute(hash) {" in src["explainers.js"] and "!inFront(view.firstElementChild)" in src["explainers.js"],
          "a word bank pack, Vocabulary and a grammar card sleep behind another card, a grammar card's keys not while asleep (problem 6, C5)")
    tmj = (root / "static" / "js" / "teacher-mode.js").read_text(encoding="utf-8")
    check('const SEVERAL = new Set(["unit", "grammar", "sheet", "explainer", "words", "input", "mix", "level", "tests"]);' in tmj
          and "const cleanups = new WeakMap();" in src["unit.js"] and "cleanup?.()" not in src["unit.js"].replace("cleanups.get(view)?.()", ""),
          "two sections of a unit (and two rules…) may sleep side by side: unit.js keeps each view's cleanup")
    check("reading: () => !dead && viewing != null && hasFeedback(viewing)" in src["playground.js"] and "reading: () => fresh" in src["speak.js"]
          and "reading: () => !!ctx.result || (step === \"write\" && writingReading())" in src["unit.js"] and "reading: () => ended" in src["mix.js"]
          and "reading: () => ended" in src["path.js"], "the pages that show a result just submitted say so (reading): the canvas, a Check, a text's feedback, a debrief, a review's and a test's result")
    check("was.handle.destroy()" in src["playground.js"][src["playground.js"].find("const paintCard"):][:900],
          "a card set aside while drawn stops what it ran: its clock, a recording, a conversation (problem 16)")
    check('location.replace(`#/de/unit/${id}/${step}`);' in src["unit.js"] and 'document.getElementById("app")?.classList.contains("teacher-mode")' in src["unit.js"],
          "Tandem: a unit's bare address goes on to the step it shows, so the card is that section's (the manual course shows it where it is)")
    check("const handScope = (scope) => HANDIN_KINDS.has(kindOf(scope)) && /^[a-z]+(?::[\\w./-]+)?$/.test(String(scope));" in tmj,
          "a list's bare key (the grammar cards', explainer:) asks for no Submit (problem 11: no 400s)")


def cards_canvas(tmp, A, day):
    """The teacher's cards and their canvas (the review's group B): a card an earlier day left open never blocks the next
    one (it is set aside, and is on today's rail meanwhile); give_card's aside; a finished card whose report never came,
    or that its clock checked, is told with the next message, and one the canvas reported isn't; Do it again sends
    nothing and the teacher reads it in open_card; Earlier messages and a recovered reply keep the cards' pills; a picture
    card that never showed is told once; the course's grammar ids and a task's target; the pages open_page can open; and
    the page's side, read from the source: a guided dialogue's submission, what a card keeps and tells (R12), the timed card
    (R14), the live card on the rail, and the rest."""
    import playground as P
    hub = Hub()
    de = api(tmp / "cc1", hub=hub)
    de.post("settings", {"auto_cards": False})
    ag, pg = de.agentic, de.playground
    de.post("ag/enter", {})
    call = lambda name, **inp: ag.tool(name, inp)
    sid0 = "ag-" + day.d.strftime("%Y%m%d")

    # Finding 16: a card left open, the next day, and six days later.
    r = call("give_card", card=dict(EX))
    check(not r["isError"] and pg.session(sid0)["cards"][0]["state"] == "open", "(a card given, left open)")
    day.go(1)
    sid1 = "ag-" + day.d.strftime("%Y%m%d")
    de.post("ag/page", {"href": "#/de/review"})  # (a page card first: today's container, with no card of the teacher's yet)
    de.get("ag/state", {})
    cd = de.get("ag/cards", {})[1]
    dd = de.get("ag/day", {})[1]
    check(cd["live"] == dd["live"] == (day.d - dt.timedelta(days=1)).isoformat(), "the next day: ag/cards and ag/day name the day of the card left open (live)")
    oc = ag.sections()["open_card"]
    check("was left open" in oc and f"{sid0}#1" in oc and "sets it aside" in oc, f"…open_card: it is still theirs to finish, and the next card sets it aside ({oc[:90]})")
    check("THE TEACHER'S CARD STILL OPEN" in ag._planner_prompt(day.d.isoformat(), {"due": [], "reviews_due": 0}) ,
          "…the daily planner is told of it too (the doubt on R31)")
    r = call("give_card", card={**LESSON, "title": "Dativ"})
    old = pg.session(sid0)["cards"][0]
    check(not r["isError"] and r["text"].startswith(f"Card 2 ({sid1}#2) on the canvas: Dativ. Set aside: card 1 of") and "left unfinished" in r["text"],
          f"give_card the next day: on today's canvas, and the card left open is set aside, said so ({r['text'][:110]})")
    check(old["state"] == "left" and old.get("left_at") and pg.session(sid1)["cards"][0]["state"] == "open",
          "…the old card is set aside unfinished (left), the new one open on today's container")
    check(de.get("ag/cards", {})[1]["live"] is None and "Dativ" in ag.sections()["open_card"] and "left open" not in ag.sections()["open_card"],
          "…nothing is live any more; open_card names today's card")
    idx = ag.index_path.read_text()
    check(f"{sid0}#1" in idx and "set aside unfinished" in idx, "…and the index says so")
    check([d["open"] for d in de.get("ag/cards", {})[1]["days"]] == [1, 0], "…a card set aside isn't counted open")
    pg.submit(sid1, 2, {"summary": "read"})
    # replace_card, repeat_card and the learner's Do it again, with a card of an earlier day open: today's canvas
    for how in ("replace", "repeat", "again"):
        dsid = "ag-" + day.d.strftime("%Y%m%d")
        n0 = len(pg.session(dsid)["cards"]) if pg._path(dsid).exists() else 0
        call("give_card", card={**LESSON, "title": f"open {how}"})
        day.go(6 if how == "again" else 1)
        tsid = "ag-" + day.d.strftime("%Y%m%d")
        r = (call("replace_card", card={**LESSON, "title": "new"}) if how == "replace" else call("repeat_card", ref=f"{sid1}#2") if how == "repeat"
             else {"text": "Set aside" if de.post("ag/again", {"ref": f"{sid1}#2"})[0] == 200 else "", "isError": False})
        prev = pg.session(dsid)["cards"][n0]
        check(not r["isError"] and "Set aside" in r["text"] and prev["state"] == "left" and pg.session(tsid)["cards"][-1]["state"] == "open",
              f"{how} with an earlier day's card open: the old one set aside, the new one on today's canvas ({r['text'][:80]})")
        pg.submit(tsid, pg.session(tsid)["cards"][-1]["n"], {"summary": "ok"})
    # give_card's aside: today's open card set aside, at the teacher's word (the learner wanted to stop it).
    tsid = "ag-" + day.d.strftime("%Y%m%d")
    call("give_card", card={**LESSON, "title": "stop me"})
    r = call("give_card", card={**LESSON, "title": "plain"})
    check(r["isError"] and "still open" in r["text"], "give_card with today's card open: refused, as before")
    r = call("give_card", card={**LESSON, "title": "instead"}, aside=True)
    cs = pg.session(tsid)["cards"]
    check(not r["isError"] and cs[-2]["state"] == "left" and cs[-1]["spec"]["title"] == "instead" and "Set aside: card" in r["text"],
          "give_card aside: today's open card is set aside unfinished, the new one given")
    gc = next(t for t in A.TOOLS if t["name"] == "give_card")
    check("aside" in gc["inputSchema"]["properties"] and "card" in gc["inputSchema"]["properties"] and "aside: true" in A.AG_PROMPT,
          "…in its schema and the prompt")
    pg.submit(tsid, cs[-1]["n"], {"summary": "ok"})

    # Findings 15, 30, 37: a finished card no report told comes with the next message; one the canvas reported doesn't.
    ag.seen_turn()
    time.sleep(0.01)
    call("give_card", card=dict(EX))
    n = pg.session(tsid)["cards"][-1]["n"]
    pg.submit(tsid, n, {"score": 0.33, "summary": "1/3 right."})
    mine = (ag.sections().get("since_last_time") or {}).get("your_cards") or []
    check(len(mine) == 1 and f"Card {n} (exercises · den, einen)" in mine[0] and "never reached you" in mine[0] and "33%" in mine[0],
          f"a card finished whose report never reached the teacher: since_last_time's your_cards ({mine})")
    coach = ag.coach()
    block, *_ = coach.context_block({"page": "x", "card_reported": [f"{tsid}#{n}"]}, "P", "", {}, "", session="s")
    was = pg.session(tsid)["cards"][-1].get("reported")
    coach.on_turn(ag.thread(), "user", "[App] Card done.", "canvas")
    check("never reached you" not in block and "card_reported" not in block and not was and pg.session(tsid)["cards"][-1].get("reported"),
          "…the canvas's message names the card (card_reported): not a section, not told again, and noted once the message went (finding 35)")
    ag.seen_turn()
    time.sleep(0.01)
    call("give_card", card=dict(EX))
    n = pg.session(tsid)["cards"][-1]["n"]
    pg.submit(tsid, n, {"score": 0.5, "summary": "timed", "time_up": True})
    mine = " ".join((ag.sections().get("since_last_time") or {}).get("your_cards") or [])
    check(pg.session(tsid)["cards"][-1]["result"].get("time_up") is True and "time ran out" in mine and "haven't submitted it" in mine,
          "a card its clock checked (time_up kept with its result): told as not submitted, seen in passing (R14)")
    check("[App] Card 2" in A.AG_PROMPT and "your_cards" in A.AG_PROMPT and "a repeat of" in A.AG_PROMPT and "couldn't be shown" in A.AG_PROMPT,
          "AG_PROMPT describes a card's report, your_cards, and the card that couldn't be shown (finding 18)")
    pg.submit(tsid, n, {"summary": "x"})

    # Findings 18, 32: Do it again sends nothing; open_card says the learner set it again.
    status, out = de.post("ag/again", {"ref": f"{sid1}#2"})
    oc = ag.sections()["open_card"]
    check(status == 200 and f"set again by the learner (their Do it again) from {sid1}#2" in oc, f"Do it again: open_card names it, set again by the learner ({oc[:100]})")
    pg.submit(out["sid"], out["card"]["n"], {"summary": "x"})

    # Findings 19, 64, 3: the log's replies keep the pills of the cards they made or opened.
    ag.append_turn("user", "Was nun?")
    ag.append_turn("assistant", f"[give_card: Card 4 ({tsid}#4) on the canvas: Im Park]")
    ag.append_turn("assistant", f"Here is a card.\n\n[give_card: Card 5 ({tsid}#5) on the canvas: den, einen]\n[add_task: Task added (k123456)]\n"
                                "[give_card refused: card 5 is open]\n\nGo ahead.\n[open_page: Card 6 (" + tsid + "#6) opened beside the chat: Hallo! · Words]")
    t1, t2 = ag.chat_page()["turns"][-2:]
    check(t1["text"] == "" and t1["parts"] == [{"kind": "tool", "name": "give_card", "text": f"Card 4 ({tsid}#4) on the canvas: Im Park"}],
          "Earlier messages: a reply that only gave a card keeps that card's pill (R26)")
    check([p["kind"] + ":" + p.get("name", "") for p in t2["parts"]] == ["text:", "tool:give_card", "text:", "tool:open_page"]
          and t2["parts"][0]["text"] == "Here is a card." and t2["text"] == "Here is a card.\n\nGo ahead.",
          "…a reply's pills in their places among its words; a call that leaves nothing, or refused, isn't there")
    asst = (HERE.parent.parent / "static" / "js" / "assistant.js").read_text(encoding="utf-8")
    draw = asst[asst.find("function renderEntry(entry)"):asst.find("function retryReply(entry)")]
    check("if (mark) pills.push(mark);" in draw and "div.appendChild(mark)" not in draw
          and -1 < draw.find("for (const part of entry.parts)") < draw.find("div.append(...pills);") < draw.find("actionRow(entry)") < draw.find("workingLine(entry)"),
          "…and the chat draws them under the reply's words, in their order, above the working line")
    mark = asst[asst.find("function toolMark(part, entry, live, coming = live)"):asst.find("/* ================= Teacher mode's reports in the chat")]
    check('const TANDEM_WRITES = new Set(["give_card", "replace_card"]);' in asst and "TANDEM_WRITES.has(tool)" in mark
          and "toolMark(part, entry, live && !said, live || entry.parts.some((p) => streaming.has(p)))" in draw
          and -1 < mark.find('if (m?.phase === "writing") drop();') < mark.find("if (coming) return null;") < mark.find("makePill(key, page ? ICONS.arrowRight : null)")
          and 'TANDEM_WRITES.has(tt) ? "" : TANDEM_TOOL[tt]' in asst,
          "…a pill only once the reply has ended; before that only a card being written has a placeholder, taken away when its result comes; an opening says so on the working line")
    check(not any(x in asst for x in ("settlePill", "stepVanish", "function vanish(", '"settling"', '"vanishing"', "stepText")),
          "…and nothing settles, fades or closes up: the animations of a pill settling and of one going are gone")
    ren = asst[asst.find("function renderEarlier()"):][:2500]
    check("earlierParts(t, `earlier:${t.n}`)" in ren and "e.drawn" in ren and "entry.parts = earlierParts(reply, `rec:${reply.n}`" in asst
          and "e.drawn?.get(t.n)?.parts" in asst[asst.find("function pruneMarks"):][:700],
          "…drawn as settled pills in Earlier messages and in a reply recovered after the window closed, and kept when marks are pruned")

    # Finding C6: a picture card that never showed is told once (the first canvas to claim it, else open_card).
    ag.seen_turn()
    ended = stub_pictures(pg, fail=True)
    try:
        r = call("give_card", card=dict(PIC))
        n = int(re.match(r"Card (\d+)", r["text"]).group(1))
        check(wait_for(lambda: ended), "(the photo search failed)")
    finally:
        del pg.picture, pg._find_pictures
    f = pg.session(tsid).get("failed") or []
    oc = ag.sections()["open_card"]
    check(f and f[-1]["n"] == n and not f[-1]["told"] and "never showed" in oc and "send another" in oc,
          f"a picture card whose photo wasn't found: kept in the container, said in open_card ({oc[:80]})")
    check(de.post("ag/failed", {"sid": tsid, "n": n})[1] == {"tell": True} and de.post("ag/failed", {"sid": tsid, "n": n})[1] == {"tell": False},
          "…ag/failed: only the first window tells the teacher (W10)")
    check("never showed" not in ag.sections()["open_card"], "…and once told, open_card doesn't say it again")
    check(bool(raises(lambda: de.post("ag/failed", {"sid": "pg-1", "n": 1}), ValueError)), "…ag/failed takes a container's card only")

    # Findings C13, 21: the grammar rules' ids in course; a task's target with the page that opens it.
    course = ag.sections()["course"]
    gids = [g["id"] for g in de.unit(de.current_unit(de.state())).get("grammar") or []]
    import tandem_know as K
    gu = K.unit(ag, de.current_unit(de.state()), "grammar")
    check(gids and "grammar_rules" not in course and "next_unit_grammar_rules" not in course and all(f"[{g}]" in gu or f"g={g}" in gu for g in gids),
          f"course carries no rule ids (a per-unit inventory, R45): get_unit grammar gives them ({gids[:2]})")
    cur = de.current_unit(de.state())
    ag.apply_plan([{"op": "task", "text": "Practise the articles", "target": {"unit": cur, "section": "grammar", "point": gids[0]}}])
    tl = " ".join(ag.sections()["tasks"])
    check(f"[target {cur} grammar {gids[0]}: #/de/grammar/{cur}/{gids[0]}]" in tl, f"tasks: a task's target, with the page that opens it ({tl[:140]})")

    # Finding 25: the pages open_page can open, each id checked.
    L = de.level_label(de.state())[:2] if de.level_label(de.state())[:2] in ("A1", "A2", "B1", "B2", "C1") else "A1"
    bank = de.wordbank().get("A1") or []
    sh = next((s for s in de.sheets() if s.get("blocks")), None)
    good = [f"#/de/unit/{UID}/grammar?g={gids[0] if cur == UID else de.unit(UID)['grammar'][0]['id']}", "#/de/words/A1", f"#/de/write?unit={UID}",
            "#/de/write?level=B1", "#/de/tests", "#/de/grammar/cards"]
    if bank:
        good.append(f"#/de/words/A1/{bank[0]['id']}")
    if sh:
        good.append(f"#/de/grammar/sheets/{sh['id']}/{sh['blocks'][0]['id']}/practice")
    for h in good:
        r = call("open_page", href=h)
        check(not r["isError"] and r["text"].startswith("Card "), f"open_page {h}: a card of today ({r['text'][:70]})")
    r = call("open_page", href="#/de/drills")
    check(not r["isError"] and r["text"].startswith("Opened: Saved") and "not a card" in r["text"], f"open_page Saved: a view, not a card ({r['text'][:60]})")
    for h in ("#/de/words/A1/no-such-pack", "#/de/write/nope", f"#/de/unit/{UID}/grammar?g=nope", f"#/de/unit/{UID}/read?g=x", "#/de/input/nope",
              "#/de/grammar/sheets/a1/nope/practice", "#/de/drills/nope", "#/de/write?unit=nope"):
        r = call("open_page", href=h)
        check(r["isError"], f"open_page {h}: refused, with why ({r['text'][:60]})")
    # The doubt on R21: a tool that opens something says so when no window of the app is there to show it.
    de.hub.clients = set()
    try:
        r = call("open_page", href="#/de/review")
        check("no window of the app is open right now" in r["text"], "open_page with no window open: the result says it shows when they come back")
    finally:
        del de.hub.clients
    check(A.page_key("#/de/speak?mode=guided&help=guide&card=2026-12-05.2") == "cards" and A.page_key("#/de/speak?mode=guided&help=guide") == "speak?mode=guided&help=guide",
          "page_key: a card's guided dialogue is that card's (the canvas); a dialogue of the Speak page's is its own")

    # The page's side, read from the source.
    js, lj = HERE.parent.parent / "static" / "js", HERE.parent / "static" / "js"
    tm = (js / "teacher-mode.js").read_text(encoding="utf-8")
    pgjs = (lj / "playground.js").read_text(encoding="utf-8")
    cards = {f: (lj / "cards" / f).read_text(encoding="utf-8") for f in ("kit.js", "practice.js", "read.js", "listen.js", "write.js", "speak.js")}
    spk = cards["speak.js"]
    # Findings 14, 27: the guided dialogue of a card submits when the learner comes back, without a reload.
    check("&card=${tm[1]}.${tm[2]}" in spk and "CARD_TALK.test(query) ? \"cards\"" in tm and "[?&]card=(\\d{4}-\\d{2}-\\d{2})\\.(\\d+)" in tm,
          "a card's guided dialogue names its card; the panel runs it in the canvas's place, which is drawn again on the way back (14, 27)")
    unpark = pgjs[pgjs.find("    unpark() {"):][:500]
    reroute = pgjs[pgjs.find("    reroute(hash) {"):][:700]
    check("handGuided();" in unpark and "handGuided();" in reroute and "paintCard(c, x.slot)" in pgjs[pgjs.find("const handGuided"):][:500],
          "…and the canvas that wakes or takes another card submits a dialogue that ended meanwhile (no reload needed)")
    # Findings 29, 17, 38: what the learner did on an open card is kept and told (R12).
    check("keep: { get: () => store.get(workKey(card), null)?.state ?? null," in pgjs and "...(box ? {" in pgjs[pgjs.find("const ctxFor"):][:900]
          and "card_progress: box && open ? (store.get(workKey(open), null)?.said" in pgjs,
          "the canvas keeps each open card's work under its key (Tandem's only) and tells it as card_progress")
    for f in ("practice.js", "read.js", "listen.js", "write.js", "speak.js"):
        check("keepOf(ctx)" in cards[f], f"cards/{f}: its cards keep what was done, and say it for the teacher")
    check("restore: results[i] ?" in cards["practice.js"] and "picked, onPick" in cards["read.js"] and "matchSelect(o.choices, picks[i]" in cards["read.js"]
          and "used = ctx.done ? prior.plays || 0 : Math.min(plays" in cards["listen.js"], "…and are drawn again as they were: checked items, picks, matches, plays used")
    check("asleep.get(\"canvas\")?.provider?.()?.context?.card_progress" in tm, "…told too while the card waits behind another card or the panel is closed")
    check("dropWork(card)" in pgjs and 'ownKey(`ag.work.${sid}.`)' in pgjs, "…and let go once the card is finished, set aside or replaced")
    # Finding 37: a timed card at zero is checked, and its report waits for the learner's Submit (R14).
    check("onEnd: () => { ctx.timeUp?.(); onEnd?.(); }" in cards["kit.js"] and cards["write.js"].count("ctx.timeUp?.()") == 3
          and "held.set(card.n, reportOf(" in pgjs and 'id="pg-hand"' in pgjs and "if (s.type !== \"wrap\" && !late)" in pgjs,
          "a card's clock at zero checks it; in Tandem its report waits for the learner's Submit")
    # Findings 18, 32: Do it again sends nothing.
    again = pgjs[pgjs.find("const doAgain"):][:500]
    check("tell(" not in again and "chose to do" not in pgjs, "Do it again sends the teacher nothing (R14, R17)")
    # Finding 16: an earlier day's open card is on today's rail, and its own day isn't forced on the calendar.
    check("liveDay: t.live" in tm and "t.live !== t.today && t.live !== want" in tm and "if (!picked && !cardDay && day && day === live" in tm
          and "data-day=" in pgjs, "today's rail lists the card an earlier day left open first; opening it keeps today's rail")
    check('(c.state === "left") {' in pgjs.replace("((past && card.state !== \"done\") || card.state === \"left\") {", '(c.state === "left") {')
          and "Set aside unfinished." in pgjs, "a card set aside shows as such, with Do it again")
    # Finding C7: after midnight, an address without a day is today's, the real one.
    check("(m[1] || isoDate()) !== opts.day" in pgjs, "after midnight, Today isn't the canvas drawn yesterday (C7)")
    # Finding 41: a Playground session followed to from Tandem opens in the Playground.
    check("if (sid && isTeacherMode()) {" in pgjs and "Open it in the Playground" in pgjs, "a Playground session in Tandem's panel: it opens in the Playground (41)")
    # Finding 22: a stray block tells the teacher once.
    check("strayFence(cur, key)" in asst and "function strayFence" in asst and "fixTries >= 2" in asst[asst.find("function strayFence"):][:300],
          "a stray ```card block: the teacher is told once to call its tool (22)")
    # Finding C6, the page's side: the pill of a card that never showed goes; one window tells the teacher.
    check("cardFailed(data)" in asst and 'de("ag/failed", { sid, n: data.n })' in pgjs, "…a failed picture card's pill goes, and the canvas claims before it tells (C6)")
    # Finding 38: a message from the app waits for the day's plan too.
    check("waitForPlan(text, origin, extra)" in asst, "the day's first message from the app waits for the plan as the learner's does (38)")
    day.go(-9)


def review_round(tmp, A, day):
    """The review of the cards rebuild, the server's side: a mixed review only where the course has one (7); writing
    feedback and a conversation's end from the manual course are never a report, from a job's own thread too (12); a card
    an earlier day left open, finished after the teacher's turn of a later day, told when its report was lost (13); a card
    the app refuses sets nothing aside (15); a card set aside answers its submit in its own words (16); a picture card that
    never showed leaves no pill in Earlier messages, and the rail's day names it (18); a submission counts on the card it came
    from (10); a stage 1 that can't read the plan is an app_note, never a refused message (20); the prompt's example of a
    tool's result is the card form (11); a tool's logged marker keeps the card's name whole (19)."""
    import playground as P
    hub = Hub()
    de = api(tmp / "rr1", hub=hub)
    de.post("settings", {"auto_cards": False})
    ag, pg = de.agentic, de.playground
    de.post("ag/enter", {})
    call = lambda name, **inp: ag.tool(name, inp)

    # 7: a mixed review comes after every fourth unit of a level; open_page refuses the others, naming those that have one.
    mx = de.mix_points()
    no = next(u for u in de.order if u not in mx)
    r = call("open_page", href=f"#/de/mix/{no}")
    check(r["isError"] and "every fourth unit" in r["text"] and mx[0] in r["text"] and not (pg._path("ag-" + day.d.strftime("%Y%m%d")).exists()
          and pg.session("ag-" + day.d.strftime("%Y%m%d")).get("pages")), f"open_page refuses a mixed review a unit doesn't have, naming those that have one (7) ({r['text'][:120]!r})")
    check(not call("open_page", href=f"#/de/mix/{mx[0]}")["isError"] and "every fourth unit" in json.dumps(A.TOOLS), "…opens one that exists; the tool says which units have one")

    # 12: a job started from a window of the manual course logs from its own thread as that window's.
    de._do_fake_feedback = lambda req: de.log("write", "Mein Tag (40 words)", id="w1", words=40, unit=UID)
    seen0 = time.time() - 600
    ag._mutate(lambda d: d["seen"].update(ts=seen0, day=_iso(seen0)))
    with de.window(False):
        jid = de._job("fake-feedback", {})
    wait_for(lambda: de.jobs[jid]["state"] != "running")
    rows = [json.loads(x) for x in (de.prog / "log.jsonl").read_text().splitlines()]
    w = next(x for x in reversed(rows) if x.get("type") == "write")
    act = [x for e, x in hub.events if e == "de.activity" and x.get("type") == "write"]
    check(w.get("tandem") is False and act and act[-1].get("tandem") is False,
          "writing feedback asked for in the manual course: the line its job logs on its own thread says so, and its de.activity (12)")
    check(ag.report(0)["text"] == "", "…so no Tandem window reports it")
    with de.window(True):
        logline(de, "level", "A1 lesen: 80%")
    rep = ag.report(0)
    coach = ag.coach()
    block, *_ = coach.context_block({"page": "x", "reported_upto": rep["upto"]}, "T", "", {}, "", session="s1")
    check(rep["text"] and "Mein Tag" in block[block.find("their work"):][:400],
          f"…and it is told with the next message (their_work), even after a Tandem report (12) ({block[block.find('their work'):][:160]!r})")
    coach.on_turn(ag.thread(), "user", "ok", None)

    # 13: a card left open from an earlier day, finished after the teacher's turn of a later day, its report lost.
    de2 = api(tmp / "rr2")
    de2.post("settings", {"auto_cards": False})
    ag2, pg2 = de2.agentic, de2.playground
    de2.post("ag/enter", {})
    day.go(-1)
    try:
        r = ag2.tool("give_card", {"card": dict(EX)})
        sidy = "ag-" + day.d.strftime("%Y%m%d")
    finally:
        day.go(1)
    check(not r["isError"], "(yesterday's card, left open)")
    ag2.seen_turn()  # (the teacher's turn of today)
    pg2.submit(sidy, 1, {"score": 1, "summary": "3/3"})
    mine = (ag2.sections().get("since_last_time") or {}).get("your_cards") or []
    check(any(f"of {sidy[3:7]}-{sidy[7:9]}-{sidy[9:11]}" in x and "never reached you" in x for x in mine),
          f"a card an earlier day left open, finished after today's turn, its report lost: told with the next message (13) ({mine})")

    # 15: a card the app refuses sets nothing aside: today's open card, and an earlier day's.
    de3 = api(tmp / "rr3")
    de3.post("settings", {"auto_cards": False})
    ag3, pg3 = de3.agentic, de3.playground
    de3.post("ag/enter", {})
    sid3 = "ag-" + day.d.strftime("%Y%m%d")
    ag3.tool("give_card", {"card": dict(EX)})
    r = ag3.tool("give_card", {"card": {**EX, "items": []}, "aside": True})
    check(r["isError"] and "items" in r["text"] and pg3.session(sid3)["cards"][0]["state"] == "open" and "none" not in str(ag3.sections()["open_card"]),
          f"a refused give_card with aside: the open card stays open (15) ({r['text'][:80]!r})")
    r = ag3.tool("give_card", {"card": {**EX, "type": "wrap"}, "aside": True})
    check(r["isError"] and pg3.session(sid3)["cards"][0]["state"] == "open", "…a card type Tandem refuses (wrap): the same")
    day.go(1)
    try:
        r = ag3.tool("replace_card", {"card": {**EX, "items": []}})
        check(r["isError"] and pg3.session(sid3)["cards"][0]["state"] == "open" and de3.get("ag/day", {})[1]["live"] == (day.d - dt.timedelta(days=1)).isoformat(),
              "…the next morning, a refused card leaves yesterday's open card in play (15)")
        r = ag3.tool("give_card", {"card": dict(EX)})
        check(not r["isError"] and "Set aside: card 1 of" in r["text"], "…and the next good card sets it aside, and says so")
        # 16: a card set aside answers a late submit in its own words, not a photo search's.
        err = raises(lambda: pg3.submit(sid3, 1, {"score": 1}), RuntimeError, "set aside")
        check(err is not None and "photo" not in str(err), f"a card set aside while its page still ran: its submit says it was set aside (16) ({err})")
    finally:
        day.go(-1)

    # 18: a picture card that never showed: no pill in Earlier messages, and the rail's day names it.
    sid = "ag-" + day.d.strftime("%Y%m%d")
    ag.tool("give_card", {"card": dict(EX)})
    with de.lock:
        s = pg.session(sid)
        s.setdefault("failed", []).append({"n": 40, "type": "picture", "title": "Im Park", "error": "no photo", "at": time.time(), "told": True})
        pg._save(s)
    ag.append_turn("assistant", f"Schau mal.\n[give_card: Card 40 ({sid}#40) on the canvas: Im Park]\n[give_card: Card 1 ({sid}#1) on the canvas: den, einen]")
    parts = ag.chat_page()["turns"][-1].get("parts") or []
    check([p.get("text", "")[:7] for p in parts if p["kind"] == "tool"] == ["Card 1 "] and de.get("ag/day", {})[1].get("failed") == [40],
          f"a picture card that never showed has no pill in Earlier messages, and ag/day lists it for the window's own pills (18) ({parts})")

    # 10: a submission counts on the card it came from; one from before claims named theirs by its day.
    de.post("ag/page", {"href": f"#/de/unit/{UID}/grammar"})
    n_g = next(p["n"] for p in de.get("ag/day", {})[1]["pages"] if p["scope"] == f"unit:{UID}/grammar")
    yday = (day.d - dt.timedelta(days=1)).isoformat()
    de.log_answer(f"unit:{UID}", True)
    out = ag.handin(f"unit:{UID}/grammar", href=f"#/de/tandem/cards/{yday}/{n_g}")
    ag.note_handed(out["scope"], out["upto"], out["from"])
    st = {p["n"]: p["status"] for p in de.get("ag/day", {})[1]["pages"]}
    check(ag.data()["handed"][f"unit:{UID}/grammar"][-1].get("card") == f"#/de/tandem/cards/{yday}/{n_g}" and not st[n_g].get("handed"),
          f"a submission names the card it came from: today's card of the page doesn't count another day's card's as its own (10) ({st[n_g]})")
    de.log_answer(f"unit:{UID}", False)
    out = ag.handin(f"unit:{UID}/grammar", href=f"#/de/tandem/cards/{day.d.isoformat()}/{n_g}")
    ag.note_handed(out["scope"], out["upto"], out["from"])
    st = {p["n"]: p["status"] for p in de.get("ag/day", {})[1]["pages"]}
    check(st[n_g].get("handed") == 1, "…and counts its own (10)")

    # 20: a timeline entry stage 1 can't read: the message still goes, with an app_note.
    de4 = api(tmp / "rr4")
    ag4 = de4.agentic
    de4.post("ag/enter", {})
    ag4._mutate(lambda d: d["timeline"].append({"id": "tbad001", "text": "hand-edited"}))
    sec = ag4.sections()
    block, *_ = ag4.coach().context_block({"page": "x"}, "T", "", {}, "", session="s1")
    check("app_note" in sec and "app note" in block.replace("_", " "), f"a plan entry stage 1 can't read: the teacher gets an app_note and the message goes (20) ({str(sec)[:120]})")

    # 11: the prompt's example of a tool's result is the card form, with its ref.
    check("Card 3 (ag-20261206#3) opened beside the chat: Hallo! · Grammar" in A.AG_PROMPT and '("Opened: ' not in A.AG_PROMPT,
          "AG_PROMPT's example of open_page's answer is the card form, its ref what the card tools take (11)")
    # 19: a tool's logged marker keeps the card's ref and name, not the notes added after it.
    check(A.Coach.mark_text("give_card", "Card 2 (ag-20261206#2) on the canvas: Ein sehr langer Titel. Set aside: card 1 of 5 Dec (…), left unfinished (no window of the app is open right now: it shows when they come back)")
          == "Card 2 (ag-20261206#2) on the canvas: Ein sehr langer Titel" and A.Coach.mark_text("open_page", "Card 3 (ag-20261206#3) opened beside the chat: Review. They haven't submitted anything yet: say …")
          == "Card 3 (ag-20261206#3) opened beside the chat: Review", "a tool's logged marker leaves out what the result adds after the card's name (19)")


def tools(tmp, A, day, fake):
    import fnmatch
    import stat
    import subprocess
    import threading
    import urllib.error
    import urllib.request
    hub = Hub()
    de = api(tmp / "tl1", hub=hub)
    de.post("settings", {"auto_cards": False})
    ag = de.agentic
    de.post("ag/enter", {})
    call = lambda name, **inp: ag.tool(name, inp)
    opened = lambda: [d for e, d in hub.events if e == "de.agentic" and d.get("do") == "open"]
    # Cards.
    ex = {"type": "exercises", "title": "den, einen", "level": "A1", "intro": "Fill the gaps.", "items": [
        {"type": "gap", "prompt": "Ich trinke ___ Kaffee.", "answers": ["einen"]}, {"type": "gap", "prompt": "Siehst du ___ Tisch?", "answers": ["den"]},
        {"type": "gap", "prompt": "Wir haben ___ Garten.", "answers": ["keinen"]}]}
    r = call("give_card", card=ex)
    sid = "ag-" + day.d.strftime("%Y%m%d")
    check(not r["isError"] and r["text"] == f"Card 1 ({sid}#1) on the canvas: den, einen", f"give_card: placed ({r['text']})")
    check(opened()[-1]["href"] == f"#/de/tandem/cards/{day.d.isoformat()}/1", "…and opened on today's canvas")
    r = call("give_card", card=ex)
    check(r["isError"] and "still open" in r["text"], "give_card while a card is open: refused, with why")
    r = call("give_card", card={"type": "nope", "title": "x", "level": "A1", "intro": "x"})
    check(r["isError"] and "unknown type" in r["text"], "give_card: check_card's message is the refusal")
    r = call("replace_card", card={**ex, "title": "den, einen, keinen"})
    check(not r["isError"] and r["text"].startswith(f"Card 1 ({sid}#1) changed") and de.playground.session(sid)["cards"][0]["rev"] == 1, "replace_card: the open one changed")
    de.playground.submit(sid, 1, {"score": 1, "summary": "3/3"})
    r = call("repeat_card", ref=f"{sid}#1")
    check(not r["isError"] and r["text"].startswith(f"Card 2 ({sid}#2) on the canvas again") and f"{sid}#1" in r["text"], f"repeat_card ({r['text']})")
    check(call("repeat_card", ref="nope")["isError"] and call("open_card", ref=f"{sid}#9")["isError"], "repeat_card and open_card refuse a bad or unknown ref")
    r = call("open_card", ref=f"{sid}#1")
    check(not r["isError"] and opened()[-1]["href"] == f"#/de/tandem/cards/{day.d.isoformat()}/1", "open_card: that day's canvas, that card")
    check(r["text"].startswith(f"Card 1 ({sid}#1) back on stage: "), f"…named by its ref, as give_card names its card: the chat's pill links to it from the log (finding 19) ({r['text']})")
    r = call("search_cards", query="keinen")
    check(f"{sid}#1" in r["text"] and f"{sid}#2" in r["text"] and r["text"].index(f"{sid}#2") < r["text"].index(f"{sid}#1"), "search_cards: matches, newest first")
    check(call("search_cards", query="zzz")["text"] == "No card matches." and call("search_cards", type="lesson")["text"] == "No card matches.", "…by words and by type")
    r = call("get_card", ref=f"{sid}#1")
    check("keinen" in r["text"] and "3/3" in r["text"] and not r["isError"], "get_card: the card and how they did")
    # Pages: each a card of today, numbered with the teacher's cards (cards 1 and 2 are above).
    r = call("open_page", href=f"#/de/unit/{UID}/grammar")
    check(not r["isError"] and r["text"].startswith(f"Card 3 ({sid}#3) opened beside the chat: ") and "Grammar" in r["text"], f"open_page: a card of today, named as give_card names one ({r['text']})")
    ev = opened()[-1]
    check(ev["href"] == f"#/de/unit/{UID}/grammar" and ag.data()["screen"]["href"] == ev["href"] and ev["card"] == {"day": day.d.isoformat(), "n": 3, "scope": f"unit:{UID}/grammar", "page": True}
          and ag.data()["screen"]["card"] == ev["card"], "…published for the page (do: open) with the card it is, and remembered as the screen")
    for bad, why in ((f"#/de/unit/{UID}/nope", "has no step"), ("#/de/unit/zz-99", "no unit"), ("#/de/nope", "isn't one of the pages"),
                     (f"#/de/grammar/{UID}/nope", "no grammar rule"), ("#/de/grammar/sheets/zz", "no cheat sheet")):
        r = call("open_page", href=bad)
        check(r["isError"] and why in r["text"], f"open_page refuses {bad} ({r['text'][:60]})")
    check(call("open_page", href="#/de/review")["text"].split(". They haven't")[0] == f"Card 4 ({sid}#4) opened beside the chat: Review"
          and call("open_page", href="/de/vocab")["text"].split(". They haven't")[0] == f"Card 5 ({sid}#5) opened beside the chat: Vocabulary",
          "open_page: the fixed pages, a href without its #")
    # The section gate.
    r = call("mark_done", unit=UID, sections=["grammar"])
    check(r["isError"] and "Not marked" in r["text"] and "isn't ready" in r["text"], f"mark_done on an open section: refused with score and bar ({r['text'][:70]})")
    # The plan.
    r = call("add_reminder", text="Re-test den/einen", in_days=3, target={"unit": UID, "section": "grammar"})
    rid = r["text"].split("(")[-1].rstrip(")")
    check(not r["isError"] and r["text"].startswith("Reminder set for") and rid.startswith("t"), f"add_reminder ({r['text']})")
    check(call("add_reminder", text="x")["isError"], "add_reminder refuses one without a day or event")
    r = call("update_reminder", id=rid, in_days=0)
    check(r["text"].startswith("Reminder moved to today") and next(x for x in ag.data()["timeline"] if x["id"] == rid)["status"] == "due", "update_reminder: moved to today, due now")
    r = call("update_reminder", id=rid, text="Re-test den/einen/keinen", status="done")
    check(not r["isError"] and next(x for x in ag.data()["timeline"] if x["id"] == rid)["status"] == "done", "update_reminder: edited and closed")
    check(call("update_reminder", id=rid)["isError"], "update_reminder with nothing to change: refused")
    check(rid in call("list_reminders", status="all")["text"] and call("list_reminders")["text"] == "No reminders (open).", "list_reminders: the whole timeline, or the open ones")
    r = call("add_task", text="A short card on sein")
    tid = r["text"].split("(")[-1].rstrip(")")
    check(r["text"].startswith("Task added") and call("update_task", id=tid, status="done")["text"].startswith("Task done"), "add_task, update_task")
    check(call("write_notes", text="Working on articles.")["text"].startswith("Notes saved") and ag.data()["scratch"] == "Working on articles.", "write_notes: the scratchpad")
    # Remember: the Learner Mind, as a mind block did.
    inbox = de.mind.dir / "inbox.jsonl"
    rows = lambda: [json.loads(x) for x in inbox.read_text(encoding="utf-8").splitlines()] if inbox.exists() else []
    n0 = len(rows())
    r = call("remember", type="works", text="Short cards with five gaps keep them going.")
    check(not r["isError"] and r["text"].startswith("Noted"), f"remember: noted for the maintainer ({r['text'][:50]})")
    got = rows()
    check(len(got) == n0 + 1 and "Short cards with five gaps" in json.dumps(got[-1]) and "chat:ag:t" in json.dumps(got[-1]),
          "…it reached the Learner Mind's inbox, credited to this conversation")
    check(call("remember", type="life", text="Has a dog.")["isError"], "remember refuses personal facts")
    check(call("remember", type="works", text="")["isError"], "…and an empty note")
    check(call("fly")["isError"] and call("open_page", href=1)["isError"], "an unknown tool or a bad input: an error result, never an exception")

    # Wiring: the config file, the tools allowed for Tandem only, the Read rules.
    A.configure_tools("http://127.0.0.1:1", "s" * 40)
    try:
        coach = ag.coach()
        args = coach.tutor.CLI_ARGS
        cfg = args[args.index("--mcp-config") + 1]
        mode = stat.S_IMODE(os.stat(cfg).st_mode)
        c = json.loads(Path(cfg).read_text())["mcpServers"]["tandem"]
        check(mode == 0o600 and c["env"]["TANDEM_PROFILE"] == "t" and c["args"][0].endswith("tandem_tools.py"), f"the --mcp-config file: private ({oct(mode)}), the profile, the shim")
        check(c["env"]["TANDEM_EPOCH"] == (ag.epoch() or ""), "…and the conversation's reset id as the process starts")
        rules = coach.tutor.read_rules()
        check(all(f"mcp__tandem__{n}" in rules for n in A.TOOL_NAMES), "the teacher's tools are allowed by name")
        check(not any(r.startswith("mcp__") for r in de.tutor.read_rules() + de.playground.teacher("x").tutor.read_rules())
              if hasattr(de.playground, "teacher") else not any(r.startswith("mcp__") for r in de.tutor.read_rules()), "…for Tandem only (not the tutor, not the Playground teacher)")
        reads = [r[len("Read(/"):-1] for r in rules if r.startswith("Read(")]
        check(not any(fnmatch.fnmatch(cfg, g) or fnmatch.fnmatch(os.path.realpath(cfg), g) for g in reads), "the config file is outside every Read rule")
        check("s" * 40 not in json.dumps(hub.events) and "s" * 40 not in json.dumps(ag.state()), "the secret is in no event and no page payload")
    finally:
        A.configure_tools(None, None)

    # The endpoint (server.py) and the shim over real stdio.
    sys.path.insert(0, str(HERE.parent.parent / "app"))
    import server as S
    from http.server import ThreadingHTTPServer
    app = S.App(str(tmp / "ws"))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), S.make_handler(app))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{httpd.server_address[1]}"
    pid = app.deutsch.listing()["default"]

    def post(body, secret=None, profile_header=None):
        h = {"Content-Type": "application/json"}
        if secret is not None:
            h["X-Tandem-Secret"] = secret
        if profile_header:
            h["X-Profile"] = profile_header
        req = urllib.request.Request(url + "/api/de/ag/tool", data=json.dumps(body).encode(), headers=h, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")
    try:
        check(post({"profile": pid, "list": True})[0] == 403 and post({"profile": pid, "list": True}, "wrong")[0] == 403
              and post({"name": "write_notes", "input": {"text": "x"}}, profile_header=pid)[0] == 403, "the endpoint: 403 without the secret (a page has none)")
        st, out = post({"profile": pid, "list": True}, app.tandem_secret)
        check(st == 200 and [t["name"] for t in out["tools"]] == A.TOOL_NAMES, "…with it: the tools")
        st, out = post({"profile": pid, "name": "write_notes", "input": {"text": "From the endpoint."}}, app.tandem_secret)
        check(st == 200 and out == {"text": "Notes saved", "isError": False} and app.deutsch.api(pid).agentic.data()["scratch"] == "From the endpoint.",
              "…a call applied for the profile it names")
        check(post({"name": "write_notes", "input": {}}, app.tandem_secret)[0] == 400, "…a call without its profile: refused")
        st, out = post({"profile": pid, "name": "write_notes", "input": {"text": "From before a reset."}, "epoch": "0123abcd"}, app.tandem_secret)
        check(st == 200 and out["isError"] and "reset" in out["text"] and app.deutsch.api(pid).agentic.data()["scratch"] == "From the endpoint.",
              "…a call from a process started before the last reset: refused, nothing changed")
        env = {**os.environ, "TANDEM_URL": url, "TANDEM_PROFILE": pid, "TANDEM_SECRET": app.tandem_secret}
        shim = subprocess.Popen([sys.executable, str(HERE.parent / "app" / "tandem_tools.py")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env)
        def rpc(msg):
            shim.stdin.write(json.dumps(msg) + "\n")
            shim.stdin.flush()
            return json.loads(shim.stdout.readline()) if "id" in msg else None
        init = rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "x"}}})
        rpc({"jsonrpc": "2.0", "method": "notifications/initialized"})
        lst = rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        res = rpc({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "list_reminders", "arguments": {}}})
        bad = rpc({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "mark_done", "arguments": {"unit": UID, "sections": ["check"]}}})
        unk = rpc({"jsonrpc": "2.0", "id": 5, "method": "resources/list"})
        shim.stdin.close()
        shim.wait(5)
        check(init["result"]["protocolVersion"] == "2025-06-18" and init["result"]["capabilities"] == {"tools": {}}, "the shim: initialize (the client's protocol version)")
        check(len(lst["result"]["tools"]) == len(A.TOOLS) and all("inputSchema" in t for t in lst["result"]["tools"]), "…tools/list from the app")
        check(res["result"]["content"][0]["text"] == "No reminders (open)." and res["result"]["isError"] is False, "…tools/call: the app's line")
        check(bad["result"]["isError"] is True and "Not marked" in bad["result"]["content"][0]["text"], "…a refusal is an error result")
        check(unk["error"]["code"] == -32601, "…anything else: method not found")
        env["TANDEM_SECRET"] = "wrong"
        shim = subprocess.run([sys.executable, str(HERE.parent / "app" / "tandem_tools.py")], input=json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "write_notes", "arguments": {"text": "y"}}}) + "\n",
            capture_output=True, text=True, env=env, timeout=10)
        out = json.loads(shim.stdout)
        check(out["result"]["isError"] is True and "Forbidden" in out["result"]["content"][0]["text"], "…with the wrong secret: refused (an error result)")
        shim = subprocess.run([sys.executable, str(HERE.parent / "app" / "tandem_tools.py")], input=json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n", capture_output=True, text=True, env=env, timeout=10)
        out = json.loads(shim.stdout)
        check((out.get("error") or {}).get("code") == -32603 and "result" not in out and "tools/list failed" in shim.stderr,
              "…tools/list refused: an error (-32603), never an empty list of tools")
        # A proxy in the environment never sees the app's calls (the secret, the inputs): the shim talks to it directly.
        import socket
        proxy, got = socket.socket(), []
        proxy.bind(("127.0.0.1", 0))
        proxy.listen(5)

        def accept():
            while True:
                try:
                    c, _ = proxy.accept()
                except OSError:
                    return
                got.append(c.recv(4096))
                c.close()
        threading.Thread(target=accept, daemon=True).start()
        purl = f"http://127.0.0.1:{proxy.getsockname()[1]}"
        penv = {**{k: v for k, v in env.items() if k.lower() != "no_proxy"}, "TANDEM_SECRET": app.tandem_secret,
                "HTTP_PROXY": purl, "http_proxy": purl, "ALL_PROXY": purl}
        try:
            shim = subprocess.run([sys.executable, str(HERE.parent / "app" / "tandem_tools.py")], input="".join(json.dumps(m) + "\n" for m in (
                {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "list_reminders", "arguments": {}}})),
                capture_output=True, text=True, env=penv, timeout=20)
        finally:
            proxy.close()
        outs = [json.loads(x) for x in shim.stdout.splitlines()]
        check(len(outs) == 2 and len((outs[0].get("result") or {}).get("tools") or []) == len(A.TOOLS)
              and ((outs[1].get("result") or {}).get("content") or [{}])[0].get("text") == "No reminders (open)." and not got,
              f"…with HTTP_PROXY set: the app answers, the proxy gets nothing ({len(got)} connections)")
    finally:
        httpd.shutdown()


# ----------------------------------------------------------------------------- the learner's view, and Reset

def memory_and_reset(tmp, A, day, fake, real_spawn):
    import fnmatch
    import threading
    de = api(tmp / "mr1" / "progress")  # (a profile's folder inside a base, as Profiles lays them out)
    de.post("settings", {"auto_cards": False})
    ag = de.agentic
    # A turn is use: a window still in Tandem when its store was moved away never calls ag/enter again.
    check(de.get("ag/memory", {})[1]["used"] is False, "ag/memory: not used before anything happened")
    ag.seen_turn()
    check(de.get("ag/memory", {})[1]["used"] is True, "a message to the teacher counts as using Tandem (without ag/enter)")
    fake.answer = plan("Planner's task")
    de.post("ag/enter", {})
    # The Memories page's view.
    ag.tool("write_notes", {"text": "Working on sein."})
    r_due = remind(de, text="Re-test sein", on=day.d.isoformat(), target={"unit": UID, "section": "grammar"})["applied"][0]["id"]
    r_wait = remind(de, text="Bring back greetings", in_days=4)["applied"][0]["id"]
    r_ev = remind(de, text="Ask about the talk", when={"activity": "speak"})["applied"][0]["id"]
    r_unit = remind(de, text="Celebrate", when={"unit_done": UID})["applied"][0]["id"]
    t_mine = ag.tool("add_task", {"text": "A short card on sein", "why": "they hesitated"})["text"].split("(")[-1].rstrip(")")
    v = de.get("ag/memory", {})[1]
    check(v["used"] and v["notes"] == "Working on sein." and [t["text"] for t in v["tasks"]] == ["Planner's task", "A short card on sein"]
          and v["tasks"][1]["by"] == "teacher", "GET ag/memory: notes, today's tasks in order, whose")
    check([x["id"] for x in v["reminders"]["due"]] == [r_due] and v["reminders"]["due"][0]["when"].startswith("due ")
          and v["reminders"]["due"][0]["target"].startswith("Unit 1 (A1): ") and v["reminders"]["due"][0]["target"].endswith(", grammar"),
          "…due reminders first, with when and a target in words")
    w = {x["id"]: x["when"] for x in v["reminders"]["waiting"]}
    check(list(w)[0] == r_wait and w[r_wait].startswith("on ") and w[r_ev] == "after your next speaking session" and w[r_unit] == "when unit 1 (A1) is done",
          f"…then waiting ones, soonest first, their triggers in plain words ({list(w.values())})")
    # Removing: dropped with a note; the teacher hears it in since_last_time; closed ones are listed quietly.
    ag.seen_turn()
    v = de.post("ag/memory/remove", {"kind": "reminder", "id": r_wait})[1]
    x = next(x for x in ag.data()["timeline"] if x["id"] == r_wait)
    check(x["status"] == "dropped" and x.get("removed_by") == "learner" and any("removed by the learner" in n["text"] for n in x["notes"]),
          "ag/memory/remove: a reminder dropped, with a note")
    check(r_wait not in [y["id"] for y in v["reminders"]["waiting"]] and v["reminders"]["closed"][0]["removed"], "…the view lists it as closed, removed")
    de.post("ag/memory/remove", {"kind": "task", "id": t_mine})
    sec = ag.sections()
    check("removed_by_the_learner" in sec.get("since_last_time", {}) and "Bring back greetings" in json.dumps(sec["since_last_time"])
          and "A short card on sein" in json.dumps(sec["since_last_time"])
          and not any("A short card on sein" in x and not x.startswith("Removed by the learner") for x in sec.get("tasks", [])),
          "…the teacher sees what the learner removed (since_last_time), and the task is gone from its list")
    check(any(x.startswith("Removed by the learner lately (don't bring back as it was): ") and "A short card on sein" in x
              and "Bring back greetings" in x for x in sec.get("tasks", [])),
          "…and the tasks keep saying what the learner removed lately, after since_last_time told it once (49)")
    r = ag.apply_plan([{"op": "task", "id": t_mine, "status": "open"}, {"op": "task", "text": "a short card on SEIN."},
                       {"op": "remind", "text": "Bring back greetings!", "in_days": 3}])
    check(not r["applied"] and len(r["refused"]) == 3 and "removed by the learner on their Memories page" in r["refused"][0]["why"]
          and all("they don't want it back" in x["why"] for x in r["refused"][1:])
          and next(t for t in ag.data()["tasks"] if t["id"] == t_mine)["status"] == "dropped",
          f"…the teacher can't reopen a task the learner removed, nor add it or a removed reminder again under the same words (tandem-prompt-tools:3) ({r['refused']})")
    check(bool(raises(lambda: de.post("ag/memory/remove", {"kind": "task", "id": t_mine}), ValueError, "closed already"))
          and bool(raises(lambda: de.post("ag/memory/remove", {"kind": "note", "id": "x"}), ValueError)), "…refuses a closed item and another kind")
    # (review2 F4) Nor by rewriting another task or reminder into its words.
    t_other = ag.tool("add_task", {"text": "Ten minutes of Review"})["text"].split("(")[-1].rstrip(")")
    r1, r2 = ag.tool("update_task", {"id": t_other, "text": "A short card on sein"}), ag.tool("update_reminder", {"id": r_ev, "text": "Bring back greetings."})
    check(r1["isError"] and r2["isError"] and "they don't want it back" in r1["text"] + r2["text"]
          and next(t for t in ag.data()["tasks"] if t["id"] == t_other)["text"] == "Ten minutes of Review" and item(de, r_ev)["text"] == "Ask about the talk",
          f"…nor rewrite another task or reminder into a removed one's words (update_task, update_reminder) ({r1['text']}; {r2['text']})")
    # (review2 F3) When the learner asks for it back themselves, the teacher can: asked: true undoes their removal.
    r1 = ag.tool("update_task", {"id": t_mine, "status": "open", "asked": True})
    r2 = ag.tool("add_reminder", {"text": "Bring back greetings!", "in_days": 3, "asked": True})
    t = next(t for t in ag.data()["tasks"] if t["id"] == t_mine)
    check(not r1["isError"] and not r2["isError"] and t["status"] == "open" and "removed_by" not in t and "removed_by" not in item(de, r_wait)
          and not ag._was_removed(ag.data(), "Bring back greetings") and not ag._was_removed(ag.data(), "A short card on sein"),
          f"…but asked: true (they asked for it back) reopens the task and adds the reminder again, their removal undone ({r1['text']}; {r2['text']})")
    de.post("ag/memory/remove", {"kind": "reminder", "id": r_ev})
    r1 = ag.tool("update_reminder", {"id": r_ev, "in_days": 2})
    r2 = ag.tool("update_reminder", {"id": r_ev, "in_days": 2, "asked": True})
    check(r1["isError"] and "removed by the learner" in r1["text"] and not r2["isError"] and item(de, r_ev)["status"] == "waiting"
          and "removed_by" not in item(de, r_ev), f"…and moving a reminder they removed brings it back only with asked: true ({r1['text']}; {r2['text']})")
    check(all("asked" in next(x for x in A.TOOLS if x["name"] == n)["inputSchema"]["properties"]
              for n in ("add_task", "update_task", "add_reminder", "update_reminder")), "…a flag of the four plan tools that add or bring back")
    for name, text in (("AG_PROMPT", A.AG_PROMPT), ("PLAN_SYSTEM", A.PLAN_SYSTEM)):
        check("never the learner or" not in text and "private plan" not in text and "Memories page" in text, f"{name}: the plan is no secret from the learner")

    # Reset, the conversation only: the chat goes, the plan stays.
    trash = tmp / "mr1" / "profiles" / ".trash"
    ag.append_turn("user", "hi")
    ag.append_turn("assistant", "Hallo!")
    ag._mutate(lambda d: d.update(screen={"href": "#/de/review", "at": time.time()}))
    ex = {"type": "exercises", "title": "sein", "level": "A1", "intro": "Fill the gaps.", "items": [
        {"type": "gap", "prompt": "Ich ___ Anna.", "answers": ["bin"]}, {"type": "gap", "prompt": "Du ___ Tom.", "answers": ["bist"]},
        {"type": "gap", "prompt": "Er ___ hier.", "answers": ["ist"]}]}
    sid = ag.add_card(dict(ex))["sid"]  # (left open: a reset while a card is open)
    r = ag.reset(False, trash)
    d = ag.data()
    check(not ag.chat_path.exists() and ag.chat_turns() == [] and r["moved"] == ["agentic/chat.jsonl"], "reset, conversation: chat.jsonl moved away")
    check(d["scratch"] == "Working on sein." and d["timeline"] and d["tasks"] and d["used"] and set(d["seen"]) <= {"day", "prev_day"} and d.get("screen") is None,
          "…the plan, notes and tasks stay; what it had seen (but the days) and the last screen are forgotten")
    check(de.playground.session(sid)["cards"] and (Path(r["trash"]) / "agentic" / "chat.jsonl").exists(), "…the cards stay; the chat is in the trash")
    check("recent_chat" not in ag.sections(session=False) and "since_last_time" not in ag.sections(), "…a new conversation gets no recent_chat, nothing stale")
    reads = [x[len("Read(/"):-1] for x in de.tutor.read_rules() + ag.coach().tutor.read_rules() if x.startswith("Read(")] + [str(de.prog) + "/**"]
    check(not any(fnmatch.fnmatch(str(Path(r["trash"]) / "agentic" / "chat.jsonl"), g) for g in reads), "the trash is outside every Read rule (the tutor's, the teacher's)")

    # The teacher's cards can be saved to Saved (Practice), open or done, and stay there after a full reset.
    pg = de.playground
    r1 = de.post("pg/drills/save", {"sid": sid, "n": 1})[1]
    r2 = de.post("pg/drills/save", {"sid": sid, "n": 1})[1]
    drills = de.get("pg/drills", {})[1]["drills"]
    check(r2.get("existing") and r2["drill"]["id"] == r1["drill"]["id"] and len([x for x in drills if (x.get("from") or {}).get("sid") == sid and x["from"].get("n") == 1]) == 1,
          "a Tandem card saved to Saved, once (saving it again doesn't duplicate)")
    check(pg.session(sid)["cards"][0].get("drill") == r1["drill"]["id"], "…the card itself says it's saved (its bookmark filled when reopened)")
    check(r1["drill"]["category"] == "grammar" and r1["drill"]["level"] == "A1" and r1["drill"]["attempts"] == [], "…filed by category and level; an open card has no first attempt")
    pg.submit(sid, 1, {"score": 1, "summary": "3/3"})
    pic = {"type": "picture", "title": "Am Bahnhof", "level": "A1", "intro": "Describe it.", "tasks": ["What do you see?"],
           "image": {"query": "station", "want": "a station", "file": f"{sid}/9-0.jpg"}}
    (pg.dir / "img" / sid).mkdir(parents=True, exist_ok=True)
    (pg.dir / "img" / sid / "9-0.jpg").write_bytes(b"jpg")
    s0 = pg.session(sid)
    s0["cards"].append({"n": 2, "spec": pic, "state": "done", "result": {"score": 0.5}, "done_at": time.time()})
    pg._save(s0)
    r3 = de.post("pg/drills/save", {"sid": sid, "n": 2})[1]["drill"]
    check(r3["attempts"][0]["score"] == 0.5 and r3["spec"]["image"]["file"].startswith("drills/img/"), "a done picture card: its result is the first attempt, its photo copied")
    de.post("pg/drills/delete", {"id": r3["id"]})
    check(not pg.session(sid)["cards"][1].get("drill") and r3["id"] not in [x["id"] for x in de.get("pg/drills", {})[1]["drills"]],
          "removed from Saved: the card isn't marked saved any more")
    r3 = de.post("pg/drills/save", {"sid": sid, "n": 2})[1]["drill"]

    # Reset with memory, while a planner is still on today's plan: its result must not come back.
    day.go(1)
    A.Agentic._spawn = real_spawn
    try:
        fake.gate = threading.Event()
        fake.answer = plan("Yesterday's ghost")
        de.get("ag/state", {})  # (the planner starts, and waits in "Claude")
        check(ag._plan_thread and ag._plan_thread.is_alive() and ag.data()["planning"], "(a planner is running)")
        old = ag._plan_thread
        k = len(de.hub.events)
        r = ag.reset(True, trash)
        check(ag._plan_thread is None and ag.data()["planning"] is None, "(C9) the reset lets go of the planner that was running")
        fake.answer = plan("The new day's plan")
        held = []
        A.Agentic._spawn = lambda self, fn, *args: held.append((fn, args))
        st = de.post("ag/enter", {})[1]  # (the first message after the reset: a new plan starts at once, and the page waits for it)
        check(st["plan_wait"] is True and len(held) == 1, "(C9) ag/enter right after a reset with memory starts the new plan: plan_wait, while the old run still waits")
        fake.gate.set()
        old.join(10)
        check(not [e for e, d in de.hub.events[k:] if e == "de.agentic" and "planned" in d],
              "(C9) …the old run, ending, tells no window anything (a page holding its first message waits for the new plan)")
        held[0][0](*held[0][1])
        check([t["text"] for t in ag.data()["tasks"]] == ["The new day's plan"] and any(e == "de.agentic" and d.get("planned") for e, d in de.hub.events[k:]),
              "(C9) …the new plan lands and is told")
        ag._mutate(lambda d: d.update(tasks=[], planned=None, plan_note=None))
    finally:
        fake.gate = None
        A.Agentic._spawn = lambda self, fn, *args: fn(*args)
    d = ag.data()
    check(d["tasks"] == [] and d["timeline"] == [] and d["scratch"] == "" and d["confirmed"] == {} and d["planned"] is None,
          "reset with memory: plan, reminders, notes, sections done all gone; a planner that ends afterwards changes nothing")
    check(d["used"] and d["container"] is None and not ag.index_path.exists(), "…`used` stays; no container, no cards.md")
    check(not de.playground._path(sid).exists() and (Path(r["trash"]) / "playground" / f"{sid}.json").exists()
          and (Path(r["trash"]) / "agentic" / "plan.json").exists(), "…the cards (an open one too) and the plan are in the trash, not deleted")
    check(de.get("ag/cards", {})[1]["days"] == [] and de.get("ag/memory", {})[1]["tasks"] == [], "…the cards page and the memory view are empty")
    kept = {x["id"]: x for x in de.get("pg/drills", {})[1]["drills"]}
    check(r1["drill"]["id"] in kept and r3["id"] in kept and (pg.dir / kept[r3["id"]]["spec"]["image"]["file"]).exists(),
          "…saved drills stay: they're the learner's, with their own copies of the pictures")
    day.go(-1)

    # Through the server: the conversation's assistant thread is dropped, the trash is the profiles' own.
    import server as S
    from http.server import ThreadingHTTPServer
    (tmp / "ws-reset").mkdir(exist_ok=True)  # (main() makes the workspace)
    app = S.App(str(tmp / "ws-reset"))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), S.make_handler(app))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    import http.client

    def ask(method, path, body=None, headers=None):  # (no redirect followed: the launch link's answer is checked as it is)
        c = http.client.HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
        c.request(method, path, body=None if body is None else json.dumps(body), headers={"Content-Type": "application/json", **(headers or {})})
        r = c.getresponse()
        out = (r.status, r.getheader("Set-Cookie") or "", r.getheader("Location"), r.read())
        c.close()
        return out
    try:
        pid = app.deutsch.listing()["default"]
        agx = app.deutsch.api(pid).agentic
        agx.append_turn("user", "hi")
        thread = agx.thread()
        app.assistant.threads[thread] = {"session_id": "00000000-0000-0000-0000-000000000000"}
        # Tandem's routes are the app's own windows': the key is in no page, only in the launch link's cookie.
        key, own = app.api_token, {"X-Profile": pid}
        st, _, _, page = ask("GET", "/")
        check(st == 200 and key.encode() not in page, "GET /: the page doesn't show the key")
        check(ask("GET", "/api/de/ag/chat", headers=own)[0] == 403 and ask("POST", "/api/de/ag/reset", {"memory": False}, own)[0] == 403
              and ask("POST", "/api/assistant/send", {"thread": thread, "text": "x"}, own)[0] == 403
              and ask("GET", "/api/de/progress/export", headers=own)[0] == 403,
              "without it: Tandem's routes and its thread are refused, and Export my progress (its zip holds agentic/)")
        app.assistant._enter(thread)  # (Tandem's the current thread: a reset naming none would be its)
        check(ask("POST", "/api/assistant/reset", {}, own)[0] == 403 and app.assistant.session_id == "00000000-0000-0000-0000-000000000000",
              "…a reset that names no thread, while Tandem's is the current one, too: the conversation stays")
        app.assistant._enter("main")
        st, cookie, where, _ = ask("GET", "/?launch=wrong")
        check(st == 200 and not cookie, "a wrong launch key: the page, no cookie")
        st, cookie, where, _ = ask("GET", f"/?launch={key}")
        check(st == 303 and where == "/" and cookie.startswith(f"{app.cookie_name}={key};") and "HttpOnly" in cookie and "SameSite=Strict" in cookie,
              "the launch link: an HttpOnly, SameSite=Strict cookie, and the address without the key")
        own["Cookie"] = f"{app.cookie_name}={key}"
        check(ask("GET", "/api/de/ag/chat", headers=own)[0] == 200 and ask("GET", "/api/de/progress/export", headers=own)[0] == 200,
              "…with it, Tandem's routes answer, and the export")
        check(oct(os.stat(Path(app.workspace) / S.KEY_FILE).st_mode & 0o777) == "0o600" and S.page_key(app.workspace) == key,
              "the key is private (0600) and kept: a server started again takes it, so an open window keeps working")
        check(ask("GET", "/api/de/state", headers={"X-Profile": pid})[0] == 200, "the course's own routes answer without it, as before")
        events, real_publish = [], app.hub.publish

        def publish(event, data):  # (and whether the thread was dropped by then)
            events.append((event, data, thread in app.assistant.threads))
            real_publish(event, data)
        app.hub.publish = publish
        e0 = agx.epoch()
        st, _, _, raw = ask("POST", "/api/de/ag/reset", {"memory": False}, own)
        out = json.loads(raw)
        check(thread not in app.assistant.threads and not agx.chat_turns(), "POST ag/reset: the conversation's assistant thread is dropped, its log gone")
        check(Path(out["trash"]).parent == app.deutsch.base / "profiles" / ".trash", "…into the profiles' trash")
        check(("assistant.reset", {"thread": thread, "model": None}, False) in events and agx.epoch() and agx.epoch() != e0,
              "…every window is told (assistant.reset, once the thread is gone), and the store has a new epoch")
        # A plan that can't be read: the conversation alone isn't reset (the thread and its log stay); with memory it is.
        agx.append_turn("user", "hi")
        app.assistant.threads[thread] = {"session_id": "00000000-0000-0000-0000-000000000000"}
        agx.path.write_text("{not json", encoding="utf-8")
        k = len(events)
        st, _, _, _ = ask("POST", "/api/de/ag/reset", {"memory": False}, own)
        check(st == 409 and agx.chat_path.exists() and thread in app.assistant.threads and not any(e == "assistant.reset" for e, _, _ in events[k:]),
              "POST ag/reset with a plan that can't be read: 409, the conversation left as it was")
        st, _, _, raw = ask("POST", "/api/de/ag/reset", {"memory": True}, own)
        out = json.loads(raw)
        check(st == 200 and (Path(out["trash"]) / "agentic" / "plan.json").read_text() == "{not json" and json.loads(agx.path.read_text()).get("epoch")
              and thread not in app.assistant.threads, "…with memory: 200, the plan in the trash as it was, a new empty one")
    finally:
        httpd.shutdown()


# ----------------------------------------------------------------------------- what outlives a reset

class DeadProc(FakeProc):
    """A process that has ended (nothing to signal: _kill leaves it)."""

    def poll(self):
        return 0


def after_reset(tmp, A, day):
    """What was running when Tandem was reset (by another window or the other server) never reaches the new
    conversation: a reply in flight, a session a window still holds, an old card's photo search."""
    import threading
    import assistant as AS
    from profiles import Profiles
    import tutor_base
    hub = Hub()
    profiles = Profiles(ROOT, hub, tutor_module=tutor_base)
    de = profiles.api(None)
    ag = de.agentic
    de.post("settings", {"auto_cards": False})
    de.post("ag/enter", {})
    trash = tmp / "sr-trash"
    thread = ag.thread()
    a = AS.Assistant(hub, None, str(tmp / "sr-threads.json"), profiles={"de": profiles, "pg": profiles, "ag": profiles})
    a._enter(thread)
    a.proc = FakeProc()
    a.prompt = a.learn.system_prompt()
    a.seen_init = True
    old = "0b5c7a1e-1111-2222-3333-444455556666"
    try:
        # A reply in flight when the other server reset: neither it nor what it did is logged in the new conversation.
        a.send("Hallo!", {"context": {}, "label": "Teacher"}, thread=thread)
        ag.reset(False, trash)
        a._handle({"type": "assistant", "message": {"id": "r1", "content": [{"type": "text", "text": "OLD-REPLY"}]}})
        a.proc = DeadProc()
        a._handle({"type": "result", "result": "OLD-REPLY", "is_error": False})
        check(ag.chat_turns() == [], "a reply from a process started before a reset isn't logged in the new conversation")
        # A session a window still holds from before the reset is never taken up; one from after it is.
        a.proc, a.busy, a.session_id = None, False, None
        check(a._reset_elsewhere() and a.epoch == ag.epoch(), "(the reset is seen)")
        a._adopt(old, None, False)
        check(a.session_id is None, "a window's session from before the reset (its epoch) isn't resumed")
        a._adopt(old, ag.epoch(), False)
        check(a.session_id == old, "…one started after it is")
        # A store that can't be read isn't a reset: the session stays.
        good = ag.path.read_bytes()
        ag.path.write_text("{not json", encoding="utf-8")
        check(not a._reset_elsewhere() and a.session_id == old, "an epoch that can't be read forgets nothing")
        ag.path.write_bytes(good)
        ag._cache = (None, None)
        # Stop pressed once the reply's result is in (its hooks running): nothing to stop, no second done.
        a.proc = FakeProc()
        a.send("Noch eins", {"context": {}, "label": "Teacher"}, thread=thread)
        coach, k = a.learn, len(hub.events)
        coach.on_turn = lambda *x, _real=coach.on_turn: (a.stop(), _real(*x))
        a.proc = DeadProc()
        try:
            a._handle({"type": "result", "result": "Ja.", "is_error": False})
        finally:
            del coach.on_turn
        done = [d for e, d in hub.events[k:] if e == "assistant.done"]
        check(len(done) == 1 and not done[0].get("stopped") and not a.busy, "Stop after a reply's result: its one done, not a stopped one")
    finally:
        if a.idle:
            a.idle.cancel()
        a.proc = None
        a.busy = False

    # A note kept current (a running count) comes back when newer notes pushed it out.
    x = {"notes": [], "noted": []}
    A.Agentic._note(x, "3 answers", "point:d", update=True)
    for i in range(A.NOTES_MAX):
        A.Agentic._note(x, f"note {i}", f"k{i}")
    check(A.Agentic._note(x, "4 answers", "point:d", update=True) and x["notes"][-1]["text"] == "4 answers",
          "a day's running count pushed out of the kept notes is added again")

    # An old card's photo search that outlives a reset (with memory) touches nothing of the new card with its number.
    pg = de.playground
    gates, calls, ended = {}, [], []

    def picture(sid, want, stem, card=None):
        i = len(calls)
        calls.append(stem)
        gates.setdefault(i, threading.Event()).wait(10)
        f = pg.dir / "img" / sid / f"{stem}.jpg"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("Old" if i == 0 else "New")
        return {"file": f"{sid}/{f.name}", "credit": "c", "license": "l", "source": "s", "description": "d"}
    real_find = pg._find_pictures

    def find(sid, n):
        try:
            real_find(sid, n)
        finally:
            ended.append(n)

    def wait(cond):
        until = time.monotonic() + 10
        while not cond() and time.monotonic() < until:
            time.sleep(0.02)
        return cond()
    pg.picture, pg._find_pictures = picture, find
    try:
        pic = {"type": "picture", "title": "Am Bahnhof", "level": "A1", "intro": "Describe it.", "tasks": ["What do you see?"],
               "image": {"query": "station", "want": "a station"}}
        sid = ag.add_card(dict(pic))["sid"]
        ag.reset(True, trash)
        new = ag.add_card(dict(pic))["card"]
        check(new["n"] == 1 and wait(lambda: len(calls) == 2), "(a new card 1 while the old card 1's search still runs)")
        gates.setdefault(0, threading.Event()).set()
        check(wait(lambda: len(ended) == 1), "(the old search ended)")
        card = pg.session(sid)["cards"][0]
        check(card["state"] == "preparing" and pg._search_alive(sid, card), "the old search's end leaves the new card's search running")
        check(de.get(f"pg/session/{sid}", {})[1]["cards"], "…so the canvas doesn't drop the new card as dead")
        gates.setdefault(1, threading.Event()).set()
        check(wait(lambda: len(ended) == 2), "(the new search ended)")
        card = pg.session(sid)["cards"][0]
        check(card["state"] == "open" and (pg.dir / "img" / card["spec"]["image"]["file"]).read_text() == "New" and calls[0] != calls[1],
              "…and its photo is its own: the old search wrote another file")
    finally:
        del pg.picture, pg._find_pictures
        for g in gates.values():
            g.set()


# ----------------------------------------------------------------------------- the time: the `now` section

# ----------------------------------------------------------------------------- the day, the planner, compaction, a lost turn

def lost_turns(tmp, A):
    """A message that never reached the teacher (fix group D, finding 1): what it moved is put back, so the catch-up goes
    with the next one; a lost session's message goes again by itself in a new session. A submission and a card's report it
    carried go back too. The watch allows Claude Code's compaction its silence (9)."""
    import assistant as AS
    from profiles import Profiles
    import tutor_base
    hub = Hub()
    profiles = Profiles(ROOT, hub, tutor_module=tutor_base)  # (DEUTSCH_PROGRESS is tmp/lt: run())
    de = profiles.api(None)
    ag = de.agentic
    coach = ag.coach()
    de.post("ag/enter", {})
    thread = ag.thread()
    spawn = Spawn()
    real = AS.subprocess.Popen
    AS.subprocess.Popen = spawn
    a = AS.Assistant(hub, None, str(tmp / "lt-threads.json"), profiles={"de": profiles, "pg": profiles, "ag": profiles})
    a.claude = "claude"
    page = {"context": {}, "label": "Tandem"}
    content = lambda: json.loads(spawn.procs[-1].stdin.getvalue().splitlines()[-1])["message"]["content"]
    gone = "0b5c7a1e-1111-2222-3333-444455556666"
    away = time.time() - 40 * 86400
    try:
        # Back after 40 days, with work done in the manual course meanwhile; Claude Code no longer has the session.
        ag._mutate(lambda d: d.update(seen={"ts": away, "day": _iso(away), "states": {}}))
        logline(de, "step", f"{UID} · write", ts=time.time() - 3 * 86400, end=True)
        a._enter(thread)
        a.session_id, a.epoch = gone, ag.epoch()
        a.send("hi", page, thread=thread)
        first = content()
        check("--resume" in spawn.cmds[-1] and "away" in first and "40 days" in first and f"({UID}): done" in first,
              "(the first message carries the catch-up: away, their work)")
        k, n = len(hub.events), len(spawn.cmds)
        a._handle({"type": "result", "is_error": True, "result": f"No conversation found with session ID: {gone}"})
        again = content()
        check(len(spawn.cmds) == n + 1 and "--resume" not in spawn.cmds[-1] and a.busy and a.session_id is None,
              "a lost session: the same message goes again at once, in a new session (1)")
        check("away" in again and "40 days" in again and f"({UID}): done" in again and "recent_chat" in again.replace(" ", "_") and again.rstrip().endswith("hi"),
              "…with the catch-up it carried (away, their work) and the conversation so far (recent_chat)")
        check(not [e for e, _ in hub.events[k:] if e in ("assistant.error", "assistant.done", "assistant.user")]
              and [t["text"] for t in ag.chat_turns()].count("hi") == 1, "…no error for the learner to retry, and the message logged once")
        a._handle({"type": "system", "subtype": "init", "session_id": "2c5c7a1e-1111-2222-3333-444455556666", "tools": ["mcp__tandem__open_page"]})
        a._handle({"type": "assistant", "message": {"id": "r1", "content": [{"type": "text", "text": "Willkommen zurück!"}]}})
        a._handle({"type": "result", "result": "Willkommen zurück!", "is_error": False})
        check(not a.busy and ag.chat_turns()[-1]["text"] == "Willkommen zurück!" and "away" not in json.dumps(ag.sections().get("since_last_time") or {}),
              "…its answer is logged, and the catch-up is told (the cursor moved)")

        # An error before any answer (an API error, the process gone): the catch-up comes back for the next message.
        five = time.time() - 5 * 86400
        ag._mutate(lambda d: d["seen"].update(ts=five, day=_iso(five)))
        a.send("noch da?", page, thread=thread)
        check("5 days" in content(), "(the message carries 5 days away)")
        a._handle({"type": "result", "is_error": True, "result": "API Error: overloaded"})
        check(ag.data()["seen"]["ts"] == five and "5 days" in str((ag.sections().get("since_last_time") or {}).get("away")) and not a.busy,
              "an error before any answer: what the teacher had seen goes back, and the next message carries the catch-up again (1)")
        a.send("hallo?", page, thread=thread)
        a._handle({"type": "assistant", "message": {"id": "e1", "model": "<synthetic>", "content": [{"type": "text", "text": "API Error: overloaded"}]}})
        a._handle({"type": "result", "is_error": True, "result": "API Error: overloaded"})
        check(ag.data()["seen"]["ts"] == five, "…Claude Code's own error text (an assistant message without a stream) isn't an answer: put back")
        a.send("hallo?", page, thread=thread)
        a._handle({"type": "stream_event", "event": {"type": "message_start", "message": {"id": "r2"}}})
        a._handle({"type": "result", "is_error": True, "result": "API Error: overloaded"})
        check(ag.data()["seen"]["ts"] > five + 60, "…once the answer had begun, the message reached the teacher: it stands")
        ag._mutate(lambda d: d["seen"].update(ts=five, day=_iso(five)))
        a.send("und jetzt?", page, thread=thread)
        a.stop()
        check(ag.data()["seen"]["ts"] == five, "…Stop before any answer: put back too")
        a.send("und jetzt?", page, thread=thread)
        p = spawn.procs[-1]
        p.returncode = 1
        a.stderr_tail = ["Error: something broke\n"]
        os.close(p.w)  # (the process ends by itself, before any answer: its reader sees the end)
        wait_for(lambda: not a.busy)
        check(ag.data()["seen"]["ts"] == five and not a.busy, "…the process exiting before any answer: put back too")

        # What a message carried goes back with it: a submission's claim isn't sent, a card's report isn't made.
        now = time.time()
        sid = ag.container(create=True)
        s = de.playground.session(sid)
        s["cards"].append({"n": 1, "spec": {"type": "exercises", "title": "Probe"}, "state": "done", "done_at": now - 5, "result": {"score": 1, "summary": "3/3"}})
        de.playground._save(s)
        ag._mutate(lambda d: d.update(handed={"review": [{"from": now - 600, "upto": now - 10, "at": now - 5, "sent": False}]}))
        a.send("[App] submitted", {"context": {"handed_in": [{"scope": "review", "from": now - 600, "upto": now - 10}], "card_reported": [f"{sid}#1"]}, "label": "T"},
               thread=thread, origin="app")
        check(ag.data()["handed"]["review"][0]["sent"] is True and de.playground.session(sid)["cards"][0].get("reported"), "(sent: the claim and the card noted)")
        a._handle({"type": "result", "is_error": True, "result": "API Error: overloaded"})
        check(ag.data()["handed"]["review"][0]["sent"] is False and not de.playground.session(sid)["cards"][0].get("reported")
              and "Probe" in json.dumps(ag.sections().get("since_last_time") or {}),
              "…and back: the submission's claim no longer sent, the card's report unmade (told with the next message)")

        # A report a lost message carried: its work goes with the next message (their_work), and this process's cursor
        # and the claim go back with what the teacher had seen (finding 56).
        import threading
        t_seen = time.time() - 300
        ag._mutate(lambda d: d["seen"].update(ts=t_seen, day=_iso(t_seen)))
        logline(de, "step", f"{UID} · write", ts=time.time() - 60, end=True)
        with ag._report_lock:  # (what earlier messages here told: from the teacher's cursor on)
            ag._claimed = ag._report_out = t_seen
        rep = ag.report(0)
        before = (ag._my_ts, ag._reported)
        a.send(rep["text"] or "[App] The learner finished", {"context": {"reported_upto": rep["upto"], "receipts": []}, "label": "T"}, thread=thread, origin="app")
        sent_at = ag._my_ts
        check(rep["text"] and ag._reported >= rep["upto"] and sent_at and sent_at > t_seen, "(a report's message: told, its cursor moved)")
        a._handle({"type": "result", "is_error": True, "result": "API Error: overloaded"})
        work = json.dumps((ag.sections().get("since_last_time") or {}).get("their_work") or [])
        check((ag._my_ts, ag._reported) == before and ag._claimed < sent_at and "Write, " in work,
              f"a report's message lost: its work is told with the next message (their_work), this process's cursor and the claim back (finding 56) ({work[:120]})")
        # Retry after a turn lost before any answer: the message is logged once (the window shows it once, finding 23).
        n0 = [t["text"] for t in ag.chat_turns()].count("nochmal bitte")
        a.send("nochmal bitte", page, thread=thread)
        a._handle({"type": "result", "is_error": True, "result": "API Error: overloaded"})
        a.send("nochmal bitte", page, thread=thread)
        a._handle({"type": "assistant", "message": {"id": "r9", "content": [{"type": "text", "text": "Gern."}]}})
        a._handle({"type": "result", "result": "Gern.", "is_error": False})
        texts = [t["text"] for t in ag.chat_turns()]
        check(texts.count("nochmal bitte") == n0 + 1 and texts[-2:] == ["nochmal bitte", "Gern."] and ag._recap().count("nochmal bitte") == 1,
              f"Retry after a turn lost before any answer: the message is in the log once, as in the window (finding 23) ({texts[-3:]})")
        # The watch ending a silent turn before any answer: what the message moved goes back too (finding 56).
        five = time.time() - 5 * 86400
        ag._mutate(lambda d: d["seen"].update(ts=five, day=_iso(five)))
        a.send("bist du da?", page, thread=thread)
        a.last_output = time.monotonic() - 5
        w = threading.Thread(target=a._watch, args=(a.proc, a.turn, 1), daemon=True)
        w.start()
        w.join(8)
        check(ag.data()["seen"]["ts"] == five and not a.busy, "…the watch ending a silent turn before any answer: put back too (finding 56)")

        # Claude Code compacting by itself: the watch allows its silence, and ends a turn only past COMPACT_LIMIT.
        a.send("lang", page, thread=thread)
        a._handle({"type": "system", "subtype": "status", "status": "compacting"})
        a.last_output = time.monotonic() - 5
        w = threading.Thread(target=a._watch, args=(a.proc, a.turn, 1), daemon=True)
        w.start()
        time.sleep(2.5)
        check(a.busy and a.compacting, "the watch lets a compaction be silent (9)")
        a._handle({"type": "system", "subtype": "status", "status": None})
        w.join(5)
        check(not a.busy and not a.compacting, "…and ends a silent turn as before once it is over")
        check(AS.COMPACT_LIMIT >= 15 * 60, "(COMPACT_LIMIT: a long silence allowed while compacting)")
    finally:
        AS.subprocess.Popen = real
        if a.idle:
            a.idle.cancel()
        a._kill()
        spawn.close()


def _iso(ts):
    return dt.datetime.fromtimestamp(ts).date().isoformat()


def compaction(tmp, A):
    """Tandem's summary instructions reach Claude Code's own compaction (2); where the chat starts after one, for a
    window that wasn't there (R9); and the teacher's way back to its sections after one in the middle of a turn (C10)."""
    import stat
    import subprocess
    import tutor_base
    de = api(tmp / "cpx1")
    ag = de.agentic
    coach = ag.coach()
    user = tmp / "cp-user-settings.json"
    user.write_text(json.dumps({"env": {"ANTHROPIC_BASE_URL": "http://gateway"}, "permissions": {"allow": ["Bash"]}}))
    old = getattr(tutor_base, "USER_SETTINGS", None)
    tutor_base.USER_SETTINGS = user
    try:
        args = list(coach.tutor.CLI_ARGS)
    finally:
        tutor_base.USER_SETTINGS = old
    path = Path(args[args.index("--settings") + 1])
    cfg = json.loads(path.read_text())
    hook = ((cfg.get("hooks") or {}).get("PreCompact") or [{}])[0]
    out = subprocess.run(["sh", "-c", hook["hooks"][0]["command"]], capture_output=True, text=True).stdout
    check(hook.get("matcher") == "auto" and out == A.COMPACT_TEXT and A.COMPACT == "/compact " + A.COMPACT_TEXT,
          "Claude Code's own compaction gets Tandem's instructions: a PreCompact hook for \"auto\" prints them (2)")
    check(cfg.get("env") == {"ANTHROPIC_BASE_URL": "http://gateway", "CLAUDE_CODE_AUTO_COMPACT_WINDOW": str(A.COMPACT_WINDOW)}
          and "permissions" not in cfg and args[:2] == ["--setting-sources", ""],
          "…beside the sign-in keys and its window only, with no setting sources of the user's")
    check(stat.S_IMODE(path.stat().st_mode) == 0o600 and str(de.prog) not in str(path) and str(path) in A._SETTINGS_FILES.values(),
          "…in a private file outside the learner's folder, removed when the app quits")
    check("get_state" in A.COMPACT_TEXT and "unchanged" in A.COMPACT_TEXT, "the summary ends saying how to get the sections back (C10)")
    # A crash skips the exit that removes them: the next start removes what a server no longer running left.
    import deutsch
    left = tmp / "cp-temp"
    left.mkdir()
    gone = subprocess.Popen(["true"])
    gone.wait()
    files = {n: left / n for n in (f"deutsch-tutor-settings-{gone.pid}.json", f"deutsch-tutor-settings-{gone.pid}.json.x1y2", f"tandem-settings-{gone.pid}-ab12.json",
                                    f"deutsch-tutor-settings-{os.getppid()}.json", f"tandem-settings-{os.getppid()}-cd34.json", "tandem-settings-ef56.json")}
    for f in files.values():
        f.write_text("{}")
    removed = deutsch.sweep_settings(left)
    srv = (HERE.parent.parent / "app" / "server.py").read_text(encoding="utf-8")
    check(path.name.startswith(f"tandem-settings-{os.getpid()}-") and {f.name for f in removed} == set(list(files)[:3])
          and all(files[n].exists() for n in list(files)[3:]) and "    sweep_settings()" in srv[srv.index("def main("):],
          f"…named with its server's pid: when the app starts, the sign-in files a server that crashed left are removed, a running one's kept ({sorted(f.name for f in removed)})")
    # When it compacts: in a window of 200,000 tokens its process alone is started with (Claude Code starts 33,000 under it).
    env, asrc = coach.tutor.ENV, (HERE.parent.parent / "app" / "assistant.py").read_text(encoding="utf-8")
    check(env.get("CLAUDE_CODE_AUTO_COMPACT_WINDOW") == str(A.COMPACT_WINDOW) == "200000" and A.COMPACT_WINDOW - A.COMPACT_ROOM == A.COMPACT_AT == 167_000
          and 100_000 <= A.COMPACT_WINDOW <= 1_000_000 and "env={**os.environ, **self.learn.tutor.ENV}" in asrc,
          f"Claude Code compacts the Coach's conversation in a window of 200,000 tokens: its process gets it, over what the app was started with ({env})")
    check(all(env.get(k) == v for k, v in de.tutor.ENV.items()) and "CLAUDE_CODE_AUTO_COMPACT_WINDOW" not in de.tutor.ENV
          and "CLAUDE_CODE_AUTO_COMPACT_WINDOW" not in tutor_base.ENV and not any(k in env for k in ("DISABLE_AUTO_COMPACT", "DISABLE_COMPACT", "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE")),
          "…beside the tutor's own environment, which the tutor and the Playground teacher keep without it; it adds no switch that turns compaction off")
    # (a settings file's env block wins over the process's environment: the learner's own window there mustn't set the Coach's)
    user.write_text(json.dumps({"env": {"ANTHROPIC_BASE_URL": "http://gateway", "CLAUDE_CODE_AUTO_COMPACT_WINDOW": "900000"}}))
    tutor_base.USER_SETTINGS = user
    try:
        args2 = list(coach.tutor.CLI_ARGS)
        plain = getattr(de.tutor, "CLI_ARGS", ())
    finally:
        tutor_base.USER_SETTINGS = old
    cfg2 = json.loads(Path(args2[args2.index("--settings") + 1]).read_text())
    check(cfg2.get("env") == {"ANTHROPIC_BASE_URL": "http://gateway", "CLAUDE_CODE_AUTO_COMPACT_WINDOW": "200000"},
          f"…and its settings file's env block says the same, over a window in the learner's own Claude Code settings ({cfg2.get('env')})")
    asst_js = (HERE.parent.parent / "static" / "js" / "assistant.js").read_text(encoding="utf-8")
    check('self._publish("assistant.compacting", {"on": self.compacting})' in asrc and 'case "assistant.compacting":' in asst_js
          and 'if (entry.summarising) return "Summarising our conversation so far…";' in asst_js and "delete cur.summarising;" in asst_js,
          "while Claude Code summarises inside a reply the chat's working line says so, until the summary is there or the reply ends")
    boundary = asrc[asrc.index('msg.get("subtype") == "compact_boundary"'):][:700]
    check("self.hashes = {}" in boundary and "self._store()" in boundary, "…and the cleared section hashes are kept at once, not only when the reply ends")

    # Where the chat starts after a compaction: by itself as a message went in (the message stays), or between turns.
    for role, text in (("user", "u1"), ("assistant", "a1"), ("user", "u2")):
        ag.append_turn(role, text)
    coach.on_compacted(ag.thread(), None)
    ag.append_turn("assistant", "a2")
    p = ag.chat_page(limit=1)
    check(p["start"] == 2 and p["start_users"] == 1 and p["total"] == 4, f"ag/chat: a compaction as a message went in starts the chat at that message ({p['start']}, {p['start_users']})")
    ag.append_turn("user", "u3")
    ag.append_turn("assistant", "a3")
    coach.on_compacted(ag.thread(), None)
    p = ag.chat_page(limit=1)
    check(p["start"] == 6 and p["start_users"] == 0 and [t["text"] for t in ag.chat_turns()] == ["u1", "a1", "u2", "a2", "u3", "a3"],
          "…one between turns starts after it; the log's turns are as they were")
    check(api(tmp / "cpx2").agentic.chat_page()["start"] == 0, "…none: 0")

    # get_state: the sections as they are now (C10, and 8: what was closed today).
    ag.apply_plan([{"op": "task", "text": "Card on sein"}, {"op": "task", "text": "Read the text"}, {"op": "scratch", "text": "Pace: slow."}])
    k1 = ag.data()["tasks"][0]["id"]
    ag.apply_plan([{"op": "task", "id": k1, "status": "deferred"}])
    r = ag.tool("get_state", {})
    check(not r["isError"] and all(s in r["text"] for s in ("today:", "course:", "open_card:", "tasks:", "timeline:", "scratchpad: Pace: slow.", "Read the text",
                                                             f"Deferred today: {k1}: Card on sein")) and "since_last_time" not in r["text"],
          "get_state: the app's own sections as they are now, deferred and done today included (C10, 8)")
    check("get_state" in A.TOOL_NAMES and "get_state" in A.AG_PROMPT, "…a tool of the teacher's, which the prompt names")

    # The page: a window that missed the compaction trims what it saved before it (run in node).
    asst = (HERE.parent.parent / "static" / "js" / "assistant.js").read_text(encoding="utf-8")
    fn = asst[asst.find("function missedCompaction("):]
    fn = fn[:fn.find("\n}\n") + 2]
    js = ("let pinnedEntry = null; const chat = {busy: false}; const E = {}; const earlierOf = () => E; const pruneMarks = () => {};"
          "const persist = () => {}; const renderChat = () => {}; const shown = 'x';\n" + fn +
          "\nconst mk = () => ['u1','a1','u2','a2','u3','a3'].map((x) => x[0] === 'u' ? {role: 'user', text: x} : {role: 'assistant', parts: [{kind: 'text', text: x}]});"
          "\nconst run = (head) => { const t = {entries: mk()}; missedCompaction('k', t, head); return t.entries.map((e) => e.compact ? '|' : (e.text || e.parts[0].text)).join(' '); };"
          "\nconsole.log(JSON.stringify([run({start: 4, start_users: 1}), run({start: 6, start_users: 0}), run({start: 2, start_users: 3}), run({start: 0}), E.more]));")
    try:
        got = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30).stdout)
    except Exception as e:
        got = repr(e)
    check(got == ["| u3 a3", "|", "u1 a1 u2 a2 u3 a3", "u1 a1 u2 a2 u3 a3", True],
          f"a window that missed a compaction starts its chat at the log's start, Earlier messages above (R9) ({got})")
    check("e.recheck = !missedCompaction(key, t, head) || !(await recoverReplies(key));" in asst, "…when the Tandem chat is drawn (checkEarlier), and again when a reply that was coming ends (page_logic runs it)")
    # compactedAg (live) and loadEarlier's place in the log, run in node too (13).
    fc = asst[asst.find("function compactedAg("):]
    fc = fc[:fc.find("\n}\n") + 2]
    fl = asst[asst.find("async function loadEarlier("):]
    fl = fl[:fl.find("\n}\n") + 2]
    js = ("let pinnedEntry = null; const E = {turns: [], more: false, busy: false}; const earlierOf = () => E; const pruneMarks = () => {};"
          "const $ = () => null; const entryEls = new Map(); const readingBack = () => false; const renderEarlier = () => {}; const syncChat = () => {};"
          "const toast = () => {}; const shown = 'x'; let T;\nconst thread = () => T;\n"
          "const LOG = ['u1','a1','u2','a2','u3','a3','u4'].map((x, n) => ({n, role: x[0] === 'u' ? 'user' : 'assistant', text: x}));\n"
          "const api = async (url) => { const q = new URL('http://h' + url).searchParams; const before = q.has('before') ? +q.get('before') : LOG.length;"
          " const lim = +q.get('limit'); const lo = Math.max(0, before - lim); return {turns: LOG.slice(lo, before), total: LOG.length, more: lo > 0}; };\n"
          + fc + "\n" + fl +
          "\nconst mk = (xs) => xs.map((x) => x[0] === 'u' ? {role: 'user', text: x} : {role: 'assistant', parts: [{kind: 'text', text: x}]});"
          "\nconst show = (t) => t.entries.map((e) => e.compact ? '|' : (e.text || e.parts[0]?.text || '…')).join(' ');"
          "\n(async () => { const out = [];"
          " T = {entries: mk(['u2','a2','u3','a3','u4'])}; T.current = {role: 'assistant', parts: [], pending: true}; T.entries.push(T.current);"
          " compactedAg('k', T, T.current, {before: 9, after: 2}); out.push(show(T), E.more);"
          " await loadEarlier('k'); out.push(E.before, E.turns.map((t) => t.text).join(' '));"
          " T = {entries: mk(['u3','a3','u4','a4'])}; const c = {role: 'assistant', parts: [], compact: {done: false}}; T.entries.push(c);"
          " compactedAg('k', T, c, {before: 9, after: 2}); out.push(show(T));"
          " console.log(JSON.stringify(out)); })();")
    try:
        got = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30).stdout)
    except Exception as e:
        got = repr(e)
    check(got == ["| u4 …", True, 0, "u1 a1 u2 a2 u3 a3", "|"],
          f"compactedAg cuts the chat at the line (before the message it came with), and Earlier messages loads from there, none twice (13) ({got})")
    # The day's first message waits for the plan, after a reset too; only the plan's own event ends the wait (5, 6, 13).
    reset = asst[asst.find('case "assistant.reset":'):][:400]
    check("if (isAg(key)) planReadyDay = null;" in reset, "a reset (any window) makes the next message wait for the new plan again (6)")
    wait = asst[asst.find("async function waitForPlan("):][:2400]
    check('"planned" in data' in wait and "if (planReadyDay === today) return true;" in wait and 'api("/api/de/ag/enter", {})' in wait,
          "…the wait ends on the plan's own event (landed or failed), not on any de.agentic event (a submission's, a tool's)")
    snd = asst[asst.find("async function send("):][:900]
    check("isAg(shown) && !(await waitForPlan(text, origin, extra))" in snd and "return send(typeof text === \"function\" ? text() : text, origin, extra);" in asst,
          "…for every message, the learner's and the app's (tell goes through send) (5)")


def the_day(tmp, A, day, fake, real_spawn):
    """When the day's plan is made (4, 52, C8), what the planner is told (C8, 51, 49), what the teacher is told about
    the plan (7, 8, 49), when the work was done (10), and the scratchpad's rule (C12)."""
    d0 = day.d
    real_now = A._now
    try:
        # The app starting plans the day, for a learner who used Tandem yesterday (4); not after days away (52).
        prog = tmp / "dy1"
        de = api(prog)
        fake.answer = plan("Yesterday's")
        de.post("ag/enter", {})
        de.shutdown(stt=False)
        day.go(1)  # (the clock's today is the moved day's yesterday: Tandem was used yesterday)
        n = len(fake.planner_calls())
        fake.answer = plan("Planned when the app started")
        de = api(prog)
        check(len(fake.planner_calls()) == n + 1 and de.agentic.data()["planned"] == day.d.isoformat(),
              "the app starting plans the day (used yesterday): ready before Tandem is opened (4)")
        de.shutdown(stt=False)
        day.go(1)
        n = len(fake.planner_calls())
        de = api(prog)
        de.agentic._midnight()
        check(len(fake.planner_calls()) == n and de.agentic.data()["planned"] != day.d.isoformat(),
              "…not after two days away: neither the start nor the day's watch makes a plan for a day nobody comes to (52)")
        st = de.post("ag/enter", {})[1]
        check(len(fake.planner_calls()) == n + 1 and st["planned"] == day.d.isoformat(), "…coming back to Tandem plans it")
        # The watch's timer, run with a stubbed clock: never longer than DAY_TICK, and to the minute at 00:05.
        class FakeDT(dt.datetime):
            at = dt.datetime(2026, 12, 6, 23, 0)

            @classmethod
            def now(cls, tz=None):
                return cls.at
        delays = []

        class FakeTimer:
            def __init__(self, secs, fn):
                delays.append(secs)
                self.daemon = False

            def start(self):
                pass

            def cancel(self):
                pass
        real_dt, real_timer = A.dt, A.threading.Timer
        A.dt = type("dtm", (), {"datetime": FakeDT, "timedelta": dt.timedelta, "time": dt.time, "date": dt.date})
        A.threading.Timer = FakeTimer
        try:
            was, de.agentic._timer = de.agentic._timer, None
            de.agentic._arm()
            FakeDT.at = dt.datetime(2026, 12, 6, 23, 58)
            de.agentic._arm()
        finally:
            A.dt, A.threading.Timer = real_dt, real_timer
            de.agentic._timer = was
        check(delays == [A.DAY_TICK, 420] and A.DAY_TICK <= 30 * 60,
              f"the day's watch looks at the wall clock every DAY_TICK, not one long timer a sleeping Mac makes late, and ticks at 00:05 (4) ({delays})")
        # A new date seen by the watch sweeps: a reminder for that day is due without anything else asking (finding 56).
        rid = remind(de, text="Ask about the trip", in_days=1)["applied"][0]["id"]
        day.go(1)
        de.agentic._midnight()
        check(item(de, rid)["status"] == "due", "the day's watch sweeps on a new date: a reminder for that day is due by itself (4)")
        de.shutdown(stt=False)
        day.d = d0

        # A lesson across midnight: no plan in the middle of it; the planner is told the time of their last message (C8).
        prog = tmp / "dy2"
        de = api(prog)
        ag = de.agentic
        fake.answer = plan("Day one")
        de.post("ag/enter", {})
        midnight = dt.datetime.combine(dt.date.today() + dt.timedelta(days=1), dt.time()).timestamp()
        clock = {"t": midnight - 10 * 60}
        A._now = lambda: clock["t"]
        ag.append_turn("user", "noch eine Frage")
        t_late = ag.tool("add_task", {"text": "Finish the dative card"})["text"]
        clock["t"] = midnight + 5 * 60
        day.go(1)
        n = len(fake.planner_calls())
        ag._mutate(lambda d: d.update(used=midnight - 600))
        ag._midnight()
        st = de.post("ag/enter", {})[1]
        check(len(fake.planner_calls()) == n and st["plan_wait"] is False, "a lesson across midnight: no new plan in the middle of it, and the next message isn't held (C8)")
        clock["t"] = midnight + 2 * 60
        ag.append_turn("user", "und noch etwas")
        clock["t"] = midnight + 5 * 60
        ag._midnight()
        de.get("ag/state", {})
        check(len(fake.planner_calls()) == n, "…nor once they wrote again after midnight: the lesson goes on until they pause, the 00:05 tick and the Plan too (C8, finding 21)")
        clock["t"] = midnight + 45 * 60
        fake.answer = plan("Planned after the lesson", drop=[ag.data()["tasks"][-1]["id"]])
        ag._midnight()
        p = fake.planner_calls()[-1]["prompt"] if len(fake.planner_calls()) > n else ""
        check(len(fake.planner_calls()) == n + 1 and "NOW: 00:45 (night); their last message was 43 min ago" in p,
              f"…once they paused, the day's watch plans it, the planner told when they last wrote ({p[p.find('NOW'):][:70]!r})")
        late = next(t for t in ag.data()["tasks"] if t.get("text") == "Finish the dative card")
        check(late["status"] == "open" and ag.data()["tasks"].index(late) >= 0 and "Finish the dative card" == [t["text"] for t in ag.data()["tasks"] if t["status"] == "open"][0],
              "…and leaves alone what the teacher added before midnight (C8)")
        A._now = real_now
        day.d = d0

        # The planner after days away sees what the last Tandem day closed (51), and what the learner removed (49).
        prog = tmp / "dy3"
        de = api(prog)
        ag = de.agentic
        fake.answer = plan("Drill the Akkusativ articles again", "Words of unit 1", "Read the text", "Speak")
        de.post("ag/enter", {})
        ag.seen_turn()
        ts = {t["text"]: t["id"] for t in ag.data()["tasks"]}
        ag.apply_plan([{"op": "task", "id": ts["Words of unit 1"], "status": "done"}, {"op": "task", "id": ts["Read the text"], "status": "done"}])
        de.post("ag/memory/remove", {"kind": "task", "id": ts["Drill the Akkusativ articles again"]})
        rid = remind(de, text="Ask about the weekend", in_days=3)["applied"][0]["id"]
        de.post("ag/memory/remove", {"kind": "reminder", "id": rid})
        ag._mutate(lambda d: [t.update(closed=t["closed"] - 5 * 86400, created=t.get("created", 0) - 5 * 86400) for t in d["tasks"] if t.get("closed")]
                   + [x.update(closed=x["closed"] - 5 * 86400) for x in d["timeline"] if x.get("closed")]
                   + [d["seen"].update(ts=d["seen"]["ts"] - 5 * 86400, day=(d0 - dt.timedelta(days=5)).isoformat()), d.update(planned=None)])
        fake.answer = plan("drill the akkusativ articles again!", "Re-check the words", note="Back after five days.")
        res = ag.plan_day()
        p = fake.planner_calls()[-1]["prompt"]
        check("TASKS CLOSED SINCE THE LAST DAY IN TEACHER MODE:" in p and "Words of unit 1" in p and "Read the text" in p,
              "after five days away the planner sees what the last Tandem day closed, not only the last 3 clock days (51)")
        rem = p[p.find("REMOVED BY THE LEARNER"):]
        check("REMOVED BY THE LEARNER" in p and "Drill the Akkusativ articles again" in rem and "Ask about the weekend" in rem,
              "…and what the learner removed, tasks and reminders (49)")
        check("Drill the Akkusativ" not in p[p.find("TASKS CLOSED SINCE"):p.find("REMOVED BY")], "…a removed task isn't among the plain closed ones")
        check(res and any("the learner removed that one" in r for r in res["refused"])
              and [t["text"] for t in ag.data()["tasks"] if t["status"] == "open"][0] == "Re-check the words",
              "the planner adding back what the learner removed (however cased or punctuated) is refused (49)")
        ag._mutate(lambda d: d["tasks"].append({"id": "kfeed02", "text": "Unit a1-04 grammar: the Akkusativ articles", "status": "dropped",
                                                 "removed_by": "learner", "closed": time.time(), "day": d0.isoformat()}))
        data = ag.data()
        check(ag._was_removed(data, "unit a1-04 grammar - the akkusativ article") and not ag._was_removed(data, "Unit a1-05 grammar: the Akkusativ articles"),
              "…nearly the same words are the same task; another unit's is another (49)")
        check("REMOVED BY THE LEARNER" in A.PLAN_SYSTEM and "Never bring back what the learner removed" in A.PLAN_SYSTEM,
              "PLAN_SYSTEM says to respect a removal, as the Memories page promises")

        # The teacher's tasks section: where the plan stands (7), what was closed today (8), removals (49).
        prog = tmp / "dy4"
        de = api(prog)
        ag = de.agentic
        fake.answer = plan("Yesterday's open one")
        de.post("ag/enter", {})
        day.go(1)
        ag._mutate(lambda d: d.update(planning=time.time()))
        sec = ag.sections()["tasks"]
        check(isinstance(sec, list) and "Yesterday's open one" in sec[0] and any("Today's plan is still being prepared" in x for x in sec),
              f"tasks: open ones from earlier days while the plan is being prepared say so (7) ({sec})")
        ag._mutate(lambda d: d.update(planning=None, plan_fail={"day": day.d.isoformat(), "n": 1, "at": time.time(), "error": "RuntimeError: claude: command not found"}))
        sec = ag.sections()["tasks"]
        check(any("Today's plan couldn't be made (RuntimeError: claude: command not found): plan the day yourself" in x for x in sec),
              "…a plan that couldn't be made: the teacher plans the day itself (7)")
        day.d = d0

        # When the work was done (10): their work and what was seen in passing, with its day or time; the recap with times.
        prog = tmp / "dy5"
        de = api(prog)
        ag = de.agentic
        de.post("ag/enter", {})
        five = time.time() - 5 * 86400
        ag._mutate(lambda d: d.update(seen={"ts": five, "day": _iso(five), "states": {}}))
        when = time.time() - 3 * 86400
        logline(de, "step", f"{UID} · write", ts=when, end=True)
        w = dt.datetime.fromtimestamp(when)
        work = (ag.sections().get("since_last_time") or {}).get("their_work") or []
        check(work and work[0].startswith(f"{w:%a} {w.day} {w:%b} {w:%H:%M}: "), f"their_work says when, with its day before today (10) ({work[:1]})")
        logline(de, "step", f"{UID} · write", ts=time.time() - 60, end=True)
        work = (ag.sections().get("since_last_time") or {}).get("their_work") or []
        check(re.match(r"\d\d:\d\d: ", work[-1] if work else ""), "…and only its time today")
        ag.append_turn("user", "hallo")
        check(re.search(r"Learner \(\d\d:\d\d\): hallo", str(ag.sections(session=False).get("recent_chat"))), "recent_chat's lines say when (10)")

        # The scratchpad's rule (C12).
        check("Your scratchpad is the one free place that outlives a summary" in A.AG_PROMPT and "before a lesson ends" in A.AG_PROMPT,
              "AG_PROMPT says when to rewrite the scratchpad (C12)")
    finally:
        A._now = real_now
        day.d = d0
        fake.answer = {"ops": []}


def time_aware(tmp, A, day):
    de = api(tmp / "now1")
    ag = de.agentic
    de.post("ag/enter", {})
    real_now = A._now
    at = lambda y, mo, d, h, mi: dt.datetime(y, mo, d, h, mi).timestamp()
    clock = {"t": at(2026, 12, 7, 8, 15)}
    A._now = lambda: clock["t"]
    A._day = lambda: dt.datetime.fromtimestamp(clock["t"]).date()  # (the date follows this clock too, whatever day the checks run on)
    try:
        now = lambda: ag.sections()["now"].split("; studied today")[0]  # (their day against their goal comes last, checked below)
        check(now() == "08:15 (morning)", f"now: the local time and the part of the day ({ag.sections()['now']})")
        check(ag.sections()["now"].endswith("; studied today 0 of their 60 min"), f"…and their time today against their daily goal ({ag.sections()['now']})")
        ag.append_turn("user", "hallo")
        clock["t"] = at(2026, 12, 7, 8, 25)
        check(now() == "08:25 (morning)", "…a normal back-and-forth (10 min): no line about their last message")
        clock["t"] = at(2026, 12, 7, 11, 35)
        check(now() == "11:35 (morning); their last message was 3 h 20 min ago", f"…after a pause: how long ({ag.sections()['now']})")
        ag.append_turn("user", "noch da")
        clock["t"] = at(2026, 12, 7, 15, 0)
        ag.coach().on_turn("ag:t", "user", "[App] x", "app")  # (as assistant.py logs a report: a user turn from the app, later)
        clock["t"] = at(2026, 12, 7, 23, 50)
        check(ag.sections()["now"].startswith("23:50 (night); their last message was 12 h 15 min ago"), "…late: night (an [App] report isn't theirs)")
        clock["t"] = at(2026, 12, 7, 21, 40)
        ag.append_turn("user", "gute nacht")
        ag.seen_turn()  # (it reached the teacher, as on_turn notes: a chat going on across midnight isn't a day away)
        clock["t"] = at(2026, 12, 8, 0, 10)
        check(now() == "00:10 (night); their last message was yesterday at 21:40", f"…just after midnight: yesterday ({ag.sections()['now']})")
        coach = ag.coach()
        _, _, sent1, _, h = coach.context_block({"page": "x"}, "P", "", {}, "", session="s")
        clock["t"] = at(2026, 12, 8, 0, 12)
        block, kind, sent2, _, _ = coach.context_block({"page": "x"}, "P", "", h, "", session="s")
        check("now" in sent1 and sent2 == ["now"] and kind == "changes" and "Unchanged since my last message:" in block and "page" in block.split("Unchanged since my last message:")[1],
              "the now section goes with every message; the rest is named unchanged")
        check("# Time" in A.AG_PROMPT and "greet for the time of day" in A.AG_PROMPT, "AG_PROMPT: using the time well")
    finally:
        A._now = real_now
        A._day = day


# ----------------------------------------------------------------------------- what the teacher knows (R44, R45)

def speak_drills_js(units):
    """speak-drills.js's own rules, run in node over units ({key: unit}): the drills each has (DRILLS[kind].has), in order."""
    import subprocess
    js = (HERE.parent / "static" / "js" / "speak-drills.js").read_text(encoding="utf-8")
    sc = (HERE.parent / "static" / "js" / "saycheck.js").read_text(encoding="utf-8")
    cm = (HERE.parent / "static" / "js" / "common.js").read_text(encoding="utf-8")
    norm = cm[cm.index("export function norm("):cm.index("const SPELLED_OUT")].replace("export ", "")
    quotes = re.search(r"^const QUOTES = .*$", cm, re.M).group(0)
    say = sc[sc.index("const NUMBERS"):sc.index("const NUMWORD")].replace("export ", "")
    body = re.sub(r"^import .*$", "", js, flags=re.M).replace("export function", "function")
    stubs = ('const $ = () => null, $$ = () => [], esc = (s) => String(s), ICONS = {}, renderMarkdown = (s) => String(s);'
             'const de = () => null, sayBtn = () => "", speak = () => {}, prefetch = () => {}, stopSpeaking = () => {};'
             'const LEVELS = ["A1", "A2", "B1", "B2", "C1"]; class SayMic {} const spokenMatch = () => 0, frameMatch = () => 0, speechStats = () => ({});')
    code = "\n".join([quotes, norm, say, stubs, body, "const U = JSON.parse(require('fs').readFileSync(0, 'utf8'));",
                      "console.log(JSON.stringify(Object.fromEntries(Object.entries(U).map(([id, u]) => [id, Object.keys(DRILLS).filter((k) => DRILLS[k].has({ u, id, d: {} }))]))));"])
    out = subprocess.run(["node", "-e", code], input=json.dumps(units), capture_output=True, text=True, timeout=60)
    return json.loads(out.stdout) if out.returncode == 0 else {"error": out.stderr[:300]}


def knowledge(tmp, A, day):
    """What the teacher knows and how it gets it (R44, R45): the section lookup (get_unit) for every unit and step, its
    facts against the content and the pages' own rules (the Speak step's drills run in node), within its cap; the
    catalogs and the learner's settings (look_up); a result's detail by the id its report line carries (get_result);
    a step's card pointed at one of its parts by its address (?part=); the plain views; what has a Submit decided by
    address; set_current_unit; what changed since the day's prompt (instructions_now); the prompt's map of parts."""
    import copy
    import tandem_know as K
    de = api(tmp / "kn1")
    ag = de.agentic
    de.post("ag/enter", {})
    call = lambda name, **i: ag.tool(name, i)
    check(all(n in A.TOOL_NAMES for n in ("get_unit", "look_up", "get_result", "set_current_unit")), "the lookups are tools of the teacher's")

    # get_unit: every unit, every step, within the cap; the overview lists the page's steps in order.
    units = {uid: de.unit(uid) for uid in de.order if de.unit(uid)}
    sizes, errs = [], []
    for uid in units:
        r = call("get_unit", unit=uid)
        steps = K.steps_of(de, uid)
        lines = [x for x in r["text"].splitlines() if x.startswith("- ")]
        if r["isError"] or [x[2:].split(":")[0] for x in lines] != steps:
            errs.append((uid, r["text"][:80]))
        for st in steps:
            r = call("get_unit", unit=uid, step=st)
            sizes.append(len(r["text"]))
            if r["isError"] or "Parts:" not in r["text"]:
                errs.append((uid, st, r["text"][:80]))
    check(not errs, f"get_unit answers for every unit and each of its steps ({errs[:3]})")
    check(max(sizes) <= K.CAP and len(sizes) > len(units) * 7, f"…each within its cap of {K.CAP} characters (the longest {max(sizes)})")
    check(all(("sounds" in K.steps_of(de, u)) == bool(x.get("sounds")) for u, x in units.items())
          and all(K.steps_of(de, u)[:2] == ["words", "grammar"] and K.steps_of(de, u)[-1] == "testout" for u in units),
          "…a unit's steps are its page's: Sounds only where the unit has it, Test out last")
    r = call("get_unit", unit="zz-99")
    check(r["isError"] and "no unit" in r["text"], "…an id the course doesn't have is refused")
    check(call("get_unit", unit=UID, step="sounds" if not units[UID].get("sounds") else "nope")["isError"], "…a step the unit doesn't have is refused")

    # The facts against the content: grammar rules and their ids, the text's questions, the Check's make-up (unit.js).
    g = call("get_unit", unit=UID, step="grammar")["text"]
    check(all(f"?g={x['id']}" in g for x in units[UID]["grammar"]), "get_unit grammar: every rule of the unit, with the address of its part")
    rd = call("get_unit", unit=UID, step="read")["text"]
    check(f"{len(units[UID]['text']['questions'])} question" in rd, "get_unit read: the text's questions, counted from the unit")
    unit_js = (HERE.parent / "static" / "js" / "unit.js").read_text(encoding="utf-8")
    check("g.exercises.map((_, k) => [gi, k])), 12)" in unit_js and '.filter(([w]) => w.pos !== "num"), 8, ([, k]) => [-1, k])' in unit_js
          and "12 of the unit's" in call("get_unit", unit=UID, step="check")["text"] and "8 of its words" in call("get_unit", unit=UID, step="check")["text"],
          "get_unit check: 12 grammar exercises and 8 words, as unit.js draws its Check")

    # The Speak step's drills: what the page's own rules give, for every unit, and for units shaped otherwise.
    variants = {}
    for uid in [u for u in ("a1-01", "a2-05", "b1-03", "b2-07", "c1-02") if u in units]:
        for name, f in {"nolines": lambda x: x["speak"].update(lines=[]),
                        "nouseful": lambda x: x["speak"].update(lines=[], useful=["Ich … gern.", "ja / nein"]),
                        "nogrammar": lambda x: x.update(grammar=[], words=[{"de": w["de"]} for w in x.get("words", [])]),
                        "onespeaker": lambda x: x["text"].update(lines=[{**l, "who": "A"} for l in x["text"]["lines"]]),
                        "nospeaker": lambda x: x["text"].update(lines=[{k: v for k, v in l.items() if k != "who"} for l in x["text"]["lines"]]),
                        "notext_nowrite": lambda x: x.update(text={}, write={}, can_do=[]),
                        "c1": lambda x: (x.update(level="C1"), x["text"].update(lines=[{k: v for k, v in l.items() if k != "who"} for l in x["text"]["lines"]]))}.items():
            v = copy.deepcopy(units[uid])
            f(v)
            variants[f"{uid}:{name}"] = v
    want = speak_drills_js({**units, **variants})
    got = {k: [d[0] for d in K.speak_drills(u)] for k, u in {**units, **variants}.items()}
    check(isinstance(want, dict) and "error" not in want and got == want and len({tuple(v) for v in want.values()}) > 3,
          f"the Speak step's drills: for every unit (and {len(variants)} shaped otherwise), the lookup's drills are what speak-drills.js's own rules give "
          f"({[k for k in got if got[k] != (want or {}).get(k)][:3] if isinstance(want, dict) else want})")
    sp = call("get_unit", unit=UID, step="speak")["text"]
    order = [sp.find(x) for x in ("- Your lines", "- Rescue phrases", "- Guided dialogue", "- Mission", "- Say it again", "- Short talk")]
    dl = de.dialogue_summary(UID)
    check(all(i >= 0 for i in order) and order == sorted(order) and f"{dl['beats']} turns" in sp and "doesn't count" in sp
          and all(f"?part={k}" in sp for k in want[UID] if k in K.POINTABLE["speak"]),
          "get_unit speak: the drills, the guided dialogue (its turns, rehearsal), the mission, Say it again and the short talk, in the page's order, "
          "each drill with its own address")
    check("only the mission moves the" in sp.lower() and "speech recognition" not in sp, "…and what moves the section (speech recognition named only when it is missing)")

    # A step pointed at one of its parts: open_page makes (or points) the step's card there; anything else is refused.
    r = call("open_page", href=f"#/de/unit/{UID}/speak?part=lines")
    pages = de.playground.session(ag.container())["pages"]
    check(not r["isError"] and r["text"].split(": ", 1)[-1].startswith(f"{de.meta[UID]['title']} · Speak · Your lines")
          and pages[-1]["scope"] == f"unit:{UID}/speak" and pages[-1]["href"] == f"#/de/unit/{UID}/speak?part=lines",
          f"open_page at a part: the step's own card, pointed at that part ({r['text'][:100]})")
    r2 = call("open_page", href=f"#/de/unit/{UID}/speak")
    check("brought forward" in r2["text"] and len(de.playground.session(ag.container())["pages"]) == len(pages), "…one card for the step, whichever part it shows")
    r = call("open_page", href=f"#/de/unit/{UID}/speak?part=nope")
    check(r["isError"] and "lines" in r["text"] and "get_unit" in r["text"], f"…a part it doesn't have is refused, naming those it has ({r['text'][:100]})")
    r = call("open_page", href=f"#/de/unit/{UID}/grammar?part=lines")
    check(r["isError"], "…a part of another step is refused")
    check(call("open_page", href=f"#/de/unit/{UID}/real")["isError"] is False, "open_page opens a unit's Real German step (get_unit gives its address)")
    check(not A.starts_session(f"#/de/unit/{UID}/speak?part=lines") and A.starts_session(f"#/de/speak?mode=mission&unit={UID}")
          and bool(raises(lambda: ag.page_card(f"#/de/speak?mode=mission&unit={UID}"), ValueError, "starts a speaking session")),
          "…a part's address starts nothing; a conversation's start is still never a card of its own")
    main = (HERE.parent.parent / "static" / "js" / "main.js").read_text(encoding="utf-8")
    sd = (HERE.parent / "static" / "js" / "speak-drills.js").read_text(encoding="utf-8")
    check("part=([\\w-]+)" in main and "m.render(v, id, step, g, at, part || gpart, help)" in main and "render(view, id, step, g, tryAt, part, help)" in unit_js
          and "open: ctx.part" in unit_js and "if (first && DRILLS[first]?.has(ctx)) open(first);" in sd and "new SayMic()" in sd
          and "await mic.open()" in (HERE.parent / "static" / "js" / "saycheck.js").read_text(encoding="utf-8").split("async take(")[1][:900],
          "…the page opens that drill (the router passes ?part=, unit.js hands it on); its microphone opens only on the learner's own take")

    # The plain views open beside the chat, never as cards.
    for h, name in (("#/de/progress", "Progress"), ("#/de/mind", "Memories"), ("#/de/settings", "Settings"), ("#/de/tandem/plan", "Plan"),
                    ("#/de/path", "Course"), ("#/de/dict/Haus", "Dictionary · Haus")):
        r = call("open_page", href=h)
        check(r["text"].startswith(f"Opened: {name} (a view") and not A.is_card_page(h), f"open_page opens {h} as a view, not a card ({r['text'][:50]})")

    # Which pages' work goes with Submit: by address, not by the kind of page.
    check(A.has_submit(f"unit:{UID}/speak") and not A.has_submit(f"unit:{UID}/write") and not A.has_submit(f"unit:{UID}/check")
          and A.has_submit(f"unit:{UID}/grammar") and not A.has_submit(f"grammar:{UID}/x", f"#/de/grammar/{UID}/x")
          and A.has_submit(f"grammar:{UID}/x", f"#/de/grammar/{UID}/x/practice") and not A.has_submit("sheet:a1", "#/de/grammar/sheets/a1")
          and A.has_submit("sheet:a1", "#/de/grammar/sheets/a1/b1/practice") and not A.has_submit("speak:s1"),
          "has_submit: a step that reports itself, a rule's explanation and a cheat sheet being read have none; their practice has "
          "(the Speak step has, for its drills and Say it again)")
    check(ag._first_handin(f"unit:{UID}/write", f"#/de/unit/{UID}/write") == "" and ag._first_handin(f"unit:{UID}/grammar", f"#/de/unit/{UID}/grammar")
          and A.SPEAK_SUBMIT in ag._first_handin(f"unit:{UID}/speak", f"#/de/unit/{UID}/speak") and "End & feedback" in A.SPEAK_SUBMIT
          and ag.stage_work(f"unit:{UID}/write") == "" and ag.stage_work(f"unit:{UID}/grammar") == "Nothing done on it yet.",
          "…so opening the Write step says nothing about Submit, nor its panel line \"Nothing done on it yet\" (critic 150); the "
          "Speak step says both ways its work reaches the teacher (speak 18)")

    # look_up: each catalog, compact; the learner's settings and whether voice is set up.
    for what in K.CATALOGS:
        r = call("look_up", what=what)
        check(not r["isError"] and 0 < len(r["text"]) <= K.CAP and not r["text"].lstrip().startswith(("{", "[")), f"look_up {what}: compact text within the cap ({r['text'][:60]!r})")
    s = call("look_up", what="settings")["text"]
    check("Daily time goal: 60 min" in s and "new words: 15 a day" in s and "Mistakes become review cards by themselves: yes" in s
          and "Explanations: English" in s and "Speech recognition:" in s, f"look_up settings: what matters to teaching ({s[:120]!r})")
    de.stt.status = lambda: {"state": "missing"}
    check("not set up" in call("look_up", what="settings")["text"], "…and says when speech recognition isn't set up, and what can't run then")
    de.stt.status = lambda: {"state": "ready"}
    check("Speech recognition: set up." in call("look_up", what="settings")["text"], "…or that it is")
    sheet = call("look_up", what="cheat_sheets", id="a1")["text"]
    blocks = de.sheet("a1").get("blocks") or []
    check(blocks and all(f"#/de/grammar/sheets/a1/{b['id']}/practice" in sheet for b in blocks[:K.LIST_MAX]), "look_up cheat_sheets with an id: its blocks, each with its practice's address")
    check(call("look_up", what="nope")["isError"], "…a list it doesn't know is refused")

    # get_result: by the id a report line carries. A guided dialogue is named as one, and its review turn by turn.
    (de.prog / "sessions").mkdir(parents=True, exist_ok=True)
    rec = {"id": "20261206-101500", "ts": time.time(), "title": dl["title"], "mode": "guided", "unit": UID, "level": "A1", "help": "guide",
           "turns": [{"who": "partner", "text": "Hallo!"}, {"who": "you", "text": "Hallo, ich heiße Tom."}, {"who": "you", "text": "Ich komme aus England."}],
           "minutes": 6, "goals": [], "beats": 6,
           "debrief": {"summary": "Gut gemacht.", "errors": [{"you_said": "Ich bin aus England", "better": "Ich komme aus England", "why": "x", "topic": "kommen"}],
                       "band": 1.5, "goals_met": [], "turns": [{"n": 1, "said": "Hallo, ich heiße Tom.", "better": "", "ok": True},
                                                               {"n": 2, "said": "Ich bin aus England", "better": "Ich komme aus England", "ok": False}]}}
    (de.prog / "sessions" / f"{rec['id']}.json").write_text(json.dumps(rec), encoding="utf-8")
    t0 = time.time() - 1
    logline(de, "speak", f"{dl['title']} · 6 min", id=rec["id"], turns=2, mins=6, mode="guided", unit=UID)
    rep = ag.report(t0)["text"]
    check("the guided dialogue (rehearsal" in rep and "mission" not in rep and f"(details: get_result speak:{rec['id']})" in rep,
          f"a guided dialogue's report says it was one, not a mission, in a line, with its result's id ({rep[:200]!r})")
    r = call("get_result", id=f"speak:{rec['id']}")["text"]
    check("a guided dialogue" in r and "with the English guide" in r and "2. not right: \"Ich bin aus England\" → \"Ich komme aus England\"" in r
          and "Mistakes (1)" in r and len(r) <= K.CAP, f"get_result speak: the review turn by turn, the mistakes ({r[:200]!r})")
    rec2 = {**rec, "id": "20261206-111500", "mode": "mission", "help": None, "goals": [{"n": 1, "text": "Greet Jonas"}, {"n": 2, "text": "Say your name"}],
            "debrief": {**rec["debrief"], "goals_met": [1], "turns": []}}
    (de.prog / "sessions" / f"{rec2['id']}.json").write_text(json.dumps(rec2), encoding="utf-8")
    r = call("get_result", id=f"speak:{rec2['id']}")["text"]
    check("the unit's mission" in r and "Goals: 1 of 2 met; not met: Say your name" in r, f"get_result speak: a mission's goals met and not ({r[:160]!r})")
    (de.prog / "sessions" / "20261206-121500.json").write_text(json.dumps({**rec, "id": "20261206-121500", "debrief": None}), encoding="utf-8")
    check("No feedback: too short" in call("get_result", id="speak:20261206-121500")["text"], "…a conversation with no feedback says so, never a review it hasn't")
    (de.prog / "writing").mkdir(parents=True, exist_ok=True)
    w = {"id": "20261206-131500", "ts": time.time(), "title": "Hallo! task", "unit": UID, "text": "Ich bin Tom. Ich wohne in Berlin.", "words": 7, "band": 2,
         "feedback": {"summary": "Klar.", "scores": {"task": 3, "coherence": 2}, "errors": [{"wrong": "Ich bin aus", "right": "Ich komme aus", "topic": "kommen"}]}}
    (de.prog / "writing" / f"{w['id']}.json").write_text(json.dumps(w), encoding="utf-8")
    r = call("get_result", id=f"write:{w['id']}")["text"]
    check("Criteria (0-4): task 3, coherence 2" in r and "\"Ich bin aus\" → \"Ich komme aus\" (kommen)" in r and "Their text: Ich bin Tom." in r,
          f"get_result write: the criteria, the mistakes and the text ({r[:160]!r})")
    st, out = de.post(f"unit/{UID}/check", {"score": 0.6, "missed_topics": ["Verben"]})
    rep = ag.report(t0)["text"]
    rid = re.search(r"get_result (check:[\w@-]+)", rep)
    r = call("get_result", id=rid.group(1))["text"] if rid else ""
    check(bool(rid) and "60% (not passed)" in r and "Points it missed: Verben" in r, f"a Check's report carries its id, and get_result has its try ({r[:120]!r})")
    de.post(f"unit/{UID}/speak-drill", {"kind": "lines", "result": {"ok": 5, "n": 7}})
    r = call("get_result", id=f"drill:{UID}/lines")["text"]
    check("Last run: 5 of 7 said" in r and f"drill:{UID}/lines" in call("get_unit", unit=UID, step="speak")["text"], "get_result drill: the drill's last run, which get_unit names")
    coach = ag.coach()
    coach.on_turn("ag:t", "user", "Hallo!", None)
    g0 = units[UID]["grammar"][0]["id"]
    for i in range(9):
        de.post(f"unit/{UID}/answer", {"key": f"{g0}:{i}", "ok": False, "item": f"Satz {i} ___.", "answer": f"a{i}", "expected": f"k{i}", "topic": "Verben"})
    h = ag.handin(f"unit:{UID}/grammar")
    rid = re.search(r"get_result (handin:\S+)", h["text"])
    r = call("get_result", id=rid.group(1))["text"] if rid else ""
    check(bool(rid) and "Wrong (9)" in r and all(f"\"Satz {i} ___.\": they wrote \"a{i}\", key \"k{i}\"" in r for i in range(9)),
          f"a submission's report names its id, and get_result has every wrong answer in full, past the few the report names ({r[:160]!r})")
    for bad in ("speak:nope", "nope", f"{ag.container()}#1", "write:../x"):
        check(call("get_result", id=bad)["isError"], f"get_result refuses {bad}")

    # set_current_unit: the course follows; never back to a unit whose Check is passed.
    nxt = de.order[5]
    r = call("set_current_unit", unit=nxt)
    check(not r["isError"] and de.current_unit(de.state()) == nxt and nxt in str(ag.sections()["course"]["current_unit"]),
          f"set_current_unit moves the course to where they are ({r['text'][:80]})")
    de.post(f"unit/{nxt}/check", {"score": 0.9})
    check(call("set_current_unit", unit=nxt)["isError"] and call("set_current_unit", unit="zz")["isError"], "…refused for a unit whose Check is passed, or none")

    # What today's prompt says that the day can change: said again only when it changed (critic 139, 147).
    de2 = api(tmp / "kn2")
    c2 = de2.agentic.coach()
    de2.post("ag/enter", {})
    c2.system_prompt()
    b, _, sent, _, h2 = c2.context_block({"page": "x"}, "P", "", {}, "", session="s1")
    check("instructions_now" not in sent, "instructions_now: nothing while the day's prompt still holds")
    de2.post("settings", {"explain_lang": "de"})
    b, _, sent, _, h3 = c2.context_block({"page": "x"}, "P", "", h2, "", session="s1")
    check("instructions_now" in sent and "Explanations: German" in b, f"…their explanation language changed: said, in place of the prompt's ({b[-300:]!r})")
    de2.post(f"unit/{UID}/check", {"score": 0.9})
    b, _, sent, _, _ = c2.context_block({"page": "x"}, "P", "", h3, "", session="s1")
    check("instructions_now" in sent and "What they've been taught changed" in b, "…what they've been taught changed (a Check passed): the coverage, again")

    # The prompt: a short fixed map of the kinds of parts, the same every day; no unit's facts in it.
    p = ag.coach().system_prompt()
    m = A.course_map()
    check(m in p and "# The course's parts" in p and set(A.COURSE_MAP) == {"words-review", "grammar", "read-listen", "speak", "write", "check-tests", "playground-cards"},
          "the prompt's map of the course's parts, one entry per area")
    check(15 <= len(m) // 120 <= 25 and not re.search(r"\b[abc][12]-\d\d\b", m) and "get_unit" in m and "look_up" in m and "get_result" in m,
          f"…about 15 to 25 lines ({len(m) // 120}), kinds and names only (no unit's id), pointing to the lookups")
    check("guided dialogue" in m and "rehearsal" in m and m.index("drills") < m.index("guided dialogue") < m.index("the mission (the conversation that counts)"),
          "…the Speak step's parts in their order, with what each is for (critic 138)")
    check("# The course's parts" in A.PLAN_SYSTEM and A.COURSE_MAP["speak"] in A.PLAN_SYSTEM, "…and the planner names the same parts")
    check("Speaking mission" not in json.dumps(A.STEP_NAMES) and A.STEP_NAME is A.STEP_NAMES and A.STEP_NAMES["speak"] == "Speak",
          "one table of the steps' names, the tabs' (the Speak step is never called its mission, critic 140)")
    asst = (HERE.parent.parent / "static" / "js" / "assistant.js").read_text(encoding="utf-8")
    act = asst[asst.find("const TANDEM_ACTION"):asst.find("};", asst.find("const TANDEM_ACTION"))]
    check(all(f"{n}:" in act for n in A.TOOL_NAMES if n not in A.MARK_TOOLS), "every tool that isn't a card says what it does in the thinking line")


def route_js(pattern_start, hashes):
    """main.js's own route for an address (the route whose regex starts with pattern_start), run in node: each hash's
    groups as the router hands them on, or None where it doesn't match."""
    import subprocess
    main = (HERE.parent.parent / "static" / "js" / "main.js").read_text(encoding="utf-8")
    line = next(x for x in main.splitlines() if x.startswith("route(/" + pattern_start))
    rx = line[len("route("):line.index("$/,") + 2]
    code = f"const R = {rx}; const H = JSON.parse(require('fs').readFileSync(0, 'utf8')); console.log(JSON.stringify(H.map((h) => {{ const m = R.exec(h.slice(1)); return m && [...m].slice(1); }})));"
    out = subprocess.run(["node", "-e", code], input=json.dumps(hashes), capture_output=True, text=True, timeout=30)
    return json.loads(out.stdout) if out.returncode == 0 else {"error": out.stderr[:300]}


def grammar_area(tmp, A, day):
    """A unit's Grammar step, a rule's page and its practice, More practice, cheat sheets and their blocks' practice, and
    the explainers, as the teacher knows them (R44, the grammar area's gaps 39-57): the map and the corrected statements;
    get_unit grammar for every unit against the content (each rule's parts: its Exercises with Use it tasks, More practice
    and Write 10 more, its page's practice; its explainers and cheat-sheet blocks) and against what the section measure
    counts; the addresses (a rule's Exercises or More practice, the Grammar page, a sheet at a block, a block's practice
    with its run, the refusals naming what there is) and the pages that read them; what a submission says (by rule and
    part, by block) and the detail to look up (a rule's wrong answers wherever they were, a block's bank, an explainer's
    exercises); look_up explainers, cheat_sheets and mistakes; the pages' contexts; the dossier."""
    import tandem_know as K
    from deutsch import CORE_EXERCISES
    de = api(tmp / "gr1")
    ag = de.agentic
    de.post("ag/enter", {})
    call = lambda name, **i: ag.tool(name, i)
    units = {uid: de.unit(uid) for uid in de.order if de.unit(uid)}
    js = {n: (HERE.parent / "static" / "js" / n).read_text(encoding="utf-8")
          for n in ("unit.js", "grammar.js", "explainers.js", "sheets.js", "sheet-practice.js", "common.js")}
    core_js = (HERE.parent.parent / "static" / "js" / "core.js").read_text(encoding="utf-8")

    # The map and the prompt: kinds and names, corrected in place.
    m = A.COURSE_MAP["grammar"]
    check(all(x in m for x in ("Explanation then Exercises", "Use it", "More practice", "Write 10 more", "20 exercises Claude writes",
                               "look_up cheat_sheets", "Explainers", "you can't make one", "look_up explainers"))
          and "grammar card" not in m and not re.search(r"[abc][12]-\d\d", m),
          "the map's grammar line: a rule's Explanation and Exercises (Use it, More practice, Write 10 more), its page's practice, cheat sheets' "
          "banks, explainers (which the teacher can't make), their lookups; no unit's facts")
    p = A.AG_PROMPT
    check("not Write 10 more's, an explainer's or a cheat sheet's" in p and "More practice and a rule's practice count too" not in p,
          "the measure sentence: Write 10 more's, an explainer's and a cheat sheet's exercises don't move the grammar section (gap 44)")
    check('"I think mine is right too"' in p and "grammar card" not in p, "the prompt: an answer they think right too goes to its button; explainers by their name (gaps 40, 54)")
    od = json.dumps(next(t for t in A.TOOLS if t["name"] == "open_page"))
    lu = next(t for t in A.TOOLS if t["name"] == "look_up")
    gr = json.dumps(next(t for t in A.TOOLS if t["name"] == "get_result"))
    check(all(x in od for x in ("&part=exercises|more", "the Grammar page #/de/grammar", "?block=<id>", "?show=history", "an explainer's exercises")) and "explainers (level or id)" in lu["description"]
          and "grammar card" not in od and "mistakes" in lu["inputSchema"]["properties"]["what"]["enum"] and set(lu["inputSchema"]["properties"]["what"]["enum"]) == set(K.CATALOGS)
          and all(x in gr for x in ("rule:<unit>/<id>", "sheet:<sheet>/<block>", "explainer:<id>")) and all(x in K.RESULTS for x in ("rule", "sheet", "explainer")),
          "the tools name the grammar addresses, look_up mistakes, and the rule's, block's and explainer's results")

    # get_unit grammar, every unit, against the content: each rule's parts as the page has them.
    exp = de.explainer_index()
    covers = {}
    for f in sorted((ROOT / "sheets").glob("*.json")) + sorted((ROOT / "sheets" / "topics").glob("*.json")):
        sh = json.loads(f.read_text(encoding="utf-8"))
        for b in sh.get("blocks") or []:
            for ref in b.get("points") or []:
                covers.setdefault(ref, set()).add(f"{sh.get('id') or sh['level'].lower()}/{b['id']}")
    errs, n_use, n_exp, n_sheet = [], 0, 0, 0
    for uid, u in units.items():
        t = call("get_unit", unit=uid, step="grammar")["text"]
        lines = t.splitlines()
        if len(t) > K.CAP or "Parts:" not in t:
            errs.append((uid, "cap"))
        for g in u["grammar"]:
            gid, ex, use = g["id"], g["exercises"], g.get("produce") or []
            head = next((x for x in lines if f" [{gid}]: its explanation" in x), "")
            exl = next((x for x in lines if x.endswith(f"?g={gid}&part=exercises")), "")
            mol = next((x for x in lines if x.endswith(f"?g={gid}&part=more")), "")
            prl = next((x for x in lines if x.endswith(f"#/de/grammar/{uid}/{gid}/practice")), "")
            want_ex = [x["id"] for x in exp.get(f"{uid}/{gid}") or []]
            got_ex = re.findall(r"\[([a-z0-9-]+)\]", head.split("See it explained:")[1].split("; cheat sheet")[0]) if "See it explained:" in head else []
            got_sh = set(head.split("; cheat sheet ")[1].split(" · ")[0].split(", ")) if "; cheat sheet " in head else set()
            n_use += bool(use) and f"+ {len(use)} Use it" in exl
            n_exp += bool(want_ex)
            n_sheet += bool(got_sh)
            if not (head.endswith(f"#/de/unit/{uid}/grammar?g={gid}") and f"Exercises: {min(len(ex), CORE_EXERCISES)} (" in exl
                    and ((f"+ {len(use)} Use it" in exl) == bool(use)) and f"More practice: {max(0, len(ex) - CORE_EXERCISES)} more of its own" in mol
                    and "not opened yet" in prl and got_ex == want_ex and got_sh == covers.get(f"{uid}/{gid}", set())):
                errs.append((uid, gid, head[-120:], exl[:80], got_sh ^ covers.get(f"{uid}/{gid}", set())))
    check(not errs and n_use >= 70 and n_exp >= 40 and n_sheet >= 120,
          f"get_unit grammar for every unit: each rule's explanation (its explainers and cheat-sheet blocks, from the content), its Exercises "
          f"(the first {CORE_EXERCISES}, its Use it tasks: {n_use} rules), More practice, its page's practice, each with its address ({errs[:2]})")
    check("80% of the step's own answered" in t and "Write 10 more's, explainers' and cheat sheets' don't move it" in t and "I think mine is right too" in t
          and "get_result rule:<unit>/<id>" in t, "…and a head on the order, the 80% mark, what moves the section, the exercises' aids, the rule's own page")
    check(f"${{g.id}}:p${{i}}" in js["unit.js"] and f"${{g.id}}:x${{i}}" in js["unit.js"] and "g.exercises.slice(0, CORE_EXERCISES)" in js["unit.js"]
          and "CORE_EXERCISES = 10" in js["common.js"] and CORE_EXERCISES == 10, "…by unit.js's own split: the first ten, Use it (p), More practice, Write 10 more (x)")

    # What the section counts, as the lookup says: the step's own, More practice's, the rule's page practice; not Write 10 more's.
    uid = next(u for u, x in units.items() if any(len(g["exercises"]) > CORE_EXERCISES and g.get("produce") for g in x["grammar"]))
    g = next(g for g in units[uid]["grammar"] if len(g["exercises"]) > CORE_EXERCISES and g.get("produce"))
    gid = g["id"]
    count = lambda: next(x for x in de.grammar_index(de.state()) if x["unit"] == uid and x["id"] == gid)["done"]
    ans = lambda key, ok, item: de.post(f"unit/{uid}/answer", {"key": key, "ok": ok, "item": item, "answer": "falsch", "expected": "richtig", "topic": g["title"]})
    for i in range(3):
        ans(f"{gid}:{i}", i != 1, f"Step {i} ___.")
    ans(f"{gid}:p0", True, "Use 0")
    ans(f"{gid}:{CORE_EXERCISES}", False, "More 0 ___.")
    n0 = count()
    (de.prog / "generated").mkdir(parents=True, exist_ok=True)
    (de.prog / "generated" / f"practice-{uid}.json").write_text(json.dumps({gid: [{"type": "gap", "prompt": f"X{i} ___.", "answers": ["a"]} for i in range(10)]}))
    ans(f"{gid}:x0", False, "Extra 0 ___.")
    ans(f"{gid}:x1", True, "Extra 1 ___.")
    check(n0 == 5 and count() == 5, f"the section counts the step's own, Use it and More practice, not Write 10 more's ({n0}, then {count()})")
    t = call("get_unit", unit=uid, step="grammar")["text"]
    exl = next(x for x in t.splitlines() if x.endswith(f"?g={gid}&part=exercises"))
    mol = next(x for x in t.splitlines() if x.endswith(f"?g={gid}&part=more"))
    check(f"3 of {CORE_EXERCISES} answered, 2 right; Use it 1 of {len(g['produce'])} answered, 1 right" in exl
          and "10 written by Write 10 more" in mol and "1 of" in mol and "Write 10 more's 2 of 10 answered, 1 right" in mol,
          f"…and get_unit says how far they got in each part ({exl[-90:]!r}; {mol[-120:]!r})")

    # The addresses: a rule's Exercises or More practice, the same card; the rest refused, naming what there is.
    title = de.meta[uid]["title"]
    r = call("open_page", href=f"#/de/unit/{uid}/grammar?g={gid}&part=more")
    pages = de.playground.session(ag.container())["pages"]
    check(not r["isError"] and f"{title} · Grammar · {g['title'][:60].strip()} · More practice" in r["text"] and pages[-1]["scope"] == f"unit:{uid}/grammar",
          f"open_page at a rule's More practice: the Grammar step's card, pointed there ({r['text'][-120:]})")
    r = call("open_page", href=f"#/de/unit/{uid}/grammar?g={gid}&part=exercises")
    check("brought forward" in r["text"] and " · Exercises" in r["text"] and len(de.playground.session(ag.container())["pages"]) == len(pages),
          "…at its Exercises: the same card, brought forward")
    for bad, has in ((f"#/de/unit/{uid}/grammar?g={gid}&part=lines", "&part=more"), (f"#/de/unit/{uid}/grammar?part=exercises", "?g=<grammar id>&part=exercises"),
                     (f"#/de/grammar/{uid}/nope", gid), ("#/de/grammar/sheets/a1/kasu/practice", "the nearest: kasus"),
                     ("#/de/grammar/sheets/a1/kasus/practice?order=best", "order=order|weak|new|random"), ("#/de/grammar/sheets/a1?block=nope", "kasus"),
                     ("#/de/grammar/cards/kein-nicht", "the nearest: kein-or-nicht")):
        r = call("open_page", href=bad)
        check(r["isError"] and has in r["text"], f"open_page refuses {bad}, saying what there is ({r['text'][:120]})")
    for h, label, key in (("#/de/grammar", "Grammar", "grammar"), ("#/de/grammar/sheets", "A1 cheat sheet", "sheet:a1"),
                          ("#/de/grammar/sheets/A1?block=kasus", "A1 cheat sheet · Nominativ, Akkusativ, Dativ", "sheet:a1"),
                          ("#/de/grammar/sheets/a1/kasus/practice?n=20&order=weak", "· Nominativ, Akkusativ, Dativ · practice", "sheet:a1"),
                          ("#/de/grammar/sheets/a1/kasus/practice?show=history", "· practice · History", "sheet:a1"),
                          ("#/de/grammar/cards", "Explainers", "explainer:")):
        r = call("open_page", href=h)
        last = de.playground.session(ag.container())["pages"]
        check(not r["isError"] and label in r["text"] and any(x["scope"] == key for x in last), f"open_page {h}: {label} ({r['text'][-90:]})")
    want = {f"/de/unit/{uid}/grammar?g={gid}&part=more": [uid, "grammar", gid, "more", None, None, None],
            f"/de/unit/{uid}/grammar?g={gid}": [uid, "grammar", gid, None, None, None, None],
            f"/de/unit/{uid}/speak?part=lines": [uid, "speak", None, None, None, "lines", None]}
    got = route_js("^\\/de\\/unit", ["#" + h for h in want])
    sh = route_js("^\\/de\\/grammar\\/sheets(?:", ["#/de/grammar/sheets/a1?block=kasus", "#/de/grammar/sheets/a1"])
    sp = route_js("^\\/de\\/grammar\\/sheets\\/([a-z0-9-]+)\\/", ["#/de/grammar/sheets/a1/kasus/practice?n=20&order=weak", "#/de/grammar/sheets/a1/kasus/practice"])
    check(got == list(want.values()) and sh == [["a1", "kasus"], ["a1", None]] and sp == [["a1", "kasus", "n=20&order=weak"], ["a1", "kasus", None]],
          f"main.js routes them as the server reads them: a rule's part, a sheet's block, a block's run ({got}, {sh}, {sp})")
    check('let tab = ctx.part === "exercises" || ctx.part === "more" ? "exercises" : "explain";' in js["unit.js"] and 'cls: "gram-more", open: openMore' in js["unit.js"]
          and "m.render(v, id, step, g, at, part || gpart, help)" in (HERE.parent.parent / "static" / "js" / "main.js").read_text(encoding="utf-8")
          and "render(view, sid, at)" in js["sheets.js"] and "(at && $(`#sh-${at}`, view))" in js["sheets.js"] and "function block(" in js["sheets.js"]
          and 'asks.get("show")' in js["sheet-practice.js"] and 'asks.get("order")' in js["sheet-practice.js"] and 'asks.get("n")' in js["sheet-practice.js"],
          "…and the pages open there: the grammar step at a rule's Exercises or More practice (its fold open), a sheet at its block, a block's run and tab")

    # A submission: by rule and part; the detail with each wrong answer's part; a block's practice by its block.
    sub = ag.handin(f"unit:{uid}/grammar")["text"]
    line = next((x for x in sub.splitlines() if f"Rule {gid}:" in x), "")
    check(f"the step's own 3, 2 right; Use it 1, 1 right; More practice 1, 0 right; Write 10 more's 2, 1 right (Write 10 more's don't count for the section)" in line,
          f"a grammar submission says each rule's parts: the step's own, Use it, More practice, Write 10 more's (gap 48) ({line!r})")
    rid = re.search(r"get_result (handin:\S+)", sub).group(1)
    det = call("get_result", id=rid)["text"]
    check('"More 0 ___.": they wrote "falsch", key "richtig"' in det and "[More practice]" in det and "[Write 10 more's]" in det and "[the step's own]" in det,
          f"…and its detail says which part each wrong answer was ({det[:200]!r})")
    sp = de.sheet_practice
    qs = [{"id": f"q{i}", "ex": {"type": "gap", "prompt": f"Ich sehe ___ Mann ({i}).", "answers": ["den"]}, "point": "a1-05/akkusativ-artikel", "added": 1, "tries": 0, "right": 0}
          for i in range(3)]
    data = sp.load("a1", "kasus")
    data["questions"] = qs
    sp.save("a1", "kasus", data)
    akk = next(x for x in units["a1-05"]["grammar"] if x["id"] == "akkusativ-artikel")
    for i, ok in ((0, False), (1, True), (0, False)):
        de.post("sheets/a1/kasus/practice/answer", {"q": f"q{i}", "ok": ok, "answer": "der", "run": 1, "item": f"Ich sehe ___ Mann ({i}).", "expected": "den", "topic": akk["title"]})
    de.post("sitting", {"what": "exercises", "n": 2, "wrong": 1, "title": "A1 cheat sheet · Nominativ, Akkusativ, Dativ", "where": "sheet:a1/kasus", "href": "#/de/grammar/sheets/a1/kasus/practice"})
    sub = ag.handin("sheet:a1")["text"]
    check("The practice of Nominativ, Akkusativ, Dativ (a1/kasus) on the cheat sheet A1 auf einen Blick: 3 exercises, 1 right" in sub,
          f"a cheat sheet's submission names each block practised (gap 47) ({sub[:300]!r})")
    rep = ag._describe({"lead": {"type": "sitting", "what": "exercises", "n": 2, "wrong": 1, "where": "sheet:a1/kasus", "title": "x", "ts": time.time()}, "rows": [], "took": []})[0]
    check(rep.startswith("Exercises, the practice of Nominativ, Akkusativ, Dativ (a1/kasus)") and ag._where_name("sheet:a1/kasus").startswith("the practice of Nominativ"),
          f"…a run that came to its end, seen in passing, by its block too ({rep[:100]!r})")
    r = call("get_result", id="sheet:a1/kasus")["text"]
    check("Bank: 3 of 100 questions" in r and '"Ich sehe ___ Mann (0).": 0 of 2 right' in r and 'they wrote "der", key "den"' in r and "not tried yet: 1" in r,
          f"get_result sheet: the block's bank, this run, the questions most often wrong with their last wrong answer ({r[:240]!r})")
    lk = call("look_up", what="cheat_sheets", id="A1")["text"]
    check("- kasus: Nominativ, Akkusativ, Dativ" in lk and "3 questions, run: 2 answered, 1 right" in lk and "15 the first time" in lk and "a review card" in lk
          and "?n=10|20|30|50" in lk, "look_up cheat_sheets with an id: what a block's practice is, each block's bank as it stands (gap 43)")

    # A rule's wrong answers wherever they were; an explainer's; what trips them up.
    fresh = {f"{uid}/{gid}": {"set": 1, "exercises": [{"type": "gap", "prompt": f"F{i} ___.", "answers": ["a"]} for i in range(20)], "answered": {}, "seen": []}}
    (de.prog / "generated" / "fresh.json").write_text(json.dumps(fresh))
    de.post(f"grammar/{uid}/{gid}/fresh/answer", {"i": 0, "ok": False, "item": "F0 ___.", "answer": "b", "expected": "a", "topic": g["title"]})
    r = call("get_result", id=f"rule:{uid}/{gid}")["text"]
    check("the step's own 3 answered, 2 right" in r and "set 1: 1 of 20 answered, 0 right" in r and "its page's practice: \"F0 ___.\"" in r
          and "Write 10 more's: \"Extra 0 ___.\"" in r and "More practice: \"More 0 ___.\"" in r and "Mistakes recorded on it" in r,
          f"get_result rule: its answers by part, and their wrong answers on it wherever they were, newest first ({r[:300]!r})")
    r = call("get_result", id="rule:a1-05/akkusativ-artikel")["text"]
    check('cheat sheet a1/kasus: "Ich sehe ___ Mann (0)."' in r, f"…a cheat sheet's question on the rule too ({r[-200:]!r})")
    de.log_answer("refresh", False, {"point": f"{uid}/{gid}", "topic": g["title"], "item": "R0 ___.", "answer": "b", "expected": "a"}, key="d:0")
    st = de.state()
    st["refresh"] = {"pts": {f"{uid}/{gid}": {"step": 0, "due": "2030-01-02", "last": 1}}}
    de.save(st)
    r = call("get_result", id=f"rule:{uid}/{gid}")["text"]
    check('the Grammar refresh: "R0 ___."' in r and "The Grammar refresh: 0 of its last 1 answers there right; due there again 2030-01-02" in r,
          f"…and a Grammar refresh's question on it, and when the rule comes back there ({r[:300]!r})")
    check(call("get_result", id=f"rule:{uid}/nope")["isError"] and gid in call("get_result", id=f"rule:{uid}/nope")["text"], "…an id it doesn't have is refused, naming the unit's rules")
    ex = next(c for c in de.explainer_list() if c["exercises"])
    de.post(f"explainers/{ex['id']}/answer", {"i": 0, "ok": False, "item": "E0", "answer": "w", "expected": "r"})
    de.post(f"explainers/{ex['id']}/answer", {"i": 1, "ok": True, "item": "E1", "answer": "r", "expected": "r"})
    r = call("get_result", id=f"explainer:{ex['id']}")["text"]
    check(f"Exercises: {ex['exercises']}; 2 answered, 1 right" in r and '"E0", they wrote "w", key "r"' in r and "E1" not in r,
          f"get_result explainer: how far they got, each one wrong now ({r[:200]!r})")
    sub = ag.handin(f"explainer:{ex['id']}")["text"]
    check(f"Exercises of the explainer {ex['title']}" in sub, "an explainer's submission is called so (not a grammar card)")
    xs = de.explainer_list()
    lx = call("look_up", what="explainers")["text"]
    one = call("look_up", what="explainers", id=ex["id"])["text"]
    lvl = call("look_up", what="explainers", level="A1")["text"]
    check(all(c["id"] in lx for c in xs) and "you can't make one here" in lx and f"{ex['id']}: " in one and "1 right" in one
          and all(f"- {c['id']}:" in lvl for c in xs if c["level"] == "A1") and call("look_up", what="explainers", id="nope")["isError"],
          f"look_up explainers: every id by level, a level's with their rules, one with its progress; you can't make one (gaps 40, 50)")
    mk = call("look_up", what="mistakes")["text"]
    check(f"[{uid}/{gid}]" in mk and f"practise #/de/grammar/{uid}/{gid}/practice" in mk and f"get_result rule:{uid}/{gid}" in mk and "#/de/grammar" in mk,
          f"look_up mistakes: what trips them up, each with where to work on it (gap 49) ({mk[:300]!r})")
    check(f"the Grammar refresh #/de/refresh asks the points of units passed again, spaced, the weak first: {de.refresh_left(de.state())} question" in mk,
          "…and the Grammar refresh's address, with what Today's line says is left of it")
    dossier = ag.coach().system_prompt()
    ms = [x for x in de.overview(de.state())["mistakes"] if x.get("kind") == "grammar"]
    check(ms and all(f"{x['topic']} [{x['unit']}/{x['point']}]" in dossier for x in ms) and "(where to work on each: look_up mistakes)" in dossier,
          "…and the dossier's mistakes carry the rule's id")

    # The pages' contexts: which rule and half on the unit step (no exercise left behind), the rule page's explainers and set,
    # an explainer over the page, the explainers' ids, a block's run; the canned question in Tandem asks for no exercises.
    check(all(x in js["unit.js"] for x in ("rule_on_screen:", "showing:", "this_rule:", "explainers: see.map((c) => `${c.title} [${c.id}]`)",
                                           'step === "grammar" && ctx.gramTab !== "exercises" ? null : exerciseContext()', "ctx.gramTab = tab;\n    pageContext.changed();"))
          and "history.replaceState(null, \"\", `#/de/unit/${id}/grammar?g=${point.id}" in js["unit.js"] and "inTandem() && inFront(body)" in js["unit.js"],
          "the Grammar step's context: the rule and the half on screen, how far on it and on the step, its explainers; its exercise only on Exercises (gap 46)")
    check("practice_set: set()" in js["grammar.js"] and "explainers: related.map((c) => `${c.title} [${c.id}]`)" in js["grammar.js"] and 'video: "yes' in js["grammar.js"]
          and 'Explain it simply with examples${inTandem() ? "." : ", then give me 3 quick sentences to try."}' in js["grammar.js"],
          "a rule page's context: its explainers, its video, its practice set; in Tandem its Ask Claude asks for no sentences to try (gaps 56, 57)")
    check("pageContext.over({ explainer_open:" in js["explainers.js"] and "pageContext.over(null);" in js["explainers.js"] and "contextOver ? { ...c, context: { ...(c.context || {}), ...contextOver } }" in core_js
          and "(ids: look_up explainers)" in js["explainers.js"] and "[${c.id}] (${c.level})" not in js["explainers.js"] and 'exercises: $("#gp-count", view)?.textContent' in js["explainers.js"]
          and "${inTandem() ? \"\" : \" Ask Claude for one on anything you're stuck on.\"}" in js["explainers.js"],
          "an explainer played over the page is in the context while open; the list's ids, one's exercises done; no 'Ask Claude for one' in Tandem (gaps 50, 52, 56)")
    check('sitting: { title: `${topic ? d.sheet : `${L} cheat sheet`} · ${title}`' in js["sheet-practice.js"] and "run: `${size ?" in js["sheet-practice.js"]
          and "showing: `its ${tab" in js["sheet-practice.js"], "a block's practice names its block in a run's end, and its context says the run and the tab (gaps 47, 55)")


def read_listen_area(tmp, A, day):
    """A unit's Read & listen step, Sounds, the Real German step, Listen & read and the podcast as the teacher knows them
    (R44, the read-listen area's gaps 58-76): get_unit for every unit against the content (the text and its questions,
    Sounds only where the unit has it, the real items and podcast lessons); the addresses (the text hidden to listen
    first, Real German, Listen & read prepared or at the podcast) and the pages that read them; what is recorded and
    reaches the teacher (Sounds' takes, the words looked up and added in a text, a real item with its note, taken back
    too, a text's score after a re-check, a new text) in a short line with its id, and the detail to look up; reminders
    on listening, Sounds and Real German; the planner's unit steps; the prompt corrected in place."""
    import tandem_know as K
    de = api(tmp / "rl1")
    ag = de.agentic
    de.post("ag/enter", {})
    call = lambda name, **i: ag.tool(name, i)
    units = {uid: de.unit(uid) for uid in de.order if de.unit(uid)}
    st0 = de.state()

    # get_unit, every unit: what the page shows, from the unit and podcast.json.
    errs = []
    for uid, u in units.items():
        k = K.K(ag, uid)
        t = u.get("text") or {}
        rd = K.STEPS["read"](k)
        qs = t.get("questions") or []
        if [x["id"] for x in rd["parts"]] != ["text", "listen", "questions"] or f"{len(qs)} question" not in rd["parts"][2]["what"] \
                or rd["parts"][1]["href"] != f"#/de/unit/{uid}/read?part=listen" or (t.get("title") or "")[:40] not in rd["parts"][0]["name"]:
            errs.append((uid, "read"))
        if bool(u.get("sounds")) != ("sounds" in K.steps_of(de, uid)):
            errs.append((uid, "sounds step"))
        if u.get("sounds") and f"{len(u['sounds']['items'])} items" not in K.STEPS["sounds"](k)["parts"][1]["what"]:
            errs.append((uid, "sounds items"))
        pod = de.podcast_for(st0, uid)["lessons"]
        real = K.STEPS["real"](k)
        if [x["id"] for x in real["parts"]] != [x["url"] for x in u.get("real") or []] + [x["id"] for x in pod] \
                or ("real" in K.steps_of(de, uid)) != bool(u.get("real") or pod) or any(x.get("task", "")[:60] not in p_["what"] for x, p_ in zip(u.get("real") or [], real["parts"])):
            errs.append((uid, "real"))
    check(not errs and len(units) > 50, f"get_unit read, sounds and real, for every unit: the text's questions and its Listen first address, Sounds "
          f"only where the unit has it with its items, each real item with its task and each podcast lesson of the unit, in the page's order ({errs[:3]})")
    sounds_units = [u for u, x in units.items() if x.get("sounds")]
    check(len({de.meta[u]["level"] for u in sounds_units}) >= 4 and any(de.meta[u]["level"] == "A2" for u in units if u not in sounds_units),
          "…Sounds is in units of every kind of level and missing from some A2 ones (no level rule: the lookup says per unit)")
    rd = call("get_unit", unit=UID, step="read")["text"]
    check(all(x in rd for x in ("Play all", "Listen only", "English", "Add to my cards", "whatever the score", "I think mine is right too", f"get_result read:{UID}"))
          and len(rd) <= K.CAP, "get_unit read says what the step has: the voice, Listen only, English, word lookup, when it is done, how it reaches the teacher")
    so = call("get_unit", unit=next(u for u in sounds_units), step="sounds")["text"]
    check(all(x in so for x in ("no section of its own", "you can't mark it done", "microphone", "Whisper", "Mark as done", "Submit")),
          "get_unit sounds: not a section, said into the microphone and checked by Whisper, needs speech recognition, how it reaches the teacher")
    re_ = call("get_unit", unit=UID, step="real")["text"]
    check(all(x in re_ for x in ("Mark done", "note", "their word", "a short card on its task", "podcast")), "get_unit real: Mark done with minutes and a note, their own word, follow up with a card")

    # The addresses, and the pages that read them.
    title = de.meta[UID]["title"]
    r = call("open_page", href=f"#/de/unit/{UID}/read?part=listen")
    check(not r["isError"] and f"{title} · Read & listen · Listen first" in r["text"], f"open_page opens the text hidden, to listen first ({r['text'][:90]})")
    check(call("open_page", href=f"#/de/unit/{UID}/read?part=nope")["isError"] and call("open_page", href=f"#/de/unit/{UID}/real")["isError"] is False,
          "…another part is refused; the Real German step opens")
    no_sounds = next(u for u in units if u not in sounds_units)
    check(call("open_page", href=f"#/de/unit/{no_sounds}/sounds")["isError"], "…a Sounds step the unit doesn't have is refused")
    for h, want in ((f"#/de/input?kind=listen&level=A1&topic=Im%20Caf%C3%A9", "Listen & read · a new dialogue · A1 · Im Café"),
                    ("#/de/input?kind=read", "Listen & read · a new story"), ("#/de/input?show=podcast&season=2", "Listen & read · the podcast · season 2"),
                    ("#/de/input?show=podcast", "Listen & read · the podcast")):
        r = call("open_page", href=h)
        check(not r["isError"] and want in r["text"], f"open_page {h}: {want} ({r['text'][:100]})")
    for h in ("#/de/input?kind=write", "#/de/input?kind=read&level=D1", "#/de/input?show=podcast&season=9", "#/de/input?kind=read&go=1",
              "#/de/input?kind=read&topic=" + "x" * 81):
        check(call("open_page", href=h)["isError"], f"…{h[:50]} is refused")
    check(A.page_key("#/de/input?kind=listen&level=A1") == "input" and A.page_key(f"#/de/unit/{UID}/read?part=listen") == f"unit:{UID}/read",
          "…each stays its page's card (Listen & read's, the Read & listen step's)")
    main = (HERE.parent.parent / "static" / "js" / "main.js").read_text(encoding="utf-8")
    unit_js = (HERE.parent / "static" / "js" / "unit.js").read_text(encoding="utf-8")
    inp = (HERE.parent / "static" / "js" / "input.js").read_text(encoding="utf-8")
    check("route(/^\\/de\\/input(?:\\/([\\w-]+))?(?:\\?(.*))?$/" in main and "m.render(v, id, q || \"\")" in main
          and 'hideText = ctx.part === "listen"' in unit_js and "new URLSearchParams(q" in inp and 'ask.show === "podcast"' in inp
          and "$(\".page-head\", view).after($(\"#pod\", view))" in inp and "focus({ preventScroll: true })" in inp and "job(\"reader\"" in inp,
          "…the pages read them: the text starts hidden; Listen & read fills the form in and marks its button (the learner presses it), or "
          "puts the podcast first at its season without scrolling")

    # Sounds: each take recorded, submitted with the step's card, in passing, and looked up item by item.
    su = sounds_units[0]
    items = units[su]["sounds"]["items"]
    for i, ok, heard in ((0, True, items[0]["de"]), (1, False, "falsch"), (1, False, "noch falsch"), (2, False, "")):
        de.post(f"unit/{su}/sounds/answer", {"i": i, "ok": ok, "answer": heard})
    check(raises(lambda: de.post(f"unit/{su}/sounds/answer", {"i": len(items), "ok": True}), ValueError)
          and raises(lambda: de.post(f"unit/{no_sounds}/sounds/answer", {"i": 0, "ok": True}), LookupError), "Sounds' takes: an item the step hasn't, or a unit without Sounds, refused")
    rows = [json.loads(x) for x in (de.prog / "answers.jsonl").read_text().splitlines()]
    check(rows[1] == {**rows[1], "where": f"sounds:{su}", "ok": False, "key": "1", "item": items[1]["de"], "answer": "falsch", "expected": items[1]["de"]},
          f"…each take in answers.jsonl, where sounds:<unit>: the item, what Whisper heard, matched or not ({rows[1]})")
    pas = ag._passing(ag._work(0)[0], ag.data())
    check(f"4 takes on the Sounds step of {de.meta[su]['title']}" in pas and "3 not heard as written" in pas, f"…in passing, summed up ({pas[:160]})")
    peek = ag.handin(f"unit:{su}/sounds", peek=True)
    sub = ag.handin(f"unit:{su}/sounds")
    check(peek["label"] == "3 items said" and f"4 takes on 3 of {len(items)} items, 1 heard as written" in sub["text"]
          and f"not matched: \"{items[1]['de']}\"" in sub["text"] and "heard as \"" not in sub["text"] and f"get_result sounds:{su}" in sub["text"] and sub["receipts"][0]["what"] == "Sounds",
          f"…submitted with the step's card: items said and matched, what was heard where it wasn't, its id ({sub['text'][:300]})")
    res = call("get_result", id=f"sounds:{su}")["text"]
    check(f"1. \"{items[0]['de']}\": matched" in res and "\"falsch\", \"noch falsch\"" in res and "(nothing caught)" in res and f"{len(items)}. " in res,
          f"…get_result sounds: every item with what was heard ({res[:200]})")
    check(A.STEP_MARKS["sounds"] == "half of its items said" and "tried.add(i)" in unit_js and "tried.size >= Math.ceil(s.items.length / 2)" in unit_js
          and "de(`unit/${ctx.id}/sounds/answer`" in unit_js and "heard as" in unit_js[unit_js.find("function sounds("):unit_js.find("function speakStep(")],
          "…the page sends each take, marks half the items said (not takes), and its context says what was heard")

    # Read & listen: the words looked up and added, the score after a re-check, each question to look up.
    fake = __import__("claude_json").ask
    fake.answer = {"de": "die Lehrerin", "en": "teacher"}
    de._do_explain_word({"word": "Lehrerin", "sentence": "Ich bin Ihre Lehrerin.", "where": f"read:{UID}"})
    de._do_explain_word({"word": "Haus", "sentence": "x", "where": "elsewhere"})
    de.post("cards/add", {"cards": [{"kind": "word", "de": "wohnen", "en": "to live", "unit": UID}], "where": f"read:{UID}"})
    log = [json.loads(x) for x in (de.prog / "log.jsonl").read_text().splitlines()]
    check([r for r in log if r["type"] == "lookup"] == [{**[r for r in log if r["type"] == "lookup"][0], "detail": "die Lehrerin", "where": f"read:{UID}"}]
          and log[-1]["type"] == "cards" and log[-1]["where"] == f"read:{UID}", "a word looked up in a text, and one added from it, are kept with the text (a lookup elsewhere isn't)")
    qs = units[UID]["text"]["questions"]
    for i in range(len(qs)):
        de.post(f"unit/{UID}/read/answer", {"i": i, "ok": i != 0, "item": qs[i]["prompt"], "answer": "x"})
    de.post(f"unit/{UID}/step", {"step": "read", "right": len(qs) - 1, "n": len(qs), "end": True})
    n_log = len((de.prog / "log.jsonl").read_text().splitlines())
    de.post(f"unit/{UID}/read/answer", {"i": 0, "ok": True, "judged": True})
    de.post(f"unit/{UID}/step", {"step": "read", "right": len(qs), "n": len(qs), "recount": True})
    check(de.state()["units"][UID]["read"]["right"] == len(qs) and len((de.prog / "log.jsonl").read_text().splitlines()) == n_log,
          "a re-check after the text's end: its score follows, with no second step line")
    check("recount: true" in unit_js and "`read:${id}`" in unit_js and "where }" in unit_js and "`input:${r.id}`" in inp
          and "looked_up" in unit_js and "Listen only is on: the text is hidden" in unit_js, "…the pages send it: the re-check, where a word was looked up; the text's context says Listen only and the words")
    sub = ag.handin(f"unit:{UID}/read")
    check(f"{len(qs)} of {len(qs)} questions right" in sub["text"] and "looked up in the text: die Lehrerin" in sub["text"] and "added wohnen" in sub["text"],
          f"…submitted with the text: the score now, the words looked up and added ({sub['text'][:300]})")
    res = call("get_result", id=f"read:{UID}")["text"]
    check(f"1. \"{qs[0]['prompt'][:40]}" in res and "re-check" in res and "die Lehrerin" in res and f"key \"{K.q_key(qs[1])[:30]}" in res,
          f"…get_result read: each question with the key and their answer, the words ({res[:200]})")
    rd = call("get_unit", unit=UID, step="read")["text"]
    check("die Lehrerin" in rd and f"{len(qs)} of {len(qs)} answered, {len(qs)} right" in rd, "…and get_unit read says how far they got")

    # Real German: an item marked done with their note, one taken back, a podcast lesson; Done today unchanged.
    reals = units[UID]["real"]
    de.post(f"unit/{UID}/real", {"url": reals[0]["url"], "minutes": 12, "note": "Tschüss ist informell"})
    de.post(f"unit/{UID}/real", {"url": reals[1]["url"], "minutes": 10})
    de.post(f"unit/{UID}/real", {"url": reals[1]["url"], "undo": True})
    lesson = de.podcast_for(de.state(), UID)["lessons"][0]
    de.post("podcast/listened", {"id": lesson["id"], "unit": UID})
    de.post("podcast/listened", {"id": lesson["id"], "unit": UID, "undo": True})
    de.post("podcast/listened", {"id": lesson["id"], "unit": UID})
    log = [json.loads(x) for x in (de.prog / "log.jsonl").read_text().splitlines() if '"input"' in x]
    check(log[0].get("real") == reals[0]["url"] and log[0].get("note") == "Tschüss ist informell" and log[2].get("undo") and log[4].get("undo") and log[4].get("pod") == lesson["id"],
          "Real German: the line names the item and keeps their note; Undo and a lesson un-ticked write a line too")
    done = de.done_today(de.state(), de.cards())
    check(not any("taken back" in str(r.get("detail")) for r in done["rows"]) and any(reals[0]["title"] in str(r.get("detail")) for r in done["rows"]),
          "…which the manual course's Done today leaves out (the item done is there as before)")
    sub = ag.handin(f"unit:{UID}/real")
    lines = [x for x in sub["text"].splitlines() if x.startswith("- ")]
    check(any(f"\"{reals[0]['title']}\"" in x and "marked done by them, 12 min" in x and "their note: \"Tschüss ist informell\"" in x and f"get_result real:{UID}" in x for x in lines)
          and any("Taken back as not done after all" in x and reals[1]["title"] in x for x in lines)
          and sum("Podcast lesson heard (their word)" in x for x in lines) == 1 and sub["receipts"][0]["what"] == "Real German",
          f"…submitted: each item once, with their note and its id; one taken back said so; the lesson heard once ({lines[:4]})")
    res = call("get_result", id=f"real:{UID}")["text"]
    check(reals[0]["task"][:60] in res and "Tschüss ist informell" in res and "with no result" in res, "…get_result real: each item's task and their note")
    check(call("get_result", id="real:zz-01")["isError"] and call("get_result", id=f"sounds:{no_sounds}")["isError"], "…an id the course doesn't have, refused")

    # Listen & read: a new text, its questions, the hub's own submissions; the catalog with each text and the podcast.
    fake.answer = {"title": "Im Park", "lines": [{"de": "Hallo.", "en": "Hello."}], "glossary": [{"de": "der Park", "en": "park"}],
                   "questions": [{"prompt": "Wo?", "options": ["Park", "Haus"], "answer": 0}, {"prompt": "Wer?", "options": ["Anna", "Ben"], "answer": 1}]}
    rec = de._do_reader({"kind": "listen", "level": "A1", "topic": "Im Park"})
    check(json.loads((de.prog / "log.jsonl").read_text().splitlines()[-1]) == {**json.loads((de.prog / "log.jsonl").read_text().splitlines()[-1]), "type": "reader", "id": rec["id"]}
          and "a new Listen & read text written for them, \"Im Park\"" in ag._passing(ag._work(time.time() - 5)[0], ag.data()), "a new text: a line, seen in passing")
    de.post(f"reader/{rec['id']}/answer", {"i": 0, "ok": False, "item": "Wo?", "answer": "Haus"})
    lu = call("look_up", what="readers")["text"]
    check(all(x in lu for x in (rec["id"], "1 answered, 0 right", "Season 1 (mostly A1)", "#/de/input?kind=listen", "#/de/input?show=podcast", "Real German at"))
          and len(lu) <= K.CAP, f"look_up readers: the page's four parts, each text with how far they got, the podcast by season, the addresses ({lu[:160]})")
    res = call("get_result", id=f"reader:{rec['id']}")["text"]
    check("listening dialogue" in res and "1. \"Wo?\" (key \"Park\"): wrong: they answered \"Haus\"" in res and "2. \"Wer?\" (key \"Ben\"): not answered" in res,
          f"…get_result reader: each question with the key and their answer ({res[:200]})")
    de.post("time", {"kind": "input", "minutes": 20, "what": "Nicos Weg (DW)"})
    sub = ag.handin("input")
    check("Time logged on Listen & read (their word): Nicos Weg (DW), 20 min" in sub["text"], "…time logged there: their word, said so")
    t0 = time.time() - 0.5
    logged = de.post("time", {"kind": "input", "minutes": 10, "what": "Easy German"})[1]["saved"]
    de.post("time", {"undo": logged["id"]})
    sw, seen, sub = ag.stage_work("input"), ag._passing(ag._work(t0)[0], ag.data()), ag.handin("input")["text"]
    check(all("Easy German" in x and "taken back" in x.lower() and "Easy German, 10 min" not in x for x in (sw, seen, sub)),
          f"…time logged then taken back reads only \"taken back\": the panel line, in passing, the submission ({sw!r}; {seen[-200:]!r}; {sub!r})")

    # Reminders: their next listening, a target on Sounds or Real German, noted with what they did there.
    r = ag.apply_plan([{"op": "remind", "text": "Ask what they heard", "when": {"activity": "input"}},
                       {"op": "remind", "text": "Sounds again", "in_days": 3, "target": {"unit": su, "section": "sounds"}},
                       {"op": "remind", "text": "Real German", "in_days": 3, "target": {"unit": UID, "section": "real"}},
                       {"op": "remind", "text": "No sounds", "in_days": 3, "target": {"unit": no_sounds, "section": "sounds"}}])
    check(len(r["applied"]) == 3 and r["refused"] and r["refused"][0]["i"] == 3, f"a reminder on their next listening, on Sounds or Real German where the unit has it ({r['refused']})")
    act = next(x for x in ag.data()["timeline"] if x["text"] == "Ask what they heard")
    de.post(f"unit/{UID}/real", {"url": reals[2]["url"], "minutes": 5})
    ag.sweep()
    tl = {x["text"]: x for x in ag.data()["timeline"]}
    check(tl["Ask what they heard"]["status"] == "due" and any("Real German" in n["text"] and reals[2]["title"] in n["text"] for n in tl["Real German"].get("notes") or []),
          f"…it fires on a Real German item, and the item is noted on the reminder about it ({tl['Real German'].get('notes')})")
    check("input" in A.ACTIVITIES and "input" in str(A._WHEN) and "sounds" in A._TARGET["properties"]["section"]["enum"], "…the tools' schemas say so")

    # The planner sees the current unit's steps, Sounds and Real German included.
    pp = ag._planner_prompt(day.d.isoformat(), ag.sweep())
    check("THE CURRENT UNIT'S STEPS" in pp and f"- real: " in pp and "sounds where it has them" in A.PLAN_SYSTEM and "Sounds step" in A.PLAN_SYSTEM,
          "the daily planner: the current unit's steps (get_unit's overview) and what Sounds and Real German are for")

    # The prompt, corrected in place; the manual tutor's too.
    import deutsch
    prompt = A.AG_PROMPT.replace("{course_map}", A.course_map())
    check("A1-A2)" not in deutsch.TUTOR_PROMPT.split("How the course measures")[0] and "sounds in some units" in deutsch.TUTOR_PROMPT
          and "Sounds (some units; no section)" in A.COURSE_MAP["read-listen"] and "done is their word" in A.COURSE_MAP["read-listen"],
          "Sounds is said to be in some units, not A1-A2; Real German is their own word")
    check("text, Sounds, Speak drills or Real German" in prompt and "podcast.json, resources.json" in prompt and "readers/" in prompt
          and "Real German items and podcast lessons or time logged" in next(t for t in A.TOOLS if t["name"] == "open_page")["description"]
          and "sounds:<unit>" in next(t for t in A.TOOLS if t["name"] == "get_result")["description"],
          "…what reaches the teacher with Submit names Sounds and Real German; the files it may read name the podcast and its texts")
    dj = (HERE.parent / "static" / "js" / "dict.js").read_text(encoding="utf-8")
    check("pageContext.set(" in dj and "the Dictionary" in dj, "the Dictionary tells the teacher the word on screen")


def write_area(tmp, A, day):
    old = day.d
    day.d = dt.date.today()  # (texts are dated by the clock: the Write card's texts of the day are today's)
    try:
        _write_area(tmp, A, day)
    finally:
        day.d = old


def _write_area(tmp, A, day):
    """A unit's Write step, the Write page and Test out's text as the teacher knows them (R44, the write area's gaps
    77-96): the exam's writing tasks as content the page and the lookups share; get_unit write and testout for every unit
    against its content; the addresses (a unit's task as its Write step, free writing, an exam task, a Prüfung's or a
    practice test's Schreiben, a past text to write again) and the page that reads them; what a text keeps and how it
    reaches the teacher (what it was for, its length, criteria and corrections, a rewrite, Test out's score, what a Prüfung
    or a practice test counted it as) in a short line with its id, and the detail to look up; the Write card's texts;
    a reminder's note; the prompt corrected in place."""
    import tandem_know as K
    import deutsch
    import subprocess
    de = api(tmp / "wr1")
    ag = de.agentic
    de.post("ag/enter", {})
    call = lambda name, **i: ag.tool(name, i)
    fake = __import__("claude_json").ask
    units = {uid: de.unit(uid) for uid in de.order if de.unit(uid)}
    lj = HERE.parent / "static" / "js"
    wj, uj = (lj / "write.js").read_text(encoding="utf-8"), (lj / "unit.js").read_text(encoding="utf-8")
    title = de.meta[UID]["title"]

    # The exam's writing tasks (85): content, served to the page, the same list the lookups read.
    ex = de.writing_tasks()
    check(set(ex["tasks"]) == {"A1", "A2", "B1", "B2", "C1"} and set(ex["minutes"]) == set(ex["tasks"])
          and all(t.get("label") and t.get("task_de") and t.get("task_en") and t.get("points") and isinstance(t.get("min_words"), int) for ts in ex["tasks"].values() for t in ts)
          and de.get("writing/tasks", {}) == (200, ex) and "const FREE = {" not in wj and "de(\"writing/tasks\")" in wj,
          "the exam's writing tasks are content (exams/schreiben.json), served to the Write page, which no longer holds its own copy")

    # get_unit write and testout, every unit (91, 81): the task as the unit has it, the words it asks and counts from.
    errs = []
    for uid, u in units.items():
        k = K.K(ag, uid)
        w = u.get("write") or {}
        if "write" not in K.steps_of(de, uid):
            errs.append((uid, "no write step"))
            continue
        p0 = K.STEPS["write"](k)["parts"][0]
        if p0["id"] != "task" or K._clean(w.get("task_de"), 200)[:40] not in p0["what"] or K._clean(w.get("task_en"), 160)[:40] not in p0["what"] \
                or f"asks about {w['min_words']} words, counts from {de.write_min(w['min_words'])}" not in p0["what"] \
                or any(K._clean(p, 60) not in p0["what"] for p in w.get("points") or []) or p0["href"] != f"#/de/unit/{uid}/write":
            errs.append((uid, "write"))
        t = K.STEPS["testout"](k)["parts"]
        if [x["id"] for x in t] != ["check", "speak", "write"] or t[2]["href"] != f"#/de/unit/{uid}/testout?part=write" \
                or f"at least {de.write_min(w.get('min_words'))} words" not in t[2]["what"]:
            errs.append((uid, "testout"))
    check(not errs and len(units) > 50, f"get_unit write and testout, for every unit: the task (German, English, points), the words it asks and "
          f"counts from, its address; Test out's three parts, its text with its own address ({errs[:3]})")
    gw = call("get_unit", unit=UID, step="write")["text"]
    check(all(x in gw for x in ("no Submit", "model answer one level up", "review cards", "Check again", "half the task's", "Other mistakes don't lower it",
                                "never free writing", "?rewrite=1")) and len(gw) <= K.CAP,
          f"…get_unit write says what the feedback shows, what counts for the section and how, and that the step keeps the text ({gw[:120]!r})")

    # What a text keeps and how it reaches the teacher (77, 80, 83, 92).
    t0 = time.time() - 1
    remind_id = ag.apply_plan([{"op": "remind", "text": "Their text again", "in_days": 3, "target": {"unit": UID, "section": "write"}}])["applied"][0]["id"]
    w = units[UID]["write"]
    g0 = units[UID]["grammar"][0]["id"]
    fake.answer = {"corrected": "Ich komme aus Berlin.", "band": 1.5, "summary": "Gut.", "next_focus": "Verbendungen", "model_text": "Hallo! Ich heiße Tom.",
                   "scores": {"task": 3, "coherence": 2, "vocabulary": 3, "structures": 2}, "upgrades": [{"de": "Ich freue mich", "en": "I'm glad"}],
                   "errors": [{"wrong": "Ich bin aus", "right": "Ich komme aus", "why": "kommen aus", "topic": "Verben", "point": g0, "level": "A1"},
                              {"wrong": "in Hamburg wohne", "right": "wohne in Hamburg", "why": "Verb zweite", "topic": "Wortstellung", "level": "A1"}]}
    text = "Hallo! Ich bin aus Berlin. Ich in Hamburg wohne. Ich bin Student und ich lerne Deutsch. Tschüss!"
    task = {"unit": UID, "level": "A1", "task": f"{w['task_de']} ({w['task_en']})", "points": w["points"], "task_de": w["task_de"], "task_en": w["task_en"],
            "min_words": w["min_words"], "minutes": 4, "active": 200}
    rec = de._do_write({**task, "text": text})
    de.post(f"unit/{UID}/step", {"step": "write", "end": True})
    kept = json.loads((de.prog / "writing" / f"{rec['id']}.json").read_text())
    check(kept.get("kind") == "unit" and kept.get("task_de") == w["task_de"] and kept.get("min_words") == w["min_words"] and kept.get("points") == w["points"],
          "a text keeps what it was written for: the kind of task and the task itself")
    rep = ag.report(t0)
    line = next((x for x in rep["text"].splitlines() if x.startswith("- Writing")), "")
    check(line.startswith(f"- Writing, the writing task of {title} ({UID}): {rec['words']} words (the task asks {w['min_words']}), level shown A1+, "
                          "criteria task 3/4, coherence 2/4, vocabulary 3/4, structures 2/4, 2 corrections (Verben, Wortstellung)")
          and "the write step is done" in line and line.endswith(f"(details: get_result write:{rec['id']})") and len(line) < 400
          and rep["receipts"][0]["what"] == "Writing task" and rep["receipts"][0]["title"] == title,
          f"a text's report: what it was for, its length against the task's, the level and the criteria, its corrections by point, its id (77) ({line!r})")
    fake.answer = {**fake.answer, "errors": fake.answer["errors"][1:], "scores": {"task": 4, "coherence": 3, "vocabulary": 3, "structures": 3}}
    time.sleep(1.1)  # (a text's id is the second it was marked in)
    t1 = time.time() - 0.5
    rec2 = de._do_write({**task, "text": text.replace("Ich bin aus", "Ich komme aus"), "rewrite_of": rec["id"]})
    rep = ag.report(t1)["text"]
    check(json.loads((de.prog / "writing" / f"{rec2['id']}.json").read_text()).get("rewrite_of") == rec["id"] and f"a rewrite of write:{rec['id']} (2 corrections then, 1 now)" in rep,
          f"…a rewrite says so, with its corrections before and after (92) ({rep[:200]!r})")
    res = call("get_result", id=f"write:{rec2['id']}")["text"]
    check(all(x in res for x in (f"A rewrite of write:{rec['id']}", "put right: \"Ich bin aus\" → \"Ich komme aus\"", "still there: \"in Hamburg wohne\"",
                                 "For the unit's write section:", "The model answer they were shown", "Task: ", "?rewrite=1", ": Verb zweite")),
          f"…get_result write: the task, the section's score, each correction with why, what a rewrite put right, the model answer ({res[:200]!r})")
    time.sleep(1.1)
    check(raises(lambda: de._do_write({**task, "text": "x", "rewrite_of": "../etc"})) is None and "rewrite_of" not in json.loads(sorted((de.prog / "writing").glob("*.json"))[-1].read_text()),
          "…a rewrite_of that is no text of theirs isn't kept")
    for f in sorted((de.prog / "writing").glob("*.json"))[2:]:  # (that last one, written for nothing, goes)
        f.unlink()

    # Free writing, an exam-style task, a Prüfung's Schreiben, a practice test's: each named for what it was (83).
    time.sleep(1.1)
    t2 = time.time() - 0.5
    free = de._do_write({"kind": "free", "level": "A1", "task": "Freies Schreiben (Write about anything)", "task_de": "Freies Schreiben", "text": "Heute ist es kalt. Ich trinke Tee."})
    rep = next((x for x in ag.report(t2)["text"].splitlines() if x.startswith("- Writing")), "")
    check(rep.startswith("- Writing, free writing: 7 words") and "on this unit's grammar" not in rep and f"get_result write:{free['id']}" in rep, f"…free writing, said so ({rep[:160]!r})")
    b1 = ex["tasks"]["B1"][1]
    time.sleep(1.1)
    t3 = time.time() - 0.5
    pr = de._do_write({"kind": "pruefung", "level": "B1", "label": b1["label"], "task": b1["task_de"], "task_de": b1["task_de"], "task_en": b1["task_en"],
                       "min_words": b1["min_words"], "text": "Ich finde, Kinder brauchen kein Smartphone."})
    de.post("level/B1/part", {"part": "schreiben", "score": 0.69})
    rep = ag.report(t3)
    check(f"- Writing, the B1 Prüfung's Schreiben, \"{b1['label']}\" (it counts for the Prüfung): 6 words (the task asks 80)" in rep["text"]
          and "it counted as the B1 Prüfung's Schreiben: 69% (the best is kept; 60% passes)" in rep["text"] and len(rep["receipts"]) == 1,
          f"…a Prüfung's Schreiben, with what it counted as (83) ({rep['text'][:260]!r})")
    old_tests = os.environ.get("ESZETT_TESTS")
    os.environ["ESZETT_TESTS"] = str(tmp / "wr-tests")
    try:
        pack = {"format": "language-hub/test@1", "id": "write-b1", "title": "Schreiben B1", "exam": "telc Deutsch B1", "level": "B1",
                "parts": [{"id": "schreiben", "part": "schreiben", "title": "Schriftlicher Ausdruck", "minutes": 60, "tasks": [
                    {"title": "Brief", "instructions": "Antworten Sie.", "points": ["Dank", "Termin"], "task_en": "Reply."},
                    {"title": "Forum", "instructions": "Schreiben Sie Ihre Meinung.", "points": ["Meinung", "Gründe"], "task_en": "Your opinion."}]}]}
        check(de.post("tests/upload", {"name": "w.json", "text": json.dumps(pack)})[0] == 200, "(a practice test with a Schreiben of two tasks)")
        time.sleep(1.1)
        t4 = time.time() - 0.5
        tx = de._do_write({"kind": "test", "level": "B1", "label": "Brief", "title": "Schreiben B1: Brief", "task": "Antworten Sie. (Reply.)", "text": "Danke für den Brief."})
        de.post("tests/write-b1/schreiben/result", {"score": 0.5, "record": tx["id"], "task": 0})
        rep = ag.report(t4)
        check("- Writing, a practice test's Schreiben, B1 \"Brief\"" in rep["text"] and "practice test Schreiben B1, its part Schriftlicher Ausdruck: 25%" in rep["text"]
              and "it counted as the B1 Prüfung's Schreiben: 25%" in rep["text"] and len(rep["receipts"]) == 1,
              f"…a practice test's Schreiben, with the part's score and what it counts for (83) ({rep['text'][:300]!r})")
        # (a practice test's task starts its clock as it opens: its address becomes the test at that part, Start ready, problem 17)
        for h in ("#/de/write?test=write-b1&part=schreiben", "#/de/write?test=write-b1&part=schreiben&task=2"):
            r = call("open_page", href=h)
            href = next((p["href"] for p in ag.day_cards()["pages"] if p["scope"] == "tests:write-b1"), None)
            check(not r["isError"] and "Practice test · Schreiben B1 · Schriftlicher Ausdruck" in r["text"] and href == "#/de/tests/write-b1?part=schreiben",
                  f"open_page {h}: the test at its Schreiben, never the task with its clock running ({r['text'][:120]}, {href})")
        for h in ("#/de/write?test=write-b1&part=lesen", "#/de/write?test=write-b1&part=schreiben&task=3", "#/de/write?test=nope&part=schreiben"):
            check(call("open_page", href=h)["isError"], f"…{h} is refused")
    finally:
        if old_tests is None:
            os.environ.pop("ESZETT_TESTS", None)
        else:
            os.environ["ESZETT_TESTS"] = old_tests

    # Test out's text (80): its report says Test out, its score against its bar, passed or not, and why.
    time.sleep(1.1)
    t5 = time.time() - 0.5
    to = de._do_write({**task, "testout": True, "min_words": de.write_min(w["min_words"]), "text": "Ich komme aus Berlin."})
    log = json.loads((de.prog / "log.jsonl").read_text().splitlines()[-1])
    rep = ag.report(t5)
    check(log.get("testout") is True and log.get("ok") is False and isinstance(log.get("score"), (int, float)) and "clear" in json.loads((de.prog / "writing" / f"{to['id']}.json").read_text())
          and f"- Writing, Test out's short text, {title} ({UID}): 4 words" in rep["text"] and f"Test out's text: 0% of 70%, too short (it needs {de.write_min(w['min_words'])} words)" in rep["text"]
          and rep["receipts"][0]["what"] == "Test out" and rep["receipts"][0]["score"] == 0,
          f"…Test out's text: the log line and the record keep its score; the report says Test out, its score against its bar and why ({rep['text'][:260]!r})")
    gt = call("get_unit", unit=UID, step="testout")["text"]
    check(f"A short text: the unit's writing task, at least {de.write_min(w['min_words'])} words" in gt and f"too short, 0% (get_result write:{to['id']})" in gt
          and f"#/de/unit/{UID}/testout?part=write" in gt and "Review as known" in gt, f"…get_unit testout: each part, how it went, the text's own address ({gt[:200]!r})")
    check("step === \"write\" || step === \"testout\" ? writingContext()" in uj and "The learner finished Test out's short text" in uj
          and "ctx.part === \"write\") $(\"#to-write\", body)?.click()" in uj,
          "…the Test out page sends the text and its feedback, then how that part went; ?part=write opens the text")

    # The addresses (78, 84, 79): each checked, each still the Write page's one card (or the unit's Write step's).
    last = de.order[-1]
    r = call("open_page", href=f"#/de/write?unit={last}")
    sid = ag.container()
    pages = de.playground.session(sid).get("pages") or []
    check(not r["isError"] and r["text"].split(". They haven't")[0].endswith(f"{de.meta[last]['title']} · Write")
          and any(p["href"] == f"#/de/unit/{last}/write" for p in pages) and not any(p["href"].startswith("#/de/write?unit") for p in pages),
          f"?unit= opens the unit's Write step, its card (which keeps the text), for a unit not started too (78) ({r['text'][:100]})")
    mine = ex["tasks"].get(de.learner_level(de.state(), de.current_unit(de.state()))[0]) or ex["tasks"]["A1"]
    for h, want in (("#/de/write?free=1", "Write · Free writing"), ("#/de/write?exam=1", f"Write · {mine[0]['label']} (practice)"),
                    ("#/de/write?level=B1", "Prüfung B1: Schreiben"), ("#/de/write?level=B1&task=2", f"Prüfung B1: Schreiben · {b1['label']}"),
                    (f"#/de/write/{rec['id']}?rewrite=1", " · rewrite"), (f"#/de/write/{rec['id']}", "Write · ")):
        r = call("open_page", href=h)
        check(not r["isError"] and want in r["text"], f"open_page {h}: {want} ({r['text'][:110]})")
    for h in ("#/de/write?exam=9", "#/de/write?level=B1&task=0", "#/de/write?free=2", "#/de/write?unit=nope", "#/de/write?go=1", "#/de/write?level=B1&exam=1"):
        check(call("open_page", href=h)["isError"], f"…{h} is refused")
    r = call("open_page", href="#/de/write/nope")
    check(r["isError"] and to["id"] in r["text"] and "look_up texts" in r["text"], f"…a text that isn't theirs: refused, naming the newest (89) ({r['text'][:120]})")
    hrefs = ["#/de/write?free=1", "#/de/write?exam=2", "#/de/write?level=B1&task=1", "#/de/write?test=t&part=p&task=1", f"#/de/write/{rec['id']}?rewrite=1"]
    tm = (HERE.parent.parent / "static" / "js" / "teacher-mode.js").read_text(encoding="utf-8")
    fn = tm[tm.find("export function pageKey(hash)"):]
    fn = fn[:fn.find("\n}\n") + 2].replace("export function", "function")
    pre = "\n".join(m.group(0) for m in (re.search(r"const CARD_TALK = .*;", tm), re.search(r"const START_TALK = .*;", tm)) if m)
    try:
        keys = json.loads(subprocess.run(["node", "-e", f"{pre}\n{fn}\nconsole.log(JSON.stringify({json.dumps(hrefs)}.map(pageKey)))"],
                                         capture_output=True, text=True, timeout=30).stdout)
    except Exception as e:
        keys = repr(e)
    check(keys == [A.page_key(h) for h in hrefs] == ["write"] * 4 + [f"write:{rec['id']}"],
          f"…the Write page is one card across its tasks, a past text its own, in the page and on the server alike (95) ({keys})")
    check(all(x in wj for x in ("params.get(\"free\") === \"1\"", "params.get(\"exam\")", "params.get(\"task\")", "openUnit(params.get(\"unit\"))",
                                "renderOne(view, id, params.get(\"rewrite\") === \"1\")", "else if (nth >= 1 && nth <= p.tasks.length) writeTask(host, task(nth - 1))"))
          and ".task-row[data-unit=" not in wj, "…the Write page opens each: a unit's task without its row, free writing, the n-th task, a past text to write again")
    check(all(x in wj for x in ("if (keepsMarked(t)) store.set(keptKey, { id: rec.id", "keepsMarked(t) && Date.now() - (kept.at || 0) < KEEP_MS", "else store.set(draftKey, \"\")",
                                "const keepsMarked = (t) => inTandem() && !t.testout;", "rewrite_of: before", "if (box.value === kept.text) box.value = \"\"")),
          "…in Tandem the Write page draws its last text with its feedback again when it comes back on stage (Test out's text never: check_tests); "
          "the manual course starts afresh (79)")
    check(wj.count("examMode: !!$(\".write-box\") && !writing?.rec") == 2 and "the Schreiben of the ${exam} Prüfung" in wj,
          "…a Prüfung's Schreiben says so in its page context, and is the exam until marked (82)")
    check("marked: markedLine(rec)" in wj and wj.count("${e.topic ? ` (${e.topic})` : \"\"}") == 2 and "summary: f.summary" in wj,
          "…the page's context: the marked text's id, criteria and next focus, each correction with its point; a past text with its summary (88)")

    # The lookups: the Write page with every address and the exam tasks; the Write card's texts (89, 95).
    lu = call("look_up", what="texts", level="B1")["text"]
    check(all(x in lu for x in ("#/de/write?free=1", "?exam=<n>", "?level=<A1…C1>[&task=<n>]", "#/de/tests/<id>?part=<part id>", "?rewrite=1", "only a unit's own task counts",
                                f"1. {ex['tasks']['B1'][0]['label']}, about {ex['tasks']['B1'][0]['min_words']} words", f"write:{free['id']}", "free writing",
                                "Test out's short text", f"a rewrite of write:{rec['id']}")) and len(lu) <= K.CAP,
          f"look_up texts: the Write page's tasks and addresses, the exam's at a level, their texts with what each was for ({lu[:200]!r})")
    r = call("open_page", href="#/de/write?free=1")
    ref = re.search(r"\((ag-\d{8}#\d+)\)", r["text"]).group(1)
    gc = call("get_card", ref=ref)["text"]
    check(f"write:{free['id']}" in gc and "Texts written on it that day" in gc and f"write:{rec['id']}" not in gc, f"get_card on the Write card: the texts written on it that day ({gc[-200:]!r})")
    gu = call("get_unit", unit=UID, step="write")["text"]
    check(f"(get_result write:{rec2['id']})" in gu and f"#/de/write/{rec2['id']}?rewrite=1" in gu and f"a rewrite of write:{rec['id']}" in gu and "for the section" in gu,
          f"…get_unit write lists their texts on it, each with its score for the section and the address that writes it again ({gu[-300:]!r})")

    # A reminder's note on a text (96), the Submit note and panel line on the step (93).
    ag.sweep()
    notes = " ".join(n["text"] for n in item(de, remind_id)["notes"] or [])
    check(re.search(rf"wrote a text on the unit \({rec['words']} words, \d+% of 70%, \d mistakes? on its grammar; write:{rec['id']}\)", notes) is not None,
          f"a reminder on the write section: each text with its score against the bar and its id ({notes[:200]!r})")
    r = call("open_page", href=f"#/de/unit/{UID}/write")
    check("Submit" not in r["text"] and ag.stage_work(f"unit:{UID}/write") == "", "the Write step: no Submit note when it opens, no \"Nothing done on it yet\" (93)")

    # The prompt and the measures, corrected in place (86, 87, 90, 94).
    prompt = A.AG_PROMPT.replace("{course_map}", A.course_map())
    m = A.COURSE_MAP["write"]
    check(all(x in m for x in ("free writing", "exam tasks", "the app's feedback", "don't repeat it", "rewrite", "look_up texts"))
          and len(m) <= 180 and "free production is the Write page's free writing" in prompt and "free writing is a card too" not in A.PLAN_SYSTEM
          and "#/de/write?free=1" in A.PLAN_SYSTEM and "Review, the Write page)" in A.PLAN_SYSTEM,
          "the map's Write line names the feedback and the Write page's parts (the rest is get_unit's and look_up's); free production and "
          "the planner's reuse go to the Write page")
    check("their best text on the unit's own task (half its words at least)" in prompt and "(other mistakes don't count)" in prompt and "long enough" not in prompt,
          "…what counts for the write section is said as the code counts it (90)")
    check("writing \"score\"" not in deutsch.TUTOR_PROMPT and "a Test out text's clear.score" in deutsch.TUTOR_PROMPT and "are 0-4 each" in deutsch.TUTOR_PROMPT,
          "the measures: a text's criteria are 0-4, a Test out text's score 0-1 (94)")
    od = next(t for t in A.TOOLS if t["name"] == "open_page")["description"] + json.dumps(next(t for t in A.TOOLS if t["name"] == "open_page")["inputSchema"])
    check("one card across its tasks" in od and "?rewrite=1" in od and "#/de/write?unit" not in od and "a level's exam tasks" not in od,
          "open_page: the Write page's addresses, the Prüfung's said to count, a unit's task is its Write step")


def _day_of(ts):
    d = dt.datetime.fromtimestamp(ts)
    return f"{d.day} {d:%b}"


def speak_js_lists():
    """speak.js's own role-plays (titles) and topic chips by level, evaluated in node."""
    import subprocess
    js = (HERE.parent / "static" / "js" / "speak.js").read_text(encoding="utf-8")
    block = lambda name: js[js.index(f"const {name} = {{"):js.index("\n};", js.index(f"const {name} = {{")) + 3]
    code = block("TOPICS") + "\n" + block("ROLEPLAYS") + "\nconsole.log(JSON.stringify([Object.fromEntries(Object.entries(ROLEPLAYS).map(([L, xs]) => [L, xs.map((x) => x.title)])), TOPICS]));"
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True, timeout=30)
    return json.loads(out.stdout) if out.returncode == 0 else ({}, {})


def speak_area(tmp, A, day):
    """The Speak step and the Speak page as the teacher knows them (R44, the speak area's gaps): get_unit's parts for every
    unit against the page's own rules; the guided dialogue and the mission pointed at by address, a conversation never
    started by one; the Speak page set to a kind of conversation; a drill's run and Say it again recorded, submitted
    with the Speak step's card and seen in passing, with what was missed to look up; a conversation's report naming what
    it was and how it went (turns right, goals, level, mistakes, no feedback, a Test out's part), with its id; the lobby's
    lists from speak.js itself; the page contexts; the prompt's lines corrected in place."""
    import tandem_know as K
    from deutsch import goals_needed
    de = api(tmp / "sp1")
    ag = de.agentic
    de.post("ag/enter", {})
    call = lambda name, **i: ag.tool(name, i)
    units = {uid: de.unit(uid) for uid in de.order if de.unit(uid)}

    # get_unit speak, every unit: the page's parts in the page's order, each with its address.
    errs = []
    for uid, u in units.items():
        if "speak" not in K.steps_of(de, uid):
            continue
        st = K.STEPS["speak"](K.K(ag, uid))
        drills = [d[0] for d in K.speak_drills(u)]
        dl = de.dialogue_summary(uid)
        want = [d for d in drills if d != "talk"] + (["guided"] if dl else []) + ["mission", "resay"] + (["talk"] if "talk" in drills else [])
        ids = [p["id"] for p in st["parts"]]
        hrefs_ok = all(p["href"] == f"#/de/unit/{uid}/speak?part={p['id']}" for p in st["parts"] if p["id"] in K.POINTABLE["speak"])
        goals = (u.get("speak") or {}).get("goals") or []
        mission = next(p for p in st["parts"] if p["id"] == "mission")
        guided = next((p for p in st["parts"] if p["id"] == "guided"), None)
        if ids != want or not hrefs_ok or f"{len(goals)} goals, {goals_needed(len(goals))} needed" not in mission["what"] \
                or (dl and f"{dl['beats']} turns" not in guided["what"]):
            errs.append((uid, ids, want))
    check(not errs and len(units) > 50, f"get_unit speak, for every unit: the page's parts in its order (its drills by speak-drills.js's rules, "
          f"the guided dialogue where the unit has one with its turns, the mission with its goals and how many it needs, Say it again, the short "
          f"talk), each pointable part with its address ({errs[:2]})")
    sp = call("get_unit", unit=UID, step="speak")["text"]
    check(all(x in sp for x in ("Only the mission moves the section", "Hint", "Show it in English", "back arrow isn't kept", "Submit", "&help=task|guide|model"))
          and len(sp) <= K.CAP, f"…its head says what moves the section, the help inside a conversation, that one left by the back arrow isn't kept, "
          f"how a drill run reaches the teacher, how the guided dialogue's help is picked ({len(sp)} characters)")

    # Pointed at by address: the guided dialogue (with its help) and the mission; a conversation is never started by one.
    title = de.meta[UID]["title"]
    r = call("open_page", href=f"#/de/unit/{UID}/speak?part=guided&help=model")
    check(not r["isError"] and f"{title} · Speak · Guided dialogue (the German shown)" in r["text"], f"open_page at the guided dialogue, its help picked ({r['text'][:120]})")
    r = call("open_page", href=f"#/de/unit/{UID}/speak?part=mission")
    check(not r["isError"] and f"{title} · Speak · Mission" in r["text"] and len(de.playground.session(ag.container())["pages"]) == 1,
          "…at the mission: the same card, the Speak step's")
    check(call("open_page", href=f"#/de/unit/{UID}/speak?part=lines&help=model")["isError"], "…&help= only with the guided dialogue")
    for h in (f"#/de/speak?mode=guided&unit={UID}&help=guide", f"#/de/speak?mode=mission&unit={UID}", "#/de/speak?mode=free&level=A1",
              "#/de/speak?show=nope", "#/de/speak?show=free&mode=free", "#/de/speak?show=free&rp=1", "#/de/speak?show=roleplay&rp=7",
              "#/de/speak?show=free&level=Z9"):
        r = call("open_page", href=h)
        check(r["isError"] and ("?part=guided" in r["text"] or "show=" in r["text"]), f"open_page refuses {h}: a conversation starts only by the learner's press ({r['text'][:90]})")
    r = call("open_page", href="#/de/speak?show=roleplay&level=A2&rp=1")
    pages = de.playground.session(ag.container())["pages"]
    check(not r["isError"] and "Speak · Role-plays · A2" in r["text"] and pages[-1]["scope"] == "speak" and not A.starts_session("#/de/speak?show=roleplay&level=A2&rp=1"),
          f"…the Speak page set to a kind of conversation is the Speak page's card ({r['text'][:100]})")
    unit_js = (HERE.parent / "static" / "js" / "unit.js").read_text(encoding="utf-8")
    speak_js = (HERE.parent / "static" / "js" / "speak.js").read_text(encoding="utf-8")
    sd_js = (HERE.parent / "static" / "js" / "speak-drills.js").read_text(encoding="utf-8")
    check('{ guided: ".guided-card", mission: ".mission" }[ctx.part]' in unit_js and "k === ctx.help) ? ctx.help" in unit_js
          and "mayFocus()" in unit_js.split("async function speakStep")[1].split("/* ===")[0] and ".click()" not in unit_js.split("async function speakStep")[1].split("/* ===")[0],
          "…the Speak step brings that part's card into view with its Start ready, never pressed; the help the address picks shows on it")
    check('if (params.get("mode")) return start(' in speak_js and "if (MODES[p.show]) mode = p.show;" in speak_js and 'p.show === "roleplay"' in speak_js
          and ".click()" not in speak_js.split("function lobby(")[1].split("function paintStt")[0],
          "…the Speak page set to a kind: its composer, list or button ready; only ?mode= starts a conversation")

    # look_up speak_page: the kinds, and the role-plays and topics as speak.js has them.
    roles, topics = speak_js_lists()
    got_roles, got_topics = K.speak_page_lists()
    check(roles and roles == got_roles and topics == got_topics and len(roles) == 5, "look_up speak_page reads the role-plays and topic chips from speak.js itself (node agrees)")
    lp = call("look_up", what="speak_page", level="B1")["text"]
    check(all(f"- {k}:" in lp for k, _, _ in K.SPEAK_KINDS) and all(t in lp for t in roles["B1"]) and all(t in lp for t in topics["B1"]) and len(lp) <= K.CAP
          and "isn't kept" in lp, f"…each kind with its address, that level's role-plays and topics ({len(lp)} characters)")
    check(set(re.findall(r"^\s*(\w+): \{ label:", speak_js.split("const MODES = {")[1].split("};")[0], re.M)) <= {k for k, _, _ in K.SPEAK_KINDS}
          and 'data-start="shadow"' in speak_js and 'data-start="exam"' in speak_js, "…the kinds are the page's own (its MODES and its buttons)")

    # A drill run: recorded with what was missed, submitted with the Speak step's card, seen in passing, looked up.
    coach = ag.coach()
    coach.on_turn("ag:t", "user", "Hallo!", None)
    t0 = time.time() - 1
    st, _ = de.post(f"unit/{UID}/speak-drill", {"kind": "lines", "result": {"n": 7, "ok": 5, "misheard": 1, "missed": ["Ich heiße Anna.", "Das schreibt man: A – N – N – A."]}})
    row = [json.loads(x) for x in (de.prog / "log.jsonl").read_text(encoding="utf-8").splitlines()][-1]
    check(st == 200 and row["type"] == "speak-drill" and row["drill"] == "lines" and row["unit"] == UID and A.Agentic.activity_class(row) == "handin",
          "a drill run writes a line of its own: practice, submitted with its page (ACTIVITY handin)")
    peek = ag.handin(f"unit:{UID}/speak", peek=True)
    check(peek["n"] == 1 and peek["label"] == "1 drill", f"…the Speak step's card offers it to Submit ({peek})")
    sw = ag.stage_work(f"unit:{UID}/speak")
    check("Not submitted yet" in sw and "the drill Your lines, 5 of 7 said (1 counted as misheard)" in sw and f"get_result drill:{UID}/lines" in sw,
          f"…the panel line says what was done on it, never \"Nothing done\" ({sw[:160]})")
    passing = ag._since(de.state(), ag.data()).get("seen_in_passing") or ""
    check("the drill Your lines, 5 of 7 said" in passing, f"…seen in passing with the next message when not submitted ({passing[:120]})")
    r = call("get_result", id=f"drill:{UID}/lines")["text"]
    check("Not said right" in r and "\"Ich heiße Anna.\"" in r and "Your lines" in r and f"?part=lines" in r, f"get_result drill: which sentences weren't said right ({r[:200]})")
    de.post(f"unit/{UID}/speak-drill", {"kind": "talk", "result": {"prompt": "Introduce yourself", "takes": [
        {"limit": 45, "secs": 40, "words": 30, "wpm": 45, "pauses": 3, "longest": 2, "text": "Ich heiße Tom und ich komme aus England."},
        {"limit": 35, "secs": 33, "words": 30, "wpm": 55, "pauses": 1, "longest": 1, "text": "Ich heiße Tom."}]}})
    sub = ag.handin(f"unit:{UID}/speak")
    check(sub["text"] and "The drill Your lines, 5 of 7 said" in sub["text"] and "the drill Short talk, 2 takes, 45, 55 words a minute" in sub["text"].replace("The drill Short", "the drill Short")
          and re.search(r"Section: speak \d+% of 70%", sub["text"]) and sub["receipts"][0]["what"] == "Speaking drills",
          f"…Submit on the Speak step sends its drill runs, each with its result's id, and where the section stands ({sub['text'][:300]!r})")
    r = call("get_result", id=f"drill:{UID}/talk")["text"]
    check("take 1: 30 words" in r and "\"Ich heiße Tom und ich komme aus England.\"" in r, f"get_result drill: the short talk's takes, with what was said ({r[:200]})")
    check(ag.handin(f"unit:{UID}/speak", peek=True)["n"] == 0, "…and once submitted, it isn't offered again")

    # A conversation's report: what it was and how it went, in a line, with its id.
    (de.prog / "sessions").mkdir(parents=True, exist_ok=True)
    you = lambda text, **aid: {"who": "you", "text": text, **({"aid": aid} if aid else {})}
    def kept(sid, **rec):
        base = {"id": sid, "ts": time.time(), "title": de.meta[UID]["title"], "unit": UID, "level": "A1", "minutes": 6, "goals": [],
                "turns": [{"who": "partner", "text": "Hallo!"}, you("Hallo, ich heiße Tom."), you("Ich bin aus England.")]}
        (de.prog / "sessions" / f"{sid}.json").write_text(json.dumps({**base, **rec}), encoding="utf-8")
        t = time.time() - 0.5
        logline(de, "speak", f"{base['title']} · 6 min", id=sid, turns=2, mins=6, mode=rec.get("mode", "mission"), unit=UID)
        return ag.report(t)["text"]
    rep = kept("20261206-090000", mode="guided", help="guide", beats=[{}, {}],
               turns=[{"who": "partner", "text": "Hallo!"}, you("Hallo, ich heiße Tom.", help="guide", task="Greet"), you("Ich bin aus England.", help="model", task="Say where from")],
               debrief={"errors": [], "band": 1.5, "goals_met": [], "turns": [{"n": 1, "ok": True, "said": "Hallo"}, {"n": 2, "ok": False, "said": "Ich bin aus", "better": "Ich komme aus"}]})
    check("the guided dialogue (rehearsal" in rep and "with the English guide, 1 of 2 turns right, 1 with more help shown" in rep and "get_result speak:20261206-090000" in rep
          and len(rep.split("\n")[0]) < 400, f"a guided dialogue's report: its help, the turns right, how many needed more help, its id ({rep[:240]!r})")
    goals = [{"n": 1, "text": "Greet"}, {"n": 2, "text": "Name"}, {"n": 3, "text": "Origin"}, {"n": 4, "text": "Bye", "optional": True}]
    rep = kept("20261206-091000", mode="mission", goals=goals, debrief={"band": 1.5, "goals_met": [1, 2, 4], "errors": [{"you_said": "a", "better": "b"}, {"you_said": "c", "better": "d", "dropped": True}]})
    check("the mission" in rep and "2 of 3 goals met (2 needed), level A1+, 1 mistake" in rep, f"a mission's report: goals met of those that count, against those it needs, the level, the mistakes kept ({rep[:240]!r})")
    rep = kept("20261206-092000", mode="mission", debrief=None)
    check("too short for feedback (2 turns of theirs): nothing was judged" in rep and "review" not in rep.split("\n")[0].lower(), f"…one too short for feedback says so, never a review ({rep[:200]!r})")
    rep = kept("20261206-093000", mode="mission", debrief=None, debrief_error="Claude didn't answer")
    check("its feedback couldn't be written (its page's Get feedback again writes it)" in rep, "…one whose feedback failed says so, and how to get it")
    (de.prog / "sessions" / "20261206-093000.json").write_text(json.dumps({"id": "20261206-093000", "ts": time.time(), "title": de.meta[UID]["title"], "unit": UID, "level": "A1",
        "mode": "mission", "minutes": 6, "goals": [], "turns": [], "debrief": {"band": 1.5, "goals_met": [], "errors": []}}), encoding="utf-8")
    t = time.time() - 0.5
    logline(de, "speak", f"{de.meta[UID]['title']} · 6 min", id="20261206-093000", turns=2, mins=6, mode="mission", unit=UID, again=True)
    rep = ag.report(t)["text"]
    check("reviewed now (its feedback failed before: Get feedback again)" in rep and "ended" not in rep.split("\n")[0], f"…and its review written later says so, not that it ended again ({rep[:200]!r})")
    rep = kept("20261206-094000", mode="mission", testout=True, goals=goals, debrief={"band": 1, "goals_met": [1, 2, 3], "errors": []},
               clear={"ok": True, "score": 0.82, "mistakes": 0})
    check(rep.startswith("[App]") and f"Test out of {de.meta[UID]['title']}" in rep and "Test out's speaking part: passed (82%)" in rep, f"…a Test out's conversation says whether its part passed ({rep[:240]!r})")
    rep = kept("20261206-095000", mode="mission", testout=True, debrief=None, clear={"ok": False, "short": True, "turns": 2, "min_turns": 5})
    check("too short to count (2 turns of theirs, it needs 5)" in rep, "…or that it was too short to count")
    r = call("get_result", id="speak:20261206-090000")["text"]
    check("[Say where from, the German shown]" in r and "\"Ich bin aus\" → \"Ich komme aus\"" in r, f"get_result speak: each turn with its task and the help on screen ({r[:300]})")
    sp = call("get_unit", unit=UID, step="speak")["text"]
    check("1 try; the last 6 Dec: with the English guide, 1 of 2 turns right" in sp.replace(_day_of(time.time()), "6 Dec") and "(get_result speak:20261206-090000)" in sp
          and "5 conversations; the best" in sp and "3 of 3 goals met (2 needed)" in sp and "(get_result speak:20261206-094000)" in sp,
          f"get_unit speak: how the guided dialogue went and the best conversation that counts, each with its id ({sp[-700:]})")
    check("- Short talk" in sp and "more than fits" not in sp, f"…every part still fits under the cap with every part's state filled in ({len(sp)} of {K.CAP})")

    # Say it again and an error taken off as misheard: lines of their own, progress, on the Speak step's page.
    rec = {"id": "20261206-096000", "ts": time.time(), "title": "Hallo!", "mode": "mission", "unit": UID, "level": "A1", "goals": [], "turns": [],
           "debrief": {"errors": [{"you_said": "a", "better": "b"}, {"you_said": "c", "better": "d"}], "band": 1}}
    (de.prog / "sessions" / f"{rec['id']}.json").write_text(json.dumps(rec), encoding="utf-8")
    de.post(f"session/{rec['id']}/resaid", {"i": 0, "stage": 1})
    de.post(f"session/{rec['id']}/resaid", {"i": 0, "stage": 2})
    de.post(f"session/{rec['id']}/resaid", {"i": 0, "stage": 2})  # (no further: no line)
    de.post(f"session/{rec['id']}/error-drop", {"i": 1})
    rows = [json.loads(x) for x in (de.prog / "log.jsonl").read_text(encoding="utf-8").splitlines()]
    said = [x for x in rows if x["type"] == "resaid"]
    check(len(said) == 3 and said[1]["said"] == 1 and said[-1]["dropped"] is True and all(A.Agentic.activity_class(x) == "progress" for x in said),
          f"Say it again: a line when a sentence gets further, and one for an error taken off as misheard (progress) ({said[-1] if said else None})")
    sw = ag.stage_work(f"unit:{UID}/speak")
    check("Say it again on \"Hallo!\"" in sw and "1 of 1 corrected sentences said from memory, 1 taken off as misheard" in sw,
          f"…the Speak step's panel line and its Submit carry it ({sw[-200:]})")
    check("Its conversations since then (each reported itself)" in sw and "the mission" in sw and "Test out's conversation" in sw,
          "…and the conversations since its last submission, which reported themselves")

    # The page contexts: the Speak step's parts, a live conversation's kind, goals and guided turn, the debrief's result.
    check("step_parts:" in unit_js and "drillsLine(ctx, past)" in unit_js and "export function drillsLine" in sd_js and "help chosen:" in unit_js,
          "the Speak step's page context: its parts as they stand, the guided dialogue's help chosen")
    check("your_turn:" in speak_js and "Show it in ${" in speak_js and "kind: `${KIND_NAME[meta.mode]" in speak_js and "goals: goalsNow.map" in speak_js
          and "said_again:" in speak_js and "(get_result speak:${sid})" in speak_js and "set_to:" in speak_js and "role_plays:" in speak_js,
          "…a live conversation's: its kind, goals and (guided) the turn's task with the help on screen; the debrief's: what it was, its result, "
          "Say it again, its id; the lobby's: what it is set to, the role-plays")
    check("missed" in sd_js.split("const next = () =>")[1].split("};")[0] and "text: got.text.trim().slice(0, 300)" in sd_js,
          "speak-drills.js sends which sentences weren't said, and each take's words")

    # The prompt, corrected in place; the guided dialogues readable.
    p = A.AG_PROMPT
    check("only keep their runs" not in p and "one left without it isn't kept" in p and "dialogues/<id>.json" in p and "speak-drills.json" in p
          and "no `dialogue` card" in A.COURSE_MAP["speak"] and "look_up speak_page" in A.COURSE_MAP["speak"],
          "AG_PROMPT: drills are practice like any other, a conversation not ended with End & feedback isn't kept, where the dialogues and drill "
          "runs are, every unit's guided dialogue before a `dialogue` card of the teacher's own, the Speak page's lookup")
    od = next(t for t in A.TOOLS if t["name"] == "open_page")
    check("conversation ended with End & feedback report themselves" in od["description"] and "?show=<kind>" in json.dumps(od), "open_page's description: conversations report themselves; the Speak page set to a kind")
    check(any(r.endswith("/dialogues/**)") for r in ag.coach().tutor.read_rules()), "the teacher may Read the units' guided dialogues")


def new_batch_js(cases):
    """unit.js newBatch, run in node: [(unseen count, nw or None)] -> the batch's size for each (what the Learn button offers)."""
    import subprocess
    js = (HERE.parent / "static" / "js" / "unit.js").read_text(encoding="utf-8")
    fn = js[js.index("export function newBatch("):js.index("/** The Learn button")].replace("export ", "")
    code = fn + "\nconst C = JSON.parse(require('fs').readFileSync(0, 'utf8'));\nconsole.log(JSON.stringify(C.map(([n, nw]) => newBatch([...Array(n).keys()], nw).batch.length)));"
    out = subprocess.run(["node", "-e", code], input=json.dumps(cases), capture_output=True, text=True, timeout=60)
    return json.loads(out.stdout) if out.returncode == 0 else {"error": out.stderr[:300]}


def words_review(tmp, A, day):
    """A unit's Words step, the word bank, Review and Vocabulary as the teacher knows them (R44, the words-review area's
    gaps): get_unit words for every unit against the content, the measure and unit.js's own daily batch; the course's
    words line (what waits for the next days, what Review set aside); the reviews section with what today's limit holds
    back; look_up review, vocabulary and a word bank pack; Review's and Vocabulary's addresses; what a submission says of
    Review (answers on cards, a mistake by what's right, ahead), Vocabulary (the exercise, the part wrong) and words (the
    section, today's new words, a pack's standing), with the detail to look up (what they gave, the words learnt); a card
    set aside and the learner's card actions told; the pages' contexts; the prompt's lines."""
    import tandem_know as K
    from deutsch import norm_key, _known
    de = api(tmp / "wr1")
    ag = de.agentic
    de.post("ag/enter", {})
    call = lambda name, **i: ag.tool(name, i)
    units = {uid: de.unit(uid) for uid in de.order if de.unit(uid)}

    # The prompt's map and the statements corrected in place.
    m = A.COURSE_MAP["words-review"]
    check(all(x in m for x in ("met in batches, typed till right 3 times", "new-words limit a day", "their own mistakes, phrases", "daily limit", "article and plural", "never a review card or a section",
                               "look_up review", "look_up vocabulary", "look_up word_bank")) and not re.search(r"[abc][12]-\d\d", m) and m.count("\n") == 0,
          "the map's words line: Words met in batches, typed till right 3 times, the daily limit apart (tandem-prompt-tools:5), Review's kinds of card and limit, Vocabulary apart (articles, plurals, no section), the word bank, their lookups")
    check("no Again in its last 3 answers, not set aside, and answered there on a later day than it was learnt" in A.AG_PROMPT and "a word bank pack" in A.AG_PROMPT and "`words` card lets them pick words for Review" in A.AG_PROMPT
          and "waiting for the next days' new words" in A.AG_PROMPT and all(f in A.AG_PROMPT for f in ("reviews.jsonl", "vocab.json", "answers.jsonl", "log.jsonl")),
          "the prompt: a set-aside word isn't held, a word bank pack is submitted, words waiting for the next days don't send them back, the progress files named")
    od = json.dumps(next(t for t in A.TOOLS if t["name"] == "open_page"))
    lu = next(t for t in A.TOOLS if t["name"] == "look_up")
    check(all(x in od for x in ("?more", "?ahead", "/cards", "?weak", "?units=")) and {"review", "vocabulary"} <= set(lu["inputSchema"]["properties"]["what"]["enum"])
          and set(lu["inputSchema"]["properties"]["what"]["enum"]) == set(K.CATALOGS), "open_page names Review's and Vocabulary's addresses; look_up has review and vocabulary")

    # get_unit words, every unit: its words by their state, as many as the unit has; today's batch as unit.js gives it.
    errs = []
    for uid, u in units.items():
        t = call("get_unit", unit=uid, step="words")["text"]
        n = len(u.get("words") or [])
        listed = re.search(r"not met yet \((\d+)\)", t)
        if f"All {n} words" not in t or not listed or int(listed.group(1)) != n or f"#/de/vocab?units={uid}" not in t or len(t) > K.CAP:
            errs.append((uid, t[:120]))
    check(not errs and len(units) > 50, f"get_unit words for every unit: all its words, none met yet, today's batch, Vocabulary on them ({errs[:2]})")
    cases = [(60, None), (60, {"left": 15, "budget": 15, "want": 15, "words": 0}), (3, {"left": 15, "budget": 15, "want": 15, "words": 0}),
             (60, {"left": 0, "budget": 15, "want": 15, "words": 15}), (60, {"left": 0, "budget": 0, "want": 0, "words": 0})]
    want = new_batch_js(cases)
    got = [len(K.words_today([{"de": f"w{i}"} for i in range(n)], {}, nw)[0]) for n, nw in cases]
    check(got == want, f"…today's batch is unit.js newBatch's: what's left of today's new words, all of them without a limit ({got} vs {want})")

    u = units[UID]
    words = u["words"]
    de.post(f"unit/{UID}/words", {"results": [{"de": w["de"], "grade": 3} for w in words[:4]] + [{"de": words[4]["de"], "grade": 1}], "end": True, "batch": 5})
    line = [json.loads(x) for x in (de.prog / "log.jsonl").read_text().splitlines() if '"words"' in x][-1]
    check(line.get("learnt") == [w["de"] for w in words[:5]] and line.get("missed") == [words[4]["de"]], "the batch's line keeps which words it took (learnt) and missed")
    held = de.unit_skills(de.state(), UID)["words"]["held"]
    t = call("get_unit", unit=UID, step="words")["text"]
    check(held == 0 and "held (" not in t and "met, not held yet (5)" in t and f"- words: {len(words)} words: 5 met, 0 held" in call("get_unit", unit=UID)["text"],
          f"…and after a batch: none held yet, as the unit's measure counts them (held needs an answer in Review on a later day) ({held}, {t[:300]!r})")
    cards = de.cards()  # (Review answered the four on a later day)
    for w in words[:4]:
        cards["w:" + norm_key(w["de"])].update(added=time.time() - 4 * 86400, reps=2, last=time.time() - 3600, s=8.0)
    de.save_cards(cards)
    held = de.unit_skills(de.state(), UID)["words"]["held"]
    t = call("get_unit", unit=UID, step="words")["text"]
    check(held == 4 and f"held ({held})" in t and "met, not held yet (1)" in t and f"not met yet ({len(words) - 5})" in t
          and f"- words: {len(words)} words: 5 met, {held} held" in call("get_unit", unit=UID)["text"],
          f"…answered again on a later day: the words held as the unit's measure counts them ({held}), the one missed met but not held, the rest not met ({t[:300]!r})")
    nb = de.new_budget(de.cards(), de.state())
    sec = ag._course(de.state(), ag.data())["sections"]["words"]
    check(f"{len(words) - 5} of {len(words)} not met yet, new words today: {nb['left']} more" in sec, f"the course's words line: what isn't met yet and today's new words left ({sec!r})")
    de.post("settings", {"daily_new": 0})
    sec = ag._course(de.state(), ag.data())["sections"]["words"]
    t = call("get_unit", unit=UID, step="words")["text"]
    check("new words today: 0 more (they set 0 a day)" in sec and "none today (they set 0 new words a day): only Learn 5 anyway" in t,
          "…with no new words today, both say so and why, and that Learn 5 anyway is the learner's own choice")
    de.post("settings", {"daily_new": 15})

    # Set aside by Review: told in course, get_unit, look_up review; not held.
    cards = de.cards()
    cid = "w:" + norm_key(words[0]["de"])
    cards[cid].update(state="review", lapses=3, s=5.0, due=time.time() - 60)
    de.save_cards(cards)
    s, r = de.post("review", {"id": cid, "grade": 1, "ms": 4000, "mode": "type", "given": "der Falsch"})
    leech = [json.loads(x) for x in (de.prog / "log.jsonl").read_text().splitlines() if '"leech"' in x]
    check(r.get("set_aside") is not None and leech and leech[-1]["detail"].startswith(words[0]["de"]) and leech[-1].get("card") == cid,
          "a card forgotten once too often is set aside, its line naming it")
    sec = ag._course(de.state(), ag.data())["sections"]["words"]
    t = call("get_unit", unit=UID, step="words")["text"]
    lr = call("look_up", what="review")["text"]
    check("1 set aside in Review" in sec and f"set aside by Review (1): {words[0]['de']}" in t and words[0]["de"] in lr and "Set aside (1)" in lr and "#/de/review/cards" in lr,
          "…and told: the course's words line, get_unit words, look_up review (with where it's brought back)")
    block = ag.coach().context_block({}, "", "", {}, "", session="s1")[0]
    ag.coach().on_turn("ag:t", "user", "Hallo", None)
    check("set aside by Review, forgotten once too often" in block or "set aside by Review, forgotten once too often" in ag._passing(ag._work(0)[0], ag.data()),
          "…and seen in passing: Review set a card aside, which stops counting for its unit")

    # The reviews section: what's due, and what today's limit holds back; look_up review's numbers.
    cards = de.cards()
    for w in words[1:4]:
        cards["w:" + norm_key(w["de"])].update(state="review", s=4.0, due=time.time() - 3600, last=time.time() - 5 * 86400)
    de.save_cards(cards)
    de.post("settings", {"daily_reviews": 1})
    st = de.state()
    cs = de.card_stats(de.cards(), st)
    line = ag._server_sections(None)["reviews"]
    check(cs["waiting"] > 0 and line.startswith(f"{cs['due']} review card") and f"{cs['waiting']} more due past today's limit" in line and "#/de/review?more" in line,
          f"the reviews section: what Review asks now and what today's limit holds back, theirs to choose ({line!r})")
    lr = call("look_up", what="review")["text"]
    check(f"{cs['due']} due now" in lr and "at most 1 review cards a day" in lr and f"{cs['waiting']} more due past that limit" in lr and len(lr) <= K.CAP,
          "look_up review: due now, the limit, what waits past it")
    de.post("settings", {"daily_reviews": 50})

    # Review's answers submitted: answers on cards, a mistake named by what's right, ahead; the detail to look up.
    cards = de.cards()
    cards["m:x"] = {"id": "m:x", "kind": "mistake", "front": "Ich habe gegangen.", "back": "Ich bin gegangen.", "curated": True, "task": "fix",
                    "prompt": "Ich habe gegangen.", "answers": ["Ich bin gegangen."], "topic": "Perfekt mit sein", "state": "review", "s": 4, "d": 5,
                    "due": time.time() - 60, "last": time.time() - 4 * 86400, "reps": 3, "lapses": 0, "src": "speaking x"}
    de.save_cards(cards)
    de.post("review", {"id": "m:x", "grade": 1, "ms": 5000, "mode": "voice", "given": "Ich habe gegangen"})
    de.post("review", {"id": "m:x", "grade": 3, "ms": 5000, "mode": "voice", "given": "Ich bin gegangen"})
    de.post("cards/delete", {"id": "w:" + norm_key(words[3]["de"])})
    de.post("cards/suspend", {"id": cid, "suspended": False})
    out = ag.handin("review")
    text = out["text"]
    rid = re.search(r"get_result (handin:\S+)", text).group(1)
    detail = call("get_result", id=rid)["text"]
    check("answers on" in text and 'a mistake → "Ich bin gegangen."' in text and "Ich habe gegangen" not in text.split("Again", 1)[1].split("\n")[0]
          and "Set aside by Review" in text and "Their cards: " in text and "discarded" in text and "brought back" in text,
          f"Review submitted: answers on cards, a mistake named by what's right (never their wrong sentence), the card set aside, their card actions ({text[:500]!r})")
    check('correct this sentence: "Ich habe gegangen."' in detail and '→ "Ich bin gegangen."' in detail and 'they said (as heard) "Ich habe gegangen"' in detail
          and 'they wrote "der Falsch"' in detail and "said aloud" in detail,
          f"…and its detail: what each card answered Again asked, the right answer, what they wrote or said ({detail[:600]!r})")

    # Vocabulary: the exercise it was, the part wrong, what they typed.
    s, r = de.post("vocab/answer", {"key": "der tisch", "singular": "die Tisch", "plural": "die Tische", "seconds": 3})
    tried = json.loads((de.prog / "vocab.json").read_text())["words"]["der tisch"][-1]
    check(tried.get("article") == 0 and tried.get("g") == "die Tisch / die Tische", f"vocab.json keeps what was typed on a wrong attempt ({tried})")
    de.post("vocab/answer", {"key": "der tisch", "singular": "der Tisch", "plural": "die Tische", "seconds": 3})
    check("g" not in json.loads((de.prog / "vocab.json").read_text())["words"]["der tisch"][-1], "…and nothing more on a right one")
    de.post("sitting", {"what": "vocab", "n": 2, "wrong": 1, "secs": 60, "href": "#/de/vocab", "title": "weak words"})
    out = ag.handin("vocab")
    rid = re.search(r"get_result (handin:\S+)", out["text"]).group(1)
    detail = call("get_result", id=rid)["text"]
    check("Vocabulary (weak words): 2 answers on 1 word, 1 wrong: articles 1 (der Tisch: article)" in out["text"] and "their work on Vocabulary" in out["text"], f"Vocabulary submitted: which exercise, the part wrong ({out['text'][:300]!r})")
    check('der Tisch' in detail and ": article; they typed \"die Tisch / die Tische\"" in detail, f"…and its detail: the word, the part, what they typed ({detail[:400]!r})")
    lv = call("look_up", what="vocabulary")["text"]
    nums = [int(x) for x in re.findall(r"(\d+) (?:strong|shaky|weak|not practised)\b", lv)]
    tot = re.search(r"\((\d+)\): ", lv)
    rows = sorted((r for r in de.vocab_rows().values() if r["level"] == "A1" and r["cls"] == "weak"), key=lambda r: r["value"] or 0)
    named = [x.split(" (")[0] for x in lv.split("The weakest: ", 1)[1].split("\n")[0].split("; ")]
    check(tot and sum(nums) == int(tot.group(1)) and named == ([de.vocab_catalog()["entries"][r["key"]]["head"] for r in rows[:10]] or ["none"])
          and "#/de/vocab?weak" in lv and "never changes a review card" in lv,
          f"look_up vocabulary: their words by strength (adding up), the weakest, the exercises' addresses, that it's apart from Review ({lv[:300]!r})")

    # Words submitted: the section with today's new words, and the words learnt to look up; a word bank pack's standing.
    de.post(f"unit/{UID}/words", {"results": [{"de": w["de"], "grade": 3} for w in words[6:9]], "end": True, "batch": 3})
    out = ag.handin(f"unit:{UID}/words")
    rid = re.search(r"get_result (handin:\S+)", out["text"]).group(1)
    detail = call("get_result", id=rid)["text"]
    check(" not met, " in out["text"] and " new today" in out["text"] and f"Words learnt (8): {words[0]['de']}" in detail and words[8]["de"] in detail,
          f"words submitted: the section with what isn't met and today's new words; the words learnt to look up ({out['text'][:400]!r})")
    de.post(f"unit/{UID}/words", {"results": [{"de": words[9]["de"], "grade": 3, "missed": 2}, {"de": words[10]["de"], "grade": 3}], "end": True, "batch": 2})
    line = [json.loads(x) for x in (de.prog / "log.jsonl").read_text().splitlines() if '"words"' in x][-1]
    detail = call("get_result", id=re.search(r"get_result (handin:\S+)", ag.handin(f"unit:{UID}/words")["text"]).group(1))["text"]
    check(line.get("slipped") == [words[9]["de"]] and f"Right the first time, then missed in a later round: {words[9]['de']}\n" in detail + "\n",
          f"a word right the first time that took extra rounds (missed in a later one) is told apart: the log line's slipped, the detail names it ({line.get('slipped')}, {detail[-200:]!r})")
    bank = de.wordbank()["A1"][0]
    de.post(f"wordbank/{bank['id']}/words", {"results": [{"de": w["de"], "grade": 3} for w in bank["words"][:2]], "end": True, "batch": 2})
    out = ag.handin("words:A1")
    summ = next(b for b in de.bank_summary() if b["id"] == "A1")
    check(f"{bank['title']}: {len(bank['words']) - 2} of {len(bank['words'])} not met yet" in out["text"] and f"the A1 word bank: {summ['known']} of {summ['n']} met" in out["text"],
          f"a word bank pack submitted: where the pack and the level's bank stand ({out['text'][:400]!r})")
    wb = call("look_up", what="word_bank", id=bank["id"])["text"]
    check(f"#/de/words/A1/{bank['id']}" in wb and f"Not met yet ({len(bank['words']) - 2})" in wb and call("look_up", what="word_bank", id="nope")["isError"]
          and f"- {bank['id']}: " in call("look_up", what="word_bank", level="A1")["text"], "look_up word_bank: a level's packs with their ids, a pack's words by state")
    e = raises(lambda: ag.page_label("#/de/words/A1/nope"), ValueError)
    check(e is not None and f"{bank['id']}: {bank['title'][:30]}" in str(e), "…and a pack the bank doesn't have is refused with its packs' ids and titles")

    # The addresses: Review's and Vocabulary's, one card each; refused when malformed.
    ok = {"#/de/review?more": "Review · more today", "#/de/review?ahead": "Review · ahead", "#/de/review/cards": "Review · your cards",
          "#/de/vocab?weak": "Vocabulary · their weak words", f"#/de/vocab?units={UID}&which=all&amount=20": f"Vocabulary · {u['title']} · 20 words, all",
          "#/de/vocab?levels=A1,A2&kind=noun": "Vocabulary · A1, A2 · 20 words, nouns"}
    got = {h: answer(lambda h=h: ag.page_label(h)) for h in ok}
    check(all(isinstance(v, tuple) and v[1] == ok[h] for h, v in got.items()) and {A.page_key(h) for h in ok} == {"review", "vocab"},
          f"Review's and Vocabulary's addresses open, each its page's card ({got})")
    bad = ["#/de/review?nope", "#/de/vocab?units=zz-99", "#/de/vocab?weak&units=a1-01", f"#/de/vocab?units={UID}&amount=500", "#/de/vocab?levels=A1&which=x",
           f"#/de/vocab?units={UID}&levels=A1"]
    check(all(raises(lambda h=h: ag.page_label(h), ValueError) for h in bad), "…and a malformed one is refused, saying the form")
    # A set of their review cards the teacher chose (deutsch.PICKS): asked now, due or not; listed by look_up review.
    import deutsch as D
    now, day = time.time(), 86400
    card = lambda id, kind, due, last, **k: {"id": id, "kind": kind, "de": id, "en": "x", "state": "review", "s": 10.0, "d": 5.0, "reps": 3,
                                             "due": now + due * day, "last": now - last * day, **k}
    fake = {c["id"]: c for c in (
        card("w:tisch", "word", 20, 5, unit="a1-01"), card("w:stuhl", "word", -1, 12, unit="a1-02", lapses=3),
        card("m:dem", "mistake", 9, 2, topic="Dativ nach mit", lapses=1), card("m:einen", "mistake", 30, 1.5, topic="Akkusativ"),
        card("p:bitte", "phrase", 4, 3), card("w:heute", "word", 5, 0.2),  # (answered today, not due: not asked early)
        card("w:fort", "word", -3, 9, suspended=True), {**card("m:neu", "mistake", -1, 1), "state": "pending"},
        {**card("w:lernen", "word", -0.01, 0.01), "state": "learning"})}
    ids = lambda pick, topic="", n=10: [c["id"] for c in de.picked(fake, pick, topic, n, now)[0]]
    check(set(ids("weak")) == {"w:tisch", "w:stuhl", "m:dem", "m:einen", "p:bitte", "w:lernen"},
          f"a chosen set takes cards Review may ask, due or answered a day or more ago: none answered today, suspended or pending ({ids('weak')})")
    check(ids("weak") == ["w:stuhl", "w:tisch", "p:bitte", "m:dem", "m:einen", "w:lernen"], f"…the closest to being forgotten first ({ids('weak')})")
    check(ids("lapsed") == ["w:stuhl", "m:dem"] and ids("mistakes") == ["m:dem", "m:einen"] and ids("phrases") == ["p:bitte"]
          and set(ids("words")) == {"w:tisch", "w:stuhl", "w:lernen"}, "…the most forgotten, or one kind")
    check(ids("mistakes", "dativ") == ["m:dem"] and ids("words", "a1-02") == ["w:stuhl"] and len(ids("weak", n=2)) == 2 and de.picked(fake, "weak", "", 2, now)[1] == 6
          and len(de.picked(fake, "weak", "", 500, now)[0]) <= D.PICK_MAX, "…narrowed by a topic or a unit, cut to n, with how many there are")
    real_cards, real_ready = de.cards, de._cards_ready
    de.cards = lambda *a, **k: fake
    de._cards_ready = lambda *a, **k: None  # (the queue's migrations would save the stand-in cards)
    try:
        got = answer(lambda: ag.page_label("#/de/review?pick=mistakes&topic=Dativ nach&n=5"))
        check(isinstance(got, tuple) and got == ("#/de/review?pick=mistakes&topic=Dativ%20nach&n=5", "Review · your mistakes about Dativ nach (1)") and A.page_key(got[0]) == "review",
              f"the teacher opens a set as Review's card, its topic encoded ({got})")
        check(answer(lambda: ag.page_label("#/de/review?pick=weak"))[1] == "Review · your weakest cards (6)", "…the weakest, ten without n")
        bad = ["#/de/review?pick=nope", "#/de/review?pick=weak&n=0", "#/de/review?pick=weak&n=99", "#/de/review?pick=weak&x=1", "#/de/review?pick=phrases&topic=zzz"]
        errs = [raises(lambda h=h: ag.page_label(h), ValueError) for h in bad]
        check(all(errs) and "pick=<weak|lapsed|words|phrases|mistakes>" in str(errs[0]) and "look_up review" in str(errs[-1]),
              "…and an unknown set, a count out of range or a set with no card is refused, saying the form or where to look")
        lk = call("look_up", what="review", id="mistakes:Dativ")["text"]
        check("1 card can be asked now" in lk and "#/de/review?pick=mistakes&topic=Dativ&n=" in lk and "1. m:dem (mistake, Dativ nach mit) · due in 9 d · 1 lapse · recall " in lk,
              f"look_up review with a set lists its cards and the address that opens them ({lk[:300]!r})")
        lk = call("look_up", what="review", id="lapsed")["text"]
        check("the most forgotten first" in lk and lk.index("w:stuhl") < lk.index("m:dem") and "due now" in lk, "…the most forgotten first, with when each is due")
        check(call("look_up", what="review", id="nope")["isError"] and "none of their cards can be asked now" in call("look_up", what="review", id="phrases:zzz")["text"],
              "…an unknown set is an error; an empty one says so")
        check("look_up review with id <weak|lapsed|words|phrases|mistakes>[:<topic>]" in call("look_up", what="review")["text"], "and look_up review says a set can be chosen")
        code, out = de.get("review", {"pick": "lapsed", "n": "1", "limit": "60"})
        check(code == 200 and [c["id"] for c in out["cards"]] == ["w:stuhl"] and out["picked"] == {"pick": "lapsed", "topic": "", "of": 2, "label": "the cards you keep forgetting"},
              f"GET review?pick= serves the set, with what it is and how many there are ({out.get('picked')})")
        check(de.get("review", {"pick": "nope"})[0] == 400, "…and refuses an unknown one")
    finally:
        de.cards, de._cards_ready = real_cards, real_ready
    rjs = (HERE.parent / "static" / "js" / "review.js").read_text(encoding="utf-8")
    check('mode.startsWith("pick=")' in rjs and "No cards in this set" in rjs and "href: picking ? `#/de/review?${mode}`" in rjs,
          "Review's page asks for the set, says when it is empty, and its sitting's report opens the same set")
    main = (HERE.parent.parent / "static" / "js" / "main.js").read_text(encoding="utf-8")
    check(r"route(/^\/de\/vocab(?:\?(.*))?$/" in main and r"route(/^\/de\/review(?:\?(more|ahead|pick=[^#]*))?$/" in main and r"route(/^\/de\/review\/cards$/" in main,
          "…and the router takes them (main.js)")

    # The words page's panel line before the first save; the pages' contexts.
    check(ag.stage_work("unit:a1-02/words") == "Nothing saved on it yet (words are saved every 5)." and "words are saved every 5" in ag.stage_work("words:A2"),
          "a words page with nothing saved says words are saved every 5 (the page's learning line says where they are)")
    js = {n: (HERE.parent / "static" / "js" / f"{n}.js").read_text(encoding="utf-8") for n in ("unit", "review", "vocab", "wordbank")}
    check("how.onState?.(" in js["unit"] and js["unit"].count("onState: (line)") == 1 and js["wordbank"].count("onState: (line)") == 1 and "learning } : {}" in js["unit"]
          and "new_words_today" in js["unit"] and "new_words_today" in js["wordbank"] and "look_up word_bank level ${L}" in js["wordbank"]
          and "(${p.id})" not in js["wordbank"],
          "the words pages: a batch under way and today's new words in their context; the word bank's packs by count, their ids look_up's (R45)")
    check("given: given.slice(0, 120)" in js["review"] and "Review's card list (all their cards; not a sitting)" in js["review"] and "context(c, latest)" in js["review"]
          and "a unit's \"held\" is 3+ days and an answer on a later day" in js["review"], "Review: what was answered sent with the grade, the card list's own context, the counts as they are now")
    check("render(view, query" in js["vocab"] and "...(title ? { title } : {})" in js["vocab"], "Vocabulary: an exercise from its address, named in its report")


def check_tests_area(tmp, A, day):
    old, old_tests = day.d, os.environ.get("ESZETT_TESTS")
    day.d = dt.date.today()  # (results are dated by the clock: a test's page card of the day is today's)
    os.environ["ESZETT_TESTS"] = str(tmp / "ct-tests")
    try:
        _check_tests_area(tmp, A, day)
    finally:
        day.d = old
        if old_tests is None:
            os.environ.pop("ESZETT_TESTS", None)
        else:
            os.environ["ESZETT_TESTS"] = old_tests


def _check_tests_area(tmp, A, day):
    """A unit's Check, Test out, the mixed reviews, a level's Prüfung (its written test, its sets, Sprechen and Schreiben)
    and the practice tests as the teacher knows them (R44, the check-tests area's gaps 97-114): the map's line; get_unit
    check and testout, and look_up mixed_reviews, pruefung and practice_tests, against the content and the pages' own
    rules; the addresses that open each part, or the page that holds it pointed at it (never one that starts a clock);
    what each records and how it reaches the teacher, in a short line with its id, and the detail to look up; the pages'
    own context; the reminders' check and test events; get_card on a test's page card."""
    import tandem_know as K
    import deutsch
    de = api(tmp / "ct1")
    ag = de.agentic
    de.post("ag/enter", {})
    call = lambda name, **i: ag.tool(name, i)
    units = {uid: de.unit(uid) for uid in de.order if de.unit(uid)}
    lj = HERE.parent / "static" / "js"
    js = {n: (lj / n).read_text(encoding="utf-8") for n in ("unit.js", "path.js", "exam.js", "mix.js", "tests.js")}
    main = (HERE.parent.parent / "static" / "js" / "main.js").read_text(encoding="utf-8")

    # The map (a): two lines, the kinds by name, the lookups named; the prompt's wrong statements corrected in place.
    line = A.COURSE_MAP["check-tests"]
    check(line.count("\n") == 1 and all(x in line for x in ("12 grammar, 8 words", "80%", "Test out", "not clear", "every fourth unit",
                                                            "look_up mixed_reviews", "Prüfung", "look_up pruefung", "places nothing", "look_up practice_tests"))
          and not re.search(r"[a-c]\d-\d\d", line), f"the map's check-tests line: the Check, Test out, the mixed reviews, the Prüfung and practice tests, by kind ({line!r})")
    check("or exam files" not in A.AG_PROMPT and "the unit's Test out or a level test" not in A.PLAN_SYSTEM and "places nothing" in A.PLAN_SYSTEM
          and "the mixed review after a unit," not in A.PLAN_SYSTEM, "the prompts no longer say the teacher reads exam files, that a level test places, or that every unit has a mixed review (106)")
    desc = json.dumps(A.TOOLS)
    check(all(x in desc for x in ("pruefung", "practice_tests", "mix:<unit>@<when>", "level:<L>/<set>@<when>", "tests:<id>@<when>", "?part=<written|sprechen|schreiben",
                                  "?try=<when>", "?attempt=<n>", "practice test's part and a conversation", "check: a unit's Check | test:"))
          and "a level test #/de/level" not in desc, "the tools say the lookups, the result ids, the addresses, what reports itself and the reminders' test event")

    # get_unit check, every unit (97): what its Check is, by unit.js's own draw.
    uj = js["unit.js"]
    check(f"g.exercises.map((_, k) => [gi, k])), {K.CHECK_GRAMMAR})" in uj and f'.filter(([w]) => w.pos !== "num"), {K.CHECK_WORDS}, ([, k]) => [-1, k])' in uj,
          "the Check's make-up in the lookup is unit.js's own (12 grammar exercises from all of them, 8 words, never a number)")
    # It is a test (a): no hint, no English line, no key while it runs (nor in the teacher's context); the keys with the
    # result. A retake after a failed try (or one started over) draws first from what that try didn't ask: pick, in node.
    cj = (lj / "common.js").read_text(encoding="utf-8")
    check("test: true, onResult" in uj and "ownKey(`check-seen:${id}`)" in uj and "store.set(CHECK_SEEN(id), r.passed ? null : q)" in uj and "store.set(CHECK_SEEN(id), q)" in uj
          and "keysFold(past.wrong || [])" in uj and "with the keys" in uj and "It's a test: no hints" in uj
          and "ex.hint && !test" in cj and 'ex.type === "gap" && !test' in cj and "!ok && !test && ex.type" in cj and "ex.explain && !test" in cj
          and "if (!test) out.key" in cj, "the Check is a test: no hint, English line, key or explanation while it runs, nor a key in the context; the keys come with its result")
    pk = next((x.strip() for x in uj.splitlines() if x.strip().startswith("const pick = (arr, n, as")), "")
    op = next((x.strip() for x in cj.splitlines() if x.strip().startswith("const opt = (k, i")), "")
    pjs = ("const seen = new Set(['0,1', '0,2', '-1,3']);\n" + pk + "\nlet ok = true;\n"
           "for (let t = 0; t < 50; t++) { const g = pick([[0, 0], [0, 1], [0, 2], [0, 3]], 2).map(String).sort(), g4 = pick([[0, 0], [0, 1], [0, 2], [0, 3]], 4).map(String);"
           " const w = pick([['a', 3], ['b', 4]], 1, ([, k]) => [-1, k]);"
           " ok = ok && g.join(';') === '0,0;0,3' && g4.length === 4 && g4.slice(0, 2).every((x) => !seen.has(x)) && w[0][0] === 'b'; }\n"
           "const ex = { answer: 1 }; const marks = (test) => { const opt = eval(" + json.dumps("(" + op[len("const opt = "):].rstrip(";") + ")") + "); return [0, 1, 2].map((k) => opt(k, 2)).join(' '); };\n"
           "console.log(JSON.stringify([ok, marks(false), marks(true)]));")
    import subprocess
    try:
        got = json.loads(subprocess.run(["node", "-e", pjs], capture_output=True, text=True, timeout=30).stdout)
    except Exception as ex:
        got = repr(ex)
    check(got == [True, "dim right wrong", "dim dim wrong"], f"…a retake draws the questions the failed try didn't ask first, then the rest; a choice in a test shows only the pick as wrong (run in node) ({got})")
    check('$$(".past-result, .check-keys-fold", body).forEach((x) => x.remove())' in uj,
          "…Start on an earlier try's result (?try=) takes its keys off the page too, not only its result")
    at = uj.find("function checkResult(")
    cr = uj[at:uj.index("\n}\n", at) + 2] if at >= 0 else ""
    try:
        got = json.loads(subprocess.run(["node", "-e", cr + "const was = checkResult({ ok: false, answer: 'a', judged: true, explain: 'No: den.' }, null);"
                                         " console.log(JSON.stringify([checkResult({ ok: false, answer: 'a', judged: true }, was).judge,"
                                         " checkResult({ ok: true, judged: true, explain: 'Right too.' }, was).judge ?? null, checkResult({ ok: false, judged: true }, null).judge ?? null]))"],
                                        capture_output=True, text=True, timeout=30).stdout)
    except Exception as ex:
        got = repr(ex)
    check(got == ["No: den.", None, None], f"…Claude's word on a disputed item survives the Check resumed (its verdict restored without it), and a right one has none (run in node) ({got})")
    errs = []
    for uid, u in units.items():
        t = call("get_unit", unit=uid, step="check")["text"]
        g = sum(len(x.get("exercises") or []) for x in u.get("grammar") or [])
        w = sum(1 for x in u.get("words") or [] if x.get("pos") != "num")
        if f"12 of the unit's {g} grammar exercises" not in t or f"8 of its words (of {w})" not in t or f"#/de/unit/{uid}/check" not in t or len(t) > K.CAP:
            errs.append(uid)
    check(not errs, f"get_unit check, every unit: its grammar exercises and words counted from the unit, its address ({errs[:3]})")
    gc = call("get_unit", unit=UID, step="check")["text"]
    check(all(x in gc for x in ("no key, explanation, hint or English line", "come with the result", "asks first what that try didn't", "Finish once all 20",
                                "waits in their browser", "Start over", "as often as they like", "moves the current unit on",
                                "look_up pruefung", "get_result check:")), f"…what it is: a test (keys with the result), retakes asking what the last didn't first, Finish, kept in the browser, the Prüfung after it ({gc[:160]!r})")

    # A Check's try (98): right of how many, its time, its wrong answers kept; the report's line, the lookup's detail.
    u = units[UID]
    w0 = next(x for x in u["words"] if x.get("pos") == "noun")
    wrong = [{"item": "Ich ___ Anna.", "answer": "bin", "expected": "heiße", "topic": "Verben"},
             {"item": f"{w0['en']} (with article)", "answer": "Tisch", "expected": w0["de"], "topic": "Wortschatz"}]
    t0 = time.time() - 1
    de.post(f"unit/{UID}/check", {"score": 0.9, "missed_topics": ["Verben", "Wortschatz"], "right": 18, "n": 20, "wrong": wrong, "secs": 400})
    tr = de.state()["units"][UID]["check"]["tries"][-1]
    check(tr.get("right") == 18 and tr.get("n") == 20 and tr.get("secs") == 400 and tr.get("wrong") == wrong, f"a Check's try keeps right of how many, its time and its wrong answers ({tr})")
    rep = ag.report(t0)
    at = int(tr["ts"])
    check(f"Check, {de.meta[UID]['title']} ({UID}): 90% (18 of 20 right), passed" in rep["text"] and f"words ({w0['de']})" in rep["text"] and "(active 7 min)" in rep["text"]
          and f"(details: get_result check:{UID}@{at})" in rep["text"] and len(rep["text"].splitlines()[1]) < 320,
          f"…its report: right of how many, the words missed by name, its time, its result's id, in one short line ({rep['text'][:300]!r})")
    r = call("get_result", id=f"check:{UID}@{at}")["text"]
    check("\"Ich ___ Anna.\": they wrote \"bin\", key \"heiße\" (Verben)" in r and f"Words missed: {w0['de']}" in r and f"#/de/unit/{UID}/check?try={at}" in r,
          f"…get_result check: each wrong answer, what they wrote, the key, the words missed ({r[:200]!r})")
    for i in range(6):
        de.post(f"unit/{UID}/check", {"score": 0.5, "missed_topics": ["Verben"], "wrong": wrong[:1], "right": 10, "n": 20})
    ag.report(time.time() - 60)  # (told: the Test out below is the next report's only line)
    tries = de.state()["units"][UID]["check"]["tries"]
    check(all("wrong" not in x for x in tries[:-deutsch.TRIES_WRONG]) and all(x.get("wrong") for x in tries[-deutsch.TRIES_WRONG:]),
          "…only the last few tries keep their wrong answers (state.json stays small)")
    gc = call("get_unit", unit=UID, step="check")["text"]
    check(gc.count("- Result of ") == 3 and f"#/de/unit/{UID}/check?try={int(tries[-1]['ts'])}" in gc, "get_unit check lists its last results, each with the address that shows it")
    check(js["unit.js"].count("wrong, secs: Math.round(pageSecs(host) - from)") == 1 and "expected: r.expected" in uj and "right, n: items.length" in uj,
          "unit.js sends the Check's right, how many, its wrong answers and its active time")

    # The pages' own context (109): the start screen, a Check under way, Test out's parts, a clear unit.
    check("On the Check's start screen, not started." in uj and "Taking ${testout ? \"Test out's Check\" : \"the Check\"}" in uj and "resumed from an earlier visit" in uj
          and "of ${items.length} answered. No answers or hints on its questions." in uj and "the Check ${partLine(\"check\")}; the conversation" in uj
          and "This unit is clear already: the page says there is nothing to test out of." in uj, "the Check's and Test out's page context: where it stands, how far, a clear unit")

    # Test out (104, 105): refused on a clear unit; its head; a part's report says it was Test out's and what is still to pass.
    u2 = de.order[1]
    t0 = time.time() - 1
    de.post(f"unit/{u2}/check", {"score": 0.85, "testout": True, "right": 17, "n": 20})
    rep = ag.report(t0)
    check(f"Test out of {de.meta[u2]['title']} ({u2}), its Check: 85% (17 of 20 right), passed" in rep["text"] and "Test out still to pass: the conversation, the text" in rep["text"]
          and rep["receipts"] and rep["receipts"][0]["what"] == "Test out", f"a Test out part's report: that it was Test out's, how it went, what is still to pass ({rep['text'][:300]!r})")
    tg = call("get_unit", unit=u2, step="testout")["text"]
    check(all(x in tg for x in ("isn't clear", "can be taken again", "passing it there passes the unit's Check", "without using the day's new words", "Still to pass")),
          f"get_unit testout: for a unit not clear, a part taken again, its Check is the unit's, what passing does ({tg[:200]!r})")
    st = de.state()
    u3 = de.order[2]
    st["units"].setdefault(u3, {"steps": {}, "ex": {}, "check": {}, "words_seen": 0}).update(clear_kept=True)
    st["units"][u3]["check"] = {"best": 0.9, "passed": time.time(), "tries": []}
    de.save(st)
    r = call("open_page", href=f"#/de/unit/{u3}/testout")
    r2 = call("open_page", href=f"#/de/unit/{u3}/testout?part=write")
    check(r["isError"] and "nothing to test out of" in r["text"] and r2["isError"] and "clear already" in call("get_unit", unit=u3, step="testout")["text"]
          and not call("open_page", href=f"#/de/unit/{u2}/testout")["isError"], f"open_page refuses Test out on a clear unit, and get_unit says it's clear ({r['text'][:120]})")
    st = de.state()
    st["units"][u2]["testout"].update(speak={"score": 0.8, "ok": True, "ts": time.time()}, write={"score": 0.8, "ok": True, "ts": time.time()})
    de.save(st)
    t0 = time.time() - 1
    de.post(f"unit/{u2}/check", {"score": 0.9, "testout": True})
    rep = ag.report(t0)
    check("with it they tested out of the unit: it is clear, every section ready for you to mark, and its" in rep["text"] and "words went into Review as known" in rep["text"]
          and "Test out is settled" not in rep["text"] and "still to pass" not in rep["text"], f"…the part that settles it says the unit is clear and its words are in Review ({rep['text'][:300]!r})")

    # The mixed reviews (99, 112): only after every fourth unit; the lookup says which units each covers; a miss keeps its rule.
    mx = de.mix_points()
    lu = call("look_up", what="mixed_reviews")["text"]
    check(all(f"- after {x} (" in lu and f"#/de/mix/{x}" in lu for x in mx) and lu.count("- after ") == len(mx) and "the same set all day" in lu and len(lu) <= K.CAP,
          f"look_up mixed_reviews: exactly the units that have one, each with what it covers and its address ({len(mx)})")
    no = next(x for x in de.order if x not in mx)
    check(call("open_page", href=f"#/de/mix/{no}")["isError"], "open_page refuses a mixed review where there is none")
    m0 = mx[0]
    d = de.get(f"mix/{m0}", {})[1]
    check(all(re.fullmatch(rf"{it['unit']}/[a-z0-9-]+", it.get("point") or "") and any(g["id"] == it["point"].split("/")[1] for g in units[it["unit"]]["grammar"]) for it in d["items"]),
          "a mixed review's items each name their rule")
    it = d["items"][0]
    de.post(f"mix/{m0}/answer", {"i": 0, "ok": False, "item": "x ___", "answer": "a", "expected": "b", "topic": it["topic"], "point": it["point"]})
    de.post(f"mix/{m0}/answer", {"i": 1, "ok": True, "item": "y ___", "answer": "c", "expected": "c", "topic": "T", "point": "../etc"})
    de.post(f"mix/{m0}", {"score": 0.5, "missed_topics": [it["topic"]]})
    mt = int(de.state()["mix"][m0]["tries"][-1]["ts"])
    out = ag.handin(f"mix:{m0}")
    check(f"(details: get_result mix:{m0}@{mt})" in out["text"], f"a mixed review submitted: its line carries its result's id ({out['text'][:300]!r})")
    r = call("get_result", id=f"mix:{m0}@{mt}")["text"]
    check("\"x ___\": they wrote \"a\", key \"b\"" in r and f"#/de/grammar/{it['point']}/practice" in r and "2 answered, 1 right" in r,
          f"…get_result mix: each answer of that run, a miss with its rule's practice ({r[:200]!r})")
    rows = K.answers(de, lambda x: x.get("where") == f"mix:{m0}")
    check(rows[0].get("point") == it["point"] and "point" not in rows[1], "…the answers keep their rule (a malformed one is dropped)")
    hr = call("get_result", id=out["text"].split("get_result ")[-1].strip().rstrip(".)"))["text"] if "get_result handin:" in out["text"] else ""
    check(f"[rule {it['point']}]" in hr, f"…the submission's detail names each wrong answer's rule ({hr[:200]!r})")
    de.post(f"mix/{m0}/answer", {"i": 0, "ok": True, "item": "r ___", "answer": "c", "expected": "c", "topic": "T"})
    right = ag.handin(f"mix:{m0}")["text"]
    for i in range(K.HANDIN_WRONG + 2):
        de.post(f"mix/{m0}/answer", {"i": i, "ok": False, "item": f"w{i} ___", "answer": "a", "expected": "b", "topic": "T"})
    out = ag.handin(f"mix:{m0}")
    hr = call("get_result", id=out["text"].split("get_result ")[-1].strip().rstrip(".)"))["text"] if "get_result handin:" in out["text"] else ""
    check("\nWrong answers in full (of many, the first): get_result handin:" in out["text"] and "Every answer" not in out["text"]
          and f"Wrong ({K.HANDIN_WRONG + 2}): " in hr and "; +2 more" in hr and f'"w{K.HANDIN_WRONG - 1} ___"' in hr and f'"w{K.HANDIN_WRONG} ___"' not in hr
          and "\nDetails: get_result handin:" in right and "Wrong answers in full" not in right,
          f"…the submission's footer says what its lookup gives: the wrong answers in full, of many the first {K.HANDIN_WRONG} and a count; with none wrong, details alone (tandem-prompt-tools:4) ({out['text'][-90:]!r}, {right[-60:]!r}, {hr[:120]!r})")
    check(not call("open_page", href=f"#/de/mix/{m0}?try={mt}")["isError"] and call("open_page", href=f"#/de/mix/{m0}?try=1")["isError"]
          and "point: d.items[i].point" in js["mix.js"], "…a past review opens as they saw it; one that never was is refused; mix.js sends each answer's rule")

    # The Prüfung (100, 101, 103, 106): its parts by the content, the addresses that point the page at each, its label.
    for L in ("A1", "B1", "C1"):
        sets = K.exam_sets(de, L)
        lp = call("look_up", what="pruefung", level=L)["text"]
        check(all(f"  - {x['id']}: " in lp and f"#/de/level/{L}?part={x['id']}" in lp and f"{sum(len(t['questions']) for t in x['tasks'])} questions" in lp for x in sets)
              and ("Sprachbausteine" in lp) == any(x["part"] == "sprachbausteine" for x in sets) and all(f"?part={p}" in lp for p in ("written", "sprechen", "schreiben"))
              and "It places nothing" in lp and len(lp) <= K.CAP, f"look_up pruefung {L}: every set of the content with its questions and address, Sprachbausteine only where it has a set, the pass marks")
        r = call("open_page", href=f"#/de/level/{L}?part={sets[0]['id']}")
        check(not r["isError"] and f"Prüfung {L} · {sets[0]['title']}" in r["text"], f"open_page: the Prüfung {L} pointed at a set ({r['text'][:120]})")
        r = call("open_page", href=f"#/de/level/{L}/exam/{sets[0]['id']}")
        check(r["isError"] and f"#/de/level/{L}?part={sets[0]['id']}" in r["text"], "…a set's own address (it starts its clock) is refused, naming the address that points at it")
    for h, ok in (("#/de/level/A1", "Prüfung A1"), ("#/de/level/A1?part=written", "Prüfung A1 · Written"), ("#/de/level/A1?part=sprechen", "Prüfung A1 · Sprechen"),
                  ("#/de/level/A1?part=nope", None), ("#/de/level/A1?try=5", None)):
        r = call("open_page", href=h)
        check((r["isError"] if ok is None else (not r["isError"] and ok in r["text"])), f"open_page {h}: {ok or 'refused'} ({r['text'][:100]})")
    check("The A1 test" not in call("open_page", href="#/de/level/A1")["text"], "the Prüfung's card is called so, not \"The A1 test\"")

    # The written test (98): its try, its report, its detail; where the Prüfung stands.
    t0 = time.time() - 1
    de.post("level/A1/test", {"score": 0.5, "missed_topics": ["Perfekt", "Wortschatz"], "right": 20, "n": 40, "secs": 900, "wrong": wrong})
    lt = int(de.state()["levels"]["A1"]["tries"][-1]["ts"])
    rep = ag.report(t0)
    check("Prüfung A1, its written test: 50% (20 of 40 right), not passed (75% passes)" in rep["text"] and f"words ({w0['de']})" in rep["text"]
          and f"(details: get_result level:A1@{lt})" in rep["text"] and "- Prüfung A1: 0 of 5 parts passed; not yet: written, Lesen, Hören, Sprechen, Schreiben" in rep["text"]
          and rep["receipts"][0]["what"] == "Written test", f"the written test's report, its id, and where the Prüfung stands ({rep['text'][:400]!r})")
    r = call("get_result", id=f"level:A1@{lt}")["text"]
    check("they wrote \"bin\"" in r and f"#/de/level/A1?try={lt}" in r and not call("open_page", href=f"#/de/level/A1?try={lt}")["isError"],
          "…get_result level: its wrong answers; its past result opens as they saw it")
    check("right, n: items.length, wrong, secs" in js["path.js"] and "pruefung" in js["path.js"] and "The learner is taking the written test" in js["path.js"]
          and "renderLevelTest(view, L, tryAt, pointAt)" in js["path.js"] and "m.renderLevelTest(v, L, at, part)" in main, "path.js: the written test's try, the Prüfung's context, ?part=")

    # A set of the course's (101): which, right of how many, passed, time; its detail from the content.
    s0 = K.exam_sets(de, "A1")[0]
    qs = [q for t in s0["tasks"] for q in t["questions"]]
    picks = [[0] * len(t["questions"]) for t in s0["tasks"]]
    right = sum(1 for q in qs if q["answer"] == 0)
    t0 = time.time() - 1
    de.post("level/A1/part", {"part": s0["part"], "score": right / len(qs), "set": s0["id"], "right": right, "total": len(qs), "secs": 600, "timeup": True, "answers": picks})
    rec = de.state()["levels"]["A1"]["sets"][s0["id"]]["tries"][-1]
    rep = ag.report(t0)
    pc = round(right / len(qs) * 100)
    check(rec["answers"] == picks and rec["timeup"] is True and f"Prüfung A1, the {'Lesen' if s0['part'] == 'lesen' else 'Hören'} set \"{s0['title']}\": {right} of {len(qs)} right ({pc}%)" in rep["text"]
          and "time ran out" in rep["text"] and f"(details: get_result level:A1/{s0['id']}@{int(rec['ts'])})" in rep["text"] and "(active 10 min)" in rep["text"],
          f"a Prüfung set's report: which set, right of how many, passed or not, time run out, its id ({rep['text'][:300]!r})")
    r = call("get_result", id=f"level:A1/{s0['id']}@{int(rec['ts'])}")["text"]
    miss = next(q for q in qs if q["answer"] != 0)
    check(K._clean(miss["explain"], 140)[:60] in r and f"right \"{K._clean(miss['options'][miss['answer']], 50)}\"" in r and len(r) <= K.CAP,
          f"…get_result level:<L>/<set>: each question missed with what they picked, the key and why, from the content ({r[:200]!r})")
    check("set: s.id, right, total: qs.length, secs, timeup: timeUp, answers" in js["exam.js"] and "missed: missed.join(" in js["exam.js"] and "finish(true)" in js["exam.js"],
          "exam.js sends the set, right, total, time, time run out and the answers, and its context says the result and each miss")

    # Sprechen (102): the speaking exam's line says what the Prüfung counted it as.
    time.sleep(0.2)  # (after the set's report)
    t0 = time.time() - 1
    logline(de, "speak", "Prüfung B1 · 12 min", ts=time.time(), id="ex1", turns=6, mins=12, mode="exam")
    logline(de, "level", "B1 sprechen: 70%", ts=time.time() + 0.05, part="sprechen")
    rep = ag.report(t0)
    check("it counted as the B1 Prüfung's Sprechen: 70% (the best is kept; 60% passes)" in rep["text"] and rep["receipts"][0]["what"] == "Prüfung · Sprechen"
          and "- Prüfung B1:" in rep["text"], f"the Prüfung's Sprechen: the conversation's line says what it counted as ({rep['text'][:300]!r})")

    # Practice tests (107, 108, 103, 114): the lookup, the report with its attempt, the detail, the addresses.
    pack = json.loads((HERE.parent / "docs" / "example-test.json").read_text(encoding="utf-8"))
    check(de.post("tests/upload", {"name": "x.json", "text": json.dumps(pack)})[0] == 200, "(a practice test uploaded)")
    lesen = next(p for p in pack["parts"] if p["part"] == "lesen")
    time.sleep(0.2)  # (after the Sprechen's report)
    t0 = time.time() - 1
    res = de.post(f"tests/{pack['id']}/{lesen['id']}/result", {"answers": [[q["answer"] if k == 0 else "d" for k, q in enumerate(t["questions"])] for t in lesen["tasks"]], "secs": 300})[1]
    a = de.tests.attempts(pack["id"])["attempts"][-1]
    rep = ag.report(t0)
    check(f"Practice test {pack['title']}, its part {lesen['title']}: {res['right']} of {res['total']} right" in rep["text"] and "it counts for the B1 Prüfung's Lesen" in rep["text"]
          and f"(details: get_result tests:{pack['id']}@{int(a['ts'])})" in rep["text"] and rep["receipts"][0]["href"] == f"#/de/tests/{pack['id']}/{lesen['id']}?attempt=0"
          and "(active 5 min)" in rep["text"], f"a practice test's part: the test and part by name, right of how many, what it counted for, its attempt ({rep['text'][:400]!r})")
    r = call("get_result", id=f"tests:{pack['id']}@{int(a['ts'])}")["text"]
    q1 = lesen["tasks"][0]["questions"][1]
    check(K._clean(q1["explain"], 140)[:50] in r and "picked d" in r and f"?attempt=0" in r, f"…get_result tests: each question missed, what was picked, the key and why ({r[:200]!r})")
    lt_ = call("look_up", what="practice_tests")["text"]
    li = call("look_up", what="practice_tests", id=pack["id"])["text"]
    check(f"- {pack['id']}: " in lt_ and all(f"#/de/tests/{pack['id']}?part={p['id']}" in li for p in pack["parts"]) and f"tests:{pack['id']}@{int(a['ts'])}" in li
          and "counts for that level's Prüfung" in lt_, f"look_up practice_tests: theirs; with id each part's address and its attempts' ids ({li[:200]!r})")
    for h, ok in ((f"#/de/tests/{pack['id']}?part={lesen['id']}", f"Practice test · {pack['title']} · {lesen['title']}"),
                  (f"#/de/tests/{pack['id']}/{lesen['id']}?attempt=0", "attempt of"), (f"#/de/tests/{pack['id']}/{lesen['id']}", None),
                  (f"#/de/tests/{pack['id']}/{lesen['id']}?attempt=9", None), (f"#/de/tests/{pack['id']}?part=nope", None)):
        r = call("open_page", href=h)
        check((r["isError"] if ok is None else (not r["isError"] and ok in r["text"])), f"open_page {h}: {ok or 'refused'} ({r['text'][:120]})")
    tj = js["tests.js"]
    check("renderTest(view, id, pointAt)" in tj and "data-part=" in tj and "m.renderTest(v, id, part)" in main and "TESTS.md" not in tj.split("renderInventory")[1].split("renderTest")[0]
          and "format: \"a test is one .json file" in tj, "tests.js: a test pointed at a part; its page context gives the format's gist, not a file the teacher can't read")

    # Reminders (111): check is a unit's Check, never a mixed review; test is a Prüfung part or a practice test's part.
    rc_ = remind(de, when={"activity": "check"})["applied"][0]["id"]
    rt_ = remind(de, when={"activity": "test"})["applied"][0]["id"]
    logline(de, "check", f"mixed review after {m0}: 50%", ts=time.time() + 1)
    logline(de, "tests", "added foo", ts=time.time() + 1)
    ag.sweep()
    check(item(de, rc_)["status"] == "waiting" and item(de, rt_)["status"] == "waiting", "a reminder for their next Check or test: not a mixed review, not a test uploaded")
    logline(de, "level", "A1 lesen: 60%", ts=time.time() + 2, part="lesen")
    logline(de, "check", f"{UID}: 85% · passed", ts=time.time() + 2)
    ag.sweep()
    check(item(de, rc_)["status"] == "due" and item(de, rt_)["status"] == "due", "…a Prüfung part and a unit's Check")

    # get_card on a test's page card (110): what reported itself on it that day.
    r = call("open_page", href=f"#/de/unit/{UID}/check")
    ref = re.search(r"\((ag-\d{8}#\d+)\)", r["text"]).group(1)
    g = call("get_card", ref=ref)["text"]
    check("Reported on it that day:" in g and f"get_result check:{UID}@" in g, f"get_card on a Check's card: the tries reported that day, with their ids ({g[-300:]!r})")
    r = call("open_page", href="#/de/level/A1")
    g = call("get_card", ref=re.search(r"\((ag-\d{8}#\d+)\)", r["text"]).group(1))["text"]
    check("Reported on it that day:" in g and "its written test" in g, f"…on the Prüfung's card: its parts reported that day ({g[-300:]!r})")


def playground_cards_area(tmp, A, day):
    """The teacher's own cards of every kind, Saved and the Playground as the teacher knows them (R44, the
    playground-cards area's gaps 115-137): the map's lines and the catalog's corrected statements; what check_card refuses
    (a clock on a card that draws none) against the cards' own code; look_up saved and playground, get_result saved: and
    playground:, against the files; how a saved card done again and a Playground session's card report themselves (never
    as "Card …", the teacher's own); the saved mark on the teacher's cards; get_card's photo, result first and the
    conversation's review; the Playground's home as a view; the dossier's lines to bring back, said whose; the pages' own
    context (Saved, a saved card, a card's dialogue on the Speak page)."""
    import playground as P
    import tandem_know as K
    de = api(tmp / "pgc1")
    de.post("settings", {"auto_cards": False})
    ag, pg = de.agentic, de.playground
    de.post("ag/enter", {})
    call = lambda name, **i: ag.tool(name, i)
    lj = HERE.parent / "static" / "js"
    cjs = {n: (lj / "cards" / f"{n}.js").read_text(encoding="utf-8") for n in ("practice", "speak", "write", "read", "listen", "kit")}
    js = {n: (lj / n).read_text(encoding="utf-8") for n in ("drills.js", "speak.js", "playground.js")}

    # The map (a): two lines, by kind; the prompt's wrong statements corrected in place (117, 119).
    line = A.COURSE_MAP["playground-cards"]
    check("\n" not in line and all(x in line for x in ("Saved", "look_up saved", "The Playground", "own teacher", "outside Tandem", "look_up playground"))
          and not re.search(r"[a-c]\d-\d\d", line), f"the map's playground-cards line: Saved and the Playground, by kind ({line!r})")
    check("save any card of yours to their Saved page" not in A.AG_PROMPT and "a saved card done again or a Playground session's card (not yours)" in A.AG_PROMPT,
          "AG_PROMPT: what reports itself names a saved card done again and a Playground session's card, not as the teacher's (116)")
    check("a card of yours never moves a unit section's measure" in A.AG_PROMPT and "feeds the course's measures" not in A.AG_PROMPT
          and "feeds the course's measures" not in A.PLAN_SYSTEM and "a card's only skill estimates and mistakes" in A.PLAN_SYSTEM,
          "the prompts no longer say a card feeds the course's measures (119)")
    desc = json.dumps(A.TOOLS)
    check(all(x in desc for x in ("saved:<id>", "playground:<session>/<n>", "#/de/playground (its sessions run outside Tandem)", "(look_up saved)",
                                  "\"playground\", \"mixed_reviews\"", "a saved card done again, never a card of yours")),
          "the tools say the lookups, the result ids, the Playground's home and the reminder's playground event (131)")

    # The catalog (in the day's prompt): the clock, typed or written instead of spoken, a dialogue's help, a talk's
    # preparation, the Fix your mistakes step, words ticked; and the Playground teacher's Pictures paragraph (120-127).
    sp = ag.coach().system_prompt()
    check(all(x in sp for x in ('not on exercises, dialogue, lesson or words cards', '"Write it instead"', "takes typed turns",
                                '"help": "task|guide|model"', "Task only, English guide", '"prep_seconds": 30-180', "Fix your",
                                "Show the answers", "type each from its English until each was right 3 times (a miss takes one back and is typed again correctly), then tick which go into their review cards", "Wikimedia Commons", "(photo)")),
          "the catalog in the day's prompt says the clock, typed turns and Write it instead, the dialogue's help, prep_seconds, Fix your mistakes, the photo")
    check("the session's new words" not in sp, "…a words card isn't the session's")

    # check_card (123, 120, 126): a timer only where the card's page draws a clock, as cards/*.js do (every type checked).
    bodies = {}
    for src in cjs.values():
        for m in re.finditer(r"\n(?:export )?(?:async )?function (\w+)\(", src):
            rest = src[m.end():]
            bodies[m.group(1)] = rest[:re.search(r"\n(?:export )?(?:async )?function \w+\(|$", rest).start()]
    def clock(name, seen=()):  # (its own clock, or one its shared renderer draws: monologue, matchCard, writing's pad)
        b = bodies.get(name, "")
        return bool(re.search(r"\b(?:cardTimer|timer)\(", b)) or any(re.search(rf"\b{f}\(", b) and clock(f, seen + (name,)) for f in ("monologue", "matchCard", "writing", "pad")
                                    if f not in seen and f != name)
    wrong = [t for t in P.SKILL_OF if t not in P.META and clock(t) == (t in P.NO_CLOCK)]
    check(not wrong and set(P.NO_CLOCK) - set(P.META) == {"exercises", "dialogue", "lesson", "words"},
          f"NO_CLOCK is exactly the types whose card draws no clock in cards/*.js ({wrong})")
    beats = [{"partner": "Greets.", "task": "Ask for two rolls.", "guide": "Two rolls, please.", "model": "Zwei Brötchen, bitte."}] * 5
    good = {"exercises": {"items": [{"type": "gap", "prompt": "Ich ___ Anna.", "answers": ["heiße"]}] * 4},
            "dialogue": {"setting_en": "At a bakery.", "role": "Frau Huber, the baker. Uses 'Sie'.", "opener": "Guten Morgen!", "beats": beats},
            "lesson": {"body": "ich bin"}, "words": {"words": [{"de": "der Tisch", "en": "table"}]},
            "dictation": {"sentences": ["Ich bin Anna.", "Ich wohne in Wien.", "Das ist gut."]}}
    card = lambda t, **x: {"type": t, "title": "T", "level": "A1", "intro": "Do it.", **good[t], **x}
    check(all(raises(lambda t=t: P.check_card(card(t, timer=60)), P.CardError, "has no clock") for t in ("exercises", "dialogue", "lesson", "words"))
          and P.check_card(card("dictation", timer=60))["timer"] == 60, "a timer is refused on a card that draws no clock, kept on one that does (123)")
    check(P.check_card(card("dialogue", help="model"))["help"] == "model" and raises(lambda: P.check_card(card("dialogue", help="german")), P.CardError, '"help"'),
          "a dialogue card's help: task, guide or model (120)")
    check('GHELP.some(([k]) => k === spec.help) ? spec.help : "guide"' in cjs["speak"]
          and re.findall(r'\["(\w+)", "[^"]+"\]', re.search(r"const GHELP = (\[.*\]);", cjs["speak"]).group(1)) == list(P.DIALOGUE_HELP),
          "…the card starts on it, its levels the card's own (cards/speak.js GHELP)")
    pres = {"type": "presentation", "title": "T", "level": "B1", "intro": "x", "topic": "Reisen", "structure": ["a", "b"], "seconds": 90}
    check(P.check_card({**pres, "prep_seconds": 60})["prep_seconds"] == 60 and raises(lambda: P.check_card({**pres, "prep_seconds": 5}), P.CardError, "prep_seconds")
          and "prep: spec.prep_seconds" in cjs["speak"], "a short talk's prep_seconds: checked, and the card's Prepare countdown reads it (126)")
    # The catalog's ranges are what check_card takes: both ends kept, one past them refused (a listening card's lower end
    # is a dialogue's two voices: one speaker is an announcement).
    rng = lambda pat: tuple(map(int, re.search(pat, P.CATALOG).groups()))
    q = {"prompt": "?", "options": ["Richtig", "Falsch"], "answer": 0}
    probes = [("reading", rng(r"\((\d+)-(\d+) questions\)"), lambda n: {"text": {"title": "t", "format": "story", "body": ["x"]}, "questions": [q] * n}),
              ("listening", rng(r"use (\d+)-(\d+) speakers"), lambda n: {"lines": [{"who": "S0", "de": "Hallo."}], "questions": [q],
                                                                        "speakers": [{"name": f"S{i}", "gender": "f"} for i in range(n)]}),
              ("dictation", rng(r"\((\d+)-(\d+) sentences; checked"), lambda n: {"sentences": ["Ich bin da."] * n}),
              ("ear", rng(r"; (\d+)-(\d+) pairs\)"), lambda n: {"pairs": [{"options": ["Hütte", "Hüte"], "answer": 0}] * n}),
              ("shadowing", rng(r"repeat right after; (\d+)-(\d+) sentences"), lambda n: {"sentences": ["Ich bin da."] * n}),
              ("exercises", rng(r"batches: (\d+)-(\d+) items"), lambda n: {"items": [{"type": "gap", "prompt": "Ich ___ da.", "answers": ["bin"]}] * n}),
              ("translation", rng(r"\((\d+)-(\d+) parts"), lambda n: {"parts": ["I am here."] * n, "answers": ["Ich bin da."] * n}),
              ("picture", rng(r'"seconds": (\d+)-(\d+)\}'), lambda n: {"image": {"query": "q", "want": "w"}, "tasks": ["x"], "seconds": n}),
              ("presentation", rng(r'"seconds": (\d+)-(\d+),'), lambda n: {"topic": "t", "structure": ["a", "b"], "seconds": n})]
    takes = lambda t, body: not isinstance(answer(lambda: P.check_card({"type": t, "title": "T", "level": "A1", "intro": "x", **body})), Exception)
    off = [(t, lo, hi) for t, (lo, hi), mk in probes if not (takes(t, mk(lo)) and takes(t, mk(hi)) and not takes(t, mk(hi + 1))
                                                            and (t == "listening" or not takes(t, mk(lo - 1))))]
    check(not off and "(exercises: %d-%d gap" % dict((t, r) for t, r, _ in probes)["exercises"] in P.PG_PROMPT,
          f"the catalog's ranges (questions, speakers, sentences, pairs, items, parts, seconds) are check_card's ({off})")
    check(not takes("picture", probes[7][2]("90")) and not takes("presentation", probes[8][2](0)), "…a talk's or a photo's seconds is a whole number in range")
    old = {"type": "presentation", "title": "T", "level": "A1", "intro": "x", "topic": "t", "structure": ["a", "b"], "seconds": 30}
    sx = pg.new({})["id"]
    check("seconds" not in pg.add_card(sx, dict(old), again={"sid": sx, "n": 1, "ref": "x"})["card"]["spec"]
          and raises(lambda: pg.add_card(sx, dict(old, replace=True)), P.CardError, "seconds"),
          "…a stored card from before, done again, loses an odd seconds (the page's default) instead of being refused")

    # The cards' own reports (127-129, 133): the fix line never cut off, the goals not reached, the turns not right and the
    # help shown, the words added and left out; a role-play's and a dialogue's conversation kept for its review (121).
    check("export const fitSummary" in cjs["kit"] and cjs["write"].count("fitSummary(") == 2 and "fitSummary(`${kind}" in cjs["speak"]
          and ".slice(0, 700)" not in cjs["write"], "a free answer's summary is cut in its middle only: the fix line and what wasn't covered always reach the teacher (127)")
    check("Not reached: ${missed.join" in cjs["speak"] and "record: sid" in cjs["speak"], "a role-play card names the goals not reached and keeps its conversation's id (128)")
    check("Not right: ${wrong.join" in cjs["speak"] and "Help shown: ${shown.join" in cjs["speak"] and "turns: turns.map(({ n, said, better, ok })" in cjs["speak"],
          "a dialogue card names the turns not right, the help shown, and keeps its turns (129)")
    check("Left out: ${left.join" in cjs["practice"] and "list[i].de).join" in cjs["practice"], "a words card names the words added and left out (133)")
    check("Practised until each was typed right ${WORD_RIGHT} times" in cjs["practice"] and "Practice stopped early: ${learnt()} of ${list.length}" in cjs["practice"]
          and "missed: ${slips.join" in cjs["practice"] and "practice: said()" in cjs["practice"] and "score: null" in cjs["practice"] and "Practice skipped. " in cjs["practice"]
          and "wordRounds(g, WORD_RIGHT, was)" in cjs["practice"] and "meet(g, k + 1)" in cjs["practice"],
          "…and how its practice went: met one at a time, typed until each was right three times, the words missed, or that it was stopped or skipped; no score comes of it")

    # A Playground session's card (116, 117, 132): reported as one, with its id; the detail looked up; never "Card …".
    t0 = time.time() - 1
    s1 = pg.new({"minutes": 20, "focus": "Akkusativ"})["id"]
    pg.add_card(s1, card("exercises", title="Den oder der?"))
    res = {"score": 0.5, "summary": "2/4 right. Missed: 1. Ich sehe ___ Mann.", "answers": [{"ok": False, "answer": "der"}],
           "errors": [{"wrong": "Ich sehe der Mann.", "right": "Ich sehe den Mann.", "topic": "Akkusativ"}], "missed_topics": ["Akkusativ"]}
    pg.submit(s1, 1, res)
    out = ag.report(t0)
    check(f'Playground session card 1, "Den oder der?" (exercises; with the Playground teacher, not yours): 50%; missed: Akkusativ' in out["text"]
          and f"(details: get_result playground:{s1}/1)" in out["text"] and "Card: " not in out["text"]
          and out["receipts"][0]["href"] == f"#/de/playground/{s1}" and out["receipts"][0]["what"] == "Playground card",
          f"a Playground session's card: said whose, its score and topics, its id; the receipt opens its session ({out['text'][:200]!r})")
    g = call("get_result", id=f"playground:{s1}/1")["text"]
    check(all(x in g for x in ("with the Playground teacher, not you", "exercises · A1", "Score 50%", "Summary: 2/4 right", '"Ich sehe der Mann." → "Ich sehe den Mann." (Akkusativ)')),
          f"get_result playground: the card, its score, summary and mistakes ({g[:200]!r})")
    check(call("get_result", id=f"playground:ag-{day.d:%Y%m%d}/1")["isError"] and "get_card" in call("get_result", id=f"playground:ag-{day.d:%Y%m%d}/1")["text"],
          "…a card of the teacher's is get_card's")
    lp = call("look_up", what="playground")["text"]
    check(s1 in lp and "outside Tandem" in lp and "1 card (exercises)" in lp and "average 50%" in lp and "get_result playground:" in lp,
          f"look_up playground: what it is, their sessions with ids (117) ({lp[-200:]!r})")
    pg.add_card(s1, card("dialogue", title="Beim Bäcker"))
    pg.submit(s1, 2, {"score": 0.6, "summary": "Guided dialogue", "answers": {"record": "x1"}})
    check(de.recent(1)[0]["detail"].startswith("Beim Bäcker · dialogue"), "a dialogue card is logged as a dialogue, not a roleplay (132)")
    ag.report(time.time() - 1)  # (told: what follows is Saved's alone)

    # Saved (115, 116, 124): look_up saved lists them with ids, where each came from and its tries; a try reports itself.
    t0 = time.time() - 1
    d1 = de.post("pg/drills/save", {"sid": s1, "n": 1})[1]["drill"]
    de.post("pg/drills/attempt", {"id": d1["id"], "result": {**res, "score": 0.75, "summary": "3/4 right.",
                                                            "errors": [{"wrong": "Ich habe der Hund.", "right": "Ich habe den Hund.", "topic": "Akkusativ"}]}})
    out = ag.report(t0)
    check(f'Saved card "Den oder der?" (exercises, from a Playground session) done again from Saved: 75% (before: 50%); missed: Akkusativ' in out["text"]
          and f"(details: get_result saved:{d1['id']})" in out["text"] and out["receipts"][0]["href"] == f"#/de/drills/{d1['id']}"
          and out["receipts"][0]["what"] == "Saved card", f"a saved card done again: which, its earlier tries, its id ({out['text'][:220]!r})")
    g = call("get_result", id=f"saved:{d1['id']}")["text"]
    check(all(x in g for x in ("from a Playground session", f"#/de/drills/{d1['id']}", "Attempts (2): 50%", "75%", "The last attempt", "Summary: 3/4 right",
                               '"Ich habe der Hund." → "Ich habe den Hund."')), f"get_result saved: the card, every try, the last in full ({g[:240]!r})")
    sid = ag.add_card(card("exercises", title="sein"))["sid"]
    pg.submit(sid, 1, {**res, "summary": "1/4 right."})
    d2 = de.post("pg/drills/save", {"sid": sid, "n": 1})[1]["drill"]
    ls = call("look_up", what="saved")["text"]
    check(all(x in ls for x in (f"- {d2['id']} · exercises · A1 · \"sein\" · from your card {sid}#1 · done 1×: 50%", f"- {d1['id']} · exercises · A1 · \"Den oder der?\" · from a Playground session · done 2×",
                                "open_page #/de/drills/<id>", "get_result saved:<id>")), f"look_up saved: each with its id, kind, level, where from and tries (115) ({ls[:300]!r})")
    g = call("get_card", ref=f"{sid}#1")["text"]
    check(f"saved by the learner (#/de/drills/{d2['id']})" in g.split("\n")[0] and f"saved (#/de/drills/{d2['id']})" in ag.index_path.read_text(encoding="utf-8"),
          "a card the learner saved says so in get_card and cards.md (124)")
    check(not call("open_page", href=f"#/de/drills/{d2['id']}")["isError"], "…and opens as a view by that id")
    check(all(not call("look_up", what=w)["isError"] and len(call("look_up", what=w)["text"]) <= K.CAP for w in ("saved", "playground")), "…both lookups within the cap")

    # get_card (130, 121): a photo's want and description, not its file; the result first and never cut by a long card;
    # a dialogue card's conversation review.
    pg.add_card(sid, card("dialogue", title="Im Laden"))
    pg.submit(sid, 2, {"score": 0.4, "summary": "Guided dialogue, started with the English guide: 3 of 5 turns taken, 2 right.",
                       "answers": {"record": "20261206-101500", "help": "guide", "turns": [{"n": 1, "said": "Zwei Brötchen", "better": "Zwei Brötchen, bitte.", "ok": False}]},
                       "feedback": {"points": [{"point": "Zwei Brötchen, bitte.", "met": False}]}})
    g = call("get_card", ref=f"{sid}#2")["text"]
    check("Its conversation's review: #/de/speak/20261206-101500 (get_result speak:20261206-101500" in g and '"points"' in g and g.index("result:") < g.index("card:"),
          f"get_card on a dialogue card: the result first with its points, and where its review is (121, 130) ({g[:200]!r})")
    s = pg.session(sid)
    s["cards"].append({"n": 3, "state": "done", "spec": {"type": "picture", "title": "Markt", "level": "A2", "intro": "Describe it.",
                                                         "image": {"query": "market stall", "want": "a vegetable stall", "file": "img/x.jpg", "credit": "Someone",
                                                                   "license": "CC BY", "description": "A stall with tomatoes and a seller."},
                                                         "tasks": ["Was sehen Sie?"] + ["Beschreiben Sie das Bild. " * 30] * 8, "seconds": 90},
                       "result": {"score": 0.6, "summary": "Picture description, 40 words: " + "ok " * 200, "errors": []}, "created": time.time()})
    de._write(pg._path(sid), s)
    g = call("get_card", ref=f"{sid}#3")["text"]
    check("A stall with tomatoes" in g and "a vegetable stall" in g and "img/x.jpg" not in g and "CC BY" not in g and g.index("result:") < g.index("card:")
          and "Picture description, 40 words" in g and len(g) < A.GET_CARD_RESULT + A.GET_CARD_SPEC + 400,
          f"get_card on a picture card: what the photo shows, no file or credit; the result first, each part capped (130) ({len(g)})")

    # The Playground's home opens as a view; a session doesn't (136).
    r = call("open_page", href="#/de/playground")
    check(not r["isError"] and "Playground" in r["text"] and call("open_page", href=f"#/de/playground/{s1}")["isError"],
          f"open_page: the Playground's home as a view, never a session ({r['text'][:80]!r})")
    check(A.page_key("#/de/playground") not in A.CARD_PAGES, "…not a card of the day")

    # The dossier's lines to bring back, said whose (118): the teacher's last day of cards, their last Playground
    # session's, a saved card with its address; the Playground teacher's own as before.
    bb = "\n".join(pg._bring_back(de.cards(), tandem=True))
    check(f"- Your cards of {dt.date.today().isoformat()}, exercises \"sein\": Ich sehe der Mann. → Ich sehe den Mann. (Akkusativ)" in bb
          and "- Their last Playground session (" in bb and "with the Playground teacher), exercises \"Den oder der?\"" in bb and "Last session," not in bb,
          f"the teacher's dossier: its own last cards and their last Playground session, each said whose ({bb[:300]!r})")
    own = "\n".join(pg._bring_back(de.cards()))
    check("- Last session, exercises \"Den oder der?\"" in own and 'exercises "sein"' not in own and "Your cards" not in own, "…the Playground teacher's as before (its own sessions only)")
    de.post("pg/drills/attempt", {"id": d2["id"], "result": {"score": 0.2, "summary": "weak"}})
    check(f"- Weak saved card: sein (exercises; open_page #/de/drills/{d2['id']}), last 20%" in "\n".join(pg._bring_back(de.cards(), tandem=True))
          and "- Weak saved drill: sein (exercises), last 20%" in "\n".join(pg._bring_back(de.cards())), "…a weak saved card with the address that opens it (115)")
    check("pg._bring_back(cards, tandem=True)" in Path(A.__file__).read_text(encoding="utf-8"), "…and the Coach's dossier asks for the teacher's lines")

    # The pages' own context (115, 134, 135): Saved says how many and points to the lookup; a saved card's attempt as
    # text with its errors; a card's dialogue on the Speak page says whose it is.
    dj = js["drills.js"]
    check("cards kept to do again: the Playground's and the teacher's" in dj and "look_up saved lists them with ids" in dj and "Playground cards to do again" not in dj,
          "the Saved page's context: what it holds, how many, the lookup")
    check("JSON.stringify(attempt)" not in dj and "attemptText(attempt)" in dj and "\\nErrors:\\n" in dj and "get_result saved:${d.id}" in dj,
          "a saved card's context: the attempt as text, its errors before its answer; in Tandem the card a lookup away (134)")
    check("your card's dialogue: its review goes back to your card" in js["speak.js"], "a card's guided dialogue on the Speak page says whose it is (135)")
    check("look_up playground lists them" in js["playground.js"], "the Playground's home in Tandem says its sessions run outside it (117)")


def repair_round(tmp, A, day):
    """The reviewers' problems with the knowledge round, each where it has to hold: addresses with a list or a topic open
    (and the page reads the topic whole); a submission's report is a line or two with its id, never the wrong answers nor a
    unit's whole standing, and its lookup has every kind of row; a lookup keeps every line within its cap; long lists say
    how to get the rest; page sections have caps of their own; a part's address follows the learner; the wordings."""
    import subprocess
    import tandem_know as K
    from deutsch import goals_needed, TESTOUT_GOALS
    de = api(tmp / "rr1")
    ag = de.agentic
    coach = ag.coach()
    de.post("ag/enter", {})
    call = lambda name, **i: ag.tool(name, i)
    href_of = lambda scope: next((p["href"] for p in ag.day_cards()["pages"] if p["scope"] == scope), None)
    units = {uid: de.unit(uid) for uid in de.order if de.unit(uid)}

    # Vocabulary on several units or levels (page_card's pattern took no comma); ?weak with none weak says so.
    for h in ("#/de/vocab?units=a1-01,a1-02", "#/de/vocab?units=a1-01,a1-02&which=weak&amount=30", "#/de/vocab?levels=A1,A2"):
        r = call("open_page", href=h)
        check(not r["isError"] and href_of("vocab") == h, f"open_page {h}: the Vocabulary card, at that exercise ({r['text'][:100]})")
    r = call("open_page", href="#/de/vocab?weak")
    check(not r["isError"] and "they have none yet" in r["text"], f"…?weak with no weak words says the page shows its list ({r['text'][:120]})")

    # A topic written as text: one address, encoded (page_label's _query); the page reads it whole (core.js raw route).
    for h, frag in (("#/de/speak?show=free&level=A2&topic=Mein letzter Urlaub", "topic=Mein%20letzter%20Urlaub"),
                    ("#/de/input?kind=listen&level=A1&topic=Im Café", "topic=Im%20Caf%C3%A9"),
                    ("#/de/input?kind=read&level=A1&topic=Essen, Trinken", "topic=Essen%2C%20Trinken"),
                    ("#/de/input?kind=read&topic=Wie%20geht's%3F", "topic=Wie%20geht%27s%3F"),
                    ("#/de/input?kind=read&level=A1&topic=Essen%20%26%20Trinken", "topic=Essen%20%26%20Trinken")):
        r = call("open_page", href=h)
        check(not r["isError"] and frag in (href_of(A.page_key(h)) or ""), f"open_page {h}: opens, its topic one encoded address ({r['text'][:90]}; {href_of(A.page_key(h))})")
    main = (HERE.parent.parent / "static" / "js" / "main.js").read_text(encoding="utf-8")
    core = (HERE.parent.parent / "static" / "js" / "core.js").read_text(encoding="utf-8")
    got = {}
    for start, h in (("^\\/de\\/speak(", "#/de/speak?show=free&level=A2&topic=Arbeit%20%26%20Freizeit"),
                     ("^\\/de\\/input(", "#/de/input?kind=read&level=A1&topic=Essen%20%26%20Trinken")):
        line = next(x for x in main.splitlines() if x.startswith("route(/" + start))
        rx, raw = line[len("route("):line.index("$/,") + 2], "{ raw: true }" in line
        js = (f"const R = {rx}; const m = R.exec({json.dumps(h[1:])}); const a = [...m].slice(1).map((x) => (x === undefined || {str(raw).lower()} ? x : decodeURIComponent(x)));"
              "console.log(JSON.stringify(Object.fromEntries(new URLSearchParams(a[1] || \"\")).topic));")
        out = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30)
        got[start] = json.loads(out.stdout) if out.returncode == 0 else out.stderr[:200]
    check(list(got.values()) == ["Arbeit & Freizeit", "Essen & Trinken"] and "(x === undefined || r.raw ? x : decodeURIComponent(x))" in core,
          f"…a topic with & reaches the Speak page's and Listen & read's form whole: their query isn't decoded before the page reads it ({got})")

    # A practice test's Schreiben: never its task with the clock running (write.js counts down as it opens).
    check("#/de/write?test=" not in json.dumps(A.TOOLS) and "#/de/tests/<id>?part=<part id>" in K.catalog(ag, "texts"),
          "the tools and look_up texts give a practice test's Schreiben as the test at its part, Start theirs (84)")

    # A submission's report: a line or two with its id (R45); the answers are its lookup's; no unit's whole standing.
    uid = "b2-03"
    gs = units[uid]["grammar"]
    coach.on_turn("ag:t", "user", "Los.", None)
    for i in range(14):
        g = gs[i % len(gs)]
        de.post(f"unit/{uid}/answer", {"key": f"{g['id']}:{i}", "ok": i % 3 == 0, "item": f"Ein ziemlich langer Satz mit einer Lücke ___ ({i}).",
                                         "answer": f"falsch {i}", "expected": f"richtig {i}", "topic": g["title"]})
    de.post(f"unit/{uid}/words", {"results": [{"de": w["de"], "grade": 1 if k < 4 else 3} for k, w in enumerate(units[uid]["words"][:10])], "end": True, "batch": 10})
    sub = ag.handin(f"unit:{uid}")
    t = sub["text"]
    rid = re.search(r"get_result (handin:\S+)", t)
    det = K.result(ag, rid.group(1)) if rid else ""
    check(len(t) <= HANDIN_REPORT and all(f"Rule {g['id']}: " in t for g in gs[:2]) and "missed the first time" in t and "Ein ziemlich langer Satz" not in t and "Where it stands now" not in t
          and det.count("Ein ziemlich langer Satz") >= 9, f"a busy grammar and words submission's report stays under {HANDIN_REPORT} characters: what, counts, the points "
          f"missed by name, its sections, its id; each wrong answer is get_result's ({len(t)}: {t!r})")
    (de.prog / "writing").mkdir(parents=True, exist_ok=True)
    def text_rec(wid, **rec):
        (de.prog / "writing" / f"{wid}.json").write_text(json.dumps({"id": wid, "ts": time.time(), "words": 60, "text": "Ich schreibe. " * 20,
                                                                    "feedback": {"errors": [], "band": 2}, **rec}), encoding="utf-8")
        t0 = time.time() - 0.5
        logline(de, "write", rec.get("title") or "Free writing", id=wid, words=60)
        return ag.report(t0)
    rep = text_rec("w-free", kind="free", title="Free writing")
    check(rep["text"] and "Where it stands now" not in rep["text"] and len(rep["text"]) < 400,
          f"a result on no unit (a free text) reports without any unit's standing ({len(rep['text'])}: {rep['text']!r})")
    rep = text_rec("w-pr", kind="pruefung", level="A1", label="E-Mail", title="Prüfung A1: Schreiben")
    check(rep["receipts"] and rep["receipts"][0]["what"] == "Prüfung · Schreiben", f"a Prüfung's Schreiben is named so on its receipt, as its Sprechen is ({rep['receipts']})")
    rep = text_rec("w-pt", kind="test", level="B1", label="Brief", title="Schreiben B1: Brief")
    check(rep["receipts"] and rep["receipts"][0]["what"] == "Practice test · Schreiben", f"…a practice test's too ({rep['receipts']})")

    # Each kind of row in a submission's lookup: drills, Real German (no "nothing wrong" where nothing can be), Sounds heard.
    de.post(f"unit/{UID}/speak-drill", {"kind": "lines", "result": {"n": 6, "ok": 4, "missed": ["Ich heiße Anna.", "Wie heißen Sie?"]}})
    sub = ag.handin(f"unit:{UID}/speak")
    det = K.result(ag, re.search(r"get_result (handin:\S+)", sub["text"]).group(1))
    check("Drill Your lines: 4 of 6 said" in det and f"get_result drill:{UID}/lines" in det and "Nothing in it was wrong" not in det,
          f"get_result handin of a drill run: the drill, how many said, where the missed sentences are ({det!r})")
    reals = units[UID]["real"]
    de.post(f"unit/{UID}/real", {"url": reals[0]["url"], "minutes": 20})
    de.post(f"unit/{UID}/real", {"url": reals[0]["url"], "undo": True})
    sw = ag.stage_work(f"unit:{UID}/real")
    seen = ag._since(de.state(), ag.data()).get("seen_in_passing") or ""
    check("taken back" in sw and "marked done by them" not in sw and "taken back" in seen and "marked done by them" not in seen,
          f"an item marked done then taken back reads only \"taken back\", on the panel line and in passing (67) ({sw!r}; {seen[:200]!r})")
    de.post(f"unit/{UID}/real", {"url": reals[0]["url"], "minutes": 15, "note": "gut"})
    sub = ag.handin(f"unit:{UID}/real")
    check("get_result handin:" not in sub["text"], f"…a submission of what they say they did outside has no lookup footer: it would say nothing more ({sub['text']!r})")
    claim = ag._claims(ag.data())[f"unit:{UID}/real"][-1]
    det = K.result(ag, f"handin:unit:{UID}/real@{claim['upto']}")
    check(reals[0]["title"][:30] in det and "Nothing in it was wrong" not in det, f"…its lookup names the item, never \"nothing wrong\" ({det!r})")
    item1 = units[UID]["sounds"]["items"][1]["de"]
    de.post(f"unit/{UID}/sounds/answer", {"i": 1, "ok": False, "answer": "die"})
    sub = ag.handin(f"unit:{UID}/sounds")
    det = K.result(ag, re.search(r"get_result (handin:\S+)", sub["text"]).group(1))
    check(f'"{item1}" heard as "die"' in det and "they wrote" not in det, f"…Sounds' takes are what was heard, not written ({det!r})")

    # Lookups within their cap without losing a line: a guided dialogue's every turn, a text's model answer.
    (de.prog / "sessions").mkdir(parents=True, exist_ok=True)
    long = "ein sehr langer Satz mit vielen Wörtern darin, " * 3
    turns = [{"who": "partner", "text": "Hallo"}] + [{"who": "you", "text": long, "aid": {"task": "Say something long about the weather " * 2, "help": "guide"}} for _ in range(10)]
    rec = {"id": "g-long", "ts": time.time(), "unit": "b2-03", "mode": "guided", "help": "guide", "title": "Lang", "minutes": 9, "turns": turns,
           "debrief": {"band": 3, "summary": long * 2, "next_focus": long, "goals_met": [], "errors": [{"you_said": long, "better": long, "topic": "Satzbau"} for _ in range(8)],
                       "turns": [{"n": k + 1, "ok": False, "said": long, "better": long, "notes": long} for k in range(10)]}}
    (de.prog / "sessions" / "g-long.json").write_text(json.dumps(rec), encoding="utf-8")
    r = call("get_result", id="speak:g-long")["text"]
    tl = next((x for x in r.splitlines() if x.startswith("Turns: ")), "")
    check(tl and "1. not right" in tl and ("10. not right" in tl or "more" in tl) and len(r) <= K.CAP and "Mistakes (8)" in r and "Next focus" in r,
          f"get_result speak: a 10-turn guided dialogue, all wrong, 8 mistakes: the turn-by-turn review arrives within the cap (4) ({len(r)}: {tl[:160]!r})")
    (de.prog / "writing" / "w-long.json").write_text(json.dumps({"id": "w-long", "ts": time.time(), "kind": "free", "words": 300, "text": long * 20, "task": long * 3,
                                                               "feedback": {"summary": long * 3, "model_text": "Das Modell. " * 80, "next_focus": long, "band": 3,
                                                                            "upgrades": [{"de": long} for _ in range(4)],
                                                                            "errors": [{"wrong": long, "right": long, "topic": "Satzbau", "why": long} for _ in range(10)]}}), encoding="utf-8")
    r = call("get_result", id="write:w-long")["text"]
    check(len(r) <= K.CAP and "Their text:" in r and "The model answer" in r and "Corrections (10)" in r and ("cut to fit" not in r or "writing/w-long.json" in r),
          f"get_result write: ten long corrections, the text and the model answer all arrive, cut inside, saying where the rest is (77) ({len(r)})")
    check(K.capped("a\n" + "x" * 5000, 300).startswith("a\n") and "cut to fit" in K.capped("a\n" + "x" * 5000, 300) and len(K.capped("a\n" + "x" * 5000, 300)) <= 300,
          "capped cuts inside an over-long line and says so, keeping the lines before it")
    longest = max((u for u in units if "speak" in K.steps_of(de, u)), key=lambda u: len(call("get_unit", unit=u, step="speak")["text"]))
    for kind, _, _ in K.speak_drills(units[longest]):
        de.post(f"unit/{longest}/speak-drill", {"kind": kind, "result": {"n": 9, "ok": 5, "misheard": 1, "missed": ["x"]} if kind != "talk" else
                {"prompt": "Talk", "takes": [{"limit": 45, "secs": 40, "words": 30, "wpm": 45, "pauses": 3, "longest": 2, "text": "Ich."} for _ in range(3)]}})
    for sid, mode in (("s-g1", "guided"), ("s-m1", "mission")):
        (de.prog / "sessions" / f"{sid}.json").write_text(json.dumps({"id": sid, "ts": time.time(), "unit": longest, "mode": mode, "help": "model" if mode == "guided" else None,
                                                                      "title": "T", "minutes": 8, "goals": [{"n": k, "text": "g"} for k in range(1, 6)], "turns": turns,
                                                                      "debrief": {"band": 2, "goals_met": [1, 2], "errors": [{"you_said": "a", "better": "b"}] * 5,
                                                                                  "turns": [{"n": 1, "ok": True}]}}), encoding="utf-8")
        logline(de, "speak", "T · 8 min", id=sid, turns=10, mins=8, mode=mode, unit=longest)
    sp = call("get_unit", unit=longest, step="speak")["text"]
    check(len(sp) <= K.CAP and "cut to fit" not in sp and "- Mission" in sp and "- Say it again" in sp, f"get_unit speak on the longest unit ({longest}), every part's state filled: whole, within the cap ({len(sp)})")

    # Long lists say how to get the rest: every C1 word bank pack can be found through look_up.
    ids, off, pages, worst = [], 0, 0, ""
    while pages < 10:
        r = call("look_up", what="word_bank", level="C1", offset=off)["text"]
        worst = max(worst, r, key=len)
        ids += re.findall(r"^- ([a-z0-9-]+): ", r, re.M)
        m = re.search(r"\+(\d+) more: look_up word_bank level C1 offset (\d+)", r)
        pages += 1
        if not m:
            break
        off = int(m.group(2))
    allc1 = [p["id"] for p in de.wordbank()["C1"]]
    check(sorted(ids) == sorted(allc1) and pages > 1 and len(worst) <= K.CAP and "cut to fit" not in worst and "more lines than fit" not in worst, f"look_up word_bank C1: every one of its {len(allc1)} packs, a page at a time, each page saying how to get the next (26) ({len(ids)}, {pages} pages)")
    check(K.paged(list("abcde"), 0, "look_up x", 2) == ["a", "b", "+3 more: look_up x offset 2"] and K.more([1, 2, 3], 2) == " +1 more", "…the paging and the count of the rest")

    # A word-order exercise has no prompt: what was asked is its words (the Check, the written test).
    bad = [(u, g["id"], i) for u, x in units.items() for g in x.get("grammar") or [] for i, ex in enumerate(g.get("exercises") or [])
           if not str(ex.get("prompt") or " / ".join(ex.get("words") or [])).strip()]
    uj, pj = (HERE.parent / "static" / "js" / "unit.js").read_text(encoding="utf-8"), (HERE.parent / "static" / "js" / "path.js").read_text(encoding="utf-8")
    check(not bad and 'item: r?.item || items[i].ex.prompt || (items[i].ex.words || []).join(" / ")' in uj and "expected: r.expected, item: r.item, ...(judge ? { judge } : {}) };" in uj and "results[i] = checkResult(r, results[i]);" in uj
          and 'item: x?.item || items[i].ex.prompt || (items[i].ex.words || []).join(" / ")' in pj,
          f"every exercise type gives what was asked (an order exercise its words), and the Check and the written test send it (98) ({bad[:3]})")
    check('"": they' not in "\n".join(K.wrong_lines({"wrong": [{"item": "", "answer": "Sie wohnen wo?", "expected": "Wo wohnen Sie?"}]})),
          "…a try kept before that prints no empty quotes")

    # A saved card: what it asks, its key and the last attempt's answers, in its lookup (115, 134).
    spec = {"type": "exercises", "title": "Den oder der?", "level": "A1", "intro": "Fill in.", "focus": ["Akkusativ"],
            "items": [{"type": "gap", "prompt": f"Ich sehe ___ Mann ({k}).", "answers": ["den"]} for k in range(4)]}
    did = de.post("pg/drills/save", {"spec": spec})[1]["drill"]["id"]
    de.post("pg/drills/attempt", {"id": did, "result": {"score": 0.5, "summary": "2/4", "answers": [{"ok": k % 2 == 0, "answer": "den" if k % 2 == 0 else "der"} for k in range(4)]}})
    r = call("get_result", id=f"saved:{did}")["text"]
    check('1. Ich sehe ___ Mann (0). → den; they: "den" ✓' in r and '2. Ich sehe ___ Mann (1). → den; they: "der" ✗' in r and len(r) <= K.CAP,
          f"get_result saved: each item asked, its key and what they answered last (115, 134) ({r[:300]!r})")

    # get_card on a page with no Submit: no submissions counted (93, 150).
    r = call("open_page", href=f"#/de/unit/{UID}/check")
    gc = call("get_card", ref=re.search(r"\((ag-\d{8}#\d+)\)", r["text"]).group(1))["text"]
    check("Submitted that day" not in gc and "\n\n" not in gc, f"get_card on a Check's card: no \"Submitted that day: 0 times\" (its parts report themselves) ({gc!r})")

    # Test out's conversation: the mission's first goals, as deutsch runs it (104, 81); its receipt says Test out (105).
    n_goals = min(TESTOUT_GOALS, len(units[UID]["speak"]["goals"]))
    to = call("get_unit", unit=UID, step="testout")["text"]
    check(f"first {n_goals} goals ({goals_needed(n_goals)} needed)" in to and "its goals met" not in to, f"get_unit testout: the conversation on the mission's first goals ({to[:400]!r})")
    (de.prog / "sessions" / "to-1.json").write_text(json.dumps({"id": "to-1", "ts": time.time(), "unit": UID, "mode": "mission", "testout": True, "title": "T",
                                                                "turns": turns[:3], "goals": [], "debrief": {"band": 1, "goals_met": [], "errors": []}}), encoding="utf-8")
    t0 = time.time() - 0.5
    logline(de, "speak", "T · 5 min", id="to-1", turns=2, mins=5, mode="mission", unit=UID)
    rc = ag.report(t0)["receipts"]
    check(any(x["href"] == "#/de/speak/to-1" and x["what"] == "Test out" for x in rc), f"Test out's conversation's receipt says Test out, as its text's does (105) ({rc})")

    # A reminder on a unit's speak section: a conversation with how it went and its id, a drill run.
    rid_ = ag.apply_plan([{"op": "remind", "text": "Speak again", "in_days": 3, "target": {"unit": UID, "section": "speak"}}])["applied"][0]["id"]
    x = next(x for x in ag.data()["timeline"] if x["id"] == rid_)
    ag._mutate(lambda d: [y.update(created=time.time() - 60) for y in d["timeline"] if y["id"] == rid_])
    goals = [{"n": 1, "text": "a"}, {"n": 2, "text": "b"}, {"n": 3, "text": "c"}]
    (de.prog / "sessions" / "m-2.json").write_text(json.dumps({"id": "m-2", "ts": time.time(), "unit": UID, "mode": "mission", "title": "T", "turns": turns[:4],
                                                               "stats": {"turns": 3}, "goals": goals, "debrief": {"band": 1, "goals_met": [1, 2], "errors": []}}), encoding="utf-8")
    de.post(f"unit/{UID}/speak-drill", {"kind": "lines", "result": {"n": 6, "ok": 6}})
    ag.sweep()
    notes = " ".join(n["text"] for n in item(de, rid_)["notes"] or [])
    check(re.search(r"had the unit's conversation \(2 of 3 goals met, 2 needed, \d+% of 70%; speak:m-2\)", notes) and f"{UID} · lines" in notes,
          f"a reminder on the speak section notes a conversation with its goals, score and id, and a drill run (problem 8) ({notes[:300]!r})")

    # Speech recognition missing: said in the heads of Speak and Sounds, and when a drill or Sounds is opened (20).
    real_stt = de.stt
    try:
        de.stt = type("Missing", (), {"status": lambda self: {"state": "missing"}})()
        sp, so = call("get_unit", unit=UID, step="speak")["text"], call("get_unit", unit=UID, step="sounds")["text"]
        r1, r2 = call("open_page", href=f"#/de/unit/{UID}/sounds")["text"], call("open_page", href=f"#/de/unit/{UID}/speak?part=lines")["text"]
        r3 = call("open_page", href=f"#/de/unit/{UID}/speak?part=mission")["text"]
        check(all("isn't set up" in x for x in (sp, so, r1, r2)) and "isn't set up" not in r3,
              "speech recognition missing: get_unit speak and sounds say so, and open_page on Sounds or a drill (not on a conversation, which can be typed)")
    finally:
        de.stt = real_stt

    # The Vocabulary address beside a unit's words: the ones they have met while some aren't (34).
    de.post(f"unit/{UID}/words", {"results": [{"de": w["de"], "grade": 3} for w in units[UID]["words"][:5]], "batch": 5})
    met = sum(1 for w in units[UID]["words"] if K.word_states(de, [w])["new"] == [])
    wu = call("get_unit", unit=UID, step="words")["text"]
    check(f"Vocabulary on the {met} words they have met" in wu and f"which=review&amount={met}" in wu and "which=all" not in wu
          and K.vocab_part("a1-01", 60, 60)["href"].endswith("which=all&amount=60") and "review: the words met that Review still asks" in K.catalog(ag, "vocabulary"),
          f"get_unit words: Vocabulary on the words met while some aren't, every word once all are; look_up vocabulary says what which= means ({met})")

    # The wordings the teacher reads, corrected in place (37, 6), and the say-it-again truth (11).
    sysp = coach.system_prompt()
    check("held 3+ weeks" not in sysp and "stable 3+ weeks in Review" in sysp and "Sounds, Speak drills or Real German" in A.AG_PROMPT
          and "never a review card or a section" in A.COURSE_MAP["words-review"] and sysp.count("never guess from the content files") == 1
          and "never guess" not in json.dumps(A.TOOLS), "the dossier's known words, the Submit list with the Speak drills, Vocabulary's line, \"never guess\" said once")
    check("has no Submit" in A.SPEAK_SUBMIT and "no Submit there" in call("get_unit", unit=UID, step="speak")["text"],
          "Say it again is said to be done on the conversation's own card, which has no Submit (11)")

    # A part's address follows the learner off it (the Speak step never sleeps; Listen only; a block's tab and run) (12, 64, 55).
    sk = uj.split("async function speakStep")[1].split("/* ===")[0]
    rd = uj.split("function read(body, ctx)")[1].split("/* ===")[0]
    spj = (HERE.parent / "static" / "js" / "sheet-practice.js").read_text(encoding="utf-8")
    check("history.replaceState(null, \"\", `#/de/unit/${id}/speak`)" in sk and "if (!drill) { keepHelp(); settle(); }" in sk and "settle();\n    store.set(ownKey(\"guided.help\")" in sk
          and "mounted = true;" in sk and '`#/de/unit/${id}/read${hideText ? "?part=listen" : ""}`' in rd
          and "`#/de/grammar/sheets/${sheet}/${bid}/practice`" in spj and spj.count("settle();") >= 4,
          "a part's address follows the learner: a drill closed or a help picked, Listen only, a block's tab or run, as the grammar step's switch does")

    # The course section: only its lines that moved, and no rule ids.
    coach.on_turn("ag:t", "user", "Weiter.", None)
    page = {"panel": "nothing open: the chat alone"}
    first = coach.context_block(page, "x", "", {}, "", session="s1")
    de.post(f"unit/{de.current_unit(de.state())}/answer", {"key": f"{units[de.current_unit(de.state())]['grammar'][0]['id']}:0", "ok": True, "item": "x", "topic": "y"})
    nxt = coach.context_block(page, "x", "", first[4], "", session="s1")
    course = nxt[0].split("course:")[1].split("\n" + "open card")[0] if "course:" in nxt[0] else ""
    check("course" in nxt[2] and "the rest: as in my last message" in course and "current unit:" not in course and "grammar rules" not in first[0],
          f"course after one answer: only the line that moved, the rest said to be as before; no rule ids ({course[:300]!r})")
    third = coach.context_block(page, "x", "", nxt[4], "", session="s1")
    check("course" not in third[2], "…and the next message, nothing moved, doesn't send it again")

    # A part's id said once when it is its name; an overflow note names the call that gets the rest.
    real_listing = de.tests.listing
    try:
        de.tests.listing = lambda: {"tests": [{"id": "t1", "title": "T", "exam": "Goethe", "level": "B1", "parts": [
            {"id": "lesen", "part": "lesen", "best": None}, {"id": "teil-2", "part": "hoeren", "best": 0.5}]}]}
        pt = K.catalog(ag, "practice_tests")
    finally:
        de.tests.listing = real_listing
    check("lesen not tried" in pt and "lesen lesen" not in pt and "teil-2 hoeren best 50%" in pt and "look_up word_bank with a level" in K.capped("x\n" + "y" * 4000, 300, "look_up word_bank with a level"),
          f"look_up practice_tests says a part's id once when it is its name; a cut answer names where the rest is ({pt[-120:]!r})")

    # Page sections have caps of their own (R45): a catalog a page holds is cut there, saying where the whole is.
    pk = {"panel": "card 1 of today on stage: \"Word bank C1\", a page of the course.", "page": "The C1 word bank",
          "packs": "; ".join(f"{p['title']} ({p['id']}): 0 of {len(p['words'])} learned" for p in de.wordbank()["C1"]), "words": "x, " * 1500}
    blk = coach.context_block(pk, "x", "", {}, "", session="s2")[0]
    pline = next((x for x in blk.splitlines() if x.startswith("packs: ")), "")
    check(len(pk["packs"]) > 6000 and len(pline) <= A.PAGE_CAP + 200 and "look_up" in pline and len(blk) <= CONTEXT_BUDGET,
          f"a page's catalog (the C1 word bank's packs, {len(pk['packs'])} characters) is cut to its cap with where the rest is; the block stays in budget ({len(pline)}, {len(blk)})")
    wb, pa, ex = ((HERE.parent / "static" / "js" / f"{n}.js").read_text(encoding="utf-8") for n in ("wordbank", "path", "explainers"))
    check("look_up word_bank level ${L}" in wb and "(sets and tests with their ids: look_up pruefung)" in pa and "[${x.id}]" not in pa.split("const pruefung =")[1][:600]
          and "(ids: look_up explainers)" in ex and "${u.grammar.length} on this step" in uj,
          "the word bank, the Prüfung, the explainers and the grammar step tell what is live, with the lookup that lists the rest (20, 107)")


# The budgets (R45): the system prompt and what one message carries. Measured on 6 Dec 2026, before the teacher's
# knowledge was built: AG_PROMPT 22,392 characters; a busy learner's whole context block 4,129. The map of the course's
# parts is the prompt's share of that knowledge (2,804 characters); what's left is the allowance for the areas' lines.
# Anything more is a lookup: get_unit, look_up, get_result (tandem_know.py).
PROMPT_BUDGET = 27000
CONTEXT_BUDGET = 4600
# Paid on every turn as well (measured on 6 Dec 2026 before this knowledge: the tools 14,163 characters as JSON, the planner's
# prompt 7,433, a busy learner's rendered system prompt about 37,700): the four lookup tools and the map came with it.
TOOLS_BUDGET = 19600
PLAN_BUDGET = 10700
SYSTEM_BUDGET = 44500
# A busy submission's report, characters at most: what it was, counts, the points missed by name, its sections, its id
# (a B2 unit's grammar on two rules and a batch of words with four missed: 607 characters; the same at the start of this
# round, with the wrong answers and the units' standing, about 2,900).
HANDIN_REPORT = 640


def busy_learner(tmp, day):
    """A learner in the middle of a day: a page card on stage with work on it, a card of the teacher's open, practice
    seen in passing, a submission the message carries, due reminders, waiting ones, tasks and a scratchpad. -> (coach,
    the page's context, the first block, the next one)."""
    de = api(tmp / "busy")
    ag, coach = de.agentic, de.agentic.coach()
    de.post("ag/enter", {})
    u = de.unit(UID)
    g0 = u["grammar"][0]["id"]
    ag.apply_plan([{"op": "scratch", "text": ("Working through Hallo! with them: words held back on 4, grammar ready but shaky on "
                                              "sein/heißen; wants short turns in the evening. Probe the verb endings again on "
                                              "Thursday. ") * 3}])
    ag.apply_plan([{"op": "remind", "text": f"Re-test the verb endings of {UID} ({k})", "on": day.d.isoformat(),
                    "target": {"unit": UID, "section": "grammar"}} for k in range(3)])
    ag.apply_plan([{"op": "remind", "text": f"Bring back the numbers, part {k}", "in_days": 2 + k} for k in range(8)])
    ag.apply_plan([{"op": "task", "text": f"Unit {UID}: the grammar step's second rule, then its practice ({k})",
                    "why": "the next open section", "target": {"unit": UID, "section": "grammar"}} for k in range(4)])
    coach.on_turn("ag:t", "user", "Hallo!", None)
    for i in range(8):
        de.post(f"unit/{UID}/answer", {"key": f"{g0}:{i}", "ok": i % 3 != 0, "item": f"Satz {i} ___.", "answer": f"a{i}", "expected": f"k{i}", "topic": "Verben"})
    de.post(f"unit/{UID}/words", {"results": [{"de": w["de"], "grade": 3} for w in u["words"][:5]], "batch": 5})
    for i in range(3):
        de.log_answer(f"read:{UID}", i != 1, {"item": f"Frage {i}", "answer": "x", "expected": "y"}, key=i)
    cards = de.cards()
    for cid in list(cards)[:6]:
        de.log_review(cards[cid], 3, "review", {})
    ag.add_card({"type": "exercises", "title": "sein und heißen", "level": "A1", "intro": "Fill the gaps.",
                 "items": [{"type": "gap", "prompt": f"Ich ___ Anna ({k}).", "answers": ["heiße"]} for k in range(4)]})
    ag.page_card(f"#/de/unit/{UID}/grammar", "teacher", f"{de.meta[UID]['title']} · Grammar")
    sub = ag.handin(f"unit:{UID}/read")
    # (the grammar step's own sections as unit.js sends them in Tandem, setContext and common.js exerciseContext)
    page = {"page": f"Unit {UID} · Grammar step (Hallo!)", "rules": f"{len(u['grammar'])} on this step, one tab each (ids and parts: get_unit {UID} grammar)",
            "rule_on_screen": f"{u['grammar'][0]['title']} [{g0}]", "showing": "its Exercises, More practice open below them",
            "this_rule": "6 of its 8 step exercises answered, 4 right; More practice 0 of 12 answered", "step": "6 of the step's 16 exercises answered (80% marks the step done)",
            "exercise": "Fill the gap: Ich ___ aus Berlin. (kommen)", "rule": u["grammar"][0]["title"], "state": "answered: \"kommst\", wrong; the key stays hidden",
            "panel": f'card 2 of today on stage: "Hallo! · Grammar", a page of the course (#/de/unit/{UID}/grammar), which you opened.',
            "stage_scope": f"unit:{UID}/grammar", "card_progress": "Your card that is open, not on stage now: 1 of 4 answered: 1. \"heiße\" (right)",
            "handed_in": [{"scope": sub["scope"], "from": sub["from"], "upto": sub["upto"]}]}
    first = coach.context_block(dict(page), "Hallo! · Grammar", "", {}, "", session="s1")
    coach.on_turn("ag:t", "user", "Und jetzt?", None)
    de.post(f"unit/{UID}/answer", {"key": f"{g0}:9", "ok": True, "item": "Satz 9 ___.", "answer": "a", "expected": "a", "topic": "Verben"})
    nxt = coach.context_block({k: v for k, v in page.items() if k != "handed_in"}, "Hallo! · Grammar", "", first[4], "", session="s1")
    return coach, page, first, nxt


def budgets(tmp, A, day):
    """The lean context's two budgets (R45): the system prompt with its map, and what one message carries for a busy
    learner (the whole block, as after a summary or a day's first message; and the next one, only what changed)."""
    coach, page, first, nxt = busy_learner(tmp, day)
    prompt = len(A.AG_PROMPT.replace("{course_map}", A.course_map()))
    rendered = len(coach.system_prompt())
    tools, plan = len(json.dumps(A.TOOLS)), len(A.PLAN_SYSTEM)
    print(f"info  sizes: AG_PROMPT with its map {prompt} (budget {PROMPT_BUDGET}); the rendered system prompt {rendered} (budget {SYSTEM_BUDGET}); "
          f"the tools {tools} (budget {TOOLS_BUDGET}); PLAN_SYSTEM {plan} (budget {PLAN_BUDGET}); a busy learner's context block {len(first[0])} "
          f"(budget {CONTEXT_BUDGET}), the next message's {len(nxt[0])}")
    check(prompt <= PROMPT_BUDGET, f"AG_PROMPT stays within its budget: {prompt} of {PROMPT_BUDGET} characters (a fact for one unit is a lookup, not a line here)")
    check(rendered <= SYSTEM_BUDGET, f"a busy learner's rendered system prompt (the catalog, the dossier) stays within its budget: {rendered} of {SYSTEM_BUDGET}")
    check(tools <= TOOLS_BUDGET, f"the tools' definitions, paid every turn, stay within their budget: {tools} of {TOOLS_BUDGET} (an address's options are the lookups')")
    check(plan <= PLAN_BUDGET, f"the planner's prompt stays within its budget: {plan} of {PLAN_BUDGET}")
    check(all(len(x) <= A.PAGE_CAP + 200 for k, x in ((k, "\n".join(__import__("tutor_base").readable({k: v}))) for k, v in page.items()
                                                       if k not in A.PAGE_BIG and k not in ("panel", "stage_scope", "handed_in"))),
          "…each of the page's own sections within its cap (A.PAGE_CAP; the text being worked on A.PAGE_BIG_CAP)")
    check(first[1] == "full" and len(first[0]) <= CONTEXT_BUDGET,
          f"a busy learner's whole context block stays within its budget: {len(first[0])} of {CONTEXT_BUDGET} characters (no inventories or result detail per message)")
    check(nxt[1] == "changes" and len(nxt[0]) < len(first[0]) // 2, f"…and the next message carries only what changed ({len(nxt[0])}: {nxt[2]})")
    check(all(x not in first[0] for x in ("Parts:", "get_unit with that step", "Daily time goal")), "…none of the lookups' answers ride along")


if __name__ == "__main__":
    sys.exit(main())
