"""Check the review load (language/app/deutsch.py, srs.py) against a throwaway progress folder: spreading picks the
lightest nearby day, the daily limit asks the cards closest to being forgotten and leaves the rest waiting, "more"
goes past it, a repeated card and a card reviewed twice don't use it up twice, and a discarded card is gone. Also what
the numbers around it say: a word is known once its card holds 3 weeks, and the pace behind the projected dates is over
the completed days since the learner started when that's under 4 weeks, with no date before three of them with study;
a learner placed past a level has the road start at that level's end.
The load governor (DESIGN §5): the forecast carries what a day can't take to the next; today's new words are at most
daily_new and fewer when the next three days are full; a card added past the budget is queued, not lost, and starts on a
later day in order; a mistake the editor keeps has its own allowance; the plan and the word bank follow the budget; old
cards (no "intro") count by their "added". Leeches: forgotten again after three lapses, a card is set aside, pointed at its
grammar point, and brought back (then set aside again only after two more). With 0 new words a day: the editor's undo and
the tutor's Add to Review queue their cards, and the plan says why. Vocabulary shows queued and set-aside words as such;
the forecast counts what Review asks (a pending mistake with the editor failing) and today's cards not due yet.
Review ahead: with nothing due, review cards due on a later day, at most 20% of their gap early (within 3 days) and
answered a day or more ago, closest to being forgotten first, 10 at a time; never a learning step, never a card due
later today, never while cards wait past the limit; an early answer isn't the limit's count, is logged "ahead", gains
less but still moves the card later (Hard doesn't lower its stability), and Today counts it as a review, once.

Run: python3 language/tools/check_reviews.py
"""

import datetime as dt
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
os.environ.setdefault("DEUTSCH_MIND_WORKER", "0")  # (no Learner Mind worker on a throwaway folder: it calls Claude)

import deutsch  # noqa: E402
import srs  # noqa: E402

failed = 0


def check(name, ok, detail=""):
    global failed
    print(f"{'ok  ' if ok else 'FAIL'}  {name}{f' ({detail})' if detail and not ok else ''}")
    failed += 0 if ok else 1


class Hub:
    def publish(self, *a, **k):
        pass


def card(i, last_days, s, now):
    return {"id": f"w:{i}", "kind": "word", "de": f"w{i}", "en": str(i), "state": "review", "s": s, "d": 5.0, "reps": 3, "lapses": 0,
            "last": now - last_days * srs.DAY, "due": now - 3600}


