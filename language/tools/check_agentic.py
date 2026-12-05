"""Check Teacher mode's server core (language/app/agentic.py and its wiring) against a throwaway progress folder, with
Claude stubbed out: the private store (locking, atomic writes, an unparseable or misshapen file never overwritten, two
processes at once); every timeline rule (in_days / on / when, due on or after and never moved, expiry, notes on work
done on a target, the limits, lateness); every `plan` op and its refusals; the gate (refused with its reason, done,
slipped, the unit done) and the unit payload's `teacher`; the container session for the teacher's cards; the server's
context sections through the Coach (hashed, since_last_time once, recent_chat for a lost session, the cap); report; the
conversation's log and its pages; the privacy rules in every other Claude process's arguments; the Learner Mind's
ingest of the conversation without its plan blocks; a system prompt that stays the same all day; the assistant's
hooks; the thread's profile and its deletion; the de.activity event and the background_model setting. Stage 2, the
daily planner: once a day, the claim (a second caller doesn't run it, a stale one is taken over), the 7-day skip and that
opening Teacher mode plans, stable ids across days, every check on a bad answer, failure back-off, the background thread,
the model passed, the de.agentic event, and that a failure leaves ag/state and the context sections working.

  python3 language/tools/check_agentic.py

Nothing outside the temporary folder is written. Prints each failed check and exits 1 if there were any.
"""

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


def _hammer(prog, who, n):
    """One of two processes writing the same plan at once."""
    de = api(Path(prog))
    for i in range(n):
        de.agentic.apply_plan([{"op": "remind", "text": f"process {who} reminder {i}", "in_days": 2}])


def main():
    tmp = Path(tempfile.mkdtemp(prefix="check-agentic-"))
    os.environ["DEUTSCH_PROGRESS"] = str(tmp / "unused")  # nothing may fall back to the real progress folder
    import claude_json
    fake = FakeClaude()
    real_ask = claude_json.ask
    claude_json.ask = fake
    try:
        run(tmp, fake)
    finally:
        claude_json.ask = real_ask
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
    plan_ops(tmp, A, day)
    gate(tmp, A, day)
    container(tmp, A, day)
    context(tmp, A, day)
    report_and_chat(tmp, A, day)
    privacy(tmp, A, fake)
    prompt_and_threads(tmp, A, day)
    hooks(tmp, A, fake)
    settings_and_events(tmp, A)
    planner(tmp, A, day, fake, real_spawn)
    cards_rule(tmp, A, day, fake, real_spawn)
    teacher_plan(tmp, A, day, fake)
    tools(tmp, A, day, fake)
    memory_and_reset(tmp, A, day, fake, real_spawn)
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

    # The limit: 60 waiting; 12 ops a block.
    prog = tmp / "t3"
    de = api(prog)
    ag = de.agentic
    for k in range(5):
        ag.apply_plan([{"op": "remind", "text": f"r{k}-{i}", "in_days": 5} for i in range(12)])
    r = remind(de, in_days=3)
    check(not r["applied"] and "60 reminders" in r["refused"][0]["why"], "at most 60 waiting reminders")
    r = ag.apply_plan([{"op": "scratch", "text": f"n{i}"} for i in range(14)])
    check(len(r["applied"]) == 12 and len(r["refused"]) == 2 and "At most 12" in r["refused"][0]["why"] and ag.data()["scratch"] == "n11",
          "at most 12 ops a block: the rest refused, the first 12 applied")
    check(bool(raises(lambda: ag.apply_plan("scratch"), ValueError)) and bool(raises(lambda: ag.apply_plan([]), ValueError)), "a block that isn't a list of ops is an error")
    check(ag.apply_plan({"ops": [{"op": "scratch", "text": "wrapped"}]})["applied"] and ag.data()["scratch"] == "wrapped", "the block's own {\"ops\": […]} is taken as it is")


# ----------------------------------------------------------------------------- plan ops

