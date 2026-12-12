"""Check the Vocabulary page's logic (language/app/vocab.py and its routes in deutsch.py) against a throwaway progress
folder: reading articles and plurals from every word of the course, grading part by part, strength and its classes,
choosing an exercise's words, and that practising changes no card and nothing of state.json (but for its one exception:
a word known for good got wrong here comes back to Review).

  python3 language/tools/check_vocab.py

Nothing outside the temporary folder is written. Prints each failed check and exits 1 if there were any.
"""

import collections
import hashlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ["DEUTSCH_MIND_WORKER"] = "0"  # no background thread
HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "content"
sys.path.insert(0, str(HERE.parent / "app"))

import vocab as V  # noqa: E402
from deutsch import DeutschAPI, norm_key  # noqa: E402

FAILED = []
DAY = 86400
NOW = 1_800_000_000


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        FAILED.append(what)


class Hub:
    def publish(self, event, data):
        pass


class NoSTT:
    def status(self):
        return {"state": "off"}

    def start(self):
        pass

    def shutdown(self):
        pass


def every_entry():
    for f in sorted((ROOT / "units").glob("*.json")):
        yield from json.loads(f.read_text(encoding="utf-8")).get("words") or []
    for f in sorted((ROOT / "wordbank").glob("*.json")):
        for p in json.loads(f.read_text(encoding="utf-8"))["packs"]:
            yield from p["words"]


def check_parsing():
    print("-- parsing every word")
    words = list(every_entry())
    bad, no_article, shapes, unprompted = [], [], collections.Counter(), []
    for w in words:
        try:
            p = V.parse_entry(w)
        except ValueError as e:
            bad.append(str(e))
            continue
        shapes[p["shape"]] += 1
        if p["kind"] == "noun" and p["article"] not in ("der", "die", "das"):
            no_article.append(w["de"])
        if p["shape"] != "word" and any(not f["noun"] for f in p["sg"] + p["pl"]):
            bad.append(f"empty form in {w['de']!r}")
        if not V.prompt_of(w, p):
            unprompted.append(w["de"])
    for b in bad:
        print("      unparsable:", b)
    check(not bad, f"all {len(words)} entries parse ({dict(shapes)})")
    check(not no_article, "every noun gives an article")
    check(not unprompted, "every word has an English prompt")
    plural_only = [w for w in words if "(Pl.)" in w["de"] and w.get("pos") == "noun"]
    check(plural_only and all(V.parse_entry(w)["shape"] == "pl" for w in plural_only), f"{len(plural_only)} plural-only nouns ask only the plural")
    none = [w for w in words if w.get("pos") == "noun" and w.get("plural") in ("nur Sg.", "–") and "(Pl.)" not in w["de"]]
    check(none and all(V.parse_entry(w)["shape"] == "sg" for w in none), f"{len(none)} nouns without a plural ask only the singular")
    t = V.parse_entry({"de": "der Tisch", "plural": "die Tische", "pos": "noun"})
    check(V.display({"de": "der Tisch", "plural": "die Tische", "pos": "noun"}, t) == ("der Tisch", "die Tische"), "der Tisch · die Tische")
    check(V.display({"de": "die Lust auf + Akk.", "plural": "nur Sg.", "pos": "noun"})[1] == "no plural", "nur Sg. shows as no plural")
    check(V.display({"de": "der Stock", "plural": "–", "pos": "noun"})[1] == "no plural", "– shows as no plural")
    check(V.display({"de": "die Eltern (Pl.)", "plural": "–", "pos": "noun"}) == ("die Eltern", "plural only"), "die Eltern shows as plural only")
    lab = V.parse_entry({"de": "das Labor", "plural": "die Labore (auch: die Labors)", "pos": "noun"})
    check(lab["plural"] == ["die Labore", "die Labors"], "a plural's (auch: …) is a second accepted plural")
    fem = V.parse_entry({"de": "der Richter / die Richterin", "plural": "die Richter", "pos": "noun"})
    check("die Richterinnen" in fem["plural"], "a feminine plural that isn't listed is still right")
    check(V.parse_entry({"de": "gehen", "pos": "verb"})["shape"] == "word", "a verb is one box")
    check(V.parse_entry({"de": "die rhetorische Frage", "pos": "phrase", "plural": "die rhetorischen Fragen"})["shape"] == "both", "a noun phrase with a plural is asked as a noun")
    swiss = {"de": "die Schweiz", "en": "Switzerland (always with the article: in der Schweiz)", "plural": "–", "pos": "noun"}
    check(V.prompt_of(swiss) == "Switzerland", "a card's prompt drops a note that gives the German away")
    check(V.prompt_of({"de": "der Mensch", "en": "person, human being; die Menschen = people", "plural": "die Menschen", "pos": "noun"}) == "person, human being", "…or a later part")
    check(V.prompt_of({"de": "leihen", "en": "to lend; sich etw. leihen: to borrow", "pos": "verb"}) == "to lend", "…of any kind of word")
    check(V.prompt_of({"de": "die Demonstration", "en": "demonstration, protest (short: die Demo)", "plural": "die Demonstrationen", "pos": "noun"}) == "demonstration, protest", "…or names a German form")
    check(V.prompt_of({"de": "das Programm", "en": "programme, schedule; TV channel", "plural": "die Programme", "pos": "noun"}) == "programme, schedule; TV channel", "a cognate and other meanings stay")
    leaks = [w["de"] for w in words if re.search(r"(;|\s[–—]\s).*\b(der|die|das|den|dem|des)\b", V.prompt_of(w))]
    check(not leaks, f"no prompt shows a German article after its first part {leaks[:5]}")
    merged = V.merge_duplicates({"de": "das Abitur", "en": "a", "plural": "–", "pos": "noun"}, [{"de": "das Abitur", "en": "b", "plural": "die Abiture", "pos": "noun"}])
    check(merged["plural"] == "die Abiture" and merged["also"] == ["b"], "duplicates: a plural listed anywhere wins, other glosses are kept")


