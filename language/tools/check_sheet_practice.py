"""Check a cheat-sheet block's practice (language/app/sheet_practice.py) against a throwaway progress folder, with Claude
stubbed: the first visit writes 15 questions and "Generate more" 10, none repeating what the bank has or had; the bank
never passes 100 (a request near the cap is trimmed to the room left, one at the cap is refused); every answer is kept in
its question's history (a judged answer replaces its result instead of adding one); Reset starts a new run and keeps the
questions and their history; deleting questions deletes their history and their answers in the run; a wrong answer
becomes one pending mistake card (labelled "sheet <level> <block>", the same mistake twice is one card) that a "that's
right too" from Claude takes back (even once the card editor has it, until it's been reviewed), with the slip it counted; each profile keeps its own
file; the routes answer as the page uses them. And the job's failures: a Claude call that fails or answers nonsense on an
empty bank is an error the page shows (the next try starts a new job); one that fails after a partial reply keeps what it
had; a reply a little short isn't asked again. Repeats are told by what an exercise tests, not by an instruction many
share; a copy of the block's own example with a word swapped is dropped. A question's counts go on past what its history
keeps, and each answer counts once for the grammar point. A topic sheet's block with no grammar point (phrases) is
practised from its own text (no point asked for or kept), in <sheet id>-<block>.json, a wrong answer a card and a
mistake on the block's title; a topic block with points practises them like a level's block. The Questions and History
lists never show an order question's key before it has been tried. What Claude writes (here, and a rule's More practice and
its page's 20) is read once more against its keys before it's kept: corrected, dropped, or marked unchecked when that fails.

Run: python3 language/tools/check_sheet_practice.py
"""

import json
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
os.environ.setdefault("DEUTSCH_MIND_WORKER", "0")  # (no Learner Mind worker on a throwaway folder: it calls Claude)

import claude_json  # noqa: E402
import deutsch  # noqa: E402
import sheet_practice as sp  # noqa: E402

failed = 0


def check(name, ok, detail=""):
    global failed
    print(f"{'ok  ' if ok else 'FAIL'}  {name}{f' ({detail})' if detail and not ok else ''}")
    failed += 0 if ok else 1


class Hub:
    def publish(self, *a, **k):
        pass


calls = []
counter = [0]
meanwhile = []  # what happens while "Claude" writes (a test's hook)
script = []  # replies for the next calls, in order: a function (n, refs) -> reply, or an exception to raise
gate = threading.Event()
gate.set()  # (cleared: "Claude" takes until it's set again)
verdicts = []  # replies for the next reads of what was written (DeutschAPI._checked_exercises): a function (shown) -> reply, or an exception
shown = []  # what each read was shown


def fake_ask(prompt, schema, system, **kw):
    """Claude, stubbed: as many gap exercises as asked for, numbered on from the last call, plus one repeat of an
    earlier one and one that doesn't validate (both must be dropped). Or what the script says. Reading them once more
    before they're saved: every one ok, or what `verdicts` says."""
    if schema is deutsch.VERIFY_SCHEMA:
        xs = json.loads(prompt[prompt.index("(JSON):\n") + 8:prompt.rindex("\n\nGive your verdict")])
        shown.append(xs)
        if verdicts:
            step = verdicts.pop(0)
            if isinstance(step, Exception):
                raise step
            return step(xs)
        return {"items": [{"i": x["i"], "verdict": "ok"} for x in xs]}
    calls.append({"prompt": prompt, "schema": schema, "system": system})
    gate.wait(10)
    n = int(re.search(r"Write (\d+) new exercises", prompt).group(1))
    # (a block with no grammar point: the schema has no point to give)
    refs = (schema["properties"]["exercises"]["items"]["properties"].get("point") or {}).get("enum") or [None]
    if script:
        step = script.pop(0)
        if isinstance(step, Exception):
            raise step
        return step(n, refs)
    out = []
    for _ in range(n):
        counter[0] += 1
        out.append({"type": "gap", "prompt": f"Satz {counter[0]}: Ich sehe ___ Löffel.", "answers": ["den"], "point": refs[0], "explain": "Akkusativ."})
    out.append({"type": "gap", "prompt": "Satz 1: Ich sehe ___ Löffel.", "answers": ["den"], "point": refs[0]})  # a repeat
    out.append({"type": "gap", "prompt": "No gap here", "answers": ["x"], "point": refs[0]})  # not valid
    while meanwhile:
        meanwhile.pop()()
    return {"exercises": out}


def wait(de, jid):
    for _ in range(200):
        if de.jobs[jid]["state"] != "running":
            return de.jobs[jid]
        time.sleep(0.02)
    return de.jobs[jid]


