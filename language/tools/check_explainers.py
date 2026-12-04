"""Check explainer cards: every card of the course's pack (language/content/explainers/), the rules a card must keep, and
the routes that keep the tutor's cards apart from everything else, against a throwaway progress folder.

  python3 language/tools/check_explainers.py
"""

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "content"
sys.path.insert(0, str(HERE.parent / "app"))
import explainers as E  # noqa: E402
from deutsch import LEVELS, DeutschAPI, _Tutor, _valid_exercise  # noqa: E402

FAILED = []


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        FAILED.append(what)


class Hub:
    def publish(self, *_):
        pass


class NoSTT:
    def shutdown(self):
        pass

    def status(self):
        return {}


def card(cid="my-card", level="A2", body='<p>x</p><button class="ex-flash"><span class="ex-q">a</span><span class="ex-a">b</span></button>', **more):
    exercises = [{"type": "choice", "prompt": f"Frage {i}", "options": ["a", "b"], "answer": 0} for i in range(10)] + [{"type": "translate", "prompt": f"Say {i}", "answers": ["x"]} for i in range(9)] + [{"type": "gap", "prompt": "Ich ___ hier.", "answers": ["bin"]}]
    return f"<!--card {json.dumps({'id': cid, 'title': 'T', 'level': level, 'summary': 'S', **more})} -->\n{body}\n<!--exercises {json.dumps(exercises)} -->"


def check_rules():
    def why(source, points=()):
        meta, body, _ = E.parse(source)
        return E.problems(meta, body, LEVELS, set(points))
    check(why(card()) == [], "a plain card passes")
    check(why(card(points=["a1-01/x"]), {"a1-01/x"}) == [], "…with a point that exists")
    check(any("no a1-01/y" in p for p in why(card(points=["a1-01/y"]))), "a point that doesn't exist is refused")
    check(any("id" in p for p in why(card(cid="Bad Id"))), "a bad id is refused")
    check(any("index" in p for p in why(card(cid="index"))), "the id the API's index uses is refused")
    check(any("level" in p for p in why(card(level="C2"))), "a level outside the course is refused")
    good = '<button class="ex-flash"></button>'
    for what, body in (("<html>", "<html>"), ("<iframe>", "<iframe src=x></iframe>"), ("an outside script", '<script src="https://x.y/z.js"></script>'),
                       ("an outside font", "<style>@import url(x)</style>"), ("fetch", "<script>fetch('/api')</script>"), ("parent", "<script>parent.location='x'</script>"),
                       ("storage", "<script>localStorage.x=1</script>"), ("an open script", "<script>x"), ("a ``` line", "<p>\n```\n</p>")):
        check(bool(why(card(body=good + body))), f"{what} is refused")
    check(any("ex-flash" in p for p in why(card(body="<p>x</p>"))), "a card with nothing to try is refused")
    check(any("too long" in p for p in why(card(body=good + "x" * (E.MAX_BODY + 1)))), "a huge card is refused")
    for bad in ("", "<p>no head</p>", "<!--card {not json} --><p>x</p>"):
        try:
            E.parse(bad)
            check(False, f"{bad!r} is refused")
        except ValueError:
            check(True, f"{bad!r} is refused")
    ok = E.parse(card())[2]
    check(E.exercise_problems(ok, _valid_exercise) == [], "20 well-formed exercises pass")
    check("<!--exercises" not in E.parse(card())[1], "the exercises and their answers stay out of the page")
    check(any("exactly 20" in p for p in E.exercise_problems(ok[:19], _valid_exercise)), "19 exercises are refused")
    check(any("no answer uses" in p for p in E.exercise_problems(ok[:19] + [{"type": "order", "words": ["a", "b"], "answers": ["a c"]}], _valid_exercise)), "an order exercise must use its words")
    check(any("same" in p for p in E.exercise_problems(ok[:19] + [ok[0]], _valid_exercise)), "a repeated exercise is refused")
    check(E.plain_text("<p>a &amp; b</p><style>x{}</style><script>y()</script>") == "a & b", "plain_text keeps only the words")


