"""Check Unit clear (language/app/deutsch.py unit_skills, CLEAR_BARS, DESIGN §3) against a throwaway progress folder: each
skill's score against its bar (words held: in review, stability CLEAR_WORD_S days or more, no Again in the last answers,
answered in Review on a later day than learnt unless Test out seeded it or it left Review as known;
grammar: right over at least CLEAR_GRAMMAR_COVER of the exercises; read: the step done, its score kept; speak and
write: the best conversation or text on the unit, its goals or length, less its mistakes on the unit's grammar per turn
or sentence; check: passed), a step marked done before scores were kept counting; unit_status's "clear" next to
"mastered" (the Check passed), the current unit moving on with the Check as before, the level's share and its Prüfung
by "clear"; Today's warning from CLEAR_WARN units started and not clear. Test out: the Check, a short conversation and
a short text (Claude stubbed out), each kept; all three passed clear the unit and put its words into Review as known
(a review state of TESTOUT_S days, spread over the days, "seeded", never new today), leaving a word already in review
as it was; a failed part says so and clears nothing. Find my level: 12 items a level (8 of the units' grammar, held out
of the step, never a free one; 4 words), spread over the level's units in order; 75% passes a level and the first not
passed ends it; the unit proposed is that level's first with a miss; the result is kept and logged for the teacher and
changes nothing else; only a yes to that unit moves the current unit and records "placed".

Run: python3 language/tools/check_clear.py
"""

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
import srs  # noqa: E402
import voice  # noqa: E402

failed = 0
DAY = 86400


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


class Fake:
    def __init__(self):
        self.answer = {}

    def __call__(self, prompt, schema, system, **kw):
        return json.loads(json.dumps(self.answer))


def word_cards(de, uid, n, s=10.0, state="review"):
    """The first n words of the unit as cards in `state`, with stability s: learnt ten days ago, last answered yesterday."""
    cards = de.cards()
    for w in de.unit(uid)["words"][:n]:
        c = de.word_card(w, uid)
        c.update(state=state, s=s, d=5.0, due=time.time() + 5 * DAY, last=time.time() - DAY, reps=3, lapses=0, added=time.time() - 10 * DAY)
        cards[c["id"]] = c
    de.save_cards(cards)


def answer_all(de, st, uid, right_share=1.0, share=1.0):
    """Answer `share` of the unit's step exercises, `right_share` of them right."""
    p = de._unit_prog(st, uid)
    keys = [f"{g['id']}:{i}" for g in de.unit(uid)["grammar"] for i in range(len(g["exercises"]))]
    keys = keys[:round(len(keys) * share)]
    for i, k in enumerate(keys):
        p["ex"][k] = i < round(len(keys) * right_share)
    de.save(st)


def session(de, uid, sid, turns, errors=(), goals_met=(1, 2, 3, 4), n_goals=5, **kw):
    goals = [{"n": i + 1, "text": f"g{i + 1}"} for i in range(n_goals)]
    rec = {"id": sid, "ts": time.time(), "mode": "mission", "unit": uid, "goals": goals, "stats": {"turns": turns},
           "debrief": {"errors": [{"topic": t, "point": p} for t, p in errors], "goals_met": list(goals_met), "band": 1}, **kw}
    (de.prog / "sessions").mkdir(exist_ok=True)
    (de.prog / "sessions" / f"{sid}.json").write_text(json.dumps(rec), encoding="utf-8")


