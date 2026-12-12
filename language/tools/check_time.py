"""Check study-time tracking (language/app/studytime.py, deutsch.py add_spans, static/js/clock.js) against a throwaway
progress folder: a stretch reported by two windows, or sent again after a failure, counts once; only what's new in an
overlap counts; a page's clock running ahead is shifted, the future and very old reports aren't credited, midnight
splits a stretch; "browse" is kept apart from the learning minutes and the projections; minutes as such (an older page,
time logged by hand) still count, and time logged by hand is kept, refused the same day twice unless asked, taken back; every review answer is logged with its time and whether it was spoken; old progress
without the new files reads as before. The page's clock (node): what counts as engaged for each kind, focus, hidden
windows with and without audio, waiting on Claude and reading the answer, the route's kind, retrying a failed report.
Today's plan against the daily goal (the course's next step stays on a small one) and the exam (its parts first in its
last weeks; the forecast line; the countdown once the date has passed).

Run: python3 language/tools/check_time.py
     CHECK_TIME_AT=00:20 python3 language/tools/check_time.py   (as if it were that time of day today)
"""

import contextlib
import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
os.environ.setdefault("DEUTSCH_MIND_WORKER", "0")  # (no Learner Mind worker on a throwaway folder: it calls Claude)

import deutsch  # noqa: E402
import studytime  # noqa: E402

failed = 0


def check(name, ok, detail=""):
    global failed
    print(f"{'ok  ' if ok else 'FAIL'}  {name}{f' ({detail})' if detail and not ok else ''}")
    failed += 0 if ok else 1


class Hub:
    def publish(self, *a, **k):
        pass


class Clock:
    """time.time, movable (date.today() reads time.time too, so deutsch._now and _today, studytime and the fixtures all
    see the same clock). CHECK_TIME_AT=HH:MM runs the whole check at that time of day today; room() gives a fixture
    whose stretches reach back from now the time it needs on one date."""

    def __init__(self):
        self.real = time.time
        self.offset = 0.0
        time.time = self

    def __call__(self):
        return self.real() + self.offset

    def at(self, hhmm):
        h, m = (int(x) for x in hhmm.split(":"))
        self.offset += dt.datetime.combine(dt.date.today(), dt.time(h, m)).timestamp() - self()

    @contextlib.contextmanager
    def room(self, need, after=300):
        """At least `need` seconds since local midnight and `after` before the next one: otherwise (the first hour of a
        day, its last minutes) the clock is moved, for this block only, to `need` seconds and a minute past midnight, so
        the fixture's minutes aren't split between two dates. Midnight's split has its own check (check_union)."""
        now = self()
        mid = dt.datetime.combine(dt.date.fromtimestamp(now), dt.time()).timestamp()
        nxt = dt.datetime.combine(dt.date.fromtimestamp(now) + dt.timedelta(days=1), dt.time()).timestamp()
        old = self.offset
        if now - mid < need or nxt - now < after:
            self.offset += mid + need + 60 - now
        try:
            yield
        finally:
            self.offset = old


CLOCK = Clock()


def secs(got, day=None):
    return sum(v for d, kinds in got.items() if day in (None, d) for v in kinds.values())