def main():
    now = time.time()
    # -- spreading
    check("short intervals stay as they are", srs.spread(2, now, {}) == 2)
    check("nothing else due: the interval stays", srs.spread(20, now, {}) == 20)
    busy = {srs._day(now + 20 * srs.DAY): 50, srs._day(now + 19 * srs.DAY): 40, srs._day(now + 21 * srs.DAY): 3, srs._day(now + 18 * srs.DAY): 3}
    check("a spike: the lightest day within 10%", srs.spread(20, now, {**busy, srs._day(now + 22 * srs.DAY): 0}) == 22)
    cards = {}
    for i in range(40):
        c = {"id": str(i)}
        for _ in range(3):
            srs.review(c, 3, now=now, due_by_day=srs.load(cards))
        c["last"] = now
        cards[str(i)] = c
    days = {srs._day(c["due"]) for c in cards.values()}
    check("cards learned together come back on several days", len(days) >= 3, str(len(days)))

    with tempfile.TemporaryDirectory() as tmp:
        de = deutsch.DeutschAPI(ROOT / "content", Hub(), None, prog=Path(tmp), stt=None)
        # 80 due cards; a low stability long ago is close to forgotten, a high one fresh isn't
        cards = {f"w:{i}": card(i, 5, 2 if i < 10 else 50, now) for i in range(80)}
        de.save_cards(cards)
        st = de.state()
        de.save(st)
        code, r = de.get("review", {"limit": "60"})
        check("known: only word cards that hold 3 weeks", r["stats"]["known"] == 70 and r["stats"]["in_review"] == 80, str(r["stats"]))
        sk = de.skill_bands(st, cards)
        check("…and the vocabulary band counts the same", sk["words_known"] == 70 and sk["words_in_review"] == 80, str(sk))
        young = {k: {**c, "s": 2} for k, c in cards.items()}
        sk = de.skill_bands(st, young)
        check("…none known yet: no estimate, but the words in review are said", sk["wortschatz"] == 0 and sk["words_known"] == 0 and sk["words_in_review"] == 80, str(sk))
        # (one word, one meaning: "known" is 3 weeks, "held" is a unit's measure, deutsch.word_held; Today said "held 3+ weeks")
        app = ROOT / "app"
        texts = {n: (ROOT / "static" / "js" / n).read_text(encoding="utf-8") for n in ("today.js", "progress.js")}
        texts.update({n: (app / n).read_text(encoding="utf-8") for n in ("playground.py", "tandem_know.py")})
        check("Today, Progress and the teacher say known for 3+ weeks, never held",
              "words known (3+ weeks)" in texts["today.js"] and not any("held 3+ weeks" in t for t in texts.values()), str([n for n, t in texts.items() if "held 3+ weeks" in t]))
        check("the limit: 50 of 80 today", len(r["cards"]) == 50 and r["stats"]["due"] == 50 and r["stats"]["waiting"] == 30, str(r["stats"]))
        check("closest to being forgotten first", {c["id"] for c in r["cards"][:10]} == {f"w:{i}" for i in range(10)})
        code, m = de.get("review", {"limit": "200", "more": "1"})
        check("more goes past the limit", len(m["cards"]) == 80)

        code, a = de.post("review", {"id": "w:0", "grade": 1})
        check("an answer counts once", de.state()["reviewed"][deutsch._today()] == 1, str(de.state().get("reviewed")))
        cards = de.cards()
        cards["w:0"]["due"] = time.time() - 1
        de.save_cards(cards)
        code, r = de.get("review", {"limit": "60"})
        check("a card still being learned comes first", r["cards"][0]["id"] == "w:0" and r["cards"][0]["state"] == "learning")
        code, a = de.post("review", {"id": "w:0", "grade": 3})
        check("a repeat after a slip doesn't count again", de.state()["reviewed"][deutsch._today()] == 1)
        for i in range(1, 50):
            de.post("review", {"id": f"w:{i}", "grade": 3})
        code, r = de.get("review", {"limit": "60"})
        check("limit reached: nothing more today", not [c for c in r["cards"] if c["state"] != "learning"] and r["stats"]["waiting"] == 30, str(r["stats"]))
        check("behind: a day's worth isn't waiting yet", r["stats"]["behind"] is False)

        code, s = de.post("settings", {"daily_reviews": 20})
        code, r = de.get("review", {"limit": "60"})
        check("behind once a day's worth is waiting", r["stats"]["behind"] is True, str(r["stats"]))
        code, s = de.post("settings", {"daily_reviews": 0})
        code, r = de.get("review", {"limit": "60"})
        check("no limit: everything", r["stats"]["waiting"] == 0 and r["stats"]["due"] == 30, str(r["stats"]))

        before = len(de.cards())
        de.post("cards/delete", {"id": "w:60"})
        check("a discarded card is gone", "w:60" not in de.cards() and len(de.cards()) == before - 1)
        # -- pace: a week's hour a day is an hour a day, not a quarter of one; over completed days (today is still going)
        today = dt.date.today()
        st["time"] = {(today - dt.timedelta(days=i)).isoformat(): {"study": 60} for i in range(7)}
        h = de.hours(st)
        check("a new learner's pace is over the completed days since they started", h["per_day"] == 60 and h["pace_days"] == 6, str(h))
        check("projected: the next level (after the one they're at by units), B2 and C1", de.learner_level(st)[0] == "A1"
              and [g["level"] for g in h["goals"]] == ["A2", "B2", "C1"] and h["goals"][0]["next"], str(h["goals"]))
        check("…at that pace", h["goals"][0]["eta"] == (today + dt.timedelta(days=343)).isoformat() and h["eta"] == h["goals"][-1]["eta"], str(h["goals"]))
        st["time"][today.isoformat()] = {"study": 300}
        check("…today's minutes count in the hours, not in the pace", de.hours(st)["per_day"] == 60 and de.hours(st)["total"] == 11, str(de.hours(st)))
        st["time"][(today - dt.timedelta(days=40)).isoformat()] = {"study": 60}
        h = de.hours(st)
        check("after 4 weeks: the last 4 weeks' pace", h["pace_days"] == 28 and h["per_day"] == 13, str(h))
        st["time"] = {today.isoformat(): {"study": 10}}
        h = de.hours(st)
        check("a first day's 10 minutes: its pace, no date", h["per_day"] == 10 and h["pace_days"] == 0 and not any(g["eta"] for g in h["goals"]) and not h["eta"], str(h))
        st["time"].update({(today - dt.timedelta(days=i)).isoformat(): {"study": 30} for i in (1, 4)})
        h = de.hours(st)
        check(f"…two completed days of study: still no date (it takes {deutsch.PACE_DAYS})", h["pace_days"] == 4 and h["per_day"] == 15 and not h["eta"], str(h))
        st["time"][(today - dt.timedelta(days=2)).isoformat()] = {"study": 30}
        check("…three: dated", de.hours(st)["eta"] is not None, str(de.hours(st)))
        # placed past A1: the road starts at the hours to the end of the level before (not from zero)
        st["time"] = {(today - dt.timedelta(days=i)).isoformat(): {"study": 60} for i in range(7)}
        st["current"] = next(u for u in de.order if de.meta[u]["level"] == "B1")
        h = de.hours(st)
        check("placed at B1 with 7 h logged: the road starts at A2's hours, B2 is what's left of them", de.learner_level(st)[0] == "B1" and h["road"] == de.hours_to["A2"]
              and h["total"] == 7 and h["goals"][0]["level"] == "B2" and h["goals"][0]["eta"] == (today + dt.timedelta(days=de.hours_to["B2"] - de.hours_to["A2"])).isoformat(), str(h))
        st.pop("current")
        check("…at A1 the road is the hours logged", de.hours(st)["road"] == 7, str(de.hours(st)))
        st["placed"] = {"level": "B1", "unit": next(u for u in de.order if de.meta[u]["level"] == "B1")}
        st["current"] = de.order[0]  # (they went back to it: with nothing picked, the course goes on from the placed unit)
        check("…placed at B1 by Find my level and back on an A1 unit: the road still starts at A2's hours", de.learner_level(st)[0] == "A1"
              and de.hours(st)["road"] == de.hours_to["A2"], str(de.hours(st)))
        st.pop("placed")
        st.pop("current")
        st["time"] = {}
        check("no time yet: no projection", all(g["eta"] is None for g in de.hours(st)["goals"]))

    # -- the load governor
    check("forecast: no limit, the days as they are", srs.forecast({"a": {"state": "review", "due": now - 9 * srs.DAY}, "b": {"state": "review", "due": now + srs.DAY},
                                                                    "c": {"state": "learning", "due": now}, "d": {"state": "review", "due": now, "suspended": True}}, 3, now=now) == [2, 1, 0])
    many = {str(i): {"state": "review", "due": now} for i in range(70)}
    check("forecast: what a day can't take waits for the next", srs.forecast(many, 4, cap=50, now=now, waiting=True) == ([50, 20, 0, 0], [20, 0, 0, 0]),
          str(srs.forecast(many, 4, cap=50, now=now, waiting=True)))
    check("…from what's left of today (a day never asks more than it can)", srs.forecast(many, 3, cap=50, left_today=10, now=now, waiting=True) == ([10, 50, 10], [60, 10, 0]))
    many["l"] = {"state": "learning", "due": now}
    check("…cards in their learning steps on top, not against the limit", srs.forecast(many, 2, cap=50, left_today=0, now=now) == [1, 50])
    del many["l"]
    with tempfile.TemporaryDirectory() as tmp:
        de = deutsch.DeutschAPI(ROOT / "content", Hub(), None, prog=Path(tmp), stt=None)
        de.curate_failed = now  # (the card editor never starts here)
        st = de.state()
        de.save(st)
        nb = de.new_budget({}, st)
        check("new words: the setting's 15 when the days are free", nb["want"] == 15 and nb["budget"] == 15 and nb["left"] == 15 and nb["room"] == 50, str(nb))
        old = {f"w:old{i}": {**card(1000 + i, 5, 50, now), "added": now - 2 * srs.DAY, "due": now + 30 * srs.DAY} for i in range(5)}
        old.update({f"w:new{i}": {**card(2000 + i, 0, 3, now), "added": now - 60, "due": now + 3 * srs.DAY} for i in range(4)})
        nb = de.new_budget(old, st)
        check("…a card made today counts (by its added: older cards have no intro), older ones don't", nb["words"] == 4 and nb["left"] == 11, str(nb))
        u = de.unit("a1-01")
        code, r = de.get("unit/a1-01", {})
        check("the unit says today's new words", r["new_words"]["left"] == 15 and r["new_words"]["budget"] == 15, str(r["new_words"]))
        de.post("unit/a1-01/words", {"results": [{"de": w["de"], "grade": 3} for w in u["words"][:15]]})
        code, r = de.get("unit/a1-01", {})
        check("15 words learnt: none left today", r["new_words"]["left"] == 0 and r["new_words"]["words"] == 15, str(r["new_words"]))
        # A save sent again (as the page closed, then when the batch goes on after a reload): a word learnt already is
        # taken once, its card and the log as they were (unit.js learnSession, deutsch.py _words_met).
        was, lines = de.cards()["w:" + deutsch.norm_key(u["words"][0]["de"])], (Path(tmp) / "log.jsonl").read_text().count('"words"')
        de.mind._queue(lambda q: q.update(jobs=[]))  # (the batch's own ingest gone: a resend must queue none)
        de.post("unit/a1-01/words", {"results": [{"de": u["words"][0]["de"], "grade": 1}]})
        check("a word's save sent again changes nothing: one answer, no second log line, nothing for the Learner Mind",
              de.cards()["w:" + deutsch.norm_key(u["words"][0]["de"])] == was and was["reps"] == 1
              and (Path(tmp) / "log.jsonl").read_text().count('"words"') == lines and not de.mind.jobs(),
              str([de.cards()["w:" + deutsch.norm_key(u["words"][0]["de"])], de.mind.jobs()]))
        code, r = de.post("unit/a1-01/words", {"results": [{"de": u["words"][1]["de"], "grade": 3}], "end": True, "batch": 15})
        last = [json.loads(x) for x in (Path(tmp) / "log.jsonl").read_text().splitlines() if '"words"' in x][-1]
        check("…with the batch's end: the end is logged, its words not counted again", last.get("end") is True and last["detail"].endswith(": 0 words")
              and not last.get("learnt"), str(last))
        de.post("unit/a1-01/words", {"results": [{"de": u["words"][15]["de"], "grade": 4}]})
        c = de.cards()["w:" + deutsch.norm_key(u["words"][15]["de"])]
        check("a Words session's grade is Good at most (an old page's Easy too): its first review in 3 days, not 16",
              c["s"] == round(srs.W[2], 4) and c["due"] - c["last"] < 5 * srs.DAY, str(c))
        cards = de.cards()  # (a word put in Review meanwhile, from a text say, and not answered yet: not a save sent again)
        c = cards[c["id"]] = {**de.word_card(u["words"][16], "a1-01"), "id": "w:" + deutsch.norm_key(u["words"][16]["de"]), "state": "learning", "due": time.time(), "intro": time.time()}
        de.save_cards(cards)
        de.post("unit/a1-01/words", {"results": [{"de": u["words"][16]["de"], "grade": 1}]})
        c = de.cards()[c["id"]]
        check("…a word in Review but never answered yet is still learnt by its Words save (missed: Again)", c.get("reps") == 1 and c["state"] == "learning", str(c))
        cards = de.cards()
        cards.pop(c["id"])  # (out again: what follows counts today's new words)
        de.save_cards(cards)
        check("…and the plan goes on with the unit's next step", any(b["kind"] == "unit" and not b["href"].endswith("/words") and "go on tomorrow" in b["sub"]
                                                                     for b in de.overview(de.state())["plan"]["blocks"]), str(de.overview(de.state())["plan"]["blocks"]))
        code, a = de.post("cards/add", {"cards": [{"kind": "word", "de": "der Leuchtturm", "en": "lighthouse"}, {"kind": "word", "de": "die Möwe", "en": "seagull"}]})
        cards = de.cards()
        check("past the budget a card is queued, not lost", a["added"] == 2 and a["queued"] == 2 and cards["w:der leuchtturm"]["state"] == "queued", str(a))
        check("…Review doesn't ask it, and it isn't a word learnt", not de.reviewable(cards["w:der leuchtturm"]) and not deutsch._known(cards, {"de": "der Leuchtturm"}))
        code, r = de.get("unit/a1-01", {})
        check("…nor known in a unit (its Words step offers it again)", "der Leuchtturm" not in r["known"])
        # the next day: today's cards are yesterday's
        cards = de.cards()
        for c in cards.values():
            if c.get("added"):
                c["added"] -= srs.DAY
            if c.get("queued"):
                c["queued"] -= srs.DAY - (1 if c["id"] == "w:die möwe" else 0)  # (die Möwe was added a moment later)
        de.save_cards(cards)
        st = de.state()
        st["settings"]["daily_new"] = 1
        de.save(st)
        code, r = de.get("review", {"limit": "60"})
        cards = de.cards()
        check("next day: the queue starts in order, as far as the budget goes", cards["w:der leuchtturm"]["state"] == "learning" and cards["w:der leuchtturm"].get("intro")
              and cards["w:die möwe"]["state"] == "queued", str({k: cards[k]["state"] for k in ("w:der leuchtturm", "w:die möwe")}))
        check("…and it's asked", any(c["id"] == "w:der leuchtturm" for c in r["cards"]))
        # the next days full: fewer (or no) new words
        st["settings"]["daily_new"] = 15
        de.save(st)
        cards = de.cards()
        for c in cards.values():  # (the words learnt yesterday come back later: only these fill the next days)
            if c.get("state") == "review":
                c["due"] = now + 20 * srs.DAY
        for i in range(45):
            cards[f"w:busy{i}"] = {**card(3000 + i, 1, 5, now), "added": now - 5 * srs.DAY, "due": now + 2 * srs.DAY}
        de.save_cards(cards)
        nb = de.new_budget(de.cards(), st)
        check("next days near the limit: fewer new words", nb["room"] == 5 and nb["words"] == 1 and nb["left"] == 4 and nb["budget"] == 5,
              str({k: nb[k] for k in ("budget", "room", "words", "left")}))
        code, w = de.get("wordbank/A1", {})
        check("…the word bank says the same", w["new_words"]["budget"] == nb["budget"])
        ov = de.overview(de.state())
        check("…the overview alone starts nothing (the Playground reads it)", de.cards()["w:die möwe"]["state"] == "queued")
        blocks = de.get("state", {})[1]["plan"]["blocks"]
        check("…Today starts the queued die Möwe first, then the plan's Words step has the rest", de.cards()["w:die möwe"]["state"] == "learning"
              and any(b["href"].endswith("/words") and "up to 3 new words today" in b["sub"] for b in blocks), str(blocks))
        for i in range(10):
            cards = de.cards()
            cards[f"w:busy-more{i}"] = {**card(4000 + i, 1, 5, now), "added": now - 5 * srs.DAY, "due": now + 2 * srs.DAY}
            de.save_cards(cards)
        nb = de.new_budget(de.cards(), st)
        check("…full: no room, but through today's reviews they may start 5 (earned)",
              nb["room"] == 0 and nb["budget"] == 5 and nb["earned"] and nb["left"] == 5 - nb["words"] and nb["words"] > 0 and not nb["after_reviews"], str(nb))
        held = de.new_budget(de.cards(), st, earned=False)
        check("…not for cards released from the queue", held["budget"] == 0 and held["left"] == 0 and not held["earned"], str(held))
        late = de.new_budget({**de.cards(), "w:late": {**card(9500, 1, 5, now), "added": now - 5 * srs.DAY, "due": now - 60}}, st)
        check("…with a review still due: none yet, 5 once it's done", late["budget"] == 0 and late["left"] == 0 and late["after_reviews"] == 5 and not late["earned"], str(late))
        some = {f"w:b{i}": {**card(9600 + i, 1, 5, now), "added": now - 5 * srs.DAY, "due": now + 2 * srs.DAY} for i in range(44)}
        half = de.new_budget(some, st)
        check("little room: mistakes take half of it at most, the rest is the words'", half["room"] == 6 and half["mistakes_left"] == 3 and half["left"] == 6, str(half))
        for i in range(3):
            some[f"m:h{i}"] = {"id": f"m:h{i}", "kind": "mistake", "state": "learning", "due": now + 600, "added": now, "intro": now}
        half = de.new_budget(some, st, earned=False)
        check("…their half started: 3 words still", half["mistakes"] == 3 and half["mistakes_left"] == 0 and half["left"] == 3 and half["budget"] == 3, str(half))
        # a mistake the editor keeps: its own allowance, the same room
        cards = de.cards()
        for k in [k for k in cards if k.startswith("w:busy")]:
            cards[k]["due"] = now + 20 * srs.DAY
        m = {"id": "m:ich habe gegeht", "kind": "mistake", "front": "Ich habe gegeht.", "back": "Ich bin gegangen.", "topic": "Perfekt mit sein",
             "curated": False, "state": "pending", "due": now, "added": now, "s": None, "d": None, "reps": 0, "lapses": 0}
        cards[m["id"]] = m
        de._apply_edit(m, {"id": m["id"], "action": "keep", "type": "fix", "prompt": "Ich habe gegeht.", "answers": ["Ich bin gegangen."]}, cards)
        check("a kept mistake starts while its allowance lasts", m["state"] == "learning" and m.get("intro"), m["state"])
        st["settings"]["daily_new"] = 1
        de.save(st)
        m2 = {**m, "id": "m:2", "front": "Er hat gelauft.", "state": "pending", "curated": False, "intro": None, "added": now}
        cards["m:2"] = m2
        de._apply_edit(m2, {"id": "m:2", "action": "keep", "type": "fix", "prompt": "Er hat gelauft.", "answers": ["Er ist gelaufen."]}, cards)
        check("…then it waits for a later day", m2["state"] == "queued" and not de.reviewable(m2), m2["state"])
        de.save_cards(cards)
        check("…not a mistake due for the Playground", not any("Er hat gelauft" in l for l in de.playground._bring_back(cards)))
        cards["w:queued-word"] = {"id": "w:queued-word", "kind": "word", "de": "die Zzzprobe", "en": "test", "state": "queued", "due": None, "added": now}
        de.save_cards(cards)
        check("…nor a queued word among the words they know", "die Zzzprobe" not in de._known_words(10000))
        code, r = de.post("cards/start", {"id": "m:2"})
        cards = de.cards()
        m2 = cards["m:2"]
        check("Start now: a queued card starts today, the learner's call", code == 200 and m2["state"] == "learning" and m2.get("intro") and de.reviewable(m2), str(r))
        check("…only a queued one", de.post("cards/start", {"id": "m:2"})[0] == 400)
        code, s = de.post("settings", {"daily_new": "lots"})
        check("the setting stays a number", s["settings"]["daily_new"] == 1)
        got = [de.post("settings", {"word_group": v})[1]["settings"]["word_group"] for v in (20, 3, "many", 500)]
        check("new words at a time: 15 by default, 5 at least, a number", s["settings"]["word_group"] == 15 and got == [20, 5, 5, 100], str(got))
        de.post("settings", {"word_group": 15})
        check("…past the budget by their choice: the budget stays what the forecast allows", de.new_budget(de.cards(), de.state())["budget"] <= 1)
        # no new words a day: undoing the editor's keep, the tutor's Add to Review, the plan's reason
        st = de.state()
        st["settings"]["daily_new"] = 0
        de.save(st)
        change = next(e["change"] for e in reversed(de._editor_entries()) if e.get("id") == "m:2" and e["action"] == "keep")
        de.editor_undo(change)
        check("undoing the editor's keep sends a new mistake through the budget again (none today: queued)", de.cards()["m:2"]["state"] == "queued",
              de.cards()["m:2"]["state"])
        a = de._action_apply({"op": "add_cards", "cards": [{"de": "die Qualle", "en": "jellyfish"}]})
        check("the tutor's Add to Review past the budget: queued", de.cards().get("w:die qualle", {}).get("state") == "queued" and "next days" in a["done"], str(a))
        de._action_undo(a["undo"])
        check("…and its undo removes the queued card", "w:die qualle" not in de.cards())
        sub = next((b["sub"] for b in de.overview(de.state())["plan"]["blocks"] if b["kind"] == "unit"), "")
        check("0 new words a day: the plan says it's their setting, not full days", "set 0 a day" in sub and "tomorrow" not in sub, sub)
        cards = de.cards()
        st["settings"]["daily_new"] = 15
        de.save(st)
        de.save_cards(cards)
        # Vocabulary shows a queued word as queued, and a word set aside as set aside
        wk = next(iter(de.vocab_catalog()["entries"]))
        cards[f"w:{wk}"] = {"id": f"w:{wk}", "kind": "word", "de": wk, "en": "x", "state": "queued", "due": None, "added": now, "queued": now}
        de.save_cards(cards)
        row = de.get("vocab", {})[1]["stats"].get(wk) or {}
        check("Vocabulary: a queued word says it starts later (not \"Not in Review\")", (row.get("card") or {}).get("state") == "queued" and not row["in_review"], str(row))
        cards[f"w:{wk}"].update(state="review", s=2.0, d=8.0, reps=6, lapses=4, last=now - srs.DAY, due=now, suspended=True, leech=True)
        de.save_cards(cards)
        row = de.get("vocab", {})[1]["stats"].get(wk) or {}
        check("…a word set aside says so", (row.get("card") or {}).get("leech") is True, str(row))
        del cards[f"w:{wk}"]
        de.save_cards(cards)
        # the forecast counts what Review asks: a pending mistake asked as it is, with the editor failing
        pend = {"m:p": {"id": "m:p", "kind": "mistake", "state": "pending", "due": now - 60, "added": now - srs.DAY}}
        de.curate_error = "the editor failed"
        check("the forecast counts a pending mistake Review asks (the editor failing)", de.forecast(pend, st, 2)[0] == 1)
        de.curate_error = ""
        check("…and not while the editor works on it", de.forecast(pend, st, 2)[0] == 0)
        if srs._day(now + 120) == srs._day(now):  # (not a moment before midnight)
            check("today's bar says how many of it come due later today",
                  de.new_budget({"w:z": {**card(9000, 1, 5, now), "due": now + 60}}, st)["later_today"] == 1)
        st["settings"]["daily_new"] = 15
        de.save(st)
        de.save_cards(cards)

        # -- leeches
        cards = de.cards()
        cards["m:leech"] = {**m, "id": "m:leech", "curated": True, "prompt": "Ich habe gegeht.", "answers": ["Ich bin gegangen."], "topic": "Perfekt (Satzklammer)",
                            "state": "review", "s": 2.0, "d": 8.0, "reps": 9, "lapses": 3, "last": now - 3 * srs.DAY, "due": now - 60, "added": now - 9 * srs.DAY, "intro": None}
        cards["w:slip"] = {**card(5000, 3, 2, now), "lapses": 2, "unit": "a1-01"}
        de.save_cards(cards)
        code, a = de.post("review", {"id": "w:slip", "grade": 1})
        check("two lapses and another: still in review", not a["card"].get("suspended") and a["set_aside"] is None)
        code, a = de.post("review", {"id": "m:leech", "grade": 1})
        check("three lapses and another: set aside", a["card"].get("suspended") and a["card"].get("leech") and a["card"]["lapses"] == 4, str(a["card"]))
        check("…pointed at its grammar point", any(p["href"].startswith("#/de/grammar/") for p in a["set_aside"]["points"]), str(a["set_aside"]))
        check("…counted, and listed with where to look", a["stats"]["set_aside"] == 1 and "m:leech" in de.get("cards", {})[1]["set_aside"])
        check("…Review doesn't ask it", all(c["id"] != "m:leech" for c in de.get("review", {"limit": "200", "more": "1"})[1]["cards"]))
        de.post("cards/suspend", {"id": "m:leech", "suspended": False})
        c = de.cards()["m:leech"]
        check("brought back: in Review again", not c.get("suspended") and not c.get("leech") and c["leech_back"] == 4 and de.reviewable(c))
        for lapses, aside in ((4, False), (5, True)):
            cards = de.cards()
            cards["m:leech"].update(state="review", last=time.time() - 3 * srs.DAY, due=time.time() - 60, lapses=lapses)
            de.save_cards(cards)
            code, a = de.post("review", {"id": "m:leech", "grade": 1})
            check(f"…set aside again only after two more lapses ({lapses + 1})", bool(a["card"].get("suspended")) == aside, str(a["card"].get("lapses")))
        cards = de.cards()
        cards["w:slip"].update(state="review", lapses=3, last=time.time() - 3 * srs.DAY, due=time.time() - 60)
        de.save_cards(cards)
        code, a = de.post("review", {"id": "w:slip", "grade": 1})
        check("a word set aside points to its unit", (a["set_aside"] or {}).get("word", {}).get("href") == "#/de/unit/a1-01/words", str(a["set_aside"]))
    ahead_checks()
    end_checks()
    known_checks()
    retire_rule_checks()
    retire_checks()
    seeded_and_twins_checks()
    print(f"{failed} failed")
    return 1 if failed else 0


