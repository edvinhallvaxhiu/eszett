"""Check the mistake taxonomy (DESIGN §8): the kinds of mistake that aren't a grammar point (content/mistakes.json), the
read-time resolver that files every mistake record under a point (a grammar point's id or a kind), and what reads it
(Today, Progress and Grammar rank the same points; "Practise this" and "See it explained" go where they should), against
a throwaway progress folder. Also: what Claude is offered and how its "point" is checked (an id it wasn't offered falls
back to the topic), the exercises that know their own point, that reading old records never rewrites them, that a
Playground card done again books nothing, that a listening card books no topic, and that guessing is no evidence. And the
mistake cards a text makes: a mistake made again whose card is known for good comes back into Review; two corrections of
one wrong span are two cards; the feedback says what became of the corrections; a rewrite is feedback only.

  python3 language/tools/check_mistakes.py
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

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

    # Claude's "that's right too" on a wrong answer takes back the slip it counted; its "wrong too" adds nothing.
    de.post("unit/a1-08/answer", {"key": "dativ-praepositionen:5", "ok": False, "topic": "Dativ"})
    de.post("unit/a1-08/answer", {"key": "dativ-praepositionen:5", "ok": True, "topic": "Dativ", "judged": True})
    m = de.state()["mistakes"]["Dativ"]
    check(m["n"] == 1 and m.get("pts") == {"dativ-praepositionen": 1} and len(m["hits"]) == 1 and [t[1] for t in m["tries"]] == [0, 1],
          f"a unit exercise judged right after all: its slip taken back, a right try counted ({m})")
    de.post("unit/a1-08/answer", {"key": "dativ-praepositionen:6", "ok": False, "topic": "Dativ"})
    de.post("unit/a1-08/answer", {"key": "dativ-praepositionen:6", "ok": False, "topic": "Dativ", "judged": True})
    check(de.state()["mistakes"]["Dativ"]["n"] == 2, "…judged wrong too: counted once, not twice")
    de.post("grammar/a1-08/dativ-praepositionen/fresh/answer", {"i": 0, "ok": True, "topic": "Präposition mit", "judged": True})
    check("Präposition mit" not in de.state()["mistakes"], "…a rule's fresh exercise too (its one slip taken back, the entry gone)")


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
    st = de.state()
    st["evidence"] = [{"skill": "lesen", "band": 3.6, "src": "x", "ts": "2026-01-01T00:00:00"}] * 5
    de.save(st)
    rf = {"type": "reading", "level": "A2", "title": "rf", "questions": [{"prompt": "?", "options": ["Richtig", "Falsch"], "answer": 0}] * 10}
    check(rec(rf, 0.8)[0]["band"] == 3.6, "an A2 reading card of Richtig/Falsch, eight of ten right, for a B1 reader: a warm-up done well, "
          "no evidence (done well goes by the score, though it's only 0.6 above chance)")
    check([e["band"] for e in rec(rf, 0.7)] == [1.75], "…seven of ten right on it (0.4 above chance): not done well, so it counts, well below its level")


def check_listening():
    """A missed listening question, dictation sentence or pair of words is hearing, not grammar: cards/listen.js sends
    no missed topic (the card's focus tags were booked as weaknesses)."""
    js = (HERE.parent / "static" / "js" / "cards" / "listen.js").read_text(encoding="utf-8")
    check("missed_topics" not in js.replace("(no missed_topics", "") and "spec.focus" not in js,
          "a listening, dictation or ear card books no topic as missed (its focus isn't a grammar weakness)")
    check('itemError("", r.given, sents[i])' in js, "…a dictation sentence written wrong is still a review card, with no topic")


def mistake_card(cid, wrong, right, **kw):
    """A mistake card as the editor and Review leave it: kept, in review, with a memory."""
    return {"id": cid, "kind": "mistake", "front": wrong, "back": right, "topic": "Dativ", "curated": True, "task": "fix", "prompt": wrong,
            "answers": [right], "state": "review", "due": time.time() + 86400 * 30, "last": time.time() - 86400 * 9, "s": 30.0, "d": 5.0,
            "reps": 5, "lapses": 0, "streak": 3, **kw}


def check_again(de):
    """A mistake made again that has a card (_mistake_again): known for good, it is back in Review due now with its memory
    kept; merged, the card it was merged into comes back; dropped by the editor, nothing; in Review, nothing."""
    cards = de.cards()
    for k in [k for k in cards if k.startswith("m:")]:
        del cards[k]
    now = time.time()
    cards["m:mit der zug"] = mistake_card("m:mit der zug", "mit der Zug", "mit dem Zug")
    change = de._editor_log(cards["m:mit der zug"], "retired", "right three times in a row, the last after a week or more")
    cards["m:mit der zug"].update(suspended=True, retired=now - 86400)
    cards["m:mit die bahn"] = mistake_card("m:mit die bahn", "mit die Bahn", "mit der Bahn")
    # (a correction of punctuation only makes no card, check_no_cards: the merged one is a real mistake)
    cards["m:mit den bahn"] = mistake_card("m:mit den bahn", "mit den Bahn", "mit der Bahn", curated=True, suspended=True, merged_into="m:mit die bahn")
    cards["m:mit die bahn"].update(suspended=True, retired=now - 86400)
    cards["m:ich bin gegangen"] = mistake_card("m:ich bin gegangen", "ich bin gegangen", "ich ging", suspended=True, dropped="not a real mistake")
    cards["m:in die schule"] = mistake_card("m:in die schule", "in die Schule", "in der Schule")
    due = cards["m:in die schule"]["due"]
    de.save_cards(cards)
    curate = D.DeutschAPI.curate_async
    D.DeutschAPI.curate_async = lambda self: None
    try:
        made = de._mistake_cards([{"wrong": "mit der Zug", "right": "mit dem Zug", "topic": "Dativ"},
                                  {"wrong": "mit den Bahn", "right": "mit der Bahn", "topic": "Dativ"},
                                  {"wrong": "ich bin gegangen", "right": "ich ging", "topic": "Präteritum"},
                                  {"wrong": "in die Schule", "right": "in der Schule", "topic": "Dativ"}], "writing 20261212-100000")
    finally:
        D.DeutschAPI.curate_async = curate
    cards = de.cards()
    c = cards["m:mit der zug"]
    check(made == [] and not c.get("suspended") and not c.get("retired") and c["due"] <= time.time() and c["s"] == 30.0 and c["reps"] == 5
          and c["streak"] == 3 and c["returned"].get("was") == "retired" and c["returned"].get("where") == "writing",
          "a mistake known for good, made again: back in Review due now, its memory and its right answers in a row kept, its face saying where")
    m = cards["m:mit die bahn"]
    check(not m.get("suspended") and m["due"] <= time.time() and cards["m:mit den bahn"].get("merged_into") == "m:mit die bahn",
          "…one merged into another card: that card comes back, the merged one stays merged")
    check(cards["m:ich bin gegangen"].get("suspended") and cards["m:ich bin gegangen"].get("dropped") and "returned" not in cards["m:ich bin gegangen"],
          "…one the card editor dropped: the drop stands")
    check(cards["m:in die schule"]["due"] == due and "returned" not in cards["m:in die schule"], "…one in Review: left as it is")
    row = next((r for r in de.editor_status()["recent"] if r["change"] == change), {})
    check(row.get("back") is True, f"…and the change that retired it says it is back in the reviews, with no Undo ({row.get('back')})")
    try:
        de.editor_undo(change)
        refused = False
    except ValueError:
        refused = True
    check(refused, "…and its Undo is refused")
    node = shutil.which("node")
    if node:  # (review.js returnedText: what the card's face says)
        js = (HERE.parent / "static" / "js" / "review.js").read_text(encoding="utf-8")
        code = js[js.index("const RETURNED_WHERE"):js.index("\n", js.index("const returnedText"))]
        code = code + js[js.index("\n", js.index("const returnedText")):].split(";\n", 1)[0] + ";\n"
        done = subprocess.run([node, "-e", code + 'console.log(JSON.stringify([returnedText({why: "missed", where: "writing"}, {kind: "mistake"}), '
                               'returnedText({why: "missed", where: "writing"}, {kind: "word"})]))'], capture_output=True, text=True)
        out = json.loads(done.stdout) if done.returncode == 0 else None
        check(out == ["you made it again in your writing", "your writing feedback named it"], f"…its face: \"Back in Review: you made it again in your writing\" ({out or done.stderr[:200]})")
    # A conversation's error the learner drops as misheard (session_error_drop) wasn't made again: the card it brought
    # back leaves again as it was; undo brings it back once more.
    sid, out_at = "20261212-090000", now - 86400 * 3
    cards = de.cards()
    cards["m:zu der bahnhof"] = mistake_card("m:zu der bahnhof", "zu der Bahnhof", "zum Bahnhof", suspended=True, retired=out_at)
    was_due = cards["m:zu der bahnhof"]["due"]
    de.save_cards(cards)
    err = {"you_said": "zu der Bahnhof", "better": "zum Bahnhof", "why": "w", "topic": "Dativ"}
    (de.prog / "sessions").mkdir(parents=True, exist_ok=True)
    (de.prog / "sessions" / f"{sid}.json").write_text(json.dumps({"id": sid, "title": "Am Bahnhof", "turns": [], "debrief": {"errors": [err]}}))
    curate = D.DeutschAPI.curate_async
    D.DeutschAPI.curate_async = lambda self: None
    try:
        de._mistake_cards([err], f"speaking {sid}")
        came = dict(de.cards()["m:zu der bahnhof"])
        de.session_error_drop(de.state(), sid, {"i": 0})
        left = dict(de.cards()["m:zu der bahnhof"])
        de.session_error_drop(de.state(), sid, {"i": 0, "undo": True})
        again = dict(de.cards()["m:zu der bahnhof"])
    finally:
        D.DeutschAPI.curate_async = curate
    check(not came.get("suspended") and left.get("suspended") and left.get("retired") == out_at and left.get("due") == was_due and "returned" not in left
          and not again.get("suspended") and (again.get("returned") or {}).get("where") == "speaking",
          "…an error of a conversation dropped as misheard: the card it brought back is known for good again as it was; undo brings it back")
    cards = de.cards()
    gone = mistake_card("m:am montag ich", "am Montag ich", "am Montag habe ich")
    change = de._editor_log(gone, "retired", "right three times in a row, the last after a week or more")
    cards.pop(gone["id"], None)  # (deleted from the card list since)
    de.save_cards(cards)
    row = next((r for r in de.editor_status()["recent"] if r["change"] == change), {})
    check(row and "back" not in row, f"…a retired mistake card deleted since isn't said to be back in the reviews ({row.get('back')})")


def check_ids(de):
    """Two different corrections of the same short wrong span are two cards; the first keeps "m:" and the span (every
    card made before has that id), the other's id carries the right form too, as a short stable hash."""
    cards = de.cards()
    cards["m:der"] = mistake_card("m:der", "der", "die")  # (one made before: its id stays)
    de.save_cards(cards)
    curate = D.DeutschAPI.curate_async
    D.DeutschAPI.curate_async = lambda self: None
    try:
        made = de._mistake_cards([{"wrong": "der", "right": "dem", "topic": "Dativ"}, {"wrong": "der", "right": "Die.", "topic": "Artikel"},
                                  {"wrong": "den", "right": "dem", "topic": "Dativ"}, {"wrong": "den", "right": "der", "topic": "Dativ"}], "writing 20261212-110000")
        again = de._mistake_cards([{"wrong": "der", "right": "dem!", "topic": "Dativ"}, {"wrong": "den", "right": "der", "topic": "Dativ"}], "writing 20261212-120000")
    finally:
        D.DeutschAPI.curate_async = curate
    cards = de.cards()
    alt = "m:der|" + hashlib.sha1(b"dem").hexdigest()[:8]
    check(made[0] == alt and cards[alt]["back"] == "dem" and cards["m:der"]["back"] == "die" and len(made) == 3,
          f"der → dem beside a card for der → die: a card of its own, whose id carries the right form ({made})")
    check(made[1:] == ["m:den", "m:den|" + hashlib.sha1(b"der").hexdigest()[:8]],
          "…two corrections of one span in the same text: two cards, the first under the span alone")
    check(again == [] and D.mistake_id(cards, "der", "die") == "m:der" and D.mistake_id(cards, "der", "Dem.") == alt,
          "…the same correction again (capitals and punctuation aside) is the same card")


def fake_write(de, out, req):
    """_do_write with Claude's feedback faked as `out`, the card editor not started. -> the record."""
    real, curate = D.claude_json.ask, D.DeutschAPI.curate_async
    D.claude_json.ask = lambda prompt, schema, system, **kw: json.loads(json.dumps(out))
    D.DeutschAPI.curate_async = lambda self: None
    try:
        return de._do_write(req)
    finally:
        D.claude_json.ask, D.DeutschAPI.curate_async = real, curate


def cards_line(n):
    """write.js cardsLine(n), run in node: the feedback's line on what became of the corrections."""
    js = (HERE.parent / "static" / "js" / "write.js").read_text(encoding="utf-8")
    code = js[js.index("export function cardsLine("):].replace("export function", "function", 1).split("\n}\n", 1)[0] + "\n}\n"
    done = subprocess.run([shutil.which("node"), "-e", code + f"console.log(JSON.stringify(cardsLine({json.dumps(n)})))"], capture_output=True, text=True)
    return json.loads(done.stdout) if done.returncode == 0 else f"(node: {done.stderr[:200]})"


def check_tally(de):
    """The feedback says what really became of the corrections: how many became cards, came back, already had one, wait
    for a later level, are a capital letter only, or were past the most a text makes; or that the setting is off."""
    st = de.state()
    st["settings"]["auto_cards"] = True
    de.save(st)
    cards = de.cards()
    cards["m:mit der zug"].update(suspended=True, retired=time.time())  # (known for good again since check_again)
    de.save_cards(cards)
    errs = [{"wrong": "mit der Zug", "right": "mit dem Zug", "why": "w", "topic": "Dativ", "point": "", "level": "A1"},
            {"wrong": "in die Schule", "right": "in der Schule", "why": "w", "topic": "Dativ", "point": "", "level": "A1"},
            {"wrong": "ich habe ein haus", "right": "ich habe ein Haus", "why": "w", "topic": "Großschreibung", "point": "", "level": "A1"},
            {"wrong": "nachdem ich esse", "right": "nachdem ich gegessen hatte", "why": "w", "topic": "Plusquamperfekt", "point": "plusquamperfekt", "level": "B1"}]
    errs += [{"wrong": f"Fehler {i}", "right": f"Fehlerchen {i}", "why": "w", "topic": "Wortschatz", "point": "", "level": "A1"} for i in range(11)]
    out = {"corrected": "x", "scores": {"task": 3, "coherence": 3, "vocabulary": 3, "structures": 3}, "band": 1.5, "summary": "s",
           "next_focus": "n", "model_text": "m", "errors": errs}
    rec = fake_write(de, out, {"task": "Ein Brief", "text": "Ich fahre mit der Zug in die Schule. ich habe ein haus."})
    want = {"back": 1, "had": 1, "caps": 1, "later": 1, "new": 8, "over": 3, "max": D.MISTAKE_CARDS}
    check(rec.get("cards") == want and json.loads((de.prog / "writing" / f"{rec['id']}.json").read_text()).get("cards") == want,
          f"a text's record keeps what became of its corrections as cards ({rec.get('cards')})")
    if shutil.which("node"):
        line = cards_line(rec["cards"])
        check(line.startswith("Of your corrections, 8 became review cards; 1 came back into Review") and "1 already has a card; 1 waits for a later level" in line
              and "1 is a capital letter only" in line and line.endswith("the last 3 made no cards (a text makes 12 at most)."), f"…and the feedback says so: {line}")
        check(cards_line(None) == "" and cards_line({"off": True}).startswith("Corrections don't become review cards"),
              "…nothing for a text marked before it was kept; with the setting off, that they don't become cards")
    cjs = (HERE.parent / "static" / "js" / "common.js").read_text(encoding="utf-8")
    check(not any(k.startswith("m:ich habe ein haus") for k in de.cards()) and "if (g.toLowerCase() === n.toLowerCase()) return pass(a, { caps: true });" in cjs,
          "a correction of capitals only makes no card, on purpose: Review's check never fails capitals (common.js), so the card could never be failed")
    import tandem_know as TK
    said = next((x for x in TK.res_write(SimpleNamespace(de=de), rec["id"]).splitlines() if x.startswith("As review cards: ")), "")
    check(said == "As review cards: 8 new, 1 back in Review (made again), 1 had one, 1 parked for a later level, 1 a capital only (no card), 3 past the 12 a text makes",
          f"…and Tandem's teacher reads it in get_result write: ({said!r})")
    st = de.state()
    st["settings"]["auto_cards"] = False
    de.save(st)
    rec = fake_write(de, {**out, "errors": errs[:2]}, {"task": "Ein Brief", "text": "Ich fahre mit der Zug."})
    st["settings"]["auto_cards"] = True
    de.save(st)
    check(rec.get("cards") == {"off": True}, "…and with the setting off the record says so")
    wjs = (HERE.parent / "static" / "js" / "write.js").read_text(encoding="utf-8")
    check("Your corrections are now review cards" not in wjs and "cardsLine(rec.cards)" in wjs, "the feedback no longer says every correction is a review card")


def check_no_cards(de):
    """A correction of punctuation only, or of punctuation and capitals, makes no card (Review's check passes the wrong
    text, so the card could never be failed), and the feedback says so; the same error twice in one text is one card,
    told once (not "already has a card": there was none before this text)."""
    curate = D.DeutschAPI.curate_async
    D.DeutschAPI.curate_async = lambda self: None
    n = {}
    try:
        made = de._mistake_cards([{"wrong": "nach hause", "right": "nach Hause.", "topic": "Großschreibung"},
                                  {"wrong": "ich glaube dass", "right": "ich glaube, dass", "topic": "Komma"},
                                  {"wrong": "geht's", "right": "gehts", "topic": "Apostroph"},
                                  {"wrong": "zum Fußball Spiel", "right": "zum Fußball-Spiel", "topic": "Bindestrich"},
                                  {"wrong": "mit die Bus", "right": "mit dem Bus", "topic": "Dativ"},
                                  {"wrong": "mit die Bus", "right": "mit dem Bus", "topic": "Dativ"}], "writing 20261212-130000", None, n)
    finally:
        D.DeutschAPI.curate_async = curate
    cards = de.cards()
    check(made == ["m:zum fußball spiel", "m:mit die bus"] and not any(k.startswith(("m:nach hause", "m:ich glaube dass", "m:geht's")) for k in cards),
          f"a correction of punctuation only, or punctuation and capitals, makes no card; a hyphen Review does check makes one ({made})")
    check(n == {"punct": 3, "new": 2}, f"…and the same error twice in one text is one card, not one said to have had a card before ({n})")
    if shutil.which("node"):
        line = cards_line(n)
        check(line == "Of your corrections, 2 became review cards; 3 are punctuation only (or punctuation and capitals): no cards, as Review doesn't mark either wrong.",
              f"…and the feedback says so: {line}")


def check_rewrite(de):
    """A rewrite (Check again, rewrite_of) is feedback only: no writing evidence, its errors that the text it rewrites had
    aren't counted again nor carded, and only a new error is."""
    st = de.state()
    st["mistakes"], st["evidence"] = {}, []
    de.save(st)
    one = {"wrong": "seit drei Jahre", "right": "seit drei Jahren", "why": "w", "topic": "Dativ Plural", "point": "", "level": "A1"}
    two = {"wrong": "wegen den Regen", "right": "wegen des Regens", "why": "w", "topic": "Genitiv", "point": "", "level": "A1"}
    out = {"corrected": "x", "scores": {"task": 2, "coherence": 2, "vocabulary": 2, "structures": 2}, "band": 1.5, "summary": "s",
           "next_focus": "n", "model_text": "m", "errors": [one]}
    took = []  # (what the Learner Mind was given: its evidence, mind.take, and the maintainer's ingest jobs, mind.enqueue)
    real_take, real_enqueue = de.mind.take, de.mind.enqueue
    de.mind.take = lambda out, src, role, **kw: took.append(("take", src))
    de.mind.enqueue = lambda kind, ref, **kw: took.append((kind, ref))
    try:
        first = fake_write(de, {**out, "memory_refs": [{"id": "g-dativ", "sign": -1, "note": "n"}]}, {"task": "Über mich", "text": "Ich wohne hier seit drei Jahre."})
        time.sleep(1.1)  # (a text's id is its second)
        again = fake_write(de, {**out, "band": 3.5, "errors": [dict(one, right="seit drei Jahren."), two], "memory_refs": [{"id": "g-dativ", "sign": -1, "note": "n"}]},
                           {"task": "Über mich", "text": "Ich wohne hier seit drei Jahre, wegen den Regen.", "rewrite_of": first["id"]})
    finally:
        de.mind.take, de.mind.enqueue = real_take, real_enqueue
    check(took == [("take", f"write:{first['id']}"), ("ingest", f"write:{first['id']}")],
          f"a rewrite is no new evidence for the Learner Mind: only the text it rewrites was taken and learnt from ({took})")
    st = de.state()
    check(again.get("rewrite_of") == first["id"] and [e["src"] for e in st["evidence"] if e["skill"] == "schreiben"] == [f"writing {first['id']}"],
          "a rewrite books no writing evidence (its corrections and the model answer were to hand)")
    check(st["mistakes"]["Dativ Plural"]["n"] == 1 and st["mistakes"]["Genitiv"]["n"] == 1,
          "…the error it still has isn't counted a second time; a new one is")
    cards = de.cards()
    check(again.get("cards") == {"old": 1, "new": 1} and "m:wegen den regen" in cards and cards["m:seit drei jahre"]["src"] == f"writing {first['id']}",
          f"…and only the new one becomes a card ({again.get('cards')})")
    import tandem_know as TK
    path = de.prog / "writing" / f"{again['id']}.json"
    said = TK.res_write(SimpleNamespace(de=de), again["id"])
    path.write_text(json.dumps({k: v for k, v in again.items() if k != "cards"}))  # (a rewrite marked before the rule: it counted)
    older = TK.res_write(SimpleNamespace(de=de), again["id"])
    path.write_text(json.dumps(again))
    check("A rewrite of write:" in said and "feedback only" in said and "A rewrite of write:" in older and "feedback only" not in older,
          "…Tandem's teacher reads a rewrite as feedback only, not one marked before the rule (no `cards`), which counted")
    design = (HERE.parent / "docs" / "DESIGN.md").read_text(encoding="utf-8")
    check("each 0-4" in D.WRITE_SYSTEM and "Each is scored 0 to 4" in design and "A/B/C/D/E" not in design,
          "DESIGN says what the writing feedback scores each Goethe criterion on: 0 to 4, as WRITE_SYSTEM asks")


def check_refresh(de, prog):
    """The Grammar refresh (DESIGN §2.2): the points of units passed, spaced on a ladder, the weak first, recorded like
    the unit's own exercises; Today offers it while points are due."""
    import datetime as dt
    day = lambda n: (dt.date.today() + dt.timedelta(days=n)).isoformat()
    st = de.state()
    st["mistakes"], st["units"] = {}, {}
    st.pop("refresh", None)
    de.save(st)
    check(not de.refresh_due(st) and not any(b["kind"] == "refresh" for b in de.plan(st, {"due": 0}, None)["blocks"]),
          "refresh: nothing passed, nothing due, and Today offers none")
    code, out = de.post("refresh", {})
    check(code == 200 and out["items"] == [] and "today" not in (de.state().get("refresh") or {}), "…its page then has nothing, and nothing is kept")
    units = ["a1-01", "a1-02", "a1-03", "a1-04"]
    st = de.state()
    for u in units:
        st["units"][u] = {"steps": {}, "ex": {}, "check": {"passed": time.time()}, "words_seen": 0}
    cur = de.current_unit(st)
    cg = de.unit(cur)["grammar"][0]
    st["units"][cur] = {"steps": {}, "ex": {f"{cg['id']}:{i}": True for i in range(D.CORE_EXERCISES - 1)}, "check": {}, "words_seen": 0}
    pts = {f"{u}/{g['id']}": g for u in units for g in de.unit(u)["grammar"]}
    a, b = list(pts)[:2]  # (a: three rungs climbed, due today; b: high up the ladder, not due yet)
    st["refresh"] = {"pts": {a: {"step": 3, "due": day(0), "last": 1}, b: {"step": 5, "due": day(2), "last": 1}}}
    de.save(st)
    due = [f"{u}/{g['id']}" for u, g in de.refresh_due(st)]
    check(set(due) == set(pts) - {b}, f"…the points of the units passed are due, never asked here or on their day, one not yet isn't ({len(due)})")
    st["units"][cur]["ex"][f"{cg['id']}:{D.CORE_EXERCISES - 1}"] = False
    check(f"{cur}/{cg['id']}" in [f"{u}/{g['id']}" for u, g in de.refresh_due(st)], "…and a point of the current unit once its step's exercises are all answered")
    st["units"][cur]["ex"].pop(f"{cg['id']}:{D.CORE_EXERCISES - 1}")
    weak = list(pts)[5]
    de._mistake(st, pts[weak]["title"], point=weak.split("/")[1])
    de.save(st)
    wg = pts[weak]
    keep = next(e for e in wg["exercises"][3:] if e.get("prompt"))
    said = lambda e: " ".join(str(e.get("prompt") or " / ".join(e.get("words") or [])).split())[:160]
    for e in wg["exercises"]:
        if e is not keep and e.get("type") != "free":
            de.log_answer(f"unit:{weak.split('/')[0]}", True, {"item": said(e)}, key="x")
    blocks = de.plan(de.state(), {"due": 0}, de.unit_status(de.state(), cur) | {"id": cur, "title": "t", "title_en": "t", "level": "A1", "n": 5})["blocks"]
    rb = [x for x in blocks if x["kind"] == "refresh"]
    check(rb and rb[0]["title"] == "Grammar refresh: 6 questions" and rb[0]["minutes"] == 4 and rb[0]["href"] == "#/de/refresh",
          f"Today offers it as one line: {rb}")
    code, s1 = de.post("refresh", {})
    its = s1["items"]
    check(code == 200 and len(its) == 6 and len({x["point"] for x in its}) == 6 and all(x["point"] in due for x in its),
          f"…six questions, one per point due ({[x['point'] for x in its]})")
    check(its[0]["point"] == weak and its[1]["point"] == a and s1["due"] == len(due) - 6,
          "…the weak point first, then one on the ladder whose day has come, before those never asked; and how many more are due")
    check(said(its[0]["ex"]) == said(keep), "…its exercise one not answered anywhere lately, where it has one")
    check(de.post("refresh", {})[1]["items"] == its and (de.state()["refresh"]["today"]["day"] == day(0)), "…the same set all day, kept in state.json")
    ia, ib = next(i for i, x in enumerate(its) if x["point"] == a), 0
    de.post("refresh/answer", {"i": ia, "ok": True, "item": said(its[ia]["ex"]), "answer": "x"})
    de.post("refresh/answer", {"i": ib, "ok": False, "item": said(its[ib]["ex"]), "answer": "y", "expected": "z"})
    de.post("refresh/answer", {"i": ia, "ok": False, "item": said(its[ia]["ex"]), "answer": "x"})
    sp = de.state()["refresh"]["pts"]
    check(sp[a]["step"] == 4 and sp[a]["due"] == day(D.REFRESH_LADDER[3]) and sp[weak]["step"] == 0 and sp[weak]["due"] == day(1),
          f"…right: the ladder's next gap; wrong: back to its start, due tomorrow; an answer counted once ({sp[a]}, {sp[weak]})")
    wg_id = weak.split("/")[1]
    hit = next(((k, v["pts"][wg_id]) for k, v in de.state()["mistakes"].items() if (v.get("pts") or {}).get(wg_id)), (None, 0))
    de.post("refresh/answer", {"i": ib, "ok": True, "judged": True, "item": said(its[ib]["ex"]), "answer": "y"})
    check(de.state()["refresh"]["pts"][weak]["step"] == 1 and de.state()["refresh"]["pts"][weak]["due"] == day(1), "…Claude's word that a wrong answer is right makes it right")
    rb = [x for x in de.plan(de.state(), {"due": 0}, None)["blocks"] if x["kind"] == "refresh"]
    check(de.refresh_left(de.state()) == 4 and rb and rb[0]["title"] == "Grammar refresh: 4 questions",
          f"…Today's line counts what is left of today's set, not every point due ({rb})")
    rows = [json.loads(x) for x in (prog / "answers.jsonl").read_text(encoding="utf-8").splitlines()]
    rr = [r for r in rows if r["where"] == "refresh"]
    check(len(rr) == 3 and all(r.get("point") in pts for r in rr) and rr[1]["ok"] is False and rr[1]["topic"] == wg["title"],
          "…each answer in answers.jsonl, under its point")
    m = de.state()["mistakes"]
    wk = next(k for k in m if (m[k].get("pts") or {}).get(weak.split("/")[1]))
    check(hit == (wk, 2) and m[wk]["pts"][wg_id] == 1 and m[wk]["n"] == 1 and [t[1] for t in m[wk]["tries"]] == [0, 1],
          f"…and in the mistakes, as the unit's exercises are: the wrong answer counted, and taken back when Claude says it is right ({hit}, {m[wk]})")
    check(f"{a}" not in [f"{u}/{g['id']}" for u, g in de.refresh_due(de.state())], "…a point answered isn't due again today")
    for i in range(len(its)):
        de.post("refresh/answer", {"i": i, "ok": True})
    blocks = de.plan(de.state(), {"due": 0}, None)["blocks"]
    check(not any(x["kind"] == "refresh" for x in blocks), "…and once today's set is done, Today offers no more")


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
        check_again(de)
        check_ids(de)
        check_tally(de)
        check_no_cards(de)
        check_rewrite(de)
        check_refresh(de, prog)
        de.shutdown(stt=False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{len(FAILED)} failed" + (":\n  " + "\n  ".join(FAILED) if FAILED else ""))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
