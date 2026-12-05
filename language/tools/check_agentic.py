"""Check Teacher mode's server core (language/app/agentic.py and its wiring) against a throwaway progress folder, with
Claude stubbed out: the private store (locking, atomic writes, an unparseable or misshapen file never overwritten, two
processes at once); every timeline rule (in_days / on / when, due on or after and never moved, expiry, notes on work
done on a target, the limits, lateness); every `plan` op and its refusals; the gate (refused with its reason, done,
slipped, the unit done) and the unit payload's `teacher`; the container session for the teacher's cards; the server's
context sections through the Coach (hashed, since_last_time once, recent_chat for a lost session, the cap); report and the
learner's Hand in; the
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
    container(tmp, A, day)
    context(tmp, A, day)
    context_more(tmp, A, day)
    report_and_chat(tmp, A, day)
    completions(tmp, A, day, fake)
    handin_spans(tmp, A)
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
    with progress_at(tmp / "tl-srv"):
        tools(tmp, A, day, fake)
    with progress_at(tmp / "mr-srv"):
        memory_and_reset(tmp, A, day, fake, real_spawn)
    with progress_at(tmp / "sr"):
        after_reset(tmp, A, day)
    time_aware(tmp, A, day)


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
    r = ag.apply_plan([{"op": "reschedule", "id": c, "when": {"activity": "speak"}}, {"op": "reschedule", "id": a, "in_days": 2},
                       {"op": "reschedule", "id": c, "on": "2000-01-01"}])
    check(len(r["refused"]) == 3, "reschedule: to a day only, of a reminder still open, not to the past")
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
    check("k111111" not in json.dumps(ag.sections().get("tasks", "")), "only open tasks reach the teacher")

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
    big = {"page": {"text": "Wort " * 5000}}
    b, _, _, _, _ = coach.context_block(big, "Unit", "", {}, "", session="s1")
    check(len(b) <= A.CONTEXT_CAP + 60 and len(b) > 9000 and "(cut)" in b, f"the Coach's block is capped at {A.CONTEXT_CAP} ({len(b)})")
    b, _, _, _, _ = de.context_block(big, "Unit", "", {}, "")
    check(len(b) <= 8000 + 60, f"the tutor's cap is unchanged ({len(b)})")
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
    page = {"exam_mode": exam, "page": {"text": "Wort " * ((A.CONTEXT_CAP - alone + 1000) // 5)}}  # (too much with the rest, not alone)
    b, _, sent, _, h = coach.context_block(page, "Test", "", {}, "", session="s1")
    check(exam in b.split("(cut)")[0] and b.index(exam) < b.index("today"), "a running test's exam_mode comes first, never past the cap")
    check("page" not in sent and "page" not in h, "a section the cap cut isn't sent, nor hashed")
    _, kind2, sent2, _, _ = coach.context_block(page, "Test", "", h, "", session="s1")
    check(kind2 == "changes" and "page" in sent2, "…so it goes again with the next message")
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

    # Tandem's panel (teacher-mode.js tandemContext): its tabs, then what the learner closed, first among the page's
    # sections and after the server's; each cut to its length; "closed" gone isn't "no longer on screen".
    panel = '"Your cards · Today" (you opened it) in front; also open in a tab behind it: "Grammar · Der Artikel" (you opened it)'
    closed = 'The learner closed "Hallo! · Words", which you opened, without handing it in; what they did there, if anything, is in since_last_time (seen in passing).'
    page = {"page": "Eszett Tandem: the canvas", "canvas": "1. exercises · den", "panel": panel, "closed": closed}
    b, _, sent, _, h = coach.context_block(page, "Your cards · Today", "", {}, "", session="s1")
    order = [b.find(x) for x in ("reviews:", "panel:", "closed:", "page:", "canvas:")]
    check(all(i >= 0 for i in order) and order == sorted(order), f"the panel line, then closed, come after the server's sections and before the page's own ({order})")
    check(panel in b and "panel" in sent and "closed" in sent, "…whole, and sent")
    _, _, sent2, _, h2 = coach.context_block(page, "Your cards · Today", "", h, "", session="s1")
    check("panel" not in sent2 and "closed" not in sent2, "…once: the same tabs again are unchanged")
    b3, _, sent3, gone3, _ = coach.context_block({**{k: v for k, v in page.items() if k != "closed"}, "panel": "nothing open: the chat alone"},
                                                 "Nothing open", "", h2, "", session="s1")
    check("panel" in sent3 and "closed" not in gone3 and "No longer on screen: closed" not in b3, "…a change of tabs is sent; closed going isn't \"no longer on screen\"")
    b4, _, _, _, _ = coach.context_block({"page": "x", "panel": "p" * 5000, "closed": "   "}, "P", "", {}, "", session="s1")
    check("p" * A.PAGE_FIRST["panel"] in b4 and "p" * (A.PAGE_FIRST["panel"] + 1) not in b4 and "closed:" not in b4,
          "…a panel line from the page is cut to its length, and an empty closed line is left out")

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
          "…without the practice on the way, which waits for a hand-in or the next message")
    check([r["kind"] for r in out["receipts"]] == ["check"] and out["receipts"][0]["href"] == f"#/de/unit/{UID}/check",
          f"…one receipt, for the check, that opens it ({out['receipts']})")
    check("levelled" not in text and "Teacher's card" not in text and "pack-1" not in text, "…not housekeeping, not the teacher's own cards (the canvas reports those)")
    check("Where it stands now" in text and "read done" not in text and "read ready, 100% of 100%" in text, "…then the unit's sections against their bar")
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
    check(re.search(r"Vocabulary: 2 answers, \d wrong; the sitting reached its end\.", out["text"]) and "(active 2 min)" in out["text"] and out["upto"] >= t0 + 2
          and out["receipts"][0]["title"] == "Vocabulary", f"the exercise handed in: its answers and its end ({out['text'][:120]!r})")


# ----------------------------------------------------------------------------- reports: only real completions

def completions(tmp, A, day, fake):
    """The one table (Agentic.ACTIVITY): every kind the app logs is in it; practice on a page sends nothing by itself,
    however far the learner gets (a set or a batch finished, a sitting ended, a section crossing its bar); the learner's
    Hand in sends that page's work once, with one receipt and the section's state; what they never hand in goes with
    their next message, seen in passing, and isn't repeated after a later hand-in; a submission (a Check, a writing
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
    check(got == ["progress", "handin", "progress", "handin", "handin", "handin", "done", "handin", "handin", "done", "handin", "none", "none",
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
    # The learner writes mid-batch: the practice goes with that message, summed up, seen in passing (not handed in).
    page = {"page": {"route": "unit"}}
    block, _, sent, _, h = coach.context_block(page, "Unit", "", {}, "", session="s1")
    check("seen in passing:" in block and f"10 words learnt in {u['title']} ({UID})" in block and f"3 exercises in {u['title']} ({UID}), 1 wrong" in block
          and "1 review answer, 1 Again" in block and "their work" not in block,
          f"a message mid-batch carries the practice since the teacher's last turn, seen in passing ({block[block.find('since last'):][:300]!r})")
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
    # Hand in: the tab in front's page, everything since it was last handed in, once.
    status, peek = de.get("ag/handin", {"scope": unit})
    check(status == 200 and peek["n"] > 0 and peek["label"] == "3 exercises, 12 words", f"the Hand in's count: what it would send ({peek})")
    check(de.get("ag/handin", {"scope": "review"})[1]["label"] == "1 card" and de.get("ag/handin", {"scope": "plan"})[1]["n"] == 0,
          "…each page its own (Review's answer isn't the unit's; a page with no practice has nothing)")
    status, out = de.post("ag/handin", {"scope": unit, "secs": 600, "href": f"#/de/unit/{UID}/grammar"})
    text, rc = out["text"], out["receipts"]
    check(status == 200 and text.startswith(f"[App] The learner handed in their work on {u['title']} (active 10 min):\n")
          and f"Grammar exercises in {u['title']} ({UID}), Verben: 3 exercises, 2 right (67%); 1 set finished." in text
          and f"Words, {u['title']} ({UID}): 12 words learnt, the batch finished." in text and "The read and listen step is done" in text,
          f"a hand-in: everything done on the page, finished or not, with its results and the page's active time ({text[:400]!r})")
    check(re.search(rf"The read section of .*\({UID}\) is at 100%, its bar is 100%: ready\.", text) and re.search(r"The words section of .* is at \d+%, its bar is \d+%: open", text)
          and "Where it stands now:" in text and "review" not in text.split("Where it stands now")[0].lower(),
          "…the sections it counts for against their bar (ready said here, not on its own), then where the unit stands; not another page's work")
    check(len(rc) == 1 and rc[0]["kind"] == "handin" and rc[0]["title"] == u["title"] and rc[0]["what"] == "Practice" and rc[0]["secs"] == 600
          and rc[0]["href"] == f"#/de/unit/{UID}/grammar" and "read ready" in rc[0]["result"] and rc[0].get("score") is None,
          f"…one receipt for it (no one kind's score as the badge of several) ({rc})")
    check(de.post("ag/handin", {"scope": unit})[1]["text"] == "" and de.get("ag/handin", {"scope": unit})[1]["n"] == 0,
          "handing in again with nothing new: nothing, and the count says so")
    check(api(de.prog).agentic.handin(unit)["text"] == "", "…from another window or the other server too (the claim is the store's)")
    check(bool(raises(lambda: de.post("ag/handin", {"scope": "<script>"}), ValueError)), "a scope that is no tab's key is refused")
    block, _, sent, _, h = coach.context_block({**page, "handed_in": [{"scope": out["scope"], "upto": out["upto"]}]}, "Unit", "", h, "", session="s1")
    check("seen in passing" not in block and "words learnt" not in block and "handed_in" not in block and "handed in:" not in block,
          "the message that carries a hand-in doesn't repeat its work (nor shows its cursor)")
    coach.on_turn("ag:t", "user", text, "app", rc)
    # Not handed in: it rides with the next message, in passing, and isn't repeated once a later hand-in took it.
    for i, ok in ((3, False), (4, True)):
        de.post(f"unit/{UID}/answer", {"key": f"{gid}:{i}", "ok": ok})
    de.log_answer(f"grammar:{UID}/{gid}", True)  # (a rule's own page: another tab)
    block, _, sent, _, h = coach.context_block(page, "Unit", "", h, "", session="s1")
    check("seen in passing:" in block and f"2 exercises in {u['title']} ({UID}), 1 wrong" in block and "1 exercise in the grammar rule " in block,
          f"practice not handed in goes with the next message, seen in passing ({block[block.find('since last'):][:200]!r})")
    coach.on_turn("ag:t", "user", "Noch zwei.", None)
    out = de.post("ag/handin", {"scope": unit})[1]
    check(f"2 exercises, 1 right (50%); no set finished yet." in out["text"] and "active" not in out["text"].split("\n")[0]
          and out["receipts"][0]["result"].startswith("1 of 2 right"),
          f"…a later hand-in still hands it in (since the page's last hand-in), with no time it can't tell ({out['text'][:200]!r})")
    g = de.post("ag/handin", {"scope": f"grammar:{UID}/{gid}"})[1]
    check(g["text"].startswith("[App] The learner handed in their work on ") and ": 1 exercise, 1 right (100%)" in g["text"]
          and g["receipts"][0]["what"] == "Grammar" and g["receipts"][0]["href"] == f"#/de/grammar/{UID}/{gid}",
          f"a rule's page hands in its own work, not the unit's ({g['text'][:160]!r})")
    coach.context_block({**page, "handed_in": [{"scope": out["scope"], "upto": out["upto"]}, {"scope": g["scope"], "upto": g["upto"]}]}, "Unit", "", h, "", session="s1")
    coach.on_turn("ag:t", "user", out["text"], "app")
    block, _, sent, _, h = coach.context_block(page, "Unit", "", h, "", session="s1")
    check("since_last_time" not in sent, "…and the next message doesn't repeat what the hand-in took")
    coach.on_turn("ag:t", "user", "Gut.", None)

    # A submission reports itself, once; a message before the page asks told it, and the report has nothing left.
    logline(de, "check", f"{UID}: 40%")
    coach.context_block(page, "Unit", "", h, "", session="s1")
    check(ag.report(t0)["text"] == "", "work a message's since_last_time told isn't reported again by a late report")
    coach.on_turn("ag:t", "user", "ok", None)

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
    check("Speaking: Im Café, 6 turns of theirs, ended with its review (active 4 min)." in out["text"] and out["receipts"][0]["secs"] == 264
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
    check(len(out["receipts"]) == 1 and "Writing: Über mich (40 words), feedback given; the write step is done." in out["text"],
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
    check(re.search(r"Review: \d+ cards, \d+ Again; the sitting reached its end\.", out["text"]) and "(active 5 min)" in out["text"]
          and rc.get("title") == "Review" and rc.get("href") == "#/de/review" and "Where it stands now" in out["text"],
          f"Review handed in: its answers and its end, the sitting's active time, one receipt ({out['text'][:200]!r})")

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
    # A mixed review is practice: its end sends nothing; handed in, it names the unit it followed, by its page.
    u = de.meta[UID]
    de.post(f"mix/{UID}", {"score": 0.8})
    check(ag.report(t0)["text"] == "", "a mixed review's end: no report by itself")
    out = de.post("ag/handin", {"scope": f"mix:{UID}"})[1]
    rc = out["receipts"][0] if out["receipts"] else {}
    check(f"Mixed review after {u['title']} ({UID}): 80%" in out["text"] and "None" not in out["text"] and rc.get("href") == f"#/de/mix/{UID}"
          and rc.get("what") == f"After {u['title']}" and rc.get("score") == 0.8, f"a mixed review handed in names the unit it followed ({out['text'][:100]!r}, {rc})")
    # A word bank pack: its title and its own page (the tab's), never its id.
    lvl, pack = next((lvl, p) for lvl, packs in de.wordbank().items() for p in packs)
    de.post(f"wordbank/{pack['id']}/words", {"results": [{"de": w["de"], "grade": 3} for w in pack["words"][:2]], "end": True, "batch": 2})
    check(ag.report(t0)["text"] == "" and de.get("ag/handin", {"scope": f"words:{lvl}"})[1]["label"] == "2 words",
          "a word bank batch: no report by itself; its level's tab has 2 words to hand in")
    out = de.post("ag/handin", {"scope": f"words:{lvl}", "href": f"#/de/words/{lvl}/{pack['id']}"})[1]
    rc = out["receipts"][0] if out["receipts"] else {}
    check(rc.get("title") == pack["title"] and rc.get("href") == f"#/de/words/{lvl}/{pack['id']}" and pack["id"] not in out["text"]
          and pack["title"] in out["text"], f"a word bank batch handed in: the pack's title and page, not its id ({rc}, {out['text'][:120]!r})")
    # The grammar step's 80% mark, reached during a point's set: handed in with the set.
    logline(de, "step", f"{UID} · grammar")
    de.post("sitting", {"what": "exercises", "n": 6, "wrong": 1, "title": "Verben", "where": f"unit:{UID}", "href": f"#/de/unit/{UID}/grammar"})
    out = de.post("ag/handin", {"scope": f"unit:{UID}"})[1]
    check("6 exercises, 5 right (83%); 1 set finished." in out["text"] and "The grammar step counts as done (80% of its exercises answered" in out["text"],
          f"the grammar step's mark goes with the set it was reached in ({out['text'][:300]!r})")
    # A cheat sheet's practice: its answers count for its own tab, midway too.
    de.log_answer("sheet:a1/b1", False)
    check(de.get("ag/handin", {"scope": "sheet:a1"})[1]["label"] == "1 exercise", "a cheat sheet's practice is its tab's to hand in")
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
    # The teacher knows the difference, and the page asks for nothing on practice: only Hand in sends it.
    prompt = A.AG_PROMPT
    check("Handed in means: judge it and react" in prompt and "Seen in passing isn't handed in" in prompt and "Don't ask them to hand" in prompt
          and "End your turn and wait: for the learner to hand it in" in prompt, "AG_PROMPT: handed in is judged, seen in passing isn't; after opening a page, wait")
    tm = (HERE.parent.parent / "static" / "js" / "teacher-mode.js").read_text(encoding="utf-8")
    on = tm[tm.find("function onActivity(data)"):][:700]
    check('data.signal === "handin" || data.signal === "progress") return refreshHandIn(' in on and 'if (data.signal !== "done") return;' in on,
          "teacher-mode.js asks for a report only on a submission; practice only brings the Hand in's count up to date")
    common = (HERE.parent / "static" / "js" / "common.js").read_text(encoding="utf-8")
    spot = common[common.find("export function handInSpot"):][:300]
    check('if (!inTandem()) return "";' in spot, "the page's own Hand in offer is Tandem's only: the manual course's buttons stay as they are")


def handin_spans(tmp, A):
    """What a review of Hand in found open: practice from before a hand-in's span is never dropped from since_last_time
    (older than HANDIN_SPAN, or done before the page's window entered Tandem); a hand-in is the page's, whichever window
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
    check(ag.handin(unit, peek=True)["n"] == 1, "a hand-in reaches back HANDIN_SPAN at most: the answers 14 hours ago aren't in it")
    out = ag.handin(unit)
    check(": 1 exercise, 0 right (0%)" in out["text"] and out["from"] >= now - A.HANDIN_SPAN - 5 and out["upto"] == now - 5,
          f"…the hand-in covers the one answer, and says the span it took ({out['text'][:160]!r})")
    block, _, _, _, h = coach.context_block({**page, "handed_in": [{"scope": out["scope"], "from": out["from"], "upto": out["upto"]}]},
                                            "Unit", "", {}, "", session="s1")
    check("seen in passing:" in block and "5 exercises in " in block and "6 exercises" not in block,
          f"…the older answers, never handed in, still go in passing: only the span a hand-in took is left out ({block[block.find('since last'):][:240]!r})")
    claim = ag.data()["handed"][unit][-1]
    check(claim["sent"] is True and claim["from"] == out["from"], f"the message that carried it marks its claim sent, in the store ({claim})")
    coach.on_turn("ag:t", "user", out["text"], "app")

    # The page's, not the window's: practice from any window (or before Tandem) is in one hand-in, from any of them.
    for i in range(3):
        de.log_answer(unit, True)
    other = api(de.prog).agentic
    check(other.handin(unit, peek=True)["n"] == 3 and ag.handin(unit, peek=True)["n"] == 3, "every window and server counts the page's work alike")
    out = other.handin(unit)
    check(": 3 exercises, 3 right (100%)" in out["text"] and ag.handin(unit, peek=True)["n"] == 0, "…and one hand-in, from any of them, takes it all")

    # Claimed, not carried (the page reloaded with the message queued): it takes nothing, and comes back after HANDIN_HOLD.
    for ok in (True, False):
        de.log_answer(unit, ok)
    lost = ag.handin(unit)
    check(lost["text"] and ag.handin(unit, peek=True)["n"] == 0, "a hand-in just claimed holds the count at nothing while its message may still go")
    block, _, _, _, h = coach.context_block(page, "Unit", "", h, "", session="s1")
    check("seen in passing:" in block and "exercises in " in block,
          f"…but a hand-in no message carried takes nothing out of since_last_time ({block[block.find('since last'):][:200]!r})")
    try:
        A._now = lambda: time.time() + A.HANDIN_HOLD + 1
        check(ag.handin(unit, peek=True)["n"] == 5, "…after HANDIN_HOLD, unsent, it is let go: its work (with the other window's 3, also never carried) counts again")
        again = ag.handin(unit)
        claims = ag.data()["handed"][unit]
        check(": 5 exercises, 4 right (80%)" in again["text"], f"…and can be handed in again ({again['text'][:160]!r})")
        check(sum(1 for c in claims if not c.get("sent")) == 1, f"…the lapsed claim gone, the new one in its place ({claims})")
    finally:
        A._now = real_now
    coach.on_turn("ag:t", "user", "Weiter.", None)

    # A sent claim stands for good: HANDIN_HOLD is only for one still on its way.
    de.log_answer(unit, True)
    sent = ag.handin(unit)
    coach.context_block({**page, "handed_in": [{"scope": sent["scope"], "from": sent["from"], "upto": sent["upto"]}]}, "Unit", "", h, "", session="s1")
    try:
        A._now = lambda: time.time() + A.HANDIN_HOLD + 1
        check(ag.handin(unit, peek=True)["n"] == 0, "a hand-in a message carried never comes back")
    finally:
        A._now = real_now
    coach.on_turn("ag:t", "user", sent["text"], "app")

    # A podcast lesson ticked on a unit's Real German step is that unit's to hand in; on Listen & read, its own.
    lessons = [x for s in de.podcast()["seasons"] for x in s["lessons"]]
    if lessons:
        de.post("podcast/listened", {"id": lessons[0]["id"], "unit": UID, "minutes": 10})
        if len(lessons) > 1:
            de.post("podcast/listened", {"id": lessons[1]["id"], "unit": ["x"], "minutes": 10})
        lines = [json.loads(x) for x in (de.prog / "log.jsonl").read_text().splitlines() if '"input"' in x]
        check(lines[0].get("unit") == UID and (len(lines) < 2 or "unit" not in lines[1]), f"a tick on a unit's step says its unit; anything else isn't kept ({lines})")
        check(ag.handin(unit, peek=True)["label"] == "1 item logged" and (len(lessons) < 2 or ag.handin("input", peek=True)["n"] == 1),
              "…and its Hand in counts it (\"1 item logged\"); Listen & read's tick is Listen & read's")
    else:
        check(False, "the course has podcast lessons to tick")

    # The page's wiring (source checks: what the steps above can't reach).
    tm = (HERE.parent.parent / "static" / "js" / "teacher-mode.js").read_text(encoding="utf-8")
    hand = tm[tm.find("async function handIn()"):][:2400]
    paint = tm[tm.find("function paintHandIn()"):][:2400]
    check("from: r.from, upto: r.upto" in hand and "noteReported()" not in hand and "lastReportAt" not in hand and "tab.opened = null" in hand,
          "teacher-mode.js: a hand-in sends the span it took, and clears only its own tab's opened (never the note about another)")
    check('setAttribute("aria-disabled"' in paint and ".disabled =" not in paint, "…its controls are aria-disabled while it goes, so a keyboard press keeps the focus")
    check("handState.key === tab.key" in tm, "…whose hand-in is going or just went: the tab's own, not every tab's")
    check("without handing it in" in tm and "without finishing it" not in tm and "without handing it in" in A.AG_PROMPT,
          "the closed note says not handed in (a set may be finished and not handed in), in the note and the prompt")
    asst = (HERE.parent.parent / "static" / "js" / "assistant.js").read_text(encoding="utf-8")
    check("detail: { handed }" in asst and "e.detail?.handed" in tm, "a message that only hands in covers its own tabs (teacher-report's handed)")
    css = (HERE.parent.parent / "static" / "app.css").read_text(encoding="utf-8")
    check("@container tm-head (max-width: 460px)" in css and ".tm-back-label" in css, "narrow: Back to chat keeps its arrow alone, so the tabs keep their room")
    unit_js = (HERE.parent / "static" / "js" / "unit.js").read_text(encoding="utf-8")
    read_js = unit_js[unit_js.find("function read(body, ctx)"):unit_js.find("function sounds(body, ctx)")]
    check(read_js.count("handInSpot(") == 1 and 'markDone("read", { right, n: answered, end: true });\n        $(".side-foot", body)?.insertAdjacentHTML("beforeend", handInSpot())' in read_js
          and "afterBatch(`unit:${ctx.id}`) ? handInSpot(" in unit_js,
          "unit.js offers Hand in only at an end: the text's questions through, Sounds marked done, a batch just ended")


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
    check("Closing a tab or the panel sends you nothing" in p1 and "left something unfinished" not in p1,
          "the teacher's prompt: closing a page or a card isn't reported")
    # Tandem's panel holds a few tabs: what it opens comes forward beside what was there.
    check("The panel holds a few tabs (four at most)" in p1 and "the rule is still open in the other tab" in p1
          and "comes forward in a tab of its own" in p1,
          "the teacher's prompt: the panel's tabs, and a card opening beside the rule")
    check("One exercise at a time" in p1 and "A reference page (a rule, a cheat sheet) may stay open in another tab" in p1
          and "One thing open at a time" not in p1, "…one exercise at a time, a reference page may stay open beside it")
    check("one click away for them: say so rather than opening it again" in p1, "…and it doesn't reopen what is already in a tab")
    check("panel (the tabs open beside the chat, the one in front" in p1 and "which are the tab in front's" in p1,
          "…and it is told what the panel and closed sections are")
    tool = next(t for t in A.TOOLS if t["name"] == "open_page")
    check("in a tab of its own (a page already in a tab comes forward" in tool["description"], "open_page says it opens a tab of its own")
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
        a._handle({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t3", "content": [{"type": "text", "text": "Opened: Today"}]}]}})
        a._handle({"type": "assistant", "message": {"id": "m4", "content": [{"type": "tool_use", "id": "t4", "name": "mcp__tandem__give_card", "input": {}}]}})
        a._handle({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t4", "is_error": True,
                                                            "content": "<tool_use_error>InputValidationError: mcp__tandem__give_card</tool_use_error>"}]}})
        a._handle({"type": "assistant", "message": {"id": "m5", "content": [{"type": "text", "text": "Los geht's."}]}})
        a._handle({"type": "result", "result": "only the last part", "is_error": False})
        ev = hub.events[k:]
        check(("assistant.tool_start", {"id": "t1", "name": "mcp__tandem__write_notes", "thread": thread}) in ev,
              "assistant.tool_start: a tool's line from the moment its call starts")
        res = {d["id"]: d for e, d in ev if e == "assistant.tool_result"}
        check(res["t1"].get("text") == "Notes saved" and "text" not in res["t2"] and res["t3"]["text"] == "Opened: Today",
              "assistant.tool_result: a Tandem tool's line, never a Read's result")
        check(res["t4"]["isError"] and res["t4"]["text"] == "", "…the CLI's own refusal: no text (its markup isn't the app's line)")
        rows = de.agentic.chat_turns()
        check(rows[-1]["role"] == "assistant" and rows[-1]["text"] == "Hallo! Fangen wir an.\n\n[write_notes: Notes saved]\n\n[open_page: Opened: Today]"
              "\n\n[give_card refused]\n\nLos geht's.", f"on_turn: the reply's whole text, a line per Tandem tool call in its place ({rows[-1]['text']!r})")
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
        check("recent_chat" in sent.replace(" ", "_") and "Fangen wir an" in sent and "[open_page: Opened: Today]" in sent,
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
        check("course" in sec and sec.get("scratchpad") == "Still here." and sec.get("tasks") == "none open today" and "app_note" not in sec,
              "…the teacher's context sections work without it")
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
    check("A quick check is \"a short card\"" in A.PLAN_SYSTEM and "never questions in the chat" in A.PLAN_SYSTEM,
          "PLAN_SYSTEM: tasks never ask for work in the chat; a quick check is a short card")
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
        fake.answer = plan()
        de.get("ag/state", {})
        ts = {t["id"]: t for t in ag.data()["tasks"]}
        check(ts[a]["status"] == "open" and "closed" not in ts[a] and a in [t["id"] for t in de.get("ag/state", {})[1]["tasks"]],
              "a task deferred yesterday that the planner doesn't mention: open again in today's list")
        ag.tool("update_task", {"id": b, "status": "deferred"})
        check(next(t for t in ag.data()["tasks"] if t["id"] == b)["status"] == "deferred", "(deferred today by the teacher: it stays so today)")
        day.go(1)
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
            check(de.agentic.data()["planning"] is None and not api(tmp / "pm4").get("ag/state", {"peek": "1"})[1]["planning"],
                  "the app quits mid-plan: its claim is given back (the next start isn't held for 10 minutes)")
            de2 = api(tmp / "pm5")
            de2.post("ag/enter", {})
            other = time.time() + 1
            de2.agentic._mutate(lambda d: d.update(planning=other))
            de2.agentic.shutdown()
            check(de2.agentic.data()["planning"] == other, "…a claim another server took over is left as it is")
        finally:
            fake.gate.set()
            for x in (de, de2):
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
    check(len(wl) == A.BACKLOG_SHOWN + 1 and wl[-1].startswith("+") and "plan.json" in wl[-1], f"the backlog: {A.BACKLOG_SHOWN} lines and the rest counted")
    dues = [re.search(r"due (\d{4}-\d{2}-\d{2})", ln).group(1) for ln in wl[:-1] if "due " in ln]
    check(dues == sorted(dues) and "Bring back Akkusativ" in wl[0], "…soonest first, with ids and days")
    # The planner the next day leaves the teacher's tasks of that day alone.
    day.go(1)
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
    # Pages.
    r = call("open_page", href=f"#/de/unit/{UID}/grammar")
    check(not r["isError"] and r["text"].startswith("Opened: ") and "Grammar" in r["text"], f"open_page: opened, one line ({r['text']})")
    ev = opened()[-1]
    check(ev["href"] == f"#/de/unit/{UID}/grammar" and ag.data()["screen"]["href"] == ev["href"], "…published for the page (do: open) and remembered as the screen")
    for bad, why in ((f"#/de/unit/{UID}/nope", "has no step"), ("#/de/unit/zz-99", "no unit"), ("#/de/settings", "isn't one of the pages"),
                     (f"#/de/grammar/{UID}/nope", "no grammar rule"), ("#/de/grammar/sheets/zz", "no cheat sheet")):
        r = call("open_page", href=bad)
        check(r["isError"] and why in r["text"], f"open_page refuses {bad} ({r['text'][:60]})")
    check(call("open_page", href="#/de/review")["text"] == "Opened: Review" and call("open_page", href="/de/vocab")["text"] == "Opened: Vocabulary",
          "open_page: the fixed pages, a href without its #")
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
    r = call("search_cards", query="keinen")
    check(f"{sid}#1" in r["text"] and f"{sid}#2" in r["text"] and r["text"].index(f"{sid}#2") < r["text"].index(f"{sid}#1"), "search_cards: matches, newest first")
    check(call("search_cards", query="zzz")["text"] == "No card matches." and call("search_cards", type="lesson")["text"] == "No card matches.", "…by words and by type")
    r = call("get_card", ref=f"{sid}#1")
    check("keinen" in r["text"] and "3/3" in r["text"] and not r["isError"], "get_card: the card and how they did")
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
          and "A short card on sein" in json.dumps(sec["since_last_time"]) and "A short card on sein" not in json.dumps(sec.get("tasks", "")),
          "…the teacher sees what the learner removed (since_last_time), and the task is gone from its list")
    check(bool(raises(lambda: de.post("ag/memory/remove", {"kind": "task", "id": t_mine}), ValueError, "closed already"))
          and bool(raises(lambda: de.post("ag/memory/remove", {"kind": "note", "id": "x"}), ValueError)), "…refuses a closed item and another kind")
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
        r = ag.reset(True, trash)
        fake.gate.set()
        ag._plan_thread.join(10)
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
              and ask("POST", "/api/assistant/send", {"thread": thread, "text": "x"}, own)[0] == 403,
              "without it: Tandem's routes and its thread are refused")
        st, cookie, where, _ = ask("GET", "/?launch=wrong")
        check(st == 200 and not cookie, "a wrong launch key: the page, no cookie")
        st, cookie, where, _ = ask("GET", f"/?launch={key}")
        check(st == 303 and where == "/" and cookie.startswith(f"{app.cookie_name}={key};") and "HttpOnly" in cookie and "SameSite=Strict" in cookie,
              "the launch link: an HttpOnly, SameSite=Strict cookie, and the address without the key")
        own["Cookie"] = f"{app.cookie_name}={key}"
        check(ask("GET", "/api/de/ag/chat", headers=own)[0] == 200, "…with it, Tandem's routes answer")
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

def time_aware(tmp, A, day):
    de = api(tmp / "now1")
    ag = de.agentic
    de.post("ag/enter", {})
    real_now = A._now
    at = lambda y, mo, d, h, mi: dt.datetime(y, mo, d, h, mi).timestamp()
    clock = {"t": at(2026, 12, 7, 8, 15)}
    A._now = lambda: clock["t"]
    try:
        check(ag.sections()["now"] == "08:15 (morning)", f"now: the local time and the part of the day ({ag.sections()['now']})")
        ag.append_turn("user", "hallo")
        clock["t"] = at(2026, 12, 7, 8, 25)
        check(ag.sections()["now"] == "08:25 (morning)", "…a normal back-and-forth (10 min): no line about their last message")
        clock["t"] = at(2026, 12, 7, 11, 35)
        check(ag.sections()["now"] == "11:35 (morning); their last message was 3 h 20 min ago", f"…after a pause: how long ({ag.sections()['now']})")
        ag.append_turn("user", "noch da")
        clock["t"] = at(2026, 12, 7, 15, 0)
        ag.coach().on_turn("ag:t", "user", "[App] x", "app")  # (as assistant.py logs a report: a user turn from the app, later)
        clock["t"] = at(2026, 12, 7, 23, 50)
        check(ag.sections()["now"].startswith("23:50 (night); their last message was 12 h 15 min ago"), "…late: night (an [App] report isn't theirs)")
        clock["t"] = at(2026, 12, 7, 21, 40)
        ag.append_turn("user", "gute nacht")
        clock["t"] = at(2026, 12, 8, 0, 10)
        check(ag.sections()["now"] == "00:10 (night); their last message was yesterday at 21:40", f"…just after midnight: yesterday ({ag.sections()['now']})")
        coach = ag.coach()
        _, _, sent1, _, h = coach.context_block({"page": "x"}, "P", "", {}, "", session="s")
        clock["t"] = at(2026, 12, 8, 0, 12)
        block, kind, sent2, _, _ = coach.context_block({"page": "x"}, "P", "", h, "", session="s")
        check("now" in sent1 and sent2 == ["now"] and kind == "changes" and "Unchanged since my last message:" in block and "page" in block.split("Unchanged since my last message:")[1],
              "the now section goes with every message; the rest is named unchanged")
        check("# Time" in A.AG_PROMPT and "greet for the time of day" in A.AG_PROMPT, "AG_PROMPT: using the time well")
    finally:
        A._now = real_now


if __name__ == "__main__":
    sys.exit(main())