def check_pack(de):
    points = de._card_points()
    files = sorted((ROOT / "explainers").glob("*.html"))
    check(bool(files), f"the course has cards ({len(files)})")
    by_level, ids = {}, set()
    tokens_rx = re.compile(r'data-t="([^"]+)"')
    for f in files:
        name = f.stem
        try:
            meta, body, exercises = E.parse(f.read_text(encoding="utf-8"))
        except ValueError as e:
            check(False, f"{name}: {e}")
            continue
        why = E.problems(meta, body, LEVELS, set(points)) + E.exercise_problems(exercises, _valid_exercise)
        unit = {(x.get("prompt") or " ".join(x.get("words", []))).casefold() for p in meta.get("points", []) for g in de.unit(p.split("/")[0])["grammar"] if g["id"] == p.split("/")[1] for x in g["exercises"]}
        why += [f"exercise {i + 1} copies the unit's" for i, x in enumerate(exercises) if (x.get("prompt") or " ".join(x.get("words", []))).casefold() in unit]
        if meta.get("id") != name:
            why.append(f"id {meta.get('id')} isn't the file's name")
        if not meta.get("points"):
            why.append("a course card names the grammar points it explains")
        if meta["id"] in ids:
            why.append("a duplicate id")
        ids.add(meta["id"])
        by_level[meta.get("level")] = by_level.get(meta.get("level"), 0) + 1
        if "ex-steps" in body:
            known = set(tokens_rx.findall(body))
            for attr in ("order", "on", "show", "hide"):
                for value in re.findall(rf'data-{attr}="([^"]*)"', body):
                    why += [f"data-{attr} names {t}, which no token has" for t in value.split() if t not in known]
        for i, script in enumerate(re.findall(r"<script\b[^>]*>(.*?)</script\s*>", body, re.S | re.I)):
            run = subprocess.run(["node", "--check", "-"], input=script, capture_output=True, text=True)
            if run.returncode:
                why.append(f"script {i + 1} doesn't parse: {run.stderr.strip().splitlines()[-1] if run.stderr.strip() else '?'}")
        if re.search(r'(?:width|min-width)\s*:\s*(?:[3-9]\d\d|\d{4,})px', body):
            why.append("a fixed width over 300px won't fit the chat panel")
        check(not why, f"{name}" + (": " + "; ".join(why) if why else ""))
    print("      by level: " + ", ".join(f"{k} {v}" for k, v in sorted(by_level.items(), key=lambda x: str(x[0]))))


