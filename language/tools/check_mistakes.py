"""Check the mistake taxonomy (DESIGN §8): the kinds of mistake that aren't a grammar point (content/mistakes.json), the
read-time resolver that files every mistake record under a point (a grammar point's id or a kind), and what reads it
(Today, Progress and Grammar rank the same points; "Practise this" and "See it explained" go where they should), against
a throwaway progress folder. Also: what Claude is offered and how its "point" is checked (an id it wasn't offered falls
back to the topic), the exercises that know their own point, that reading old records never rewrites them, that a
Playground card done again books nothing, that a listening card books no topic, and that guessing is no evidence.

  python3 language/tools/check_mistakes.py
"""

import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "content"
sys.path.insert(0, str(HERE.parent / "app"))
os.environ.setdefault("DEUTSCH_MIND_WORKER", "0")  # (no Learner Mind worker on a throwaway folder: it calls Claude)
import deutsch as D  # noqa: E402
import playground as P  # noqa: E402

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
        return {"state": "off"}


def grammar_ids():
    out = {}
    for f in sorted((ROOT / "units").glob("*.json")):
        u = json.loads(f.read_text(encoding="utf-8"))
        out.update({g["id"]: u["level"] for g in u.get("grammar") or []})
    return out


def check_file():
    data = json.loads((ROOT / "mistakes.json").read_text(encoding="utf-8"))
    cats = data.get("categories") or []
    ids = [c.get("id") for c in cats]
    gids = grammar_ids()
    check(len(cats) >= 5 and len(set(ids)) == len(ids), f"mistakes.json: {len(cats)} kinds, each id once")
    check(all(isinstance(i, str) and re.fullmatch(r"[a-z][a-z-]*", i) for i in ids), "…ids are lower-case slugs")
    check(not set(ids) & set(gids), f"…none is a grammar point's id: {sorted(set(ids) & set(gids))}")
    check(all(c.get("name") and c.get("de") and c.get("hint") for c in cats), "…each has a name, a German name and a hint for Claude")
    bad = []
    for c in cats:
        for k in (c.get("match") or []) + (c.get("after") or []):
            try:
                re.compile(k)
            except re.error as e:
                bad.append(f"{c['id']}: {k} ({e})")
            if k != k.lower():
                bad.append(f"{c['id']}: {k} (topics are matched lower-cased)")
    check(not bad, f"…every pattern compiles and is lower case: {bad}")
    check(ids[-1] == D.MISTAKE_OTHER and not cats[-1].get("match") and not cats[-1].get("after"), '…"other" is last, with no pattern (what fits nothing)')
    check(all(c.get("match") for c in cats[:-1]), "…every other kind has patterns")
    check(all(not c.get("practise") or (c["practise"].startswith("#/de/") and c["practise"][2:] in {"de/" + k if k else "de" for k in D.ACTION_PAGES})
              for c in cats), "…a practise link is one of the app's pages")
    # MISTAKE_KEYS: every target names a point (or a theme) of the course.
    themes = {k for k, *_ in D.GRAMMAR_THEMES}
    dead = [x for _, targets, _ in D.MISTAKE_KEYS for x in targets
            if not (x[1:] in themes if x.startswith("@") else any(g.startswith(x) for g in gids))]
    check(not dead, f"MISTAKE_KEYS: every target is a grammar point (or a theme) of the course: {dead}")


