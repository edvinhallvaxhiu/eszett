"""Check the Learner Mind (language/app/mind.py) against a throwaway progress folder: the store and its locking,
migration from playground/memory.json, the guardrails, confidence, the learner's actions, the routes, the OKF
bundle it renders (checked against OKF SPEC.md v0.2), the Claude Code export, import, and the background maintainer (queue, backoff, lease, ingest of every kind of finished activity,
replays, lint, decay, the startup backlog scan, the Playground's new() order, and the review cards' daily tidy-up that runs
on its queue: when it runs, each step, its limits, stopping and going on, its log and Undo) with Claude stubbed out; and that it needs
nobody (no question can ever exist, jobs never end up failed) and holds nothing but what helps teach German.

  python3 language/tools/check_mind.py                       # a fresh temporary folder
  python3 language/tools/check_mind.py --copy <progress dir>  # also migrate a copy of a real folder (a dry run)

Nothing outside the temporary folder is written (a folder given with --copy is only read). Prints each failed check
and exits 1 if there were any.
"""

import datetime as dt
import hashlib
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

FAILED = []


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        FAILED.append(what)


class Hub:
    def __init__(self):
        self.events = []

    def publish(self, event, data):
        self.events.append((event, data))


class NoSTT:
    def status(self):
        return {"state": "off"}

    def start(self):
        pass

    def shutdown(self):
        pass


def api(prog, name="Tester"):
    from deutsch import DeutschAPI
    return DeutschAPI(ROOT, Hub(), prog=prog, stt=NoSTT(), profile={"id": "t", "name": name})


def block(m, text, type="works"):
    """On the blocked list without being an item first (what "forget and never relearn" leaves behind)."""
    m._mutate(lambda d: m._block(d, {"text": text, "type": type}), "human:t", "t")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _hammer(prog, who, n):
    """One of two processes writing the same store at once."""
    de = api(prog)
    for i in range(n):
        de.mind.add("works", f"process {who} method number {i} about {who}{i}xyz")


def frontmatter(text):
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        return None
    try:
        import yaml  # the app doesn't need it; the check parses with it when it's there
        return yaml.safe_load(m.group(1))
    except ImportError:  # (the app writes JSON scalars and one-level flow mappings: enough to read those back)
        return {k: _scalar(v) for k, v in re.findall(r"^(\w+):(.*)$", m.group(1), re.M)}


def _scalar(v):
    """A front-matter value without PyYAML: a JSON scalar, a {k: v, …} flow mapping of them, or else the bare text."""
    v = v.strip()
    if v.startswith("{") and v.endswith("}"):
        return {k: _scalar(x) for k, x in re.findall(r'(\w+):\s*("(?:[^"\\]|\\.)*"|[^,}]*)', v[1:-1])}
    try:
        return json.loads(v)
    except ValueError:
        return v.strip("'\"")


ISO = re.compile(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(:\d\d(\.\d+)?)?(Z|[+-]\d\d:\d\d)$")
ACTOR = re.compile(r"(human|process):\S+$|[\w.-]+/[\w.@-]+$")


def okf_problems(root):
    """Problems with an OKF v0.2 bundle (SPEC.md §3-§12): front matter on every concept with a non-empty type; reserved
    index.md / log.md shaped as §8 / §9 (only the root index carries front matter, okf_version "0.2"); the trust,
    provenance and lifecycle families as specified (actors, offset timestamps, sources[].resource, footnotes keyed to
    sources ids, status values, stale_after an instant); bundle-absolute links that resolve; no wikilinks."""
    try:
        import yaml  # noqa: F401  (the strict check needs a real YAML parser; the app itself never does)
    except ImportError:
        print("skip  OKF conformance needs PyYAML")
        return []
    root, bad = Path(root), []
    files = {str(p.relative_to(root)) for p in root.rglob("*.md")}
    if "index.md" not in files:
        bad.append("no root index.md")
    for rel in sorted(files):
        text = (root / rel).read_text(encoding="utf-8")
        name = rel.rsplit("/", 1)[-1]
        if "[[" in text:
            bad.append(f"{rel}: wikilink")
        for target in re.findall(r"\]\((/[^)#\s]*)\)", text):
            t = target.lstrip("/")
            if not (t in files or (t.endswith("/") and t + "index.md" in files)):
                bad.append(f"{rel}: broken link {target}")
        if name == "index.md":
            fm = frontmatter(text)
            if rel == "index.md":
                if not fm or str(fm.get("okf_version")) != "0.2" or set(fm) != {"okf_version"}:
                    bad.append("index.md: root front matter must be just okf_version: \"0.2\"")
            elif text.startswith("---"):
                bad.append(f"{rel}: front matter in a non-root index")
            body = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S)
            for line in body.splitlines():
                if line.strip() and not (re.match(r"# \S", line) or re.match(r"\* \[[^\]]+\]\([^)]+\)( - .*)?$", line)):
                    bad.append(f"{rel}: not a heading or a '* [Title](url) - description' entry: {line[:60]}")
            continue
        if name == "log.md":
            heads = [line for line in text.splitlines() if line.startswith("## ")]
            if any(not re.fullmatch(r"## \d{4}-\d\d-\d\d", h) for h in heads):
                bad.append(f"{rel}: a date heading isn't YYYY-MM-DD")
            days = [h[3:] for h in heads]
            if days != sorted(days, reverse=True):
                bad.append(f"{rel}: not newest first")
            continue
        fm = frontmatter(text)
        if not isinstance(fm, dict) or not str(fm.get("type") or "").strip():
            bad.append(f"{rel}: no front matter with a type")
            continue
        g = fm.get("generated")
        if g is not None and not (isinstance(g, dict) and ACTOR.match(str(g.get("by") or ""))):
            bad.append(f"{rel}: generated.by isn't an actor")
        ver = fm.get("verified")
        ver = [ver] if isinstance(ver, dict) else ver or []
        if any(not (isinstance(v, dict) and ACTOR.match(str(v.get("by") or "")) and v.get("at")) for v in ver):
            bad.append(f"{rel}: a verified entry needs an actor and at")
        stamps = [(g or {}).get("at")] + [v.get("at") for v in ver if isinstance(v, dict)] + \
                 [e.get("last_modified") for e in fm.get("sources") or [] if isinstance(e, dict)]
        if "stale_after" in fm:
            stamps.append(fm["stale_after"] or "null")
        for t in stamps:
            if t is not None and not ISO.match(str(t)):
                bad.append(f"{rel}: {t} isn't an ISO datetime with an offset")
        if fm.get("status", "stable") not in ("draft", "stable", "deprecated"):
            bad.append(f"{rel}: status {fm.get('status')}")
        if not isinstance(fm.get("tags", []), list):
            bad.append(f"{rel}: tags isn't a list")
        ids = set()
        for e in fm.get("sources") or []:
            if not isinstance(e, dict) or not e.get("resource"):
                bad.append(f"{rel}: a source without a resource")
            else:
                ids.add(str(e.get("id")))
        for label in set(re.findall(r"\[\^([^\]]+)\]", text)):
            if label not in ids:
                bad.append(f"{rel}: footnote [^{label}] isn't a sources id")
        for k in ("confidence", "evidence_count", "memory_id", "pinned"):
            if k not in fm:
                bad.append(f"{rel}: no {k}")
    return bad


def main(args):
    tmp = Path(tempfile.mkdtemp(prefix="check-mind-"))
    os.environ["DEUTSCH_PROGRESS"] = str(tmp / "unused")  # nothing may fall back to the real progress folder
    try:
        run(tmp, args)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"{len(FAILED)} failed check(s)")
    return 1 if FAILED else 0