def check_routes(de, prog):
    before = {p.name: p.read_bytes() for p in prog.glob("*.json")}
    s, d = de.post("explainers", {"source": card("mine-one", body='<p>eins</p><button class="ex-flash"></button>')})
    check(s == 200 and d["id"] == "mine-one" and not d["replaced"], "a card from the tutor is kept")
    check((prog / "explainers" / "mine-one.html").exists(), "…in this learner's own folder")
    s, d = de.post("explainers", {"source": card("mine-one", body='<p>zwei</p><button class="ex-flash"></button>')})
    check(d["replaced"] and "zwei" in de.get("explainers/mine-one", {})[1]["html"], "the same id replaces it")
    de.post("explainers/mine-one/answer", {"i": 3, "ok": False})
    got = de.get("explainers/mine-one", {})[1]
    check(got["answered"] == {"3": False} and len(got["exercises"]) == 20, "an answer is kept")
    try:
        de.post("explainers/mine-one/answer", {"i": 20, "ok": True})
        check(False, "an exercise that doesn't exist is refused")
    except ValueError:
        check(True, "an exercise that doesn't exist is refused")
    de.post("explainers/mine-one/restart", {})
    check(de.get("explainers/mine-one", {})[1]["answered"] == {}, "Start over clears them")
    de.post("explainers/mine-one/answer", {"i": 3, "ok": True})
    de.post("explainers", {"source": card("mine-one", body='<p>zwei</p><button class="ex-flash"></button>')})
    check(de.get("explainers/mine-one", {})[1]["answered"] == {}, "a replaced card starts with no answers")
    cards = de.get("explainers", {})[1]["cards"]
    mine = next(c for c in cards if c["id"] == "mine-one")
    check(mine["source"] == "claude" and "html" not in mine and "zwei" in mine["words"], "the list has it, as Claude's, without its code")
    check(all(c["source"] == "course" for c in cards[:-1]) and cards[-1]["id"] == "mine-one", "course cards first")
    first = next(iter(sorted((ROOT / "explainers").glob("*.html")))).stem
    try:
        de.post("explainers", {"source": card(first)})
        check(False, "a course id can't be taken")
    except ValueError:
        check(True, "a course id can't be taken")
    for what, bad, why in (("a script of its own", '<script>x()</script><button class="ex-flash"></button>', "no <script>"), ("an on…= attribute", '<img src=x onerror=y><button class="ex-flash"></button>', "no <script>")):
        try:
            de.post("explainers", {"source": card("scripty", body=bad)})
            check(False, f"{what} is refused in the tutor's card")
        except ValueError as e:
            check(why in str(e), f"{what} is refused in the tutor's card")
    html_ex = [{"type": "choice", "prompt": f"<img src=x> {i}", "options": ["a", "b"], "answer": 0} for i in range(10)] + [{"type": "translate", "prompt": f"Say {i}", "answers": ["x"]} for i in range(9)] + [{"type": "gap", "prompt": "Ich ___ hier.", "answers": ["bin"]}]
    check(any("no HTML" in p for p in E.exercise_problems(html_ex, _valid_exercise)), "HTML in an exercise is refused")
    other = DeutschAPI(ROOT, Hub(), prog=prog.parent / "other", stt=NoSTT(), profile={"id": "o", "name": "O"})
    check(all(c["id"] != "mine-one" for c in other.get("explainers", {})[1]["cards"]), "another profile doesn't see this learner's card")
    other.shutdown(stt=False)
    try:
        de.post("explainers", {"source": card("broken", body="<p>no flash</p>")})
        check(False, "an invalid card is refused")
    except ValueError as e:
        check("ex-flash" in str(e) and not (prog / "explainers" / "broken.html").exists(), "an invalid card is refused, with the reason, and not kept")
    try:
        de.post(f"explainers/{first}/delete", {})
        check(False, "a course card can't be deleted")
    except LookupError:
        check((ROOT / "explainers" / f"{first}.html").exists(), "a course card can't be deleted")
    s, d = de.post("explainers/mine-one/delete", {})
    check(s == 200 and not (prog / "explainers" / "mine-one.html").exists(), "the learner's own card can")
    try:
        de.get("explainers/mine-one", {})
        check(False, "a deleted card is gone")
    except LookupError:
        check(True, "a deleted card is gone")
    (prog / "explainers" / "stray.html").write_text("not a card", encoding="utf-8")
    check(all(c["id"] != "stray" for c in de.get("explainers", {})[1]["cards"]), "a file that isn't a card doesn't take the page down")
    after = {p.name: p.read_bytes() for p in prog.glob("*.json")}
    after.pop("explainers.json", None)
    # (a card's answers count as mistakes, in state.json; nothing else moves)
    before.pop("state.json", None), after.pop("state.json", None)
    check(before == after, "no other progress file changed")
    # a rule's fresh exercises: stored apart, counted for the rule, the unit's own step untouched
    uid, gid = next(iter(de._card_points())).split("/")
    fresh = {f"{uid}/{gid}": {"set": 1, "exercises": [{"type": "translate", "prompt": "x", "answers": ["y"]}, {"type": "translate", "prompt": "z", "answers": ["y"]}], "answered": {}, "seen": [], "done": 0, "right": 0}}
    (prog / "generated").mkdir(exist_ok=True)
    (prog / "generated" / "fresh.json").write_text(json.dumps(fresh), encoding="utf-8")
    point = lambda: next(p for p in de.get("grammar", {})[1]["points"] if p["unit"] == uid and p["id"] == gid)
    was = point()
    de.post(f"grammar/{uid}/{gid}/fresh/answer", {"i": 1, "ok": True, "topic": "T"})
    now = point()
    check(now["done"] == was["done"] + 1 and now["right"] == was["right"] + 1, "a fresh answer counts for the rule")
    check(not (json.loads((prog / "state.json").read_text(encoding="utf-8"))["units"][uid].get("ex")), "…not as the unit's own exercises")
    check(de.get(f"grammar/{uid}/{gid}/fresh", {})[1]["answered"] == {"1": True}, "…and the set remembers it")
    de.post(f"grammar/{uid}/{gid}/fresh/reset", {})
    check(de.get(f"grammar/{uid}/{gid}/fresh", {})[1]["answered"] == {} and len(de.get(f"grammar/{uid}/{gid}/fresh", {})[1]["exercises"]) == 2, "Reset blanks the same exercises")
    check(point()["done"] == now["done"] and point()["right"] == now["right"], "…and the rule keeps its progress")
    try:
        de.post(f"grammar/{uid}/{gid}/fresh/answer", {"i": 9, "ok": True})
        check(False, "a fresh exercise that doesn't exist is refused")
    except LookupError:
        check(True, "a fresh exercise that doesn't exist is refused")