# The real learners' commonest topics (and the ones that used to fit nothing), and the points they are filed under.
PINNED = {
    "Rechtschreibung": {"spelling"}, "Wortschatz": {"vocabulary"}, "Wortwahl": {"vocabulary"}, "Groß- und Kleinschreibung": {"capitalisation"},
    "Großschreibung": {"capitalisation"}, "Groß-/Kleinschreibung": {"capitalisation"}, "Kommasetzung (Infinitivsatz)": {"punctuation"},
    "Zeichensetzung / Verbposition": {"punctuation", "verbposition-v2-v1"}, "Aussprache (ü, End-e)": {"pronunciation"},
    "du / Sie": {"register"}, "du vs. Sie": {"register"}, "Register (Sie/du)": {"register"}, "Briefanrede / Kleinschreibung": {"register", "capitalisation"},
    "Komposita mit Lieblings-": {"vocabulary"}, "Verabschiedung": {"vocabulary"}, "Verbwahl / vollständiger Satz": {"vocabulary", "task"},
    "Präpositionen mit Dativ: in, an, zu, mit, bei, von": {"dativ-praepositionen"}, "Dativ nach mit": {"dativ-praepositionen"}, "zum/zur": {"dativ-praepositionen"},
    "Nebensatz (Verb am Ende)": {"nebensatz-weil-dass"}, "Verbposition (Nebensatz mit weil)": {"nebensatz-weil-dass"},
    "Wortstellung": {"verbposition-v2-v1"}, "Konjunktion wenn vs. wann": {"nebensatz-wenn-als"}, "Nebensatz mit wenn / Sie": {"nebensatz-wenn-als"},
    "Präsens: heißen": {"praesens-heissen-kommen-wohnen"}, "Präsens: ich-Form": {"praesens-regelmaessig"}, "Verb: sein/haben": {"sein-pronomen-w-fragen"},
    "Zeitangaben": {"temporale-angaben-am-um-von-bis"}, "Zeitausdruck": {"temporale-angaben-am-um-von-bis"}, "gern + Verb": {"gern-lieber-am-liebsten"},
    "Mengenangaben": {"moechten-mengenangaben"}, "W-Fragen": {"sein-pronomen-w-fragen"}, "es gibt": {"akkusativ-artikel"},
    "Perfekt (Satzklammer)": {"perfekt-haben-sein"}, "Modalverben und Satzklammer": {"modalverben-koennen-wollen"},
    "Artikel und Rechtschreibung": {"genus-artikel", "spelling"}, "Akkusativ – Possessivartikel": {"akkusativ-artikel", "possessivartikel-nominativ"},
    "Groß- und Kleinschreibung (Nomen)": {"capitalisation"}, "Das Perfekt mit haben und sein": {"perfekt-haben-sein"},
    # A whole word: "vorstellen" is no positional verb, a yes/no question is V1, a modal verb's Präteritum is A2's.
    "Sich vorstellen": {"vocabulary"}, "Bestellen im Café": set(), "Verstehen": set(), "Wo steht das Glas? (stellt/steht)": {"positionsverben-stellen-stehen"},
    "Präposition": {"dativ-praepositionen"}, "Präpositionen": {"dativ-praepositionen"},
    "Ja/Nein-Fragen": {"verbposition-v2-v1"}, "Infinitiv am Satzende (Modalverb)": {"modalverben-koennen-wollen"},
    "Präsens vs. Präteritum (Modalverben)": {"praeteritum-regelmaessig-unregelmaessig"}, "Rechtschreibung / du-Form": {"spelling", "praesens-regelmaessig"},
    # A case's name alone is about its articles; a preposition that takes the dative is the dative prepositions.
    "Akkusativ": {"akkusativ-artikel"}, "Akkusativ (maskulin)": {"akkusativ-artikel"}, "haben + Akkusativ": {"akkusativ-artikel"},
    "es gibt + Akkusativ": {"akkusativ-artikel"}, "Personalpronomen im Akkusativ": {"personalpronomen-akkusativ"},
    "Dativ: Artikel": {"dativ-praepositionen"}, "Dativ Plural": {"dativ-praepositionen"}, "Genus / Dativ feminin": {"genus-artikel", "dativ-praepositionen"},
    "Präposition bei": {"dativ-praepositionen"}, "Lokale Präpositionen (zum Arzt)": {"lokale-praepositionen-nach-in-zu"},
    "Verb + Sprache (ohne Präposition)": {"vocabulary"}, "Modalverb + Infinitiv": {"modalverben-koennen-wollen"},
    # A bare "wann" is a question word, not the wenn/als clause; the subject alone names no point.
    "W-Fragen: wann": {"sein-pronomen-w-fragen"}, "Fragewort (wann/wo)": {"sein-pronomen-w-fragen"},
    "Verbposition / Subjekt": {"verbposition-v2-v1"}, "Subjekt / Wortschatz": {"vocabulary"},
    # A subject or a politeness word ("after" patterns) only when no grammar keyword is there.
    "Familie: Possessivartikel": {"possessivartikel-nominativ"}, "Einkaufen: Akkusativ": {"akkusativ-artikel"}, "Beruf: ohne Artikel": {"genus-artikel"},
    "Bitte (Imperativ)": {"imperativ-sie-du"}, "Imperativ mit bitte": {"imperativ-sie-du"}, "Vorschläge machen (Imperativ)": {"imperativ-sie-du"},
    "in + Dativ (feste Wendungen)": {"dativ-praepositionen"}, "Wortwahl / Familie": {"vocabulary"}, "Feste Wendung": {"vocabulary"},
    "Bitten formulieren": {"register"}, "Kurzantworten": {"vocabulary"}, "Nebensatz nachdem": {"temporale-nebensaetze-nachdem-bevor"},
    # A title's head names its point only when one title has it ("Präsens:" is two).
    "Präsens": {"praesens-regelmaessig"},
}


