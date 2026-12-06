"""Check the review load (language/app/deutsch.py, srs.py) against a throwaway progress folder: spreading picks the
lightest nearby day, the daily limit asks the cards closest to being forgotten and leaves the rest waiting, "more"
goes past it, a repeated card and a card reviewed twice don't use it up twice, and a discarded card is gone. Also what
the numbers around it say: a word is known once its card holds 3 weeks, and the pace behind the projected dates is over
the days since the learner started when that's under 4 weeks.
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
        check("…none held yet: no estimate, but the words in review are said", sk["wortschatz"] == 0 and sk["words_known"] == 0 and sk["words_in_review"] == 80, str(sk))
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
        # -- pace: a week's hour a day is an hour a day, not a quarter of one
        today = dt.date.today()
        st["time"] = {(today - dt.timedelta(days=i)).isoformat(): {"study": 60} for i in range(7)}
        h = de.hours(st)
        check("a new learner's pace is over the days since they started", h["per_day"] == 60 and h["pace_days"] == 7, str(h))
        check("projected: the next level (after the one they're at by units), B2 and C1", de.learner_level(st)[0] == "A1"
              and [g["level"] for g in h["goals"]] == ["A2", "B2", "C1"] and h["goals"][0]["next"], str(h["goals"]))
        check("…at that pace", h["goals"][0]["eta"] == (today + dt.timedelta(days=343)).isoformat() and h["eta"] == h["goals"][-1]["eta"], str(h["goals"]))
        st["time"][(today - dt.timedelta(days=40)).isoformat()] = {"study": 60}
        h = de.hours(st)
        check("after 4 weeks: the last 4 weeks' pace", h["pace_days"] == 28 and h["per_day"] == 15, str(h))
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
    print(f"{failed} failed")
    return 1 if failed else 0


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