def known_checks():
    """Words known (Review's Known, the Wortschatz band's count) as a unit's held counts them: a word that left Review as
    known for good counts, one set aside or suspended by hand doesn't; Words in review counts only what Review asks."""
    now = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        de = deutsch.DeutschAPI(ROOT / "content", Hub(), None, prog=Path(tmp), stt=None)
        c = lambda i, **kw: {**card(i, 5, 40, now), **kw}  # noqa: E731
        cards = {x["id"]: x for x in (c(0), c(1, suspended=True, retired=now), c(2, suspended=True, leech=now, lapses=3), c(3, suspended=True))}
        de.save_cards(cards)
        st = de.state()
        stats, bands = de.card_stats(cards, st), de.skill_bands(st, cards)
        check("words known: one known for good counts, one set aside or suspended by hand doesn't (as a unit's held)",
              stats["known"] == bands["words_known"] == 2 and stats["in_review"] == 1, f"{stats['known']} {bands['words_known']} {stats['in_review']}")


def end_checks():
    """A session's end (review.js endOffer, endTitle, run in node): a session asks 60 at most, so with a daily limit above
    that, or none, cards can still be due after one: they come first, and it isn't "all done" while they are."""
    import json
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        print("skip  review.js's end of a session needs node")
        return
    js = (ROOT / "static" / "js" / "review.js").read_text(encoding="utf-8")
    code = js[js.index("const SESSION ="):js.index("const AHEAD_NOTE")]
    test = code + r"""
const what = (st) => [endTitle(st), (endOffer(st).match(/id="(rv-\w+)"[^>]*>([^<]*)/) || []).slice(1).join(": ")];
console.log(JSON.stringify({ rest: what({ due: 20, waiting: 0 }), many: what({ due: 150, waiting: 0 }), held: what({ due: 0, waiting: 12 }),
  ahead: what({ due: 0, waiting: 0, ahead: 30, ahead_batch: 10 }), none: what({ due: 0, waiting: 0, ahead: 0 }), session: SESSION }));
"""
    done = subprocess.run([node, "-e", test], capture_output=True, text=True)
    out = json.loads(done.stdout) if done.returncode == 0 else {}
    check("review.js's end of a session runs", bool(out), done.stderr.strip()[:200])
    if not out:
        return
    check("a session's end with cards still due (a limit above 60, or none): it says how many and offers the next ones",
          out["rest"] == ["Fertig! 20 more are due.", "rv-rest: Review the next 20"] and out["many"] == ["Fertig! 150 more are due.", "rv-rest: Review the next 60"]
          and out["session"] == 60 and "review?limit=${SESSION}" in js, str(out))
    check("…nothing due: done, then what the limit holds back, or a batch ahead, as before",
          out["held"] == ["Fertig! Reviews done.", "rv-more: Review 12 more"] and out["ahead"] == ["Fertig! Reviews done.", "rv-ahead: Review 10 ahead"]
          and out["none"] == ["Fertig! Reviews done.", ""], str(out))