def check_resolver(de, st):
    pts = de.grammar_index(st)
    count, sure = de._topic_points(pts), de._topic_points(pts, sure=True)
    bad = {t: sorted(count(t)) for t, want in PINNED.items() if count(t) != want}
    check(not bad, f"the commonest real topics are filed under their point: {bad}")
    check(count("Rechtschreibung") == sure("Rechtschreibung") == {"spelling"}, "…a kind of mistake is sure (it never points at a grammar card)")
    check(count("Kommasetzung (Infinitivsatz)") == {"punctuation"}, "…a kind's pattern wins over a grammar keyword in the same part")
    check(count("Quatsch") == set(), "…a topic that fits nothing gets no point (it's filed under other)")
    # point_ids: the grammar points up to the level, then the kinds.
    a1, c1 = de.point_ids(level="A1"), de.point_ids(level="C1")
    gids = grammar_ids()
    check(set(a1) == {g for g, L in gids.items() if L == "A1"} | set(de.categories), "point_ids(A1): A1's grammar points and the kinds")
    check(set(c1) == set(gids) | set(de.categories), "point_ids(C1): every grammar point and the kinds")
    menu = de.point_menu(st)
    check(all(f"\n{g}: " in "\n" + menu for g in de.point_ids(st)) and "wechselpraepositionen-wo-wohin" in menu and "plusquamperfekt" not in menu,
          "the menu Claude is offered lists the learner's ids and the next level's (an A1 learner: A2's, no B1 point)")
    check(de._point({"point": "dativ-praepositionen"}, a1) == "dativ-praepositionen" and de._point({"point": "spelling"}, a1) == "spelling",
          "a point it was offered is taken")
    check(de._point({"point": "wechselpraepositionen-wo-wohin"}, a1) is None and de._point({"point": "Dativ"}, a1) is None
          and de._point({}, a1) is None and de._point("x", a1) is None, "…one it wasn't (above the level, a free word, none) isn't")
    check(de._point({"point": "nebensatz-wenn-als", "topic": "Nebensatz nachdem / Verbposition"}, de.point_ids(level="A2")) is None,
          "…an A2 learner's nachdem clause filed by Claude under wenn/als (B1's wasn't offered): the topic decides")
    check(de._point({"point": "other", "topic": "Nebensatz mit weil"}, a1) is None, '…nor "other" (the topic decides: the resolver may place it)')
    check(de._point({"point": "dativ-praepositionen", "topic": "Wechselpräpositionen"}, a1) is None
          and de._point({"point": "dativ-praepositionen", "topic": "Dativ nach mit"}, a1) == "dativ-praepositionen",
          "…nor a grammar point when the topic is surely about one it wasn't offered (a later level's)")
    for name, schema, key in (("WRITE", D.WRITE_SCHEMA, "errors"), ("DEBRIEF", D.DEBRIEF_SCHEMA, "errors"), ("ASSESS", P.ASSESS_SCHEMA, "errors")):
        item = schema["properties"][key]["items"]
        check("point" in item["required"] and "point" in item["properties"], f"{name}_SCHEMA: each error has a point")
    check("point" in D.EDITOR_SCHEMA["properties"]["cards"]["items"]["properties"], "EDITOR_SCHEMA: a kept card may name its point")