def check_union():
    noon = dt.datetime.combine(dt.date.today(), dt.time(12)).timestamp()
    now = max(time.time(), noon + 3600)  # (the clock clean() is given: past the noon stretches below, run in the morning too)
    union = {}
    a = studytime.clean([[noon, noon + 120, "review"]], now)
    check("a stretch counts", abs(secs(studytime.credit(union, a)) - 120) < 0.01)
    check("…the same stretch from another window doesn't", secs(studytime.credit(union, a)) == 0)
    got = studytime.credit(union, studytime.clean([[noon + 60, noon + 180, "study"]], now))
    check("an overlap counts only its new part, as its own kind", abs(got[dt.date.today().isoformat()].get("study", 0) - 60) < 0.01, str(got))
    studytime.credit(union, studytime.clean([[noon + 180.5, noon + 240, "study"]], now))
    day = union[dt.date.today().isoformat()]
    check("stretches of one kind that touch are joined", len(day) == 2 and day[1][1] == noon + 240, str(day))
    got = studytime.credit(union, studytime.clean([[noon - 30, noon + 300, "review"]], now))
    check("a long stretch over known ones counts only the gaps", abs(secs(got) - 90) < 0.01, str(got))
    many = [[noon + 1000 + i * 15, noon + 1015 + i * 15, "review"] for i in range(20)]
    got = studytime.credit(union, studytime.clean(many + many, now))
    check("a report and its retry in one go count once", abs(secs(got) - 300) < 0.01, str(got))
    check("…and are kept as one stretch", sum(1 for s in union[dt.date.today().isoformat()] if s[0] >= noon + 1000) == 1)

    # The page's clock: ahead by 10 minutes is shifted back; the future and very old aren't credited
    c = studytime.clean([[now - 60 + 600, now + 600, "write"]], now, client_now=now + 600)
    check("a page clock 10 min ahead is shifted onto the server's", c and abs(c[0][1] - now) < 0.5 and abs(c[0][0] - (now - 60)) < 0.5, str(c))
    c = studytime.clean([[now - 10, now + 3600, "write"]], now)
    check("time not yet passed isn't credited", c and c[0][1] <= now, str(c))
    check("a report days old isn't credited", studytime.clean([[now - 5 * 86400, now - 5 * 86400 + 60, "write"]], now) == [])
    check("an unknown kind is study, a broken entry dropped",
          [x[2] for x in studytime.clean([[now - 30, now - 10, "hack"], ["x", 1], None, [now - 9, now - 5]], now)] == ["study", "study"])
    mid = dt.datetime.combine(dt.date.today(), dt.time()).timestamp()
    c = studytime.clean([[mid - 60, mid + 60, "review"]], now)
    check("midnight splits a stretch between the days", len(c) == 2 and c[0][1] == mid, str(c))
    u2 = {}
    got = studytime.credit(u2, c)
    y = (dt.date.today() - dt.timedelta(days=1)).isoformat()
    check("…each day gets its part", abs(secs(got, y) - 60) < 0.01 and abs(secs(got, dt.date.today().isoformat()) - 60) < 0.01, str(got))
    old = {(dt.date.today() - dt.timedelta(days=20)).isoformat(): [[0, 1, "study"]], "junk": [], dt.date.today().isoformat(): []}
    check("old days are pruned", list(studytime.prune(old)) == [dt.date.today().isoformat()])

    check("a report that isn't a list is no report, not an error", studytime.clean({"a": 1}, now) == [] and studytime.clean("xy", now) == [])

    # A dashboard's seconds are taken over by a learning kind reported for them (a window left on Today, another reviewing)
    u3, td = {}, dt.date.today().isoformat()
    got = studytime.credit(u3, studytime.clean([[noon, noon + 60, "browse"]], now))
    check("browse is credited…", abs(got[td]["browse"] - 60) < 0.01, str(got))
    got = studytime.credit(u3, studytime.clean([[noon + 20, noon + 80, "review"]], now))
    check("…and a learning kind for the same seconds takes them over, the browse minutes given back",
          abs(got[td]["review"] - 60) < 0.01 and abs(got[td]["browse"] + 40) < 0.01, str(got))
    check("…the union keeps browse only where nothing else was", u3[td] == [[noon, noon + 20, "browse"], [noon + 20, noon + 80, "review"]], str(u3[td]))
    got = studytime.credit(u3, studytime.clean([[noon - 10, noon + 90, "browse"]], now))
    check("browse never takes a learning kind's seconds", abs(got[td].get("browse", 0) - 20) < 0.01 and "review" not in got[td], str(got))
    lo, hi = studytime.day_bounds("2026-03-29")
    check("a day's bounds are its midnights", dt.datetime.fromtimestamp(lo).hour == 0 and dt.datetime.fromtimestamp(hi).date().isoformat() == "2026-03-30"
          and dt.datetime.fromtimestamp(hi).hour == 0, f"{lo} {hi}")