def plan_ops(tmp, A, day):
    prog = tmp / "o1"
    de = api(prog)
    ag = de.agentic
    de.post("ag/enter", {})
    status, out = 200, ag.apply_plan([{"op": "remind", "text": "a", "in_days": 2}, {"op": "remind", "text": "b", "in_days": 2},
                                       {"op": "remind", "text": "c", "when": {"activity": "write"}}, {"op": "fly"}, "nope"])
    check(status == 200 and len(out["applied"]) == 3 and len(out["refused"]) == 2, "apply_plan: a bad op is refused, the rest apply")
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
    check(ag.apply_plan([{"op": "scratch", "text": ""}])["applied"][0]["said"] == "Notes cleared" and "scratchpad" not in ag.sections(), "an empty scratchpad clears it")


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

    status, out = 200, de.agentic.confirm(UID, ["read"])
    check(status == 200 and not out["marked"] and out["refused"][0]["section"] == "read", "done on a section that isn't ready: refused")
    check("0% against a bar of 100%" in out["refused"][0]["why"] and "Read the text" in out["refused"][0]["why"], f"…saying its score, its bar and what to do ({out['refused'][0]['why']})")
    out = ag.confirm(UID, ["dance"])
    check(out["refused"] and "no section 'dance'" in out["refused"][0]["why"], "an unknown section is refused")
    check(bool(raises(lambda: ag.confirm("z9-99", ["read"]), LookupError)), "an unknown unit is an error (404)")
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
    check("open_card" not in ag.sections(), "no open card, nothing said about one")
    status, out = 200, ag.add_card(dict(lesson))
    sid = "ag-" + day.d.strftime("%Y%m%d")
    before = ag.data()
    check("Card 1 (lesson · Akkusativ)" in ag.sections().get("open_card", "") and ag.data() == before,
          "an unfinished card of the teacher's goes with the next message (and saying so writes nothing)")
    check(status == 200 and out["sid"] == sid and out["card"]["n"] == 1, f"ag/card: into today's container ({out.get('sid')})")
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
    check("open_card" not in ag.sections(), "…and no longer once it's submitted")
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
    check(kind == "full" and sent[:5] == ["today", "now", "course", "timeline", "scratchpad"], f"server sections first, in order ({sent})")
    check("page_course" in sent and "page" in sent, "a page section named like a server one is kept apart (page_course)")
    check("since_last_time" not in sent and "recent_chat" not in sent and "tasks" not in sent, "sections with nothing to say are left out")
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
    de.post(f"unit/{UID}/step", {"step": "words"})
    logline(de, "levels", "levelled 3 cards")
    logline(de, "playground", "Card · exercises", src=f"playground ag-{day.d:%Y%m%d} #1")
    block6, kind6, sent6, gone6, h6 = coach.context_block(page, "Unit", "", h5, "", session="s1")
    check("since_last_time" in sent6 and f"{UID} · words" in block6, "since_last_time: their work since the last turn")
    check("levelled" not in block6 and "Card · exercises" not in block6, "…not housekeeping, nor the teacher's own cards")
    coach.on_turn("ag:t", "user", "Weiter.", None)
    block7, kind7, sent7, gone7, h7 = coach.context_block(page, "Unit", "", h6, "", session="s1")
    check("since_last_time" not in sent7 and "since last time" not in block7 and not gone7, "seen once: gone, without a \"no longer on screen\" line")
    check("since_last_time" not in h7, "…and dropped from the hashes")
    logline(de, "check", f"{UID}: 85% · passed", ts=time.time() + 1)
    upto = ag.report(ag.data()["seen"]["ts"])["upto"]
    check(upto > 0, "(a report covers it)")
    _, _, sent8, _, _ = coach.context_block(page, "Unit", "", h7, "", session="s1")
    check("since_last_time" not in sent8, "work an [App] report already told isn't told again")
    seen = ag.data()["seen"]
    ag._mutate(lambda d: d["seen"].update(ts=time.time() - 3 * 86400, day=(day.d - dt.timedelta(days=3)).isoformat()))
    block9, _, _, _, _ = coach.context_block(page, "Unit", "", {}, "", session="s1")
    check("3 days since your last turn" in block9, "days away are in since_last_time")
    ag._mutate(lambda d: d.update(seen=seen))

    # Sections that changed state.
    ag._mutate(lambda d: d["seen"]["states"].update({UID: {**d["seen"]["states"][UID], "read": "open"}}))
    de.post(f"unit/{UID}/step", {"step": "read"})
    block10, _, _, _, _ = coach.context_block(page, "Unit", "", {}, "", session="s1")
    check(f"{UID} read: open → ready" in block10, "since_last_time names sections whose state changed")

    # recent_chat: only for a lost session (none yet, but the log has turns).
    coach.on_turn("ag:t", "assistant", "Gut! ```plan\n{\"ops\": [{\"op\": \"scratch\", \"text\": \"SECRET\"}]}\n``` Jetzt die Wörter.", None)
    b_lost, _, sent_lost, _, _ = coach.context_block(page, "Unit", "", {}, "", session=None)
    check("recent_chat" in sent_lost and "Jetzt die Wörter." in b_lost and "Weiter." in b_lost, "a lost session: recent_chat carries the last turns")
    check("SECRET" not in b_lost, "…without the content of the teacher's blocks")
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


# ----------------------------------------------------------------------------- report and the conversation's log