def text(de, uid, wid, words, sentences, errors=()):
    per = -(-words // sentences)
    body = " ".join("Ich " + " ".join(["gern"] * (per - 1)) + "." for _ in range(sentences)).split()
    body = " ".join(body[:words]).rstrip(".") + "."
    rec = {"id": wid, "ts": time.time(), "unit": uid, "text": body, "words": words,
           "feedback": {"errors": [{"topic": t, "point": p} for t, p in errors], "band": 1}}
    (de.prog / "writing").mkdir(exist_ok=True)
    (de.prog / "writing" / f"{wid}.json").write_text(json.dumps(rec), encoding="utf-8")


def main():
    fake = Fake()
    real_ask, real_cli, real_warm = claude_json.ask, claude_json.CLAUDE, voice.Talk.warm
    claude_json.ask, claude_json.CLAUDE = fake, None  # (no card editor or classifier: their Claude calls)
    voice.Talk.warm = lambda self: None
    try:
        with tempfile.TemporaryDirectory() as tmp:
            run(Path(tmp), fake)
        with tempfile.TemporaryDirectory() as tmp:
            run_tries(Path(tmp))
    finally:
        claude_json.ask, claude_json.CLAUDE, voice.Talk.warm = real_ask, real_cli, real_warm
    print(f"\n{failed} failed")
    return 1 if failed else 0


def run(prog, fake):
    de = deutsch.DeutschAPI(ROOT / "content", Hub(), prog=prog, stt=NoSTT(), profile={"id": "t", "name": "T"})
    st = de.state()
    de.save(st)
    uid = "a1-03"
    u = de.unit(uid)
    g0 = u["grammar"][0]
    n_words = len(u["words"])

    # -- a new unit: nothing clear, every skill there with its bar
    s = de.unit_status(st, uid)
    check("unit_status keeps mastered and adds skills and clear", s["mastered"] is False and s["clear"] is False
          and list(s["skills"]) == ["words", "grammar", "read", "speak", "write", "check"], str(list(s.get("skills") or {})))
    check("each skill: score, bar, ok, hint, step", all(set(v) >= {"score", "bar", "ok", "hint", "step"} for v in s["skills"].values()))
    check("the bars are CLEAR_BARS", all(v["bar"] == deutsch.CLEAR_BARS[k] for k, v in s["skills"].items()))

    # -- words: held = in review, stability >= CLEAR_WORD_S, no Again in the last answers
    need = -(-n_words * 3 // 4)
    word_cards(de, uid, need - 1)
    sk = de.unit_skills(de.state(), uid)
    check("words: one short of the bar is not ok", not sk["words"]["ok"] and "1 more to go" in sk["words"]["hint"], sk["words"]["hint"])
    word_cards(de, uid, need)
    check("words: at the bar, ok", de.unit_skills(de.state(), uid)["words"]["ok"])
    cards = de.cards()
    w0 = cards["w:" + deutsch.norm_key(u["words"][0]["de"])]
    w0["s"] = 2.0
    de.save_cards(cards)
    check("a word with stability under CLEAR_WORD_S days isn't held", not de.unit_skills(de.state(), uid)["words"]["ok"])
    w0["s"] = 10.0
    de.save_cards(cards)
    with open(prog / "reviews.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.time(), "id": w0["id"], "grade": 1, "was": "review"}) + "\n")
    check("nor one with an Again in its last answers", not de.unit_skills(de.state(), uid)["words"]["ok"])
    with open(prog / "reviews.jsonl", "a", encoding="utf-8") as f:
        for _ in range(deutsch.CLEAR_WORD_LAST):
            f.write(json.dumps({"ts": time.time(), "id": w0["id"], "grade": 3, "was": "review"}) + "\n")
    check("held again once the Again is older than the last answers", de.unit_skills(de.state(), uid)["words"]["ok"])
    # …and only once answered in Review on a later day than it was learnt: a Words session alone, however it went, isn't
    # (deutsch.word_held, recalled_later: read from the card's reps, last, intro or added, so old cards count as they are)
    held = lambda: de.unit_skills(de.state(), uid)["words"]["held"]
    base, now = held(), time.time()
    for k, (what, fields, ok) in enumerate((
            ("learnt today in a Words session, Good, stable 3 days: not held yet", dict(reps=1, last=now - 60, added=now - 60, s=3.17), False),
            ("…learnt today, Easy before that was capped: not held yet", dict(reps=1, last=now - 60, added=now - 60, s=15.69), False),
            ("…answered again the same day: not held yet", dict(reps=2, last=now - 30, added=now - 60, s=4.46), False),
            ("…answered in Review on a later day: held", dict(reps=2, last=now - 60, added=now - 4 * DAY, s=8.0), True),
            ("…started from the queue (intro) the day of its Words session, answered the same day: not held", dict(reps=2, last=now - 30, added=now - 9 * DAY, intro=now - 60, s=4.46), False),
            ("an old card with no intro or added and two answers: held (its answers alone)", dict(reps=2, last=now - DAY, added=None, s=8.0), True),
            ("a word Test out seeded, never answered since: held, as before", dict(reps=1, last=now - 60, added=now - 60, s=25.0, seeded="testout", seeded_at=now - 60), True),
            ("a word known for good: held, as before", dict(reps=1, last=now - 60, added=now - 60, s=120.0, suspended=True, retired=now), True))):
        cards = de.cards()
        c = cards["w:" + deutsch.norm_key(u["words"][0]["de"])]
        keep = dict(c)
        c.update(fields)
        de.save_cards(cards)
        check(what, held() == base - (not ok), f"{held()} of a base of {base}")
        cards[c["id"]] = keep
        de.save_cards(cards)
    check("the Words step's own save makes no word held the day it is learnt (a unit's words learnt today)",
          not any(deutsch.word_held(c, []) for c in [deutsch.srs.review({"state": "new", "added": now}, g, now=now) for g in (3, 4)]))

    # -- grammar: right over at least CLEAR_GRAMMAR_COVER of the exercises
    st = de.state()
    answer_all(de, st, uid, right_share=1.0, share=0.15)
    sk = de.unit_skills(st, uid)
    check("grammar: all right but too few done: not ok", not sk["grammar"]["ok"] and "do at least" in sk["grammar"]["hint"], sk["grammar"]["hint"])
    st["units"][uid]["ex"] = {}
    answer_all(de, st, uid, right_share=0.8, share=0.7)
    check("grammar: 80% right over 70%: ok", de.unit_skills(st, uid)["grammar"]["ok"])
    st["units"][uid]["ex"] = {}
    answer_all(de, st, uid, right_share=0.6, share=1.0)
    check("grammar: 60% right: not ok", not de.unit_skills(st, uid)["grammar"]["ok"])
    answer_all(de, st, uid, right_share=0.9, share=1.0)

    # -- read: the step done; its score kept from now on
    code, r = de.post(f"unit/{uid}/step", {"step": "read", "right": 4, "n": 5})
    st = de.state()
    check("read: the step done, ok, with its score kept", r["status"]["skills"]["read"]["ok"] and st["units"][uid]["read"]["right"] == 4
          and "4 of 5" in r["status"]["skills"]["read"]["hint"])

    # -- speak: goals met (the mission's pass rule: 4 of 5, 6 of 8) less the unit's grammar mistakes per turn
    topic = g0["title"]
    session(de, uid, "s1", 10, errors=[(topic, "")] * 4)
    sk = de.unit_skills(de.state(), uid)
    check("speak: goals met, 4 unit mistakes in 10 turns: 0.6, not ok", abs(sk["speak"]["score"] - 0.6) < 1e-6 and not sk["speak"]["ok"], str(sk["speak"]))
    session(de, uid, "s2", 10, errors=[(topic, ""), ("Rechtschreibung", ""), ("Wortstellung im Nebensatz", "")])
    sk = de.unit_skills(de.state(), uid)
    check("only the unit's own grammar counts (1 of 3 here): 0.9, ok, the best session", abs(sk["speak"]["score"] - 0.9) < 1e-6 and sk["speak"]["ok"], str(sk["speak"]))
    session(de, uid, "s3", 10, goals_met=(1, 2))
    check("goals short of the pass rule score less (a new file is read: the cache follows the folder)",
          de.unit_skills(de.state(), uid)["speak"]["score"] == 0.9 and de.talk_score(de._clear_summary("talk", json.loads((prog / "sessions" / "s3.json").read_text())),
                                                                                       {g["id"] for g in u["grammar"]}, de._clear_data(de.state()))[0] == 0.5)

    talk_score = lambda sid: de.talk_score(de._clear_summary("talk", json.loads((prog / "sessions" / f"{sid}.json").read_text())),
                                           {g["id"] for g in u["grammar"]}, de._clear_data(de.state()))[0]
    session(de, uid, "s4", 10, goals_met=(1, 2, 3, 4, 5, 6), n_goals=8)
    session(de, uid, "s5", 10, goals_met=(1, 2, 3), n_goals=8)
    check("a mission of eight goals asks six: six met is the whole score, three half of it", talk_score("s4") == 1.0 and talk_score("s5") == 0.5,
          f"{talk_score('s4')}, {talk_score('s5')}")
    rec = json.loads((prog / "sessions" / "s1.json").read_text())
    for e in rec["debrief"]["errors"][:2]:
        e["dropped"] = True
    (prog / "sessions" / "s6.json").write_text(json.dumps({**rec, "id": "s6"}), encoding="utf-8")
    check("an error dropped as misheard doesn't count: 2 of 4 left in 10 turns, 0.8", abs(talk_score("s6") - 0.8) < 1e-6, str(talk_score("s6")))

    # -- write: long enough, less the unit's grammar mistakes per sentence
    mw = u["write"]["min_words"]
    text(de, uid, "w1", deutsch.DeutschAPI.write_min(mw) - 1, 6)
    check("write: too short: 0", de.unit_skills(de.state(), uid)["write"]["score"] == 0)
    text(de, uid, "w2", mw, 6, errors=[(topic, g0["id"])] * 2)
    sk = de.unit_skills(de.state(), uid)
    check("write: 2 unit mistakes (by point) in 6 sentences: not ok", not sk["write"]["ok"] and abs(sk["write"]["score"] - 2 / 3) < 1e-3, str(sk["write"]))
    text(de, uid, "w3", mw, 6, errors=[(topic, g0["id"])])
    check("write: 1 in 6: ok", de.unit_skills(de.state(), uid)["write"]["ok"])

    # -- the Check, and clear
    st = de.state()
    s = de.unit_status(st, uid)
    check("all but the Check: not clear yet", not s["clear"] and not s["mastered"] and not s["skills"]["check"]["ok"])
    code, r = de.post(f"unit/{uid}/check", {"score": 0.85, "missed_topics": []})
    check("the Check passed: mastered and clear", r["status"]["mastered"] and r["status"]["clear"], str({k: v["ok"] for k, v in r["status"]["skills"].items()}))
    # A word that left Review because it is known (known for good, or practised inside another card) is still held:
    # the unit stays clear, and the level with it. A word set aside by Review is not.
    held = de.unit_skills(de.state(), uid)["words"]["held"]
    cards = de.cards()
    mine = [c for c in cards.values() if c.get("unit") == uid and c.get("kind") == "word" and c.get("state") == "review"]
    for i, c in enumerate(mine):
        c.update(suspended=True, **({"retired": time.time()} if i % 2 else {"folded_into": "p:host", "folded": time.time()}))
    de.save_cards(cards)
    s = de.unit_status(de.state(), uid)
    check("its words known for good or practised inside another card: still held, still clear",
          s["clear"] and de.unit_skills(de.state(), uid)["words"]["held"] == held, f"{held} -> {de.unit_skills(de.state(), uid)['words']['held']}")
    mine[0].update(retired=None, folded_into=None, leech=time.time())
    de.save_cards(cards)
    check("…a word set aside is not held", de.unit_skills(de.state(), uid)["words"]["held"] == held - 1)
    for c in mine:
        for k in ("suspended", "retired", "folded_into", "folded", "leech"):
            c.pop(k, None)
    de.save_cards(cards)

    # -- history: a step marked done before scores were kept counts
    old = "a1-04"
    st = de.state()
    p = de._unit_prog(st, old)
    p["steps"].update(grammar=time.time(), speak=time.time(), write=time.time())
    de.save(st)
    sk = de.unit_skills(st, old)
    check("steps done before scores: grammar, speak, write ok", sk["grammar"]["ok"] and sk["speak"]["ok"] and sk["write"]["ok"]
          and sk["speak"]["hint"].startswith("Done before"))

    # -- mastered vs clear: the current unit moves on with the Check; the level's share and its Prüfung go by clear
    st = de.state()
    p = de._unit_prog(st, "a1-01")
    p["check"] = {"best": 0.9, "passed": time.time(), "tries": [{"ts": time.time(), "score": 0.9}]}
    de.save(st)
    a1 = [x for x in de.order if de.meta[x]["level"] == "A1"]
    check("a unit with its Check passed but not clear: the current unit moves on (as before)", de.current_unit(st) not in ("a1-01", uid))
    check("the level's share counts clear units only", abs(de.learner_level(st)[1] - 1 / len(a1)) < 1e-9, str(de.learner_level(st)))
    check("mastered 2, clear 1", sum(de._mastered(st, x) for x in de.order) == 2 and sum(de._clear(st, x) for x in de.order) == 1)
    check("no Prüfung while the level's units aren't clear", not de.level_clear(st, "A1")
          and not any(b["kind"] == "test" for b in de.plan(st, de.card_stats(de.cards(), st), de.overview(st)["current"])["blocks"]))
    code, lv = de.get("level/A1", {})
    check("the level page counts both", lv["mastered"] == 2 and lv["clear"] == 1)

    # -- Today's warning: CLEAR_WARN units started and not clear
    st = de.state()
    check("two started and not clear: no warning", de.overview(st)["unclear"] is None, str(de.units_unclear(st)))
    de._unit_prog(st, "a1-05")["steps"]["words"] = time.time()
    de.save(st)
    ov = de.overview(st)
    check("three: the warning, with the oldest and what it needs", ov["unclear"] and ov["unclear"]["n"] == 3 and ov["unclear"]["oldest"]["id"] == "a1-01"
          and ov["unclear"]["oldest"]["step"] in de.unit_steps("a1-01"), str(ov["unclear"]))
    check("Today has units_clear and units_mastered", ov["units_clear"] == 1 and ov["units_mastered"] == 2)

    # -- Test out: the Check, a short talk, a short text
    tid = "a1-06"
    tu = de.unit(tid)
    tg = tu["grammar"][0]
    cards = de.cards()
    known = de.word_card(tu["words"][0], tid)
    known.update(state="review", s=4.0, d=5.0, due=time.time() + 2 * DAY, last=time.time() - DAY, reps=4, lapses=1)
    queued = de.word_card(tu["words"][1], tid)
    queued.update(state="queued", queued=time.time())
    cards[known["id"]], cards[queued["id"]] = known, queued
    de.save_cards(cards)
    before = de.new_budget(de.cards(), de.state())
    code, r = de.post(f"unit/{tid}/check", {"score": 0.7, "missed_topics": [], "testout": True})
    t = r["status"]["testout"]["parts"]
    check("a failed Check part is kept, not ok", code == 200 and t["check"]["ok"] is False and t["check"]["score"] == 0.7 and not r["status"]["clear"])
    code, r = de.post(f"unit/{tid}/check", {"score": 0.9, "missed_topics": [], "testout": True})
    check("passed: the part ok, mastered, not clear yet", r["status"]["testout"]["parts"]["check"]["ok"] and r["status"]["mastered"] and not r["status"]["clear"]
          and not r["tested_out"])

    # the short talk: a mission with the first TESTOUT_GOALS goals
    fake.answer = {"checks": []}
    sess = de.talk_start({"mode": "mission", "unit": tid, "testout": True})
    talk = de.talks[sess["session"]]
    check("the talk is short: the mission's first goals, a test-out title", talk.meta["testout"] and
          len([g for g in talk.meta["goals"] if not g.get("optional")]) == min(deutsch.TESTOUT_GOALS, len(tu["speak"]["goals"]))
          and talk.meta["title"].startswith("Test out") and talk.meta["pivots_left"] == 0, str(talk.meta["goals"]))
    talk.turns += [{"who": "you", "text": "Ich wohne in Berlin und ich arbeite viel", "ts": 0} for _ in range(6)]
    fake.answer = {"summary": "s", "errors": [{"you_said": "x", "better": "y", "why": "", "topic": tg["title"], "point": "", "level": "A1"}] * 3,
                   "upgrades": [], "strengths": [], "band": 1.2, "band_why": "b", "next_focus": "n", "goals_met": [1, 2, 3], "english_words": 0}
    rec = de._do_debrief({"session": talk.id})
    check("3 unit mistakes in 6 turns: the speaking part fails, and says why", rec["testout"] and rec["clear"]["ok"] is False and rec["clear"]["mistakes"] == 3,
          str(rec.get("clear")))
    sess = de.talk_start({"mode": "mission", "unit": tid, "testout": True})
    talk = de.talks[sess["session"]]
    talk.turns += [{"who": "you", "text": "Ich wohne in Berlin und ich arbeite viel", "ts": 0} for _ in range(6)]
    fake.answer = {**fake.answer, "errors": []}
    rec = de._do_debrief({"session": talk.id})
    check("again with no mistakes: passed", rec["clear"]["ok"] and not rec["clear"]["tested_out"])
    saved = json.loads((prog / "sessions" / f"{talk.id}.json").read_text(encoding="utf-8"))
    check("the session keeps testout and its result", saved.get("testout") and saved.get("clear", {}).get("ok"))

    # the short text
    fake.answer = {"corrected": "c", "errors": [], "scores": {"task": 3, "coherence": 3, "vocabulary": 3, "structures": 3}, "band": 1.3,
                   "summary": "s", "next_focus": "n", "model_text": "m"}
    short = " ".join(["Ich wohne in Berlin."] * 2)
    rec = de._do_write({"unit": tid, "level": "A1", "task": "t", "text": short, "testout": True})
    check("a text under the short minimum fails", rec["clear"]["ok"] is False and not de.state()["units"][tid].get("tested_out"))
    body = " ".join(["Ich wohne in Berlin."] * 6)
    # A rewrite (Check again, its corrections and the model answer to hand) is feedback only: it doesn't score the part
    # nor replace it, and its log line has no score (write.js says so on the page).
    was = dict(de.state()["units"][tid]["testout"]["write"])
    time.sleep(1.1)  # (a text's id is its second: the rewrite's is another)
    again = de._do_write({"unit": tid, "level": "A1", "task": "t", "text": body, "testout": True, "rewrite_of": rec["id"]})
    st = de.state()
    line = next((e for e in de.recent(5) if e["type"] == "write" and e.get("id") == again["id"]), {})
    check("a rewrite of Test out's text scores nothing: the part stays as it was, nothing tested out",
          again.get("rewrite_of") == rec["id"] and "clear" not in again and st["units"][tid]["testout"]["write"] == was
          and not st["units"][tid].get("tested_out") and line.get("testout") and "score" not in line, f"{again.get('clear')} {line}")
    ujs = (ROOT / "static" / "js" / "unit.js").read_text(encoding="utf-8")
    check("…and the page says it is feedback only", "Feedback only: a rewrite doesn't score Test out's text" in ujs and "if (!c) {" in ujs)
    time.sleep(1.1)
    t0 = time.time()
    rec = de._do_write({"unit": tid, "level": "A1", "task": "t", "text": body, "testout": True})
    st = de.state()
    check("all three passed: tested out, with the scores", rec["clear"]["ok"] and rec["clear"]["tested_out"] and st["units"][tid]["tested_out"]["check"] == 0.9)
    s = de.unit_status(st, tid)
    check("the unit is clear, every skill ok (Tested out where it had no score)", s["clear"] and s["tested_out"] and all(v["ok"] for v in s["skills"].values()))

    # the words: into Review as known
    cards = de.cards()
    ws = [cards.get("w:" + deutsch.norm_key(w["de"])) for w in tu["words"]]
    seeded = [c for c in ws if c and c.get("seeded")]
    check("every word without a memory is seeded", len(seeded) == len(tu["words"]) - 1, f"{len(seeded)} of {len(tu['words'])}")
    check("a word already in review keeps its memory", cards[known["id"]]["s"] == 4.0 and not cards[known["id"]].get("seeded"))
    check("a queued word is seeded (out of the queue)", cards[queued["id"]].get("seeded") and cards[queued["id"]]["state"] == "review"
          and "queued" not in cards[queued["id"]])
    check("in review with a long stability", all(c["state"] == "review" and deutsch.TESTOUT_S[0] <= c["s"] <= deutsch.TESTOUT_S[1] for c in seeded))
    days = sorted({srs._day(c["due"]) for c in seeded})
    soonest = min(c["due"] for c in seeded) - t0
    check("due over many days, none soon", len(days) >= min(8, len(seeded) // 3) and soonest >= 17 * DAY, f"{len(days)} days, soonest {soonest / DAY:.1f}")
    per_day = max(sum(1 for c in seeded if srs._day(c["due"]) == d) for d in days)
    check("not bunched on a day", per_day <= max(3, len(seeded) // 6), f"{per_day} on one day")
    after = de.new_budget(cards, st)
    check("not new words today: the budget is untouched", after["words"] == before["words"] and after["left"] == before["left"], f"{before['left']} -> {after['left']}")
    check("the words skill is now ok on its own", de.unit_skills(st, tid)["words"]["ok"])
    check("nothing due today from them", not any(c.get("seeded") for c in de.due(cards, st=st)))
    code, r = de.post(f"unit/{tid}/check", {"score": 0.95, "missed_topics": [], "testout": True})
    check("a part after: nothing seeded twice", sum(1 for c in de.cards().values() if c.get("seeded")) == len(seeded) and not r["tested_out"])
    check("the log says so", any(e["type"] == "testout" for e in de.recent(20)))

    # -- Test out's words aren't a review sitting, nor words known, until they are reviewed
    (prog / "reviews.jsonl").rename(prog / "reviews.bak")  # (no answer logged today: the cards' last answers stand in)
    rows = de.done_today(st, cards)
    (prog / "reviews.bak").rename(prog / "reviews.jsonl")
    rows = rows.get("rows", []) if isinstance(rows, dict) else rows
    check("Done today: no Review row from the seeded words", not any(r.get("title") == "Review" for r in rows),
          str([(r.get("title"), r.get("detail")) for r in rows]))
    check("words known leave the seeded words out", de.skill_bands(st, cards)["words_known"] == 0 and de.card_stats(cards, st).get("mature", 0) in (0, None)
          or de.skill_bands(st, cards)["words_known"] == 0, str(de.skill_bands(st, cards)["words_known"]))
    one = seeded[0]
    srs.review(one, 3, now=time.time() + 30 * DAY)
    check("once reviewed, a seeded word counts", deutsch._seed_only(one) is False)

    # -- the grammar bar is reachable from the grammar step alone, in every unit
    bad = []
    for x in de.order:
        ux = de.unit(x)
        if not ux or "grammar" not in de.unit_steps(x):
            continue
        st2 = {"units": {x: {"ex": {}, "steps": {}}}, "settings": {}, "levels": {}, "time": {}}
        for g in ux["grammar"]:
            for i in range(min(deutsch.CORE_EXERCISES, len(g["exercises"]))):
                st2["units"][x]["ex"][f"{g['id']}:{i}"] = True
            for i in range(len(g.get("produce") or [])):
                st2["units"][x]["ex"][f"{g['id']}:p{i}"] = True
        data = {**de._clear_data(de.state()), "pts": de.grammar_index(st2)}
        sk = de.unit_skills(st2, x, data)
        if not sk.get("grammar", {}).get("ok"):
            bad.append((x, sk.get("grammar", {}).get("score")))
    check("every unit: all of the grammar step's exercises right is grammar ok", not bad, str(bad[:6]))

    # -- the speaking part needs TESTOUT_MIN_TURNS turns
    sid2 = "a1-07"
    fake.answer = {"checks": []}
    sess = de.talk_start({"mode": "mission", "unit": sid2, "testout": True})
    talk = de.talks[sess["session"]]
    talk.turns += [{"who": "you", "text": "Ich wohne in Berlin und ich arbeite viel", "ts": 0} for _ in range(2)]
    fake.answer = {"summary": "s", "errors": [], "upgrades": [], "strengths": [], "band": 1.2, "band_why": "b", "next_focus": "n",
                   "goals_met": [1, 2, 3], "english_words": 0}
    rec = de._do_debrief({"session": talk.id})
    check("Test out speaking: 2 turns are too short, whatever the goals", rec["clear"]["ok"] is False and rec["clear"].get("short")
          and rec["clear"].get("min_turns") == deutsch.TESTOUT_MIN_TURNS, str(rec.get("clear")))

    # -- a Check passed the usual way counts for Test out's Check
    st = de.state()
    code, r = de.post(f"unit/{sid2}/check", {"score": 0.85, "missed_topics": []})
    t = r["status"]["testout"]["parts"]
    check("Test out's Check part: the unit's Check, passed the usual way", t["check"]["ok"] and t["check"].get("from") == "check" and not r["tested_out"])

    # -- units passed before Unit clear keep their standing; a GET writes nothing
    with tempfile.TemporaryDirectory() as tmp2:
        p2 = Path(tmp2)
        de2 = deutsch.DeutschAPI(ROOT / "content", Hub(), prog=p2, stt=NoSTT(), profile={"id": "t2", "name": "T2"})
        st = de2.state()
        for x in ("a1-01", "a1-02"):
            de2._unit_prog(st, x)["check"] = {"best": 0.9, "passed": time.time() - 9 * DAY, "tries": [{"ts": time.time() - 9 * DAY, "score": 0.9}]}
            de2._unit_prog(st, x)["steps"]["words"] = time.time() - 9 * DAY
        de2._unit_prog(st, "a1-03")["steps"]["words"] = time.time() - 9 * DAY
        de2._unit_prog(st, "a1-04")["steps"]["words"] = time.time() - 9 * DAY
        de2.save(st)
        raw = (p2 / "state.json").read_bytes()
        code, ov = de2.get("syllabus", {})
        by = {u["id"]: u for u in ov["units"]}
        check("a Check passed before Unit clear: clear (kept), the meters as they are", by["a1-01"]["clear"] and by["a1-01"]["clear_kept"]
              and not all(v["ok"] and not v.get("kept") for v in by["a1-01"]["skills"].values()))
        check("…read by a GET without writing", (p2 / "state.json").read_bytes() == raw)
        de2.post("time", {"kind": "study", "minutes": 0})
        st = de2.state()
        check("…written by the first POST, once, adding fields only", st["unit_clear"]["kept"] == ["a1-01", "a1-02"] and st["units"]["a1-01"]["clear_kept"]
              and st["units"]["a1-01"]["check"]["best"] == 0.9)
        de2.post(f"unit/a1-03/check", {"score": 0.9, "missed_topics": []})
        st = de2.state()
        check("a Check passed after: not kept (the measure counts)", not st["units"]["a1-03"].get("clear_kept") and not de2._clear(st, "a1-03"))
        check("…and the migration doesn't run again", de2._migrate_clear(st) is None)
        uc = de2._unclear_line(st)
        check("Today's warning leaves the kept units out", uc is None or not {"a1-01", "a1-02"} & set(uc["units"]), str(uc))
        de2._unit_prog(st, "a1-05")["steps"]["words"] = time.time()
        de2._unit_prog(st, "a1-06")["steps"]["words"] = time.time()
        uc = de2._unclear_line(st)
        check("the note picks the oldest unit with a step to do today (not words alone)", uc and uc["pick"]["step"] != "words"
              and (uc["review"] or uc["pick"]["todo"] != ["words"]), str(uc))

    # -- Find my level: 12 items a level from the units, 75% passes a level, it stops at the first not passed; the result
    # proposes a unit and changes nothing until their yes, which moves the current unit and records "placed"
    with tempfile.TemporaryDirectory() as tmp3:
        p3 = Path(tmp3)
        de3 = deutsch.DeutschAPI(ROOT / "content", Hub(), prog=p3, stt=NoSTT(), profile={"id": "t3", "name": "T3"})
        de3.save(de3.state())
        check("Today offers Find my level to a new learner", de3.overview(de3.state())["place_offer"] is True)
        for L in deutsch.LEVELS:
            units = [x for x in de3.order if de3.meta[x]["level"] == L]
            its = de3.placement_items(L)
            on = [it["unit"] for it in its]
            gram = [it for it in its if "ex" in it]
            held = all(any({k: v for k, v in e.items() if k != "explain"} == it["ex"] for g in de3.unit(it["unit"])["grammar"] if g["title"] == it["topic"]
                           for e in (g["exercises"][deutsch.CORE_EXERCISES:] or g["exercises"])) for it in gram)
            check(f"{L}: 12 items, 4 words and 8 grammar, on {min(12, len(units))} units in order, the first and the last among them",
                  len(its) == 12 and sum("word" in it for it in its) == 4 and len(gram) == 8 and on == sorted(on, key=de3.order.index)
                  and len(set(on)) == min(12, len(units)) and on[0] == units[0] and on[-1] == units[-1], str(on))
            check(f"…{L}'s grammar items the units' own, held out of the step, never free, no explanation; words not numbers", held
                  and all(it["ex"].get("type") != "free" and "explain" not in it["ex"] for it in gram)
                  and all(it["word"].get("pos") != "num" and it["word"].get("de") for it in its if "word" in it))
        code, got = de3.get("placement/B1", {})
        check("GET placement/<L> gives that level's items", code == 200 and len(got["items"]) == 12 and all(de3.meta[it["unit"]]["level"] == "B1" for it in got["items"]))
        st = de3.state()
        a1 = [x for x in de3.order if de3.meta[x]["level"] == "A1"]
        a2 = [x for x in de3.order if de3.meta[x]["level"] == "A2"]
        c1 = [x for x in de3.order if de3.meta[x]["level"] == "C1"]
        right = lambda us, miss=(): [[u, u not in miss] for u in us]
        r = de3.placement_result(st, {"A1": right(a1), "A2": right(a2, (a2[3], a2[5], a2[6], a2[8])), "B1": right(c1)})
        check("A1 passed, A2 not (8 of 12): A1 reached, start at A2's first unit with a miss; what comes after A2 isn't read",
              r["level"] == "A1" and r["stop"] == "A2" and r["unit"] == a2[3] and list(r["levels"]) == ["A1", "A2"]
              and r["levels"]["A2"] == {"right": 8, "n": 12}, str(r))
        r = de3.placement_result(st, {"A1": right(a1, (a1[1],)), "A2": right(a2, (a2[2], a2[5], a2[9]))})
        check("9 of 12 passes a level (75%): A2 reached, B1 not taken, start at B1's first unit", r["level"] == "A2" and r["stop"] == "B1"
              and de3.meta[r["unit"]]["level"] == "B1" and de3.meta[r["unit"]]["n"] == 1, str(r))
        r = de3.placement_result(st, {"A1": right(a1, a1[4:8])})
        check("A1 not passed: no level reached, start at A1's first unit with a miss", r["level"] is None and r["unit"] == a1[4], str(r))
        every = {L: right([x for x in de3.order if de3.meta[x]["level"] == L]) for L in deutsch.LEVELS}
        check("every level passed with nothing missed: C1 reached, start at its last unit", de3.placement_result(st, every)["unit"] == c1[-1])
        every["C1"] = right(c1, (c1[4],))
        check("…with a miss in C1: that unit", de3.placement_result(st, every)["unit"] == c1[4])
        snap = {k: json.dumps(st.get(k), sort_keys=True) for k in ("units", "current", "levels", "evidence")}
        code, res = de3.post("placement", {"answers": {"A1": right(a1), "A2": right(a2, (a2[3], a2[5], a2[6], a2[8]))}, "secs": 300})
        st = de3.state()
        check("the result is kept and proposed, nothing else changes: no Check, no unit, the current unit as it was, no card",
              code == 200 and res["unit"] == a2[3] and st["placement"]["unit"] == a2[3] and st["placement"]["level"] == "A1"
              and all(json.dumps(st.get(k), sort_keys=True) == v for k, v in snap.items()) and de3.current_unit(st) == a1[0]
              and not de3.cards() and "placed" not in st, str(res))
        rows = [json.loads(x) for x in (p3 / "log.jsonl").read_text().splitlines()]
        line = rows[-1]
        ag = de3.agentic
        said = ag._describe({"lead": dict(line, cls="done"), "rows": [dict(line, cls="done")], "took": []})[0]
        check("…logged as Find my level, a submission the teacher hears of, with the levels and the unit proposed",
              line["type"] == "placement" and line.get("proposed") == a2[3] and "A1 12/12 · A2 8/12" in line["detail"]
              and ag.activity_class(line) == "done" and "Find my level" in said and f"({a2[3]})" in said and "asks them" in said, said)
        check("…and Today stops offering it", de3.overview(st)["place_offer"] is False)
        code, got = de3.get("placement", {})
        check("…its start page asks the last result's question again until it's answered (a result page left before the yes)",
              code == 200 and got["last"]["unit"] == a2[3] and got["last"]["open"] is True, str(got.get("last")))
        check("yes to another unit than the one proposed: refused", de3.post("placement/accept", {"unit": a2[5]})[0] == 409)
        code, res = de3.post("placement/accept", {"unit": a2[3]})
        st = de3.state()
        check("yes: the current unit is the one proposed, its level the learner's; placed is recorded",
              code == 200 and de3.current_unit(st) == a2[3] and de3.learner_level(st)[0] == "A2"
              and st["placed"]["unit"] == a2[3] and st["placed"]["level"] == "A2" and st["placed"]["reached"] == "A1" and st["placed"]["ts"] > 0, str(st.get("placed")))
        check("…and the start page no longer asks it", de3.get("placement", {})[1]["last"]["open"] is False)
        check("…the units before stay as they were: not passed, not clear, no word known", not any(de3._mastered(st, x) or de3._clear(st, x) for x in de3.order)
              and not de3.cards())
        rows = [json.loads(x) for x in (p3 / "log.jsonl").read_text().splitlines()]
        check("…its line is the course's, not work the teacher is told of again", rows[-1].get("placed") is True and ag.activity_class(rows[-1]) == "none")
        # (the placed unit's Check passed: the course goes on after it, not back to A1, Unit 1, and its level, Today and
        # the course map with it)
        code, res = de3.post(f"unit/{a2[3]}/check", {"score": 0.9, "missed_topics": []})
        st = de3.state()
        check("the placed unit's Check passed: next is the unit after it, and the current unit, level, Today and course map follow",
              code == 200 and res["next"] == a2[4] and de3.current_unit(st) == a2[4] and st.get("current") == a2[4]
              and de3.learner_level(st)[0] == "A2" and de3.overview(st)["current"]["id"] == a2[4] and de3.get("syllabus", {})[1]["current"] == a2[4], str(res.get("next")))
        de3._unit_prog(st, a2[4])["tested_out"] = {"ts": time.time()}
        check("…a Test out of the current unit goes on after it too", de3.current_unit(st) == a2[5])
        st.pop("current", None)
        check("…with nothing picked, from Find my level's unit on, the open one after it", de3.current_unit(st) == a2[5])
        for x in de3.order[de3.order.index(a2[3]):]:
            de3._unit_prog(st, x)["tested_out"] = {"ts": time.time()}
        check("…back to the start only when nothing after it is open", de3.current_unit(st) == a1[0])
        st = de3.state()
        check("a proposed unit whose Check is passed gives way to the next", de3.placement_result(st, {"A1": right(a1), "A2": right(a2, (a2[3], a2[4], a2[5], a2[6]))})["unit"] == a2[4])
        # (no placement, the unit picked by the teacher's set_current_unit: its Check passed goes on after it too, not
        # back to the first open unit)
        b1 = [x for x in de3.order if de3.meta[x]["level"] == "B1"]
        st.pop("placed", None)
        st["current"] = b1[2]
        de3.save(st)
        code, res = de3.post(f"unit/{b1[2]}/check", {"score": 0.9, "missed_topics": []})
        check("…a unit picked without Find my level, its Check passed: next is the unit after it", code == 200 and res["next"] == b1[3]
              and de3.state().get("current") == b1[3], str(res.get("next")))
    # (the page: a test whose key comes at its end, exam mode while a level runs, the move only on yes; where it's offered)
    js = lambda f: (ROOT / "static" / "js" / f).read_text(encoding="utf-8")
    pj, cj = js("placement.js"), js("common.js")
    check("the page: the units' exercises marked as a test, one typed and not checked marked at Done, exam mode while a level runs, the move only from a yes button",
          "blind: true" in pj and "examMode: !!live" in pj and pj.count('de("placement/accept"') == 1 and "#pl-yes" in pj
          and "ex.check()" in pj and "#pl-last-yes" in pj and "d.last?.open" in pj and "if (blind) {" in cj and 'result.innerHTML = `<span class="muted">Answered</span>`' in cj and "if (!blind) $$(\".gap-in\"" in cj)
    check("…blind is its own mode: a unit's Check (test) still marks each answer right or wrong, and the teacher's context has no blind item's key or result",
          "blind: true" not in js("unit.js") and "test: true, onResult" in js("unit.js") and "const me = { host, ex, topic, test: test || blind, blind };" in cj
          and "if (!blind) out.result" in cj)
    check("…and, as the Check, no Hint button (its text not in the page either) and no English line under a gap",
          "const hint = ex.hint && !test && !blind;" in cj and "${hint ? `<button class=\"hint-btn\"" in cj
          and "${hint ? `<div class=\"ex-hint" in cj and 'ex.type === "gap" && !test && !blind ? `<div class="ex-en' in cj)
    check("…its route, a link on the course map, and Today's offer", "#/de/placement" in js("path.js") and "s.place_offer" in js("today.js")
          and 'import("/language/js/placement.js")' in (ROOT.parent / "static" / "js" / "main.js").read_text(encoding="utf-8"))


def run_tries(prog):
    """A Check and a mixed review record every answer, right ones too, each under its own rule (the item's point), so a
    rule's "lately" can mend there; a page from before (missed topics only) counts as it did."""
    de = deutsch.DeutschAPI(ROOT / "content", Hub(), prog=prog, stt=NoSTT(), profile={"id": "t3", "name": "T3"})
    st = de.state()
    de.save(st)
    uid = "a1-03"
    g0 = de.unit(uid)["grammar"][0]
    T = g0["title"]
    items = [{"i": 0, "ok": True, "topic": T, "point": g0["id"]}, {"i": 1, "ok": False, "topic": T, "point": g0["id"]},
             {"i": 2, "ok": False, "topic": T, "point": g0["id"]}, {"i": 3, "ok": False, "topic": "Wortschatz"}]
    de.post(f"unit/{uid}/check", {"score": 0.25, "missed_topics": [T, "Wortschatz"], "items": items})
    m = de.state()["mistakes"]
    check("a Check: each wrong answer counted, under its rule", m[T]["n"] == 2 and m[T].get("pts") == {g0["id"]: 2} and m["Wortschatz"]["n"] == 1
          and "pts" not in m["Wortschatz"], json.dumps(m)[:300])
    check("…and its right answer too (after the slips beside it), under its rule", sorted(t[1] for t in m[T]["tries"]) == [0, 0, 1]
          and all(t[2:] == [g0["id"]] for t in m[T]["tries"]), str(m[T]["tries"]))
    lately = lambda: next(r["lately"] for r in de.top_mistakes(de.state(), n=50) if r["point"] == g0["id"])
    before = lately()
    de.post(f"unit/{uid}/check", {"score": 1.0, "missed_topics": [], "items": [{"i": i, "ok": True, "topic": T, "point": g0["id"]} for i in range(4)]})
    after = lately()
    check("…so a later Check all right mends the rule's lately", before == {"wrong": 2, "of": 3} and after == {"wrong": 2, "of": 7} and de.state()["mistakes"][T]["n"] == 2,
          f"{before} {after}")
    # a mixed review: its items' points are "<unit>/<id>", checked against the units it covers
    mp = next(u for u in de.mix_points() if de.order.index(u) >= de.order.index(uid))
    it = next(x for x in de.mix(de.state(), mp)["items"])
    gid = it["point"].split("/")[1]
    st = de.state()
    st["mistakes"] = {}
    de.save(st)
    de.post(f"mix/{mp}", {"score": 0.5, "missed_topics": [it["topic"]], "items": [
        {"i": 0, "ok": False, "topic": it["topic"], "point": it["point"]}, {"i": 1, "ok": True, "topic": it["topic"], "point": it["point"]},
        {"i": 2, "ok": False, "topic": it["topic"], "point": "zz-99/nope"}]})
    m = de.state()["mistakes"][it["topic"]]
    check("a mixed review: each answer counted, right ones too, under its rule (a point it doesn't cover: none)", m["n"] == 2 and m.get("pts") == {gid: 1}
          and sorted(t[1] for t in m["tries"]) == [0, 0, 1], json.dumps(m)[:300])
    st = de.state()
    st["mistakes"] = {}
    de.save(st)
    de.post(f"mix/{mp}", {"score": 0.5, "missed_topics": ["Dativ"]})
    de.post(f"unit/{uid}/check", {"score": 0.5, "missed_topics": ["Dativ"]})
    check("a page from before (missed topics only): a wrong answer per topic, as it was", de.state()["mistakes"]["Dativ"]["n"] == 2)
    de.shutdown(stt=False)


if __name__ == "__main__":
    sys.exit(main())