def check_records(de, prog):
    now = int(time.time())
    old = {  # records as older versions wrote them: no "pts"
        "Rechtschreibung": {"n": 5, "last": now - 3600, "hits": [now - 3600 * i for i in range(1, 6)], "tries": [[now - 3600, 0]]},
        "Wortschatz": {"n": 2, "last": now - 40 * 86400, "hits": [now - 40 * 86400] * 2},
        "Dativ nach mit": {"n": 3, "last": now - 7200, "hits": [now - 7200] * 3, "tries": [[now - 7200, 0], [now - 7000, 1], [now - 6000, 0]]},
        "Präpositionen mit Dativ: in, an, zu, mit, bei, von": {"n": 4, "last": now - 86400, "hits": [now - 86400] * 4},
        "Trennbare Verben": {"n": 2, "last": now - 5 * 86400},  # (from before the hits were kept)
        "Quatsch": {"n": 1, "last": now - 10, "hits": [now - 10]},
    }
    st = de.state()
    st["mistakes"] = json.loads(json.dumps(old))
    de.save(st)
    before = (prog / "state.json").read_bytes()
    st = de.state()
    pts = de.grammar_index(st)
    g = de._mistake_groups(st, pts)
    check(g["dativ-praepositionen"]["n"] == 7 and sorted(t for _, t in g["dativ-praepositionen"]["topics"]) ==
          ["Dativ nach mit", "Präpositionen mit Dativ: in, an, zu, mit, bei, von"], "old records: two topics about one point count on it together")
    check(g["spelling"]["n"] == 5 and g["vocabulary"]["n"] == 2 and g["other"]["n"] == 1, "…kinds of mistake, and what fits nothing under other")
    check(g["trennbare-verben-satzklammer"]["n"] == 2 and g["trennbare-verben-satzklammer"]["w"] > 0, "…a record without hits counts by its last")
    check(len(g["dativ-praepositionen"]["tries"]) == 3, "…the tries of every topic on it, for lately")
    top = de.top_mistakes(st, 10)
    check([m["point"] for m in top[:2]] == ["dativ-praepositionen", "spelling"], f"ranked by point, recent ones weigh more: {[m['point'] for m in top]}")
    dat = next(m for m in top if m["point"] == "dativ-praepositionen")
    check(dat["kind"] == "grammar" and dat["topic"].startswith("Präpositionen mit Dativ") and dat["unit"] == "a1-08"
          and dat["practise"] == "#/de/grammar/a1-08/dativ-praepositionen/practice" and dat["href"] == "#/de/grammar/a1-08/dativ-praepositionen",
          "…a grammar point: its title, its page, and Practise this = its Exercises")
    check(dat["lately"] == {"wrong": 2, "of": 3} and dat["labels"][0] == "Präpositionen mit Dativ: in, an, zu, mit, bei, von", "…lately, and the topics it was recorded as, most first")
    idx = de.explainer_index()
    tv = next(m for m in top if m["point"] == "trennbare-verben-satzklammer")
    check(tv["explainers"] and tv["explainers"] == idx["a1-06/trennbare-verben-satzklammer"][:1] + idx["a1-06/trennbare-verben-satzklammer"][1:2],
          "…See it explained: the cards about that point")
    voc = next(m for m in top if m["point"] == "vocabulary")
    sp = next(m for m in top if m["point"] == "spelling")
    check(voc["kind"] == "category" and voc["topic"] == "Words and phrases" and voc["practise"] == "#/de/vocab" and not sp.get("practise") and "explainers" not in sp,
          "…a kind of mistake: its name, and a place to practise only when it has one")
    gp = de.grammar_payload(st)
    check(gp["trips"] == de.top_mistakes(st, 6), "Grammar's What trips you up is the same list as Today's and Progress's")
    by = {p["id"]: p for p in gp["points"]}
    check(by["dativ-praepositionen"]["slips"] == 7 and by["trennbare-verben-satzklammer"]["slips"] == 2, "…and each point's slips are the same counts")
    check(de.overview(st)["mistakes"] == de.top_mistakes(st), "Today's mistakes are top_mistakes")
    code, prog_page = de.get("progress", {})
    check(code == 200 and prog_page["mistakes"][:6] == de.top_mistakes(st, 6), "…and Progress's")
    check((prog / "state.json").read_bytes() == before, "reading them rewrote nothing")

    # New records: the point Claude (or the exercise) named, counted per wrong answer.
    st = de.state()
    de._mistake(st, "Präposition", point="dativ-praepositionen")
    de._mistake(st, "Präposition", point="dativ-praepositionen")
    de._mistake(st, "Präposition", point="no-such-point")
    de._mistake(st, "Präposition", ok=True, point="dativ-praepositionen")
    m = st["mistakes"]["Präposition"]
    check(m["n"] == 3 and m["pts"] == {"dativ-praepositionen": 2}, f"a new record keeps its points per wrong answer, a made-up one not, a right one not: {m}")
    de._mistake(st, "", point="spelling")
    check(st["mistakes"].get("Spelling", {}).get("pts") == {"spelling": 1}, "…no topic: the point's name is the topic")
    g = de._mistake_groups(st)
    check(g["dativ-praepositionen"]["n"] == 10 and sorted(k for k, t in g["dativ-praepositionen"]["topics"] if t == "Präposition") == [1, 2],
          "…its named answers count on that point, the one without a point by its topic (a bare Präposition: the first such point)")
    old_rec = dict(st["mistakes"]["Rechtschreibung"])
    de._mistake(st, "Rechtschreibung", point="spelling")
    check(st["mistakes"]["Rechtschreibung"]["pts"] == {"spelling": 1} and st["mistakes"]["Rechtschreibung"]["n"] == old_rec["n"] + 1
          and de._mistake_groups(st)["spelling"]["n"] == 7, "an old record that gets a new mistake: the new one has its point, the old ones keep their topic's")

    # A new wrong answer filed under a point, on a record whose topic names another: the recency is the named point's.
    st = de.state()
    st["mistakes"] = {"Akkusativ": {"n": 7, "last": now - 10 * 86400, "hits": [now - 10 * 86400] * 7, "tries": [[now - 10 * 86400, 0]]},
                      "Rechtschreibung / Großschreibung": {"n": 10, "last": now - 3600, "hits": [now - 3600] * 10}}
    before = de._mistake_groups(st)["akkusativ-artikel"]
    de._mistake(st, "Akkusativ", point="genus-artikel")
    de._mistake(st, "Akkusativ", point="other")
    g = de._mistake_groups(st)
    acc, gen = g["akkusativ-artikel"], g["genus-artikel"]
    check(st["mistakes"]["Akkusativ"]["pts"] == {"genus-artikel": 1}, f'"other" from Claude is no point: the topic decides that one: {st["mistakes"]["Akkusativ"].get("pts")}')
    check(gen["n"] == 1 and gen["last"] >= now and abs(gen["w"] - 1) < 0.01 and len(gen["tries"]) == 1,
          f"…the named point gets that answer's count, weight, last and try: {gen}")
    check(acc["n"] == 8 and abs(acc["w"] - before["w"] - 1) < 0.01 and len(acc["tries"]) == 2,
          f"…the topic's point keeps its own (and gets the unnamed one), not the named one's: {acc['n']} {acc['w']} vs {before['w']}")
    de._mistake(st, "Akkusativ", point="genus-artikel")
    acc2 = de._mistake_groups(st)["akkusativ-artikel"]
    check(acc2["last"] == acc["last"] and abs(acc2["w"] - acc["w"]) < 0.01, "…another named one doesn't touch the topic's point")
    sp, cap = g["spelling"], g["capitalisation"]
    check(sp["n"] == cap["n"] == 5 and abs(sp["w"] - 5) < 0.1 and abs(cap["w"] - 5) < 0.1,
          f"a topic about two points is shared between them, half each: {sp['n']} {cap['n']}")
    check(abs(sum(x["n"] for x in de._mistake_groups(st).values()) - sum(m["n"] for m in st["mistakes"].values())) < 1e-6,
          "…so the points' counts add up to the wrong answers")
    check(D.DeutschAPI._count(2.5) == 3 and D.DeutschAPI._count(0.5) == 1 and D.DeutschAPI._count(0) == 0, "…shown rounded, one at least")

    # A broad term's guess doesn't follow practice: a right answer on one preposition point moves nothing onto it.
    st = de.state()
    st["mistakes"] = {"Präpositionen": {"n": 4, "last": now - 86400, "hits": [now - 86400] * 4},
                      "Uhrzeit": {"n": 2, "last": now - 86400, "hits": [now - 86400] * 2}}
    before = {p: x["n"] for p, x in de._mistake_groups(st).items()}
    st["units"].setdefault("a1-04", {}).setdefault("ex_ts", {})["temporale-angaben-am-um-von-bis"] = now
    st["units"]["a1-04"].setdefault("ex", {})["temporale-angaben-am-um-von-bis:0"] = True
    check({p: x["n"] for p, x in de._mistake_groups(st).items()} == before == {"dativ-praepositionen": 4, "temporale-angaben-am-um-von-bis": 2},
          f"a broad term is filed by the course, not by what was practised last: {before}")

    # lately: a right answer that names its point counts for it, on an old record with no pts; a shared topic's tries
    # count like its count (half each), so lately never shows more wrong answers than the count.
    st = de.state()
    T = "Präpositionen mit Dativ: in, an, zu, mit, bei, von"
    st["mistakes"] = {T: {"n": 5, "last": now - 3 * 86400, "hits": [now - 3 * 86400] * 5, "tries": [[now - 3 * 86400, 0]] * 5},
                      "Dativ: Artikel": {"n": 2, "last": now - 86400, "hits": [now - 86400] * 2, "tries": [[now - 86400, 0]] * 2},
                      "Wortstellung / Modalverb": {"n": 4, "last": now - 86400, "hits": [now - 86400] * 4, "tries": [[now - 86400, 0]] * 4}}
    for _ in range(3):
        de._mistake(st, T, ok=True, point="dativ-praepositionen")
    de._mistake(st, "Dativ: Artikel", ok=True, point="genus-artikel")  # (a point with no group: the topic's points get it)
    top = {m["point"]: m for m in de.top_mistakes(st, 10)}
    check(top["dativ-praepositionen"]["lately"] == {"wrong": 6, "of": 10} and top["dativ-praepositionen"]["n"] == 7,
          f"…right answers on the point count in lately, the one filed under a point with no mistakes too: {top['dativ-praepositionen']['lately']}")
    mv = top["modalverben-koennen-wollen"]
    check(mv["n"] == 2 and mv["lately"] == {"wrong": 2, "of": 2}, f"…a shared topic's tries are shared like its count: {mv['n']} {mv['lately']}")
    # last: when every kept hit was filed under a named point, the topic's older ones have no known date (not a borrowed one).
    st["mistakes"] = {"Akkusativ": {"n": 34, "last": now - 11 * 86400, "hits": [now - d * 86400 for d in range(40, 10, -1)],
                                    "pts": {"genus-artikel": 30}, "pts_hits": {"genus-artikel": [now - d * 86400 for d in range(40, 10, -1)]}}}
    g = de._mistake_groups(st)
    check(g["akkusativ-artikel"]["n"] == 4 and g["akkusativ-artikel"]["last"] == 0 and g["genus-artikel"]["last"] == now - 11 * 86400,
          f"…the topic's share has no date then, the named point its own: {g['akkusativ-artikel']['last']}")

    # The exercises that know their point: a unit's grammar exercise, a rule's fresh exercise, an explainer card's.
    st = de.state()
    st["mistakes"] = {}
    de.save(st)
    de.post("unit/a1-08/answer", {"key": "dativ-praepositionen:3", "ok": False, "topic": "Dativ"})
    de.post("unit/a1-08/answer", {"key": "w:3", "ok": False, "topic": "Wortschatz"})
    st = de.state()
    check(st["mistakes"]["Dativ"].get("pts") == {"dativ-praepositionen": 1} and "pts" not in st["mistakes"]["Wortschatz"],
          "a unit's grammar exercise files its mistake under its point (a word's, by its topic)")
    (prog / "generated").mkdir(exist_ok=True)
    (prog / "generated" / "fresh.json").write_text(json.dumps({"a1-08/dativ-praepositionen": {"set": 0, "exercises": [{"type": "gap"}], "answered": {}}}), encoding="utf-8")
    de.post("grammar/a1-08/dativ-praepositionen/fresh/answer", {"i": 0, "ok": False, "topic": "Präposition mit"})
    check(de.state()["mistakes"]["Präposition mit"].get("pts") == {"dativ-praepositionen": 1}, "…a rule's fresh exercise too")