def report_and_chat(tmp, A, day):
    prog = tmp / "r1"
    de = api(prog)
    ag = de.agentic
    de.post("ag/enter", {})
    t0 = time.time() - 1
    status, out = de.get("ag/report", {"after": str(t0)})
    check(status == 200 and out == {"text": "", "upto": t0}, "nothing finished: empty text")
    de.post(f"unit/{UID}/step", {"step": "read"})
    logline(de, "levels", "levelled 3 cards")
    logline(de, "playground", "Teacher's card · lesson", src="playground ag-x #1")
    logline(de, "tests", "added pack-1")
    with open(prog / "reviews.jsonl", "a") as f:
        for g in (3, 1, 3):
            f.write(json.dumps({"ts": time.time(), "id": "w:x", "grade": g}) + "\n")
    out = de.get("ag/report", {"after": str(t0)})[1]
    text = out["text"]
    check(text.startswith("[App] ") and f"Unit step: {UID} · read" in text, "a report: each activity with what it was")
    check("Review: 3 answers, 1 Again" in text, "…reviews counted")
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
    check(len(rows) == 120 and rows[0] == {**rows[0], "role": "user", "text": "Frage 0", "origin": "app"} and set(rows[0]) == {"ts", "role", "text", "origin"},
          "chat.jsonl: {ts, role, text, origin} per turn")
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
    os.environ["DEUTSCH_PROGRESS"] = str(tmp / "pv")
    profiles = Profiles(ROOT, Hub(), tutor_module=tutor_base)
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
    check("--disallowedTools" not in ag_cmd and f"Read(/{de.prog}/**)" in arg(ag_cmd, "--allowedTools"), "the Coach may read the plan")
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
    check(any("PRIVATE-NOTE" in t for _, t in de.mind._turns(sess)), "(a tutor's chat is read as before)")
    os.environ.pop("CLAUDE_CONFIG_DIR")


# ----------------------------------------------------------------------------- the prompt, the thread, deletion

def prompt_and_threads(tmp, A, day):
    from profiles import Profiles
    import tutor_base
    import server
    os.environ["DEUTSCH_PROGRESS"] = str(tmp / "pt")
    profiles = Profiles(ROOT, Hub(), tutor_module=tutor_base)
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
    check("Closing the panel sends you nothing" in p1 and "left something unfinished" not in p1,
          "the teacher's prompt: closing a page or a card isn't reported")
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
    os.environ["DEUTSCH_PROGRESS"] = str(tmp / "hk")
    hub = Hub()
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
        a._handle({"type": "assistant", "message": {"id": "m1", "content": [{"type": "text", "text": "Hallo! Fangen wir an."}]}})
        a._handle({"type": "assistant", "message": {"id": "m2", "content": [{"type": "tool_use", "id": "x", "name": "Read", "input": {}}]}})
        a._handle({"type": "assistant", "message": {"id": "m3", "content": [{"type": "text", "text": "```show\n{\"href\": \"#/de\"}\n```"}]}})
        a._handle({"type": "result", "result": "only the last part", "is_error": False})
        rows = de.agentic.chat_turns()
        check(rows[-1]["role"] == "assistant" and rows[-1]["text"] == "Hallo! Fangen wir an.\n\n```show\n{\"href\": \"#/de\"}\n```", "on_turn: the reply's whole text when it ends")
        n = len(rows)
        a.busy = False
        a.session_id = "0b5c7a1e-1111-2222-3333-444455556666"
        a.compact(thread=thread)
        a._handle({"type": "system", "subtype": "compact_boundary", "compact_metadata": {"pre_tokens": 10, "post_tokens": 2}})
        a._handle({"type": "result", "result": "Summary of it all", "is_error": False})
        time.sleep(0.3)
        check(len(de.agentic.chat_turns()) == n, "a compaction's summary isn't logged as a reply")
        check(any(j.get("ref") == f"chat:{thread}@{a.session_id}" for j in de.mind.jobs()), "on_compacted: the Learner Mind's chat ingest is queued")
        a.busy = False
        a.session_id = None
        a.send("Weiter", {"context": {}, "label": "Teacher"}, thread=thread)
        sent = json.loads(a.proc.stdin.getvalue().splitlines()[-1])["message"]["content"]
        check("recent_chat" in sent.replace(" ", "_") and "Fangen wir an" in sent, "WANTS_SESSION: a lost session gets recent_chat")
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


# ----------------------------------------------------------------------------- the activity event, the setting