def check_api():
    with tempfile.TemporaryDirectory() as tmp:
        prog = Path(tmp)
        de = deutsch.DeutschAPI(ROOT / "content", Hub(), None, prog=prog, stt=None)
        today = deutsch._today()
        # Old progress: minutes per kind, no clock.json, no reviews.jsonl, no "browse"
        st = de.state()
        st["time"] = {today: {"review": 82, "study": 61}, "2026-01-02": {"input": 30}}
        de.save(st)
        code, r = de.get("state", {})
        tt = r["today_time"]
        check("old progress reads as before", code == 200 and tt["minutes"] == {"review": 82, "study": 61}, str(tt))
        check("…no time logged by hand yet: none listed", de.get("resources", {})[1]["logged"] == [] and "logged" not in de.state())

        now = time.time()
        rep = {"spans": [[now - 120, now - 60, "review"], [now - 60, now, "browse"]], "now": now}
        code, r = de.post("time", rep)
        st = de.state()
        check("a report adds its minutes", code == 200 and abs(st["time"][today]["review"] - 83) < 0.02 and r["credited"].get("review") == 60, str(r))
        check("browse is kept apart from the learning minutes", "browse" not in st["time"][today] and abs(st["browse"][today] - 1) < 0.02, str(st.get("browse")))
        code, r = de.post("time", rep)
        st = de.state()
        check("the same report from a second window adds nothing", r["credited"] == {} and abs(st["time"][today]["review"] - 83) < 0.02, str(r))
        de.post("time", {"spans": [[now - 3000, now - 1200, "browse"]], "now": now})  # half an hour browsing
        code, r = de.get("state", {})
        check("hours and the plan don't count browsing", r["hours"]["total"] == round((83 + 61 + 30) / 60, 1) and r["plan"]["done_today"] == 83 + 61
              and abs(de.state()["browse"][today] - 31) < 0.02, f"{r['hours']['total']} {r['plan']['done_today']} {de.state().get('browse')}")
        code, r = de.post("time", {"spans": [[now - 1300, now - 1240, "study"]], "now": now})  # (another window, the assistant on Today)
        st = de.state()
        check("a learning kind takes over a dashboard's minutes", r["credited"] == {"study": 60.0, "browse": -60.0} and abs(st["browse"][today] - 30) < 0.02
              and abs(st["time"][today]["study"] - 62) < 0.02, f"{r} {st.get('browse')}")
        code, r = de.post("time", {"kind": "input", "minutes": 20, "what": "a podcast"})
        st = de.state()
        check("minutes as such still count (an older page, time logged by hand)", st["time"][today].get("input") == 20)
        # Time logged by hand (input.js Log time): kept so it can be taken back, the same thing twice in a day only on purpose
        first = r.get("saved") or {}
        check("…kept, and the answer says what was saved", code == 200 and first.get("minutes") == 20 and first.get("what") == "a podcast"
              and de.state()["logged"] == [first] and r["logged"] == [first], str(r))
        code, r = de.post("time", {"kind": "input", "minutes": 15, "what": "a podcast"})
        check("…the same thing again today: refused, nothing added", code == 409 and "already logged today" in r["error"]
              and de.state()["time"][today]["input"] == 20, f"{code} {r}")
        code, r = de.post("time", {"kind": "input", "minutes": 300, "what": "a podcast", "again": True})
        check("…again on purpose: added, and the toast's minutes are what the server kept (4 h, not 5)", code == 200 and r["saved"]["minutes"] == 240
              and de.state()["time"][today]["input"] == 260 and [x["id"] for x in r["logged"]] == [r["saved"]["id"], first["id"]], f"{code} {r}")
        code, r = de.post("time", {"undo": r["saved"]["id"]})
        de.post("time", {"undo": "nonesuch"})
        check("…taken back: its minutes off, its entry gone; an unknown one changes nothing", code == 200 and de.state()["time"][today]["input"] == 20
              and [x["id"] for x in r["logged"]] == [first["id"]] and de.get("resources", {})[1]["logged"] == [first], str(r))
        rows = [x for x in de.done_today(de.state(), de.cards())["rows"] if x["kind"] == "input"]
        check("…Done today: the entry that stands, not the one taken back", len(rows) == 1 and rows[0]["detail"] == "a podcast" and rows[0]["minutes"] == 20, str(rows))
        code, r = de.post("time", {"kind": "browse", "minutes": 1})
        check("…browse minutes too, apart", abs(de.state()["browse"][today] - 31) < 0.02)
        check("clock.json keeps the union", [x[2] for x in json.loads((prog / "clock.json").read_text())["days"][today]] == ["browse", "study", "browse", "review", "browse"])
        code, r = de.post("time", {"spans": {"oops": 1}, "now": now})
        check("a malformed report is answered, not a server error", code == 200 and r["credited"] == {}, f"{code} {r}")

        # Reviews: every answer is logged
        cards = {"w:a": {"id": "w:a", "kind": "word", "de": "a", "en": "a", "state": "new", "added": now},
                 "w:b": {"id": "w:b", "kind": "word", "de": "b", "en": "b", "state": "review", "s": 10, "d": 5, "reps": 3, "lapses": 0,
                         "last": now - 5 * 86400, "due": now - 60}}
        de.save_cards(cards)
        de.post("review", {"id": "w:a", "grade": 1, "ms": 4200, "mode": "voice"})
        de.post("review", {"id": "w:a", "grade": 3, "ms": 3000, "mode": "type"})
        de.post("review", {"id": "w:b", "grade": 3, "ms": "x", "mode": "shout"})
        rows = [json.loads(x) for x in (prog / "reviews.jsonl").read_text().splitlines()]
        check("each answer is a line: new, a repeat after Again, a review", [(x["id"], x["grade"], x["was"]) for x in rows] == [("w:a", 1, "new"), ("w:a", 3, "learning"), ("w:b", 3, "review")], str(rows))
        check("…with its time and typed or spoken; nonsense left out", rows[0]["ms"] == 4200 and rows[0]["mode"] == "voice" and rows[2]["ms"] is None and rows[2]["mode"] is None, str(rows))
        f = de.get("state", {})[1]["done"]["facts"]
        check("today's answers: all of them, unlike the limit's count", f["answers"] == 3 and f["right"] == 2 and de.state()["reviewed"][today] == 1, str(f))
        check("the log began today: today's figure is said to be partial", f["whole"] is False)
        with open(prog / "reviews.jsonl", "r+", encoding="utf-8") as fh:
            body = fh.read(); fh.seek(0); fh.write(json.dumps({"ts": now - 3 * 86400, "id": "w:x", "grade": 3}) + "\n" + body)
        f = de.get("state", {})[1]["done"]["facts"]
        check("…and whole once it began before", f["whole"] is True and f["answers"] == 3, str(f))