def retire_rule_checks():
    """srs.retires as a rule: thresholds, not answer counts (the spread moves the real paths either side of the threshold)."""
    base = {"kind": "word", "state": "review", "s": 269.3, "lapses": 0, "reps": 5}
    check("known for good: a word with a next gap of 100 days or more retires", srs.retires(base, 3, 60) and srs.retires(base, 4, 60))
    check("…99 days doesn't", not srs.retires({**base, "s": 99.0}, 3, 60))
    check("…100 does (the threshold)", srs.RETIRE_DAYS == 100 and srs.retires({**base, "s": 100.0}, 3, 60))
    check("…not on Hard", not srs.retires(base, 2, 60))
    check("…not after a lapse", not srs.retires({**base, "lapses": 1}, 3, 60))
    check("…not once brought back from set aside", not srs.retires({**base, "leech_back": 0}, 3, 60))
    check("…not when the learner kept it", not srs.retires({**base, "kept": 1.0}, 3, 60))
    check("…not seen under three weeks ago", srs.RETIRE_UNSEEN == 21 and not srs.retires(base, 3, 20.9) and srs.retires(base, 3, 21))
    two = srs.review(srs.review({"id": "w:e", "kind": "word"}, 4, now=1_700_000_000.0), 4, now=1_700_000_000.0 + 16 * srs.DAY)
    check("…so a second Easy answer 16 days after the first doesn't send a word out after two answers", two["s"] >= srs.RETIRE_DAYS and not srs.retires(two, 4, 16))
    check("…unless it came back from known for good (its first answer since decides)", srs.retires(base, 3, 0.01, back=True))
    check("…not as its second answer, however long unseen", srs.RETIRE_ANSWERS == 3 and not srs.retires({**base, "reps": 2}, 4, 60) and srs.retires({**base, "reps": 3}, 4, 60))
    late = srs.review(srs.review({"id": "w:o", "kind": "word"}, 4, now=1_700_000_000.0), 4, now=1_700_000_000.0 + 31 * srs.DAY)
    check("…so a word met once and answered again 15 days overdue stays, though its next gap is 100 days or more",
          late["s"] >= srs.RETIRE_DAYS and late["reps"] == 2 and not srs.retires(late, 4, 31), str(late["s"]))
    check("…never a phrase or a mistake", not srs.retires({**base, "kind": "phrase"}, 3, 60) and not srs.retires({**base, "kind": "mistake"}, 3, 60))
    check("…not in a learning step", not srs.retires({**base, "state": "learning"}, 3, 60))
    # The nominal paths (answered on the day, no spread): the first answer whose stability reaches the threshold after three weeks unseen retires, none before.
    for g, name in ((3, "all Good"), (4, "all Easy")):
        c, at, first, early = {"id": "w:x", "kind": "word"}, 1_700_000_000.0, None, False
        for n in range(1, 12):
            last = c.get("last")
            srs.review(c, g, now=at)
            hit = srs.retires(c, g, (at - last) / srs.DAY if last else 0)
            if hit and first is None:
                first = n
            early |= hit and c["s"] < srs.RETIRE_DAYS
            at = c["due"]
        check(f"the {name} path retires once its gap reaches 100 days, never sooner", first is not None and not early, f"answer {first}")
    # With the scheduler's spread (random loads) and answers ahead: whatever the path, retiring is exactly the threshold.
    import random
    rng = random.Random(7)
    ok = True
    for _ in range(200):
        c, at = {"id": "w:x", "kind": "word"}, 1_700_000_000.0
        for _ in range(8):
            last = c.get("last")
            g = rng.choice((3, 3, 4))
            load = {srs._day(at + d * srs.DAY): rng.randint(0, 30) for d in range(1, 400)}
            when = at - rng.uniform(0, 0.2) * (at - last) if last else at
            srs.review(c, g, now=when, due_by_day=load)
            unseen = (when - last) / srs.DAY if last else 0
            if srs.retires(c, g, unseen) != (c["s"] >= srs.RETIRE_DAYS and unseen >= srs.RETIRE_UNSEEN):
                ok = False
            at = c["due"]
    check("…with the spread and answers ahead, the rule is the threshold (stability 100, 21 days unseen)", ok)