def check_grading():
    print("-- grading")
    tisch = {"de": "der Tisch", "plural": "die Tische", "pos": "noun"}
    apfel = {"de": "der Apfel", "plural": "die Äpfel", "pos": "noun"}
    r = V.grade(tisch, "der Tisch", "die Tische")
    check(r["ok"] and r["parts"] == {"word": True, "article": True, "plural": True} and not r["wrong"], "all right")
    r = V.grade(tisch, "die Tisch", "die Tische")
    check(not r["ok"] and r["parts"]["word"] and r["parts"]["article"] is False and r["wrong"] == ["sg"], "a wrong article alone")
    check(any("wrong article: der Tisch" in m for m in r["messages"]), "…says right word, wrong article: der Tisch")
    r = V.grade(tisch, "Tisch", "die Tische")
    check(r["parts"]["article"] is False and any("no article" in m for m in r["messages"]), "a missing article")
    r = V.grade(tisch, "der Tisch", "die Tisch")
    check(not r["ok"] and r["parts"]["plural"] is False and r["parts"]["word"] and any(m == "Plural: die Tische" for m in r["messages"]) and r["wrong"] == ["pl"], "a wrong plural says plural: die Tische")
    r = V.grade(tisch, "der Tisch", "Tische")
    check(r["parts"]["plural"] is False and any("article die" in m for m in r["messages"]), "a plural without die is wrong")
    r = V.grade(tisch, "der Tisch", "der Tische")
    check(r["parts"]["plural"] is False, "a plural with the wrong article is wrong")
    r = V.grade(tisch, "der Stuhl", "die Stühle")
    check(r["parts"]["word"] is False and r["parts"]["article"] is None and r["parts"]["plural"] is False, "a wrong word: the article says nothing either way")
    r = V.grade(apfel, "der Apfel", "die Apfel")
    check(r["parts"]["plural"] is False and any("umlauts" in m for m in r["messages"]), "a missing umlaut in a plural is wrong, and says so")
    r = V.grade(apfel, "der Apfel", "die Aepfel")
    check(r["ok"] and r["notes"], "ae for ä is the umlaut, typed another way: right, with a note")
    r = V.grade(apfel, "der apfel", "die äpfel")
    check(r["ok"] and any("capital" in n for n in r["notes"]), "only the first letter's capital: forgiven, with a note")
    r = V.grade(apfel, "der APFEL", "die Äpfel")
    check(r["parts"]["word"] is False, "capitals elsewhere aren't forgiven")
    r = V.grade(apfel, "Der Apfel", "Die Äpfel")
    check(r["ok"] and not r["notes"], "a capital article is fine")
    r = V.grade(tisch, "", "")
    check(not r["ok"] and r["parts"]["word"] is False and set(r["wrong"]) == {"sg", "pl"}, "both boxes blank is wrong")
    eltern = {"de": "die Eltern (Pl.)", "plural": "–", "pos": "noun"}
    check(V.grade(eltern, "", "die Eltern")["ok"], "plural-only: the plural box")
    r = V.grade(eltern, "", "der Eltern")
    check(r["parts"]["article"] is False and r["parts"]["plural"] is None, "plural-only: the article counts, there's no separate plural")
    stock = {"de": "der Stock", "plural": "–", "pos": "noun"}
    r = V.grade(stock, "der Stock")
    check(r["ok"] and r["parts"]["plural"] is None, "no plural: only the singular is asked")
    lehrer = {"de": "der Lehrer / die Lehrerin", "plural": "die Lehrer / die Lehrerinnen", "pos": "noun"}
    check(V.grade(lehrer, "die Lehrerin", "die Lehrerinnen")["ok"], "either half of a pair")
    check(V.grade(lehrer, "der Lehrer / die Lehrerin", "die Lehrer")["ok"], "both halves typed")
    r = V.grade(lehrer, "das Lehrer", "die Lehrer")
    check(r["parts"]["article"] is False, "a pair: a wrong article")
    check(V.grade({"de": "der Balkon", "plural": "die Balkons / die Balkone", "pos": "noun"}, "der Balkon", "die Balkone")["ok"], "either of two plurals")
    angst = {"de": "die Angst vor + Dat.", "plural": "die Ängste", "pos": "noun"}
    check(V.grade(angst, "die Angst", "die Ängste")["ok"] and V.grade(angst, "die Angst vor", "die Ängste")["ok"], "a fixed preposition is optional")
    check(V.grade({"de": "die Universität (kurz: Uni)", "plural": "die Universitäten", "pos": "noun"}, "die Uni", "die Universitäten")["ok"], "a short form in a note is right")
    gehen = {"de": "fahren", "pos": "verb", "forms": "fährt, fuhr, ist gefahren"}
    check(V.grade(gehen, "fahren")["ok"] and V.grade(gehen, "Fahren")["ok"], "a verb, its first capital free")
    r = V.grade({"de": "müde", "pos": "adj"}, "mude")
    check(not r["ok"] and r["parts"]["word"] is False and r["parts"]["article"] is None, "other words: a missing umlaut is wrong")
    check(V.grade({"de": "müde", "pos": "adj"}, "muede")["ok"], "other words: ue for ü")
    check(V.grade({"de": "sich freuen auf + Akk.", "pos": "verb"}, "sich freuen auf")["ok"], "other words: + Akk. is optional")
    check(V.grade({"de": "zum/zur Arzt", "pos": "phrase"}, "zur Arzt")["ok"], "other words: either of a/b")
    for de, right, wrong in (("Bescheid geben / sagen", ["Bescheid geben", "Bescheid sagen"], ["sagen", "geben"]),
                             ("Teilzeit / Vollzeit arbeiten", ["Teilzeit arbeiten", "Vollzeit arbeiten"], ["Teilzeit", "arbeiten"]),
                             ("leiden an / unter + Dat.", ["leiden an", "leiden unter"], ["unter", "leiden"]),
                             ("sich entschuldigen bei + Dat. / für + Akk.", ["sich entschuldigen bei", "sich entschuldigen für"], ["für", "bei"]),
                             ("sich bewerben (bei + Dat. / als)", ["sich bewerben"], ["als", "bei"]),
                             ("laut + Dat. / Gen.", ["laut"], ["Gen", "Dat"]),
                             ("auf Kosten + Gen. / von + Dat.", ["auf Kosten", "auf Kosten von"], ["von"]),
                             ("sodass / so dass", ["sodass", "so dass"], ["dass"]),
                             ("an deiner / Ihrer Stelle", ["an deiner Stelle", "an Ihrer Stelle"], ["Stelle"]),
                             ("den Höchststand / einen Tiefpunkt erreichen", ["den Höchststand erreichen", "einen Tiefpunkt erreichen"], ["erreichen"]),
                             ("Dafür / Dagegen spricht, dass …", ["Dafür spricht, dass", "Dagegen spricht, dass …"], ["Dafür", "Dagegen"]),
                             ("höflich / unhöflich", ["höflich", "unhöflich"], ["freundlich"]),
                             ("jdm. Glauben schenken", ["Glauben schenken", "jdm Glauben schenken"], ["schenken"]),
                             ("etwas in Kauf nehmen", ["in Kauf nehmen", "etwas in Kauf nehmen"], ["nehmen"]),
                             ("sich (Dat.) etwas leisten", ["sich etwas leisten", "sich leisten"], ["leisten"]),
                             ("mit jdm. Schluss machen", ["Schluss machen", "mit jdm. Schluss machen"], ["machen"]),
                             ("etwas anderes", ["etwas anderes"], ["anderes"]),
                             ("zulasten + Gen. (auch: zu Lasten)", ["zulasten", "zu Lasten"], ["Lasten"])):
        check(all(V.grade({"de": de, "pos": "phrase"}, x)["ok"] for x in right), f"{de}: {', '.join(right)}")
        check(not any(V.grade({"de": de, "pos": "phrase"}, x)["ok"] for x in wrong), f"{de}: not {', '.join(wrong)}")
    verstoss = {"de": "der Verstoß (gegen + Akk.)", "plural": "die Verstöße", "pos": "noun"}
    check(all(V.grade(verstoss, x, "die Verstöße")["ok"] for x in ("der Verstoß", "der Verstoß gegen", "der Verstoß (gegen + Akk.)")), "a preposition in a note may be typed, or the card's whole line copied")
    r = V.grade(tisch, "ein Tisch", "die Tische")
    check(r["parts"]["word"] and r["parts"]["article"] is False and any("no article" in m for m in r["messages"]), "ein Tisch: the right word, not the article asked for")
    r = V.grade({"de": "die rhetorische Frage", "pos": "phrase", "plural": "die rhetorischen Fragen"}, "die Rhetorische Frage", "die rhetorischen Fragen")
    check(r["ok"] and not any("Nouns" in n for n in r["notes"]), "a lower-case adjective typed with a capital: forgiven, and the note doesn't call it a noun")
    for w in every_entry():  # what the page shows as right must be right, for every word
        p = V.parse_entry(w)
        head, plural = V.display(w, p)
        if p["shape"] == "word":
            bad = [a for a in V.answers_for(w["de"]) if not V.grade(w, a)["ok"]]
        elif p["shape"] == "pl":
            bad = [a for a in p["plural"] if not V.grade(w, "", a)["ok"]]
        elif p["shape"] == "sg":
            bad = [head] if not V.grade(w, head)["ok"] else []
        else:
            bad = [head] if not V.grade(w, head, plural)["ok"] else []
            bad += [a for a in p["plural"] if not V.grade(w, p["singular"][0], a)["ok"]]
            bad += [a for a in p["plural"] if V.grade(w, p["singular"][0], a.split(" ", 1)[1])["parts"]["plural"]]  # without die
        if bad:
            FAILED.append(f"{w['de']}: {bad}")
            print("FAIL ", w["de"], bad)
    check(not any(": [" in f for f in FAILED), "every word: what the page shows as right is graded right")
    a = V.attempt_from(V.grade(tisch, "die Tisch", "die Tische"), 4.26, NOW)
    check(a == {"t": NOW, "s": 4.3, "word": 1, "article": 0, "plural": 1} and not V.attempt_ok(a), "an attempt keeps each part")
    # What a miss is worth: not every mistake says the same about a word.
    meet = {"de": "die Besprechung", "plural": "die Besprechungen", "pos": "noun"}
    cr = lambda w, sg, pl="", lv="A1": V.grade(w, sg, pl, level=lv)["credit"]
    r = V.grade(meet, "die Besprechung", "die Bechprechungen")
    check(not r["ok"] and r["parts"]["plural"] is False and r["wrong"] == ["pl"] and r["credit"] == {"word": 1, "article": 1, "plural": 0.75}
          and "spelling" in r["messages"][0], "a plural misspelled in its stem: wrong, but worth most of a right one")
    check(cr(meet, "die Besprechung", "die Bechprechungen", "B2")["plural"] == 0.5 and cr(meet, "die Besprechung", "die Bechprechungen", "C2")["plural"] == 0.3,
          "…less so the higher the learner's level")
    check(cr(meet, "die Besprechung", "die Besprechunge")["plural"] == 0 and cr(meet, "die Besprechung", "die Besprechung")["plural"] == 0
          and cr(tisch, "der Tisch", "die Tischen")["plural"] == 0 and cr(apfel, "der Apfel", "die Apfel")["plural"] == 0 and cr(meet, "die Besprechung", "der Bechprechungen")["plural"] == 0,
          "a wrong ending, a missing umlaut or another article: the plural isn't known")
    check(cr(meet, "die Besprechung", "Besprechungen")["plural"] == V.PLURAL_ARTICLE_CREDIT, "a right plural without die: nearly there")
    check(cr(meet, "Besprechung", "die Besprechungen") == {"word": 1, "article": V.NO_ARTICLE_CREDIT, "plural": 1}, "no article: a little better than a wrong one")
    check(cr(meet, "der Besprechung", "die Besprechungen")["article"] == 0, "…which is a mistake in full")
    check(cr(tisch, "der Tish", "die Tische") == {"word": 0.75, "article": 1, "plural": 1} and cr(tisch, "die Tish", "die Tische")["article"] == 0,
          "the word misspelled: its article still judged")
    real = lambda x: x.lower() in ("fisch", "schon", "tische")
    check(V.grade(tisch, "der Fisch", "die Tische", real=real)["credit"]["word"] == 0 and cr(tisch, "", "die Tische")["word"] == 0
          and V.grade({"de": "schön", "pos": "adj"}, "schon", real=real)["credit"]["word"] == 0, "another word, or none: not known")
    check(cr({"de": "die Tür", "plural": "die Türen", "pos": "noun"}, "die Tur", "die Türen")["word"] == 0.75 and cr({"de": "müde", "pos": "adj"}, "mude")["word"] == 0.75,
          "an umlaut left off the word itself: its spelling")
    check(cr({"de": "die Hand", "plural": "die Hände", "pos": "noun"}, "die Hund", "die Hände")["word"] == 0, "a short word a letter off is another word")
    check(cr({"de": "einkaufen", "pos": "verb"}, "einkafen")["word"] == 0.75 and cr({"de": "einkaufen", "pos": "verb"}, "kaufen")["word"] == 0, "other words: a slip, or not the word")
    check(V.misspelt("Bechprechungen", "Besprechungen") and V.misspelt("Tish", "Tisch") and not V.misspelt("Tisch", "Tisch") and not V.misspelt("Apfel", "Äpfel")
          and not V.misspelt("Hund", "Hand") and not V.misspelt("Bexxxechungen", "Besprechungen"), "misspelled: a letter off, two in a long word")
    lehrer2 = {"de": "der Lehrer", "plural": "die Lehrer", "pos": "noun"}
    check(cr(lehrer2, "der Lehrer", "die Lehrern")["plural"] == 0 and cr(tisch, "der Tisch", "die Tischee")["plural"] == 0, "letters added after the stem: another ending, no slip")
    check(cr({"de": "die Adresse", "plural": "die Adressen", "pos": "noun"}, "die Adresse", "die Addressen")["plural"] == 0.75, "a slip in a stem with ss")
    maed = {"de": "das Mädchen", "plural": "die Mädchen", "pos": "noun"}
    check(cr(maed, "das Mädchen", "die Madchen")["plural"] == 0.75 and cr({"de": "die Mutter", "plural": "die Mütter", "pos": "noun"}, "die Mutter", "die Mutter")["plural"] == 0,
          "an umlaut off the plural: spelling when the singular has it too, the plural not known when it's what the plural adds")
    r = V.grade(lehrer, "die Lehreri", "die Lehrer")
    check(r["parts"]["article"] is True and r["credit"]["word"] == 0.75, "a pair's half misspelled: judged with its own article")
    r = V.grade({"de": "die Reise", "plural": "die Reisen", "pos": "noun"}, "der Reis", "die Reisen", real=lambda x: x == "Reis")
    check(r["parts"]["article"] is None and r["credit"]["word"] == 0 and r["wrong"] == ["sg"], "another word's article says nothing of this one")
    r = V.grade(meet, "der Besprechnug", "die Besprechungen")
    check(r["credit"]["word"] == 0.75 and r["credit"]["article"] == 0 and "wrong article" in r["messages"][0], "misspelled under a wrong article: both said")
    a = V.attempt_from(V.grade(meet, "Besprechung", "die Bechprechungen"), 4, NOW)
    check(a == {"t": NOW, "s": 4.0, "word": 1, "article": 0.25, "plural": 0.75} and not V.attempt_ok(a), "an attempt keeps what each miss was worth")
    a = V.attempt_from(V.grade(meet, "die Besprechung", "die Besprechungen"), 4, NOW, {"word", "article"})
    check(a == {"t": NOW, "s": 4.0, "plural": 1}, "parts filled in for them aren't kept again")
    acc = V.accepted(tisch)
    check(acc == {"sg": ["der Tisch"], "pl": ["die Tische"]}, "what retyping must match")