NB = "\u00a0"
DURATIONS = [(0, "0 min"), (0.3, "<1 min"), (0.5, "1 min"), (2.5, "3 min"), (12, "12 min"), (59.4, "59 min"), (59.6, "1 h"), (90, "1 h 30 min"),
             (90.5, "1 h 31 min"), (173, "2 h 53 min"), (599, "9 h 59 min"), (600, "10 h"), (615, "10.3 h"), (1662, "27.7 h"), (6030, "101 h"),
             (90000, "1,500 h"), (-5, "0 min"), (None, "?"), ("x", "?"), (float("inf"), "?"), (float("nan"), "?")]
APPROX = [(87, "1 h 25 min"), (212, "3.5 h"), (239, "4 h"), (241, "4 h"), (180, "3 h")]
HOURS = [(30, "30 min"), (264, "4.4 h"), (1686, "28.1 h"), (90000, "1,500 h")]


def check_durations():
    got = [deutsch.fmt_dur(m) for m, _ in DURATIONS]
    want = [w.replace(" ", NB) for _, w in DURATIONS]
    check("one duration format: minutes, then hours and minutes, then hours; halves up; nonsense '?'", got == want, str(got))
    check("…never split across lines", all(" " not in g for g in got))
    ga = [deutsch.fmt_dur(m, approx=True) for m, _ in APPROX]
    check("…approximate for a pace: to 5 min, to the half hour past three", ga == [w.replace(" ", NB) for _, w in APPROX], str(ga))
    gh = [deutsch.fmt_dur(m, hours=True) for m, _ in HOURS]
    check("…hours with a decimal for a total against the course's", gh == [w.replace(" ", NB) for _, w in HOURS], str(gh))
    node = shutil.which("node")
    if not node:
        return print("skip  common.js fmtDuration needs node")
    js = (ROOT / "static" / "js" / "common.js").read_text(encoding="utf-8")
    fn = js[js.index("export function fmtDuration"):]
    fn = fn[:fn.index("\n}\n") + 2].replace("export ", "")
    ins = [m if m is None or isinstance(m, str) or m == m and abs(m) != float("inf") else ("Infinity" if m == float("inf") else "NaN") for m, _ in DURATIONS]
    call = (f"const ins = {json.dumps(ins)}.map((m) => m === 'Infinity' ? Infinity : m === 'NaN' ? NaN : m);"
            f"console.log(JSON.stringify([ins.map((m) => fmtDuration(m)), {json.dumps([m for m, _ in APPROX])}.map((m) => fmtDuration(m, {{ approx: true }})),"
            f"{json.dumps([m for m, _ in HOURS])}.map((m) => fmtDuration(m, {{ hours: true }}))]))")
    run = subprocess.run([node, "-e", fn + call], capture_output=True, text=True)
    try:
        out = json.loads(run.stdout)
    except ValueError:
        return check("common.js fmtDuration runs", False, run.stderr[:300])
    check("common.js fmtDuration says the same as deutsch.py fmt_dur", out == [got, ga, gh], str(out))


