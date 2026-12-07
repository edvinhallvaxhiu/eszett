"""Check language/app/sentences.py, how a word card's word is found inside German sentences: the forms of real course
entries (word_forms), where one stands in a sentence (find) with the rules that keep a different word from passing for it
(a verb, adjective or adverb only in lower case, a noun only with its capital, no bare verb stem, no article or
possessive, nothing inside a hyphenated word, no verb in a clause ending in a separable prefix, a separable verb only
joined), frames with a slot left open (has_frame), the loose test a typed answer gets (holds), and whether an English
line carries the word's meaning (gloss_in). The refused cases are real ones from the course's sentences.

Run: python3 language/tools/check_sentences.py
"""

import glob
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "app"))
os.environ.setdefault("DEUTSCH_MIND_WORKER", "0")

import sentences  # noqa: E402

failed = 0


def check(name, ok, detail=""):
    global failed
    print(f"{'ok  ' if ok else 'FAIL'}  {name}{f' ({detail})' if detail and not ok else ''}")
    failed += 0 if ok else 1



def away(de, t):
    """The learner's last request at time t, in this process and as another copy of the app sees it (upkeep.last_seen)."""
    de.last_request = t
    seen = de.prog / ".active"
    if seen.exists():
        os.utime(seen, (t, t))

def entries():
    """Every course word entry by its German (units first, then the word bank)."""
    out = {}
    for f in sorted(glob.glob(str(ROOT / "content" / "units" / "*.json"))) + sorted(glob.glob(str(ROOT / "content" / "wordbank" / "*.json"))):
        d = json.load(open(f, encoding="utf-8"))
        for w in d.get("words") or [w for p in d.get("packs") or [] for w in p.get("words") or []]:
            out.setdefault(w["de"], w)
    return out


def main():
    E = entries()
    w = lambda de: E[de]
    forms = lambda de: sentences.word_forms(w(de))
    found = lambda text, de: [t for _, t in sentences.find(text, w(de))]

    # -- word_forms on real entries
    f = forms("arbeiten")
    check("a verb: infinitive, present, Präteritum, participle", {"arbeiten", "arbeite", "arbeitest", "arbeitet", "arbeitete", "arbeiteten", "gearbeitet"} <= f, sorted(f))
    check("a verb: never the bare stem", "arbeit" not in f and "mein" not in forms("meinen"))
    check("a verb: never an article or a possessive", not ({"meine", "meinen", "meinem"} & forms("meinen")) and "sein" not in forms("sein"))
    check("sein: no regular present made up ('seit')", "seit" not in forms("sein") and {"ist", "war", "gewesen"} <= forms("sein"), sorted(forms("sein")))
    check("a strong verb: the listed third person and its du-form", {"fährt", "fährst", "fuhr", "fuhren", "gefahren"} <= forms("fahren"))
    f = forms("aufstehen")
    check("a separable verb: only its joined forms", {"aufstehen", "aufzustehen", "aufgestanden", "aufsteht", "aufstand"} <= f
          and not ({"stehe", "steht", "stand"} & f), sorted(f))
    check("a separable verb with a preposition: teilnehmen an", {"teilnehmen", "teilgenommen", "teilnimmt", "teilzunehmen"} <= forms("teilnehmen an + Dat."))
    check("a reflexive verb with a preposition: kümmern", {"kümmern", "kümmert", "gekümmert"} <= forms("sich kümmern um + Akk."))
    check("a case note is not part of the word", "helfen" in forms("helfen + Dat.") and "hilft" in forms("helfen + Dat."))
    check("a verb phrase has no one-token form", forms("Rad fahren") == frozenset())
    check("an adjective: base and endings", {"alt", "alte", "alter", "altes", "alten", "altem"} == set(forms("alt")), sorted(forms("alt")))
    check("an adjective in -e and in -el", {"leise", "leiser", "leisen"} <= forms("leise") and {"dunkle", "dunklen"} <= forms("dunkel"))
    check("an adjective with its preposition: the adjective alone", "zuständig" in forms("zuständig für + Akk."))
    check("an adverb: itself; one of two words: none", forms("gern") == frozenset({"gern"}) and forms("im Nachhinein") == frozenset())
    check("a noun: singular, endings, plural, capitalised", {"Tisch", "Tische", "Tisches", "Tischen"} <= forms("der Tisch")
          and all(x[0].isupper() for x in forms("der Tisch")))
    check("a noun without its plural on request", "Tische" not in sentences.word_forms(w("der Tisch"), plural=False))

    # -- find: what must be refused (the critic's cases from the content)
    refused = [("arbeiten", "Auf dem Weg zur Arbeit höre ich gern Podcasts."),
               ("rauchen", "Aus dem Fenster kam dicker Rauch."),
               ("danken (+ Dat.)", "Vielen Dank für Ihre Anfrage."),
               ("mieten", "Die Miete hängt nicht vom Einkommen ab."),
               ("lesen", "Beim Lesen des Vertrags habe ich etwas übersehen."),
               ("meinen", "Dann fällt mein langer Arbeitsweg weg."),
               ("meinen", "Das ist meine Schwester."),
               ("alt", "Im Alter wird vieles leichter."),
               ("grün", "Die Grünen haben die Wahl gewonnen."),
               ("online", "Online-Kurse sind sehr beliebt."),
               ("gehen", "Die Reform geht auf eine Initiative zurück."),
               ("liegen", "Die Entscheidung liegt erst morgen vor."),
               ("gehen", "Er geht morgen weg, und sie bleibt."),
               ("aufstehen", "Ich stehe jeden Tag um sieben auf."),
               ("der Tisch", "Wir tischen heute groß auf.")]
    for de, text in refused:
        check(f"refused: {de} in “{text}”", found(text, de) == [], found(text, de))
    # -- and what must be found
    accepted = [("arbeiten", "Ich arbeite heute lange.", ["arbeite"]),
                ("arbeiten", "Arbeitest du morgen?", ["Arbeitest"]),
                ("gehen", "Ich gehe nach Hause.", ["gehe"]),
                ("gehen", "Wir gehen ins Kino, und dann essen wir.", ["gehen"]),
                ("aufstehen", "Weil ich früh aufstehe, bin ich müde.", ["aufstehe"]),
                ("aufstehen", "Ich bin um sechs aufgestanden.", ["aufgestanden"]),
                ("danken (+ Dat.)", "Ich danke dir für alles.", ["danke"]),
                ("bezahlen", "Kann ich mit Karte bezahlen?", ["bezahlen"]),
                ("alt", "Das ist ein altes Haus.", ["altes"]),
                ("der Tisch", "Der Tisch ist neu.", ["Tisch"]),
                ("der Tisch", "Die Tische sind neu.", ["Tische"]),
                ("die Arbeit", "Auf dem Weg zur Arbeit höre ich Podcasts.", ["Arbeit"])]
    for de, text, want in accepted:
        check(f"found: {de} in “{text}”", found(text, de) == want, found(text, de))
    check("find counts words only (not punctuation) for the index", sentences.find("Ja, ich arbeite.", w("arbeiten")) == [(2, "arbeite")],
          sentences.find("Ja, ich arbeite.", w("arbeiten")))

    # -- frames, holds
    check("a frame with a slot left open", sentences.has_frame("Ich bin in … zur Schule gegangen.") and sentences.has_frame("Ich möchte ___.")
          and not sentences.has_frame("Ich bin in Berlin zur Schule gegangen."))
    check("holds: loose about case and spelled-out umlauts", sentences.holds("ich FAHRE morgen", w("fahren")) and sentences.holds("er faehrt", w("fahren")))
    check("holds: not when the word is missing", not sentences.holds("Kann ich mit Karte zahlen?", w("bezahlen")))

    # -- gloss_in
    check("gloss: a gloss word as it is", sentences.gloss_in("Can I pay by card?", w("bezahlen")))
    check("gloss: a regular form (works, working, worked)", all(sentences.gloss_in(x, w("arbeiten")) for x in ("She works late.", "I'm working.", "We worked hard.")))
    check("gloss: the German in its note is no gloss (to work (du arbeitest…))", sentences.glosses_of(w("arbeiten")) == {"to work"}, sentences.glosses_of(w("arbeiten")))
    check("gloss: a different meaning is refused", not sentences.gloss_in("I'd like a coffee.", w("bezahlen")))
    check("gloss: an irregular form isn't guessed (went for to go)", not sentences.gloss_in("We went home.", w("gehen")))
    check("gloss: every word of a gloss is needed", sentences.gloss_in("Who will take care of the dog?", w("sich kümmern um + Akk."))
          and not sentences.gloss_in("Take the dog.", w("sich kümmern um + Akk.")))

    words_in_sentences(E)
    followup(E)
    print(f"\n{'all ok' if not failed else f'{failed} FAILED'}")
    return 1 if failed else 0