def check_claude_paths(de, prog):
    """Claude's answers, faked: the point it names is kept when it was offered, and the topic decides otherwise."""
    st = de.state()
    st["mistakes"] = {}
    st["settings"]["auto_cards"] = True
    de.save(st)
    asked = []
    out = {"corrected": "x", "scores": {"task": 3, "coherence": 3, "vocabulary": 3, "structures": 3}, "band": 1.5, "summary": "s",
           "next_focus": "n", "model_text": "m", "errors": [
               {"wrong": "mit der Bus", "right": "mit dem Bus", "why": "w", "topic": "Dativ", "point": "dativ-praepositionen"},
               {"wrong": "nachdem ich esse", "right": "nachdem ich gegessen hatte", "why": "w", "topic": "Plusquamperfekt", "point": "plusquamperfekt"},
               {"wrong": "Hund", "right": "Hunde", "why": "w", "topic": "Rechtschreibung", "point": "Spelling!"}]}

    def fake(prompt, schema, system, **kw):
        asked.append((prompt, schema))
        if schema is D.WRITE_SCHEMA:
            return json.loads(json.dumps(out))
        raise RuntimeError("no Claude here")
    real, curate = D.claude_json.ask, D.DeutschAPI.curate_async
    D.claude_json.ask, D.DeutschAPI.curate_async = fake, lambda self: None
    try:
        rec = de._do_write({"task": "Ein Brief", "text": "Ich fahre mit der Bus. Hund."})
    finally:
        D.claude_json.ask, D.DeutschAPI.curate_async = real, curate
    prompt = asked[0][0]
    check("dativ-praepositionen: " in prompt and "spelling: Spelling" in prompt, "writing feedback: Claude is offered the points")
    st = de.state()
    check(st["mistakes"]["Dativ"].get("pts") == {"dativ-praepositionen": 1}, "…the point it named is kept")
    check("pts" not in st["mistakes"]["Rechtschreibung"], "…one that isn't an id isn't: the topic decides")
    check("Plusquamperfekt" not in st["mistakes"] and (st.get("parked_mistakes") or {}).get("Plusquamperfekt", {}).get("level") == "B1",
          "…one above the learner's level (a B1 point in an A1 learner's text) is counted apart, not a weakness (parked_mistakes)")
    g = de._mistake_groups(st)
    check("plusquamperfekt" not in g and g["spelling"]["n"] == 1, "…and the topic still files the rest (MISTAKE_KEYS, the kinds)")
    cards = de.cards()
    check(cards["m:mit der bus"].get("point") == "dativ-praepositionen" and "point" not in cards["m:hund"], "the mistake card keeps the checked point")
    check([e.get("point") for e in rec["feedback"]["errors"]] == ["dativ-praepositionen", None, None], "…and so does the feedback's record")
    # The card editor: its point when it's one it was offered, else the card's own.
    card = dict(cards["m:mit der bus"])
    de._apply_edit(card, {"action": "keep", "type": "gap", "prompt": "Ich fahre mit ___ Bus.", "answers": ["dem"], "point": "spelling"}, cards, de.point_ids(st))
    check(card.get("point") == "spelling", "the card editor may re-file a card")
    card = dict(cards["m:mit der bus"])
    de._apply_edit(card, {"action": "keep", "type": "gap", "prompt": "Ich fahre mit ___ Bus.", "answers": ["dem"], "point": "nope"}, cards, de.point_ids(st))
    check(card.get("point") == "dativ-praepositionen", "…a point it wasn't offered leaves the card's own")
    ex = de.card_explainers(st, [{"id": "a", "topic": "Quatsch", "point": "trennbare-verben-satzklammer"}, {"id": "b", "topic": "Quatsch", "point": "spelling"}])
    check(ex.get("a") and "b" not in ex, "a mistake card's own point finds its explainers (a kind has none)")
    ex = de.card_explainers(st, [{"id": "c", "topic": "Trennbare Verben", "point": "spelling"}, {"id": "d", "topic": "Trennbare Verben"}])
    check("c" not in ex and ex.get("d"), "…a card re-filed as a kind isn't explained by its topic; one with no point is")
    lh = de.leech_help(st, [{"id": "c", "kind": "mistake", "topic": "Trennbare Verben", "point": "spelling"}])
    check(lh["c"]["points"] == [] and lh["c"]["explainers"] == [], "…and leech help agrees")
    # A Playground card's assessment: the errors' points, checked, and a missed topic keeps its error's point.
    st = de.state()
    st["mistakes"] = {}
    de.save(st)
    card = {"spec": {"type": "write", "level": "A1", "title": "t"}, "result": P._clean_result({"score": 0.5, "errors": [
        {"wrong": "a", "right": "b", "why": "w", "topic": "Akkusativ", "point": "akkusativ-artikel"},
        {"wrong": "c", "right": "d", "why": "w", "topic": "Plural", "point": "C1-thing"}], "missed_topics": ["Akkusativ"]})}
    check(card["result"]["errors"][0]["point"] == "akkusativ-artikel", "_clean_result keeps an error's point")
    de.playground._record(card, "playground x #1")
    st = de.state()
    check(st["mistakes"]["Akkusativ"].get("pts") == {"akkusativ-artikel": 1} and "pts" not in st["mistakes"]["Plural"],
          "a Playground card files its errors under the points its assessment named, when they're valid")