def check_plan():
    """Today's plan against the daily goal (deutsch.py plan, DESIGN §11): on a small goal the course's next step stays."""
    with tempfile.TemporaryDirectory() as tmp:
        de = deutsch.DeutschAPI(ROOT / "content", Hub(), None, prog=Path(tmp), stt=None)
        st = de.state()
        st["settings"]["daily_minutes"] = 20
        de.save(st)
        now = time.time()
        de.save_cards({f"w:{i}": {"id": f"w:{i}", "kind": "word", "de": str(i), "en": str(i), "state": "review", "s": 5, "d": 5, "reps": 2,
                                  "lapses": 0, "last": now - 5 * 86400, "due": now - 3600} for i in range(40)})
        blocks = de.overview(de.state())["plan"]["blocks"]
        check("a 20-minute goal with 40 cards due: reviews, and still the unit's next step", [b["kind"] for b in blocks][:2] == ["review", "unit"], str(blocks))
        # Speaking (DESIGN §11): not in the first unit; once past it, a conversation while under 10 minutes spoken today
        st = de.state()
        st["settings"]["daily_minutes"] = 60
        de.save(st)
        check("in the first unit the plan has no conversation", all(b["kind"] != "speak" for b in de.overview(de.state())["plan"]["blocks"]))
        st = de.state()
        st["units"]["a1-01"] = {"steps": {"words": True}}
        st["current"] = de.order[1]
        de.save(st)
        check("…past it, a conversation is planned", any(b["kind"] == "speak" for b in de.overview(de.state())["plan"]["blocks"]))
        st = de.state()
        st["units"].pop("a1-01")
        de.save(st)
        check("…and for a learner placed past it, with none of the first unit's steps done", any(b["kind"] == "speak" for b in de.overview(de.state())["plan"]["blocks"]))
        # The exam's last weeks: one of its parts first, a focus part first (the weakest of them), and the day's step when
        # the learner is on its level
        day = lambda n: (dt.date.today() + dt.timedelta(days=n)).isoformat()
        st = de.state()
        st["settings"]["daily_minutes"] = 60
        st["levels"]["B1"] = {"parts": {"sprechen": 0.7, "schreiben": 0.2}}
        st["time"] = {day(-i): {"study": 60} for i in range(1, 8)}
        de.save(st)
        de.mind.set_exam("Goethe", "B1", day(deutsch.EXAM_WEEKS * 7), ["Sprechen", "Schreiben"])
        ov = de.overview(de.state())
        b = ov["plan"]["blocks"]
        check(f"{deutsch.EXAM_WEEKS} weeks before the exam: its weakest focus part first, then reviews and the unit", b[0]["title"] == "Goethe B1: Schreiben"
              and b[0]["href"] == "#/de/level/B1" and [x["kind"] for x in b][:3] == ["test", "review", "unit"], str(b[:3]))
        st = de.state()
        st["settings"]["daily_minutes"] = 20
        de.save(st)
        b = de.overview(de.state())["plan"]["blocks"]
        check("…on a 20-minute goal, an exam above the current unit's level isn't the step: the unit stays, the exam's part waits for room",
              [x["kind"] for x in b] == ["review", "unit", "speak"], str(b))
        st = de.state()
        st["current"] = next(u for u in de.order if de.meta[u]["level"] == "B1")
        de.save(st)
        b = de.overview(de.state())["plan"]["blocks"]
        check("…on the exam's level, its part is the step that stays (reviews and speaking as ever, the unit not)", [x["kind"] for x in b] == ["test", "review", "speak"], str(b))
        st = de.state()
        st["current"] = de.order[1]
        de.save(st)
        de.mind.set_exam("Goethe", "B1", day(deutsch.EXAM_WEEKS * 7 + 1), ["Sprechen"])
        check("…a day further out, the plan as before", de.overview(de.state())["plan"]["blocks"][0]["kind"] == "review")
        # Today's line: whether the forecast reaches the exam's level (B1's 650 h, 7 h done at an hour a day) by the date
        check("the exam's forecast: the day the pace reaches its level's hours", ov["exam"]["reach"] == day(643), str(ov["exam"]))
        st = de.state()
        st["current"] = next(u for u in de.order if de.meta[u]["level"] == "B2")
        de.save(st)
        check("…a learner past the level: today", de.overview(de.state())["exam"]["reach"] == day(0), str(de.overview(de.state())["exam"]))
        de.mind.set_exam("Goethe", "B1", day(-3))
        ov = de.overview(de.state())
        check("…the exam past its date: no exam block", ov["exam"]["days_left"] == -3 and all(x["kind"] != "test" for x in ov["plan"]["blocks"]), str(ov["plan"]["blocks"]))
    # An earlier level's Prüfung not complete (A1 and A2 clear, one A2 part not passed) on a learner now on B1: the B1
    # unit's step stays on a 20-minute goal; the Prüfung comes when it fits, and is the step once they are on its level.
    with tempfile.TemporaryDirectory() as tmp:
        de = deutsch.DeutschAPI(ROOT / "content", Hub(), None, prog=Path(tmp), stt=None)
        st = de.state()
        st["settings"]["daily_minutes"] = 20
        for u in de.order:
            if de.meta[u]["level"] in ("A1", "A2"):
                st["units"][u] = {"steps": {}, "ex": {}, "check": {}, "tested_out": {"ts": time.time()}}
        st["levels"]["A2"] = {"parts": {p: 1.0 for p in deutsch.LEVEL_PARTS if p != "sprechen"}}
        b1 = next(u for u in de.order if de.meta[u]["level"] == "B1")
        st["current"] = b1
        de.save(st)
        b = de.overview(de.state())["plan"]["blocks"]
        check("a 20-minute goal, on B1 with one A2 Prüfung part not passed: the B1 unit's step is in the plan, the Prüfung waits for room",
              any(x["kind"] == "unit" and b1 in x["href"] for x in b) and not any(x["title"] == "Prüfung A2" for x in b)
              and sum(x["minutes"] for x in b) <= 35, str(b))
        st = de.state()
        st["settings"]["daily_minutes"] = 60
        de.save(st)
        b = de.overview(de.state())["plan"]["blocks"]
        check("…on a 60-minute goal both", [x["kind"] for x in b][:2] == ["test", "unit"] and b[0]["title"] == "Prüfung A2", str(b))


