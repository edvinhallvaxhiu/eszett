"""Check the levels on cards (language/app/deutsch.py GATED, DESIGN §5) against a throwaway progress folder: the level a
learner works in (gate_level: the current unit's, any unit started, a level done); a mistake's level from its point, then
Claude's, then its topic (the lowest candidate), none for a spelling slip; a new mistake or phrase of a later level is
parked by the one gate (_admit): Review, the forecast, the new-card budget and the counts leave it out; it comes back by
itself when they reach its level (a card with reviews to the state it had, a new one through the budget), or when they
bring it in (cards/unpark, never parked again); words are never parked. The migration levels old cards from their point
or topic, parks the live ones above the learner's level, leaves words and cards set aside alone, and changes nothing the
second time. The classifier levels what's left (Claude stubbed out) and parks what it finds of a later level; until
then a card stays in Review. The memory: a later level's mistake in speaking or writing is counted apart
(parked_mistakes), never a weakness (no mistakes entry, no evidence, no observation); a gap of a later level is kept
but out of every brief and the index (parked_for), unless pinned; Today's mistakes leave a later level's points out, the
Grammar page keeps them; the maintainer's records mark a later level's errors.

Run: python3 language/tools/check_levels.py
"""

import copy
import json
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
os.environ.setdefault("DEUTSCH_MIND_WORKER", "0")  # (no Learner Mind worker on a throwaway folder: it calls Claude)

import claude_json  # noqa: E402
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


def mistake(cid, topic, level=None, point=None, state="review", reps=3, **kw):
    c = {"id": cid, "kind": "mistake", "front": cid, "back": cid + "!", "topic": topic, "curated": True, "prompt": cid,
         "answers": [cid + "!"], "state": state, "due": time.time() - 60, "added": time.time() - 30 * 86400, "s": 5.0, "d": 5.0,
         "reps": reps, "lapses": 0, "last": time.time() - 5 * 86400, **kw}
    if level:
        c["level"] = level
    if point:
        c["point"] = point
    return c