def try_(word=1, article=1, plural=1, days=0, s=4):
    return {"t": NOW - days * DAY, "s": s, "word": word, "article": article, "plural": plural}


def check_strength():
    print("-- strength")
    val = lambda tries, card=None: V.strength(tries, card, NOW)["value"]
    cls = lambda tries, card=None: V.classify(tries, card, val(tries, card))
    check(val([]) is None and cls([]) == "new", "no attempts, no card: new")
    check(cls([], {"state": "new"}) == "new", "a card still new isn't a card yet")
    check(abs(val([try_()]) - 2 / 3) < 1e-3 and cls([try_()]) == "shaky", "one right: 2/3, shaky")
    check(cls([try_(), try_()]) == "shaky", "two right: shaky")
    three = [try_(), try_(), try_()]
    check(abs(val(three) - 0.8) < 1e-3 and cls(three) == "strong", "three right: 0.8, strong")
    check(cls([try_(plural=0)]) == "weak" and cls([try_(article=0)]) == "weak", "one wrong part makes it weak")
    check(val([try_(plural=0)]) < val([try_()]), "a wrong plural lowers it")
    check(cls([try_(), try_(), try_(), try_(), try_(), try_(), try_(word=0)]) != "strong", "the last answer wrong: not strong")
    slow = [try_(s=20), try_(s=20), try_(s=20)]
    check(val(slow) < val(three) and cls(slow) == "shaky", "slow right answers count 3/4")
    check(abs(V.part_evidence([try_(days=21)], "word", NOW)[0] - 0.5) < 1e-6, "an attempt's weight halves in 21 days")
    check(abs(V.part_evidence([try_(word=0, days=42)], "word", NOW)[1] - 0.25) < 1e-6, "…and again in 42")
    check(val([try_(plural=0, days=120)]) > val([try_(plural=0)]), "an old mistake weighs less than a fresh one")
    check(cls([try_(days=150), try_(days=150), try_(days=150)]) == "shaky", "right answers fade, but only a mistake makes a word weak")
    check(cls([try_(days=40)]) == "shaky" and val([try_(days=400)]) == V.WEAK_BELOW, "…even one right answer long ago stays at the bottom of shaky")
    check(cls([try_(plural=0, days=400)]) == "weak", "a mistake never put right stays weak, however old")
    order = [val([try_(word=0)]), val([try_(article=0)]), val([try_(plural=0)]), val([try_(article=V.NO_ARTICLE_CREDIT)]), val([try_(word=0.75)]), val([try_()])]
    check(order == sorted(order) and len(set(order)) == 6, "one miss, from worst: the word, its article, its plural, no article, a spelling slip")
    check(cls([try_(word=0.75)]) == "shaky" and cls([try_(word=0.5)]) == "weak", "a spelling slip: shaky for a beginner, weak from B2")
    check(cls([try_(plural=0.75)] * 6) == "shaky" and cls([try_(plural=0.3)] * 6) == "weak", "a word always misspelled never gets strong")
    check(cls([try_(word=0.75), try_(), try_(), try_()]) == "strong" and cls([try_(word=0), try_(), try_(), try_()]) == "shaky", "a slip is put right sooner than a word not known")
    check(cls([{"t": NOW, "s": 4, "word": 0.75}]) == "shaky" and cls([try_(word=0.75, days=60)]) == "shaky" and cls([{"t": NOW, "s": 4, "word": 0.5}]) == "weak",
          "a slip a beginner may make never makes a word weak, alone or with time")
    rep = lambda first, again, n: [x for _ in range(n) for x in (first, again)]
    check(cls(rep(try_(plural=0.75), {"t": NOW, "s": 4, "plural": 1}, 4)) == "shaky" and cls(rep(try_(word=0.75), {"t": NOW, "s": 4, "word": 1, "article": 1}, 4)) == "shaky",
          "right only on the repeat, with the rest filled in: never strong")
    check(cls(rep(try_(plural=0), {"t": NOW, "s": 4, "plural": 1}, 5)) == "weak", "a plural never known the first time stays weak")
    many = [try_(days=10)] * 8 + [try_(plural=0, days=10)]
    one_slip = val(many)
    check(cls(many) != "weak" and one_slip < val([try_(days=10)] * 9), "one slip among many: not weak, a little lower")
    noart = {"t": NOW, "s": 3, "word": 1}  # a non-noun: only the word part is asked
    check(set(V.strength([noart], None, NOW)["parts"]) == {"word"}, "parts not asked don't count")
    clean = {"state": "review", "reps": 5, "lapses": 0, "last": NOW - DAY}
    check(cls([], clean) == "shaky", "a card that never lapsed: shaky, not weak, not new")
    check(cls([], {"state": "learning", "reps": 1, "lapses": 0, "last": NOW}) == "shaky", "…even with one review")
    forgot = {"state": "review", "reps": 8, "lapses": 4, "last": NOW - DAY}
    check(cls([], forgot) == "weak", "a card keeps lapsing: weak before any practice here")
    check(val([], forgot) < val([], clean), "lapses lower it")
    check(cls([try_()] * 20, clean) == "strong", "practice can make a word in Review strong")
    check(val([], {"state": "review", "reps": 1000, "lapses": 0, "last": NOW}) < V.STRONG_FROM, "Review alone can't make a word strong")
    check(val([], {"state": "review", "reps": 4, "lapses": 1, "last": NOW - 400 * DAY}) > V.WEAK_BELOW, "a lapse long ago fades")
    import deutsch
    relearnt = {"state": "review", "reps": 12, "lapses": 2, "s": 40.0, "last": NOW - DAY}
    check(cls([], relearnt) == "shaky" and cls([], {**relearnt, "s": 10.0}) == "weak" and V.CARD_HELD_DAYS == deutsch.MATURE_DAYS,
          "two lapses, then held 3 weeks again (Review's known), answered right yesterday: not weak; still relearning: weak")