def check_today_exam():
    """Today's exam lines (today.js): the countdown Claude is told, as mind.py's briefs say it, never a negative "left"."""
    node = shutil.which("node")
    if not node:
        return print("skip  today.js's exam lines need node")
    js = (ROOT / "static" / "js" / "today.js").read_text(encoding="utf-8")
    cut = lambda start: js[js.index(start):js.index("\n", js.index(start))]
    fn = "\n".join(cut(s) for s in ("const plural =", "const daysLeft ="))
    run = subprocess.run([node, "-e", fn + "\nconsole.log(JSON.stringify([12, 1, 0, -1, -11, null].map(daysLeft)))"], capture_output=True, text=True)
    try:
        out = json.loads(run.stdout)
    except ValueError:
        return check("today.js's exam lines run", False, run.stderr[:300])
    check("Today tells Claude the exam's days left, and once past how long ago", out == [" (12 days left)", " (1 day left)", " (today)", " (1 day ago)", " (11 days ago)", ""], str(out))
    fit = js[js.index("function examFit("):]
    fit = fit[:fit.index("\n}\n") + 2]
    cases = [{"days_left": 30, "level": "B1", "date": "2027-01-11", "reach": None}, {"days_left": 30, "level": "B1", "date": "2027-01-11", "reach": "2026-12-12"},
             {"days_left": 30, "level": "B1", "date": "2027-01-11", "reach": "2027-01-05"}, {"days_left": 30, "level": "B1", "date": "2027-01-11", "reach": "2027-09-01"},
             {"days_left": -2, "level": "B1", "date": "2026-12-10", "reach": "2027-09-01"}, {"days_left": 30, "level": "B1", "date": "2027-01-11"}]
    run = subprocess.run([node, "-e", "const esc = (s) => String(s);\n" + fit + f"\nconsole.log(JSON.stringify({json.dumps(cases)}.map((x) => examFit(x, '2026-12-12'))))"],
                         capture_output=True, text=True)
    try:
        out = json.loads(run.stdout)
    except ValueError:
        return check("today.js's examFit runs", False, run.stderr[:300])
    check("Today's exam line says whether the forecast reaches the level before the date; nothing once it has passed",
          "No forecast for B1 yet" in out[0] and "have reached B1's" in out[1] and "Jan 2027, before the exam" in out[2]
          and "2027, after the exam" in out[3] and " late" in out[3] and out[4] == out[5] == "", str(out))


def check_done():
    with tempfile.TemporaryDirectory() as tmp:
        prog = Path(tmp)
        de = deutsch.DeutschAPI(ROOT / "content", Hub(), None, prog=prog, stt=None)
        today = deutsch._today()
        t0 = dt.datetime.combine(dt.date.today(), dt.time()).timestamp()
        code, r = de.get("state", {})
        check("Done today on a fresh learner: nothing, no error", code == 200 and r["done"]["rows"] == [] and r["plan"]["goal_met"] is False, str(r.get("done")))
        st = de.state()
        st["time"] = {today: {"study": 2}}
        de.save(st)
        rows = de.get("state", {})[1]["done"]["rows"]
        check("minutes but no sitting: still a row, so Today shows what the bar counts", len(rows) == 1 and rows[0]["kind"] == "study"
              and rows[0]["start"] is None and rows[0]["minutes"] == 2 and rows[0]["about"], str(rows))
        # Old progress: minutes per kind and cards answered today, no reviews.jsonl, no clock.json
        st = de.state()
        st["time"] = {today: {"review": 30, "study": 10, "write": 15}}
        st["settings"]["daily_minutes"] = 20
        de.save(st)
        mk = lambda i, at: {"id": f"w:{i}", "kind": "word", "de": str(i), "en": str(i), "state": "review", "s": 5, "d": 5, "reps": 2,
                            "lapses": 0, "last": at, "due": at + 86400}
        # Two past sittings today, hours away from now (the clock's own sitting below is at the real time, and one
        # close to these would join them): at 9:00 and 15:00 unless it's near then.
        h1, h2 = next((a, b) for a, b in ((9, 15), (5, 11), (13, 19), (1, 7))
                      if all(abs(time.time() - (t0 + h * 3600)) > 2.5 * 3600 for h in (a, b)))
        at = [t0 + h1 * 3600 + 30 * k for k in range(20)] + [t0 + h2 * 3600 + 60 * k for k in range(10)]
        de.save_cards({f"w:{i}": mk(i, a) for i, a in enumerate(at)})
        de.log("step", "a1-01 · words")
        de.log("step", "a1-01 · grammar")
        code, r = de.get("state", {})
        rows = r["done"]["rows"]
        rev = [x for x in rows if x["kind"] == "review"]
        check("before the review log: sittings from each card's last answer, estimated", len(rev) == 2 and all(x["about"] for x in rev)
              and [x["detail"] for x in rev] == ["10 cards", "20 cards"], str(rev))
        check("…sharing the day's review minutes", abs(sum(x["minutes"] for x in rev) - 30) < 0.2, str([x["minutes"] for x in rev]))
        check("…a past sitting isn't a link to start one, it lists its cards", all(x["href"] is None for x in rev) and len(rev[1]["items"]) == 20
              and rev[1]["items"][0]["title"] == "0", str(rev[1]["items"][:2]))
        unit = [x for x in rows if x["kind"] == "unit"]
        check("unit steps from the log, one row per unit and sitting", len(unit) == 1 and [i["title"] for i in unit[0]["items"]] == ["Words done", "Grammar done"]
              and unit[0]["href"] == "#/de/unit/a1-01" and unit[0]["title"].startswith("Unit 1 · "), str(unit))
        check("…with the day's lesson minutes no other row has (estimated)", unit[0]["about"] and abs(unit[0]["minutes"] - 10) < 0.05, str(unit))
        rest = [x for x in rows if x["start"] is None]
        check("minutes no sitting explains: a row of their own, last", len(rest) == 1 and rows[-1] is rest[0] and rest[0]["kind"] == "write"
              and rest[0]["minutes"] == 15 and rest[0]["detail"] == "", str(rest))
        check("the rows add up to the day's minutes", abs(sum(x["minutes"] or 0 for x in rows) - 55) < 0.2, str([x["minutes"] for x in rows]))
        timed = [x["start"] for x in rows if x["start"] is not None]
        check("rows newest first", timed == sorted(timed, reverse=True))
        check("the plan knows the goal is met", r["plan"]["goal_met"] is True and r["plan"]["left"] == 0, str(r["plan"]))
        check("the day's counts", r["done"]["facts"]["cards"] == 30 and r["done"]["facts"]["steps"] == 2, str(r["done"]["facts"]))
        # With the clock: a review sitting's minutes are the engaged time, not an estimate
        now = time.time()
        (prog / "reviews.jsonl").write_text("".join(json.dumps({"ts": now - 200 + 20 * k, "id": f"w:{k}", "grade": 3 if k % 4 else 1, "was": "review"}) + "\n"
                                                   for k in range(8)))
        de.post("time", {"spans": [[now - 260, now - 20, "review"], [now - 20, now, "browse"]], "now": now})
        rows = de.get("state", {})[1]["done"]["rows"]
        last = next(x for x in rows if x["kind"] == "review")
        check("with the clock: the sitting's engaged minutes, its answers and how many were right",
              last["kind"] == "review" and not last["about"] and abs(last["minutes"] - 4) < 0.05 and last["detail"] == "8 answers · 6 right", str(last))
        check("…browsing isn't a row", all(x["kind"] != "browse" for x in rows))
        check("…its cards listed, those answered Again first", [i["detail"].endswith("Again") for i in last["items"][:3]] == [True, True, False]
              and last["items"][0]["title"] == "0", str(last["items"][:3]))
        # Time logged by hand keeps its own minutes: the clock only saw the form being filled in
        now = time.time()
        de.post("time", {"spans": [[now - 90, now, "input"]], "now": now})
        de.post("time", {"kind": "input", "minutes": 20, "what": "Tagesschau"})
        rows = de.get("state", {})[1]["done"]["rows"]
        mine = [x for x in rows if x["title"] == "Listening & reading" and x["detail"] == "Tagesschau"]
        check("a hand-logged listen keeps its 20 minutes, not the clock's 90 s", len(mine) == 1 and mine[0]["minutes"] == 20 and not mine[0]["about"], str(mine))