def check_repeats(de):
    """A card done again (a repeat, a saved card tried again) is no evidence of their level: no skill estimate, an assessed
    card's band included, and no topic booked as missed or got right. A card saved while open: its session's result is
    its saved card's first try, so its first try from Saved is a repeat (and done from Saved first, the session's is)."""
    pg = de.playground
    st = de.state()
    st["mistakes"], st["evidence"] = {}, []
    de.save(st)
    essay = {"spec": {"type": "essay", "level": "B1", "title": "e"}, "result": P._clean_result({"score": 0.8, "band": 3.2})}
    pg._record(essay, "drill d1", again=True)
    check(de.state()["evidence"] == [], "an assessed card done again: its band is no evidence")
    pg._record(essay, "drill d1")
    check([e["band"] for e in de.state()["evidence"]] == [3.2], "…done the first time, it is")
    gaps = lambda r: {"spec": {"type": "gap_text", "level": "A1", "title": "g"}, "result": P._clean_result(r)}
    pg._record(gaps({"score": 0.5, "missed_topics": ["Akkusativ"]}), "drill d2")
    n = lambda t: (de.state()["mistakes"].get(t) or {}).get("n", 0)
    tries = lambda t: len((de.state()["mistakes"].get(t) or {}).get("tries") or [])
    check(n("Akkusativ") == 1, "(a missed topic is booked)")
    pg._record(gaps({"score": 0.5, "missed_topics": ["Akkusativ", "Plural"], "right_topics": ["Akkusativ"]}), "drill d2", again=True)
    pg._record(gaps({"score": 1, "right_topics": ["Akkusativ"]}), "drill d2", again=True)
    check(n("Akkusativ") == 1 and tries("Akkusativ") == 1 and "Plural" not in de.state()["mistakes"],
          "a card done again books no topic missed, nor one got right (remembered answers)")
    ex = {"type": "exercises", "title": "x", "level": "A1", "intro": "Fill the gaps.", "items": [
        {"type": "gap", "prompt": "Ich ___ Anna.", "answers": ["bin"]}, {"type": "gap", "prompt": "Du ___ Tom.", "answers": ["bist"]},
        {"type": "gap", "prompt": "Er ___ hier.", "answers": ["ist"]}]}
    sid = pg.new({})["id"]
    pg.add_card(sid, dict(ex))
    did = pg.save_drill({"sid": sid, "n": 1})["drill"]["id"]
    pg.submit(sid, 1, {"score": 0.5, "summary": "x", "missed_topics": ["Plural"]})
    drill = next(x for x in pg.drills()["items"] if x["id"] == did)
    check([a["score"] for a in drill["attempts"]] == [0.5] and n("Plural") == 1,
          "a card saved while open: done in its session, that is its saved card's first attempt, and booked")
    pg.drill_attempt(did, {"score": 0, "missed_topics": ["Plural"]})
    check(n("Plural") == 1, "…so its first try from Saved is a repeat: nothing booked")
    pg.add_card(sid, dict(ex, title="y"))
    did = pg.save_drill({"sid": sid, "n": 2})["drill"]["id"]
    pg.drill_attempt(did, {"score": 0, "missed_topics": ["Plural"]})
    check(n("Plural") == 2, "a card saved while open and tried from Saved first: that try is booked")
    pg.submit(sid, 2, {"score": 0, "summary": "x", "missed_topics": ["Plural"]})
    drill = next(x for x in pg.drills()["items"] if x["id"] == did)
    check(n("Plural") == 2 and len(drill["attempts"]) == 1, "…then done in its session, that is the repeat (nothing booked, no attempt added)")
    pg.add_card(sid, dict(ex, title="z"))
    did = pg.save_drill({"sid": sid, "n": 3})["drill"]["id"]
    pg.submit(sid, 3, {"score": 0, "summary": "x", "missed_topics": ["Plural"]})
    d = pg.drills()
    next(x for x in d["items"] if x["id"] == did)["attempts"] = []  # (saved open before the session's result was kept)
    de._write(pg.dir / "drills.json", d)
    pg.drill_attempt(did, {"score": 0, "missed_topics": ["Plural"]})
    check(n("Plural") == 3, "a card saved open before that, done in its session: its first try from Saved is a repeat")
    s = pg.session(sid)
    s["cards"].append({**s["cards"][-1], "n": 4, "state": "open", "again": f"{sid}#1", "result": None, "drill": None})
    pg._save(s)
    did = pg.save_drill({"sid": sid, "n": 4})["drill"]["id"]
    pg.submit(sid, 4, {"score": 0, "summary": "x", "missed_topics": ["Plural"]})
    drill = next(x for x in pg.drills()["items"] if x["id"] == did)
    check(n("Plural") == 3 and [a["score"] for a in drill["attempts"]] == [0],
          "a repeat saved open and done in its session books nothing, and that is its saved card's first attempt")