def rows():
    out = []
    def add(n, cls, value, **kw):
        for i in range(n):
            out.append({"key": f"{cls}{i}", "cls": cls, "value": value + i / 1000 if value is not None else None,
                        "attempts": 0 if cls == "new" else 3, "in_review": False, "right_at": None, **kw})
    add(100, "weak", 0.3)
    add(100, "shaky", 0.7)
    add(100, "new", None)
    add(100, "strong", 0.9)
    return out


def check_choosing():
    print("-- choosing words")
    rng = random.Random(1)
    r = rows()
    weak = V.choose(r, "weak", 10, NOW, rng)
    check(len(weak) == 10 and set(weak) == {f"weak{i}" for i in range(10)}, "Weak takes the lowest strength")
    check(weak != sorted(weak, key=lambda k: int(k[4:])), "…in random order")
    r2 = rows()
    for x in r2[:5]:
        x["right_at"] = NOW - 3600
    picked = set(V.choose(r2, "weak", 10, NOW, rng))
    check(not picked & {f"weak{i}" for i in range(5)}, "Weak skips what was right within the day")
    check(len(V.choose(r2[:8], "weak", 8, NOW, rng)) == 8, "…unless there aren't enough")
    r3 = rows()
    for x in r3[:5]:
        x["right_at"] = NOW - 2 * DAY
    check({f"weak{i}" for i in range(5)} <= set(V.choose(r3, "weak", 10, NOW, rng)), "…a right answer two days ago isn't skipped")
    shaky = V.choose(rows(), "shaky", 10, NOW, rng)
    check(set(shaky) == {f"shaky{i}" for i in range(10)}, "Shaky takes only shaky words, the lowest strength first")
    check(len(V.matching(rows(), "shaky")) == 100, "…and matches every shaky word")
    mixed = V.choose(rows(), "mixed", 20, NOW, rng)
    c = collections.Counter(k.rstrip("0123456789") for k in mixed)
    check(c["weak"] + c["shaky"] == 12 and c["new"] == 6 and c["strong"] == 2, f"Mixed draws 60/30/10 ({dict(c)})")
    few = [x for x in rows() if x["cls"] != "new"]
    check(len(V.choose(few, "mixed", 20, NOW, rng)) == 20, "Mixed: a shortfall is filled from the rest")
    small = rows()[:3]
    check(len(V.choose(small, "weak", 50, NOW, rng)) == 3, "fewer than asked: what there is")
    review = rows()
    review[250]["in_review"] = True
    check(V.choose(review, "review", 5, NOW, rng) == ["new50"], "Already in Review")
    check(all(k.startswith("new") for k in V.choose(rows(), "new", 30, NOW, rng)), "Not practised yet")
    check(len(set(V.choose(rows(), "all", 400, NOW, rng))) == 400, "All, without repeats")


def snapshot(prog):
    st = json.loads((prog / "state.json").read_text(encoding="utf-8"))
    return (hashlib.sha256((prog / "cards.json").read_bytes()).hexdigest(), hashlib.sha256((prog / "state.json").read_bytes()).hexdigest(),
            json.dumps(st.get("mistakes"), sort_keys=True), json.dumps(st.get("evidence"), sort_keys=True))