def main():
    with tempfile.TemporaryDirectory() as tmp:
        prog = Path(tmp)
        de = deutsch.DeutschAPI(ROOT / "content", Hub(), prog=prog, stt=NoSTT(), profile={"id": "t", "name": "T"})
        st = de.state()
        de.save(st)

        # -- the level they work in
        check("a new learner works at A1", de.gate_level(st) == "A1")
        de._unit_prog(st, "b1-01")["steps"]["words"] = time.time()
        de._unit_prog(st, "b1-01")["ex"]["x:0"] = True
        check("a later unit only looked at (a step marked, an answer): still A1", de.gate_level(st) == "A1")
        st["units"].pop("b1-01")
        de._unit_prog(st, "a2-01")["check"]["passed"] = time.time()
        check("a unit finished at A2 (its Check passed): A2", de.gate_level(st) == "A2" and de.learner_level(st)[0] == "A1")
        st["units"].pop("a2-01")
        st["levels"]["A2"] = {"passed": time.time()}
        check("a level test passed: that level", de.gate_level(st) == "A2")
        st["levels"].pop("A2")
        de.save(st)

        # -- a mistake's level
        res = de._level_resolvers()
        check("by its point: the unit's level", de.error_level("wechselpraepositionen-wo-wohin", "Artikel", "A1", res) == ("A2", "point"))
        check("else Claude's", de.error_level(None, "Rechtschreibung", "B1", res) == ("B1", "claude"))
        check("else its topic (Nebensatz mit weil: A2)", de.error_level(None, "Nebensatz mit weil", None, res) == ("A2", "topic"))
        check("an A1 topic (Akkusativ)", de.error_level(None, "Akkusativ", None, res)[0] == "A1")
        check("a spelling slip: no level (the classifier's)", de.error_level(None, "Rechtschreibung", None, res) == (None, None))
        check("nothing at all: no level", de.error_level(None, "", None, res) == (None, None))
        check("a bare Perfekt may be the A1 one: never later than A1", de.topic_level("Perfekt / Plural", res) in ("A1", None) and de.topic_level("Perfekt", res) in ("A1", None))
        # (real topics from the learner's cards: A1 material a loose match or a bare heading took for a later level)
        loose = ["Präpositionen (aus/in)", "Präposition nach", "Präposition in + dem = im", "Redemittel"]
        check("a topic only a loose match or a heading levels: no level (the classifier's)", all(de.topic_level(t, res) is None for t in loose),
              str({t: de.topic_level(t, res) for t in loose}))
        ph = mistake("m:tirana", "Präpositionen (aus/in)", reps=4)
        de._set_level(ph, res=res)
        check("…so such a card is never parked by its topic", ph.get("level") is None and not de._above(ph, st))
        long = mistake("m:weil-long", "Nebensatz mit weil", reps=deutsch.TOPIC_PARK_REPS)
        de._set_level(long, res=res)
        check("a card levelled by its topic alone with a long review history stays (A2, not above)", long.get("level") == "A2" and long.get("level_src") == "topic"
              and not de._above(long, st))
        check("…one by its point is parked as ever", de._above({**long, "level_src": "point"}, st))
        check("two parts: the lowest", de.topic_level("Akkusativ / Nebensatz mit weil", res) == "A1")
        check("a later point and a kind of mistake: unknown (no guess)", de.topic_level("Anrede / Adjektivendung", res) is None
              and de.topic_level("zu + Infinitiv / Rechtschreibung", res) is None)
        check("a point's own title with a dash: that point", de.topic_level("Wechselpräpositionen: Wo? (Dativ) – Wohin? (Akkusativ)", res) == "A2")

        # -- new mistakes: parked by the gate, the rest as before
        claude_json_ask, claude_cli = claude_json.ask, claude_json.CLAUDE
        claude_json.CLAUDE = None  # (no editor or classifier run while the cards are made)
        de._mistake_cards([{"you_said": "ich weiß, dass er kommt nicht", "better": "ich weiß, dass er nicht kommt", "why": "", "topic": "Nebensatz mit dass", "point": ""},
                           {"you_said": "ich habe ein Hund", "better": "ich habe einen Hund", "why": "", "topic": "Akkusativ", "point": "akkusativ-artikel"},
                           {"you_said": "ich bin mude", "better": "ich bin müde", "why": "", "topic": "Rechtschreibung", "point": "spelling"}], "speaking t")
        cards = de.cards()
        a2, a1, sp = cards["m:ich weiß, dass er kommt nicht"], cards["m:ich habe ein hund"], cards["m:ich bin mude"]
        check("levelled when made: topic A2, point A1, spelling none", (a2.get("level"), a1.get("level"), sp.get("level")) == ("A2", "A1", None),
              str((a2.get("level"), a1.get("level"), sp.get("level"))))
        check("their source", a2.get("level_src") == "topic" and a1.get("level_src") == "point")
        for c in (a2, a1, sp):
            de._apply_edit(c, {"action": "keep", "type": "fix", "prompt": c["front"], "answers": [c["back"]]}, cards)
        de.save_cards(cards)
        check("the editor keeps an A2 mistake for an A1 learner: parked", a2["state"] == "parked" and a2["parked_for"] == "A2" and a2["parked_from"] == "pending",
              str(a2.get("state")))
        check("an A1 one: into Review", a1["state"] == "learning")
        check("one with no level: into Review (never hidden by a guess)", sp["state"] == "learning" and de._needs_level(sp))
        check("a parked card isn't reviewable, due or ahead", not de.reviewable(a2) and a2 not in de.due(cards, st=st) and a2 not in de.ahead(cards))
        stats = de.card_stats(cards, st)
        check("counts: parked apart, not in Your mistakes", stats["parked"] == 1 and stats["mistakes"] == 2 and stats["unlevelled"] == 1, str(stats))
        nb = de.new_budget(cards, st)
        check("the budget counts only what started (parked isn't new today)", nb["mistakes"] == 2, str(nb["mistakes"]))
        fc = de.forecast(cards, st)
        check("the forecast leaves it out", fc == de.forecast({k: c for k, c in cards.items() if c is not a2}, st))
        word = {"id": "w:der zug", "kind": "word", "de": "der Zug", "en": "train", "level": "B1", "added": time.time()}
        cards[word["id"]] = word
        de._admit(cards, st, word)
        check("a word of a later level is never parked", word["state"] in ("learning", "queued"))
        de.save_cards(cards)

        # -- a phrase the debrief suggested: levelled by the editor, parked when it's later
        code, r = de.post("cards/add", {"cards": [{"kind": "phrase", "front": "if I had time", "de": "wenn ich Zeit hätte", "back": "wenn ich Zeit hätte"}]})
        cards = de.cards()
        ph = cards["p:wenn ich zeit hätte"]
        check("a phrase without a level starts as before", code == 200 and ph["state"] == "learning" and not ph.get("level"))
        de._apply_edit(ph, {"action": "keep", "type": "translate", "prompt": "If I had time, I'd come.", "answers": ["Wenn ich Zeit hätte, käme ich."], "level": "B1"}, cards)
        check("the editor's level B1: parked", ph.get("level") == "B1" and ph.get("level_src") == "claude" and ph["state"] == "parked")
        de.save_cards(cards)
        code, r = de.post("cards/add", {"cards": [{"kind": "word", "de": "die Brücke", "en": "bridge", "unit": "a2-01"}]})
        check("a word from a unit's page gets the unit's level", de.cards()["w:die brücke"].get("level") == "A2" and "parked" in r)

        # -- reached: back by themselves
        cards = de.cards()
        withreps = mistake("m:weil ich habe", "Nebensatz mit weil", level="A2")
        de._park(withreps)
        cards[withreps["id"]] = withreps
        de.save_cards(cards)
        code, r = de.get("state", {})
        check("not yet: still parked", de.cards()["m:weil ich habe"]["state"] == "parked")
        st = de.state()
        de._unit_prog(st, "a2-01")["check"]["passed"] = time.time()
        de.save(st)
        code, r = de.get("review", {})
        cards = de.cards()
        back, new = cards["m:weil ich habe"], cards["m:ich weiß, dass er kommt nicht"]
        check("a reviewed card goes back to the state it had, due now at the earliest", back["state"] == "review" and back["due"] >= time.time() - 5
              and "parked_from" not in back and back["s"] == 5.0)
        check("a new one through the budget (learning or queued)", new["state"] in ("learning", "queued"), str(new["state"]))
        check("the B1 phrase still waits at A2", cards["p:wenn ich zeit hätte"]["state"] == "parked")
        code, r = de.post("cards/unpark", {"id": "p:wenn ich zeit hätte"})
        ph = de.cards()["p:wenn ich zeit hätte"]
        check("Bring in now: in today's reviews, and never parked again", code == 200 and ph["state"] == "learning" and ph.get("unparked") and not de._above(ph, de.state()))
        code, r = de.post("cards/unpark", {"id": "p:wenn ich zeit hätte"})
        check("only a parked card can be brought in", code == 400)
        code, r = de.get("cards", {})
        check("the Cards page has their level", r.get("level") == "A2" and "levelling" in r)

    # -- the migration, on old cards with no levels
    with tempfile.TemporaryDirectory() as tmp:
        prog = Path(tmp)
        de = deutsch.DeutschAPI(ROOT / "content", Hub(), prog=prog, stt=NoSTT(), profile={"id": "t", "name": "T"})
        st = de.state()
        de._unit_prog(st, "a1-03")["steps"]["words"] = time.time()
        de.save(st)
        old = {c["id"]: c for c in [
            mistake("m:a1", "Akkusativ"), mistake("m:a2", "Nebensatz mit weil"), mistake("m:b1", "Infinitiv mit zu"),
            mistake("m:pt", "egal", point="wechselpraepositionen-wo-wohin"), mistake("m:sp", "Rechtschreibung"),
            mistake("m:off", "Nebensatz mit weil", suspended=True), mistake("m:new", "TeKaMoLo", state="queued", reps=0),
            {"id": "w:haus", "kind": "word", "de": "das Haus", "en": "house", "unit": "a1-05", "state": "review", "due": time.time(), "reps": 2}]}
        de.save_cards(copy.deepcopy(old))
        claude_json.CLAUDE = None
        code, r = de.get("state", {})
        cards, st = de.cards(), de.state()
        run = st.get("card_levels") or {}
        check("migration: levelled from point or topic", run.get("levelled") == 6 and run.get("unlevelled") == 1, str(run))
        check("migration: the live ones above A1 parked, by level", run.get("parked") == {"A2": 2, "B1": 2}, str(run.get("parked")))
        check("parked keeps the FSRS memory and the old state", cards["m:a2"]["state"] == "parked" and cards["m:a2"]["parked_from"] == "review"
              and cards["m:a2"]["s"] == 5.0 and cards["m:a2"]["reps"] == 3)
        check("a queued card parked too (from queued)", cards["m:new"]["state"] == "parked" and cards["m:new"]["parked_from"] == "queued")
        check("a card set aside: levelled, not parked", cards["m:off"].get("level") == "A2" and cards["m:off"]["state"] == "review")
        check("the A1 one and the unlevelled one stay in Review", cards["m:a1"]["state"] == "review" and cards["m:sp"]["state"] == "review")
        check("a word: its unit's level, its state as it was", cards["w:haus"].get("level") == "A1" and cards["w:haus"]["state"] == "review")
        check("nothing else changed on a card", all({k: v for k, v in cards[i].items() if k not in ("level", "level_src", "state", "parked_for", "parked_at", "parked_from")}
                                                    == {k: v for k, v in old[i].items() if k != "state"} for i in old))
        before = json.dumps(de.cards(), sort_keys=True)
        state_before = json.dumps({k: v for k, v in de.state().items() if k != "settings"}, sort_keys=True)
        code, r = de.get("review", {})
        code, r = de.get("state", {})
        check("migration: the second time changes nothing", json.dumps(de.cards(), sort_keys=True) == before
              and json.dumps({k: v for k, v in de.state().items() if k != "settings"}, sort_keys=True) == state_before)
        check("migration: run again by hand, nothing", de._migrate_levels(de.cards(), de.state()) is None)

        # -- the classifier, Claude stubbed out
        asked = []

        def stub(prompt, schema, system, **kw):
            asked.append(prompt)
            return {"cards": [{"id": "m:sp", "level": "B1"}]}
        claude_json.ask, claude_json.CLAUDE = stub, "/bin/true"
        de._classify_loop()
        sp = de.cards()["m:sp"]
        check("classifier: Claude's level, and parked when later", len(asked) == 1 and "m:sp" in asked[0] and sp.get("level") == "B1"
              and sp.get("level_src") == "claude" and sp["state"] == "parked", str(sp.get("state")))
        de._classify_loop()
        check("classifier: nothing left, no call", len(asked) == 1)

        def broken(*a, **k):
            raise RuntimeError("no Claude")
        cards = de.cards()
        cards["m:sp2"] = mistake("m:sp2", "Rechtschreibung")
        de.save_cards(cards)
        claude_json.ask = broken
        de._classify_loop()
        check("classifier failing: the card stays in Review, the error kept", de.cards()["m:sp2"]["state"] == "review" and de.classify_error)
        claude_json.ask, claude_json.CLAUDE = claude_json_ask, claude_cli

        # -- the memory
        st = de.state()
        de._mistake(st, "Nebensatz mit weil", src="talk:x", free=True)
        de._mistake(st, "Akkusativ", src="talk:x", free=True)
        check("a later level's mistake in speaking: counted apart, not a weakness",
              "Nebensatz mit weil" not in st["mistakes"] and st["parked_mistakes"]["Nebensatz mit weil"]["level"] == "A2" and "Akkusativ" in st["mistakes"])
        de._mistake(st, "Nebensatz mit weil", src="unit:a2-01")
        check("in an exercise they chose: recorded as ever", "Nebensatz mit weil" in st["mistakes"])
        de.save(st)
        top = de.top_mistakes(st, gate="A1")
        check("Today leaves a later level's points out", all(t.get("level") in (None, "A1") for t in top) and any(t.get("level") == "A1" for t in top), str(top))
        check("the Grammar page keeps them", any(t.get("level") == "A2" for t in de.top_mistakes(st)))
        g_later = de.mind.add("gap", "Puts the verb second after weil.", tags=["topic:Nebensatz mit weil"])["id"]
        g_now = de.mind.add("gap", "Forgets the accusative -en after haben.", tags=["topic:Akkusativ"])["id"]
        g_pin = de.mind.add("gap", "Mixes up zu with the infinitive.", tags=["topic:Infinitiv mit zu"])["id"]
        de.mind.pin(g_pin)
        de.mind.recompute()
        items = {x["id"]: x for x in de.mind.data()["items"]}
        check("a gap of a later level: parked_for, kept in the store", items[g_later].get("parked_for") == "A2" and items[g_later]["status"] != "deprecated")
        check("a gap of their level, and a pinned one: not parked", not items[g_now].get("parked_for") and not items[g_pin].get("parked_for"))
        brief = de.mind.brief("teacher") + de.mind.brief("debrief")
        check("the briefs leave the later gap out", g_later not in brief and g_now in brief, brief)
        check("the index too", g_later not in de.mind._index_md(de.mind.data()) and g_now in de.mind._index_md(de.mind.data()))
        mark = de.mind._later_mark()
        check("the maintainer's records mark a later level's error", "later level A2" in mark({"topic": "Nebensatz mit weil"}) and mark({"topic": "Akkusativ"}) == "")
        check("the prompts that record mistakes say where they work", "works at A1" in de.point_menu(st))
    review_fixes()
    print("all ok" if not failed else f"{failed} failed")
    return 1 if failed else 0