def check_guessing(de):
    """A card picked from options isn't evidence of what guessing gives: only the score above chance counts (half right
    on pairs of words shows nothing; a typed card's score counts whole)."""
    pg = de.playground
    st = de.state()
    st["evidence"] = []
    de.save(st)
    ear = {"type": "ear", "level": "A2", "title": "e", "pairs": [{"options": ["Hütte", "Hüte"], "answer": 0}] * 6}
    rec = lambda spec, score: (pg._record({"spec": spec, "result": P._clean_result({"score": score})}, "drill d9"), de.state()["evidence"][-1:])[1]
    check(rec(ear, 0.5) == [] and rec(ear, 0.4) == [], "an ear card half right (pairs of words: chance) is no evidence")
    check([e["band"] for e in rec(ear, 5 / 6)] == [2.12], "…five of six right counts as two of three beyond chance: a bit below its level")
    st = de.state()
    st["evidence"] = []
    de.save(st)
    q = {"prompt": "?", "options": ["a", "b", "c", "d"], "answer": 0}
    check([e["band"] for e in rec({"type": "reading", "level": "A2", "title": "r", "questions": [q] * 4}, 0.75)] == [2.12],
          "a reading card's four-option questions, three of four right: two of three beyond chance")
    ex = {"type": "exercises", "level": "A2", "title": "x", "items": [{"type": "gap", "prompt": "Ich ___ da.", "answers": ["bin"]}] * 4}
    check([e["band"] for e in rec(ex, 0.5)] == [2.12], "typed items: the score counts whole (guessing gets nothing)")
    check(P._chance({"items": [{"type": "gap"}, {"type": "choice", "options": ["a", "b"]}]}) == 0.25 and P._chance({"sentences": ["x"]}) == 0,
          "…and a batch with choice items among them: chance is theirs only")