# -- Part 3: words asked inside sentences (valid, evolved, the pool and its rotation, GET/POST review, the generated
# sentences of the daily tidy-up with Claude stubbed as check_mind.py's FakeClaude does) ---------------------------------

class Hub:
    def publish(self, *a, **k):
        pass


class FakeClaude:
    """claude_json.ask, stubbed: records each call and answers with answer(prompt)."""

    def __init__(self, answer):
        self.calls, self.answer = [], answer

    def __call__(self, prompt, schema, system, **kw):
        self.calls.append({"prompt": prompt, "system": system, **kw})
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer(prompt)


def words_in_sentences(E):
    import tempfile
    import time

    import claude_json
    import deutsch
    import srs
    import upkeep
    now = time.time()
    card = lambda de, uid: {**deutsch.DeutschAPI.word_card(None, E[de], uid, "A1"), "state": "review", "s": 40.0, "d": 5.0, "reps": 0,
                            "lapses": 0, "last": now - 10 * 86400, "due": now - 3600, "added": now - 90 * 86400}
    arb = card("arbeiten", "a1-02")

    # -- a word card as deutsch.word_card writes it ("plural": None for a verb) is still a verb
    check("a verb's card (plural: None) has a verb's forms, not a noun's", "arbeitet" in sentences.word_forms(arb)
          and [t for _, t in sentences.find("Ich arbeite heute.", arb)] == ["arbeite"], sorted(sentences.word_forms(arb))[:5])

    # -- valid: each rule
    v = lambda text, en, w=arb, **kw: sentences.valid(text, en, w, **kw)
    ok = v("Ich lerne Deutsch, weil ich in Berlin arbeite.", "I'm learning German because I work in Berlin.")
    check("valid: the gap where the word stands, the form as it stands", ok == {"de": "Ich lerne Deutsch, weil ich in Berlin ___.", "a": "arbeite"}, ok)
    check("valid: a sentence's first word, with its capital", (v("Arbeitest du morgen im Büro?", "Are you working at the office tomorrow?") or {}).get("a") == "Arbeitest")
    for text, en, why in (("Ich arbeite … Stunden.", "I work … hours.", "a slot left open"),
                          ("Ich arbeite.", "I work.", "too short"),
                          ("Ich arbeite " + "und ich lerne " * 6 + "viel.", "I work a lot.", "too long"),
                          ("Ich arbeite heute und er arbeitet morgen.", "I work today and he works tomorrow.", "the word twice"),
                          ("Ich arbeite heute, ARBEITEN ist gut.", "I work today, working is good.", "another form elsewhere"),
                          ("Ich arbeite heute im Büro.", "", "no English"),
                          ("Ich arbeite heute im Büro.", "I'm in the office today.", "the English without the meaning"),
                          ("Auf dem Weg zur Arbeit höre ich gern Podcasts.", "On the way to work I like listening to podcasts.", "the noun Arbeit")):
        check(f"valid refuses: {why}", v(text, en) is None, v(text, en))
    check("valid refuses: the word's own example (its card shows it)", sentences.valid(arb["ex"], arb["ex_en"], arb) is None if arb.get("ex") else True)
    steigen = {**E["steigen"], "id": "w:steigen"}
    check("valid refuses: a participle used as an adjective (die steigenden Preise)",
          sentences.valid("Die steigenden Preise machen vielen Familien Sorgen.", "The rising prices worry many families.", steigen) is None)
    zus = {**E["zusammen"], "id": "w:zusammen"}
    check("valid refuses: an adverb at a clause's end that is a separable prefix (sich zusammenreißen)",
          sentences.valid("Sie riss sich zusammen und hielt die Rede.", "She pulled herself together and gave the speech.", zus) is None)
    check("valid: the adverb in the middle of its clause is the adverb",
          (sentences.valid("Wir kochen heute zusammen das Abendessen.", "We are cooking dinner together today.", zus) or {}).get("a") == "zusammen")
    tisch = {**E["der Tisch"], "id": "w:der tisch"}
    check("valid: a noun's gap asks a singular", (sentences.valid("Der Tisch in der Küche ist neu.", "The table in the kitchen is new.", tisch) or {}).get("a") == "Tisch")
    check("valid refuses: a noun's plural in the gap (Review never asks the plural)",
          sentences.valid("Die Tische in der Küche sind neu.", "The tables in the kitchen are new.", tisch) is None)
    lehrer = {**E["der Lehrer / die Lehrerin"], "id": "w:x"} if "der Lehrer / die Lehrerin" in E else None
    if lehrer:
        check("valid: a noun whose plural is its singular (der Lehrer) can stand in the gap",
              (sentences.valid("Der Lehrer erklärt die Aufgabe noch einmal.", "The teacher explains the task again.", lehrer) or {}).get("a") == "Lehrer")
    known = frozenset({"büro", "heute", "im"}) | sentences.word_forms(arb)
    check("valid (generated): course words, function words and names pass", (v("Anna arbeitet heute im Büro.", "Anna works in the office today.", known=known) or {}).get("a") == "arbeitet")
    check("valid (generated): more than GEN_UNKNOWN unknown words are refused",
          v("Anna arbeitet heute im riesigen glänzenden Hochhausbüro.", "Anna works in the huge shiny tower office today.", known=known) is None)

    with tempfile.TemporaryDirectory() as tmp:
        de = deutsch.DeutschAPI(ROOT / "content", Hub(), None, prog=Path(tmp), stt=None)
        st = de.state()
        st["current"] = "a2-02"  # (A2's second unit: gate A2; the course's sentences up to it)
        de.save(st)
        cards = {arb["id"]: arb}
        de.save_cards(cards)
        st = de.state()
        ctx = de.sentence_ctx(st, cards)
        check("the learner's level and reach", ctx["gate"] == "A2" and ctx["reach"] == de.order.index("a2-02"), (ctx["gate"], ctx["reach"]))

        # -- evolved: each condition
        check("evolved: an A1 verb held 3+ weeks, the learner at A2", sentences.evolved(arb, ctx))
        for change, why in (({"s": 10.0}, "not held 3 weeks"), ({"state": "learning"}, "in learning (after a lapse)"),
                            ({"suspended": True, "retired": now}, "out of Review"), ({"level": "A2"}, "its level is the learner's"),
                            ({"pos": "phrase"}, "a phrase"), ({"returned": {"why": "missed"}}, "just back in Review"),
                            ({"retire_on": [3]}, "an answer now would make it known for good"),
                            ({"seeded": True, "seeded_at": arb["last"]}, "seeded by Test out, never answered since")):
            check(f"evolved: not when {why}", not sentences.evolved({**arb, **change}, ctx))
        check("evolved: not with the setting off", de.sentence_ctx({**st, "settings": {**st["settings"], "evolve_cards": False}}, cards) is None)

        # -- the pool: the course's sentences of a later level up to theirs, from units they reached; bank examples of words they know
        p = sentences.pool(de, arb, ctx)
        src = {x["k"]: x for x in sentences._authored_valid(de, arb)}
        pos = ctx["unit_pos"]
        check("pool: SENTENCES at most, all A2, from units up to the one they're on", 0 < len(p) <= sentences.SENTENCES
              and all(x["lv"] == "A2" and src[x["k"]]["unit"] and pos[src[x["k"]]["unit"]] <= ctx["reach"] for x in p), p)
        bank = next((x for x in src.values() if x["pack"] and x["lv"] == "A2"), None)
        st0 = dict(st, current="a2-01")
        ctx0 = de.sentence_ctx(st0, cards)
        before = [x["k"] for x in sentences.pool(de, arb, ctx0)]
        check("pool: no unit's sentence past where they are (a2-01: none for arbeiten yet)", not any(src[k]["unit"] for k in before) if before else True, before)
        if bank:
            ctx_b = {**ctx0, "cards": {**cards, "w:" + bank["owner"]: {"id": "w:" + bank["owner"], "kind": "word", "state": "review"}}}
            check("pool: a word bank example only once its own word is learnt", bank["k"] not in before
                  and bank["k"] in [x["k"] for x in sentences.pool(de, arb, ctx_b)])

        # -- the rotation: reps % (n + 1), the last slot the word alone
        n = len(p)
        slots = [sentences.ask_for(de, {**arb, "reps": r}, ctx) for r in range(n + 1)]
        check("rotation: each sentence in turn, then the word alone", [x and x["k"] for x in slots[:n]] == [x["k"] for x in p] and slots[n] is None)
        check("rotation: an ask carries the forms for 'right word, another form'", "arbeitet" in (slots[0] or {}).get("forms", []))

        # -- GET review: `ask` served, and not with the setting off, with retire_on, or with no sentence
        code, r = de.get("review", {"limit": "60"})
        got = next((c for c in r["cards"] if c["id"] == arb["id"]), {})
        check("GET review: a word asked inside a sentence carries `ask`", code == 200 and got.get("ask", {}).get("k") == p[0]["k"]
              and "___" in got["ask"]["de"], got.get("ask"))
        check("GET review: `ask` is never saved", "ask" not in de.cards()[arb["id"]])
        check("GET review: the ask carries the English to show (a note naming the word's own forms left out) and the words that mean the same",
              got.get("ask", {}).get("we") == "to work" and isinstance(got.get("ask", {}).get("others"), list), {k: got.get("ask", {}).get(k) for k in ("we", "others")})
        st["settings"]["evolve_cards"] = False
        de.save(st)
        code, r = de.get("review", {"limit": "60"})
        check("GET review: no `ask` with the setting off", not r["cards"][0].get("ask"))
        st["settings"]["evolve_cards"] = True
        de.save(st)
        ripe = {**arb, "s": 300.0, "reps": 4, "last": now - 300 * 86400, "due": now - 3600}
        de.save_cards({arb["id"]: ripe})
        code, r = de.get("review", {"limit": "60"})
        check("GET review: a word whose answer would make it known for good is asked alone (retire_on, no ask)",
              r["cards"][0].get("retire_on") and not r["cards"][0].get("ask"), {k: r["cards"][0].get(k) for k in ("retire_on", "ask")})
        st["current"] = "a2-01"
        de.save(st)
        de.save_cards({arb["id"]: arb})
        code, r = de.get("review", {"limit": "60"})
        check("GET review: no sentence ready, the word is asked as it always was", not r["cards"][0].get("ask"))
        st["current"] = "a2-02"
        de.save(st)

        # -- POST review: the sentence logged; a sentence answer never retires a word
        code, out = de.post("review", {"id": arb["id"], "grade": 3, "as": "sentence", "sent": p[0]["k"], "ms": 4000, "mode": "type", "given": "arbeite"})
        row = json.loads((Path(tmp) / "reviews.jsonl").read_text(encoding="utf-8").splitlines()[-1])
        check("POST review: reviews.jsonl says it was asked inside a sentence, and which", row.get("as") == "sentence" and row.get("sent") == p[0]["k"], row)
        de.save_cards({arb["id"]: ripe})
        code, out = de.post("review", {"id": arb["id"], "grade": 3, "as": "sentence", "sent": p[0]["k"]})
        check("POST review: a right answer inside a sentence doesn't make a word known for good", code == 200 and not out.get("retired")
              and not de.cards()[arb["id"]].get("suspended"))
        de.save_cards({arb["id"]: arb})

        # -- Not a good sentence
        check("cards/sentence: a key that isn't one is refused", de.post("cards/sentence", {"id": arb["id"], "k": "x"})[0] == 400)
        code, out = de.post("cards/sentence", {"id": arb["id"], "k": p[0]["k"]})
        ctx = de.sentence_ctx(de.state(), de.cards())
        check("cards/sentence: that sentence is never used for that word again", code == 200 and p[0]["k"] not in [x["k"] for x in sentences.pool(de, arb, ctx)])

        # -- the setting: a bool or the setting as it was
        de.post("settings", {"evolve_cards": "yes"})
        check("settings: evolve_cards takes on or off only", de.state()["settings"]["evolve_cards"] is True)
        de.post("settings", {"evolve_cards": False})
        check("settings: evolve_cards off", de.state()["settings"]["evolve_cards"] is False)
        de.post("settings", {"evolve_cards": True})

        # -- generated sentences: the daily tidy-up's step, Claude stubbed
        st = de.state()
        st["current"] = "a2-01"  # (no sentence of the course's for arbeiten yet: it is one Claude writes for)
        de.save(st)
        de.save_cards({arb["id"]: arb})
        def answer(prompt):
            ids = [json.loads(x)["id"] for x in prompt.splitlines() if x.startswith("{")]
            return {"words": [{"id": i, "sentences": [
                {"de": "Anna arbeitet heute im Büro.", "en": "Anna works in the office today."},          # valid
                {"de": "Ich arbeite und du arbeitest.", "en": "I work and you work."},                     # the word twice
                {"de": "Ben arbeitet am Montag lange.", "en": "Ben works late on Monday."},                # valid
                {"de": "Lisa arbeitet morgen nicht.", "en": "Lisa isn't working tomorrow."}]}             # past GEN_EACH: not read
                for i in ids] + [{"id": "w:nope", "sentences": [{"de": "Ich arbeite gern.", "en": "I like to work."}]}]}
        fake = FakeClaude(answer)
        real = claude_json.ask
        claude_json.ask = fake
        try:
            away(de, now - 3600)  # (away: the tidy-up runs)
            (Path(tmp) / "reviews.jsonl").write_text("", encoding="utf-8")
            rec = upkeep.run(de)
            cache = sentences.load_cache(Path(tmp))
            items = (cache["words"].get(arb["id"]) or {}).get("items") or []
            check("generate: one call, the card editor's model (not the Background model), effort low",
                  len(fake.calls) == 1 and fake.calls[0]["model"] == sentences.GEN_MODEL == "sonnet" and fake.calls[0]["effort"] == "low", fake.calls)
            check("generate: only the valid sentences are kept (GEN_EACH a word, none for a card not sent), in generated/sentences.json",
                  [x["de"] for x in items] == ["Anna ___ heute im Büro.", "Ben ___ am Montag lange."] and set(cache["words"]) == {arb["id"]}
                  and all(x["lv"] == "A2" for x in items), items)
            check("generate: the day's record counts them", rec.get("sentences") == 2 and "sentences" in rec.get("steps", []), rec)
            check("generate: a try counted at that level", cache["words"][arb["id"]]["tries"] == {"A2": 1})
            code, r = de.get("review", {"limit": "60"})
            check("generate: GET review asks it, marked as Claude's", (r["cards"][0].get("ask") or {}).get("gen") is True, r["cards"][0].get("ask"))
            # a second day: it has 2 now, so it isn't asked for again
            ctx = de.sentence_ctx(de.state(), de.cards())
            check("generate: a word with GEN_FEW sentences isn't sent again", sentences.wanting(de, de.cards(), ctx) == [])
            # tries: a word Claude couldn't write for is tried GEN_TRIES times per level
            d = sentences.load_cache(Path(tmp))
            d["words"] = {arb["id"]: {"items": [], "tries": {"A2": sentences.GEN_TRIES}}}
            sentences.save_cache(de, d)
            ctx = de.sentence_ctx(de.state(), de.cards())
            check("generate: not tried again at a level past GEN_TRIES", sentences.wanting(de, de.cards(), ctx) == [])
            # the learner's level moves on and back: Claude's sentences stay, chosen by level (critic, problem 9)
            d["words"] = {arb["id"]: {"items": items, "tries": {"A2": 1}}}
            sentences.save_cache(de, d)
            st = de.state()
            st["current"] = "b1-01"
            de.save(st)
            ctx = de.sentence_ctx(de.state(), de.cards())
            de.post("cards/sentence", {"id": arb["id"], "k": "0000000000"})  # (a request that writes the cache: nothing is dropped by it either)
            check("level move: at B1 the A2 sentences Claude wrote are kept", ctx["gate"] == "B1"
                  and [x["k"] for x in sentences.load_cache(Path(tmp))["words"][arb["id"]]["items"]] == [x["k"] for x in items])
            st["current"] = "a2-01"
            de.save(st)
            ctx = de.sentence_ctx(de.state(), de.cards())
            check("level move: back at A2 nothing was deleted", {x["k"] for x in sentences.pool(de, arb, ctx)} == {x["k"] for x in items})
            # a failure of Claude: today's error, nothing kept, no try counted
            fake.answer = RuntimeError("Claude is unavailable")
            fake.calls.clear()
            d["words"] = {}
            sentences.save_cache(de, d)
            st = de.state()
            st.pop("card_upkeep", None)
            de.save(st)
            de.upkeep_day = None
            away(de, time.time() - 3600)  # (away again: the GET review above was a request)
            rec = upkeep.run(de)
            check("generate: Claude failing is the day's error, and no try is counted", "unavailable" in (rec.get("error") or "")
                  and not sentences.load_cache(Path(tmp))["words"].get(arb["id"]), rec.get("error"))
            # Every sentence Claude writes refused: the day's second call doesn't send the same words again (recheck 4).
            fake.answer = lambda prompt: {"words": [{"id": json.loads(x)["id"], "sentences": [{"de": "Nein danke.", "en": "No thanks."}]}
                                                    for x in prompt.splitlines() if x.startswith("{")]}
            fake.calls.clear()
            st = de.state()
            st.pop("card_upkeep", None)
            de.save(st)
            de.upkeep_day = None
            away(de, time.time() - 3600)
            rec = upkeep.run(de)
            sent = [json.loads(x)["id"] for c in fake.calls for x in c["prompt"].splitlines() if x.startswith("{")]
            check("generate: every sentence refused, the day's second call doesn't send the same word again", sent == [arb["id"]]
                  and rec.get("sentence_sent") == [arb["id"]], (sent, rec.get("sentence_sent")))
        finally:
            claude_json.ask = real

        # -- what Tandem's teacher reads
        import tandem_know
        asked, _ = tandem_know._review_prompt(arb, {"as": "sentence"})
        check("Tandem: an answer inside a sentence reads so", asked.endswith("asked inside a sentence"), asked)
        st = de.state()
        st["current"] = "a2-02"
        de.save(st)
        de.save_cards({arb["id"]: arb})
        ag = type("Ag", (), {"de": de})()
        text = tandem_know.cat_review(ag)
        check("Tandem: look_up review says how many words are asked inside a sentence", "Asked inside a sentence (1)" in text, text[-400:])
        check("Tandem: look_up settings names the setting", "Old words asked in sentences (Review): on" in tandem_know.cat_settings(ag))

    # -- the daily tidy-up's fold, on a verb card as deutsch.word_card writes it ("plural": None): it is a verb
    host = {"id": "p:work", "kind": "phrase", "curated": True, "task": "translate", "prompt": "I work in Berlin.", "answers": ["Ich arbeite in Berlin."],
            "state": "review", "s": 20.0}
    check("fold: a verb card with plural None is folded into the phrase that practises it",
          (upkeep.fold_host(arb, upkeep.fold_hosts({"p:work": host})) or {}).get("id") == "p:work")