def retire_checks():
    """Words known for good in the app: retired on the answer, kept out of Review and still counted, brought back by every
    signal with their memory untouched, the Cards page's list of changes, undo, and the migration for cards answered before."""
    import json
    import tandem_know
    now = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        prog = Path(tmp)
        de = deutsch.DeutschAPI(ROOT / "content", Hub(), None, prog=prog, stt=None)
        st = de.state()
        st["card_retire"] = {"v": deutsch.RETIRE_V}  # (the migration is checked on its own below)
        de.save(st)
        u = de.unit("a1-01")
        words = [w for w in u["words"] if w.get("pos") != "num"]
        nouns = [w for w in words if w["de"].split(" ")[0] in ("der", "die", "das")]
        words = [w for w in words if w not in nouns][:7] + nouns[:1]  # (the last one a noun: looked up by its form without the article)
        ids = ["w:" + deutsch.norm_key(w["de"]) for w in words]

        def ripe(i, w):  # a word answered Good every time, now due with a long gap behind it
            return {"id": ids[i], "kind": "word", "de": w["de"], "en": w["en"], "pos": w.get("pos"), "unit": "a1-01", "level": "A1",
                    "state": "review", "s": 200.0, "d": 3.0, "reps": 4, "lapses": 0, "last": now - 200 * srs.DAY, "due": now - 60}
        cards = {ids[i]: ripe(i, w) for i, w in enumerate(words[:8])}
        de.save_cards(cards)
        code, r = de.get("review", {"limit": "60"})
        served = {c["id"]: c for c in r["cards"]}
        check("GET review says which grades would make a word known for good", served[ids[0]].get("retire_on") == [3, 4], str(served[ids[0]].get("retire_on")))
        check("…never saved on the card", "retire_on" not in de.cards()[ids[0]])
        before = de.card_stats(de.cards(), de.state())
        code, a = de.post("review", {"id": ids[0], "grade": 3, "ms": 3000})
        c = de.cards()[ids[0]]
        check("Good on it: known for good, out of Review, memory kept", a.get("retired") is True and c.get("suspended") and c.get("retired")
              and c["state"] == "review" and c["s"] >= srs.RETIRE_DAYS and deutsch.kept_out(c), str({k: c.get(k) for k in ("s", "state", "suspended", "retired")}))
        check("…not asked, not in the load or the forecast", not de.reviewable(c) and srs.load({ids[0]: c}) == {} and sum(srs.forecast({ids[0]: c}, 400)) == 0
              and ids[0] not in {x["id"] for x in de.due(de.cards(), limit=500, st=de.state(), more=True)})
        cs = a["stats"]
        check("…words in review one fewer, known the same, known for good 1", cs["in_review"] == before["in_review"] - 1 and cs["known"] == before["known"] and cs["retired"] == 1,
              f"{before} -> {cs}")
        check("…still counted in the Wortschatz estimate", de.skill_bands(de.state())["words_retired"] == 1 and de.skill_bands(de.state())["words_known"] == before["known"])
        ed = [json.loads(x) for x in (prog / "editor.jsonl").read_text().splitlines()]
        check("…a line in editor.jsonl, named by its German", ed[-1]["action"] == "retired" and ed[-1]["id"] == ids[0] and ed[-1]["label"] == words[0]["de"], str(ed[-1]))
        recent = de.editor_status()["recent"]
        check("…listed as changed in the background, a word's", recent[0]["kind"] == "word" and recent[0]["action"] == "retired" and not recent[0].get("back"))
        check("…and the Cards page gets that list", de.get("cards", {})[1]["editor"]["recent"][0]["id"] == ids[0])
        code, g = de.post("review", {"id": ids[0], "grade": 3})
        check("a page still holding it can't grade it back in (409, gone)", code == 409 and g.get("gone") is True, str((code, g)))
        held = de.unit_skills(de.state(), "a1-01")["words"]["held"]
        states = tandem_know.word_states(de, u["words"])
        check("…still held in its unit (Unit clear) and in Tandem's word states", held >= 1 and words[0]["de"] in states["held"], f"{held} {states['held'][:3]}")
        check("…and Tandem's review lookup says what known for good is", "Known for good (1)" in tandem_know.cat_review(type("A", (), {"de": de})()))

        # keep, an overruled answer, Hard
        code, a = de.post("review", {"id": ids[1], "grade": 3, "keep": True})
        c = de.cards()[ids[1]]
        check("Keep it in my reviews: not retired, and never by this rule again", not a.get("retired") and c.get("kept") and not c.get("suspended")
              and not srs.retires({**c, "s": 900}, 4, 400))
        code, a = de.post("review", {"id": ids[2], "grade": 3, "override": True})
        check("I was right (typo) / It misheard me: graded Good, not retired", not a.get("retired") and not de.cards()[ids[2]].get("suspended"))
        code, a = de.post("review", {"id": ids[3], "grade": 2})
        check("Hard: not retired", not a.get("retired") and not de.cards()[ids[3]].get("suspended"))

        def retire(i, last_days=60):  # put word i out of Review as the rule does
            cards = de.cards()
            cards[ids[i]].update(s=300.0, state="review", last=now - last_days * srs.DAY, due=now + 300 * srs.DAY)
            de._retire(cards[ids[i]], "test")
            de.save_cards(cards)
            return dict(cards[ids[i]])

        def same_memory(was, c):
            return all(c.get(k) == was.get(k) for k in ("s", "d", "reps", "lapses", "last", "state"))

        def back_as(i, why, where):
            c = de.cards()[ids[i]]
            return (not c.get("suspended") and not c.get("retired") and (c.get("returned") or {}).get("why") == why
                    and (c.get("returned") or {}).get("where") == where and c["due"] <= time.time() + 1 and de.reviewable(c))

        # a unit Check: a Wortschatz item missed brings its word back; a grammar item with the same key doesn't
        was = retire(4, last_days=2)
        retire(5)
        code, r = de.post("unit/a1-01/check", {"score": 0.5, "right": 1, "n": 2, "wrong": [
            {"item": words[4]["en"], "answer": "x", "expected": words[4]["de"], "topic": "Wortschatz"},
            {"item": "y", "answer": "x", "expected": words[5]["de"], "topic": "Verbkonjugation"}]})
        c = de.cards()[ids[4]]
        check("missed in a unit Check: back in Review, due now, its memory untouched (no lapse)", back_as(4, "missed", "check") and same_memory(was, c), str(c))
        check("…a grammar item with the same key brings nothing back", deutsch.kept_out(de.cards()[ids[5]]))
        check("…the Check's answer says so", r.get("back") == [words[4]["de"]], str(r.get("back")))
        log = [json.loads(x) for x in (prog / "log.jsonl").read_text().splitlines()]
        check("…a cards line, came back (Tandem's teacher)", any(x["type"] == "cards" and x.get("act") == "came back" and x.get("why") == "missed" for x in log))
        check("…nothing written to reviews.jsonl (that is Review's answers)", not any(json.loads(x)["id"] == ids[4] for x in (prog / "reviews.jsonl").read_text().splitlines()))
        code, rv = de.get("review", {"limit": "60"})
        rest = [x["id"] for x in rv["cards"] if x["state"] != "learning"]
        check("…asked first among the review cards", rest[:1] == [ids[4]], str(rest[:3]))
        check("…its first answer since, right, makes it known for good again at once (seen 2 days ago)", de.post("review", {"id": ids[4], "grade": 3})[1].get("retired") is True
              and "returned" not in de.cards()[ids[4]])
        retire(5)
        code, r = de.post("level/A1/test", {"score": 0.5, "wrong": [{"item": words[5]["en"], "answer": "", "expected": words[5]["de"], "topic": "Wortschatz"}]})
        check("missed (or skipped) in a level test: back", back_as(5, "missed", "level"))
        code, a = de.post("review", {"id": ids[5], "grade": 1})
        c = de.cards()[ids[5]]
        check("…wrong in Review then: a real lapse, by Review's own rules", c["lapses"] == 1 and c["state"] == "learning" and not c.get("suspended") and not a.get("retired"))

        # a Words session: Again brings it back; another grade leaves it as it is
        was = retire(6)
        de.post("unit/a1-01/words", {"results": [{"de": words[6]["de"], "grade": 3}]})
        check("a Words session's Good on a word known for good: left as it is", de.cards()[ids[6]] == was)
        de.post("unit/a1-01/words", {"results": [{"de": words[6]["de"], "grade": 1}]})
        check("…Again: back, memory untouched", back_as(6, "missed", "words") and same_memory(was, de.cards()[ids[6]]))

        # looked up in a text (by the dictionary form without its article, when one card matches), added again, named in feedback
        noun = next(i for i in range(8) if words[i]["de"].split(" ")[0] in ("der", "die", "das"))
        was = retire(noun)
        real_ask = deutsch.claude_json.ask
        bare = words[noun]["de"].split(" ", 1)[1]
        deutsch.claude_json.ask = lambda *a, **k: {"de": bare, "en": "x", "pos": "noun", "ex": "x", "ex_en": "x"}
        try:
            out = de._do_explain_word({"word": bare, "sentence": f"Das ist {bare}.", "where": "read:a1-01"})
        finally:
            deutsch.claude_json.ask = real_ask
        check("looked up in a text: back, memory untouched, and the popup is told", out.get("back") is True and back_as(noun, "check", "lookup")
              and same_memory(was, de.cards()[ids[noun]]))
        retire(7)
        code, r = de.post("cards/add", {"cards": [{"kind": "word", "de": words[7]["de"], "en": words[7]["en"]}]})
        check("added again: back (it was skipped silently before)", r.get("back") == 1 and r["added"] == 0 and back_as(7, "check", "added"))
        retire(7)
        de._return_named([{"wrong": "x", "right": "y", "word": words[7]["de"]}, {"wrong": "z", "right": "w"}], "writing")
        check("named by an error's word in writing feedback: back", back_as(7, "check", "writing"))
        check("a dictionary form two cards share without the article names neither", de.word_card_id({"w:der see": {"kind": "word", "de": "der See"},
              "w:die see": {"kind": "word", "de": "die See"}}, "See") is None and de.word_card_id({"w:der see": {"kind": "word", "de": "der See"}}, "See") == "w:der see")

        # practised inside another card: missing that card brings it back
        cards = de.cards()
        cards["p:host"] = {"id": "p:host", "kind": "phrase", "front": "x", "de": "y", "curated": True, "task": "translate", "prompt": "x",
                           "answers": ["y"], "state": "review", "s": 30.0, "d": 5.0, "reps": 5, "lapses": 0, "last": now - 30 * srs.DAY, "due": now - 60}
        cards[ids[3]].update(suspended=True, folded_into="p:host", folded=now)
        de.save_cards(cards)
        check("a word practised inside another card is kept out (held, not asked)", deutsch.kept_out(de.cards()[ids[3]]))
        de.post("review", {"id": "p:host", "grade": 1})
        check("…back when that card is missed", back_as(3, "host", "host") and not de.cards()[ids[3]].get("folded_into"))

        # Bring back and undo
        retire(2)
        code, r = de.post("cards/suspend", {"id": ids[2], "suspended": False})
        c = de.cards()[ids[2]]
        check("Bring back: due now, kept (never retired by the rule again)", back_as(2, "asked", "cards") and c.get("kept") and r.get("card", {}).get("id") == ids[2])
        cards = de.cards()
        cards[ids[6]].pop("returned", None)  # (its last return was answered: a word leaves Review only on an answer, which clears it)
        de.save_cards(cards)
        was = retire(6)
        ch = next(e for e in de.editor_status()["recent"] if e["id"] == ids[6] and e["action"] == "retired" and not e.get("back"))
        out = de.editor_undo(ch["change"])
        c = de.cards()[ids[6]]
        check("Undo of a word known for good: back as it was (its own next review, its memory), no prompt given it", out["ok"]
              and not c.get("suspended") and not c.get("retired") and abs(c["due"] - was["due"]) < 1 and same_memory(was, c)
              and "prompt" not in c and "curated" not in c)
        check("…not due today, no 'back in Review' on its face, not kept (unlike Bring back)", c["due"] > time.time() + srs.DAY
              and not c.get("returned") and not c.get("kept") and c.get("retire_undone"))
        check("…the sweep and the migration leave it alone", ids[6] not in [x["id"] for x in de.retire_at_rest(de.cards())])
        served = de._served({**c, "last": now - 300 * srs.DAY}, now=now)
        check("…but a real answer in Review may still make it known for good, saying so (retire_on)", bool(served.get("retire_on")))
        try:
            de.editor_undo(ch["change"])
            check("…undone twice: refused", False)
        except ValueError:
            check("…undone twice: refused", True)
        retire(7)
        ch = next(e for e in de.editor_status()["recent"] if e["id"] == ids[7] and not e.get("back"))
        de._return_named([{"word": words[7]["de"]}], "speaking")
        rows = {e["change"]: e for e in de.editor_status()["recent"]}
        check("a change that reversed itself (the word came back) is listed as back, nothing to undo", rows[ch["change"]].get("back") is True)
        try:
            de.editor_undo(ch["change"])
            check("…and undo refuses it, rather than marking it kept", False)
        except ValueError as e:
            check("…and undo refuses it, rather than marking it kept", "already back" in str(e) and not de.cards()[ids[7]].get("kept"))
        retire(7)
        ch = next(e for e in de.editor_status()["recent"] if e["id"] == ids[7] and not e.get("back"))
        with open(prog / "editor.jsonl", "a", encoding="utf-8") as f:  # 600 later changes to other cards
            for n in range(600):
                f.write(json.dumps({"change": f"x{n}", "ts": now, "id": f"m:{n}", "action": "drop", "reason": "", "label": "", "before": {"kind": "mistake"}}) + "\n")
        check("…the list reads the last 500 lines", ch["change"] not in {e["change"] for e in de.editor_status()["recent"]})
        de.editor_undo(ch["change"])
        check("…undo reads the whole file: a change from long ago is still undone", not de.cards()[ids[7]].get("suspended")
              and de.cards()[ids[7]].get("retire_undone"))
        de.shutdown(stt=False)

    # The migration: words that already met the rule when it came leave once; only on a real last answer in Review.
    with tempfile.TemporaryDirectory() as tmp:
        prog = Path(tmp)
        de = deutsch.DeutschAPI(ROOT / "content", Hub(), None, prog=prog, stt=None)
        t1, t0 = now - 100 * srs.DAY, now - 300 * srs.DAY
        cards = {f"w:m{i}": {"id": f"w:m{i}", "kind": "word", "de": f"m{i}", "en": str(i), "state": "review", "s": 280.0, "d": 3.0, "reps": 5,
                             "lapses": 0, "last": t1, "due": now + 180 * srs.DAY, "added": t0} for i in range(5)}
        cards["w:m1"]["last"] = now - 10 * srs.DAY  # graded since in a Words session: no line for it
        cards["w:m2"]["s"] = 80.0  # not long enough
        cards["w:m3"]["lapses"] = 1  # forgotten once
        de.save_cards(cards)
        rows = [{"ts": t0, "id": f"w:m{i}", "grade": 3} for i in range(5)] + [{"ts": t1, "id": f"w:m{i}", "grade": 3} for i in range(5)]
        rows.append({"ts": t1 - 10 * srs.DAY, "id": "w:m4", "grade": 3})  # m4's last gap was 10 days: not a real recall after three weeks
        rows.sort(key=lambda r: r["ts"])
        (prog / "reviews.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
        de.get("review", {"limit": "60"})
        c = de.cards()
        check("the migration: a word that met the rule on its last answer leaves Review", deutsch.kept_out(c["w:m0"]))
        check("…not one graded since without a line, too short, lapsed, or seen 10 days before", not any(deutsch.kept_out(c[f"w:m{i}"]) for i in (1, 2, 3, 4)))
        check("…stamped, and each retirement can be undone", de.state()["card_retire"]["retired"] == 1 and de.editor_status()["recent"][0]["id"] == "w:m0")
        cards = de.cards()
        cards["w:m2"]["s"] = 300.0
        de.save_cards(cards)
        de.get("review", {"limit": "60"})
        check("…once: a second request doesn't run it again", not deutsch.kept_out(de.cards()["w:m2"]))
        de.shutdown(stt=False)


def seeded_and_twins_checks():
    """A tested-out word never retires on its first real answer, however long it waited; a lookup names the right twin."""
    import json
    now = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        prog = Path(tmp)
        de = deutsch.DeutschAPI(ROOT / "content", Hub(), None, prog=prog, stt=None)
        st = de.state()
        st["card_retire"] = {"v": deutsch.RETIRE_V}
        de.save(st)
        cards = {}
        n = de._seed_known(cards, "a1-01", now=now - 46 * srs.DAY)  # Test out, 46 days ago, never asked since
        for c in cards.values():
            c["due"] = now - 60
            c["s"] = 300.0  # (as high as a seeding could make it: still not earned by an answer)
        de.save_cards(cards)
        ids = sorted(cards)
        code, r = de.get("review", {"limit": "60"})
        check("seeded: a unit's words, unasked for 46 days, are served without retire_on", n > 5 and r["cards"]
              and not any(c.get("retire_on") for c in r["cards"]), str([c.get("retire_on") for c in r["cards"][:3]]))
        code, a = de.post("review", {"id": ids[0], "grade": 4, "ms": 2000})
        c = de.cards()[ids[0]]
        check("seeded: Easy on the first real answer, 46 days after Test out: not known for good", not a.get("retired") and not c.get("suspended")
              and c["reps"] == 2, str({k: c.get(k) for k in ("s", "reps", "suspended")}))
        rows = [{"ts": now - 30, "id": i, "grade": 4} for i in ids[1:4]]
        with open(prog / "reviews.jsonl", "a", encoding="utf-8") as f:
            f.write("".join(json.dumps(x) + "\n" for x in rows))
        cards = de.cards()
        for i in ids[1:4]:
            cards[i].update(last=now - 30, s=300.0)
        check("seeded: the sweep doesn't retire on a first real answer either (no line before it)",
              not [c["id"] for c in de.retire_at_rest(cards) if c["id"] in ids[1:4]])
        # Older lines for the word, from before the seeding (a card the learner once had, discarded, then Test out):
        # still its first answer since the seeding, so the sweep leaves it.
        seeded_at = cards[ids[1]]["seeded_at"] = now - 100 * srs.DAY  # (seeded longer ago here, for room on both sides)
        lines = (prog / "reviews.jsonl").read_text(encoding="utf-8")
        old = [{"ts": seeded_at - 200 * srs.DAY, "id": ids[1], "grade": 3}, {"ts": seeded_at - 100 * srs.DAY, "id": ids[1], "grade": 3}]
        (prog / "reviews.jsonl").write_text("".join(json.dumps(x) + "\n" for x in old) + lines, encoding="utf-8")
        check("seeded: lines from before its seeding don't count as an answer before it (the sweep leaves it)",
              ids[1] not in [c["id"] for c in de.retire_at_rest(cards)])
        with open(prog / "reviews.jsonl", "a", encoding="utf-8") as f:  # its second real answer, 60 days after the first: now it may
            f.write(json.dumps({"ts": now - 20, "id": ids[1], "grade": 4}) + "\n")
        cards[ids[1]].update(last=now - 20, reps=3)  # (seeded counts one, then its two real answers)
        rows = [json.loads(x) for x in (prog / "reviews.jsonl").read_text(encoding="utf-8").splitlines()]
        for x in rows:
            if x["id"] == ids[1] and x["ts"] == now - 30:
                x["ts"] = now - 60 * srs.DAY
        (prog / "reviews.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows), encoding="utf-8")
        check("seeded: its second real answer, weeks after the first, may (the sweep lists it)", ids[1] in [c["id"] for c in de.retire_at_rest(cards)])
        # Retired, back (missed), retired again: the older change says it left again, the newer has the Undo.
        cards = de.cards()
        cards[ids[5]].update(s=300.0, state="review", last=now - 60 * srs.DAY, seeded=None)
        de._retire(cards[ids[5]], "first")
        de.save_cards(cards)
        de._return_words([ids[5]], "missed", "vocab")
        cards = de.cards()
        cards[ids[5]].pop("returned", None)
        cards[ids[5]]["last"] = now - 1
        de._retire(cards[ids[5]], "second")
        de.save_cards(cards)
        rows = [e for e in de.editor_status()["recent"] if e["id"] == ids[5]]
        check("a change whose word left Review again since says so; the newer one has the Undo",
              [r.get("back") for r in rows] == [None, "again"] and [r["reason"] for r in rows] == ["second", "first"], str(rows))
        de.shutdown(stt=False)

    # Lookups: the right twin, and the course's "a / b" and "(Pl.)" entries.
    twins = {"w:essen": {"kind": "word", "de": "essen", "pos": "verb"}, "w:das essen": {"kind": "word", "de": "das Essen", "pos": "noun"},
             "w:morgen": {"kind": "word", "de": "morgen", "pos": "adv"}, "w:der morgen": {"kind": "word", "de": "der Morgen", "pos": "noun"},
             "w:die würde": {"kind": "word", "de": "die Würde", "pos": "noun"},
             "w:der lehrer / die lehrerin": {"kind": "word", "de": "der Lehrer / die Lehrerin", "pos": "noun"},
             "w:die eltern (pl.)": {"kind": "word", "de": "die Eltern (Pl.)", "pos": "noun"},
             "w:der see": {"kind": "word", "de": "der See"}, "w:die see": {"kind": "word", "de": "die See"}}
    de = deutsch.DeutschAPI
    got = {f: de.word_card_id(None, twins, f) for f in ("Essen", "essen", "Morgen", "morgen", "würde", "der Lehrer", "die Lehrerin",
                                                        "Lehrerin", "die Eltern", "Eltern", "See", "der See")}
    want = {"Essen": "w:das essen", "essen": "w:essen", "Morgen": "w:der morgen", "morgen": "w:morgen", "würde": None,
            "der Lehrer": "w:der lehrer / die lehrerin", "die Lehrerin": "w:der lehrer / die lehrerin", "Lehrerin": "w:der lehrer / die lehrerin",
            "die Eltern": "w:die eltern (pl.)", "Eltern": "w:die eltern (pl.)", "See": None, "der See": "w:der see"}
    check("lookups: a capital names the noun, lower case the verb or adverb; a/b halves and (Pl.) entries resolve; never a guess",
          got == want, str({k: v for k, v in got.items() if want[k] != v}))


def ahead_checks():
    import json
    now = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        de = deutsch.DeutschAPI(ROOT / "content", Hub(), None, prog=Path(tmp), stt=None)
        de.curate_failed = now

        def rc(i, gap_days, early, s=10.0):  # a review card with a gap of gap_days, due `early` of that gap from now
            due = now + early * gap_days * srs.DAY
            return {**card(i, 0, s, now), "last": due - gap_days * srs.DAY, "due": due}
        cards = {
            "w:a10": rc("a10", 10, 0.10),  # 1 day early of 10: in
            "w:a20": rc("a20", 10, 0.19),  # just inside 20%
            "w:a25": rc("a25", 10, 0.25),  # 25% early: out
            "w:far": rc("far", 30, 0.15),  # 15% of 30 days is 4.5 days: past the 3-day cap
            "w:low": rc("low", 8, 0.15, s=3.0),  # nearly due, low stability: the lowest recall
            "w:learn": {**rc("learn", 2, 0.1), "state": "learning"},  # (answered 1.8 days ago: never today, whatever the hour)
            "w:susp": {**rc("susp", 10, 0.1), "suspended": True},
        }
        de.save_cards(cards)
        st = de.state()
        de.save(st)
        got = [c["id"] for c in de.ahead(cards, now)]
        check("ahead: within 20% of the gap and 3 days, review cards only", set(got) == {"w:a10", "w:a20", "w:low"}, str(got))
        rec = [srs.recall(cards[k], now) for k in got]
        check("…closest to being forgotten first", rec == sorted(rec) and got[0] == "w:low", str(list(zip(got, rec))))
        code, r = de.get("review", {"limit": "60"})
        check("nothing due: Review asks nothing, and says how many it could ask ahead", r["cards"] == [] and r["stats"]["ahead"] == 3
              and r["stats"]["ahead_batch"] == 10 and r["stats"]["waiting"] == 0, str(r["stats"]))
        code, r = de.get("review", {"limit": "60", "ahead": "1"})
        check("?ahead: the batch, closest to being forgotten first", [c["id"] for c in r["cards"]] == got and r["ahead"] is True, str(r.get("ahead")))
        cards = de.cards()
        for i in range(25):
            cards[f"w:many{i}"] = rc(f"many{i}", 10, 0.15)
        de.save_cards(cards)
        code, r = de.get("review", {"limit": "60", "ahead": "1"})
        check("…10 at a time", len(r["cards"]) == 10 and r["stats"]["ahead"] == 28, str(len(r["cards"])))
        code, r = de.get("review", {"limit": "4", "ahead": "1"})
        check("…and no more than the limit asked", len(r["cards"]) == 4)

        before = dict(de.cards()["w:a10"])
        code, a = de.post("review", {"id": "w:a10", "grade": 3})
        after = a["card"]
        check("an answer ahead isn't today's limit's count", (de.state().get("reviewed") or {}).get(deutsch._today(), 0) == 0, str(de.state().get("reviewed")))
        rows = [json.loads(x) for x in (Path(tmp) / "reviews.jsonl").read_text().splitlines()]
        check("…logged as ahead", rows[-1]["id"] == "w:a10" and rows[-1].get("ahead") is True, str(rows[-1]))
        check("…Good: due later than it was, stability not lower", after["due"] > before["due"] and after["s"] >= before["s"] and after["state"] == "review",
              f"{before['due']}->{after['due']} s {before['s']}->{after['s']}")
        on_time = srs.review(dict(before), 3, now=before["due"])
        check("…a smaller boost than answering on time", after["s"] < on_time["s"], f"{after['s']} vs {on_time['s']}")
        check("…and no longer ahead", "w:a10" not in [c["id"] for c in de.ahead(de.cards())])

        cards = de.cards()
        cards["w:due"] = {**card("due", 5, 10.0, now)}  # due an hour ago
        de.save_cards(cards)
        code, r = de.get("review", {"limit": "60", "ahead": "1"})
        check("a card due comes first: ?ahead asks it, not the ones ahead", [c["id"] for c in r["cards"]] == ["w:due"] and r["ahead"] is False)
        de.post("review", {"id": "w:due", "grade": 3})
        rows = [json.loads(x) for x in (Path(tmp) / "reviews.jsonl").read_text().splitlines()]
        check("…answered on time: not flagged, and counted", "ahead" not in rows[-1] and de.state()["reviewed"][deutsch._today()] == 1, str(rows[-1]))

        # The day's end, an hour from now (patched): a card due before it is today's review, not ahead
        real_end = deutsch._day_end
        deutsch._day_end = lambda: now + 3600
        try:
            cards = de.cards()
            cards["w:today"] = {**rc("today", 10, 0.0), "due": now + 1800, "last": now + 1800 - 10 * srs.DAY}  # due later today
            cards["w:young"] = {**card("young", 0, 1.0, now), "last": now - 0.9 * srs.DAY, "due": now + 0.1 * srs.DAY}  # a 1-day gap, 0.9 days in
            cards["w:short"] = {**card("short", 0, 2.0, now), "last": now - 1.7 * srs.DAY, "due": now + 0.3 * srs.DAY}  # a 2-day gap, nearly due
            de.save_cards(cards)
            got = [c["id"] for c in de.ahead(de.cards(), now, limit=100)]
            check("ahead: not a card due later today", "w:today" not in got, str(got))
            check("…not a card answered under a day ago (a same-day answer would be a learning step)", "w:young" not in got and "w:short" in got, str(got))
            before = dict(de.cards()["w:short"])
            code, a = de.post("review", {"id": "w:short", "grade": 2})
            check("…Hard ahead on a short gap: stability not lower, due later", a["card"]["s"] >= before["s"] and a["card"]["due"] > before["due"],
                  f"s {before['s']}->{a['card']['s']}")
            rows = [json.loads(x) for x in (Path(tmp) / "reviews.jsonl").read_text().splitlines()]
            check("…logged as ahead", rows[-1]["id"] == "w:short" and rows[-1].get("ahead") is True, str(rows[-1]))
            n = (de.state().get("reviewed") or {}).get(deutsch._today(), 0)
            deutsch._day_end = lambda: now + 7200  # (it turns due mid-session: still today's)
            code, a = de.post("review", {"id": "w:today", "grade": 3})
            rows = [json.loads(x) for x in (Path(tmp) / "reviews.jsonl").read_text().splitlines()]
            check("a card due later today, answered early: counted, not flagged", "ahead" not in rows[-1]
                  and de.state()["reviewed"][deutsch._today()] == n + 1, str(rows[-1]))
        finally:
            deutsch._day_end = real_end
        cards = de.cards()
        for k in ("w:today", "w:young", "w:short"):
            del cards[k]
        de.save_cards(cards)
        with open(Path(tmp) / "reviews.jsonl", "w") as f:  # (just the answers before these)
            f.writelines(json.dumps(r) + "\n" for r in rows if r["id"] not in ("w:today", "w:short"))
        st = de.state()
        st["reviewed"] = {deutsch._today(): n}
        de.save(st)

        cards = de.cards()  # cards held by the limit: Review N more first, nothing ahead
        for i in range(60):
            cards[f"w:held{i}"] = card(f"held{i}", 5, 10.0, now)
        de.save_cards(cards)
        st = de.state()
        st["settings"]["daily_reviews"] = 1
        de.save(st)
        code, r = de.get("review", {"limit": "60", "ahead": "1"})
        check("cards held by the limit: ?ahead asks none ahead", r["cards"] == [] and r["stats"]["waiting"] == 60 and r["ahead"] is False, str(r["stats"]))
        st["settings"]["daily_reviews"] = 50
        de.save(st)
        for i in range(60):
            del cards[f"w:held{i}"]
        de.save_cards(cards)

        f = de.done_today(de.state(), de.cards())["facts"]
        check("Today: the answer ahead is a review card answered, with the one on time", f["answers"] == 2 and f["reviews"] == 2 and f["cards"] == 2, str(f))
        cards = de.cards()  # the card answered on time, answered ahead later the same day: one review card
        cards["w:due"].update(last=now - 9 * srs.DAY, due=now + 1.5 * srs.DAY)
        de.save_cards(cards)
        de.post("review", {"id": "w:due", "grade": 3})
        f = de.done_today(de.state(), de.cards())["facts"]
        check("…a card answered on time and then ahead counts once", f["answers"] == 3 and f["reviews"] == 2 and f["cards"] == 2, str(f))


if __name__ == "__main__":
    sys.exit(main())