def settings_and_events(tmp, A):
    hub = Hub()
    de = api(tmp / "e1", hub=hub)
    de.log("step", f"{UID} · words")
    ev = [d for e, d in hub.events if e == "de.activity"]
    check(ev and ev[-1]["type"] == "step" and ev[-1]["profile"] == "t" and isinstance(ev[-1]["ts"], float), "DeutschAPI.log publishes de.activity {profile, type, ts}")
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
    time.sleep(0.05)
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
    check(all(left[i]["status"] == "dropped" and "no room" in left[i]["by"] for i in now), "…the ones it didn't mention are dropped when there's no room")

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
        check("course" in sec and sec.get("scratchpad") == "Still here." and "tasks" not in sec and "app_note" not in sec,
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
    check(not r["isError"] and r["text"] == "Card 1 on the canvas: den, einen", f"give_card: placed ({r['text']})")
    check(opened()[-1]["href"] == f"#/de/tandem/cards/{day.d.isoformat()}/1", "…and opened on today's canvas")
    r = call("give_card", card=ex)
    check(r["isError"] and "still open" in r["text"], "give_card while a card is open: refused, with why")
    r = call("give_card", card={"type": "nope", "title": "x", "level": "A1", "intro": "x"})
    check(r["isError"] and "unknown type" in r["text"], "give_card: check_card's message is the refusal")
    r = call("replace_card", card={**ex, "title": "den, einen, keinen"})
    check(not r["isError"] and r["text"].startswith("Card 1 changed") and de.playground.session(sid)["cards"][0]["rev"] == 1, "replace_card: the open one changed")
    de.playground.submit(sid, 1, {"score": 1, "summary": "3/3"})
    r = call("repeat_card", ref=f"{sid}#1")
    check(not r["isError"] and r["text"].startswith("Card 2 on the canvas again") and f"{sid}#1" in r["text"], f"repeat_card ({r['text']})")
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
    n0 = len(de.mind.inbox()) if hasattr(de.mind, "inbox") else None
    r = call("remember", type="works", text="Short cards with five gaps keep them going.")
    check(not r["isError"] and r["text"].startswith("Noted"), f"remember: noted for the maintainer ({r['text'][:50]})")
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
    check(d["scratch"] == "Working on sein." and d["timeline"] and d["tasks"] and d["used"] and d["seen"] == {} and d.get("screen") is None,
          "…the plan, notes and tasks stay; what it had seen and the last screen are forgotten")
    check(de.playground.session(sid)["cards"] and (Path(r["trash"]) / "agentic" / "chat.jsonl").exists(), "…the cards stay; the chat is in the trash")
    check("recent_chat" not in ag.sections(session=False) and "since_last_time" not in ag.sections(), "…a new conversation gets no recent_chat, nothing stale")
    reads = [x[len("Read(/"):-1] for x in de.tutor.read_rules() + ag.coach().tutor.read_rules() if x.startswith("Read(")] + [str(de.prog) + "/**"]
    check(not any(fnmatch.fnmatch(str(Path(r["trash"]) / "agentic" / "chat.jsonl"), g) for g in reads), "the trash is outside every Read rule (the tutor's, the teacher's)")

    # The teacher's cards can be saved to Saved (Practice), open or done, and stay there after a full reset.
    pg = de.playground
    r1 = de.post("pg/drills/save", {"sid": sid, "n": 1})[1]
    r2 = de.post("pg/drills/save", {"sid": sid, "n": 1})[1]
    drills = de.get("pg/drills", {})[1]["drills"]
    check(r2.get("existing") and r2["drill"]["id"] == r1["drill"]["id"] and len([x for x in drills if x.get("from") == {"sid": sid, "n": 1}]) == 1,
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
    import urllib.request
    import server as S
    from http.server import ThreadingHTTPServer
    (tmp / "ws-reset").mkdir(exist_ok=True)  # (main() makes the workspace)
    app = S.App(str(tmp / "ws-reset"))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), S.make_handler(app))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        pid = app.deutsch.listing()["default"]
        agx = app.deutsch.api(pid).agentic
        agx.append_turn("user", "hi")
        thread = agx.thread()
        app.assistant.threads[thread] = {"session_id": "00000000-0000-0000-0000-000000000000"}
        req = urllib.request.Request(f"http://127.0.0.1:{httpd.server_address[1]}/api/de/ag/reset", data=json.dumps({"memory": False}).encode(),
                                     headers={"Content-Type": "application/json", "X-Profile": pid}, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            out = json.loads(resp.read())
        check(thread not in app.assistant.threads and not agx.chat_turns(), "POST ag/reset: the conversation's assistant thread is dropped, its log gone")
        check(Path(out["trash"]).parent == app.deutsch.base / "profiles" / ".trash", "…into the profiles' trash")
    finally:
        httpd.shutdown()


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
        ag.append_turn("app", "x", "app")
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