def check_index(de):
    """Cards by grammar point: where a unit's Grammar step and a missed review card offer "See it explained"."""
    idx = de.get("explainers/index", {})[1]["points"]
    cards = [c for c in de.explainer_list() if c["source"] == "course"]
    check(all(any(x["id"] == c["id"] for x in idx.get(ref, [])) for c in cards for ref in c["points"]), "the index has every course card under each of its points")
    check(set(idx) <= set(de._card_points()), "…and only points the course has")
    ref = next(iter(sorted(idx)))
    uid, gid = ref.split("/")
    unit = de.get(f"unit/{uid}", {})[1]
    check(unit["explainers"].get(gid) == idx[ref], f"the unit offers its point's cards ({ref})")
    check(set(unit["explainers"]) <= {g["id"] for g in unit["unit"]["grammar"]}, "…only for its own points")
    title = next(g["title"] for g in unit["unit"]["grammar"] if g["id"] == gid)
    st = de.state()
    got = de.card_explainers(st, [{"id": "m:a", "topic": title}, {"id": "m:b", "topic": "Rechtschreibung"}, {"id": "w:c"}])
    check([x["id"] for x in got.get("m:a", [])] == [x["id"] for x in idx[ref]][:2], "a review card about the point gets its cards")
    check("m:b" not in got and "w:c" not in got, "…a card about no point (or with no topic) gets none")
    check(not de.card_explainers(st, [{"id": "m:d", "topic": "Präpositionen"}]), "…nor one only a whole theme fits (a guess)")
    # Keywords that are guesses ("?" in MISTAKE_KEYS) count a mistake but don't point at a card that isn't about it.
    guesses = ["Plural", "Pluralformen", "Singular / Plural", "Sich vorstellen", "Präsens (kein 'be + -ing')", "Höfliche Bitte / Satzklammer",
               "Adjektivendung", "Adjektivendung (Plural)", "Genus / Adjektivendung", "Präposition in + dem = im"]
    got = de.card_explainers(st, [{"id": f"m:{i}", "topic": t} for i, t in enumerate(guesses)])
    check(not got, f"…nor one a keyword only guesses at (plural, kein, a bare Satzklammer, vorstellen, one of several points): {got}")
    sure = {"Satzklammer mit Modalverb": "modal-verb-bracket", "Modalverben und Satzklammer": "modal-verb-bracket",
            "Perfekt (Satzklammer)": "perfekt-bracket", "Trennbare Verben": "separable-verb-bracket",
            "stellen/legen": "stellen-or-stehen", "Negation kein/nicht": "kein-or-nicht"}
    got = de.card_explainers(st, [{"id": t, "topic": t} for t in sure])
    bad = {t: [x["id"] for x in got.get(t, [])] for t, want in sure.items() if [x["id"] for x in got.get(t, [])][:1] != [want]}
    check(not bad, f"…and a keyword that names the point gets that point's card (a Modalverb or Perfekt over the Satzklammer they make): {bad}")
    # Counting (the Grammar page's slips) files these on the same point, not on the separable verbs.
    count = de._topic_points(de.grammar_index(st))
    pinned = {"Perfekt (Satzklammer)": {"perfekt-haben-sein"}, "Satzklammer mit Modalverb": {"modalverben-koennen-wollen"},
              "Modalverben und Satzklammer": {"modalverben-koennen-wollen"}, "Trennbare Verben": {"trennbare-verben-satzklammer"},
              "Satzklammer": {"trennbare-verben-satzklammer"}}
    bad = {t: count(t) for t, want in pinned.items() if count(t) != want}
    check(not bad, f"…and a mistake is counted on that point too (a bare Satzklammer on the separable verbs): {bad}")