def followup(E):
    """The follow-up review's cases: split separable verbs and impersonal "es" refused, short sentences with fewer
    unknown words, an English line that is a sentence, comparatives, Claude's sentences topped up per level and capped,
    "Use it again", Tandem's count of words with a sentence, and the page's grade for a form written with oe/ss."""
    import shutil
    import subprocess
    import tempfile
    import time

    import deutsch
    import tandem_know
    w = lambda de: {**E[de], "id": "w:" + deutsch.norm_key(E[de]["de"])}
    found = lambda text, de: [t for _, t in sentences.find(text, w(de))]
    sentences.separables(E.values())
    for de, text in (("rufen", "Ben ruft seine Mutter öfter an als Tom."), ("rufen", "Ich rufe dich an wenn ich Zeit habe."),
                     ("stehen", "Er steht früher auf als seine Schwester."), ("kommen", "Kommst du heute Abend mit ins Kino?"),
                     ("rufen", "Ich rufe dich an sofort nach der Arbeit."),  # (anrufen is a course word; "an sofort" is no preposition's)
                     ("gehen", "Wie geht es dir heute?"), ("gehen", "Wie geht's dir?"), ("gehen", "Es geht mir gut.")):
        check(f"refused: {de} in “{text}” (split, or impersonal)", found(text, de) == [], found(text, de))
    for de, text, want in (("gehen", "Ich gehe mit meiner Mutter einkaufen.", ["gehe"]), ("warten (auf + Akk.)", "Ich warte an der Tür.", ["warte"]),
                           ("kommen", "Ich komme aus Berlin.", ["komme"]), ("rufen", "Er ruft den Hund.", ["ruft"])):
        check(f"still found: {de} in “{text}”", found(text, de) == want, found(text, de))
    arb = w("arbeiten")
    known = frozenset({"heute", "im", "büro"}) | sentences.word_forms(arb)
    check("valid (generated): a short sentence (under GEN_SHORT words) may hold one unknown word, not two",
          sentences.valid("Anna arbeitet unermüdlich im Hochofenwerk.", "Anna works tirelessly in the blast furnace plant.", arb, known=known) is None
          and (sentences.valid("Anna arbeitet heute im Hochofenwerk.", "Anna works in the blast furnace plant today.", arb, known=known) or {}).get("a") == "arbeitet")
    check("valid: an English line that is only the gloss is no translation", sentences.valid("Ich arbeite heute im Büro.", "work", arb) is None
          and sentences.valid("Ich arbeite heute im Büro.", "I work", arb) is None)
    fr = w("früh")
    check("valid: a comparative gap the English doesn't ask for is refused (früher for “early”)",
          sentences.valid("Ich mache heute früher Feierabend.", "I'm finishing work early today.", fr) is None)
    check("valid: after ein, -er is the plain ending (ein früher Termin)",
          (sentences.valid("Das ist ein früher Termin für mich.", "That is an early appointment for me.", fr) or {}).get("a") == "früher")
    check("valid: a comparative the English asks for (more, than)", sentences._comparative_en("He comes more often than me.", fr)
          and sentences._comparative_en("We left earlier.", fr) and not sentences._comparative_en("We left early.", fr))

    tmp = Path(tempfile.mkdtemp(prefix="check-sent-follow-"))
    real_valid = sentences._authored_valid
    try:
        de = deutsch.DeutschAPI(ROOT / "content", Hub(), None, prog=tmp, stt=None)
        now = time.time()
        card = {**deutsch.DeutschAPI.word_card(None, E["arbeiten"], "a1-02", "A1"), "state": "review", "s": 40.0, "d": 5.0, "reps": 0,
                "lapses": 0, "last": now - 10 * 86400, "due": now - 3600, "added": now - 90 * 86400}
        de.save_cards({card["id"]: card})
        sentences._authored_valid = lambda de, w: []  # (a word the course has no sentence for: Claude's are all it has)
        unit = lambda L: next(u for u in de.order if de.meta[u]["level"] == L)
        st = de.state()
        st["current"] = unit("B2")
        de.save(st)
        old = [{"k": f"{i:010x}", "de": "Anna ___ heute im Büro.", "a": "arbeitet", "en": "Anna works in the office today.", "lv": "B2", "ts": now - 100 + i}
               for i in range(3)]
        d = sentences.load_cache(tmp)
        d["words"] = {card["id"]: {"items": old, "tries": {"B2": 1}}}
        sentences.save_cache(de, d)
        ctx = de.sentence_ctx(de.state(), de.cards())
        check("level: at B2 its three B2 sentences are enough", ctx["gate"] == "B2" and sentences.wanting(de, de.cards(), ctx) == [])
        st = de.state()
        st["current"] = unit("C1")
        de.save(st)
        ctx = de.sentence_ctx(de.state(), de.cards())
        check("level: at C1 the B2 ones no longer count: it gets sentences written at C1", ctx["gate"] == "C1"
              and [c["id"] for c in sentences.wanting(de, de.cards(), ctx)] == [card["id"]])
        n = sentences.keep_generated(de, [card], {"words": [{"id": card["id"], "sentences": [
            {"de": "Ben arbeitet am Montag lange.", "en": "Ben works late on Monday."},
            {"de": "Lisa arbeitet morgen nicht im Büro.", "en": "Lisa isn't working in the office tomorrow."}]}]}, "C1", now)
        d = sentences.load_cache(tmp)
        items = d["words"][card["id"]]["items"]
        check("level: the C1 ones are kept and asked first", n == 2 and sentences.pool(de, card, de.sentence_ctx(de.state(), de.cards()))[0]["lv"] == "C1")
        d["words"][card["id"]]["items"] = old * 3 + items
        sentences.save_cache(de, d)
        sentences.keep_generated(de, [card], {"words": []}, "C1", now)
        check(f"cache: at most GEN_KEEP ({sentences.GEN_KEEP}) a word, the newest",
              len(sentences.load_cache(tmp)["words"][card["id"]]["items"]) == sentences.GEN_KEEP
              and sentences.load_cache(tmp)["words"][card["id"]]["items"][-1]["lv"] == "C1")
        k = items[0]["k"]
        de.post("cards/sentence", {"id": card["id"], "k": k})
        code, r = de.post("cards/sentence", {"id": card["id"], "k": k, "off": False})
        check("Use it again: a sentence turned off is back", code == 200 and r.get("off") is False and not sentences.load_cache(tmp)["off"].get(card["id"]))
        ag = type("A", (), {"de": de})()
        check("Tandem: words with a sentence are counted", "Asked inside a sentence (1)" in tandem_know.cat_review(ag))
        sentences._authored_valid = lambda de, w: []
        d = sentences.load_cache(tmp)
        d["words"] = {}
        sentences.save_cache(de, d)
        check("Tandem: a word that could be asked in a sentence but has none isn't counted", "Asked inside a sentence" not in tandem_know.cat_review(ag))
        de.shutdown(stt=False)
    finally:
        sentences._authored_valid = real_valid
        shutil.rmtree(tmp, ignore_errors=True)

    # The English above a sentence: a note in brackets stays unless it names the word's own forms (recheck 3, problem 1).
    pe = lambda de: sentences.prompt_en(w(de))
    check("prompt_en: notes that tell a word apart stay ((reside), (on foot), (a fact)); one naming its own forms goes",
          pe("wohnen") == "to live (reside)" and pe("gehen") == "to go (on foot)" and pe("arbeiten") == "to work"
          and "(a fact)" in pe("wissen"), [pe(x) for x in ("wohnen", "gehen", "arbeiten", "wissen")])
    # A later part that holds the word's own form, or the gap's answer, goes too; so does a separable verb's split form.
    check("prompt_en: \"to do; Das tut mir leid. = I'm sorry.\" shows \"to do\" (tut is the gap's answer)",
          pe("tun") == "to do" and sentences.prompt_en(w("tun"), "tut") == "to do", pe("tun"))
    check("prompt_en: anfangen's \"(du fängst an)\" goes (the prefix apart); a later part with no form of the word stays",
          pe("anfangen") == "to begin, to start" and pe("wissen") == "to know (a fact); irregular in the singular"
          and pe("leben") == "to live (be alive; live somewhere)", [pe("anfangen"), pe("wissen"), pe("leben")])
    check("prompt_en: the gap's answer named in a later part goes, the meaning itself always stays",
          sentences.prompt_en({"de": "rund", "en": "round; rund um die Uhr", "pos": "adj"}, "rund") == "round"
          and sentences.prompt_en({"de": "das Hotel", "en": "hotel", "pos": "noun", "plural": "die Hotels"}, "Hotel") == "hotel")
    tmp2 = Path(tempfile.mkdtemp(prefix="check-sent-others-"))
    try:
        de = deutsch.DeutschAPI(ROOT / "content", Hub(), None, prog=tmp2, stt=None)
        oth = lambda x: {o["h"]: o["f"] for o in sentences.others_for(de, w(x))}
        wo, ge, wi = oth("wohnen"), oth("gehen"), oth("wissen")
        check("others_for: the course words with the same English, with their forms (the server's data, from by_gloss)",
              "lebe" in wo.get("leben", []) and "fahren" in ge.get("fahren", []) and "kenne" in wi.get("kennen", []), (sorted(wo), sorted(ge), sorted(wi)))
        check("others_for: never a form of the asked word itself", not any("wohne" in f or "wohnt" in f for f in wo.values()))
        # Every same-meaning word is sent, not the first 8 by key (recheck 4: ungefähr for rund, weiterhin for trotzdem were
        # left out and graded wrong); an entry of several words is not sent by one of them ("wie" for "nach wie vor").
        ru, tr, no, ne = oth("rund"), oth("trotzdem"), oth("noch"), oth("nehmen")
        check("others_for: every same-meaning course word (rund: ungefähr, etwa; trotzdem: weiterhin, überhaupt, still; nehmen: verfügen über)",
              "ungefähr" in ru.get("ungefähr", []) and "etwa" in ru and "weiterhin" in tr and "überhaupt" in tr and "still" in tr.get("still", [])
              and "verfüge" in ne.get("verfügen über + Akk.", []) and len(tr) >= 9, (sorted(ru), sorted(tr), sorted(ne)))
        check("others_for: an entry of several words is never sent by one of its words (nach wie vor, viel – mehr – am meisten)",
              "nach wie vor" not in tr and "nach wie vor" not in no and not any(o["h"].startswith("viel ") for o in sentences.others_for(de, w("viel"))))
        # Words that can never get a sentence are not sent to Claude; accented letters are letters.
        st = de.state()
        st["current"] = next(u for u in de.order if de.meta[u]["level"] == "A2")
        de.save(st)
        now = time.time()
        mk = lambda x: {**deutsch.DeutschAPI.word_card(None, E[x], "a1-02", "A1"), "state": "review", "s": 40.0, "d": 5.0, "reps": 0,
                        "lapses": 0, "last": now - 10 * 86400, "due": now - 3600, "added": now - 90 * 86400}
        never = [x for x in ("Rad fahren", "die Eltern (Pl.)", "die Geschwister (Pl.)") if x in E]
        cards = {c["id"]: c for c in (mk(x) for x in never)}
        sentences._authored_valid = lambda de, w: []
        ctx = de.sentence_ctx(de.state(), cards)
        check(f"wanting: a word no sentence can ask ({', '.join(never)}) is not sent to Claude", never and all(sentences.evolved(c, ctx) for c in cards.values())
              and sentences.wanting(de, cards, ctx) == [])
        de.shutdown(stt=False)
    finally:
        sentences._authored_valid = real_valid
        shutil.rmtree(tmp2, ignore_errors=True)
    if "das Café" in E:
        cafe = w("das Café")
        check("accented letters: das Café has its own forms, and a sentence can ask it", "Café" in sentences.word_forms(cafe)
              and (sentences.valid("Wir sitzen heute lange im Café am Markt.", "We are sitting in the café at the market for a long time today.", cafe) or {}).get("a") == "Café",
              sorted(sentences.word_forms(cafe)))
    check("accented letters are letters (no token cut at é)", sentences.WORD.findall("Ein Püree im Café.") == ["Ein", "Püree", "im", "Café"])

    # The page (review.js): a form written with oe/ss is graded as the same spelling on the exact form (Hard), never lower
    # for the right form than for another one.
    node = shutil.which("node")
    if not node:
        print("skip  review.js's grade needs node")
        return
    js = (HERE.parent / "static" / "js" / "common.js").read_text(encoding="utf-8")
    rv = (HERE.parent / "static" / "js" / "review.js").read_text(encoding="utf-8")
    code = ("const esc = (s) => String(s);\n"
            + js[js.index("const QUOTES ="):js.index("/** A word-by-word comparison")].replace("export function", "function")
            + rv[rv.index("function sentenceForm("):rv.index("let onCard = null;")])
    cases = [["aufgehoert", "aufgehört", ["aufhören", "aufgehört", "hört auf"]], ["oeffnen", "öffnest", ["öffnen", "öffnest", "öffnet"]],
             ["oeffnest", "öffnest", ["öffnen", "öffnest", "öffnet"]], ["gross", "großen", ["groß", "große", "großen"]],
             ["grossen", "großen", ["groß", "große", "großen"]], ["weiss", "weiß", ["weiß", "wissen"]],
             ["öffnen", "öffnest", ["öffnen", "öffnest"]], ["öffnest", "öffnest", ["öffnen", "öffnest"]], ["der Tisch", "Tisch", ["Tisch"]]]
    test = code + f"""
const out = {json.dumps(cases)}.map(([g, a, forms]) => {{
  const ask = {{ a, forms, de: "x ___ y" }}, c = {{ de: forms[0] }};
  let r = check(g, [a, "x " + a + " y"]);
  if (!r.ok) r = sentenceForm(g, ask, c) || r;
  return suggestGrade(r, {{ ms: 2000, slow: 30000, quick: 99999, blanks: null }});
}});
const others = [{{ h: "leben", f: ["lebe", "lebst", "lebt", "leben"] }}, {{ h: "der Pass", f: ["pass", "passes"] }}];
const ow = ["lebe", "Lebe", "lebe gern", "wohne", "der Pass", "", "leben"].map((g) => otherWord(g, {{ a: "wohne", others }}));
console.log(JSON.stringify(out));
console.log(JSON.stringify(ow));"""
    done = subprocess.run([node, "-e", test], capture_output=True, text=True)
    outs = done.stdout.splitlines() if done.returncode == 0 else []
    g = json.loads(outs[0]) if outs else []
    ow = json.loads(outs[1]) if len(outs) > 1 else []
    check("review.js: another course word for the same English is asked again, not graded (lebe for wohnen; any case; with an article)",
          ow[:6] == [{"h": "leben"}, {"h": "leben"}, None, None, {"h": "der Pass", "same": True}, None], ow)
    check("review.js: the other word typed as it is written is said once (\"leben means this too\", not \"leben is leben\")",
          ow[6:] == [{"h": "leben", "same": True}], ow)
    check("review.js's sentence grading runs", len(g) == len(cases), done.stderr.strip()[:300])
    if len(g) == len(cases):
        G = dict(zip([c[0] for c in cases], g))
        check("sentence: the right form written with oe/ss is Hard, as the same spelling on any form (not lower than another form)",
              G["aufgehoert"] == 2 and G["weiss"] == 2 and G["oeffnen"] == 2 and G["gross"] == 2 and G["oeffnest"] >= G["oeffnen"]
              and G["grossen"] >= G["gross"], G)
        check("sentence: another form spelled right is Good, the form asked Easy, the word with its article a slip only (as capitals)",
              G["öffnen"] == 3 and G["öffnest"] == 4 and G["der Tisch"] == 4, G)


if __name__ == "__main__":
    sys.exit(main())