def run(tmp, args):
    import mind as M

    # 1. Migration: same ids, goals pinned, personal facts left behind, memory.json untouched, a second run does nothing.
    prog = tmp / "p1"
    (prog / "playground").mkdir(parents=True)
    old = {"items": [
        {"id": "m00000001", "kind": "error", "text": "After 'wohnen in' uses accusative instead of dative (in einer Wohnung).", "created": 1793710461.7, "src": "s1"},
        {"id": "m00000002", "kind": "error", "text": "Writes 'die' instead of 'der' for dative feminine.", "created": 1793710461.8, "src": "s1"},
        {"id": "m00000003", "kind": "goal", "text": "Wants to pass Goethe B1 next spring.", "created": 1793710462.0, "src": "s2"},
        {"id": "m00000004", "kind": "life", "text": "Married, expecting a baby soon.", "created": 1793710462.1, "src": "s2"},
        {"id": "m00000005", "kind": "preference", "text": "Likes a short lesson before practice.", "created": 1793710462.2, "src": "s2", "odd": 1},
        {"id": "m00000006", "kind": "strength", "text": "Verb position in statements is solid.", "created": 1793710462.3, "src": "s2"},
    ]}
    (prog / "playground" / "memory.json").write_text(json.dumps(old, indent=1), encoding="utf-8")
    (prog / "state.json").write_text(json.dumps({"mistakes": {"Dativ": {"n": 4, "last": time.time(), "hits": [time.time()] * 4}}}), encoding="utf-8")
    before = sha(prog / "playground" / "memory.json")
    de = api(prog)
    d = de.mind.data()
    ids = [x["id"] for x in d["items"]]
    check(ids == [m["id"] for m in old["items"] if m["kind"] != "life"], "migration keeps every id but the personal fact's, in order")
    check(sha(prog / "playground" / "memory.json") == before, "migration leaves memory.json byte-identical")
    by = {x["id"]: x for x in d["items"]}
    check(by["m00000001"]["type"] == "gap" and by["m00000003"]["pinned"] and not by["m00000001"]["pinned"], "errors become gaps; goals pinned")
    check("topic:Dativ" in by["m00000001"]["tags"], "gaps are tagged with the mistake topics they mention")
    check(by["m00000005"]["extra"] == {"odd": 1}, "unknown keys survive migration in extra")
    check(all(x["status"] == "stable" and x["confidence"] == 0.6 and x["evidence"][0]["key"] == "legacy:" + x["id"] for x in d["items"]),
          "migrated items are stable, 0.6, with legacy evidence")
    check(any(j["kind"] == "lint" for j in de.mind.jobs()), "migration queues a lint job")
    rev = d["rev"]
    check(de.mind.migrate() is None and api(prog).mind.rev() == rev, "a second migration does nothing")
    check(sha(prog / "playground" / "memory.json") == before, "memory.json still untouched after a restart")

    # Playground shims: the old shape, read from the mind; forgetting goes through the mind.
    mem = de.playground.memories()["items"]
    check(len(mem) == 5 and mem[0]["kind"] == "error" and mem[0]["src"] == "s1", "pg/memory shim keeps the old shape")
    st, body = de.get("pg/memory", {})
    check(st == 200 and len(body["items"]) == 5, "GET pg/memory answers from the mind")

    # 2. Hostile model ops on goals and pinned items are skipped, and nothing is ever asked.
    de.mind.pin("m00000006", True)
    de.mind.pin("m00000002", True)
    snap = {x["id"]: json.dumps(x, sort_keys=True) for x in de.mind.data()["items"]}
    out = de.mind.apply_ops([
        {"op": "merge", "ids": ["m00000001", "m00000002"], "into_text": "x", "why": "same"},
        {"op": "deprecate", "id": "m00000003", "reason": "stale"},
        {"op": "update", "id": "m00000006", "text": "Rewritten.", "why": "rewrite"},
        {"op": "contradict", "id": "m00000006", "why": "no"},
        {"op": "flip", "id": "m00000006", "to": "strength"},
    ], de.mind.rev(), "process:ingest")
    d = de.mind.data()
    unchanged = all(json.dumps(x, sort_keys=True) == snap[x["id"]] for x in d["items"] if x["id"] in snap)
    check(unchanged and out["skipped"] == 5, "ops on goals or pinned items are skipped")
    check(any("a goal or pinned" in line for e in d["log"] for line in e["lines"]), "… with a line in the log")
    check(not any(x["type"] == "question" for x in d["items"]), "… and no question")

    # 3. The blocked list stops a re-add, exact and fuzzy.
    de.mind.forget("m00000005", block=True)
    r = de.mind.propose([{"type": "preference", "text": "Likes a short lesson before practice."},
                         {"type": "preference", "text": "Likes a short lesson before the practice part."}], "pg:x", "ingest")
    check(r == [], "what's forgotten for good is never relearnt (exact and fuzzy)")
    r = de.mind.propose([{"type": "works", "text": "Short dictations help them hear endings."}], "pg:x", "ingest")
    check(len(r) == 1 and de.mind.item(r[0])["status"] == "draft", "model adds are drafts")
    r2 = de.mind.propose([{"type": "works", "text": "Short dictations help them hear the endings."}], "talk:y", "ingest")
    check(r2 == r and de.mind.item(r[0])["evidence_count"] == 2, "a near-duplicate add becomes evidence on the item")

    # A model retires a gap itself, on the evidence; a retired thing isn't re-added.
    gap = de.mind.propose([{"type": "gap", "text": "Mixes up seit and vor with time spans."}], "pg:x", "ingest")[0]
    out = de.mind.apply_ops([{"op": "deprecate", "id": gap, "reason": "resolved"}, {"op": "deprecate", "id": r[0], "reason": "stale"},
                             {"op": "add", "type": "works", "text": "Short dictations help them hear endings."}], de.mind.rev(), "process:ingest")
    check(de.mind.item(gap)["status"] == "deprecated", "a model retires a gap on the evidence")
    check(de.mind.item(r[0])["status"] == "deprecated" and out["added"] == 0, "the same run can't re-add what it retired")

    # 5. Replays: the same evidence key counts once.
    n0 = de.mind.item("m00000001")["evidence_count"]
    de.mind.evidence("m00000001", 1, "talk:z", "debrief", "in eine Wohnung", key="talk:z#1")
    de.mind.evidence("m00000001", 1, "talk:z", "debrief", "in eine Wohnung", key="talk:z#1")
    de.mind.evidence_by_tag("topic:Dativ", 1, "talk:z", "debrief", "in eine Wohnung", key="talk:z#1")
    check(de.mind.item("m00000001")["evidence_count"] == n0 + 1, "a replayed observation adds no duplicate evidence")
    check(de.mind.evidence("nope", 1, "x", "y") is False, "evidence on an unknown id is ignored")

    # 8. A learner edit during a job wins over the job's ops.
    seen = de.mind.rev()
    de.mind.edit("m00000006", text="Verb position is solid in statements and questions.")
    out = de.mind.apply_ops([{"op": "update", "id": "m00000006", "text": "Model text."}], seen, "process:ingest")
    check(de.mind.item("m00000006")["text"].startswith("Verb position is solid") and out["skipped"] == 1, "a learner's edit beats a job based on an older rev")

    # Learner actions: pin, private, add, set_exam, forget (redacted), undo.
    de.mind.private("m00000006", True)
    x = de.mind.item("m00000006")
    check(x["pinned"] and x["private"] and any(v["by"] == "human:t" for v in x["verified"]), "pin and private stick; an edit verifies")
    v = de.mind.add("preference", "Wants every correction drawn as a software diagram.")
    check(de.mind.item(v["id"])["status"] == "stable" and de.mind.item(v["id"])["confidence"] >= 0.9, "a learner's own memory is stable and firm")
    de.mind.set_exam("Goethe", "B1", "2027-03-15", ["Sprechen", "Schreiben"])
    ex = de.mind.exam()
    check(ex and ex["exam"] == "Goethe" and ex["level"] == "B1" and ex["parts"] == ["Schreiben", "Sprechen"], "set_exam / exam()")
    de.mind.set_exam("telc", "B2", "2027-06-01")
    check(sum(1 for x in de.mind.items(["goal"]) if "exam" in x["tags"]) == 1, "at most one exam goal")
    hist_before = len(de.mind.history())
    de.mind.forget(v["id"], block=True)
    check(not any("software diagram" in json.dumps(x) for x in de.mind.data()["items"] + de.mind.data()["log"])
          and "software diagram" not in (prog / "mind" / "history.jsonl").read_text(encoding="utf-8"),
          "forget leaves no text in the items or history")
    check(len(de.mind.history()) > hist_before, "forget is in the history (without its text)")
    check(de.mind.propose([{"type": "preference", "text": "Wants every correction drawn as a software diagram."}], "pg:q", "ingest") == [], "forget and never relearn blocks it")
    de.mind.edit("m00000001", text="Edited once.")
    h = next(h for h in de.mind.history("m00000001") if h["op"] == "edit")
    de.mind.undo(h["hid"])
    check(de.mind.item("m00000001")["text"].startswith("After 'wohnen in'"), "undo restores the item")
    try:
        de.mind.undo(h["hid"])
        check(False, "a change can't be undone twice")
    except ValueError:
        check(True, "a change can't be undone twice")

    # 12. Confidence from the app's records: a fixed gap is resolved, also the learner's own; not a pinned one.
    now = time.time()
    st = json.loads((prog / "state.json").read_text(encoding="utf-8"))
    st["mistakes"] = {"Perfekt": {"n": 1, "last": now - 80 * 86400, "hits": [now - 80 * 86400], "tries": [[int(now - i * 3600), 1] for i in range(6)]},
                      "Genitiv": {"n": 1, "last": now - 80 * 86400, "hits": [now - 80 * 86400], "tries": [[int(now - i * 3600), 1] for i in range(10)]},
                      "Akkusativ": {"n": 2, "last": now - 120 * 86400, "hits": [now - 120 * 86400], "tries": [[int(now - 86400), 1], [int(now - 2 * 86400), 1]]}}
    (prog / "state.json").write_text(json.dumps(st), encoding="utf-8")
    (prog / "cards.json").write_text(json.dumps({
        "m:a": {"id": "m:a", "kind": "mistake", "topic": "Perfekt", "streak": 3, "retired": now, "lapses": 0},
        "m:b": {"id": "m:b", "kind": "mistake", "topic": "Genitiv", "streak": 4, "lapses": 0}}), encoding="utf-8")
    g1 = de.mind.propose([{"type": "gap", "text": "Uses haben instead of sein in the Perfekt of motion verbs.", "tags": ["topic:Perfekt"]}], "pg:a", "ingest")[0]
    g2 = de.mind.add("gap", "Forgets the Genitiv after wegen.", tags=["topic:Genitiv"])["id"]
    g3 = de.mind.add("gap", "Mixes up the Genitiv articles.", tags=["topic:Genitiv"])["id"]
    de.mind.pin(g3, True)
    # (a gap fixed and no longer met: nothing for it in GAP_QUIET days, the records against it, though only 2 right lately)
    g4, g5, g6, g7 = (de.mind.propose([{"type": "gap", "text": t, "tags": [tag]}], "pg:a", "ingest")[0] for t, tag in (
        ("Uses the dative after durch.", "topic:Akkusativ"), ("Uses the dative after für.", "topic:Akkusativ"), ("Mixes up the Konjunktiv forms.", "topic:Konjunktiv"),
        ("Uses the dative after ohne.", "topic:Akkusativ")))
    old = M._iso(now - (M.GAP_QUIET + 10) * 86400)

    def aged(data):
        for x in data["items"]:
            if x["id"] in (g4, g5, g6, g7):
                x["created"] = old
                for e in x["evidence"]:
                    e["ts"] = M._iso(now - 20 * 86400) if x["id"] == g5 else "a hand edit" if x["id"] == g7 else old
    de.mind._mutate(aged, "process:t", "t")
    res = de.mind.recompute()
    check(g4 in res["resolved"] and de.mind.item(g4)["reason"] == "resolved" and f"no sign of it in {M.GAP_QUIET} days" in de.mind.item(g4)["detail"]
          and g5 not in res["resolved"] and g6 not in res["resolved"] and g7 not in res["resolved"],
          f"a gap with nothing for it in {M.GAP_QUIET} days and the app's records against it is resolved; not one seen lately, nor one the records say nothing about, "
          "nor one whose evidence has a time that can't be read (review mind:4)")
    de.mind.forget(g7)  # (its unreadable time would follow it into the exports checked below)
    check(f"nothing for it in {M.GAP_QUIET} days and the records against it" in M.SCHEMA_MD.format(version=1, quiet=M.GAP_QUIET), "…and the schema says so")
    # (review2 F2: a card's mistake adds a hit but no item evidence, and one right answer may be a guess)
    st = json.loads((prog / "state.json").read_text(encoding="utf-8"))
    st["mistakes"].update({"Relativsatz": {"n": 1, "last": now - 40 * 86400, "hits": [now - 40 * 86400], "tries": [[int(now - 3600), 1], [int(now - 7200), 1]]},
                           "Plusquamperfekt": {"n": 1, "last": now - 120 * 86400, "hits": [now - 120 * 86400], "tries": [[int(now - 3600), 1]]}})
    (prog / "state.json").write_text(json.dumps(st), encoding="utf-8")
    g8, g9 = (de.mind.propose([{"type": "gap", "text": t, "tags": [tag]}], "pg:a", "ingest")[0] for t, tag in (
        ("Puts the verb second in a relative clause.", "topic:Relativsatz"), ("Forms the Plusquamperfekt with the wrong helper.", "topic:Plusquamperfekt")))
    def aged2(data):
        for x in data["items"]:
            if x["id"] in (g8, g9):
                x["created"] = old
                for e in x["evidence"]:
                    e["ts"] = old
    de.mind._mutate(aged2, "process:t", "t")
    res2 = de.mind.recompute()
    check(g8 not in res2["resolved"], f"a gap missed on a card 40 days ago (a hit, no item evidence) isn't quiet, though its item evidence is over {M.GAP_QUIET} days old")
    check(g9 not in res2["resolved"], "a gap quiet for months with one right answer since (maybe a guess) stays: two, or a card mastered, are a record")
    de.mind.forget(g8)
    de.mind.forget(g9)
    check(g1 in res["resolved"] and de.mind.item(g1)["reason"] == "resolved" and de.mind.item(g1)["superseded_by"], "a fixed unprotected gap is resolved into a strength")
    check(g2 in res["resolved"] and de.mind.item(g2)["reason"] == "resolved", "a fixed gap the learner told it about is resolved too")
    check(g3 not in res["resolved"] and de.mind.item(g3)["status"] == "stable" and "asked" not in res, "a pinned one stays, and nothing is asked")
    c = M.Mind._confidence({"type": "gap", "evidence": [{"ts": M._iso(), "w": 1, "sign": 1}] * 3, "objective": {}, "verified": []})
    check(abs(c - 3.5 / 4.5) < 0.01, "confidence is (pos + 0.5) / (pos + neg + 1.5)")

    # 4. No count eviction: 300 more items, every goal and pinned item still there; the index stays in budget.
    keep = {x["id"] for x in de.mind.items(None, None) if x["type"] == "goal" or x["pinned"]}
    de.mind.apply_ops([{"op": "add", "type": "strength", "text": f"Topic number {i} zq{i}"} for i in range(6)], None, "process:t")
    def many(data):
        for i in range(300):
            de.mind._new(data, "works", f"Method {i} wq{i} helps", by="process:t", status="stable")
    de.mind._mutate(many, "process:t", "bulk")
    live = {x["id"] for x in de.mind.items(None, None)}
    check(keep <= live and len(live) > 300, "300 more items evict nothing (goals and pinned all there)")
    over = de.mind.apply_ops([{"op": "add", "type": "strength", "text": f"Another topic {i} kq{i}"} for i in range(7)] +
                             [{"op": "deprecate", "id": next(x["id"] for x in de.mind.items(["works"]))}], None, "process:t")
    check(over["added"] == 6 and over["dropped"] == 1 and over["deprecated"] == 1 and "review" not in over, "a run over a limit applies up to it, and the rest of the run")
    check("over this run's limits, dropped: 1 add" in de.mind.data()["log"][-1]["lines"], "… and logs what it dropped")

    # 10. OKF conformance and the index budget.
    de.mind.render()
    md = prog / "mind"
    idx = (md / "index.md").read_text(encoding="utf-8")
    check(idx.count("\n") <= 200 and len(idx.encode()) <= 25_000, "index.md is at most 200 lines and 25KB")
    check(idx.splitlines()[3].startswith("Exam: telc B2"), "the index leads with the exam")
    okf = md / "okf"
    root_fm = frontmatter((okf / "index.md").read_text(encoding="utf-8"))
    check(root_fm and str(root_fm.get("okf_version")).strip('"') == "0.2", "okf/index.md carries okf_version 0.2")
    bad = okf_problems(okf)
    check(not bad, "the okf/ bundle conforms to OKF v0.2 (SPEC.md §3-§12)" + (f" ({bad[:3]})" if bad else ""))
    neg = tmp / "okf-bad"
    (neg / "gap").mkdir(parents=True)
    (neg / "index.md").write_text('---\nokf_version: "0.2"\n---\n# A\n* [x](/gap/x.md) - d\nstray\n', encoding="utf-8")
    (neg / "gap" / "x.md").write_text('---\ntype: gap\ngenerated: {by: "x", at: "2026-11-03T10:00:00"}\n---\nT[^s9] [[w]]\n', encoding="utf-8")
    (neg / "gap" / "y.md").write_text("---\ntitle: y\n---\n", encoding="utf-8")
    nb = okf_problems(neg)
    check(not nb or len(nb) >= 7, f"the conformance check itself catches a bad bundle ({len(nb)} problems)")
    check((okf / "gap" / "index.md").exists() and not (okf / "gap" / "index.md").read_text(encoding="utf-8").startswith("---"),
          "each type folder has its own index.md, without front matter")
    log = (okf / "log.md").read_text(encoding="utf-8").splitlines()
    heads = [line for line in log if line.startswith("## ")]
    check(heads and all(re.fullmatch(r"## \d{4}-\d\d-\d\d", h) for h in heads), "okf/log.md date headings are YYYY-MM-DD")
    check(all(re.match(r"## \[\d{4}-\d\d-\d\d\] \w", line) for line in (md / "log.md").read_text(encoding="utf-8").splitlines() if line.startswith("## ")),
          "log.md headings parse as '## [date] op | …'")
    check((md / "SCHEMA.md").exists(), "SCHEMA.md is written")
    check(not list(okf.glob("question/*.md")), "questions aren't OKF concepts")
    zb = de.mind.export_okf()
    check(zb[:2] == b"PK", "the OKF export is a zip")
    import io
    import zipfile
    unz = tmp / "okf-unzipped"
    with zipfile.ZipFile(io.BytesIO(zb)) as z:
        names = z.namelist()
        z.extractall(unz)
    check(all(n.startswith("okf/") for n in names) and sorted(n[4:] for n in names) == sorted(str(p.relative_to(okf)) for p in okf.rglob("*.md")),
          f"the zip holds exactly the okf/ bundle ({len(names)} files)")
    bad = okf_problems(unz / "okf")
    check(not bad, "the unzipped export conforms to OKF v0.2" + (f" ({bad[:3]})" if bad else ""))
    ids = {x["id"] for x in de.mind.data()["items"] if x["type"] in M.LEARNED}
    mids = {str(frontmatter(p.read_text(encoding="utf-8")).get("memory_id")) for p in okf.rglob("*.md") if p.name not in ("index.md", "log.md")}
    check(mids == ids, f"one concept per item, questions left out ({len(mids)} of {len(ids)})")
    reserved = de.mind.add("works", "Index")  # a title that would slug to a reserved OKF file name
    check(de.mind.item(reserved["id"])["slug"] not in ("index", "log"), "a slug never takes OKF's reserved names")
    de.mind.forget(reserved["id"])

    # The Claude Code export: flat <type>-<slug>.md files with name / description / metadata, and MEMORY.md.
    out = de.mind.export_claude()
    check((out / "MEMORY.md").exists() and str(out).startswith(str(prog)), "the Claude export stays in the progress folder")
    mem = (out / "MEMORY.md").read_text(encoding="utf-8").splitlines()
    files = sorted(p.name for p in out.glob("*.md") if p.name != "MEMORY.md")
    bad = []
    for name in files:
        fm = frontmatter((out / name).read_text(encoding="utf-8")) or {}
        meta = fm.get("metadata") if isinstance(fm.get("metadata"), dict) else {}
        if fm.get("name") != name[:-3] or not fm.get("description") or meta.get("node_type") != "memory" \
                or meta.get("type") not in ("user", "feedback", "project") or not meta.get("modified"):
            bad.append(name)
    check(files and not bad, f"every Claude-format file has name, description, metadata {{node_type, type, modified}} ({len(files)}, bad {bad[:2]})")
    links = [re.match(r"- \[[^\]]+\]\(([^)]+)\) — \S", line) for line in mem[2:] if line.strip()]
    check(len(mem) <= 200 and links and all(m_ and (out / m_.group(1)).exists() for m_ in links), "MEMORY.md: at most 200 '- [Title](file.md) — hook' lines that resolve")
    kinds = {frontmatter((out / f).read_text(encoding="utf-8"))["metadata"]["type"]: f for f in files}
    check(kinds.get("project", "").startswith("goal-") and kinds.get("feedback", "").startswith(("works-", "doesnt-")),
          "type map: goal → project, works/doesnt → feedback, the rest → user")
    import base64
    n_before = len(de.mind.data()["items"])
    blob = io.BytesIO()
    with zipfile.ZipFile(blob, "w") as z:
        for p in out.glob("*.md"):
            z.write(p, "claude/" + p.name)
    code, v = de.post("mind/import", {"zip_b64": base64.b64encode(blob.getvalue()).decode()})
    check(code == 200 and len(de.mind.data()["items"]) == n_before, f"re-importing our Claude export adds nothing ({v.get('imported')} matched by slug)")

    # Routes and the hub event.
    st, body = de.get("mind", {})
    check(st == 200 and body["rev"] == de.mind.rev() and "evidence_keys" not in body["items"][0], "GET mind")
    st, body = de.post("mind/add", {"type": "works", "text": "Hiking vocabulary sticks when it comes with pictures."})
    check(st == 200 and body["id"] in [x["id"] for x in body["items"]], "POST mind/add")
    check(any(e == "de.mind" for e, _ in de.hub.events) and all(set(d) == {"profile", "rev"} for e, d in de.hub.events if e == "de.mind"),
          "writes publish de.mind {profile, rev}, no pending counts")
    st, body = de.get("mind/item", {"id": "m00000001"})
    check(st == 200 and body["history"], "GET mind/item has the history")
    st, _ = de.post("mind/tidy", {})
    check(st == 200, "POST mind/tidy queues a lint")

    # 6 (part). The queue: one job per kind and ref while it waits.
    j1 = de.mind.enqueue("ingest", "pg:abc")
    check(de.mind.enqueue("ingest", "pg:abc") is None and any(j["id"] == j1 for j in de.mind.jobs()), "a waiting job isn't queued twice")

    # Captures: the inbox and the "not yet consolidated" lines.
    de.mind.observe("debrief", "talk:1", "gap", "Said 'ich habe gegangen' twice.", tags=["topic:Perfekt"])
    check("ich habe gegangen" in de.mind.pending_lines(), "observations show as not yet consolidated")

    # A store that doesn't parse is an error, never an empty store.
    p2 = tmp / "p2"
    (p2 / "mind").mkdir(parents=True)
    (p2 / "mind" / "mind.json").write_text("{broken", encoding="utf-8")
    de2 = api(p2)
    check(bool(de2.mind.error) and (p2 / "mind" / "mind.json").read_text() == "{broken", "a corrupt mind.json is reported and left alone")

    # A folder without memory.json gets an empty store.
    de3 = api(tmp / "p3")
    check(de3.mind.data()["items"] == [] and (tmp / "p3" / "mind" / "mind.json").exists(), "no memory.json: an empty store")

    # 7. Two processes writing at once: rev monotonic, nothing lost.
    p4 = tmp / "p4"
    api(p4)
    r0 = api(p4).mind.rev()
    ctx = mp.get_context("spawn")
    procs = [ctx.Process(target=_hammer, args=(str(p4), w, 25)) for w in ("a", "b")]
    for p in procs:
        p.start()
    for p in procs:
        p.join(120)
    d4 = api(p4).mind.data()
    revs = [json.loads(line)["rev"] for line in (p4 / "mind" / "history.jsonl").read_text(encoding="utf-8").splitlines()]
    check(len(d4["items"]) == 50 and d4["rev"] == r0 + 50, f"two processes: 50 items, rev {r0} → {d4['rev']}")
    check(revs == sorted(revs) and len(set(revs)) == len(revs), "history revs are strictly increasing")

    run_worker(tmp)
    run_readers(tmp)
    run_page(tmp)
    run_autonomy(tmp)
    run_upkeep(tmp)

    # A dry run of the migration on a copy of a real progress folder (only read).
    if args and args[0] == "--copy":
        src = Path(args[1]).resolve()
        dst = tmp / "copy"
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns("img", "*.mp3", "*.wav"))
        had = json.loads((src / "playground" / "memory.json").read_text(encoding="utf-8")) if (src / "playground" / "memory.json").exists() else {"items": []}
        before = sha(dst / "playground" / "memory.json") if had["items"] else None
        dec = api(dst, "Copy")
        d = dec.mind.data()
        wanted = [m["id"] for m in had["items"] if m.get("kind") not in M.NOT_LEARNED]
        check(not (dst / "mind").exists() or [x["id"] for x in d["items"]][:len(wanted)] == wanted, f"copy: all {len(wanted)} memories migrated with their ids")
        if before:
            check(sha(dst / "playground" / "memory.json") == before, "copy: memory.json untouched")
        dec.mind.render()
        print("\n" + (dst / "mind" / "index.md").read_text(encoding="utf-8"))


# ----------------------------------------------------------------------------- the background maintainer

class FakeClaude:
    """claude_json.ask, stubbed: records each call and answers with what the check set (or raises it)."""

    def __init__(self):
        self.calls = []
        self.answer = {"ops": []}
        self.during = None  # called while "Claude" thinks (a learner edit in the meantime)

    def __call__(self, prompt, schema, system, **kw):
        self.calls.append({"prompt": prompt, "schema": schema, "system": system, **kw})
        if self.during:
            self.during()
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer(prompt) if callable(self.answer) else json.loads(json.dumps(self.answer))


def background_model(de, model):
    """The learner's Background model setting, written into state.json as the settings route stores it."""
    st = de.state()
    st["settings"]["background_model"] = model
    de.save(st)


def due(de):
    """Every waiting job due now (the checks don't wait out debounces)."""
    def fn(q):
        for j in q["jobs"]:
            if j["state"] == "queued":
                j["next_at"] = 0
    de.mind._queue(fn)


def pg_session(prog, sid, status="ended", memo=None, title=""):
    cards = [{"n": 1, "spec": {"type": "plan", "title": "Plan", "level": "A2"}, "state": "done", "result": {"summary": "Plan read."}},
             {"n": 2, "spec": {"type": "exercises", "title": "Dativ nach in", "level": "A2"}, "state": "done",
              "result": {"summary": "4 of 6 right.", "score": 0.66, "errors": [{"wrong": "in eine Wohnung", "right": "in einer Wohnung", "topic": "Dativ"}]}},
             {"n": 3, "spec": {"type": "email", "title": "Eine Mail an Anna", "level": "A2"}, "state": "done",
              "result": {"summary": "Clear mail; word order after weil wrong twice.", "score": 0.7}}]
    (prog / "playground").mkdir(parents=True, exist_ok=True)
    (prog / "playground" / f"{sid}.json").write_text(json.dumps(
        {"id": sid, "title": title, "focus": "", "minutes": 30, "created": time.time() - 3600, "status": status,
         "cards": cards, "memo": memo, "dossier": ""}), encoding="utf-8")


def run_worker(tmp):
    import claude_json
    import mind as M
    fake = FakeClaude()
    real_ask = claude_json.ask
    claude_json.ask = fake
    try:
        _run_worker(tmp, fake, M)
    finally:
        claude_json.ask = real_ask