def check_routes():
    print("-- the routes, and practice staying apart from Review")
    tmp = Path(tempfile.mkdtemp(prefix="check-vocab-"))
    try:
        prog = tmp / "progress"
        prog.mkdir()
        cards = {"w:der tisch": {"id": "w:der tisch", "kind": "word", "de": "der Tisch", "en": "table", "state": "review", "s": 3, "d": 5,
                                 "due": NOW, "last": time.time() - DAY, "reps": 9, "lapses": 4}}
        (prog / "cards.json").write_text(json.dumps(cards), encoding="utf-8")
        (prog / "state.json").write_text(json.dumps({"mistakes": {"x": {"n": 1}}, "evidence": [{"skill": "wortschatz", "band": 1.5}]}), encoding="utf-8")
        de = DeutschAPI(ROOT, Hub(), prog=prog, stt=NoSTT(), profile={"id": "t", "name": "T"})
        t0 = time.time()
        status, d = de.get("vocab", {})
        took = time.time() - t0
        keys = [w["k"] for w in d["words"]]
        check(status == 200 and len(keys) == len(set(keys)) == len({norm_key(w["de"]) for w in every_entry()}), f"one entry per word ({len(keys)}, built in {took:.2f}s)")
        tisch = next(w for w in d["words"] if w["k"] == "der tisch")
        check(tisch["h"] == "der Tisch" and tisch["p"] == "die Tische" and tisch["sh"] == "both", "the list has der Tisch · die Tische")
        check(d["stats"]["der tisch"]["cls"] == "weak", "a word Review keeps losing shows as weak")
        check(de.get("vocab", {"since": d["stamp"]})[1].get("words") is None, "the words aren't sent again when the page has them")
        levels = {w["k"]: w["lv"] for w in d["words"]}
        found = collections.defaultdict(set)
        for f in sorted((ROOT / "units").glob("*.json")):
            u = json.loads(f.read_text(encoding="utf-8"))
            for w in u.get("words") or []:
                found[norm_key(w["de"])].add(u["level"])
        for f in sorted((ROOT / "wordbank").glob("*.json")):
            b = json.loads(f.read_text(encoding="utf-8"))
            for p in b["packs"]:
                for w in p["words"]:
                    found[norm_key(w["de"])].add(b["level"])
        check(all(levels[k] == min(v, key=("A1", "A2", "B1", "B2", "C1").index) for k, v in found.items()), "each at the lowest level that lists it")
        before = snapshot(prog)
        log_before = (prog / "log.jsonl").read_bytes() if (prog / "log.jsonl").exists() else b""
        # The Learner Mind's own files, by content (its Markdown pages are rendered from them on a 2 s timer, whenever
        # that fires: their mtimes would make this depend on how long the steps above took)
        mind_store = lambda: {n: (prog / "mind" / n).read_bytes() if (prog / "mind" / n).exists() else None
                              for n in ("mind.json", "queue.json", "inbox.jsonl", "history.jsonl")}
        mind_before = mind_store()
        s, r = de.post("vocab/answer", {"key": "der tisch", "singular": "die Tisch", "plural": "die Tische", "seconds": 3})
        check(s == 200 and r["parts"]["article"] is False and r["cls"] == "weak", "an answer is graded and kept")
        for _ in range(25):
            de.post("vocab/answer", {"key": "gehen", "singular": "gehen", "seconds": 3})
        stored = json.loads((prog / "vocab.json").read_text(encoding="utf-8"))["words"]
        check(stored["der tisch"][0]["article"] == 0 and stored["der tisch"][0]["word"] == 1, "vocab.json keeps the parts")
        check(len(stored["gehen"]) == V.MAX_ATTEMPTS, "the last 20 attempts")
        n = len(stored["der tisch"])
        s, r = de.post("vocab/answer", {"key": "der tisch", "singular": "der Tisch", "plural": "die Tische", "seconds": 3, "given": ["pl"]})
        last = json.loads((prog / "vocab.json").read_text(encoding="utf-8"))["words"]["der tisch"]
        check(r["ok"] and len(last) == n + 1 and "plural" not in last[-1] and last[-1]["word"] == 1, "a box filled in from the last round isn't counted again")
        s, r = de.post("vocab/answer", {"key": "der tisch", "singular": "der Tisch", "plural": "die Tisch", "seconds": 3, "given": ["pl", "sg"]})
        last = json.loads((prog / "vocab.json").read_text(encoding="utf-8"))["words"]["der tisch"]
        check(len(last) == n + 2 and last[-1].get("plural") == 0 and "word" not in last[-1], "…unless it's wrong after all")
        s, r = de.post("vocab/answer", {"key": "der tisch", "singular": "der Tisch", "plural": "die Tische", "seconds": 3, "given": ["pl", "sg"]})
        check(r["ok"] and len(json.loads((prog / "vocab.json").read_text(encoding="utf-8"))["words"]["der tisch"]) == n + 2, "…and nothing is kept when nothing was asked")
        n = len(json.loads((prog / "vocab.json").read_text(encoding="utf-8"))["words"]["gehen"])
        s, r = de.post("vocab/answer", {"key": "gehen", "singular": "laufen", "seconds": 3, "given": ["pl", ["x"]]})
        last = json.loads((prog / "vocab.json").read_text(encoding="utf-8"))["words"]["gehen"]
        check(not r["ok"] and last[-1]["word"] == 0, "a box the card doesn't have can't hide a mistake")
        s, r = de.post("vocab/answer", {"key": "der pass", "singular": "der Reisepass", "plural": "die Pässe", "seconds": 3, "given": ["sg"]})
        check("also" not in r, "a box filled in for them isn't taken for another word typed")
        s, r = de.post("vocab/answer", {"key": "der tisch", "singular": "der Tish", "plural": "die Tische", "seconds": 3})
        check(r["credit"]["word"] == V.SPELLING_CREDIT[de.learner_level(de.state())[0]], "a spelling slip costs by the learner's level")
        after = snapshot(prog)
        check(before[0] == after[0], "cards.json: unchanged")
        check(before[1] == after[1], "state.json: unchanged")
        check(before[2] == after[2] and before[3] == after[3], "mistakes and evidence: unchanged")
        log_after = (prog / "log.jsonl").read_bytes() if (prog / "log.jsonl").exists() else b""
        check(log_before == log_after, "no activity logged")
        mind_after = mind_store()
        check(mind_before == mind_after, "the Learner Mind: untouched")
        kept = (prog / "vocab.json").read_bytes()
        s, r = de.post("vocab/answer", {"key": "der pass", "singular": "der Reisepass", "plural": "die Reisepässe", "seconds": 3})
        check(s == 200 and r.get("also") == "der Reisepass" and "parts" not in r, "another word for the same English: asked again, not marked wrong")
        check((prog / "vocab.json").read_bytes() == kept, "…and nothing kept")
        check(r.get("starts") == "P", "…with the letter this card's word starts with")
        s, r = de.post("vocab/answer", {"key": "der pass", "singular": "", "plural": "die Reisepässe", "seconds": 3})
        check(s == 200 and r.get("also") == "der Reisepass", "…the plural alone counts too")
        s, r = de.post("vocab/answer", {"key": "der pass", "singular": "der Reisepas", "plural": "", "seconds": 3})
        check(s == 200 and r.get("also") == "der Reisepass", "…and a one-letter slip on it")
        check((prog / "vocab.json").read_bytes() == kept, "…still nothing kept")
        check(V.near("die Berüfe", {"de": "der Beruf", "en": "job", "plural": "die Berufe"}) and not V.near("Haus", {"de": "das Maus", "en": "x", "plural": "die Mäuse"}),
              "a slip: one letter off, and only for words of 5 letters or more")
        s, r = de.post("vocab/answer", {"key": "der pass", "singular": "der Tisch", "plural": "die Tische", "seconds": 3})
        check(s == 200 and r["ok"] is False and "also" not in r, "a word that means something else is simply wrong")
        s, ex = de.get("vocab/exercise", {"levels": "A1", "amount": "10", "which": "mixed", "kind": "noun"})
        check(s == 200 and len(ex["keys"]) == 10, "an exercise of 10")
        kinds = {w["k"]: w for w in d["words"]}
        check(all(kinds[k]["lv"] == "A1" and kinds[k]["kd"] == "noun" for k in ex["keys"]), "…of the levels and kind asked")
        listed = {f.stem: {norm_key(w["de"]) for w in json.loads(f.read_text(encoding="utf-8")).get("words") or []} for f in (ROOT / "units").glob("*.json")}
        check(all(set(w["un"]) == {u for u, ws in listed.items() if w["k"] in ws} for w in d["words"]), "each word knows every unit that lists it")
        s, ex = de.get("vocab/exercise", {"units": "b1-01", "amount": "500", "which": "all"})
        check(set(ex["keys"]) == listed["b1-01"], f"a unit's exercise is its whole list ({len(ex['keys'])} words), those met earlier too")
        s, ex = de.get("vocab/exercise", {"units": "a1-01,c1-01", "levels": "B2", "amount": "500", "which": "all"})
        check(set(ex["keys"]) == listed["a1-01"] | listed["c1-01"], "several units together, and units win over levels")
        s, ex = de.get("vocab/exercise", {"units": "kein-solches", "amount": "10"})
        check(ex["keys"] == [], "a unit that doesn't exist gives nothing, not everything")
        s, weak = de.get("vocab/exercise", {"levels": "A1,A2,B1,B2,C1", "amount": "20", "which": "weak"})
        check("der tisch" in weak["keys"] and weak["matched"] == len(weak["keys"]) < 20, "Practise my weak words finds it, and takes what there is")
        try:
            de.post("vocab/answer", {"key": "kein solches wort", "singular": "x"})
            check(False, "an unknown word is refused")
        except LookupError:
            check(True, "an unknown word is refused")
        check(before[0] == snapshot(prog)[0], "cards.json: still unchanged")
        de.shutdown(stt=False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


SLIPS = [  # (given, key, passes, warns)
    ("Ich glaube dass er kommt", "Ich glaube, dass er kommt.", True, "punctuation"),
    ("ich glaube dass er in berlin wohnt", "Ich glaube, dass er in Berlin wohnt.", True, "capitals and punctuation"),
    ("Wie geht es dir", "Wie geht es dir?", True, "punctuation"),
    ("Er wohnt in berlin.", "Er wohnt in Berlin.", True, "capitals"),
    ("ich wohne hier.", "Ich wohne hier.", True, "Mind the capitals"),
    ("Die Arbeit", "die Arbeit", True, ""),
    ("tisch", "Tisch", True, "Mind the capitals"),
    ("Ich wohne hier.", "Ich wohne hier.", True, ""),
    ("die strasse ist lang", "Die Straße ist lang.", True, "Spelled with umlauts/ß · mind the capitals and punctuation"),
    ("Ich wohne dort", "Ich wohne hier.", False, ""),
]


def check_slips():
    """Capitals and punctuation pass with a warning, in vocab.py and in common.js alike; a different word still fails."""
    for given, key, passes, warns in SLIPS:
        r = V.check_answer(given, [key])
        check(r["ok"] == passes and (warns in r["note"] if warns else not r["note"]), f"vocab.py: {given!r} for {key!r} ({r})")
        if warns and "umlauts" not in warns:
            check(r.get("slip") is True, f"vocab.py: {given!r} is only a slip")
    node = shutil.which("node")
    if not node:
        print("skip  common.js's check needs node")
        return
    js = (HERE.parent / "static" / "js" / "common.js").read_text(encoding="utf-8")
    code = "const esc = (s) => String(s);\n" + js[js.index("const QUOTES ="):js.index("/** A word-by-word comparison")].replace("export function", "function")
    test = code + f"\nconsole.log(JSON.stringify({json.dumps([[g, k] for g, k, *_ in SLIPS])}.map(([g, k]) => check(g, [k]))));"
    done = subprocess.run([node, "-e", test], capture_output=True, text=True)
    rows = json.loads(done.stdout) if done.returncode == 0 else []
    check(len(rows) == len(SLIPS), f"common.js's check runs ({done.stderr.strip()[:200]})")
    for (given, key, passes, warns), r in zip(SLIPS, rows):
        check(r["ok"] == passes and (warns in (r.get("note") or "") if warns else not r.get("note")), f"common.js: {given!r} for {key!r} ({r})")
    # A noun written with its plural after a comma, as a teacher's card may write it: the noun alone is the answer, with
    # its article; a phrase with a comma in it stays whole. The same on the page and here.
    nouns = [("die vorsorgeuntersuchung", "die Vorsorgeuntersuchung, -en", True), ("die Vorsorgeuntersuchung, -en", "die Vorsorgeuntersuchung, -en", True),
             ("Vorsorgeuntersuchung", "die Vorsorgeuntersuchung, -en", False), ("der Arzt", "der Arzt, ¨-e", True), ("das Kind", "das Kind, die Kinder", True),
             ("das Zimmer", "das Zimmer, -", True), ("die Milch", "die Milch, kein Pl.", True), ("Guten Morgen", "Guten Morgen, Frau Weber", False),
             ("nein", "nein, danke", False), ("der Tisch", "der Stuhl, ¨-e", False)]
    for given, key, passes in nouns:
        r = V.check_answer(given, V.answers_for(key))
        check(r["ok"] == passes, f"vocab.py: {given!r} for {key!r}: {'right' if passes else 'not right'} ({r})")
    check(V.plural_note("die Vorsorgeuntersuchung, -en") == ("die Vorsorgeuntersuchung", "-en") and V.plural_note("Guten Morgen, Frau Weber") is None, "vocab.py: a noun and its plural note apart")
    test = code + f"\nconsole.log(JSON.stringify({json.dumps([[g, k] for g, k, _ in nouns])}.map(([g, k]) => check(g, answersFor(k)).ok).concat([pluralNote('die Vorsorgeuntersuchung, -en'), pluralNote('Guten Morgen, Frau Weber')])));"
    done = subprocess.run([node, "-e", test], capture_output=True, text=True)
    rows = json.loads(done.stdout) if done.returncode == 0 else []
    check(rows[:len(nouns)] == [x[2] for x in nouns] and rows[len(nouns):] == [{"de": "die Vorsorgeuntersuchung", "plural": "-en"}, None],
          f"common.js: the same answers for a noun written with its plural ({rows or done.stderr.strip()[:200]})")


def check_rounds():
    """New words in rounds (common.js wordRounds: a unit's Words step, a word bank pack, the words card): each right three
    times, never the same word twice running, a miss takes one back, and the last word left never follows its own answer."""
    print("-- new words in rounds")
    node = shutil.which("node")
    if not node:
        print("skip  common.js's wordRounds needs node")
        return
    js = (HERE.parent / "static" / "js" / "common.js").read_text(encoding="utf-8")
    code = js[js.index("export function wordRounds("):].replace("export function", "function")
    test = code + r"""
const out = {};
out.groups = [1, 6, 7, 8, 12, 13, 30].map((n) => evenGroups(Array.from({ length: n }, (_, i) => i), 6).map((g) => g.length).join("+"));
let repeats = 0, between = 0, asked = new Set(), three = true;
for (let run = 0; run < 200; run++) {
  const r = wordRounds(["a", "b", "c", "d"], 3);
  let last = null, n = 0, a;
  while ((a = r.next())) { if (a.id === last) repeats++; if (!a.counts) between++; last = a.id; r.answer(a.id, true, a.counts); n++; }
  asked.add(n);
  three = three && ["a", "b", "c", "d"].every((w) => r.right(w) === 3);
}
out.right = { asked: [...asked], repeats, between, three };
{
  const r = wordRounds(["a", "b", "c"], 3);
  let a, seq = [], miss = 3, last = null, rep = 0;
  while ((a = r.next()) && seq.length < 200) {
    if (a.id === last) rep++;
    last = a.id;
    const ok = !(a.id === "a" && a.counts && r.right("a") === 2 && miss-- > 0);
    r.answer(a.id, ok, a.counts);
    seq.push(a.id + (a.counts ? "" : "*") + (ok ? "" : "!"));
  }
  out.slips = { tail: seq.slice(-6), rep, missed: r.missed("a"), tries: r.tries("b"), right: r.right("a"), done: r.next() === null };
}
{ const r = wordRounds(["a"], 3); r.next(); r.answer("a", false); const z = r.right("a"); r.answer("a", true); r.answer("a", true); r.answer("a", false); out.back = [z, r.right("a"), r.missed("a")]; }
{ const r = wordRounds(["a"], 3); let n = 0, a; while ((a = r.next()) && n < 20) { r.answer(a.id, true, a.counts); n++; } out.single = n; }
{ const r = wordRounds([0, 1], 3, { right: [3, 1], missed: [0, 2], tries: [3, 4] }); out.was = [r.open(), r.right(1), r.missed(1), r.tries(0)]; }
console.log(JSON.stringify(out));
"""
    done = subprocess.run([node, "-e", test], capture_output=True, text=True)
    out = json.loads(done.stdout) if done.returncode == 0 else {}
    check(bool(out), f"common.js's wordRounds runs ({done.stderr.strip()[:200]})")
    if not out:
        return
    check(out["groups"] == ["1", "6", "4+3", "4+4", "6+6", "5+5+3", "6+6+6+6+6"], f"words are met in even groups of 6 at most ({out['groups']})")
    check(out["right"] == {"asked": [12], "repeats": 0, "between": 0, "three": True}, f"all right: each asked three times, never twice running, none in between ({out['right']})")
    s = out["slips"]
    check(s["missed"] == 3 and s["right"] == 3 and s["done"] and s["rep"] == 0, f"a word that keeps slipping still gets to three, never asked twice running ({s})")
    check(s["tries"] == 3 and all(x.endswith("*") for x in s["tail"][0::2]) and all(x.startswith("a") for x in s["tail"][1::2]),
          f"…a learnt word comes between its turns once it is the only one left, and that answer counts for nothing ({s['tail']})")
    check(out["back"] == [0, 1, 2], f"a miss takes one right answer back, never below none ({out['back']})")
    check(out["single"] == 3, "one word alone is asked three times and ends")
    check(out["was"] == [[1], 1, 2, 3], f"a practice goes on from the counts it left off at ({out['was']})")
    unit = (HERE.parent / "static" / "js" / "unit.js").read_text(encoding="utf-8")
    card = (HERE.parent / "static" / "js" / "cards" / "practice.js").read_text(encoding="utf-8")
    # (meeting words: Enter is Got it, except on a focused link or button, which takes its own: Enter on Back goes back)
    on_key = re.search(r"const onKey = \(e\) => \{.*?\};\n", unit)
    keys = subprocess.run([node, "-e", r"""
let clicks = 0; const phase = "meet", host = { closest: () => null }, go = { click: () => clicks++ };
const $ = (s) => (s === "#go" ? go : null);
""" + (on_key.group(0) if on_key else "") + r"""
const el = (tag) => ({ closest: (sel) => (sel.split(",").map((x) => x.trim()).includes(tag) ? {} : null) });
const out = {};
for (const tag of ["body", "div", "button", "a", "summary", "input"]) { clicks = 0; let stopped = false; onKey({ key: "Enter", target: el(tag), defaultPrevented: false, preventDefault() { stopped = true; } }); out[tag] = clicks + (stopped ? 10 : 0); }
console.log(JSON.stringify(out));
"""], capture_output=True, text=True)
    got = json.loads(keys.stdout) if keys.returncode == 0 else keys.stderr.strip()[:200]
    check(got == {"body": 11, "div": 11, "button": 0, "a": 0, "summary": 0, "input": 0},
          f"meeting words, Enter is Got it, but a focused button, link or summary takes its own Enter (Back goes back) ({got})")
    check("wordRounds(groups[g].map((w) => w.de), WORD_RIGHT, counts)" in unit and "groups = evenGroups(batch, n)" in unit and "wordRounds(g, WORD_RIGHT, was)" in card
          and "groups = evenGroups(all, n)" in card and "wordGroupSize().then(" in unit and "wordGroupSize().then(" in card,
          "the Words step (and a pack) and the words card practise by it, in groups of their setting")
    check("keep?.set({ right: all.map(" in card and "which the card marked ${r.ok ?" in card and "wordRounds(g, WORD_RIGHT, was)" in card and "pluralNote(w.de)" in card
          and "(the answer isn't yours to give)" in card,
          "the words card tells its teacher where they are and what was marked wrong, goes on where it was, and takes a noun's plural note off the word")
    check("export const WORD_RIGHT = 3, WORD_GROUP = 15, WORD_GROUP_MIN = 5;" in js and "s?.settings?.word_group" in js and __import__("deutsch").SETTINGS["word_group"] == 15 and __import__("deutsch").WORD_GROUP_MIN == 5,
          "15 words at a time unless they chose, 5 at least, on the page as on the server")
    settings = (HERE.parent / "static" / "js" / "settings.js").read_text(encoding="utf-8")
    design = (HERE.parent / "docs" / "DESIGN.md").read_text(encoding="utf-8")
    check('seg("set-group", [...new Set([5, 10, 15, 20, 30,' in settings and "15 by default" in design and "Settings offers 5 to 30" in design
          and "the server takes 5 to 100" in design and "max(WORD_GROUP_MIN, min(100, int(req[\"word_group\"])))" in (HERE.parent / "app" / "deutsch.py").read_text(encoding="utf-8"),
          "DESIGN says the words at a time as they are: 15 by default, Settings 5 to 30, the server 5 to 100")
    check("grade: first.get(d) === 1 ? 1 : 3" in unit and "first.set(w.de, r.ok ? 3 : 1)" in unit and "if (done) { // right WORD_RIGHT times: learned\n          results.push(result(w.de));" in unit,
          "a word is saved once it is learned: missed the first time is Again, else Good (never Easy: minutes after it was shown)")
    # The words card's answer (its form's submit, cut out and run): a miss is typed once correctly before going on, as
    # in the Words step, and only the first answer to an asking counts.
    a = card.index("form.onsubmit = (e) => {") + len("form.onsubmit = ")
    handler = card[a:card.index("\n      };\n", a) + len("\n      }")]
    test = code + r"""
let answered = false, counted = false, lastAnswer = "", shown = 0;
const rounds = [wordRounds([0], 3)], g = 0, i = 0, ask = rounds[0].next(), w = { de: "der Tisch", en: "table" }, groups = [[0]], total = 3;
const el = () => ({ classList: { toggle() {} }, style: {}, textContent: "", focus() {} });
const $ = () => el(), $$ = () => [], body = {}, form = {}, out = { innerHTML: "" }, inp = { value: "", readOnly: false, focus() {} };
const check = (a, ans) => ({ ok: ans.includes(a) }), answersFor = (de) => [de], right = (k) => rounds[0].right(k), got = () => right(0);
const show = () => { shown++; }, tell = () => {}, quiet = () => true, speak = () => {}, ICONS = { check: "", x: "" }, sayBtn = () => "", esc = (x) => x, how = "";
const submit = eval("(" + HANDLER + ")"), ev = { preventDefault() {} }, steps = [];
const step = (typed) => { inp.value = typed; submit(ev); steps.push([answered, inp.readOnly, inp.value, rounds[0].missed(0), rounds[0].right(0), shown, /Type it once correctly to move on/.test(out.innerHTML)]); };
["der Tsch", "die Tisch", "der Tisch", ""].forEach(step);
console.log(JSON.stringify(steps));
""".replace("HANDLER", json.dumps(handler))
    done = subprocess.run([node, "-e", test], capture_output=True, text=True)
    steps = json.loads(done.stdout) if done.returncode == 0 else done.stderr.strip()[:300]
    check(steps == [[False, False, "", 1, 0, 0, True], [False, False, "", 1, 0, 0, True], [True, True, "der Tisch", 1, 0, 0, False], [True, True, "", 1, 0, 1, False]],
          f"the words card: a miss shows the answer and is typed once correctly to move on; only the first answer counts ({steps})")
    check("Type it once correctly to move on. It comes back in a later round." in card and "Type it once correctly to move on. It comes back in a later round." in unit,
          "…in the Words step's words")


LEARN_HARNESS = r"""
const WORD_RIGHT = 3;
const wordGroupSize = () => Promise.resolve(15);
const mem = {};
const localStorage = { getItem: (k) => (k in mem ? mem[k] : null), setItem: (k, v) => { mem[k] = String(v); }, removeItem: (k) => { delete mem[k]; } };
const store = { get(k, f) { const v = localStorage.getItem(k); return v === null ? f : JSON.parse(v); }, set(k, v) { localStorage.setItem(k, JSON.stringify(v)); } };
const ownKey = (k) => `de.t.${k}`;
const posts = [], sent = [];
const de = (path, body) => { posts.push({ path, body: JSON.parse(JSON.stringify(body)) }); return Promise.resolve({ ok: true }); };
const fetch = (url, o) => { sent.push({ url, keepalive: o.keepalive, body: JSON.parse(o.body), profile: o.headers["X-Profile"] }); return Promise.resolve({}); };
const apiHeaders = { "X-Profile": "t" };
const listeners = {};
const window = { addEventListener: (t, f) => (listeners[t] = f), removeEventListener: (t, f) => { if (listeners[t] === f) delete listeners[t]; } };
const document = { addEventListener() {}, removeEventListener() {} };
const esc = (s) => String(s ?? ""), ICONS = new Proxy({}, { get: () => "" }), sayBtn = () => "", speak = () => {}, toasts = [], toast = (t) => toasts.push(t);
let clock = 0; // (the page's active seconds: pageSecs)
const refreshBadges = () => {}, pageSecs = () => clock, diffWords = () => "";
const check = (v, ans) => ({ ok: ans.includes(v.trim()) }), answersFor = (d) => [d];
const els = {};
const scan = (h) => { for (const m of h.matchAll(/id="([\w-]+)"/g)) els[m[1]] = mk(m[1]); };
const mk = (id) => ({ id, value: "", disabled: false, style: {}, onclick: null, onkeydown: null, focus() {}, click() { this.onclick?.(); },
  _html: "", set innerHTML(h) { this._html = h; scan(h); }, get innerHTML() { return this._html; }, set textContent(t) {} });
const host = { _html: "", set innerHTML(h) { for (const k in els) delete els[k]; this._html = h; scan(h); }, get innerHTML() { return this._html; },
  querySelector: (s) => (s[0] === "#" ? els[s.slice(1)] || null : mk(s)), closest: () => null };
const $ = (s, root) => root.querySelector(s);
const tick = () => new Promise((r) => setTimeout(r, 0));
"""


def check_learn_session():
    """A unit's Words step (and a pack) run in node with a stand-in page (unit.js learnSession): a batch under way is kept
    in the browser, the words not saved yet go with a keepalive request as the page closes, and a reload goes on where it
    was (no word met again once its group's practice began, the counts and first answers as they were) and sends what
    wasn't saved; a word only shown before a reload is shown again; its end counts the whole batch, the words the page
    left out after a reload (saved by then) too, and drops what was kept."""
    print("-- a batch of new words across a reload")
    node = shutil.which("node")
    if not node:
        print("skip  unit.js's learnSession needs node")
        return
    js = (HERE.parent / "static" / "js" / "common.js").read_text(encoding="utf-8")
    unit = (HERE.parent / "static" / "js" / "unit.js").read_text(encoding="utf-8")
    rounds = js[js.index("export function wordRounds("):].replace("export function", "function")
    session = unit[unit.index("export function learnSession("):unit.index("/* ======================= Grammar")].replace("export function", "function")
    test = LEARN_HARNESS + rounds + session + r"""
const words = [{ de: "der Tisch", en: "table" }, { de: "gehen", en: "to go" }, { de: "die Lampe", en: "lamp" }];
const asked = () => { const m = host.innerHTML.match(/learn-en big">([^<]*)</); return m && words.find((w) => w.en === m[1]); };
const answer = (text) => { els.ans.value = text; els.ans.onkeydown({ key: "Enter", preventDefault() {} }); };
const KEY = ownKey("learn.unit:a1-01"), out = {};
let ended = null;
const how = { key: "unit:a1-01", path: "unit/a1-01/words", done: (r) => { ended = r; } };
(async () => {
  // two words shown, then a reload before their practice: they are shown again, and the time it took stays
  learnSession(host, how, words);
  await tick();
  clock += 1; els.go.click();
  clock = 0;
  learnSession(host, how, words);
  await tick();
  out.shown = { again: host.innerHTML.includes("New word 1 of 3"), met: store.get(KEY, {}).met, secs: store.get(KEY, {}).secs };
  els.go?.click(); els.go?.click(); els.go?.click(); // the three met, then their rounds
  let missed = false, n = 0;
  while (n++ < 40 && !((store.get(KEY, {}).right || {})["der Tisch"] >= 3)) {
    const w = asked();
    clock += 2;
    if (w.de === "gehen" && !missed) { missed = true; answer("geen"); answer("gehen"); } else answer(w.de);
    els.next.click();
  }
  const kept = store.get(KEY, null);
  listeners.pagehide(); // the tab closes (or reloads) before a save
  const owed = words.map((w) => w.de).filter((d) => kept.right[d] >= 3).sort().join(); // (der Tisch, and die Lampe if it got there too)
  out.hide = { sent: sent.map((x) => [x.url, x.keepalive, x.profile, x.body.results.map((r) => r.de).sort().join() === owed]), owed, posts: posts.length,
    kept: kept && [kept.met.length, kept.right["der Tisch"], kept.first.gehen, kept.saved.length] };
  // the page again, the same batch (the keepalive didn't arrive): no word met again, what wasn't saved goes now
  clock = 0; // (a reload starts the page's clock again)
  learnSession(host, how, words);
  await tick(); await tick();
  const total = words.reduce((n, w) => n + Math.min(kept.right[w.de] || 0, 3), 0);
  out.back = { recall: !!els.ans && !els.go, eyebrow: host.innerHTML.includes(`Say it in German · ${total} of 9 right`),
    posted: posts.map((x) => x.body.results.map((r) => r.de).sort().join() === owed) };
  // and again, nothing left unsaved: the server knows the words it took, so the page gives a shorter batch
  listeners.pagehide();
  const took = new Set(posts.flatMap((x) => x.body.results.map((r) => r.de)));
  out.back.sent = sent.length;
  clock = 0;
  learnSession(host, how, words.filter((w) => !took.has(w.de)));
  await tick(); await tick();
  out.back.short = [words.length - took.size, !!els.ans && !els.go];
  n = 0;
  while (n++ < 40 && asked()) { clock += 3; answer(asked().de); els.next.click(); }
  await tick(); await tick();
  const all = posts.flatMap((x) => x.body.results);
  out.end = { ended: !!ended, last: posts[posts.length - 1].body.end === true, grades: Object.fromEntries(all.map((r) => [r.de, r.grade])), missed: Object.fromEntries(all.map((r) => [r.de, r.missed ?? 0])),
    each: all.length, dropped: store.get(KEY, null) === null, secs: [kept.secs, clock, posts[posts.length - 1].body.secs],
    batch: posts[posts.length - 1].body.batch, toast: toasts[toasts.length - 1] };
  // kept on another day: only the words learnt and not saved yet are owed; the rest starts again
  const old = { day: "Mon Jan 01 2024", right: { a: 3, b: 3, c: 1 }, missed: { c: 2 }, tries: { a: 3, b: 3, c: 3 }, first: { a: 3, b: 1, c: 1 }, met: ["a", "b", "c"], saved: ["a"], secs: 90 };
  out.stale = keptRounds(old, "Tue Jan 02 2024");
  out.fresh = keptRounds(old, "Mon Jan 01 2024").met.length + keptRounds(old, "Mon Jan 01 2024").secs;
  console.log(JSON.stringify(out));
})();
"""
    done = subprocess.run([node, "-e", test], capture_output=True, text=True)
    out = json.loads(done.stdout) if done.returncode == 0 and done.stdout.strip() else {}
    check(bool(out), f"unit.js's learnSession runs in node ({done.stderr.strip()[:300]})")
    if not out:
        return
    sh = out["shown"]
    check(sh["again"] and sh["met"] == [] and sh["secs"] == 1,
          f"a word only shown before a reload is shown again (met once its group's practice begins), and the time stays ({sh})")
    h = out["hide"]
    check(h["sent"] == [["/api/de/unit/a1-01/words", True, "t", True]] and "der Tisch" in h["owed"] and h["posts"] == 0,
          f"the page closing: the word learnt and not saved goes with a keepalive request, as this learner ({h})")
    check(h["kept"] == [3, 3, 1, 0], f"…the batch under way is kept in the browser: the words met, the counts, the first answers, nothing saved yet ({h['kept']})")
    b = out["back"]
    check(b["recall"] and b["eyebrow"], f"the batch started again goes on where it was: no word met again, the right answers as they stood ({b})")
    check(b["posted"][:1] == [True], f"…and sends the word learnt before the reload that wasn't saved ({b['posted']})")
    check(b["sent"] == 1 and b["short"][0] in (1, 2) and b["short"][1],
          f"…reloaded again with the words the server took left out, it goes on in their rounds, none met again ({b})")
    e = out["end"]
    check(e["ended"] and e["last"] and e["each"] == 3 and e["grades"] == {"der Tisch": 3, "die Lampe": 3, "gehen": 1},
          f"…each word saved once with its first answer's grade: Good, never Easy, though typed at once; gehen missed the first time, before the reload ({e})")
    check(e["missed"] == {"der Tisch": 0, "die Lampe": 0, "gehen": 1}, f"…each with how often it was missed in its rounds, when it was (a word that took long is told apart) ({e['missed']})")
    check(e["dropped"], "…and the batch's end drops what the browser kept")
    check(e["batch"] == 3 and e["toast"] == "3 words learned · 2 right first time",
          f"…its end counts the whole batch that day, the words saved before a reload too, in what it posts and in the toast ({e['batch']}, {e['toast']})")
    check(e["secs"][0] > 0 and e["secs"][1] > 0 and e["secs"][2] == e["secs"][0] + e["secs"][1],
          f"…its end says the batch's active time, before the reload and after it ({e['secs']})")
    check(out["stale"] == {"right": {"b": 3}, "missed": {}, "tries": {"b": 3}, "first": {"b": 1}, "met": ["b"], "saved": [], "secs": 0} and out["fresh"] == 93,
          f"kept on another day, only a word learnt and not saved goes on (sent); the rest, and its time, start again ({out['stale']}, {out['fresh']})")
    check("window.addEventListener(\"pagehide\", onHide)" in unit and "window.removeEventListener(\"pagehide\", onHide)" in unit
          and "key: `unit:${ctx.id}`, path: `unit/${ctx.id}/words`" in unit
          and "key: `pack:${pack.id}`, path: `wordbank/${pack.id}/words`" in (HERE.parent / "static" / "js" / "wordbank.js").read_text(encoding="utf-8"),
          "a unit's Words step and a word bank pack each keep their batch under their own key, and save to their own route")


def check_returns():
    """The one exception to "Vocabulary never changes a review card": a word known for good (out of Review, deutsch.py
    kept_out) got wrong outright here comes back to Review, its memory untouched. A spelling slip with credit, a missing
    article, a wrong plural or another word for the same English leaves it where it is."""
    print("-- a word known for good, got wrong here")
    tmp = Path(tempfile.mkdtemp(prefix="check-vocab-back-"))
    try:
        prog = tmp / "progress"
        prog.mkdir()
        out = lambda cid, de, en: {"id": cid, "kind": "word", "de": de, "en": en, "state": "review", "s": 300.0, "d": 3.0, "due": NOW + 300 * DAY,
                                   "last": time.time() - 90 * DAY, "reps": 5, "lapses": 0, "suspended": True, "retired": time.time() - DAY}
        cards = {"w:der tisch": out("w:der tisch", "der Tisch", "table"), "w:der pass": out("w:der pass", "der Pass", "passport"),
                 "w:gehen": out("w:gehen", "gehen", "to go")}
        (prog / "cards.json").write_text(json.dumps(cards), encoding="utf-8")
        de = DeutschAPI(ROOT, Hub(), prog=prog, stt=NoSTT(), profile={"id": "t", "name": "T"})
        cards_now = lambda: json.loads((prog / "cards.json").read_text(encoding="utf-8"))
        before = (prog / "cards.json").read_bytes()
        for what, req in (("a spelling slip with credit", {"key": "der tisch", "singular": "der Tish", "plural": "die Tische"}),
                          ("the article left out", {"key": "der tisch", "singular": "Tisch", "plural": "die Tische"}),
                          ("the plural wrong", {"key": "der tisch", "singular": "der Tisch", "plural": "die Tisch"}),
                          ("another word for the same English", {"key": "der pass", "singular": "der Reisepass", "plural": "die Reisepässe"}),
                          ("right", {"key": "gehen", "singular": "gehen"})):
            s, r = de.post("vocab/answer", {**req, "seconds": 3})
            check(s == 200 and not r.get("back") and (prog / "cards.json").read_bytes() == before, f"{what}: the word stays known for good ({r.get('credit') or r.get('also') or ''})")
        s, r = de.post("vocab/answer", {"key": "der tisch", "singular": "die Tisch", "plural": "die Tische", "seconds": 3})
        c = cards_now()["w:der tisch"]
        check(r.get("back") is True and not c.get("suspended") and not c.get("retired") and c["returned"]["why"] == "missed"
              and c["returned"]["where"] == "vocab", "the article wrong: back in Review, and the answer says so")
        check(all(c[k] == cards["w:der tisch"][k] for k in ("s", "d", "reps", "lapses", "last", "state")) and c["due"] <= time.time() + 1,
              "…due now, its memory untouched (no lapse: its next answer in Review decides)")
        s, r = de.post("vocab/answer", {"key": "gehen", "singular": "laufen", "seconds": 3})
        check(r.get("back") is True and not cards_now()["w:gehen"].get("suspended"), "the word wrong: back in Review")
        s, r = de.post("vocab/answer", {"key": "gehen", "singular": "laufen", "seconds": 3})
        check(not r.get("back"), "…once: it isn't back twice")
        log = [json.loads(x) for x in (prog / "log.jsonl").read_text(encoding="utf-8").splitlines()]
        check([x.get("act") for x in log if x["type"] == "cards"] == ["came back", "came back"], "each a cards line, came back (Tandem's teacher)")
        check(cards_now()["w:der pass"] == cards["w:der pass"], "the other word known for good: untouched")
        row = de.vocab_rows()["der pass"]
        check(row["cls"] == "strong" and row["value"] >= V.STRONG_FROM, f"a word known for good reads strong, not shaky (it has no next turn in Review) ({row['cls']} {row['value']})")
        check(V.classify([], {**cards["w:der pass"], "suspended": False, "retired": None}, 0.6) == "shaky",
              "…a word still in Review with the same memory stays at the bottom of shaky (the Review-only cap)")
        # gehen: missed here (back), then right in Review and out again as known for good: the old miss was answered since
        c = cards_now()
        c["w:gehen"].update(suspended=True, retired=time.time() + 1)
        c["w:gehen"].pop("returned", None)
        (prog / "cards.json").write_text(json.dumps(c), encoding="utf-8")
        row = de.vocab_rows()["gehen"]
        check(row["cls"] == "strong", f"a miss here from before the answer that sent it out again doesn't make it weak ({row['cls']} {row['value']})")
        tried = de.vocab_attempts()["gehen"]
        later = [*tried, {"t": time.time() + 10, "s": 3, "word": 0}]
        st = V.strength(later, c["w:gehen"], time.time() + 20)
        check(V.classify(later, c["w:gehen"], st["value"]) == "weak", "…a miss after it left makes it weak (and brings it back)")
        # practised inside a phrase card: treated like known for good, not "shaky"
        folded = {**cards["w:der pass"], "retired": None, "folded_into": "p:x", "folded": time.time() - DAY}
        st = V.strength([], folded, time.time())
        check(V.classify([], folded, st["value"]) == "strong", f"a word practised inside a phrase card reads strong, not shaky ({st['value']})")
        de.shutdown(stt=False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def check_left_review():
    """What "in Review" and "known" mean for a word that left Review: Vocabulary's Already in Review (in_review) leaves out a
    word known for good, practised inside a phrase card, set aside or suspended by hand; the words the generation prompts
    are given as known (_known_words) leave out the set-aside and suspended ones, and keep those that left as known."""
    print("-- words that left Review")
    tmp = Path(tempfile.mkdtemp(prefix="check-vocab-left-"))
    try:
        prog = tmp / "progress"
        prog.mkdir()
        now = time.time()
        card = lambda de, **kw: {"id": "w:" + norm_key(de), "kind": "word", "de": de, "en": "x", "state": "review", "s": 30.0, "d": 4.0, "due": now + 9 * DAY,
                                 "last": now - 20 * DAY, "reps": 5, "lapses": 0, **kw}
        cards = [card("der Tisch", suspended=True, retired=now - DAY), card("der Pass", suspended=True, folded_into="p:x", folded=now - DAY),
                 card("gehen", suspended=True, leech=now - DAY, lapses=3), card("kommen", suspended=True), card("das Haus"),
                 card("die Frau", state="learning"), card("der Mann", state="queued")]
        (prog / "cards.json").write_text(json.dumps({c["id"]: c for c in cards}), encoding="utf-8")
        de = DeutschAPI(ROOT, Hub(), prog=prog, stt=NoSTT(), profile={"id": "t", "name": "T"})
        rows = de.vocab_rows()
        keys = [norm_key(c["de"]) for c in cards]
        check(all(k in rows for k in keys), f"(the words are the course's: {[k for k in keys if k not in rows]})")
        inr = sorted(k for k in keys if rows.get(k, {}).get("in_review"))
        check(inr == ["das haus", "die frau"] and sorted(r["key"] for r in V.matching([rows[k] for k in keys if k in rows], "review")) == inr,
              f"Already in Review: only the words Review asks, not one known for good, practised inside a phrase, set aside or suspended ({inr})")
        known = sorted(de._known_words(250))
        check(known == ["das Haus", "der Pass", "der Tisch", "die Frau"],
              f"the words the prompts are told the learner knows: not one set aside or suspended by hand, nor one not started ({known})")
        de.shutdown(stt=False)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    check_parsing()
    check_grading()
    check_slips()
    check_rounds()
    check_learn_session()
    check_strength()
    check_choosing()
    check_routes()
    check_returns()
    check_left_review()
    print(f"\n{len(FAILED)} failed" + (":\n  " + "\n  ".join(FAILED) if FAILED else ""))
    sys.exit(1 if FAILED else 0)