CLOCK_TEST = r"""
let T = 1_000_000_000_000; Date.now = () => T;
const ev = () => { const m = {}; return { addEventListener: (t, f) => (m[t] ||= []).push(f), fire: (t, e = {}) => (m[t] || []).forEach((f) => f(e)) }; };
const win = ev(); globalThis.window = { addEventListener: win.addEventListener, dispatchEvent: () => {} };
const doc = ev(); let focused = true;
globalThis.document = { hidden: false, hasFocus: () => focused, addEventListener: doc.addEventListener };
globalThis.location = { hash: "#/de/review" };
globalThis.CustomEvent = class {};
globalThis.setInterval = () => 0; globalThis.setTimeout = () => 0; globalThis.clearTimeout = () => {};
const posts = []; let fail = false;
globalThis.fetch = (u, o) => { posts.push(JSON.parse(o.body)); return fail ? Promise.reject(new Error("down")) : Promise.resolve({ ok: true, status: 200 }); };
const apiHeaders = { "X-Profile": "me" };
const onPark = () => {}; // (core.js: Tandem's tabs, which this harness has none of)
__CLOCK__
const total = () => spans.reduce((a, s) => a + (s[1] - s[0]), 0);
const run = (secs, each) => { for (let i = 0; i < secs; i++) { T += 1000; each?.(i); beat(); } };
const reset = () => { spans = []; cur = null; lastBeat = T; };
const out = {};
win.fire("keydown"); reset(); run(400); out.review = total();
location.hash = "#/de"; win.fire("keydown"); reset(); run(400); out.browse = total();
location.hash = "#/de/write"; win.fire("keydown"); focused = false; reset(); run(200, () => win.fire("pointermove")); out.unfocused = total();
location.hash = "#/de/input"; T += 1e6; reset(); run(100, () => win.fire("pointermove")); out.hover = total(); focused = true;
document.hidden = true; T += 1e6; reset(); run(100); out.hidden = total();
const stop = hold("media"); reset(); run(100); out.hiddenAudio = total(); stop();
mediaCheck(() => playing); let playing = true; reset(); run(50); out.hiddenSpeaking = total(); playing = false;
document.hidden = false; T += 1e6; const w = hold("wait"); reset(); run(60); w(); out.waiting = total();
reading(400); reset(); run(200); out.reading = total();
location.hash = "#/de/speak"; document.hidden = true; T += 1e6; busyStudying(true); reset(); run(400); out.convoHidden = total(); busyStudying(false);
document.hidden = false; T += 1e6; busyStudying(true); reset(); run(300, (i) => { if (i % 60 === 0) markActive(); }); out.convoTalking = total(); busyStudying(false);
location.hash = "#/de"; T += 1e6; const inPanel = { target: { closest: (sel) => sel === "#assistant" } };
win.fire("keydown", inPanel); reset(); run(400); out.assist = total(); out.assistKinds = [...new Set(spans.map((s) => s[2]))];
T += 1e6; win.fire("assistant-busy", { detail: { busy: true, here: true } }); reset(); run(900); out.assistStuck = total();
win.fire("assistant-busy", { detail: { busy: false, here: true } });
T += 1e6; win.fire("keydown"); reset(); run(100); out.dashKinds = [...new Set(spans.map((s) => s[2]))];
location.hash = "#/de/review"; studyKind("study"); out.kindSet = currentKind();
location.hash = "#/de/review/cards"; out.kindStale = currentKind();
out.routes = ["#/de", "#/de/progress", "#/de/review", "#/de/review?more", "#/de/review/cards", "#/de/speak/x", "#/de/unit/a1-01/words", "#/de/drills", "#/de/drills/d1", "#/de/mind/wiki/x"].map(routeKind);
location.hash = "#/de/review"; studyKind("review"); win.fire("keydown"); reset(); run(30); fail = true; flush();
setImmediate(() => { out.kept = spans.length; fail = false; run(10); flush();
  setImmediate(() => { out.resent = posts[posts.length - 1].spans.length; out.left = spans.length; out.kinds = posts[posts.length - 1].spans.map((s) => s[2]); console.log(JSON.stringify(out)); }); });
"""