def main():
    claude_json.ask = fake_ask
    with tempfile.TemporaryDirectory() as tmp:
        de = deutsch.DeutschAPI(ROOT / "content", Hub(), None, prog=Path(tmp) / "me", stt=None)
        de.curating = True  # (no card editor: it would call Claude)
        p = de.sheet_practice
        sheet = next(sh for sh in de.sheets() if sh["level"] == "A1")
        b = next(b for b in sheet["blocks"] if p.points(b))
        L, bid = "a1", b["id"]

        code, d = de.get(f"sheets/{L}/{bid}/practice", {})
        check("an empty bank: no questions, run 1, cap 100", code == 200 and d["questions"] == [] and d["run"]["id"] == 1 and d["cap"] == sp.CAP == 100, str(d)[:200])
        check("the block's text and points come with it", b["title"] in d["text"] and d["points"] and d["points"][0]["ref"] in b["points"])
        check("an unknown block is not found", _raises(lambda: de.get(f"sheets/{L}/no-such-block/practice", {}), LookupError))

        # -- a failing first job: an error the page shows; the next try is a new job
        script.append(RuntimeError("Claude took too long to answer. Try again."))
        jid = de.post(f"sheets/{L}/{bid}/practice/generate", {})[1]["job"]
        wait(de, jid)
        d = p.payload(L, bid)
        check("a job that fails on an empty bank: its error is shown", d["error"] == "Claude took too long to answer. Try again." and d["job"] is None, str(d["error"]))
        script.extend([lambda n, refs: {"exercises": "not a list"}, lambda n, refs: ["not", "a", "dict"],
                       lambda n, refs: {"exercises": [None, 3, {"type": "gap", "prompt": "no gap", "answers": ["x"]}]}])
        jid2 = de.post(f"sheets/{L}/{bid}/practice/generate", {})[1]["job"]
        wait(de, jid2)
        check("…the next try is a new job", jid2 != jid)
        check("nonsense from Claude is an error, not a crash", de.jobs[jid2]["state"] == "error" and "usable" in de.jobs[jid2]["error"]
              and p.payload(L, bid)["questions"] == [], str(de.jobs[jid2]))

        # -- first visit: a job writes 15; requests while it writes (5 at once) are that job
        gate.clear()
        code, r = de.post(f"sheets/{L}/{bid}/practice/generate", {})
        jid = r["job"]
        got = []
        ts = [threading.Thread(target=lambda: got.append(de.post(f"sheets/{L}/{bid}/practice/generate", {})[1]["job"])) for _ in range(5)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        check("requests while it writes are the same job", de.jobs[jid]["state"] == "running" and got == [jid] * 5, str(got))
        check("…and the page says it's writing, with no error", p.payload(L, bid)["job"] == jid and p.payload(L, bid)["error"] is None)
        gate.set()
        j = wait(de, jid)
        check("the job finished", j["state"] == "done", str(j))
        code, d = de.get(f"sheets/{L}/{bid}/practice", {})
        check("first visit: 15 questions", len(d["questions"]) == sp.FIRST == 15, str(len(d["questions"])))
        check("no repeats, nothing invalid", len({q["ex"]["prompt"] for q in d["questions"]}) == 15 and all("___" in q["ex"]["prompt"] for q in d["questions"]))
        check("each question has its point, not in its exercise", all(q["point"] in b["points"] and "point" not in q["ex"] for q in d["questions"]))
        check("the prompt grounds Claude in the block and its points", b["title"] in calls[0]["prompt"] and "explanation of the grammar points" in calls[0]["prompt"] and "A1" in calls[0]["prompt"])
        check("the file is the profile's own", (Path(tmp) / "me" / "sheet-practice" / f"{L}-{bid}.json").exists())

        # -- generate more: 10, and Claude is told what exists
        jid = de.post(f"sheets/{L}/{bid}/practice/generate", {})[1]["job"]
        wait(de, jid)
        d = p.payload(L, bid)
        check("generate more: 10 more", len(d["questions"]) == 25, str(len(d["questions"])))
        check("Claude is told the questions there are, with their answers", "Satz 15: Ich sehe den Löffel." in calls[-1]["prompt"])
        check("…told the explanations are background, and to vary frames", "Background only" in calls[-1]["prompt"] and "vary the sentence frames" in calls[-1]["prompt"])
        check("…and to list every right version in a key", "every correct version" in calls[-1]["system"])
        check("the server drops a repeat of one the bank has", len({q["ex"]["prompt"] for q in d["questions"]}) == 25)

        # -- answering and history
        q0, q1 = d["questions"][0], d["questions"][1]
        run = d["run"]["id"]
        de.post(f"sheets/{L}/{bid}/practice/answer", {"q": q0["id"], "ok": True, "answer": "den", "run": run})
        de.post(f"sheets/{L}/{bid}/practice/answer", {"q": q1["id"], "ok": False, "answer": "der", "run": run})
        cards = de.cards()
        made = [c for c in cards.values() if c.get("src") == f"sheet A1 {bid}"]
        check("a wrong answer becomes one pending mistake card", len(made) == 1 and made[0]["kind"] == "mistake" and made[0]["state"] == "pending"
              and made[0]["front"] == q1["ex"]["prompt"].replace("___", "der") and made[0]["back"] == q1["ex"]["prompt"].replace("___", "den"), str(made))
        check("the card is filed under the block's grammar point", made and made[0].get("point") == q1["point"].split("/")[1])
        st = de.state()
        check("the wrong answer counts as a mistake on the point", any(m.get("pts", {}).get(q1["point"].split("/")[1]) for m in st["mistakes"].values()), str(st["mistakes"])[:300])
        de.post(f"sheets/{L}/{bid}/practice/answer", {"q": q1["id"], "ok": False, "answer": "der", "run": run})
        check("the same mistake again is still one card", len([c for c in de.cards().values() if c.get("src") == f"sheet A1 {bid}"]) == 1)
        d = p.payload(L, bid)
        h1 = next(q for q in d["questions"] if q["id"] == q1["id"])
        check("each answer is in the history, with when, what and right/wrong", len(h1["history"]) == 2 and all({"ts", "answer", "ok", "run"} <= set(x) for x in h1["history"])
              and h1["tries"] == 2 and h1["right"] == 0)
        check("the run has their answers", d["run"]["answers"][q0["id"]]["ok"] is True and d["run"]["answers"][q1["id"]]["ok"] is False)
        # a judged answer replaces the last result, and takes its card back
        q2 = d["questions"][2]
        de.post(f"sheets/{L}/{bid}/practice/answer", {"q": q2["id"], "ok": False, "answer": "dem", "run": run})
        n_cards = len(de.cards())
        de.post(f"sheets/{L}/{bid}/practice/answer", {"q": q2["id"], "ok": True, "answer": "dem", "judged": True, "run": run})
        d = p.payload(L, bid)
        h2 = next(q for q in d["questions"] if q["id"] == q2["id"])
        check("Claude's 'right too' replaces the result, not a new answer", len(h2["history"]) == 1 and h2["history"][0]["ok"] and h2["history"][0].get("judged"))
        check("…and takes back the card that answer made", len(de.cards()) == n_cards - 1)
        # what Claude is told the learner gets wrong here, when it writes more
        weak = sp.struggles(p.load(L, bid), {ref: g["title"] for ref, _, g in p.points(p.block(L, bid)[1])})
        check("Claude is told each point's record and the latest misses", "right (" in weak and "they wrote: " + sp.filled(q1["ex"], "der") in weak
              and "Aim about a third" in weak, weak)
        check("…once per question, and not the answer Claude judged right", weak.count("they wrote: " + sp.filled(q1["ex"], "der")) == 1
              and "they wrote: " + sp.filled(q2["ex"], "dem") not in weak, weak)
        check("…and nothing before any answer", sp.struggles({"questions": [{"ex": q1["ex"], "point": "x", "history": []}]}, {}) == "")
        check("an answer to a deleted question is refused", _raises(lambda: de.post(f"sheets/{L}/{bid}/practice/answer", {"q": "nope", "ok": True, "run": run}), LookupError))

        # -- reset: a new run, the history stays
        de.post(f"sheets/{L}/{bid}/practice/reset", {})
        d = p.payload(L, bid)
        check("reset: a new run with no answers", d["run"]["id"] == run + 1 and d["run"]["answers"] == {})
        check("reset: the questions and their history stay", len(d["questions"]) == 25 and len(next(q for q in d["questions"] if q["id"] == q1["id"])["history"]) == 2)
        # (q0 right, q1 wrong twice, q2 wrong then judged right: 3 questions, 2 right, as the practice bar counts)
        check("reset: the old run is listed with its score, in questions", any(r["id"] == run and r["ended"] and r["done"] == 3 and r["right"] == 2 for r in d["runs"]), str(d["runs"]))
        check("an answer from before the reset is refused", _raises(lambda: de.post(f"sheets/{L}/{bid}/practice/answer", {"q": q0["id"], "ok": True, "run": run}), LookupError))
        de.post(f"sheets/{L}/{bid}/practice/reset", {})
        check("reset with nothing answered doesn't start another run", p.payload(L, bid)["run"]["id"] == run + 1)
        de.post(f"sheets/{L}/{bid}/practice/answer", {"q": q0["id"], "ok": False, "answer": "die", "run": run + 1})

        # -- delete: with their history and their answers
        de.post(f"sheets/{L}/{bid}/practice/delete", {"ids": [q0["id"], q1["id"]]})
        d = p.payload(L, bid)
        check("delete: they're gone", len(d["questions"]) == 23 and not any(q["id"] in (q0["id"], q1["id"]) for q in d["questions"]))
        check("delete: their history goes with them", not any(x for q in d["questions"] for x in q["history"] if x["answer"] in ("der", "die")))
        check("delete: so do their answers in this run", q0["id"] not in d["run"]["answers"])
        check("delete: what they tested isn't written again", sp.ident(q0["ex"]) in p.load("A1", bid)["dropped"])

        # -- the cap: seeded to 97, a request is trimmed to the room left; at 100 it's refused
        data = p.load("A1", bid)
        while len(data["questions"]) < 97:
            k = len(data["questions"])
            data["questions"].append({"id": f"seed{k}", "ex": {"type": "gap", "prompt": f"Seed {k} ___.", "answers": ["x"]}, "point": b["points"][0], "added": 0, "history": []})
        p.save("A1", bid, data)
        jid = de.post(f"sheets/{L}/{bid}/practice/generate", {})[1]["job"]
        wait(de, jid)
        check("near the cap Claude is asked for the room left", "Write 3 new exercises" in calls[-1]["prompt"], calls[-1]["prompt"][-300:])
        check("…and the bank stops at 100", len(p.payload(L, bid)["questions"]) == 100)
        check("at the cap, generating is refused", _raises(lambda: de.post(f"sheets/{L}/{bid}/practice/generate", {}), ValueError))
        # a job that comes back with more than there's room for (the bank grew meanwhile) is trimmed when it's saved
        de.post(f"sheets/{L}/{bid}/practice/delete", {"ids": ["seed23", "seed24", "seed25", "seed26", "seed27"]})

        def grow():  # three more arrive (another window's job) while this one is with Claude
            data = p.load("A1", bid)
            data["questions"] += [{"id": f"late{k}", "ex": {"type": "gap", "prompt": f"Late {k} ___.", "answers": ["x"]}, "point": b["points"][0], "added": 0, "history": []} for k in range(3)]
            p.save("A1", bid, data)
        meanwhile.append(grow)
        out = p.write({"level": "A1", "block": bid, "n": 10})
        check("a reply saved against a fuller bank is trimmed to the room", "Write 5 new exercises" in calls[-1]["prompt"] and out["added"] == 2
              and len(p.payload(L, bid)["questions"]) == 100, str(out))

        # -- another block: the job's partial replies, what counts as a repeat, judged answers, choice cards
        b2 = next(x for x in sheet["blocks"] if x["id"] != bid and p.points(x))
        B2 = b2["id"]
        ref2 = p.points(b2)[0][0]
        gap = lambda k: {"type": "gap", "prompt": f"Anders {k}: Wir ___ heute.", "answers": ["kommen"], "point": ref2}
        n0 = len(calls)
        script.extend([lambda n, refs: {"exercises": [gap(k) for k in range(n - 5)]}, RuntimeError("Claude took too long to answer. Try again.")])
        out = p.write({"level": "A1", "block": B2, "n": 15})
        check("a later call failing keeps what the first wrote", out["added"] == 10 and len(p.load("A1", B2)["questions"]) == 10 and len(calls) - n0 == 2, str(out))
        n0 = len(calls)
        script.append(lambda n, refs: {"exercises": [gap(100 + k) for k in range(n - 2)]})
        out = p.write({"level": "A1", "block": B2, "n": 10})
        check("a reply two short isn't asked again", out["added"] == 8 and len(calls) - n0 == 1, str(out))
        # many exercises share an instruction: told apart by what they test (choice: with their options)
        which = lambda opts, k=0: {"type": "choice", "prompt": "Which sentence is correct?", "options": opts, "answer": k, "point": ref2}
        order = lambda ans: {"type": "order", "prompt": "Put the words in order.", "words": ans.rstrip(".").split(), "answers": [ans], "point": ref2}
        script.append(lambda n, refs: {"exercises": [which(["Wir nehmen kein Taxi.", "Wir nehmen nicht Taxi."]), which(["Er hat keine Zeit.", "Er hat nicht Zeit."]),
                                                     which(["Er hat keine Zeit.", "Er hat nicht Zeit."]), order("Wir fahren morgen nach Berlin."), order("Sie trinkt gern Tee.")]})
        out = p.write({"level": "A1", "block": B2, "n": 5})
        qs = p.load("A1", B2)["questions"]
        check("the same instruction with other content isn't a repeat; the same content is", out["added"] == 4
              and sum(q["ex"]["prompt"] == "Which sentence is correct?" for q in qs) == 2 and sum(q["ex"]["prompt"] == "Put the words in order." for q in qs) == 2, str(out))
        p.delete("A1", B2, [next(q["id"] for q in qs if q["ex"].get("options") == ["Er hat keine Zeit.", "Er hat nicht Zeit."])])
        check("a deleted one keeps what it tested, not its instruction", p.load("A1", B2)["dropped"][-1] == "Which sentence is correct? Er hat keine Zeit. / Er hat nicht Zeit.")
        script.append(lambda n, refs: {"exercises": [which(["Er hat keine Zeit.", "Er hat nicht Zeit."]), which(["Ich habe kein Auto.", "Ich habe nicht Auto."])]})
        out = p.write({"level": "A1", "block": B2, "n": 2})
        check("…so that one isn't written again, and others with the instruction still are", out["added"] == 1
              and any((q["ex"].get("options") or [""])[0] == "Ich habe kein Auto." for q in p.load("A1", B2)["questions"]), str(out))
        # an old file's dropped prompt (from before ident) still blocks its question
        data = p.load("A1", B2)
        data["dropped"].append("Alt: Wir ___ morgen.")
        p.save("A1", B2, data)
        script.append(lambda n, refs: {"exercises": [{"type": "gap", "prompt": "Alt: Wir ___ morgen.", "answers": ["gehen"], "point": ref2}]})
        check("a prompt an older file dropped is still a repeat", _raises(lambda: p.write({"level": "A1", "block": B2, "n": 1}), RuntimeError))
        # the questions there are are always shown to Claude, however many were deleted
        data = p.load("A1", B2)
        data["dropped"] += [f"Weg {k}" for k in range(300)]
        p.save("A1", B2, data)
        p.write({"level": "A1", "block": B2, "n": 1})
        check("with many deleted, Claude is still shown every question there is", all(sp.ident(q["ex"]) in calls[-1]["prompt"] for q in p.load("A1", B2)["questions"][:-1])
              and "Weg 299" in calls[-1]["prompt"] and "Weg 100" not in calls[-1]["prompt"])
        # a copy of the block's own example with a word swapped
        neg = next(x for x in sheet["blocks"] if x["id"] == "negation")
        check("the block's examples are found", "Das ist nicht dein Platz." in sp.examples(neg) and "Wir haben kein Auto." in sp.examples(neg), str(sp.examples(neg)))
        check("a sheet example with a word swapped is a copy", sp.copies({"type": "gap", "prompt": "Das ist ___ mein Computer.", "answers": ["nicht"]}, sp.examples(neg)))
        check("a sentence of its own isn't", not sp.copies({"type": "gap", "prompt": "Mein Bruder hat ___ Fahrrad.", "answers": ["kein"]}, sp.examples(neg)))
        ex_copy = {"type": "gap", "prompt": "Das ist ___ mein Computer.", "answers": ["nicht"], "point": "x"}
        script.append(lambda n, refs: {"exercises": [{**ex_copy, "point": refs[0]}, {"type": "gap", "prompt": "Mein Bruder hat ___ Fahrrad.", "answers": ["kein"], "point": refs[0]}]})
        out = p.write({"level": "A1", "block": "negation", "n": 2})
        check("copies are dropped from a reply, and Claude is shown the examples", out["added"] == 1 and "don't reuse their frames" in calls[-1]["prompt"]
              and "- Das ist nicht dein Platz." in calls[-1]["prompt"] and p.load("A1", "negation")["questions"][0]["ex"]["prompt"].startswith("Mein Bruder"), str(out))

        # judged answers count once; a wrong choice answer is a card that keeps its question
        def total(st):
            return sum(m["n"] for m in st["mistakes"].values())
        bank = p.load("A1", B2)
        run2 = bank["run"]["id"]
        gq = next(q for q in bank["questions"] if q["ex"]["type"] == "gap")
        n1 = total(de.state())
        de.post(f"sheets/{L}/{B2}/practice/answer", {"q": gq["id"], "ok": False, "answer": "gehen", "run": run2})
        n2 = total(de.state())
        de.post(f"sheets/{L}/{B2}/practice/answer", {"q": gq["id"], "ok": False, "answer": "gehen", "judged": True, "run": run2})
        check("a wrong answer counts once; Claude saying it's wrong too adds nothing", n2 == n1 + 1 and total(de.state()) == n2, f"{n1} {n2} {total(de.state())}")
        check("…and stays one answer", len(next(q for q in p.load("A1", B2)["questions"] if q["id"] == gq["id"])["history"]) == 1)
        # take-back once the card editor has the card (curated), but not once it's been reviewed
        gq2 = [q for q in bank["questions"] if q["ex"]["type"] == "gap"][1:3]
        for q, wrong in zip(gq2, ("laufen", "rennen")):
            de.post(f"sheets/{L}/{B2}/practice/answer", {"q": q["id"], "ok": False, "answer": wrong, "run": run2})
        cards = de.cards()
        ids = [next(q for q in p.load("A1", B2)["questions"] if q["id"] == x["id"])["history"][-1].get("card") for x in gq2]
        check("each wrong answer made its card", all(i in cards for i in ids), str(ids))
        cards[ids[0]].update(curated=True, state="active")
        cards[ids[1]].update(curated=True, state="active", reps=1)
        de.save_cards(cards)
        n3 = total(de.state())
        for q, wrong in zip(gq2, ("laufen", "rennen")):
            de.post(f"sheets/{L}/{B2}/practice/answer", {"q": q["id"], "ok": True, "answer": wrong, "judged": True, "run": run2})
        check("'right too' takes back the slip each wrong answer counted (the key was too narrow, not the learner wrong)", total(de.state()) == n3 - 2
              and not any(x.get("counted") for q in p.load("A1", B2)["questions"] if q["id"] in {y["id"] for y in gq2} for x in q["history"]), f"{n3} {total(de.state())}")
        check("'right too' takes back a card the editor already curated", ids[0] not in de.cards())
        check("…but not one they've reviewed", ids[1] in de.cards())
        # wrong choice answers whose prompt has no gap: a card each, with the question in it
        cq = [q for q in p.load("A1", B2)["questions"] if q["ex"]["type"] == "choice"]
        data = p.load("A1", B2)
        mk = lambda k, prompt, opts: {"id": f"ch{k}", "ex": {"type": "choice", "prompt": prompt, "options": opts, "answer": 1}, "point": ref2, "added": 0, "history": []}
        data["questions"] += [mk(1, "Welcher Artikel passt? (Mann)", ["der", "den"]), mk(2, "Ich sehe ___ Mann.", ["der", "den"]), mk(3, "Noch einmal: welcher?", ["der", "dem"])]
        p.save("A1", B2, data)
        for k in (1, 2, 3):
            de.post(f"sheets/{L}/{B2}/practice/answer", {"q": f"ch{k}", "ok": False, "answer": "der", "run": run2})
        made = {k: next(q for q in p.load("A1", B2)["questions"] if q["id"] == f"ch{k}")["history"][-1].get("card") for k in (1, 2, 3)}
        cards = de.cards()
        check("a wrong choice is a card of its own each time, with its question", all(made.values()) and len(set(made.values())) == 3 and "m:der" not in cards, str(made))
        check("…its front and back keep the question", cards[made[1]]["front"] == "Welcher Artikel passt? (Mann) (der / den) → der" and cards[made[1]]["back"].endswith("→ den")
              and cards[made[2]]["front"] == "Ich sehe der Mann." and cards[made[2]]["back"] == "Ich sehe den Mann.", str(cards[made[1]]))

        # -- past the history's cap: the counts go on, and each answer is counted once for the grammar point
        data = p.load("A1", B2)
        hq = data["questions"][0]
        hq.update(history=[{"ts": 0, "answer": "x", "ok": True, "run": 0}] * sp.HISTORY_MAX)
        hq.pop("tries", None), hq.pop("right", None)
        p.save("A1", B2, data)
        keys = []
        real = de._mistake
        de._mistake = lambda st, topic, **kw: (keys.append(kw.get("key")), real(st, topic, **kw))
        for ok in (True, True, False):
            de.post(f"sheets/{L}/{B2}/practice/answer", {"q": hq["id"], "ok": ok, "answer": "y", "run": run2})
        de._mistake = real
        got = next(q for q in p.payload(L, B2)["questions"] if q["id"] == hq["id"])
        check("past the history's cap the counts go on", got["tries"] == sp.HISTORY_MAX + 3 and got["right"] == sp.HISTORY_MAX + 2
              and len(got["history"]) == sp.HISTORY_MAX, f"{got['tries']} {got['right']} {len(got['history'])}")
        check("…and each answer has its own key for the grammar point", len(keys) == 3 and len(set(keys)) == 3, str(keys))

        # -- a topic sheet's block with no grammar point (a block of phrases): the prompt rests on the block's own text,
        # its file is <sheet id>-<block>.json, and a wrong answer is a card and a mistake with no point
        topic = next(sh for sh in de.topic_sheets() if any(x["type"] == "phrases" and not x.get("points") for x in sh["blocks"]))
        T, tb = topic["id"], next(x for x in topic["blocks"] if x["type"] == "phrases" and not x.get("points"))
        TB = tb["id"]
        code, d = de.get(f"sheets/{T}/{TB}/practice", {})
        check("a topic block with no points opens: no points, its sheet named", code == 200 and d["points"] == [] and d["kind"] == "topic"
              and d["sheet_id"] == T and d["level"] == topic["level"] and d["sheet"] == topic["title"], str(d)[:300])
        jid = de.post(f"sheets/{T}/{TB}/practice/generate", {})[1]["job"]
        j = wait(de, jid)
        call = calls[-1]
        d = p.payload(T, TB)
        check("…its questions are written (Claude stubbed)", j["state"] == "done" and len(d["questions"]) == sp.FIRST, str(j)[:300])
        check("…with no point to give: none asked for, none kept", "point" not in call["schema"]["properties"]["exercises"]["items"]["properties"]
              and "Set point to" not in call["prompt"] and "Give each exercise the point" not in call["system"]
              and all(q["point"] is None for q in d["questions"]), call["prompt"][-300:])
        check("…the prompt rests on the block's text, not a grammar explanation", "Background only" not in call["prompt"]
              and sp.block_text(tb) in call["prompt"] and f"Topic cheat sheet \"{topic['title']}\"" in call["prompt"]
              and "set expressions to learn as they are" in call["prompt"] and "don't reuse their frames" not in call["prompt"], call["prompt"][:600])
        check("…kept in <sheet id>-<block>.json", (Path(tmp) / "me" / "sheet-practice" / f"{T}-{TB}.json").exists()
              and p.load(T, TB).get("sheet") == T and "level" not in p.load(T, TB))
        tq = d["questions"][0]
        st0 = de.state()
        n0 = sum(m["n"] for m in st0["mistakes"].values())
        de.post(f"sheets/{T}/{TB}/practice/answer", {"q": tq["id"], "ok": False, "answer": "der", "run": d["run"]["id"]})
        cards = [c for c in de.cards().values() if c.get("src") == f"sheet {T} {TB}"]
        check("…a wrong answer is a mistake card, labelled with the sheet's id", len(cards) == 1 and "point" not in cards[0]
              and cards[0]["front"] == tq["ex"]["prompt"].replace("___", "der"), str(cards)[:300])
        st = de.state()
        m = st["mistakes"].get(sp._plain(tb["title"])) or {}
        check("…and a mistake on the block's title, with no point", sum(x["n"] for x in st["mistakes"].values()) == n0 + 1 and m.get("n") == 1
              and not m.get("pts"), str(st["mistakes"])[:300])
        check("…counted in its record for Claude, as the block", "the block: 0 of 1 right" in sp.struggles(p.load(T, TB), {}))
        de.post(f"sheets/{T}/{TB}/practice/reset", {})
        check("…reset and delete work on it", p.payload(T, TB)["run"]["id"] == 2
              and de.post(f"sheets/{T}/{TB}/practice/delete", {"ids": [tq["id"]]})[1]["deleted"] == 1)
        check("route names cover topic sheets", de._route_name(f"#/de/grammar/sheets/{T}") == f"Cheat sheet: {topic['title']}"
              and de._route_name(f"#/de/grammar/sheets/{T}/{TB}/practice") == f"Practice: {tb['title']}"
              and de._route_name("#/de/grammar/sheets/no-such-sheet") is None and de._route_name(f"#/de/grammar/sheets/{L}") == "Cheat sheet A1")
        check("an unknown topic sheet is not found", _raises(lambda: de.get(f"sheets/no-such-sheet/{TB}/practice", {}), LookupError)
              and de.get("sheets/no-such-sheet", {})[0] == 404)
        # a topic block linked to grammar points practises them like a level's block, under its sheet's id
        tp = next((sh, x) for sh in de.topic_sheets() for x in sh["blocks"] if p.points(x))
        P, PB = tp[0]["id"], tp[1]["id"]
        out = p.write({"sheet": P, "block": PB, "n": 3})
        q = p.load(P, PB)["questions"][0]
        check("a topic block with points: its questions have its points", out["added"] == 3 and q["point"] in tp[1]["points"]
              and "Background only" in calls[-1]["prompt"], str(out))
        de.post(f"sheets/{P}/{PB}/practice/answer", {"q": q["id"], "ok": False, "answer": "der", "run": 1})
        st = de.state()
        gid = q["point"].split("/")[1]
        check("…and a wrong answer counts for the point", any(m.get("pts", {}).get(gid) for m in st["mistakes"].values()))
        # a question saved before its block had a point (point None) still counts: as a mistake on the block's title
        data = p.load(P, PB)
        data["questions"][1]["point"] = None
        p.save(P, PB, data)
        title = sp._plain(tp[1]["title"])
        n1 = (st["mistakes"].get(title) or {}).get("n", 0)
        de.post(f"sheets/{P}/{PB}/practice/answer", {"q": data["questions"][1]["id"], "ok": False, "answer": "der", "run": data["run"]["id"]})
        check("…and one saved before the block had a point is a mistake on the block's title",
              (de.state()["mistakes"].get(title) or {}).get("n", 0) == n1 + 1, str(de.state()["mistakes"].get(title))[:200])
        check("a job from before topic sheets (its 'level') still finds its sheet", p.write({"level": "A1", "block": B2, "n": 1})["added"] == 1)

        # -- what Claude wrote is read once more against its key before it's kept (DeutschAPI._checked_exercises)
        b3 = next(x for x in sheet["blocks"] if x["id"] not in (bid, B2, "negation") and p.points(x))
        B3, ref3 = b3["id"], p.points(b3)[0][0]
        pick = lambda opts, k: {"type": "choice", "prompt": f"Welcher Satz? {opts[0]}", "options": opts, "answer": k, "explain": "alt", "point": ref3}
        script.append(lambda n, refs: {"exercises": [
            {"type": "gap", "prompt": "Prüf 1: Ich ___ hier.", "answers": ["bin"], "point": ref3},
            {"type": "gap", "prompt": "Prüf 2: Du ___ hier.", "answers": ["ist"], "point": ref3},
            pick(["Er kommt.", "Er kommen."], 1), pick(["Sie geht.", "Sie gehst."], 0),
            {"type": "gap", "prompt": "Prüf 3: Wir ___ hier.", "answers": ["sind"], "point": ref3},
            {"type": "order", "words": ["Ich", "gehe", "nach", "Hause"], "answers": ["Ich gehe ins Kino."], "point": ref3}]})
        verdicts.append(lambda xs: {"items": [{"i": 0, "verdict": "ok"}, {"i": 1, "verdict": "fix", "answers": ["bist"]},
                                              {"i": 2, "verdict": "fix", "answer": 0, "explain": "Er kommt: 3rd person -t."},
                                              {"i": 3, "verdict": "drop", "why": "two right"}, {"i": 4, "verdict": "fix", "answers": []}]})
        out = p.write({"level": "A1", "block": B3, "n": 6})
        qs = {q["ex"]["prompt"]: q["ex"] for q in p.load("A1", B3)["questions"]}
        check("written exercises are read against their keys: one kept, a gap's key and a choice's answer (with its explanation) corrected",
              out["added"] == 3 and qs["Prüf 1: Ich ___ hier."]["answers"] == ["bin"] and qs["Prüf 2: Du ___ hier."]["answers"] == ["bist"]
              and qs["Welcher Satz? Er kommt."]["answer"] == 0 and qs["Welcher Satz? Er kommt."]["explain"] == "Er kommt: 3rd person -t."
              and not any(q.get("unchecked") for q in qs.values()), str(out))
        check("…a choice with two right options dropped, a correction that isn't well formed too, and an order item whose answer "
              "doesn't use its words never shown", "Welcher Satz? Sie geht." not in qs and "Prüf 3: Wir ___ hier." not in qs
              and len(shown[-1]) == 5 and not any(x["type"] == "order" for x in shown[-1]), str(shown[-1])[:300])
        script.append(lambda n, refs: {"exercises": [{"type": "gap", "prompt": "Prüf 4: Ihr ___ hier.", "answers": ["seid"], "point": ref3}]})
        verdicts.append(RuntimeError("Claude took too long to answer. Try again."))
        out = p.write({"level": "A1", "block": B3, "n": 1})
        q4 = next(q for q in p.load("A1", B3)["questions"] if q["ex"]["prompt"].startswith("Prüf 4"))
        check("…a read that fails keeps them, each marked unchecked (the page says so)", out["added"] == 1 and q4["ex"].get("unchecked") is True, str(q4))
        verdicts.append(lambda xs: {"items": []})
        uid0 = de.order[0]
        g0 = de.unit(uid0)["grammar"][0]
        script.append(lambda n, refs: {"exercises": [{"type": "gap", "prompt": "Mehr 1: Ich ___ Anna.", "answers": ["heiße"]}]})
        r = de._do_practice({"unit": uid0, "grammar": g0["id"]})
        check("a rule's More practice is read the same way (one it said nothing of: unchecked)", r["added"] == 1 and r["exercises"][-1].get("unchecked") is True, str(r)[:300])
        verdicts.append(lambda xs: {"items": [{"i": x["i"], "verdict": "drop" if x["i"] == 0 else "ok"} for x in xs]})
        r = de._do_fresh({"unit": uid0, "grammar": g0["id"]})
        check("…and its page's 20 (a dropped one left out)", len(shown[-1]) == deutsch.FRESH_SET and len(r["exercises"]) == deutsch.FRESH_SET - 1
              and not any(e.get("unchecked") for e in r["exercises"]), str(len(r["exercises"])))
        verdicts.append(lambda xs: {"items": [{"i": 0, "verdict": "fix", "answer": 1}, {"i": 1, "verdict": "fix", "answers": ["bin", "war"]},
                                              {"i": 2, "verdict": "fix", "answers": ["bist"]}, {"i": 3, "verdict": "fix", "answer": True}]})
        got = de._checked_exercises([pick(["Er kommen.", "Er kommt."], 0), {"type": "gap", "prompt": "Ich ___ hier.", "answers": ["bin"], "explain": "sein: ich bin"},
                                     {"type": "gap", "prompt": "Du ___ hier.", "answers": ["ist"], "explain": "sein: du ist"}, pick(["Ja.", "Nein."], 0)], "A1")
        check("…a corrected key's old note goes with it (a choice's answer, a gap's first answer), one only added to keeps it; a malformed index is dropped",
              len(got) == 3 and got[0]["answer"] == 1 and "explain" not in got[0] and got[1]["explain"] == "sein: ich bin" and "explain" not in got[2], str(got))
        cj = (ROOT / "static" / "js" / "common.js").read_text(encoding="utf-8")
        check("a choice can be disputed like any other (common.js: the button under any wrong answer, the key's option and the options sent)",
              "${!ok && !judged ? `<button" in cj and "answers: choice ? [right] : ex.answers" in cj and 'ex.unchecked ? "key not double-checked"' in cj)

        # -- each profile its own
        other = deutsch.DeutschAPI(ROOT / "content", Hub(), None, prog=Path(tmp) / "other", stt=None)
        check("another profile has its own (empty) bank", other.sheet_practice.payload(L, bid)["questions"] == [])
        check("route names for the tutor's links", de._route_name(f"#/de/grammar/sheets/{L}/{bid}/practice") == f"Practice: {b['title']}"
              and de._route_name(f"#/de/grammar/sheets/{L}/nope/practice") is None)
        raw = json.loads((Path(tmp) / "me" / "sheet-practice" / f"{L}-{bid}.json").read_text())
        check("the file keeps questions, run, runs, dropped", {"questions", "run", "runs", "dropped"} <= set(raw))
    check_asked()
    print(f"\n{failed} problem{'s' if failed != 1 else ''}")
    return 1 if failed else 0


def check_asked():
    """The Questions and History lists say what a question asks (sheet-practice.js asked, run in node): an order question,
    which has no prompt, its words, not its key, until it has been tried."""
    import shutil
    import subprocess
    if not shutil.which("node"):
        return print("skip  sheet-practice.js's asked needs node")
    js = (ROOT / "static" / "js" / "sheet-practice.js").read_text(encoding="utf-8")
    line = next((x for x in js.splitlines() if x.startswith("const asked = ")), "")
    code = js[js.index(line):js.index(";\n", js.index(line)) + 2] if line else ""
    order = {"type": "order", "words": ["Kino", "gehe", "ins", "Ich", "."], "answers": ["Ich gehe ins Kino."]}
    test = code + "\nconsole.log(JSON.stringify([asked(%s), asked(%s), asked(%s)]));" % (
        json.dumps({"ex": order, "tries": 0}), json.dumps({"ex": order, "tries": 1}), json.dumps({"ex": {"type": "gap", "prompt": "Ich ___ müde.", "answers": ["bin"]}, "tries": 0}))
    try:
        got = json.loads(subprocess.run(["node", "-e", test], capture_output=True, text=True, timeout=30).stdout)
    except Exception as e:
        got = repr(e)
    check("an order question not tried yet is listed by its words, never its key; once tried, the sentence; a gap by its prompt",
          got == [". / gehe / Ich / ins / Kino", "Ich gehe ins Kino.", "Ich ___ müde."], str(got))


def _raises(fn, kind):
    try:
        fn()
    except kind:
        return True
    return False


if __name__ == "__main__":
    sys.exit(main())