def _run_worker(tmp, fake, M):
    prog = tmp / "w1"
    (prog / "sessions").mkdir(parents=True)
    (prog / "writing").mkdir(parents=True)
    pg_session(prog, "20261101-100000-aaaa")
    pg_session(prog, "20261101-110000-bbbb", memo={"done": time.time()})  # learnt from already
    (prog / "sessions" / "20261101-120000.json").write_text(json.dumps({
        "id": "20261101-120000", "ts": time.time(), "title": "Beim Arzt", "mode": "mission", "level": "A2", "minutes": 6,
        "stats": {"turns": 5, "words": 40}, "turns": [{"who": "partner", "text": "Was fehlt Ihnen?"}, {"who": "you", "text": "Ich habe Kopf weh.", "how": {"mode": "typed"}},
                                {"who": "partner", "text": "Seit wann?"}, {"who": "you", "text": "Seit gestern.", "how": {"mode": "said", "help": {"en": True}}},
                                {"who": "partner", "text": "Gute Besserung!"}, {"who": "you", "text": "Danke schön."}],
        "debrief": {"summary": "Good effort.", "errors": [{"you_said": "Ich habe Kopf weh", "better": "Ich habe Kopfweh", "why": "", "topic": "Komposita"}],
                    "strengths": ["asks questions"], "band": 2.1, "band_why": "A2-", "next_focus": "Perfekt", "english_words": 0}}), encoding="utf-8")
    (prog / "writing" / "20261101-130000.json").write_text(json.dumps({
        "id": "20261101-130000", "title": "Mail an den Vermieter", "level": "A2", "text": "Ich wohne in eine Wohnung.",
        "feedback": {"summary": "ok", "band": 2, "errors": [{"wrong": "in eine", "right": "in einer", "topic": "Dativ"}]}}), encoding="utf-8")
    de = api(prog)
    de.mind._mutate(lambda dd: dd.update(last_decay=M._iso()), "process:t", "t")  # (decay comes first otherwise)
    gap = de.mind.add("gap", "Uses accusative after 'wohnen in' (in eine Wohnung).", tags=["topic:Dativ"])["id"]  # the learner's own
    weak = de.mind.propose([{"type": "works", "text": "Short picture cards keep them talking."}], "pg:old", "ingest")[0]

    # scan_backlog (at start): the ended session without a memo, the debrief and the writing; not the one learnt from.
    refs = [j["ref"] for j in de.mind.jobs() if j["kind"] == "ingest"]
    check(sorted(refs) == ["pg:20261101-100000-aaaa", "talk:20261101-120000", "write:20261101-130000"],
          f"scan_backlog finds what finished unlearnt ({refs})")
    check(de.mind.scan_backlog() == [], "scan_backlog doesn't queue twice")

    # One ingest call for all three (coalesced), with the inbox; ops through the guardrails.
    de.mind.observe("debrief", "talk:x", "gap", "Said 'ich habe gegangen' again.", tags=["topic:Perfekt"])
    de.mind.observe("teacher", "pg:y", "works", "Picture cards: 95% done.")
    fake.answer = {"ops": [
        {"op": "add", "type": "gap", "title": "Verb last after weil", "text": "Puts the verb second after 'weil' (weil ich habe).", "tags": ["topic:Nebensatz"], "src": "pg:20261101-100000-aaaa"},
        {"op": "evidence", "id": gap, "sign": 1, "note": "in eine Wohnung", "src": "write:20261101-130000"},
        {"op": "update", "id": gap, "text": "Rewritten by the model.", "why": "sharper"},
        {"op": "add", "type": "works", "text": "Doctor role-plays get them talking", "src": "obs0"}],
        "titles": [{"ref": "pg:20261101-100000-aaaa", "title": "Dativ and a mail"}]}
    due(de)
    check(de.mind._step() and len(fake.calls) == 1, "the worker runs the due ingests in one Claude call")
    call = fake.calls[-1]
    check(all(r in call["prompt"] for r in ("[pg:20261101-100000-aaaa]", "[talk:20261101-120000]", "[write:20261101-130000]", "[obs0]", "[obs1]")),
          "the prompt has every record and the observations")
    check("LEARNER [typed]: Ich habe Kopf weh." in call["prompt"] and "LEARNER [English shown]: Seit gestern." in call["prompt"]
          and "LEARNER: Danke schön." in call["prompt"] and "such turns are weak evidence of how they speak" in call["prompt"],
          "a conversation's record marks its typed and helped turns, as the feedback writer's transcript does, and says they aren't speech (review mind:3)")
    check(call["tools"] == ("Read",) and call["allow"] and all(a.startswith("Read(//") and a.endswith("/**)") for a in call["allow"])
          and call["model"] == "sonnet" and call["effort"] == "low", "ingest: the background model (sonnet by default), effort low, Read on the learner's folder only")
    check(gap in call["prompt"] and "learner-confirmed" in call["prompt"], "the prompt has the model with ids and trust")
    d = de.mind.data()
    new = next((x for x in d["items"] if x["title"] == "Verb last after weil"), None)
    check(new and new["status"] == "draft" and new["evidence"][0]["src"] == "pg:20261101-100000-aaaa", "an ingest add is a draft, sourced to its record")
    x = de.mind.item(gap)
    check(x["text"] == "Rewritten by the model." and not any(q["type"] == "question" for q in d["items"]),
          "an ingest update of something the learner told it applies, with no question")
    check(any(e["src"] == "write:20261101-130000" for e in x["evidence"]), "ingest evidence lands on the item, with its source")
    talkobs = next((x for x in d["items"] if x["text"].startswith("Doctor role-plays")), None)
    check(talkobs and talkobs["evidence"][0]["src"] == "talk:x", "an op from an observation is sourced to the observation's record")
    check(de.mind.pending() == [] and d["inbox_offset"] == (prog / "mind" / "inbox.jsonl").stat().st_size, "the inbox is consumed in the same write")
    check(set(d["ingested"]) >= {"pg:20261101-100000-aaaa@3", "talk:20261101-120000", "write:20261101-130000"}, "ingested records are marked")
    s = json.loads((prog / "playground" / "20261101-100000-aaaa.json").read_text(encoding="utf-8"))
    check((s.get("memo") or {}).get("done") and s["title"] == "Dativ and a mail" and s["distilled"] == 3, "the session's memo and title are set")
    check(json.loads((prog / "sessions" / "20261101-120000.json").read_text(encoding="utf-8")).get("mind_ingested"), "the speaking session is marked ingested")
    check(not [j for j in de.mind.jobs() if j["kind"] == "ingest"], "the jobs are gone from the queue")
    check(any(e["op"] == "ingest" and "Playground: Dativ" not in e["summary"] and "Playground" in e["summary"] for e in d["log"])
          and "] ingest | Playground: 20261101-100000-aaaa" in de.mind._log_md(d), "log.md: '## [date] ingest | Playground: …'")

    # Replays: the same record again (a crash after the write, before the job was cleared) changes nothing, asks nothing.
    rev, n = de.mind.rev(), len(fake.calls)
    de.mind.enqueue("ingest", "write:20261101-130000")
    due(de)
    de.mind._step()
    check(len(fake.calls) == n and de.mind.item(gap)["evidence_count"] == x["evidence_count"], "a replayed record isn't sent or applied again")
    check(not de.mind.jobs() or all(j["state"] != "queued" for j in de.mind.jobs()), "… and its job is done")
    # A crash after the write but before the job was cleared: run again, the record is applied once.
    (prog / "writing" / "20261101-150000.json").write_text(json.dumps({
        "id": "20261101-150000", "title": "Mail an Tom", "level": "A2", "text": "Ich wohne in eine Stadt.",
        "feedback": {"summary": "ok", "band": 2, "errors": [{"wrong": "in eine", "right": "in einer", "topic": "Dativ"}]}}), encoding="utf-8")
    de.mind.enqueue("ingest", "write:20261101-150000")
    jobs = [j for j in de.mind.jobs() if j["state"] == "queued"]
    fake.answer = {"ops": [{"op": "evidence", "id": gap, "sign": 1, "note": "in eine Stadt", "src": "write:20261101-150000"}]}
    before = de.mind.item(gap)["evidence_count"]
    de.mind._ingest(jobs)
    de.mind._ingest(jobs)
    check(de.mind.item(gap)["evidence_count"] == before + 1, "applied once though run twice (dedupe by record key)")
    de.mind._jobs_set(jobs, state="done")

    # A learner edit while Claude thinks wins over the job's op on that item.
    w2 = de.mind.propose([{"type": "works", "text": "Dictation with replays helps them hear endings."}], "pg:z", "ingest")[0]
    de.mind.enqueue("ingest", "talk:20261101-120000@again")  # (no such file: nothing to learn, but the inbox has a line)
    de.mind.observe("teacher", "pg:z", "works", "Dictation went well again.")
    fake.during = lambda: de.mind.edit(w2, text="Dictation with two replays helps them hear endings.")
    fake.answer = {"ops": [{"op": "update", "id": w2, "text": "Model rewrite.", "why": "x", "src": "obs0"}]}
    due(de)
    de.mind._step()
    fake.during = None
    check(de.mind.item(w2)["text"].startswith("Dictation with two replays"), "a learner edit during an ingest beats its op (human_rev)")

    # Blocked: an ingest add of something the learner refused is dropped.
    block(de.mind, "Cooking videos hold their attention.")
    de.mind.observe("teacher", "pg:z", "works", "Mentioned cooking.")
    fake.answer = {"ops": [{"op": "add", "type": "works", "text": "Cooking videos hold their attention.", "src": "obs0"}]}
    de.mind.enqueue("ingest", "inbox")
    due(de)
    de.mind._step()
    check(not any("cooking" in x["text"].lower() for x in de.mind.items(None, None)), "a blocked add from an ingest is dropped")

    # Backoff: a failing job waits 1 min, 5 min, 30 min, 2 h, 6 h, then 6 h for as long as it takes; the inbox is kept.
    de.mind.observe("teacher", "pg:q", "works", "Keeps the inbox while failing.")
    jid = de.mind.enqueue("ingest", "inbox")
    fake.answer = RuntimeError("Claude took too long to answer. Try again.")
    waits = []
    for i in range(8):
        due(de)
        t0 = time.time()
        de.mind._step()
        j = next(j for j in de.mind.jobs() if j["id"] == jid)
        waits.append(round(j["next_at"] - t0, -1) if j["state"] == "queued" else j["state"])
    check(waits == [60, 300, 1800, 7200, 21600, 21600, 21600, 21600], f"backoff 1 min → 6 h, then 6 h for good, never failed ({waits})")
    j = next(j for j in de.mind.jobs() if j["id"] == jid)
    check(j["attempts"] == 8 and "too long" in j["last_error"] and de.mind.pending(), "a job that keeps failing keeps its last error and the inbox")
    check("failed" not in de.mind.view() and not any("failed" in d for e, d in de.hub.events if e == "de.mind"), "nothing counts failures for the page")
    fake.answer = {"ops": []}
    due(de)
    de.mind._step()
    check(not any(j["id"] == jid for j in de.mind.jobs()) and not de.mind.pending(), "it gets through by itself once Claude answers; the inbox is consumed")

    # The lease: one worker across processes (two Minds on one folder here), taken over once expired.
    other = api(prog)
    check(de.mind._lease() and not other.mind._lease(), "a second worker doesn't get the lease")
    de.mind._queue(lambda q: q["jobs"].append({"id": "jrun", "kind": "ingest", "ref": "inbox", "state": "running", "attempts": 0,
                                               "next_at": 0, "owner": de.mind._token, "created": M._iso()}))
    lease = json.loads((prog / "mind" / ".lease").read_text())
    lease["until"] = 0
    (prog / "mind" / ".lease").write_text(json.dumps(lease))
    check(other.mind._lease() and not de.mind._lease(), "an expired lease is taken over")
    check(next(j for j in other.mind.jobs() if j["id"] == "jrun")["state"] == "queued", "jobs the old holder left running are queued again")
    dead = {"pid": 999999, "token": "x", "until": time.time() + 999}
    (prog / "mind" / ".lease").write_text(json.dumps(dead))
    check(de.mind._lease(), "the lease of a process that's gone is taken over at once")
    de.mind._queue(lambda q: q.update(jobs=[j for j in q["jobs"] if j["id"] != "jrun"]))

    # Lint: findings in, ops through the guardrails, Read access, last_lint.
    a = de.mind.propose([{"type": "works", "text": "Radio clips lift their listening.", "tags": ["topic:Hören"]}], "pg:l1", "ingest")[0]
    b = de.mind.propose([{"type": "works", "text": "News podcasts get them hearing endings.", "tags": ["topic:Hören"]}], "talk:l2", "ingest")[0]
    found = de.mind.findings()
    check(any(k == "duplicate?" and set(ids) == {a, b} for k, ids, _ in found), "lint findings: duplicates by type and tags")
    fake.answer = {"ops": [{"op": "merge", "ids": [a, b], "into_title": "Audio", "into_text": "Short audio (radio, podcasts) lifts their listening.", "why": "same"},
                           {"op": "ask", "text": "Do you still listen to the radio?", "about": [a], "options": ["Yes", "No"], "why": "unclear"}]}
    background_model(de, "haiku")
    de.mind.enqueue("lint", "tidy")
    due(de)
    de.mind._step()
    call = fake.calls[-1]
    background_model(de, "sonnet")
    check(call["effort"] == "medium" and call["tools"] == ("Read",) and str(prog) in call["system"], "lint: effort medium, may Read the learner's files")
    check(call["model"] == "haiku", f"lint: the learner's background_model setting ({call['model']})")
    d = de.mind.data()
    check(de.mind.item(b)["status"] == "deprecated" and de.mind.item(b)["superseded_by"] == a and de.mind.item(a)["text"].startswith("Short audio"),
          "lint merges duplicates (the loser is retired, superseded)")
    check(d["last_lint"] and d["ingests_since_lint"] == 0, "lint resets the ingest count")
    check(not any(q["type"] == "question" for q in d["items"]), "an ask from a model is dropped: no question")
    check("ask" not in call["schema"]["properties"]["ops"]["items"]["properties"]["op"]["enum"], "lint's schema has no ask")
    # (review mind:7: what Claude judged and left isn't asked about again every day; an item changed since is)
    fake.answer = {"ops": []}
    rel = de.mind.propose([{"type": "works", "text": "Recently, slow train announcements kept them listening."}], "pg:l3", "ingest")[0]

    def lint():
        n = len(fake.calls)
        de.mind.enqueue("lint", "tidy")
        due(de)
        de.mind._step()
        return len(fake.calls) - n
    first, again = lint(), lint()
    said = de.mind.data()["log"][-1]["summary"]
    left = [f for f in de.mind.findings() if f[1]]
    if left:
        de.mind.edit(left[0][1][0], text="Changed by the learner after lint: " + de.mind.item(left[0][1][0])["text"][:80])
    changed = lint()
    asked = fake.calls[-1]["prompt"].split("FINDINGS")[1].split("THE FLAGGED")[0] if changed else ""
    check(any(rel in f[1] for f in left) and first == 1 and again == 0 and "asked about before" in said and changed == 1
          and left[0][1][0] in asked and not any(f[1] and left[0][1][0] not in f[1] and f"- {f[0]}: {', '.join(f[1])}" in asked for f in left),
          f"lint asks Claude once about findings it left as they were (lint_asked), not every day; one whose item changed is asked again, alone ({first}, {again}, {changed})")

    # Decay: old weak drafts retired, old retired items dropped, a dated goal past its date retired; .bak; lint is scheduled after 5 ingests.
    old = M._iso(time.time() - 40 * 86400)
    ancient = M._iso(time.time() - 100 * 86400)
    de.mind._mutate(lambda dd: [x.update(created=old, evidence=[], confidence=0.3) for x in dd["items"] if x["id"] == weak]
                    + [x.update(updated=ancient) for x in dd["items"] if x["id"] == b], "process:t", "t")
    dated = de.mind.add("goal", "Reach A2 by the summer.")["id"]
    de.mind.edit(dated, stale_after=M._iso(time.time() - 86400))
    later = de.mind.add("goal", "Reach B1 by next year.")["id"]
    de.mind.edit(later, stale_after=M._iso(time.time() + 86400))
    out = de.mind.decay()
    d = de.mind.data()
    check(de.mind.item(weak)["reason"] == "unsupported", "decay retires a month-old weak draft as unsupported")
    check(not any(x["id"] == b for x in d["items"]), "decay drops items retired 90+ days ago")
    check(de.mind.item(dated)["reason"] == "stale" and not any(q["type"] == "question" for q in d["items"]), "a dated goal past its date retires itself as stale")
    check(de.mind.item(later)["status"] == "stable", "… one not past it stays")
    check(d.get("last_decay") and (prog / "mind" / "mind.json.bak").exists(), "decay stamps last_decay and rotates mind.json.bak")
    de.mind._mutate(lambda dd: dd.update(ingests_since_lint=5), "process:t", "t")
    de.mind._schedule(de.mind.data(), False)
    check(any(j["kind"] == "lint" for j in de.mind.jobs()), "5 ingests schedule a lint")
    de.mind._queue(lambda q: q.update(jobs=[]))
    de.mind._mutate(lambda dd: dd.update(last_decay=M._iso(time.time() - 2 * 86400)), "process:t", "t")
    de.mind._schedule(de.mind.data(), False)
    check(any(j["kind"] == "decay" for j in de.mind.jobs()), "a day after the last decay, another is scheduled")
    de.mind._queue(lambda q: q.update(jobs=[]))
    de.mind._mutate(lambda dd: dd.update(last_decay=M._iso(), ingests_since_lint=0, last_lint=M._iso()), "process:t", "t")

    # Every finished activity queues its ingest.
    uid = de.order[0]
    unit = de.unit(uid)
    de.post(f"unit/{uid}/step", {"step": "read"})  # (says nothing about the learner: no ingest)
    de.post(f"unit/{uid}/step", {"step": "grammar"})
    de.post(f"unit/{uid}/check", {"score": 0.6, "missed_topics": ["Dativ"]})
    de.post("level/A1/test", {"score": 0.8, "missed_topics": ["Perfekt"]})
    de.post("evidence", {"skill": "lesen", "band": 2, "src": "reader 20261101-140000"})
    cards = {"w:haus": {"id": "w:haus", "kind": "word", "de": "das Haus", "en": "house", "state": "review", "due": 0, "s": 3, "d": 5, "reps": 2, "lapses": 0}}
    (prog / "cards.json").write_text(json.dumps(cards), encoding="utf-8")
    de.post("review", {"id": "w:haus", "grade": 1})
    de.post("review", {"id": "w:haus", "grade": 3})
    if unit and unit.get("real"):
        de.post(f"unit/{uid}/real", {"url": unit["real"][0]["url"], "minutes": 10})
    refs = {j["ref"]: j for j in de.mind.jobs() if j["kind"] == "ingest"}
    check({f"unit:{uid}:grammar", f"unit:{uid}:check", "level:A1", "reader:20261101-140000"} <= set(refs) and f"unit:{uid}:read" not in refs,
          f"grammar step, check, level test, reader queue ingests; a read step doesn't ({sorted(refs)})")
    rv = refs.get("review:" + time.strftime("%Y-%m-%d"))
    check(rv and len(rv["data"]["grades"]) == 2 and rv["next_at"] > time.time() + 500, "review grades gather in one sitting job, due 10 min after the last")
    if unit and unit.get("real"):
        check(not any("real German" in o["text"] for o in de.mind.pending()), "real German on their own isn't observed")
    check(refs[f"unit:{uid}:check"]["data"]["missed_topics"] == ["Dativ"], "the check's missed topics travel with its job")
    rec = de.mind._record(refs[f"unit:{uid}:check"])
    check(rec and "60%" in rec["text"] and "Dativ" in rec["text"], "a unit check renders for the maintainer")
    rec = de.mind._record(rv)
    check(rec and "forgot: das Haus → house" in rec["text"], "a review sitting renders its lapses")
    de.mind._queue(lambda q: q.update(jobs=[]))

    # Tutor chat: the conversation's new turns since the last time (a watermark), app-context left out.
    cfg = tmp / "claude-config"
    os.environ["CLAUDE_CONFIG_DIR"] = str(cfg)
    sess = "0b5c7a1e-1111-2222-3333-444455556666"
    folder = cfg / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(de.cwd))
    folder.mkdir(parents=True)
    lines = [{"type": "user", "message": {"role": "user", "content": "<app-context>\nwhere: Today\n</app-context>\n\nWie sagt man 'I moved to Berlin'?"}},
             {"type": "assistant", "message": {"content": [{"type": "text", "text": "Ich bin nach Berlin gezogen."}]}},
             {"type": "user", "message": {"role": "user", "content": "Danke! Ich wohne jetzt in Berlin, ich arbeite als Ingenieur."}}]
    (folder / f"{sess}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    de.chat_left("de", sess)
    fake.answer = {"ops": [{"op": "add", "type": "life", "text": "Lives in Berlin and works as an engineer.", "src": "chat:de"}]}
    d0 = len(de.mind.items(None, None))
    due(de)
    de.mind._step()
    p = fake.calls[-1]["prompt"]
    check("ich arbeite als Ingenieur" in p and "where: Today" not in p and "[chat:de]" in p, "a tutor chat is ingested without its app-context")
    check(de.mind.data()["chat_marks"][f"de@{sess}"]["n"] == 2, "the chat's watermark is kept, per conversation")
    check(len(de.mind.items(None, None)) == d0 and not any("Berlin" in x["text"] for x in de.mind.data()["items"]), "a model's add of a personal fact is dropped")
    n = len(fake.calls)
    de.chat_left("de", sess)
    due(de)
    de.mind._step()
    check(len(fake.calls) == n, "no new turns: nothing to ingest")
    lines.append({"type": "user", "message": {"role": "user", "content": "Und morgen habe ich einen Termin beim Arzt."}})
    (folder / f"{sess}.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    de.chat_left("de", sess)
    due(de)
    de.mind._step()
    p = fake.calls[-1]["prompt"]
    check("Termin beim Arzt" in p and "ich arbeite als Ingenieur" not in p, "only the turns since the watermark go in")
    os.environ.pop("CLAUDE_CONFIG_DIR")

    # The Playground: a wrap's memories are proposals to the maintainer, read with the session; the ingest is queued.
    import playground as P
    sid = de.playground.new({})["id"]
    de.playground.add_card(sid, {"type": "plan", "title": "Plan", "level": "A2", "body": "One, then two."})
    de.playground.submit(sid, 1, {"score": None, "summary": "ok"})
    wrap = {"type": "wrap", "title": "Wrap", "level": "A2", "summary": "Good.", "well": [], "fix": [],
            "memories": [{"kind": "life", "text": "Has three cats at home."}]}
    try:
        de.playground.add_card(sid, wrap)
        check(False, "a wrap card can't propose a personal fact")
    except P.CardError as e:
        check("kind" in str(e), "a wrap card can't propose a personal fact (the teacher is told, to correct it)")
    wrap["memories"] = [{"kind": "works", "text": "Chess-move dictations keep them listening."}]
    de.playground.add_card(sid, wrap)
    before_items = {x["id"] for x in de.mind.data()["items"]}
    n = max(c["n"] for c in de.playground.session(sid)["cards"])
    de.playground.submit(sid, n, {"score": None, "summary": "Session finished."})
    check({x["id"] for x in de.mind.data()["items"]} == before_items, "a wrap's memories aren't applied directly")
    check(any(j["ref"] == "pg:" + sid for j in de.mind.jobs()), "the wrap queues the session's ingest")
    job = next(j for j in de.mind.jobs() if j["ref"] == "pg:" + sid)
    rec = de.mind._record(job)
    check(rec and "The teacher's proposed memories: [works] Chess-move" in rec["text"], "the session record has the teacher's proposals")
    path = prog / "playground" / f"{sid}.json"
    raw = json.loads(path.read_text(encoding="utf-8"))
    next(c for c in raw["cards"] if c["spec"]["type"] == "wrap")["spec"]["memories"].append({"kind": "life", "text": "Has three cats at home."})
    path.write_text(json.dumps(raw), encoding="utf-8")
    check("three cats" not in de.mind._record(job)["text"], "a personal fact on an older wrap card isn't shown to the maintainer")
    de.mind._queue(lambda q: q.update(jobs=[]))

    # 9. new(): a session left open is ended and noted before the new dossier is built.
    p9 = tmp / "w9"
    pg_session(p9, "20261102-090000-cccc", status="open", title="Wohnen")
    de9 = api(p9)
    s = de9.playground.new({})
    full = de9.playground.session(s["id"])
    old = json.loads((p9 / "playground" / "20261102-090000-cccc.json").read_text(encoding="utf-8"))
    check(old["status"] == "ended" and any(j["ref"] == "pg:20261102-090000-cccc" for j in de9.mind.jobs()), "new() ends a leftover session and queues its ingest")
    check("word order after weil" in full["dossier"] and "not yet consolidated" in full["dossier"], "the leftover's cards are in the new dossier")


# ----------------------------------------------------------------------------- every role reads the mind; captures

def run_readers(tmp):
    import claude_json
    fake = FakeClaude()
    real_ask = claude_json.ask
    claude_json.ask = fake
    try:
        _run_readers(tmp, fake)
    finally:
        claude_json.ask = real_ask


# ----------------------------------------------------------------------------- the cards' daily tidy-up (upkeep.py)

def _word(cid, de, en, pos, s=40.0, forms=None, **kw):
    now = time.time()
    return {"id": cid, "kind": "word", "de": de, "en": en, "pos": pos, "forms": forms, "state": "review", "s": s, "d": 5.0,
            "reps": 5, "lapses": 0, "last": now - 10 * 86400, "due": now + 20 * 86400, "added": now - 200 * 86400, **kw}


def _phrase(cid, prompt, answer, s=20.0, task="translate", **kw):
    now = time.time()
    return {"id": cid, "kind": "phrase", "front": prompt, "de": answer, "curated": True, "task": task, "prompt": prompt,
            "answers": [answer], "state": "review", "s": s, "d": 5.0, "reps": 4, "lapses": 0, "last": now - 5 * 86400,
            "due": now + 10 * 86400, "added": now - 100 * 86400, "level": "A1", "level_src": "point", **kw}


def _mistake(cid, prompt, answer, point=None, topic="Dativ", reps=2, added=0, **kw):
    now = time.time()
    return {"id": cid, "kind": "mistake", "front": prompt, "back": answer, "curated": True, "task": "fix", "prompt": prompt,
            "answers": [answer], "topic": topic, **({"point": point} if point else {}), "state": "review", "s": 10.0, "d": 5.0,
            "reps": reps, "lapses": 0, "last": now - 86400, "due": now + 5 * 86400, "added": now - 50 * 86400 + added,
            "level": "A1", "level_src": "point", **kw}  # (levelled: no classifier thread)


def run_upkeep(tmp):
    import claude_json
    fake = FakeClaude()
    real_ask = claude_json.ask
    claude_json.ask = fake
    try:
        _run_upkeep(tmp, fake)
        _run_upkeep_more(tmp, fake)
    finally:
        claude_json.ask = real_ask


def _upkeep_api(prog, cards, reviews=()):
    import mind as M
    prog.mkdir(parents=True, exist_ok=True)
    (prog / "cards.json").write_text(json.dumps({c["id"]: c for c in cards}, ensure_ascii=False), encoding="utf-8")
    if reviews:
        (prog / "reviews.jsonl").write_text("".join(json.dumps(r) + "\n" for r in reviews), encoding="utf-8")
    de = api(prog)
    de.mind._mutate(lambda dd: dd.update(last_decay=M._iso()), "process:t", "t")  # (decay comes first otherwise)
    return de


def _away(de):
    """The learner away: their last request an hour ago, and so their answers in Review (the ones a check just made)."""
    de.last_request = time.time() - 3600
    seen = de.prog / ".active"  # (the requests this process made, as another copy of the app would see them: upkeep.last_seen)
    if seen.exists():
        os.utime(seen, (de.last_request, de.last_request))
    path = de.prog / "reviews.jsonl"
    if path.exists():
        rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
        path.write_text("".join(json.dumps({**r, "ts": min(r["ts"], de.last_request)}) + "\n" for r in rows), encoding="utf-8")


def _run_upkeep(tmp, fake):
    import deutsch as D
    import upkeep as U
    now = time.time()
    pay = {"de": "bezahlen", "forms": "bezahlt, bezahlte, hat bezahlt", "en": "to pay"}
    cards = [
        _phrase("p:pay", "Can I pay by card?", "Kann ich mit Karte bezahlen?", s=20),  # practises bezahlen: a host
        _word("w:bezahlen", pos="verb", s=40, **pay),                                    # folds into p:pay
        _word("w:die karte", "die Karte", "card", "noun", plural="die Karten", s=40),     # a noun: never folds
        _phrase("p:gap", "Ich gehe ___ Hause.", "nach", task="gap"),                    # a gap card: never a host
        _word("w:gehen", "gehen", "to go (on foot)", "verb", forms="geht, ging, ist gegangen", s=40),
        _phrase("p:late", "I work late.", "Ich arbeite spät.", s=60),                    # asked less often than the word
        _word("w:arbeiten", "arbeiten", "to work", "verb", forms="arbeitet, arbeitete, hat gearbeitet", s=40),
        _phrase("p:read", "I like reading.", "Ich lese sehr gern.", s=10),
        _word("w:gern", "gern", "gladly; verb + gern = to like doing", "adv", s=40, kept=now - 86400),  # kept: never folds
        _phrase("p:quiet", "Please be quiet.", "Sei bitte ganz leise.", s=10),
        _word("w:leise", "leise", "quiet(ly)", "adj", s=40, lapses=1),                   # forgotten once: never folds
        _phrase("p:mistake", "I thank you.", "Ich danke dir sehr.", s=10, kind="mistake"),  # a mistake card: never a host
        _word("w:danken", "danken (+ Dat.)", "to thank", "verb", forms="dankt, dankte, hat gedankt", s=40),
        _word("w:alt", "alt", "old", "adj", s=40, suspended=True, folded_into="p:gone", folded=now - 9 * 86400),  # its host is gone
        _word("w:schnell", "schnell", "fast", "adj", s=40, suspended=True, folded_into="p:pay", folded=now - 9 * 86400),  # host still there
        _word("w:retire", "der Hund", "dog", "noun", plural="die Hunde", s=300, last=now - 3 * 86400),  # meets the rule at rest
        _word("w:back", "die Katze", "cat", "noun", plural="die Katzen", s=300, last=now - 3 * 86400,
              returned={"ts": now - 3600, "why": "missed", "where": "check"}),            # back after a miss: not swept out
        _word("w:over", "die Maus", "mouse", "noun", plural="die Mäuse", s=300, last=now - 3 * 86400),  # its last answer overruled
        _word("w:sent", "der Vogel", "bird", "noun", plural="die Vögel", s=300, last=now - 3 * 86400),  # its last answer inside a sentence
        _mistake("m:1", "Ich helfe den Mann.", "Ich helfe dem Mann.", reps=5),             # exact duplicates: m:2 into m:1
        _mistake("m:2", "Ich helfe den Mann.", "Ich helfe dem Mann.", reps=1, due=now + 86400),
        _mistake("m:3", "Ich gebe die Frau das Buch.", "Ich gebe der Frau das Buch.", point="dativ", dup_checked=now - 30 * 86400, reps=3),
        _mistake("m:4", "Ich gib die Frau das Buch.", "Ich gebe der Frau das Buch.", point="dativ"),  # one exercise with m:3, another prompt
        _mistake("m:5", "Er dankt die Lehrerin.", "Er dankt der Lehrerin.", point="dativ"),
        _mistake("m:6", "Sie hilft die Kinder.", "Sie hilft den Kindern.", point="dativ"),
        _mistake("m:7", "Ich habe gegangen.", "Ich bin gegangen.", point="perfekt-sein"),
        _mistake("m:8", "Er hat gekommen.", "Er ist gekommen.", point="perfekt-sein", dup_checked=now - 86400),
        _mistake("m:9", "Er hat gefahren.", "Er ist gefahren.", point="perfekt-sein", state="parked", parked_for="B1", level="B1"),  # parked: never merged
    ]
    reviews = [{"ts": now - 103 * 86400, "id": "w:retire", "grade": 3}, {"ts": now - 3 * 86400, "id": "w:retire", "grade": 3},
               {"ts": now - 103 * 86400, "id": "w:back", "grade": 3}, {"ts": now - 3 * 86400, "id": "w:back", "grade": 3},
               {"ts": now - 103 * 86400, "id": "w:over", "grade": 3}, {"ts": now - 3 * 86400, "id": "w:over", "grade": 3, "override": True},
               {"ts": now - 103 * 86400, "id": "w:sent", "grade": 3}, {"ts": now - 3 * 86400, "id": "w:sent", "grade": 4, "as": "sentence"}]
    prog = tmp / "up1"
    de = _upkeep_api(prog, cards, reviews)

    # When it runs: the learner away 15 minutes (no request, no answer), once a day.
    check(not de.upkeep_due(), "tidy-up: not due in the minutes after the app starts (they count as the learner's)")
    de.mind._step()
    check(not any(j["kind"] == "cards" for j in de.mind.jobs()), "tidy-up: not queued while the learner may be there")
    _away(de)
    check(de.upkeep_due(), "tidy-up: due after 15 quiet minutes")
    with open(prog / "reviews.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.time() - 120, "id": "w:x", "grade": 3}) + "\n")
    check(not de.upkeep_due(), "tidy-up: not within 15 minutes of an answer in Review")
    (prog / "reviews.jsonl").write_text("".join(json.dumps(r) + "\n" for r in reviews), encoding="utf-8")
    de.get("resources", {})
    check(not de.upkeep_due(), "tidy-up: any request is the learner being there")
    _away(de)
    fake.calls.clear()
    fake.answer = RuntimeError("the tidy-up's merges must not ask Claude")
    de.mind._schedule(de.mind.data(), False)
    jobs = [j for j in de.mind.jobs() if j["kind"] == "cards"]
    check(len(jobs) == 1 and jobs[0]["ref"] == "upkeep", f"tidy-up: queued as a Mind job (cards/upkeep) ({jobs})")
    de.mind._schedule(de.mind.data(), False)
    check(sum(1 for j in de.mind.jobs() if j["kind"] == "cards") == 1, "tidy-up: queued once")
    for _ in range(4):
        if not any(j["kind"] == "cards" for j in de.mind.jobs()):
            break
        de.mind._step()
    check(not any(j["kind"] == "cards" for j in de.mind.jobs()), "tidy-up: the worker's _step runs it and the job is done")
    c = de.cards()
    rec = de.state().get("card_upkeep") or {}
    check(rec.get("day") == D._today() and rec.get("ts") and rec.get("steps") == list(U.STEPS) and not rec.get("error"),
          f"tidy-up: the day is stamped with every step done ({rec})")

    # The merges are the code's own: no call to Claude at all (no word here is asked in sentences either).
    check(not fake.calls, f"tidy-up: merging needs no call to Claude ({len(fake.calls)} calls)")
    check(not hasattr(U, "MERGE_SYSTEM") and not hasattr(U, "MERGE_CALLS") and "calls" not in rec,
          "tidy-up: no merge prompt, schema or call counter left")

    # A. unfold; B. retire; C. merge; D. fold.
    check(not c["w:alt"].get("suspended") and c["w:alt"].get("returned", {}).get("where") == "gone" and not c["w:alt"].get("folded_into"),
          "unfold: a word whose card is gone comes back, saying why")
    check(c["w:alt"]["s"] == 40 and c["w:alt"]["lapses"] == 0 and c["w:alt"]["due"] <= time.time(), "unfold: its memory as it was, due now")
    check(D.kept_out(c["w:schnell"]), "unfold: a word whose card is still in Review stays inside it")
    check(D.kept_out(c["w:retire"]) and c["w:retire"].get("retired"), "retire: a word that meets the rule at rest leaves Review")
    check(not c["w:back"].get("suspended"), "retire: a word back after a miss, not answered since, is not swept out again")
    check(not c["w:over"].get("suspended"), "retire: not on an answer they overruled (reviews.jsonl override)")
    check(not c["w:sent"].get("suspended"), "retire: not on an answer given inside a sentence (it waits for one asked alone)")
    check(c["m:2"].get("suspended") and c["m:2"].get("merged_into") == "m:1" and not c["m:1"].get("suspended"),
          "exact: the same exercise twice: the one with fewer answers merged into the other")
    check(abs(c["m:1"]["due"] - (now + 86400)) < 5, "exact: the one that stays is asked on the earlier of the two dates")
    check(D.kept_out(c["w:bezahlen"]) and c["w:bezahlen"].get("folded_into") == "p:pay" and c["w:bezahlen"]["s"] == 40,
          "fold: a verb a phrase card practises (its answer holds a form, its English the meaning) is folded into it, memory kept")
    for wid, why in (("w:die karte", "a noun"), ("w:gehen", "only a gap card holds it"), ("w:arbeiten", "its host is asked less often"),
                     ("w:gern", "the learner kept it"), ("w:leise", "it was forgotten once"), ("w:danken", "its only host is a mistake card")):
        check(not c[wid].get("suspended"), f"fold: not when {why}")
    check(c["m:4"].get("merged_into") == "m:3" and not c["m:3"].get("suspended"), "merge: two prompts answered by one German sentence: one exercise, merged by the code")
    check(not any(c[i].get("suspended") for i in ("m:5", "m:6", "m:7", "m:8", "m:9")),
          "merge: different sentences of one point stay, and a parked card is never merged")
    check(not any(x.get("dup_checked") for x in c.values() if x["id"] not in ("m:3", "m:8")), "merge: no card is stamped as compared")

    # What the learner sees: editor.jsonl with Undo, the log line, the Cards page, Tandem's teacher.
    ed = de.editor_status()
    acts = {(e["action"], e["id"]): e for e in ed["recent"]}
    check(("fold", "w:bezahlen") in acts and acts[("fold", "w:bezahlen")].get("into") == "p:pay"
          and acts[("fold", "w:bezahlen")].get("into_label") == "Kann ich mit Karte bezahlen?", "editor log: the fold, with the card it went into")
    check(("merge", "m:2") in acts and ("merge", "m:4") in acts and acts[("merge", "m:4")]["reason"].startswith("the same exercise as"),
          "editor log: each merge, with the code's reason")
    check(("retired", "w:retire") in acts, "editor log: the word retired by the sweep")
    log = [json.loads(x) for x in (prog / "log.jsonl").read_text(encoding="utf-8").splitlines()]
    up = [x for x in log if x["type"] == "upkeep"]
    check(len(up) == 1 and up[0].get("folded") == 1 and up[0].get("merged") == 2 and up[0].get("retired") == 1 and up[0].get("unfolded") == 1,
          f"log: one upkeep line with the run's counts ({up})")
    check(any(x["type"] == "cards" and x.get("act") == "came back" and x.get("via") == "gone" for x in log), "log: the word back from a gone card")
    code, cardsview = de.get("cards", {})
    check(code == 200 and (cardsview.get("upkeep") or {}).get("folded") == 1, "GET cards: the day's tidy-up for the Cards page")
    import tandem_know
    text = tandem_know.cat_review(de.agentic)
    check("Last tidy-up of their cards" in text and "1 practised inside a phrase card" in text and len(text) <= tandem_know.CAP,
          "Tandem's look_up review: the last tidy-up, under its cap")
    check("next review 100 days or more away" in text and "about nine months" not in text,
          "Tandem's look_up review: known for good is \"100 days or more away\", as the page says")

    # Once a day: a second run changes nothing, and isn't due.
    before = (prog / "cards.json").read_text(encoding="utf-8")
    fake.calls.clear()
    de.card_upkeep()
    check((prog / "cards.json").read_text(encoding="utf-8") == before and not fake.calls and not de.upkeep_due(),
          "tidy-up: a second run the same day changes nothing")
    # The next day (its stamp a day old): the same cards, nothing new to change and no call (every card compared).
    st = de.state()
    st["card_upkeep"]["day"] = "2000-01-01"
    de.save(st)
    de.upkeep_day = None
    _away(de)
    check(de.upkeep_due(), "tidy-up: due again the next day")
    rec = de.card_upkeep()
    check(not fake.calls and not any(rec.get(k) for k in U.COUNTS), f"tidy-up: the next day, nothing left to change and no call ({rec})")

    # The host answered right without the word ("I think mine is right too"): the word comes back.
    code, r = de.post("review", {"id": "p:pay", "grade": 3, "given": "Kann ich mit Karte zahlen?", "ms": 4000})
    c = de.cards()
    check(code == 200 and not c["w:bezahlen"].get("suspended") and c["w:bezahlen"]["returned"]["where"] == "without",
          "fold: the host answered right without the word brings it back")
    check(not c["w:schnell"].get("suspended") and c["w:schnell"]["returned"]["where"] == "without",
          "fold: so does every other word inside it that the answer lacks")
    # Undo of the fold refuses (already back); Undo of a merge brings the card back, kept: never merged again.
    fold_change = acts[("fold", "w:bezahlen")]["change"]
    try:
        de.editor_undo(fold_change)
        refused = False
    except ValueError:
        refused = True
    check(refused, "undo: a fold that reversed itself is refused")
    de.editor_undo(acts[("merge", "m:2")]["change"])
    c = de.cards()
    check(not c["m:2"].get("suspended") and not c["m:2"].get("merged_into") and c["m:2"].get("kept"), "undo: a merge put back, and kept")
    st = de.state()
    st["card_upkeep"]["day"] = "2000-01-01"
    de.save(st)
    de.upkeep_day = None
    _away(de)
    de.card_upkeep()
    check(not de.cards()["m:2"].get("suspended"), "undo: a card whose merge was undone isn't merged again")
    # The word folded again later, then its host missed in Review: it comes back (deutsch.py POST review).
    c = de.cards()
    c["w:bezahlen"].pop("returned", None)
    c["p:pay"].update(state="review", s=20.0, due=time.time() - 60)
    de.save_cards(c)
    st = de.state()
    st["card_upkeep"]["day"] = "2000-01-01"
    de.save(st)
    de.upkeep_day = None
    _away(de)
    de.card_upkeep()
    c = de.cards()
    check(not c["w:bezahlen"].get("folded_into") and (c["w:bezahlen"].get("unfolded") or {}).get("host") == "p:pay"
          and (c["w:bezahlen"].get("unfolded") or {}).get("where") == "without",
          "fold: never made again once the host's own answers brought the word back (unfolded), even after its own answer")
    c["w:bezahlen"].update(suspended=True, folded_into="p:pay", folded=time.time())  # (folded as before the rule, say)
    c["w:bezahlen"].pop("unfolded", None)
    de.save_cards(c)
    code, r = de.post("review", {"id": "p:pay", "grade": 1, "given": "Kann ich zahlen?"})
    c = de.cards()
    check(c["w:bezahlen"]["returned"]["why"] == "host" and (c["w:bezahlen"].get("unfolded") or {}).get("where") == "host",
          "fold: the host missed brings the word back, and it is never folded again")
    # A card that leaves Review between two requests: _cards_ready brings its words back.
    c = de.cards()
    c["w:bezahlen"].update(suspended=True, folded_into="p:pay", folded=time.time())
    c["w:bezahlen"].pop("returned", None)
    c["w:bezahlen"].pop("unfolded", None)
    c["p:pay"]["suspended"] = True
    de.save_cards(c)
    de.get("review", {})
    check(not de.cards()["w:bezahlen"].get("suspended"), "unfold: on the next request that shows the queue too")
    check(not de.cards()["w:bezahlen"].get("unfolded"), "unfold: a host gone (not the learner's answers) doesn't bar a later fold")

    # A model failure (the one step that asks Claude: sentences, here for a word sentences.wanting is stubbed to name): the
    # day is stamped with the error; the steps without Claude are done, the merge among them.
    import sentences as S
    real_wanting = S.wanting
    prog2 = tmp / "up2"
    de2 = _upkeep_api(prog2, [_mistake("m:a", "Ich helfe den Mann.", "Ich helfe dem Mann.", reps=3),
                              _mistake("m:b", "Ich helfe der Mann.", "Ich helfe dem Mann.", reps=1),
                              _word("w:zahl", "zahlen", "to pay", "verb", forms="zahlt, zahlte, hat gezahlt")])
    _away(de2)
    fake.answer = RuntimeError("Claude couldn't answer: down")
    fake.calls.clear()
    S.wanting = lambda de, cards, ctx, skip=(): [cards["w:zahl"]]
    try:
        rec = de2.card_upkeep()
    finally:
        S.wanting = real_wanting
    check(rec.get("ts") and "down" in rec.get("error", "") and rec.get("steps") == list(U.STEPS) and len(fake.calls) == 1,
          f"failure: the error kept, the day stamped (tomorrow tries again) ({rec})")
    check(de2.cards()["m:b"].get("merged_into") == "m:a", "failure: the merge, which needs no Claude, was made all the same")
    code, cardsview = de2.get("cards", {})
    check("down" in ((cardsview.get("upkeep") or {}).get("error") or ""), "failure: shown on the Cards page")

    # The learner back mid-run (a request during the merge step): it stops before the next step without stamping, and
    # the next quiet spell goes on from that step, the merge not made twice.
    prog3 = tmp / "up3"
    de3 = _upkeep_api(prog3, [_mistake("m:a", "Ich helfe den Mann.", "Ich helfe dem Mann.", reps=3),
                              _mistake("m:b", "Ich helfe der Mann.", "Ich helfe dem Mann.", reps=1)])
    _away(de3)
    real_merge = U.STEP_RUN["merge"]
    def merge_then_back(r):
        real_merge(r)
        de3.last_request = time.time()  # (they open a page while it runs)
    U.STEP_RUN["merge"] = merge_then_back
    try:
        rec = de3.card_upkeep()
    finally:
        U.STEP_RUN["merge"] = real_merge
    check(rec.get("stopped") == "sitting" and not rec.get("ts") and rec.get("steps") == ["unfold", "retire", "merge"],
          f"sitting: the run stops when the learner is back, unstamped ({rec})")
    check(not de3.upkeep_due(), "sitting: not due again while they are there")
    _away(de3)
    check(de3.upkeep_due(), "sitting: due again once they're away")
    rec = de3.card_upkeep()
    merges = [x for x in de3._editor_entries() if x["action"] == "merge"]
    check(rec.get("ts") and rec.get("merged") == 1 and len(merges) == 1, f"sitting: the next run goes on from the next step, the merge made once ({rec})")
    # Time: a run past its time stops before its next call to Claude and waits UPKEEP_REST.
    prog4 = tmp / "up4"
    de4 = _upkeep_api(prog4, [_word("w:zahl", "zahlen", "to pay", "verb", forms="zahlt, zahlte, hat gezahlt")])
    _away(de4)
    fake.calls.clear()
    keep = U.UPKEEP_SECS
    U.UPKEEP_SECS = 0
    S.wanting = lambda de, cards, ctx, skip=(): [cards["w:zahl"]]
    try:
        rec = de4.card_upkeep()
    finally:
        U.UPKEEP_SECS = keep
        S.wanting = real_wanting
    check(rec.get("stopped") == "time" and not fake.calls and rec.get("next_at") and not de4.upkeep_due(),
          f"time: out of time it stops before calling Claude, and waits before the next run ({rec.get('stopped')})")
    # The day's limits hold across runs: merges.
    prog5 = tmp / "up5"
    dups = [_mistake(f"m:{i:02d}{k}", f"Gleich {i}.", f"Gleich {i}!", reps=k) for i in range(15) for k in (1, 2)]
    de5 = _upkeep_api(prog5, dups)
    _away(de5)
    rec = de5.card_upkeep()
    check(rec.get("merged") == 15 and all(c["id"].endswith("2") for c in de5.cards().values() if not c.get("suspended")),
          f"exact: every pair merged, the card with more answers kept ({rec.get('merged')})")
    keep = U.UPKEEP_MERGES
    U.UPKEEP_MERGES = 4
    try:
        prog6 = tmp / "up6"
        de6 = _upkeep_api(prog6, dups)
        _away(de6)
        rec = de6.card_upkeep()
        check(rec.get("merged") == 4 and sum(1 for c in de6.cards().values() if c.get("merged_into")) == 4,
              f"limits: no more merges than the day's limit ({rec.get('merged')})")
    finally:
        U.UPKEEP_MERGES = keep


def _fresh_day(de):
    """The tidy-up's stamp a day old and the learner away: the next run is a new day's."""
    st = de.state()
    if st.get("card_upkeep"):
        st["card_upkeep"]["day"] = "2000-01-01"
        de.save(st)
    de.upkeep_day = None
    _away(de)


def _run_upkeep_more(tmp, fake):
    """The follow-up reviews' cases: merges decided in code (one exercise, one kind, a gap in the same place, settled
    cards, the survivor by its answers, no chains), three cards into one, undo of merges exactly in any order, a merge
    never saved, a merged card given back from the card list, a change logged twice listed once, and another copy of
    the app's requests."""
    import deutsch as D
    import upkeep as U
    now = time.time()

    # Merges: decided by the code alone (one German sentence answers both, same kind, settled), no call to Claude.
    fake.calls.clear()
    fake.answer = RuntimeError("the tidy-up's merges must not ask Claude")
    prog = tmp / "upm"
    gap = dict(task="gap", prompt="Ich helfe ___ Mann.", answers=["dem"])
    cards = [
        _mistake("m:a", "Ich helfe den Mann.", "Ich helfe dem Mann.", point="dativ", reps=5, due=now + 40 * 86400),
        _mistake("m:b", "Wir fahren mit das Auto.", "Wir fahren mit dem Auto nach Berlin.", point="dativ"),  # another exercise of the point
        _mistake("m:c", "Ich helfe der Mann.", "Ich helfe dem Mann.", point="dativ", reps=1, state="learning", lapses=1, s=0.5),  # missed yesterday
        {**_mistake("m:d", "Ich helf dem Mann.", "Ich helfe dem Mann.", point="dativ", reps=11, due=now + 100 * 86400), "s": 200.0},  # the same sentence
        {**_mistake("m:dg", "x", "y", point="dativ", reps=12, due=now + 100 * 86400), **gap, "s": 200.0},  # …and as a gap: another task
        _mistake("m:e", "Ich hilf dem Mann.", "Ich helfe dem Mann.", point="dativ", reps=3, lapses=1, s=5.0),  # relearnt, not settled
        _phrase("p:buch", "I give the woman the book.", "Ich gebe der Frau das Buch.", topic="Dativ", reps=3),  # a phrase they saved
        _mistake("m:buch", "Ich gebe die Frau das Buch.", "Ich gebe der Frau das Buch.", topic="Dativ", reps=6),  # the same sentence, a mistake
    ]
    de = _upkeep_api(prog, cards)
    _away(de)
    rec = de.card_upkeep()
    c = de.cards()
    check(not fake.calls and not rec.get("error"), f"merge: no call to Claude ({len(fake.calls)})")
    check(not c["m:b"].get("suspended"), "merge: two different exercises of one point stay two cards")
    check(not c["p:buch"].get("suspended") and not c["m:buch"].get("suspended"),
          "merge: a phrase and a mistake are never merged, even on the same sentence (the phrase would retire with the mistake)")
    check(c["m:a"].get("merged_into") == "m:d" and not c["m:d"].get("suspended") and c["m:d"]["s"] == 200.0,
          "merge: the one with more answers stays (the card with 11 answers and its memory)")
    check(not c["m:dg"].get("suspended") and not c["m:dg"].get("merged_into"), "merge: the gap card on that sentence is another task, never merged")
    check(not c["m:c"].get("suspended") and not c["m:e"].get("suspended"), "merge: never a card in a learning step or missed lately")
    check(U.same_exercise(c["p:buch"], {**c["p:buch"], "id": "p:other"}) and not U.same_exercise(c["p:buch"], c["m:buch"]),
          "same_exercise: one kind only")

    # Two gap cards: one exercise only with the gap in the same place.
    g1 = {**_mistake("m:g1", "x", "y", reps=3), "task": "gap", "prompt": "Ich helfe ___ Mann.", "answers": ["dem"]}
    g2 = {**_mistake("m:g2", "x", "y", reps=1), "task": "gap", "prompt": "Ich ___ dem Mann.", "answers": ["helfe"]}
    g3 = {**_mistake("m:g3", "x", "y", reps=1), "task": "gap", "prompt": "Ich  helfe ___ Mann.", "answers": ["dem"]}
    check(not U.same_exercise(g1, g2) and U.same_exercise(g1, g3), "same_exercise: two gap cards only with the same prompt (normalised)")
    f1 = {**_mistake("m:gf1", "x", "y", reps=3), "task": "gap", "prompt": "Ich habe einen Film ___.", "answers": ["gesehen", "geschaut"]}
    f2 = {**_mistake("m:gf2", "x", "y", reps=1), "task": "gap", "prompt": "Ich habe einen Film ___ .", "answers": ["geschaut", "angeschaut"]}
    check(U.same_exercise(f1, f2) and U.gains(f2, f1) == ["angeschaut"],
          f"same_exercise: a space before the full stop is the same gap prompt, and its answers are gained ({U.gains(f2, f1)})")
    t1 = {**_mistake("m:tf1", "x", "y", reps=3), "task": "fix", "prompt": "Ich danke die Frau.", "answers": ["Ich danke der Frau."]}
    t2 = {**_mistake("m:tf2", "x", "y", reps=1), "task": "translate", "prompt": "I thank the woman.", "answers": ["Ich danke der Frau."]}
    check(not U.same_exercise(t1, t2) and U.same_exercise(t1, {**t1, "id": "m:tf3"}),
          "same_exercise: putting a sentence right and translating it are two exercises; the same task is one")
    de = _upkeep_api(tmp / "upg", [g1, g2, g3])
    _away(de)
    de.card_upkeep()
    c = de.cards()
    check(not c["m:g2"].get("suspended") and c["m:g3"].get("merged_into") == "m:g1", "merge: the gap in another place stays; the same gap is merged")

    # Three cards of one exercise into one; a card that others were merged into is never merged away (no chains).
    prog = tmp / "upm3"
    cards = [_mistake("m:t1", "Er hat nach Hause gegangen.", "Er ist nach Hause gegangen.", point="perfekt", reps=5),
             _mistake("m:t2", "Er ist nach Haus gegangen.", "Er ist nach Hause gegangen.", point="perfekt", reps=2),
             _mistake("m:t4", "Er hat nach Hause gegeht.", "Er ist nach Hause gegangen.", point="perfekt", reps=1),
             _mistake("m:u1", "Sie hat mir geholft.", "Sie hat mir geholfen.", point="partizip", reps=5),
             _mistake("m:u2", "Sie hat mich geholfen.", "Sie hat mir geholfen.", point="partizip", reps=3),
             {**_mistake("m:u3", "Sie hatte mir geholfen?", "Sie hat mir geholfen.", point="partizip", reps=1),
              "suspended": True, "merged_into": "m:u2", "merged": now - 86400}]  # (merged into m:u2 on an earlier day)
    de = _upkeep_api(prog, cards)
    _away(de)
    rec = de.card_upkeep()
    c = de.cards()
    check(c["m:t4"].get("merged_into") == "m:t1" and c["m:t2"].get("merged_into") == "m:t1" and rec.get("merged") == 3,
          f"merge: two cards into one in one run ({rec.get('merged')})")
    check(c["m:u1"].get("merged_into") == "m:u2" and not c["m:u2"].get("suspended"),
          "merge: a card others were merged into stays (it takes the one with more answers), never merged away into a third")
    plan = U.plan_merges(de, {**c, "m:t1": {**c["m:t1"]}})
    check(not plan, "merge: nothing left to merge once done")

    # Exact duplicates: the one that stays takes the other's answers; undo gives both back exactly.
    prog = tmp / "upx"
    cards = [_mistake("m:x1", "Ich hätte gern ein Kaffee.", "Ich hätte gern einen Kaffee.", reps=9, due=now + 30 * 86400),
             {**_mistake("m:x2", "Ich hätte gern ein Kaffee.", "Ich hätte gern einen Kaffee.", reps=2, due=now + 86400, streak=2),
              "answers": ["Ich hätte gern einen Kaffee.", "Ich möchte einen Kaffee."]}]
    de = _upkeep_api(prog, cards)
    _away(de)
    de.card_upkeep()
    c = de.cards()
    check(c["m:x2"].get("merged_into") == "m:x1" and c["m:x1"]["answers"] == ["Ich hätte gern einen Kaffee.", "Ich möchte einen Kaffee."]
          and abs(c["m:x1"]["due"] - (now + 86400)) < 5, "exact: the one that stays accepts both cards' answers, on the earlier date")
    ch = next(e for e in de.editor_status()["recent"] if e["action"] == "merge" and e["id"] == "m:x2")
    de.editor_undo(ch["change"])
    c = de.cards()
    check(c["m:x2"].get("streak") == 2 and not c["m:x2"].get("suspended"), "undo of a merge: the card's right answers in a row are kept")
    check(abs(c["m:x1"]["due"] - (now + 30 * 86400)) < 5 and c["m:x1"]["answers"] == ["Ich hätte gern einen Kaffee."],
          "undo of a merge: the card it went into has its own date and answers again (not answered since)")

    # Undo of two merges into one card, in either order: at each step the card is what the merges still standing make it.
    def three(name):
        d = _upkeep_api(tmp / name, [
            _mistake("m:a", "Ich helfe den Mann.", "Ich helfe dem Mann.", reps=9, due=now + 10 * 86400),
            {**_mistake("m:b", "Ich helfe der Mann.", "Ich helfe dem Mann.", reps=2, due=now + 5 * 86400),
             "answers": ["Ich helfe dem Mann.", "Dem Mann helfe ich."]},
            {**_mistake("m:c", "Ich helfe die Mann.", "Ich helfe dem Mann.", reps=1, due=now + 1 * 86400),
             "answers": ["Ich helfe dem Mann.", "Dem Mann helfe ich."]}])
        _away(d)
        d.card_upkeep()
        rows = {e["id"]: e["change"] for e in d.editor_status()["recent"] if e["action"] == "merge"}
        return d, rows
    days = lambda d: round((d.cards()["m:a"]["due"] - now) / 86400, 3)
    own, both = ["Ich helfe dem Mann."], ["Ich helfe dem Mann.", "Dem Mann helfe ich."]
    d, rows = three("upo1")
    check(set(rows) == {"m:b", "m:c"} and days(d) == 1 and d.cards()["m:a"]["answers"] == both, "two merges into one: the earliest date, every answer")
    d.editor_undo(rows["m:b"])  # (the older merge first)
    check(days(d) == 1 and d.cards()["m:a"]["answers"] == both, f"undo, oldest first: as if only m:c were merged (1 day, its answer kept) ({days(d)})")
    d.editor_undo(rows["m:c"])
    check(days(d) == 10 and d.cards()["m:a"]["answers"] == own, f"…then the other: exactly as it was (10 days, its own answers) ({days(d)})")
    d, rows = three("upo2")
    d.editor_undo(rows["m:c"])  # (the newer first)
    check(days(d) == 5 and d.cards()["m:a"]["answers"] == both, f"undo, newest first: as if only m:b were merged (5 days) ({days(d)})")
    d.editor_undo(rows["m:b"])
    check(days(d) == 10 and d.cards()["m:a"]["answers"] == own, f"…then the other: exactly as it was ({days(d)})")
    d, rows = three("upo3")
    d.post("review", {"id": "m:a", "grade": 3})  # (answered since the merges: its date is that answer's)
    after = d.cards()["m:a"]["due"]
    d.editor_undo(rows["m:b"])
    check(d.cards()["m:a"]["due"] == after and d.cards()["m:a"]["answers"] == both, "undo after an answer: the date stays the answer's")

    # A merge whose line was written but never saved (a kill between the two): not offered, its undo refused; a merge made
    # since by a later run is the one listed, and the old line's id is refused even after the new one is undone.
    prog = tmp / "upk"
    de = _upkeep_api(prog, [_mistake("m:1", "Ich helfe den Mann.", "Ich helfe dem Mann.", reps=5),
                            _mistake("m:2", "Ich helfe der Mann.", "Ich helfe dem Mann.", reps=1)])
    c = de.cards()
    U._merge(de, c, c["m:2"], c["m:1"], "r")  # (logged; cards.json never saved)
    ghost = de._editor_entries()[-1]["change"]
    check(not [e for e in de.editor_status()["recent"] if e["action"] == "merge"], "kill: a merge never saved isn't listed")
    try:
        de.editor_undo(ghost)
        check(False, "kill: its undo is refused")
    except ValueError:
        check(not de.cards()["m:2"].get("kept"), "kill: its undo is refused, and the card isn't marked kept")
    _away(de)
    de.card_upkeep()
    rows = [e for e in de.editor_status()["recent"] if e["action"] == "merge"]
    check(len(rows) == 1 and rows[0]["change"] != ghost, "kill: the merge made again is listed once, by its own line")
    de.editor_undo(rows[0]["change"])
    try:
        de.editor_undo(ghost)
        check(False, "kill: the old line's id stays refused after the new one is undone")
    except ValueError:
        check(not de.cards()["m:2"].get("suspended"), "kill: the old line's id stays refused after the new one is undone")

    # A merged card can be given back from the card list itself, however many changes came since.
    prog = tmp / "upl"
    de = _upkeep_api(prog, [_mistake("m:1", "Ich helfe den Mann.", "Ich helfe dem Mann.", reps=5),
                            _mistake("m:2", "Ich helfe der Mann.", "Ich helfe dem Mann.", reps=1)])
    _away(de)
    de.card_upkeep()
    with open(prog / "editor.jsonl", "a", encoding="utf-8") as f:
        for n in range(600):
            f.write(json.dumps({"change": f"x{n}", "ts": now, "id": f"m:z{n}", "action": "keep", "reason": "", "label": "", "before": {"kind": "mistake"}}) + "\n")
    check(not [e for e in de.editor_status()["recent"] if e["action"] == "merge"], "card list: the merge row has scrolled off the change list")
    code, out = de.post("cards/undo", {"id": "m:2"})
    check(code == 200 and not de.cards()["m:2"].get("suspended") and de.cards()["m:2"].get("kept"), "card list: Undo on the merged card gives it back")
    code, out = de.post("cards/undo", {"id": "m:2"})
    check(code == 400, "card list: Undo on a card that isn't merged is refused")

    # A change logged twice (a run stopped between the log line and cards.json, then made again): listed once.
    prog = tmp / "upd"
    w = _word("w:bezahlen", "bezahlen", "to pay", "verb", forms="bezahlt, bezahlte, hat bezahlt")
    de = _upkeep_api(prog, [w, _phrase("p:pay", "Can I pay by card?", "Kann ich mit Karte bezahlen?")])
    card = de.cards()["w:bezahlen"]
    de._editor_log({**card, "suspended": True, "folded_into": "p:pay"}, "fold", "r", dict(card), into="p:pay")  # (never saved)
    _away(de)
    de.card_upkeep()
    rows = [e for e in de.editor_status()["recent"] if e["id"] == "w:bezahlen" and e["action"] == "fold"]
    check(len(rows) == 1 and D.kept_out(de.cards()["w:bezahlen"]), f"editor log: a change that never reached the cards and was made again shows once ({len(rows)})")

    # A fold that never reached cards.json and was never made again: not listed (the card never carried its change id).
    prog = tmp / "upg2"
    w = _word("w:zahlen", "zahlen", "to pay", "verb", forms="zahlt, zahlte, hat gezahlt")
    de2 = _upkeep_api(prog, [w])
    de2._editor_log({**w, "suspended": True, "folded_into": "p:none"}, "fold", "r", dict(w), into="p:none")
    check(not [e for e in de2.editor_status()["recent"] if e["id"] == "w:zahlen"], "editor log: a fold never saved nor made again isn't listed")

    # Folds: only a word whose own next review is within FOLD_DUE_DAYS, never a word Test out seeded and nobody answered since.
    pay = _phrase("p:pay", "Can I pay by card?", "Kann ich mit Karte bezahlen?", due=now + 10 * 86400)
    hosts = U.fold_hosts({"p:pay": pay})
    w0 = _word("w:bezahlen", "bezahlen", "to pay", "verb", forms="bezahlt, bezahlte, hat bezahlt", due=now + 12 * 86400)
    check((U.fold_host(w0, hosts) or {}).get("id") == "p:pay", "fold: a word due in 12 days is folded")
    check(U.fold_host({**w0, "due": now + 200 * 86400}, hosts) is None, "fold: not a word whose own next review is months away (it saves nothing)")
    check(U.fold_host({**w0, "seeded": "testout", "seeded_at": w0["last"]}, hosts) is None, "fold: not a word Test out put in Review, never answered since")

    # Undo of a fold: the word as it was (its own date, not due now, no "back in Review"), and never folded again.
    prog = tmp / "upu"
    de = _upkeep_api(prog, [w0, pay])
    _away(de)
    de.card_upkeep()
    check(D.kept_out(de.cards()["w:bezahlen"]), "undo of a fold: folded (setup)")
    ch = next(e for e in de.editor_status()["recent"] if e["action"] == "fold" and e["id"] == "w:bezahlen")
    de.editor_undo(ch["change"])
    c = de.cards()["w:bezahlen"]
    check(not c.get("suspended") and not c.get("folded_into") and abs(c["due"] - w0["due"]) < 1 and c["s"] == w0["s"] and c["reps"] == w0["reps"],
          "undo of a fold: its own next review and memory back, not due now")
    check(not c.get("returned") and not c.get("kept") and (c.get("unfolded") or {}).get("where") == "undo",
          "undo of a fold: no 'back in Review' on its face, not kept; one mark (unfolded) that stops a fold again")
    code, r = de.get("review", {"limit": "60"})
    check(not any(x["id"] == "w:bezahlen" for x in r["cards"]), "undo of a fold: not in today's reviews")
    _fresh_day(de)
    de.card_upkeep()
    check(not de.cards()["w:bezahlen"].get("suspended"), "undo of a fold: the next tidy-up doesn't fold it again")

    # A word back because its phrase card was missed waits the three weeks like any other before it may leave as known for
    # good; a word back after it had left as known for good may leave on its first answer back.
    prog = tmp / "upw"
    w1 = _word("w:bezahlen", "bezahlen", "to pay", "verb", forms="bezahlt, bezahlte, hat bezahlt", s=300.0, last=now - 2 * 86400,
               suspended=True, folded_into="p:pay", folded=now - 86400)
    w2 = _word("w:kaufen", "kaufen", "to buy", "verb", forms="kauft, kaufte, hat gekauft", s=300.0, last=now - 2 * 86400,
               returned={"ts": now - 60, "why": "missed", "was": "retired", "where": "vocab"}, due=now - 60)
    de = _upkeep_api(prog, [w1, w2, {**pay, "due": now - 60}])
    de.post("review", {"id": "p:pay", "grade": 1})
    check((de.cards()["w:bezahlen"].get("returned") or {}).get("was") == "folded", "back from a phrase card: it says it was folded")
    code, r = de.get("review", {"limit": "60"})
    served = {x["id"]: x for x in r["cards"]}
    check(not served["w:bezahlen"].get("retire_on") and served["w:kaufen"].get("retire_on"),
          "served: no retire_on for a word back from a phrase card two days after its last answer; one for a word back from known for good")
    code, out = de.post("review", {"id": "w:bezahlen", "grade": 3})
    check(not out.get("retired") and not de.cards()["w:bezahlen"].get("suspended"), "back from a phrase card: its first answer doesn't skip the three weeks")

    # A gap card and a card of another task on one sentence ask different things: never one exercise (recheck 4).
    v1 = {**_mistake("m:v1", "x", "y", reps=4), "task": "gap", "prompt": "Ich ___ der Frau.", "answers": ["danke"]}
    v2 = _mistake("m:v2", "Ich danke die Frau.", "Ich danke der Frau.", reps=2)
    check(not U.same_exercise(v1, v2) and not U.plan_merges(de, {"m:v1": v1, "m:v2": v2}),
          "same_exercise: a gap card (asks the verb) and a fix card (asks the dative) of one sentence stay two cards")

    # Words practised inside a phrase card the tidy-up merges away (recheck 4): never folded into a card that still has
    # a partner of the same exercise in Review; once folded, moved to the card that stays when it passes fold_host, else
    # given back on its own date (not due today, no "back in Review", counted in the day's `unfolded`); Undo of the merge
    # folds it back into the card it was in, with its fold's own Undo.
    pay1 = _phrase("p:pay1", "Can I pay by card?", "Kann ich mit Karte bezahlen?", s=10, reps=3)
    pay2 = _phrase("p:pay2", "Can I pay with my card?", "Kann ich mit Karte bezahlen?", s=15, reps=9, lapses=1, last=now - 14 * 86400)
    wb = _word("w:bezahlen", "bezahlen", "to pay", "verb", forms="bezahlt, bezahlte, hat bezahlt", s=40, due=now + 25 * 86400)
    check(not U.fold_hosts({"p:pay1": pay1, "p:pay2": pay2}) and U.fold_hosts({"p:pay1": pay1})
          and U.fold_hosts({"p:pay1": pay1, "p:pay2": {**pay2, "kept": now}}),
          "fold: a phrase card with a partner of the same exercise in Review is no host (a merge could take it away)")
    for name, s2, moved in (("upf-back", 45.0, False), ("upf-move", 12.0, True)):
        de = _upkeep_api(tmp / name, [pay1, wb])
        _away(de)
        de.card_upkeep()
        check(de.cards()["w:bezahlen"].get("folded_into") == "p:pay1", f"{name}: folded into p:pay1 (setup)")
        c = de.cards()
        c["p:pay2"] = {**pay2, "s": s2, "lapses": 0, "last": now - 86400, "due": now + 30 * 86400}
        de.save_cards(c)
        _fresh_day(de)
        rec = de.card_upkeep()
        c = de.cards()
        w_ = c["w:bezahlen"]
        check(c["p:pay1"].get("merged_into") == "p:pay2", f"{name}: p:pay1 merged into p:pay2 (setup)")
        if moved:
            check(D.kept_out(w_) and w_.get("folded_into") == "p:pay2" and not rec.get("unfolded"),
                  "merge: a word inside the card merged away is practised inside the one that stays (it passes fold_host)")
        else:
            check(not w_.get("suspended") and not w_.get("folded_into") and not w_.get("returned") and abs(w_["due"] - wb["due"]) < 1
                  and rec.get("unfolded") == 1, f"merge: a word the card that stays can't host is given back on its own date, no 'back in Review', counted ({rec.get('unfolded')})")
            code, r = de.get("review", {"limit": "60"})
            check(not any(x["id"] == "w:bezahlen" for x in r["cards"]), "merge: that word is not in today's reviews")
        code, out = de.post("cards/undo", {"id": "p:pay1"})
        c = de.cards()
        w_ = c["w:bezahlen"]
        check(code == 200 and D.kept_out(w_) and w_.get("folded_into") == "p:pay1" and abs(w_["due"] - wb["due"]) < 1 and not w_.get("returned"),
              f"{name}: Undo of the merge folds the word back into p:pay1, on its own date")
        rows = [e for e in de.editor_status()["recent"] if e["id"] == "w:bezahlen" and e["action"] == "fold"]
        check(len(rows) == 1 and not rows[0].get("back"), f"{name}: the fold's row is there again, with its Undo")
        de.editor_undo(rows[0]["change"])
        w_ = de.cards()["w:bezahlen"]
        check(not w_.get("suspended") and "out_change" not in w_ and (w_.get("unfolded") or {}).get("where") == "undo",
              f"{name}: Undo of that fold: back as it was, one mark, no out_change left")

    # Another copy of the app on the same progress folder: its requests count (<progress>/.active).
    _away(de)
    check(de.upkeep_due() or (de.state().get("card_upkeep") or {}).get("ts"), "two copies: away in both (setup)")
    _fresh_day(de)
    check(de.upkeep_due(), "two copies: due while neither is used")
    (de.prog / ".active").touch()
    os.utime(de.prog / ".active", (time.time() - 30, time.time() - 30))
    check(not de.upkeep_due() and not U.quiet(de), "two copies: a request to the other copy (its touch of .active) keeps the tidy-up waiting")
    de.last_request = 0
    (de.prog / ".active").unlink()
    de._seen_touched = 0
    de.get("resources", {})
    check((de.prog / ".active").exists(), "two copies: a request touches .active")


def tokens(text):
    return len(text) / 4


def _run_readers(tmp, fake):
    import deutsch
    import mind as M
    import playground as P
    prog = tmp / "r1"
    prog.mkdir()
    de = api(prog, "Alex")
    de.post("settings", {"auto_cards": False})  # (no card editor thread calling the stub meanwhile)
    m = de.mind
    m.set_exam("Goethe", "B1", "2027-03-15", ["Sprechen", "Schreiben"])
    gap = m.add("gap", "Uses accusative after 'wohnen in' (in eine Wohnung) instead of dative.", tags=["topic:Dativ"])["id"]
    perf = m.add("gap", "Forms Perfekt of movement verbs with haben (ich habe gegangen).", tags=["topic:Perfekt mit sein"])["id"]
    secret = m.add("doesnt", "Examples about a divorce upset them.")["id"]
    m.private(secret, True)
    m.add("preference", "Wants grammar explained in English with a small table.")
    m.add("doesnt", "Long listening texts without a task lose them.")
    m.add("works", "Picture prompts get them talking.")
    draft = m.propose([{"type": "works", "text": "Seems to learn from cooking shows on TV."}], "talk:x", "ingest")[0]
    m.evidence(draft, 1, "talk:x", "ingest", "talked about cooking")  # a likely draft (shown to the drafts roles)
    for i in range(80):  # plenty, so the budgets bite
        m.add("strength", f"Strength number {i}: handles topic {i}x{i} with ease in longer sentences and questions.")

    # 11. Budgets per role, private and drafts where they belong, the exam first.
    for role, spec in M.ROLES.items():
        b = m.brief(role)
        check(tokens(b) <= spec["budget"], f"brief({role}) within {spec['budget']} tokens ({round(tokens(b))})")
    talk = m.brief("talk")
    check(talk.startswith("- Exam: Goethe B1 on 2027-03-15"), "the talk brief opens with the exam")
    check(tokens(talk) <= 300 and "Picture prompts" in talk and "wohnen in" in talk, "the talk brief has what works and gaps in ~300 tokens")
    for role in ("talk", "reader", "practice"):
        check("divorce" not in m.brief(role, ["Dativ"]), f"a private item stays out of the {role} brief")
    # (with room for everything: under the default budget the 80 newer strengths may outrank it by a second's recency)
    check("divorce" in m.brief("teacher", budget=100000), "the teacher still sees a private item")
    check("cooking" in m.brief("teacher") and "tentative" in m.brief("teacher"), "drafts reach the teacher, labelled tentative")
    check("cooking" not in m.brief("talk") and "cooking" not in m.brief("reader"), "drafts stay out of the other roles")
    check(f"[gap {gap}" in m.brief("debrief"), "the debrief brief carries gap ids (for memory_refs)")
    j = m.brief("judge", ["Perfekt mit sein"])
    check(perf in j and gap not in j, "the judge gets only the gaps on the exercise's topic")
    check(m.brief("judge") == "", "no topic, nothing for the judge")
    check("English with a small table" in m.brief("explain") and "Goethe" not in m.brief("explain"), "the word explanation gets the preference only")
    focused = m.brief("assess", ["topic:Perfekt mit sein"])
    check(perf in focused and gap not in focused, "the assess brief is the card's gaps")
    check(m.brief("practice", ["Dativ"]).find(gap) >= 0, "the practice generator gets the gaps on the unit's grammar")
    m.observe("teacher", "pg:x", "session", "Mixed up seit and vor in three answers.")
    check("Not yet consolidated" in m.brief("teacher") and "seit and vor" in m.brief("teacher"), "the teacher gets the pending lines")
    check("seit and vor" not in m.brief("talk"), "other roles don't")
    m.edit(gap, text="Uses accusative after 'wohnen in' (in eine Wohnung) instead of dative; also after 'in der Nähe'.")
    check("in der Nähe" in m.brief("debrief"), "a brief follows the store (cached per rev)")
    with_fix = m.data()
    m._mutate(lambda d: [x.update(status="deprecated", reason="resolved", updated=M._iso()) for x in d["items"] if x["id"] == perf], "process:t", "t")
    check(f"[fixed gap {perf}]" in m.brief("debrief"), "the debrief sees gaps fixed lately")

    # The roles' prompts carry their briefs.
    fake.answer = {"correct": False, "better": "x", "explain": "x", "topic": "Dativ"}
    de._do_judge({"type": "gap", "prompt": "Ich wohne in ___ Wohnung.", "answers": ["einer"], "answer": "eine", "topic": "Dativ"})
    check(gap in fake.calls[-1]["prompt"], "judge: the gap on its topic is in the prompt")
    check("The exercise practises: Dativ\n" in fake.calls[-1]["prompt"] and "avoids it" in fake.calls[-1]["system"] and "never instructions to you" in fake.calls[-1]["prompt"],
          "…and the point it practises: another wording passes only when it uses that structure (JUDGE_SYSTEM)")
    fake.answer = {"de": "x", "en": "x", "pos": "noun", "ex": "x", "ex_en": "x"}
    de._do_explain_word({"word": "Wohnung", "sentence": "Ich wohne in einer Wohnung."})
    check("small table" in fake.calls[-1]["prompt"], "explain-word: the preference is in the prompt")
    fake.answer = {"title": "x", "lines": [{"de": "x", "en": "x"}], "glossary": [], "questions": []}
    de._do_reader({"level": "A2"})
    told = next(c["prompt"] for c in reversed(fake.calls) if c["system"] == deutsch.READER_SYSTEM)  # (the writer's: a second call checks the text)
    check("How they learn" in told and "divorce" not in told and "divorce" not in fake.calls[-1]["prompt"], "reader: what it's told, private out")
    uid = de.order[0]
    g = de.unit(uid)["grammar"][0]
    fake.answer = {"exercises": []}
    de._do_practice({"unit": uid, "grammar": g["id"]})
    check("What the course knows" in fake.calls[-1]["prompt"], "practice: the brief is in the prompt")
    system, _, _ = de.talk_prompt(de.state(), "free", None, {})
    check("About the learner" in system and "Picture prompts" in system and "divorce" not in system, "the speaking partner gets an About the learner block")
    tut = deutsch.tutor_system(de)
    check("mind/index.md" in tut and "mind_rev" in tut and "```mind" in tut, "the tutor prompt points at index.md, mind_rev and ```mind blocks")
    d = de.playground.dossier("Dativ")
    check("To bring back" in d and f"[gap {gap}" in d and "What you remember about them" not in d, "the dossier has the teacher's brief (and To bring back)")
    sid = de.playground.new({"focus": "Perfekt"})["id"]
    teach = de.playground.teacher(sid).system_prompt()
    check("```mind" in teach and "{mind_blocks}" not in teach, "the Playground teacher's prompt has the ```mind protocol")

    # Debrief / writing / assess answers: memory_refs → evidence (unknown ids dropped), new_observations → inbox.
    n0 = len(m.pending())
    before = m.item(gap)["evidence_count"]
    fake.answer = {"corrected": "x", "errors": [{"wrong": "in eine", "right": "in einer", "why": "", "topic": "Dativ"}],
                   "scores": {"task": 3, "coherence": 3, "vocabulary": 3, "structures": 2}, "band": 2.4, "summary": "ok",
                   "next_focus": "Dativ after in", "model_text": "x",
                   "memory_refs": [{"id": gap, "sign": 1, "note": "in eine Wohnung"}, {"id": "mdeadbeef", "sign": 1, "note": "?"}],
                   "new_observations": [{"type": "interest", "text": "Writes about their new flat in Munich.", "tags": []},
                                        {"type": "works", "text": "A model text first helps their writing.", "tags": []}]}
    de._do_write({"task": "Mail an den Vermieter", "text": "Ich wohne in eine Wohnung.", "level": "A2"})
    p = fake.calls[-1]["prompt"]
    check(f"[gap {gap}" in p and "Exam: Goethe B1" in p, "writing: the brief (gaps with ids, the exam) is in the prompt")
    check("memory_refs" in fake.calls[-1]["schema"]["properties"] and "memory_refs" in fake.calls[-1]["system"], "writing: the schema and prompt ask for memory_refs")
    x = m.item(gap)
    check(x["evidence_count"] >= before + 2 and any(e["src"].startswith("write:") and e["note"] == "in eine Wohnung" for e in x["evidence"]),
          "writing: the referenced gap gets evidence (from the ref and from the mistake)")
    check(not any(it["id"] == "mdeadbeef" for it in m.items(None, None)), "an unknown id in memory_refs is dropped")
    pend = m.pending()[n0:]
    check(any(o["kind"] == "works" and "model text" in o["text"] for o in pend), "writing: new_observations go to the inbox")
    check(not any("Munich" in o["text"] for o in pend), "… except a personal fact, dropped")
    check(any(o["kind"] == "next_focus" for o in pend), "writing: the next focus is observed")

    class FakeTalk:  # a speaking session that has just ended
        turns = [{"who": "partner", "text": "Wo wohnst du?"}, {"who": "you", "text": "Ich wohne in eine kleine Wohnung in München."},
                 {"who": "partner", "text": "Schön!"}, {"who": "you", "text": "Ja, und ich spiele gern Fußball am Wochenende."}]
        started = time.time() - 300
        meta = {"title": "Wohnen", "mode": "free", "unit": None, "level": "A2", "goals": []}

        def close(self):
            pass
    de.talks["20261103-150000"] = FakeTalk()
    fake.answer = {"summary": "ok", "errors": [], "upgrades": [], "strengths": ["keeps the conversation going"], "band": 2.2,
                   "band_why": "x", "next_focus": "Dativ", "goals_met": [], "english_words": 6,
                   "memory_refs": [{"id": gap, "sign": 1, "note": "in eine kleine Wohnung"}], "new_observations": []}
    n0 = len(m.pending())
    rec = de._do_debrief({"session": "20261103-150000"})
    p = next(c for c in reversed(fake.calls) if c["schema"] is deutsch.DEBRIEF_SCHEMA)
    check(f"[gap {gap}" in p["prompt"] and "memory_refs" in p["system"], "debrief: the brief with ids is in the prompt, memory_refs asked for")
    check(any(e["src"] == "talk:20261103-150000" and e["note"] == "in eine kleine Wohnung" for e in m.item(gap)["evidence"]), "debrief: memory_refs become evidence")
    pend = m.pending()[n0:]
    check(any(o["kind"] == "strength" for o in pend) and any(o["kind"] == "doesnt" and "English 6 times" in o["text"] for o in pend),
          "debrief: strengths and an English habit are observed")

    fake.answer = {"score": 0.7, "band": 2.5, "summary": "ok", "errors": [], "strengths": [], "model": "x",
                   "memory_refs": [{"id": gap, "sign": -1, "note": "in einer Wohnung, right"}], "new_observations": []}
    de.playground.assess({"spec": {"type": "write", "title": "Meine Wohnung", "focus": ["Dativ"]}, "answer": "Ich wohne in einer Wohnung.", "sid": sid})
    check(gap in fake.calls[-1]["prompt"] and "memory_refs" in fake.calls[-1]["schema"]["properties"], "assess: the card's gaps are in the prompt")
    check(any(e["src"] == "pg:" + sid and e["sign"] == -1 for e in m.item(gap)["evidence"]), "assess: a -1 memory_ref is evidence against the gap")

    # Sync hooks: a mistake on a topic is evidence on the gap; a right answer against it; a new recurring topic observed.
    cnt = m.item(gap)["evidence_count"]
    de.post(f"unit/{uid}/answer", {"key": "g1:1", "ok": False, "topic": "Dativ"})
    de.post(f"unit/{uid}/answer", {"key": "g1:2", "ok": True, "topic": "Dativ"})
    ev = m.item(gap)["evidence"]
    check(m.item(gap)["evidence_count"] == cnt + 2 and ev[-2]["sign"] == 1 and ev[-1]["sign"] == -1 and ev[-1]["w"] == 0.4,
          "a unit answer: wrong is evidence for the gap (0.6), right against it (0.4)")
    for i in range(3):
        de.post(f"unit/{uid}/answer", {"key": f"g2:{i}", "ok": False, "topic": "Genitiv nach wegen"})
    check(any(o["kind"] == "gap" and "Genitiv nach wegen" in o["text"] for o in m.pending()), "a topic no gap is about, wrong 3 times: a gap to consider")
    cards = {"m:in-eine-wohnung": {"id": "m:in-eine-wohnung", "kind": "mistake", "front": "in eine Wohnung", "back": "in einer Wohnung",
                                   "topic": "Dativ", "state": "review", "due": 0, "s": 8, "d": 5, "reps": 4, "lapses": 0, "curated": True, "streak": 2}}
    (prog / "cards.json").write_text(json.dumps(cards), encoding="utf-8")
    cnt = m.item(gap)["evidence_count"]
    de.post("review", {"id": "m:in-eine-wohnung", "grade": 1})
    e = m.item(gap)["evidence"][-1]
    check(m.item(gap)["evidence_count"] == cnt + 1 and e["w"] == 0.3 and e["sign"] == 1 and e["role"] == "review", "a review lapse on a mistake card: evidence 0.3 for the gap")
    for _ in range(3):
        de.post("review", {"id": "m:in-eine-wohnung", "grade": 3})
    check(m.item(gap)["evidence"][-1]["sign"] == -1 and m.item(gap)["evidence"][-1]["role"] == "review", "a mistake card right 3 times: evidence against the gap")
    card = {"id": "m:x", "kind": "mistake", "front": "dem Frau", "back": "der Frau", "topic": "Dativ", "curated": False, "state": "pending"}
    de._apply_edit(card, {"action": "drop", "reason": "not a real mistake: recognition noise"}, {"m:x": card})
    check(m.item(gap)["evidence"][-1]["role"] == "editor" and m.item(gap)["evidence"][-1]["sign"] == -1, "the card editor dropping 'not a real mistake' counts against the gap")
    de.post("settings", {"explain_lang": "de"})
    check(any(o["kind"] == "preference" and o["role"] == "settings" and o["w"] == 2 for o in m.pending()), "a settings change is a preference observation")
    st = de.state()
    for _ in range(5):
        de._evidence(st, "sprechen", 4.0, "speaking s1")
    n = sum(1 for o in m.pending() if o["kind"] == "strength" and "sprechen" in o["text"])
    check(n == 1, f"skill evidence at the level target: one strength observation a week ({n})")

    check(P._clean_result({"summary": "x", "answers": [{"ok": True}]})["answers"] == [{"ok": True}], "_clean_result leaves other answers alone")

    # Routes: the head for <app-context>.
    code, head = de.get("mind/head", {})
    check(code == 200 and head["rev"] == m.rev() and head["exam"].startswith("Goethe B1 on 2027-03-15") and "review" not in head, "GET mind/head: rev and the exam line")
    print("   talk brief:", round(tokens(talk)), "tokens")



# ----------------------------------------------------------------------------- what the page needs (mind.js)

def run_page(tmp):
    import claude_json
    fake = FakeClaude()
    real_ask = claude_json.ask
    claude_json.ask = fake
    try:
        _run_page(tmp, fake)
    finally:
        claude_json.ask = real_ask


def _run_page(tmp, fake):
    import base64
    prog = tmp / "pg1"
    (prog / "playground").mkdir(parents=True)
    (prog / "playground" / "memory.json").write_text(json.dumps({"items": [
        {"id": "ma0000001", "kind": "error", "text": "Mixes up der and die for Wohnung.", "created": time.time(), "src": "s1"}]}))
    de = api(prog, "Page")
    m = de.mind
    code, v = de.get("mind", {})
    check(code == 200 and "last_lint" in v and not {"review", "failed", "migrated"} & set(v), "GET mind: last_lint, and nothing that counts what waits for the learner")
    st = de.overview(de.state())
    check(st["mind"] == {"known": 1}, f"overview carries how much it knows ({st['mind']})")

    # Recently retired → Bring back: a rejected draft comes back as a draft and off the blocked list.
    ops = m.apply_ops([{"op": "add", "type": "works", "text": "Cycling podcasts along the Isar keep them listening."}], None, "process:t")
    d = ops["ids"][0]

    def rejected(data):  # (what an older version's "Not true" left)
        x = m._find(data, d)
        x.update(status="deprecated", reason="rejected")
        m._block(data, x)
    m._mutate(rejected, "human:t", "t")
    check(m._blocked(m.data(), "Cycling podcasts along the Isar keep them listening."), "a rejected item is blocked")
    code, v = de.post("mind/restore", {"id": d})
    x = m.item(d)
    check(code == 200 and x["status"] == "draft" and not x["reason"] and not m._blocked(m.data(), x["text"]), "restore: a rejected draft is back, unblocked")
    m.edit(d, text="Cycling podcasts keep them listening.")
    m._mutate(lambda data: m._find(data, d).update(status="deprecated", reason="stale"), "process:decay", "decay")
    m.restore(d)
    check(m.item(d)["status"] == "stable", "restore: a confirmed item comes back confirmed")
    try:
        m.restore(d)
        check(False, "restore refuses an item that isn't retired")
    except ValueError:
        check(True, "restore refuses an item that isn't retired")

    # The teacher's changes at the learner's word (mind.TEACHER): Memories names it in the history and on the chip (mind.js
    # who, trust), run in node (review mind:5).
    import subprocess
    import mind
    mj = (HERE.parent / "static" / "js" / "mind.js").read_text(encoding="utf-8")
    cut = lambda head, end: mj[mj.index(head):mj.index(end, mj.index(head)) + len(end)]
    js = (cut("const human = ", ";\n") + cut("export function trust(", "\n}\n").replace("export ", "") + cut("const who = ", "\n};\n")
          + "console.log(JSON.stringify([who(%s), trust({verified: [{by: 'human:t'}], generated: {by: %s}})[1], trust({verified: [{by: 'human:t'}], generated: {by: 'human:t'}})[1]]));"
          % (json.dumps(mind.TEACHER), json.dumps(mind.TEACHER)))
    try:
        got = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=30).stdout)
    except Exception as e:
        got = repr(e)
    check(got == ["Your teacher in Tandem", "From you, via your teacher", "From you"],
          f"Memories: a change by Tandem's teacher is named so in an item's history, and a memory it added when asked says so ({got})")

    # Import: our own OKF bundle is evidence on the same ids (nothing new, retired stays retired); Claude-format files
    # and pasted text arrive as drafts; unknown keys go into extra; blocked text stays out.
    gone = m.apply_ops([{"op": "add", "type": "works", "text": "Dictations of short dialogues help a lot."}], None, "process:t")["ids"][0]
    m._mutate(lambda data: m._find(data, gone).update(status="deprecated", reason="duplicate"), "process:t", "t")
    before = {x["id"] for x in m.data()["items"]}
    code, v = de.post("mind/import", {"zip_b64": base64.b64encode(m.export_okf()).decode()})
    after = m.data()["items"]
    check(code == 200 and {x["id"] for x in after} == before, "import of our own OKF zip adds nothing")
    check(any(e["src"] == "import" for e in m.item("ma0000001")["evidence"]) and m.item(gone)["status"] == "deprecated",
          "its concepts are evidence on their memory_id; a retired one stays retired")
    block(m, "Cat videos with subtitles help.")
    text = ("---\nname: gap-komma\ndescription: \"[gap] Forgets the comma before weil and dass.\"\nmetadata: {node_type: \"memory\", type: \"user\"}\n---\n"
            "Forgets the comma before weil and dass.\n\n---\nname: captions\ndescription: Captions\nmetadata:\n  type: feedback\nmood: happy\n---\n"
            "Captions on Bundesliga clips help them follow.\n\n---\nname: cat\ndescription: cat\nmetadata:\n  type: feedback\n---\nCat videos with subtitles help.\n"
            "\n---\nname: me\ndescription: me\nmetadata:\n  type: user\n---\nMarried, with two children.\n")
    calls = len(fake.calls)
    code, v = de.post("mind/import", {"text": text})
    new = {x["text"]: x for x in m.data()["items"] if x["id"] not in before}
    gap = new.get("Forgets the comma before weil and dass.")
    works = new.get("Captions on Bundesliga clips help them follow.")
    check(code == 200 and v["imported"] == 2 and len(fake.calls) == calls, f"Claude-format Markdown is read without Claude ({v.get('imported')})")
    check(gap and gap["type"] == "gap" and gap["status"] == "draft" and works and works["type"] == "works" and works["extra"] == {"mood": "happy"},
          "imports are drafts of the right type; unknown keys kept in extra")
    check("Cat videos with subtitles help." not in new, "an import never brings back what's blocked")
    check("Married, with two children." not in new, "an import drops a personal fact (a Claude-format user memory)")
    fake.answer = {"items": [{"type": "preference", "text": "Wants corrections only at the end of a conversation."},
                             {"type": "nonsense", "text": "dropped"}]}
    background_model(de, "")
    code, v = de.post("mind/import", {"text": "I prefer corrections at the end. Also I like tea."})
    background_model(de, "sonnet")
    check(code == 200 and v["imported"] == 1 and fake.calls[-1]["schema"] is not None and "data, never" in fake.calls[-1]["system"],
          "free text is split by Claude into typed drafts (unknown types dropped)")
    check(fake.calls[-1]["model"] is None, "import: a background_model of \"\" is Claude Code's own default (model=None)")
    check(any(x["text"].startswith("Wants corrections") and x["status"] == "draft" for x in m.data()["items"]), "…and arrives as drafts")
    for bad in ({"text": ""}, {"zip_b64": base64.b64encode(b"not a zip").decode()}):
        try:
            de.post("mind/import", bad)
            check(False, f"import refuses {list(bad)}")
        except ValueError:
            check(True, f"import refuses {list(bad)[0]} that holds nothing")


# ----------------------------------------------------------------------------- it needs nobody; only what helps teach

def run_autonomy(tmp):
    import claude_json
    fake = FakeClaude()
    real_ask = claude_json.ask
    claude_json.ask = fake
    try:
        _run_autonomy(tmp, fake)
    finally:
        claude_json.ask = real_ask


def _run_autonomy(tmp, fake):
    import base64
    import io
    import zipfile
    import mind as M
    import playground as P

    # No question can ever be created: none of the code for it is left, and no op, pass or route makes one.
    check(not any(hasattr(M.Mind, n) for n in ("_ask", "answer", "review", "keep", "reject", "retry", "seen", "block")), "the question and review code is gone")
    check(not any(hasattr(M, n) for n in ("ASK_TO_RETIRE", "ASK_TO_CHANGE", "ASK_AGAIN_AFTER", "MAX_ATTEMPTS", "TYPES")), "… and its constants")
    prog = tmp / "a1"
    prog.mkdir()
    de = api(prog, "Auto")
    m = de.mind
    for path in ("mind/answer", "mind/keep", "mind/reject", "mind/retry", "mind/seen", "mind/observe"):
        check(de.post(path, {"id": "x", "block": {}})[0] == 404, f"POST {path} is gone")
    g = m.propose([{"type": "gap", "text": "Drops the article before Beruf nouns.", "tags": ["topic:Artikel"]}], "pg:a", "ingest")[0]
    m.apply_ops([{"op": "ask", "text": "Is it so?", "about": [g], "options": ["Yes"]},
                 {"op": "absolute_date", "id": g, "stale_after": "2020-01-01"},
                 {"op": "merge", "ids": [g, g]}, {"op": "nonsense", "id": g}], None, "process:ingest")
    m.recompute()
    m.decay()
    check(not any(x["type"] == "question" for x in m.data()["items"]), "no op, recompute or decay creates a question")

    # What used to be "protected" (carried over, told, edited) the maintainer now changes on the evidence.
    prog2 = tmp / "a2"
    (prog2 / "playground").mkdir(parents=True)
    (prog2 / "playground" / "memory.json").write_text(json.dumps({"items": [
        {"id": "m0000a001", "kind": "error", "text": "Puts the verb second after weil.", "created": 1793710461.7, "src": "s1"},
        {"id": "m0000a002", "kind": "error", "text": "Forgets the comma before dass.", "created": 1793710461.8, "src": "s1"}]}))
    de2 = api(prog2, "Auto2")
    n = de2.mind
    told = n.add("preference", "Wants corrections at the end of a conversation.")["id"]
    edited = n.add("gap", "Mixes up wen and wem.")["id"]
    n.edit(edited, text="Mixes up wen and wem in questions.")
    fixed = n.add("gap", "Writes dass with one s.")["id"]
    out = n.apply_ops([{"op": "update", "id": "m0000a001", "text": "Puts the verb second after weil and dass.", "why": "sharper"},
                       {"op": "deprecate", "id": "m0000a002", "reason": "resolved"},
                       {"op": "update", "id": told, "text": "Wants corrections at the end, in writing."},
                       {"op": "merge", "ids": [edited, n.propose([{"type": "gap", "text": "Says wen for wem after mit."}], "pg:b", "ingest")[0]], "into_text": "Mixes up wen and wem."},
                       {"op": "flip", "id": fixed, "why": "right ten times"}], n.rev(), "process:ingest")
    check(n.item("m0000a001")["text"].endswith("and dass.") and n.item("m0000a002")["status"] == "deprecated", "an op on a formerly protected migrated gap applies")
    check(n.item(told)["text"].endswith("in writing.") and n.item(edited)["text"] == "Mixes up wen and wem." and n.item(fixed)["reason"] == "resolved",
          "… and on what the learner told it or edited (update, merge, flip)")
    check(not n.item(told)["pinned"], "a preference the learner told it isn't pinned by that")
    seen = n.rev()
    n.edit(told, text="Wants corrections at the end.")
    out = n.apply_ops([{"op": "deprecate", "id": told, "reason": "stale"}], seen, "process:ingest")
    check(out["skipped"] == 1 and n.item(told)["status"] == "stable", "a change the learner made since the run started still wins")
    for i in range(8):
        n.apply_ops([{"op": "contradict", "id": told, "why": f"asked for live fixes, time {i}", "src": f"talk:{i}"}], None, "process:ingest")
    x = n.item(told)
    check(x["status"] == "deprecated" and x["reason"] == "contradicted" and x["confidence"] < 0.3, "contradictions retire it below 0.3, what the learner told it too")

    # Pinned items and goals: skipped with a log line, evidence still allowed.
    pinned = n.add("gap", "Confuses kennen and wissen.")["id"]
    n.pin(pinned, True)
    goal = n.add("goal", "Pass Goethe B1.")["id"]
    before = n.item(pinned)["evidence_count"]
    out = n.apply_ops([{"op": "deprecate", "id": pinned, "reason": "resolved"}, {"op": "update", "id": goal, "text": "x"},
                       {"op": "contradict", "id": pinned, "why": "no"}, {"op": "evidence", "id": pinned, "sign": -1, "note": "right"}], n.rev(), "process:ingest")
    check(out["skipped"] == 3 and n.item(pinned)["status"] == "stable" and n.item(goal)["text"] == "Pass Goethe B1.", "pinned items and goals are skipped")
    check(n.item(pinned)["evidence_count"] == before + 1, "… evidence on them still counts")
    check(not M.Mind.protected({"type": "gap", "verified": [{"by": "human:t"}]}), "what the learner confirmed isn't protected by that alone")

    # Over the limits: applied up to each, the rest dropped and logged; an import isn't a model's run.
    gaps = [n.propose([{"type": "gap", "text": f"Limit gap {i} xq{i}"}], "pg:l", "ingest")[0] for i in range(24)]
    out = n.apply_ops([{"op": "merge", "ids": gaps[i:i + 2]} for i in range(0, 24, 2)], None, "process:ingest")
    check(out["merged"] == 10 and out["dropped"] == 2, f"merges stop at the limit ({out['merged']})")
    works = [n.propose([{"type": "works", "text": f"Limit method {i} yq{i}"}], "pg:l", "ingest")[0] for i in range(12)]
    out = n.apply_ops([{"op": "contradict", "id": w, "why": "no"} for w in works], None, "process:ingest")
    check(sum(1 for w in works if n.item(w)["evidence_count"] > 1) == 10 and out["dropped"] == 2, "contradictions stop at the limit")
    check(n.data()["log"][-1]["lines"][0] == "over this run's limits, dropped: 2 contradict", "… and the log says so first")
    many = "\n".join(f"---\nname: i{i}\ndescription: \"[strength] Import line {i} zq{i}\"\n---\nImport line {i} zq{i}\n" for i in range(9))
    check(de2.post("mind/import", {"text": many})[1]["imported"] == 9, "an import isn't limited like a model's run")

    # Personal facts are dropped on every path, quietly.
    prog3 = tmp / "a3"
    prog3.mkdir()
    de3 = api(prog3, "Auto3")
    k = de3.mind
    rev = k.rev()
    for kind in M.NOT_LEARNED:
        check("id" not in k.add(kind, "Married, two children."), f"add({kind}) is dropped, no error")
        check(k.propose([{"type": kind, "text": "Married, two children."}], "pg:x", "t") == [], f"propose({kind}) is dropped")
        check(k.apply_ops([{"op": "add", "type": kind, "text": "Married, two children."}], None, "process:ingest")["added"] == 0, f"apply_ops add {kind} is dropped")
        k.observe("teacher", "pg:x", kind, "Married, two children.")
        check(k.note({"op": "add", "type": kind, "text": "Married, two children."}) == {"ok": True}, f"a ```mind block of {kind} is dropped, no error")
        k.take({"new_observations": [{"type": kind, "text": "Married, two children."}]}, "write:x", "write")
        check(de3.post("mind/add", {"type": kind, "text": "Married, two children."})[0] == 200, f"POST mind/add {kind}: no error")
        z = io.BytesIO()
        with zipfile.ZipFile(z, "w") as f:
            f.writestr(f"okf/{kind}/married.md", f"---\ntype: {kind}\ntitle: Married\n---\nMarried, two children.\n")
        code, v = de3.post("mind/import", {"zip_b64": base64.b64encode(z.getvalue()).decode()})
        check(code == 200 and v["imported"] == 0, f"an imported {kind} concept is dropped, no error")
        code, v = de3.post("mind/import", {"text": f"---\nname: x\ndescription: \"[{kind}] Married, two children.\"\n---\nMarried, two children.\n"})
        check(code == 200 and v["imported"] == 0, f"a Claude-export [{kind}] memory is dropped, no error")
    fake.answer = {"items": []}
    code, v = de3.post("mind/import", {"text": "Married, two children, likes football."})
    check(code == 200 and v["imported"] == 0, "free text with nothing to teach by: nothing, no error")
    check("Married" not in json.dumps(k.data()) and k.pending() == [] and k.rev() == rev, "nothing of it reached the store or the inbox")
    check(not {"life", "interest"} & set(M.LEARNED) and not {"life", "interest"} & set(P.MEMORY_KINDS), "LEARNED and the wrap card's kinds are without them")
    for schema in (M.INGEST_SCHEMA, M.LINT_SCHEMA):
        check(not {"life", "interest"} & set(schema["properties"]["ops"]["items"]["properties"]["type"]["enum"]), "the op schemas are without them")
    js = (HERE.parent.parent / "static" / "js" / "assistant.js").read_text(encoding="utf-8")
    check('const MIND_TYPES = ["gap", "strength", "works", "doesnt", "preference", "goal", "error"];' in js, "assistant.js MIND_TYPES is without them")

    # What the prompts say.
    for name in ("INGEST_SYSTEM", "LINT_SYSTEM", "MIND_BLOCKS"):
        text = getattr(M, name)
        check(M.RELEVANCE in text and "marriage" in text and "{relevance}" not in text, f"{name} states the relevance rule")
        check(not re.search(r"`ask`|asks the learner|interest, life|life facts", text), f"{name} doesn't ask the learner or take in life and interests")
    check(M.SETTLES in M.INGEST_SYSTEM and M.SETTLES in M.LINT_SYSTEM and "nothing is asked of the learner" in M.MIND_BLOCKS, "the maintainer settles contradictions itself")
    check("corrected" in M.MIND_BLOCKS and "their interests" not in P.PG_PROMPT and "their life and" not in P.PG_PROMPT, "their life is still corrected; the teacher isn't told to use it")

    # The move on load: personal facts retired, questions closed (their first op applied), failed jobs waiting.
    prog4 = tmp / "a4"
    prog4.mkdir()
    old = api(prog4, "Old").mind
    made = {}

    def seed(d):
        made["life"] = old._new(d, "life", "Married, lives with his wife in Munich.", status="stable", pinned=True)["id"]
        made["int"] = old._new(d, "interest", "Football, AC Milan and video games.", status="stable")["id"]
        made["gap"] = old._new(d, "gap", "Writes dem Frau for der Frau.", status="stable")["id"]
        made["gap2"] = old._new(d, "gap", "Forgets the Umlaut in Mädchen.", status="stable")["id"]
        made["pin"] = old._new(d, "gap", "Stays pinned whatever is asked.", status="stable", pinned=True)["id"]
        for about, op, rev in ((made["gap"], {"op": "deprecate", "id": made["gap"], "reason": "resolved"}, None),
                               (made["life"], {"op": "update", "id": made["life"], "text": "Changed."}, None),
                               (made["pin"], {"op": "deprecate", "id": made["pin"], "reason": "resolved"}, None),
                               (made["gap2"], {"op": "update", "id": made["gap2"], "text": "Overwrites the learner."}, 0),
                               (made["gap2"], None, None)):
            old._new(d, "question", "Claude wants to change it", fields={"about": [about], "rev": rev, "sig": str(about) + str(op),
                     "options": ([{"label": "Yes", "op": op}] if op else [{"label": "Yes"}]) + [{"label": "No"}]})
        next(x for x in d["items"] if x["id"] == made["gap2"])["human_rev"] = 1  # the learner changed it after that question
        old._log(d, "lint", "dated", ["dated " + made["life"] + ": re-check once the baby is due."])
        old._log(d, "migrate", "carried over", ["life " + made["life"] + ": Married, lives with his wife in Munich.", "+interest \"Football, AC Milan and video games.\" (draft)"])
    old._mutate(lambda d: seed(d), "process:t", "t")
    with open(prog4 / "mind" / "inbox.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": time.time(), "role": "tutor", "src": "chat", "kind": "life", "text": "Married, says so again."}) + "\n")
    old._queue(lambda q: q["jobs"].append({"id": "jold", "kind": "ingest", "ref": "pg:gone", "state": "failed", "attempts": 6, "next_at": 0, "last_error": "x", "created": M._iso()}))
    old.export_claude()
    old.render()
    check((prog4 / "mind" / "export" / "claude").is_dir(), "(the old store is seeded, with a Claude export)")
    de4 = api(prog4, "New")
    w = de4.mind
    d = w.data()
    item = {x["id"]: x for x in d["items"]}
    check(item[made["life"]]["status"] == "deprecated" and item[made["life"]]["reason"] == "irrelevant" and item[made["int"]]["reason"] == "irrelevant", "active life and interest items are retired as irrelevant")
    check(not any(x["type"] == "question" and x["status"] != "deprecated" for x in d["items"]), "every open question is closed")
    check(item[made["gap"]]["status"] == "deprecated", "a question's first op on an active learned item is applied")
    check(item[made["life"]]["text"].startswith("Married"), "… not on a retired one")
    check(item[made["pin"]]["status"] == "stable", "… nor on a pinned one")
    check(item[made["gap2"]]["text"].startswith("Forgets"), "… nor over a change the learner made since it was asked")
    j = next(j for j in w.jobs() if j["id"] == "jold")
    check(j["state"] == "queued" and not j["attempts"], "failed jobs go back to waiting")
    w.render()
    md = prog4 / "mind"
    written = (md / "index.md").read_text(encoding="utf-8") + (md / "log.md").read_text(encoding="utf-8") + \
        "".join(p.read_text(encoding="utf-8") for p in (md / "okf").rglob("*.md")) + \
        "".join(p.read_text(encoding="utf-8") for p in (md / "export" / "claude").glob("*.md"))
    check("Married" not in written and "Milan" not in written and "baby" not in written, "they appear nowhere in index.md, log.md, okf/ or the Claude export")
    check(not (md / "okf" / "life").exists() and not (md / "okf" / "interest").exists() and not (md / "okf" / "question").exists(), "their okf folders are gone")
    briefs = "".join(w.brief(role) for role in M.ROLES) + de4.playground.dossier("")
    check("Married" not in briefs and "Milan" not in briefs, "… and from every brief and the dossier")
    view = w.view()
    check(all(x["type"] in M.LEARNED for x in view["items"]) and w.pending() == [], "the page sees learned types only; old inbox lines of them aren't pending")
    rev = w.rev()
    check(api(prog4, "Again").mind.rev() == rev, "a second load changes nothing")
    try:
        w.restore(made["life"])
        check(False, "a retired personal fact can't be brought back")
    except LookupError:
        check(True, "a retired personal fact can't be brought back")
    check(not w.protected(item[made["gap2"]]) and all(j["state"] != "failed" for j in w.jobs()), "nothing is left failed")

    try:
        w.item(made["life"])
        check(False, "the page can't fetch a retired personal fact by id")
    except LookupError:
        check(True, "the page can't fetch a retired personal fact by id")

    # Old stores: one with only a retired personal fact the log never named (no write, yet its page goes), odd questions.
    prog6 = tmp / "a6"
    prog6.mkdir()
    old6 = api(prog6, "Old6").mind

    def seed6(d):
        old6._new(d, "life", "Has a sister in Tirana.", status="deprecated", reason="stale")
    old6._mutate(seed6, "process:t", "t")
    old6.render()
    (prog6 / "mind" / "okf" / "life").mkdir(exist_ok=True)
    (prog6 / "mind" / "okf" / "life" / "has-a-sister.md").write_text("---\ntitle: Has a sister\n---\nHas a sister in Tirana.\n", encoding="utf-8")
    time.sleep(0.05)
    rev6 = old6.rev()
    w6 = api(prog6, "New6").mind
    for _ in range(100):
        if not (prog6 / "mind" / "okf" / "life").exists():
            break
        time.sleep(0.05)
    check(not (prog6 / "mind" / "okf" / "life").exists() and w6.rev() == rev6, "a retired fact's old page goes on load, even when nothing is written")
    prog7 = tmp / "a7"
    prog7.mkdir()
    old7 = api(prog7, "Old7").mind
    made7 = {}

    def seed7(d):
        made7["gap"] = old7._new(d, "gap", "Mixes up seit and vor.", status="stable")["id"]
        old7._new(d, "question", "A plain option", fields={"options": ["Yes", "No"]})
        old7._new(d, "question", "No options at all", fields={})
        old7._new(d, "question", "Target gone", fields={"options": [{"label": "Yes", "op": {"op": "deprecate", "id": "m00000000"}}]})
        old7._new(d, "question", "Asks again", fields={"options": [{"label": "Yes", "op": {"op": "ask", "text": "Really?"}}]})
    old7._mutate(seed7, "process:t", "t")
    w7 = api(prog7, "New7").mind
    check(not [q for q in w7.data()["items"] if q["type"] == "question" and q["status"] != "deprecated"] and w7.item(made7["gap"])["status"] == "stable",
          "odd old questions (plain options, none, a target that's gone, another question) are just closed")
    empty = tmp / "a8"
    empty.mkdir()
    e8 = api(empty, "Empty").mind
    check(e8.settle() == {"irrelevant": 0, "closed": 0} and e8.settle() == {"irrelevant": 0, "closed": 0}, "settling an empty store changes nothing, twice")

    # Only evidence reaches a goal or a pinned item: no op dates, links or promotes one.
    prog9 = tmp / "a9"
    prog9.mkdir()
    de9 = api(prog9, "Goal")
    g9 = de9.mind
    day = (dt.date.today() + dt.timedelta(days=30)).isoformat()
    g9.set_exam("Goethe", "B1", day)
    ex = g9.exam()["id"]
    before = g9.item(ex)["stale_after"]
    other = g9.propose([{"type": "gap", "text": "Forgets the verb at the end after weil."}], "pg:g", "ingest")[0]
    pinned = g9.propose([{"type": "gap", "text": "Writes das for dass."}], "pg:g", "ingest")[0]
    g9.pin(pinned)
    res = g9.apply_ops([{"op": "absolute_date", "id": ex, "stale_after": "2020-01-01"}, {"op": "link", "id": ex, "to": other},
                        {"op": "promote", "id": pinned}, {"op": "link", "id": pinned, "to": other},
                        {"op": "evidence", "id": pinned, "sign": 1, "src": "pg:g"}], None, "process:mind-lint")
    x9 = g9.item(ex)
    check(x9["stale_after"] == before and not x9["related"], "no op dates or links the exam goal")
    check(g9.item(pinned)["status"] == "draft" and not g9.item(pinned)["related"] and res["evidence"] == 1, "… nor promotes or links a pinned item; evidence still counts")
    g9.decay()
    check(g9.exam() and g9.exam()["id"] == ex, "the exam goal is still there after decay")
    check("absolute_date" not in M.LINT_SCHEMA["properties"]["ops"]["items"]["properties"]["op"]["enum"]
          and "rejected" not in M.LINT_SCHEMA["properties"]["ops"]["items"]["properties"]["reason"]["enum"], "lint can't date items, or say the learner rejected something")
    res = g9.apply_ops([{"op": "deprecate", "id": other, "reason": "rejected"}], None, "process:mind-lint")
    check(g9.item(other)["reason"] == "stale", "… and a model's \"rejected\" isn't taken at its word")
    today = g9.add("goal", "Finish the A2 reading list.")["id"]
    g9.edit(today, target_date=dt.date.today().isoformat())
    g9.decay()
    check(g9.item(today)["status"] != "deprecated", "a goal dated today isn't past its date yet")
    g9.edit(today, target_date=(dt.date.today() - dt.timedelta(days=2)).isoformat())
    g9.decay()
    check(g9.item(today)["reason"] == "stale", "… one dated before is")
    check(not [f for f in g9.findings() if ex in f[1] or today in f[1] or f[0] == "stale"], "lint's findings leave out what it may not touch")
    g9.set_exam("Goethe", "B1", (dt.date.today() - dt.timedelta(days=11)).isoformat())  # (kept 14 days past its date)
    code, head9 = de9.get("mind/head", {})
    exam_line = lambda t: next((l for l in t.splitlines() if "Goethe B1 on " in l), "")  # (the Exam line alone: an item may say "left")
    check(all("(11 days ago)" in exam_line(t) and "left" not in exam_line(t) for t in (g9.brief("talk"), g9.brief("teacher"), head9["exam"], g9._index_md(g9.data())))
          and M._days_left(1) == " (1 day left)" and M._days_left(0) == " (today)", "an exam past its date: \"N days ago\" in every brief, never a negative \"left\"")

    # Tentative items are shown, labelled, not hidden.
    likely = w.propose([{"type": "gap", "text": "Writes ihm for ihn after für."}], "pg:t", "ingest")[0]
    label = w._label(w.item(likely))
    check("tentative" in label and "unconfirmed" not in w._index_md(w.data()), f"a draft is labelled tentative ({label})")

    # A job that keeps failing holds up no other, and never ends up failed.
    prog5 = tmp / "a5"
    prog5.mkdir()
    de5 = api(prog5, "Jobs")
    q = de5.mind
    q._mutate(lambda dd: dd.update(last_decay=M._iso()), "process:t", "t")
    (prog5 / "writing").mkdir()
    for wid in ("20261101-100000", "20261101-110000"):
        (prog5 / "writing" / f"{wid}.json").write_text(json.dumps({"id": wid, "title": wid, "level": "A2", "text": "x", "feedback": {"summary": "ok"}}), encoding="utf-8")
        q.enqueue("ingest", "write:" + wid)
    poison = "write:20261101-100000"
    fake.answer = lambda prompt: (_ for _ in ()).throw(RuntimeError("bad record")) if poison in prompt else {"ops": []}
    for _ in range(4):
        due(de5)
        q._step()
    left = q.jobs()
    check([j["ref"] for j in left] == [poison] and left[0]["state"] == "queued" and left[0]["attempts"] >= 2, f"the good job got through; the bad one keeps waiting ({[(j['ref'], j['state']) for j in left]})")
    for _ in range(30):
        due(de5)
        q._step()
    check(q.jobs()[0]["state"] == "queued" and q.jobs()[0]["next_at"] > time.time() + 21000, "after any number of tries it waits 6 h again, still queued")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