def check_page_clock():
    node = shutil.which("node")
    if not node:
        print("skip  the page's clock needs node")
        return
    js = (ROOT / "static" / "js" / "clock.js").read_text(encoding="utf-8")
    js = "\n".join(line for line in js.splitlines() if not line.startswith("import ")).replace("export function", "function").replace("export const", "const")
    done = subprocess.run([node, "-e", CLOCK_TEST.replace("__CLOCK__", js)], capture_output=True, text=True)
    try:
        o = json.loads(done.stdout)
    except ValueError:
        return check("the page's clock runs", False, done.stderr.strip()[:400])
    check("Review: 5 minutes after the last input (reading, thinking)", 299 <= o["review"] <= 301, str(o["review"]))
    check("a dashboard: 1 minute", 59 <= o["browse"] <= 61, str(o["browse"]))
    check("another app has focus: 30 s after the last input, hovering doesn't count", 29 <= o["unfocused"] <= 31, str(o["unfocused"]))
    check("hovering over a window that hasn't focus counts nothing", o["hover"] == 0, str(o["hover"]))
    check("a hidden window counts nothing…", o["hidden"] == 0, str(o["hidden"]))
    check("…unless the mic records or audio plays", 99 <= o["hiddenAudio"] <= 101 and 49 <= o["hiddenSpeaking"] <= 51, f"{o['hiddenAudio']} {o['hiddenSpeaking']}")
    check("waiting on Claude counts, with no input", 59 <= o["waiting"] <= 61, str(o["waiting"]))
    check("…and reading the answer (400 words: 100 s)", 99 <= o["reading"] <= 101, str(o["reading"]))
    check("a voice conversation left open stops counting after 2 minutes, hidden or not", 119 <= o["convoHidden"] <= 121, str(o["convoHidden"]))
    check("…and goes on while there's speech", 299 <= o["convoTalking"] <= 301, str(o["convoTalking"]))
    check("the assistant on a dashboard is study (3 minutes after the last input in it)", 179 <= o["assist"] <= 181 and o["assistKinds"] == ["study"], str(o))
    check("a reply that never ends stops counting after 10 minutes", 599 <= o["assistStuck"] <= 601, str(o["assistStuck"]))
    check("…the dashboard alone is browse", o["dashKinds"] == ["browse"], str(o["dashKinds"]))
    check("a page's kind holds on its route, not on the next", o["kindSet"] == "study" and o["kindStale"] == "browse", f"{o['kindSet']} {o['kindStale']}")
    check("the route's kind", o["routes"] == ["browse", "browse", "review", "review", "browse", "speak", "study", "browse", "study", "browse"], str(o["routes"]))
    check("a report that failed is kept and sent again with the next", o["kept"] >= 1 and o["resent"] >= 2 and o["left"] == 0 and set(o["kinds"]) == {"review"}, str(o))


def main():
    if os.environ.get("CHECK_TIME_AT"):
        CLOCK.at(os.environ["CHECK_TIME_AT"])
        print(f"(the clock says {dt.datetime.fromtimestamp(time.time()):%Y-%m-%d %H:%M})")
    check_union()
    with CLOCK.room(3600):  # (its stretches reach 50 minutes back from now, all of them today's)
        check_api()
    check_page_clock()
    check_durations()
    check_today_exam()
    check_plan()
    with CLOCK.room(3600):  # (today's sittings: a few minutes back from now)
        check_done()
    print("all good" if not failed else f"{failed} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