def check_listening():
    """A missed listening question, dictation sentence or pair of words is hearing, not grammar: cards/listen.js sends
    no missed topic (the card's focus tags were booked as weaknesses)."""
    js = (HERE.parent / "static" / "js" / "cards" / "listen.js").read_text(encoding="utf-8")
    check("missed_topics" not in js.replace("(no missed_topics", "") and "spec.focus" not in js,
          "a listening, dictation or ear card books no topic as missed (its focus isn't a grammar weakness)")
    check('itemError("", r.given, sents[i])' in js, "…a dictation sentence written wrong is still a review card, with no topic")


def main():
    tmp = Path(tempfile.mkdtemp(prefix="check-mistakes-"))
    try:
        prog = tmp / "progress"
        prog.mkdir()
        (prog / "state.json").write_text(json.dumps({"mistakes": {}, "evidence": []}), encoding="utf-8")
        de = D.DeutschAPI(ROOT, Hub(), prog=prog, stt=NoSTT(), profile={"id": "t", "name": "T"})
        check_file()
        check_resolver(de, de.state())
        check_records(de, prog)
        check_repeats(de)
        check_listening()
        check_guessing(de)
        check_claude_paths(de, prog)
        de.shutdown(stt=False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{len(FAILED)} failed" + (":\n  " + "\n  ".join(FAILED) if FAILED else ""))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