def check_tutor(de):
    rules = de.tutor.read_rules()
    check("Skill(deutsch:grammar-card)" in rules, "the tutor may use the skill, and only by name")
    from playground import _NoSkills
    plain = _NoSkills(de.tutor)
    check(plain.EXTRA_TOOLS == "" and plain.CLI_ARGS == () and not any(r.startswith("Skill") for r in plain.read_rules()) and plain.ENV == de.tutor.ENV, "the Playground teacher doesn't get the skill")
    check(not any(r.startswith("Skill") and r != "Skill(deutsch:grammar-card)" for r in rules), "…no other")
    check(any(r.endswith("/explainers/**)") for r in rules), "the tutor may read the course's cards")
    check(not any(r.startswith(("Write", "Edit", "Bash")) for r in rules), "and still can't write anything")
    plugin = Path(_Tutor.PLUGIN_DIR)
    check((plugin / ".claude-plugin" / "plugin.json").exists() and (plugin / "skills" / "grammar-card" / "SKILL.md").exists(), "the skill is where the tutor is told to look")
    check(not re.search(r"ex-flash|grammar-card|```explainer|<!--exercises", de.system_prompt()), "its instructions aren't in the system prompt")
    skill = (plugin / "skills" / "grammar-card" / "SKILL.md").read_text(encoding="utf-8")
    kit = (HERE.parent / "static" / "explainers" / "kit.css").read_text(encoding="utf-8")
    for name in sorted(set(re.findall(r"`\.((?:ex|c|bg)-[a-z]+)", skill))):
        check(f".{name}" in kit, f"the skill's .{name} is in the kit")


if __name__ == "__main__":
    tmp = Path(tempfile.mkdtemp(prefix="check-explainers-"))
    try:
        prog = tmp / "progress"
        prog.mkdir()
        (prog / "state.json").write_text(json.dumps({"mistakes": {}, "evidence": []}), encoding="utf-8")
        de = DeutschAPI(ROOT, Hub(), prog=prog, stt=NoSTT(), profile={"id": "t", "name": "T"})
        check_rules()
        check_pack(de)
        check_routes(de, prog)
        check_index(de)
        check_tutor(de)
        de.shutdown(stt=False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{len(FAILED)} failed" + (":\n  " + "\n  ".join(FAILED) if FAILED else ""))
    sys.exit(1 if FAILED else 0)