def review_fixes():
    """The gate from real progress only; parking when the editor fails; the classifier's backoff; a parked card can't be
    graded; a release spread under the daily limit; Bring in now in today's reviews; the teacher's dossier and the
    mind's pending lines without a later level; the migration from version 1."""
    claude_json_ask, claude_cli = claude_json.ask, claude_json.CLAUDE
    with tempfile.TemporaryDirectory() as tmp:
        prog = Path(tmp)
        de = deutsch.DeutschAPI(ROOT / "content", Hub(), prog=prog, stt=NoSTT(), profile={"id": "t", "name": "T"})
        st = de.state()
        de.save(st)
        claude_json.CLAUDE = None
        cards = {c["id"]: c for c in [mistake("m:b1a", "x", level="B1", point="satzbau-tekamolo"), mistake("m:a2a", "x", level="A2", point="nebensatz-weil-dass")]}
        for c in cards.values():
            c["level_src"] = "point"
        de.save_cards(cards)
        de.get("cards", {})
        n0 = de.card_stats(de.cards(), de.state())["parked"]
        de.post("unit/b1-01/answer", {"key": "x:0", "ok": True})
        code, r = de.get("cards", {})
        check("one answer in a B1 unit: still A1, still parked", r.get("level") == "A1" and de.card_stats(de.cards(), de.state())["parked"] == n0 == 2,
              f"{r.get('level')} {n0}")

        # the editor failing or waiting: a new later-level mistake is parked at once
        de.curate_error = "no Claude"
        de._mistake_cards([{"you_said": "ich wohne in München seit fünf Jahren", "better": "ich wohne seit fünf Jahren in München", "why": "",
                            "topic": "Satzstellung (TeKaMoLo)", "point": "satzbau-tekamolo", "level": "B1"}], "speaking t")
        cards = de.cards()
        m = cards["m:ich wohne in münchen seit fünf jahren"]
        check("editor failing: a B1 mistake is parked from pending, never reviewable or due", m["state"] == "parked" and m["parked_from"] == "pending"
              and not de.reviewable(m) and m not in de.due(cards, st=de.state()))
        de.curate_error = ""
        de._apply_edit(m, {"action": "keep", "type": "fix", "prompt": m["front"], "answers": [m["back"]]}, cards)
        check("…the editor polishes it and it stays parked", m["state"] == "parked" and m.get("curated"))
        ph = {"id": "p:graded", "kind": "phrase", "front": "f", "de": "d", "back": "d", "state": "review", "reps": 1, "lapses": 0, "s": 2.0, "d": 5.0,
              "due": time.time() + 86400, "last": time.time(), "added": time.time() - 86400, "curated": False}
        cards[ph["id"]] = ph
        de._apply_edit(ph, {"action": "keep", "type": "translate", "prompt": "p", "answers": ["d"], "level": "B2"}, cards)
        check("a phrase graded once, levelled B2 by the editor: parked, its memory kept", ph["state"] == "parked" and ph["parked_from"] == "review" and ph["s"] == 2.0)
        de.save_cards(cards)

        # a parked card can't be graded
        before = json.dumps(de.cards()["m:b1a"], sort_keys=True)
        code, r = de.post("review", {"id": "m:b1a", "grade": 3})
        check("grading a parked card: 409, the card unchanged", code == 409 and json.dumps(de.cards()["m:b1a"], sort_keys=True) == before, str(code))

        # Bring in now: due now, in today's reviews
        cards = de.cards()
        cards["m:a2a"]["due"] = time.time() + 6 * 86400
        de.save_cards(cards)
        code, r = de.post("cards/unpark", {"id": "m:a2a"})
        check("Bring in now: due now, whatever its old due day", code == 200 and r["card"]["due"] <= time.time() + 1 and r["card"]["state"] == "review"
              and any(c["id"] == "m:a2a" for c in de.due(de.cards(), st=de.state())))

        # the classifier: a run that levels nothing backs off; a card tried CLASSIFY_TRIES times isn't sent again
        cards = de.cards()
        cards["m:sp"] = mistake("m:sp", "Rechtschreibung")
        de.save_cards(cards)
        asked = []

        def empty(prompt, schema, system, **kw):
            asked.append(1)
            return {"cards": []}
        claude_json.ask, claude_json.CLAUDE = empty, "/bin/true"
        de.classify_async()
        for _ in range(50):
            if not de.classifying:
                break
            time.sleep(0.05)
        for _ in range(4):
            de.get("state", {})
        time.sleep(0.2)
        check("classifier: nothing usable back: one call, then a wait (not every page load)", len(asked) == 1 and de.classify_failed, str(len(asked)))
        de.classify_failed = 0
        de._classify_loop()
        check("…after CLASSIFY_TRIES tries a card isn't sent again", de.cards()["m:sp"].get("classify_tries") == deutsch.CLASSIFY_TRIES
              and not de._needs_level(de.cards()["m:sp"]) and de.cards()["m:sp"]["state"] == "review")
        claude_json.ask, claude_json.CLAUDE = claude_json_ask, None

        # a release spread under the daily limit; one in learning before its first answer back to learning
        st = de.state()
        st["settings"]["daily_reviews"] = 10
        de.save(st)
        cards = de.cards()
        for i in range(30):
            c = mistake(f"m:many{i}", "x", level="A2", point="nebensatz-weil-dass", level_src="point")
            de._park(c)
            cards[c["id"]] = c
        lr = mistake("m:learn0", "x", level="A2", point="nebensatz-weil-dass", level_src="point", state="learning", reps=0)
        de._park(lr)
        cards[lr["id"]] = lr
        de.save_cards(cards)
        st = de.state()
        de._unit_prog(st, "a2-01")["check"]["passed"] = time.time()
        de.save(st)
        de.get("review", {})
        cards = de.cards()
        many = [cards[f"m:many{i}"] for i in range(30)]
        load = {}
        for c in cards.values():
            if c.get("state") == "review" and de.reviewable(c) and c.get("due"):  # (the limit is for review cards)
                load[srs_day(c["due"])] = load.get(srs_day(c["due"]), 0) + 1
        check("released: all back in Review, no parked_* fields left", all(c["state"] == "review" and not any(k.startswith("parked") for k in c) for c in many))
        check("…spread: no day over the daily limit", max(load.values()) <= 10, str(sorted(load.items())[:5]))
        check("…one in learning with no answer yet: back to learning, not through the budget", cards["m:learn0"]["state"] == "learning")

        # the teacher's dossier and the mind's pending lines leave a later level out
        st = de.state()
        st["units"].pop("a2-01")
        de.save(st)
        pg = de.playground
        sess = {"id": "s1", "cards": [{"state": "done", "spec": {"type": "gap", "title": "T"}, "result": {"score": 0.5, "errors": [
            {"wrong": "weil ich habe", "right": "weil ich habe … habe", "topic": "Nebensatz mit weil", "point": "nebensatz-weil-dass", "level": "A2"},
            {"wrong": "ich habe ein Hund", "right": "ich habe einen Hund", "topic": "Akkusativ", "point": "akkusativ-artikel", "level": "A1"}]}}], "worked": 1}
        pg.sessions, pg.session = (lambda: [sess]), (lambda sid: sess)
        bb = "\n".join(pg._bring_back(de.cards()))
        check("the Playground dossier: their level's error kept, a later level's left out", "einen Hund" in bb and "weil ich habe" not in bb, bb)
        de.mind.observe("debrief", "talk:x", "gap", "Verb second after weil again", tags=["topic:Nebensatz mit weil"])
        de.mind.observe("debrief", "talk:x", "gap", "Forgot the accusative -en", tags=["topic:Akkusativ"])
        pl = de.mind.pending_lines()
        check("the mind's pending lines: a later level's observation left out", "accusative" in pl and "after weil" not in pl, pl)

    # -- the migration from version 1 (a loose topic match parked A1 material)
    with tempfile.TemporaryDirectory() as tmp:
        prog = Path(tmp)
        de = deutsch.DeutschAPI(ROOT / "content", Hub(), prog=prog, stt=NoSTT(), profile={"id": "t", "name": "T"})
        st = de.state()
        st["card_levels"] = {"v": 1, "ts": time.time()}
        de.save(st)
        loose = mistake("m:tirana", "Präpositionen (aus/in)", level="A2", level_src="topic", reps=4, due=time.time() - 3 * 86400)
        de._park(loose)
        sure = mistake("m:dass", "Nebensatz mit dass", level="A2", level_src="topic", reps=1)
        de._park(sure)
        de.save_cards({c["id"]: c for c in (loose, sure)})
        de.get("cards", {})
        cards, st = de.cards(), de.state()
        t = cards["m:tirana"]
        check("v1 → v2: a loose topic's level gone, the card back in Review with its memory", t["state"] == "review" and "level" not in t
              and not any(k.startswith("parked") for k in t) and t["reps"] == 4 and t["s"] == 5.0, str(t))
        check("…a sure topic's card stays parked", cards["m:dass"]["state"] == "parked")
        check("…recorded", st["card_levels"]["v"] == deutsch.CARD_LEVELS_V and st["card_levels"]["unparked"] == 1, str(st["card_levels"]))
        snap = json.dumps(de.cards(), sort_keys=True)
        de.get("cards", {})
        check("…and nothing the second time", json.dumps(de.cards(), sort_keys=True) == snap)
    claude_json.ask, claude_json.CLAUDE = claude_json_ask, claude_cli


def srs_day(ts):
    import srs
    return srs._day(ts)


if __name__ == "__main__":
    sys.exit(main())
