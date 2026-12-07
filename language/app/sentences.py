"""Words inside sentences: the forms a word card's word takes in running German (word_forms), where one of them stands
in a German sentence (find), and whether an English line carries the word's sense (gloss_in).

The daily tidy-up (upkeep.py) folds a word into a phrase card that already practises it only when every German answer
of that card holds one of the word's forms and its English holds one of the word's meanings. The rules are strict on
purpose, because a wrong match is worse than none: a fold that should have been made costs one review now and then; one
made on a different word takes a word out of Review that nothing practises. So:

- A verb, adjective or adverb is matched only in lower case (or as a sentence's first word), and a noun only with its
  capital: "Arbeit" is not a form of arbeiten, "im Alter" not of alt, "Vielen Dank" not of danken.
- The bare verb stem is not a form ("mein" is not meinen), and neither is a word that is also an article or a
  possessive ("meine", "sein").
- A word joined by a hyphen is one token: "Online-Kurse" holds no "online".
- A verb is not matched in a clause that ends in a separable prefix: "Die Reform geht auf eine Initiative zurück" is
  zurückgehen, not gehen; "Er steht um sieben auf" is aufstehen. A separable verb itself is matched only in its joined
  forms (aufstehen, aufzustehen, aufgestanden, "weil er früh aufsteht").
- A verb is not matched either where a separable prefix later in its clause is followed by a comparison, a
  subordinate clause's word or a preposition ("Er steht früher auf als ich", "Kommst du mit ins Kino?"), or, when
  prefix + verb is a course word, by anything but an article, a pronoun or a capitalised word (_split_after).
- gehen, geben, tun, handeln, stehen and kommen right beside "es" ("Wie geht es dir?", "es gibt") are their impersonal
  sense, not the word's: not matched.
- A verb phrase ("Rad fahren"), a noun phrase or an adverb of two words ("im Nachhinein") has no one-token form: none.
"""

import re

import vocab

# A word's letters: German's, and the accented ones of loanwords ("das Café", "das Püree", "der Fauxpas"), which would
# otherwise cut a token in two ("Caf").
LETTERS = "A-Za-zÄÖÜäöüßÀÁÂÇÈÉÊËÎÏÔÛàáâçèéêëîïôû"
# A token: letters, with hyphen-joined parts kept as one ("Online-Kurse", "E-Mail"), so a part never matches alone.
WORD = re.compile(rf"[{LETTERS}]+(?:-[{LETTERS}]+)*")
# Tokens with the punctuation that ends a clause, for the separable-prefix rule.
CLAUSE_TOKEN = re.compile(rf"[{LETTERS}]+(?:-[{LETTERS}]+)*|[.,;:!?…–—()\"„“]")
BOUNDARY = set(".,;:!?…–—()\"„“")
# A clause also ends before these: "Er steht auf und geht" ends its first clause in "auf".
COORDINATORS = {"und", "oder", "aber", "denn", "sondern", "doch"}
# Separable prefixes as they stand at the end of a clause when the verb is split ("Er kommt morgen zurück").
SEP_PREFIXES = {"ab", "an", "auf", "aus", "bei", "dabei", "dar", "durch", "ein", "empor", "entgegen", "fern", "fest", "fort",
                "frei", "her", "herab", "heran", "herauf", "heraus", "herbei", "herein", "herum", "herunter", "hervor", "hin",
                "hinab", "hinauf", "hinaus", "hinein", "hinterher", "hinzu", "kennen", "los", "mit", "nach", "nieder", "statt",
                "teil", "um", "vor", "voran", "voraus", "vorbei", "vorüber", "weg", "weiter", "wieder", "zu", "zurecht",
                "zurück", "zusammen", "zuvor"}
# Words that are articles, possessives or pronouns as well as a form of some verb or adjective ("meine" is ich meine
# and my): never taken as a form of a verb, adjective or adverb.
FUNCTION_WORDS = {p + e for p in ("mein", "dein", "sein", "ihr", "unser", "euer", "eur", "ein", "kein")
                  for e in ("", "e", "en", "em", "er", "es")} | {"der", "die", "das", "den", "dem", "des", "wir", "sie", "es"}
# What a dictionary form carries beside the word itself: a reflexive, a placeholder, a case note, a preposition the
# verb or adjective takes ("sich kümmern um + Akk.", "zuständig für").
NOT_THE_WORD = {"sich", "jdn", "jdm", "jds", "etw", "etwas", "Akk", "Dat", "Gen", "jemanden", "jemandem", "an", "auf", "aus", "bei",
                "durch", "für", "gegen", "in", "mit", "nach", "ohne", "über", "um", "unter", "von", "vor", "zu", "zwischen", "als",
                "Wo", "Wohin", "Woher"}
# A separable prefix followed by one of these stands where the clause's verb part ends, before a comparison, a
# subordinate clause or a place: "Er steht früher auf als ich", "Ich rufe dich an wenn …", "Kommst du mit ins Kino?".
# Then the verb before it is the separable one, split (_split_after).
AFTER_SPLIT = {"als", "wie", "wenn", "weil", "dass", "ob", "damit", "obwohl", "während", "bevor", "nachdem", "bis", "um", "zu",
               "in", "im", "ins", "an", "am", "ans", "auf", "aus", "bei", "beim", "mit", "nach", "von", "vom", "vor", "zum", "zur",
               "für", "über", "unter", "durch", "gegen", "ohne", "zwischen", "neben", "hinter"}
# What follows a preposition that is no separable prefix: an article, a pronoun, a number word (a noun or a name has
# its capital). After anything else a prefix of a course's separable verb is that verb's (_split_after).
AFTER_PREPOSITION = {"der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "einem", "einer", "eines", "kein", "keine",
                     "keinen", "keinem", "keiner", "mein", "meine", "meinen", "meinem", "meiner", "dein", "deine", "deinen",
                     "deinem", "deiner", "sein", "seine", "seinen", "seinem", "seiner", "ihr", "ihre", "ihren", "ihrem", "ihrer",
                     "unser", "unsere", "unseren", "unserem", "unserer", "euer", "eure", "euren", "eurem", "eurer", "mich", "dich",
                     "sich", "uns", "euch", "mir", "dir", "ihm", "ihn", "ihnen", "es", "diesem", "diesen", "dieser", "dieses",
                     "diese", "jedem", "jeden", "jeder", "allen", "alle", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht",
                     "neun", "zehn", "elf", "zwölf", "hause", "wem", "wen", "was", "wo"}
# Verbs whose sense changes with "es" as their subject ("Wie geht es dir?" is not going on foot, "es gibt" is not giving):
# a form of one right beside "es" (or "geht's") is not matched (find).
IMPERSONAL = {"gehen", "geben", "tun", "handeln", "stehen", "kommen"}
# The separable verbs of the course and word bank (separables), for _split_after; filled when the catalog is read.
SEPARABLE = set()
ADJ_ENDINGS = ("e", "er", "es", "en", "em")
AUXILIARIES = {"hat", "ist", "haben", "sein", "hat/ist", "ist/hat"}

_CACHE = {}


def _entry(w):
    """A word card or a course entry as vocab reads an entry: a card carries every field, None where the entry had none,
    and vocab.kind_of takes any `plural` key for a noun's (deutsch.word_card writes "plural": None for a verb)."""
    return {k: v for k, v in (w or {}).items() if v is not None}


def _plain(de):
    """A dictionary form without its notes: brackets, a closing "+ Akk.", the second of "a / b"."""
    s = re.sub(r"\s*\([^)]*\)", "", str(de or "")).split(" / ")[0].strip()
    m = vocab.CASE_TAIL.match(s)
    return m.group(1).strip() if m else s


def _core(de):
    """The one word a dictionary form is about, or None when it is more than one ("Rad fahren", "im Nachhinein")."""
    toks = [t for t in WORD.findall(_plain(de)) if t not in NOT_THE_WORD]
    return toks[0] if len(toks) == 1 else None


def _verb_forms(w):
    inf = _core(w.get("de"))
    if not inf or not inf.islower() or not inf.endswith("n"):
        return set()
    parts = [WORD.findall(p) for p in str(w.get("forms") or "").split(",")]
    fin3 = [t for t in (parts[0] if parts else []) if t != "sich"]
    pret = [t for t in (parts[1] if len(parts) > 1 else []) if t != "sich"]
    part = [t for t in (parts[2] if len(parts) > 2 else []) if t != "sich" and t not in AUXILIARIES]
    # A separable verb: "steht auf" in its forms, the infinitive starting with that prefix.
    prefix = fin3[-1] if len(fin3) > 1 and inf.startswith(fin3[-1]) else ""
    base = inf[len(prefix):]
    stem = base[:-2] if base.endswith("en") else base[:-1]  # (arbeit-en, wander-n, sammel-n)
    # (sein has no regular present: "seit" would pass for one of its forms; its own come from the listed forms)
    finite = {base} if base.endswith("in") else {stem + "e", stem + "st", stem + "t", stem + "en", stem + "n", base}
    if stem.endswith(("t", "d")) or re.search(r"[^aeiouäöülrh][mn]$", stem):  # (arbeitest, arbeitet, atmet, rechnet)
        finite |= {stem + "est", stem + "et"}
    if fin3:  # the listed third person, with an irregular vowel: fährt, fährst; hält, hältst
        f3 = fin3[0]
        finite |= {f3, f3 + "st"} | ({f3[:-1] + "st"} if f3.endswith("t") else set())
    if pret:
        p = pret[0]
        finite |= {p, p + "st", p + "en", p + "n", p + "t", p + "est", p + "et"}
    finite.discard(stem)  # (the bare stem: "mein" for meinen, "arbeit" for arbeiten; critic: never a form)
    joined = {inf, inf + "d"} | {inf + "d" + e for e in ADJ_ENDINGS}  # (the infinitive, and as a present participle)
    if part:
        joined |= {part[-1]} | {part[-1] + e for e in ADJ_ENDINGS}
    if prefix:  # only the forms that keep the prefix on: aufstehen, aufzustehen, aufgestanden, (weil er) aufsteht
        joined |= {prefix + "zu" + base} | {prefix + x for x in finite}
        out = joined
    else:
        out = joined | finite
    return {x for x in out if x not in FUNCTION_WORDS and len(x) > 1}


def _adj_forms(w):
    base = _core(w.get("de"))
    if not base or not base.islower():
        return set()
    bases = [base]
    if base.endswith("e"):  # leise: leiser, leises
        return {base} | {base + e for e in ("r", "s", "n", "m")} - FUNCTION_WORDS
    if base.endswith(("el", "er")) and len(base) > 4:  # dunkel: dunkle; teuer: teure
        bases.append(base[:-2] + base[-1])
    out = {base} | {b + e for b in bases for e in ADJ_ENDINGS}
    return out - FUNCTION_WORDS


def _noun_forms(w, plural=True):
    p = vocab.safe_parse(w)
    out = set()
    for f in p["sg"]:
        n = f["noun"]
        if " " in n or not n[:1].isupper():
            continue
        out |= {n, n + "s", n + "es", n + "n", n + "en"}
    if plural:
        for f in p["pl"]:
            n = f["noun"]
            if " " in n or not n[:1].isupper():
                continue
            out |= {n} | ({n + "n"} if not n.endswith(("n", "s")) else set())
    return out


def word_forms(w, plural=True):
    """The one-token forms of a word card's word (or a course entry: de, pos, forms, plural), as running German writes
    them. A noun: its singular, with -s, -es, -n, -en, and (plural=True) its plural, with -n in the dative; capitalised.
    A verb: the infinitive, the present from its stem, the listed third person and Präteritum with their endings, the
    participle (also with an adjective's endings); a separable verb only the forms that keep the prefix joined on. An
    adjective: the base and its endings. An adverb: itself. Empty for anything else, or a word of more than one token.
    The module's docstring says what is left out on purpose."""
    key = (w.get("de"), w.get("pos"), w.get("forms"), w.get("plural"), plural)
    if key in _CACHE:
        return _CACHE[key]
    w = _entry(w)
    kind = vocab.kind_of(w)
    if kind == "noun":
        out = _noun_forms(w, plural)
    elif w.get("pos") == "verb":
        out = _verb_forms(w)
    elif w.get("pos") == "adj":
        out = _adj_forms(w)
    elif w.get("pos") == "adv":
        one = _core(w.get("de"))
        out = {one} if one and one.islower() and one not in FUNCTION_WORDS else set()
    else:
        out = set()
    _CACHE[key] = out = frozenset(out)
    return out


def find(text, w, forms=None):
    """Where a form of word w stands in a German sentence: [(token index, the token)], by the rules in the module's
    docstring (case, hyphen, a verb in a clause that ends in a separable prefix). Indexes count words only."""
    forms = word_forms(w) if forms is None else forms
    if not forms:
        return []
    noun = vocab.kind_of(_entry(w)) == "noun"
    verb = w.get("pos") == "verb"
    toks = CLAUSE_TOKEN.findall(str(text or ""))
    out, n = [], -1
    for i, t in enumerate(toks):
        if t in BOUNDARY:
            continue
        n += 1
        first = n == 0
        if noun:
            hit = t in forms
        else:  # lower case, or a sentence's first word with its capital
            hit = t in forms or (first and t[:1].isupper() and t[1:].islower() and t[:1].lower() + t[1:] in forms)
        if hit and verb and _split_after(toks, i, _core(w.get("de"))):
            continue
        if hit and verb and (_core(w.get("de")) or "") in IMPERSONAL and _beside_es(toks, i):
            continue  # ("Wie geht es dir?", "Es gibt …": the impersonal sense, not the word's own)
        if hit and not verb and not noun and t.lower() in SEP_PREFIXES and _clause_last(toks, i):
            continue  # ("Sie riss sich zusammen": at a clause's end, an adverb that is a separable prefix is the verb's)
        if hit:
            out.append((n, t))
    return out


def _split_after(toks, i, inf=None):
    """Whether the verb at token i is a separable verb, split: its clause ends in a separable prefix ("Er steht um
    sieben auf"), or a separable prefix later in the clause is followed by a comparison, a subordinate clause's word or a
    preposition ("Er steht früher auf als ich", "Kommst du mit ins Kino?"), or by anything but an article, a pronoun or
    a capitalised word when prefix + this verb is a course word ("Sie macht das Fenster auf damit …": aufmachen). inf:
    the verb's infinitive."""
    last = None
    clause = []
    for t in toks[i + 1:]:
        if t in BOUNDARY or t.lower() in COORDINATORS:
            break
        clause.append(t)
        last = t
    if bool(last) and last in SEP_PREFIXES:
        return True
    for j, t in enumerate(clause[:-1]):
        if t not in SEP_PREFIXES:
            continue
        nxt = clause[j + 1]
        if nxt.lower() in AFTER_SPLIT:
            return True
        if inf and (t + inf) in SEPARABLE and nxt.lower() not in AFTER_PREPOSITION and not nxt[:1].isupper():
            return True
    return False


def _beside_es(toks, i):
    """Whether token i stands right beside "es" (or "'s" written on: "geht's"), punctuation aside."""
    words = [(k, t) for k, t in enumerate(toks) if t not in BOUNDARY]
    at = next((n for n, (k, _) in enumerate(words) if k == i), None)
    if at is None:
        return False
    near = [words[n][1].lower() for n in (at - 1, at + 1) if 0 <= n < len(words)]
    return "es" in near or (at + 1 < len(words) and words[at + 1][1] == "s")


_SEP_STAMP = []


def ensure_separables(de):
    """SEPARABLE for the course as it is now (once per change of the catalog): before find() is used on a sentence."""
    cat = de.vocab_catalog()
    if _SEP_STAMP != [cat["stamp"]]:
        SEPARABLE.clear()
        separables(e["w"] for e in cat["entries"].values())
        _SEP_STAMP[:] = [cat["stamp"]]


def separables(entries):
    """Fill SEPARABLE from course entries (their `w`): every verb whose listed forms split ("steht auf")."""
    for w in entries:
        if w.get("pos") != "verb":
            continue
        inf = _core(w.get("de"))
        parts = [WORD.findall(p) for p in str(w.get("forms") or "").split(",")]
        fin3 = [t for t in (parts[0] if parts else []) if t != "sich"]
        if inf and len(fin3) > 1 and inf.startswith(fin3[-1]):
            SEPARABLE.add(inf)


def _clause_last(toks, i):
    """Whether token i is the last word of its clause (punctuation, or und/oder/aber/denn/sondern/doch, or the end)."""
    nxt = toks[i + 1] if i + 1 < len(toks) else None
    return nxt is None or nxt in BOUNDARY or nxt.lower() in COORDINATORS


def holds(text, w):
    """Whether a typed answer holds a form of word w anywhere, loosely: case, ae/oe/ue/ss and the clause rule aside.
    For telling whether an answer to a card could have practised the word at all."""
    folded = {_fold(f) for f in word_forms(w)}
    return any(_fold(t) in folded for t in WORD.findall(str(text or "")))


def _fold(s):
    s = s.lower()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    return s


def has_frame(text):
    """A sentence with a slot left open ("Ich bin in … zur Schule gegangen"): a frame, not a sentence."""
    return "…" in str(text or "") or "..." in str(text or "") or "___" in str(text or "")


# -- the sense: an English line that holds one of the word's meanings ----------------------------------------------

# What vocab.safe_parse gives a word that isn't a noun, without asking it (it prints a warning for each one).
_NOT_NOUN = {"kind": "other", "shape": "word", "article": None, "singular": [], "plural": [], "sg": [], "pl": []}
# Words a gloss carries that an English sentence rarely repeats as they are ("to complain about something").
GLOSS_FILLER = {"to", "a", "an", "the", "something", "someone", "somebody", "sth", "sb", "oneself", "one", "s", "be"}


def glosses_of(w):
    """A word's meanings, as vocab.glosses reads them, from the English its card shows (prompt_of), else its whole `en`."""
    w = _entry(w)
    return vocab.glosses(vocab.prompt_of(w, vocab.safe_parse(w) if vocab.kind_of(w) == "noun" else _NOT_NOUN)) or vocab.glosses(w.get("en"))


def _same(g, t):
    """Whether English token t is gloss token g or a regular form of it (works, worked, working, cities, stopped)."""
    if t == g:
        return True
    if t in {g + x for x in ("s", "es", "ed", "d", "ing", "ly", "er", "ers")}:
        return True
    if g.endswith("e") and t in (g[:-1] + "ing", g[:-1] + "ed"):
        return True
    if g.endswith("y") and t in (g[:-1] + "ies", g[:-1] + "ied"):
        return True
    return len(g) >= 3 and t in (g + g[-1] + "ing", g + g[-1] + "ed")


def gloss_in(en, w):
    """Whether English line `en` holds one of word w's meanings: every word of one gloss, each as it is or in a regular
    form ("pay" in "Can I pay by card?", "to work" in "She works late"). The only guard on the sense when a German form
    matches; an irregular form ("went" for "to go") doesn't count, so when unsure the answer is no."""
    have = [t.lower() for t in re.findall(r"[A-Za-z]+", str(en or ""))]
    for g in glosses_of(w):
        need = [t for t in re.findall(r"[a-z]+", g.lower()) if t not in GLOSS_FILLER]
        if need and all(any(_same(n, t) for t in have) for n in need):
            return True
    return False


# == Words asked inside sentences (DESIGN §5, "Words asked in sentences") ==========================================
#
# A word card held three weeks or more (MATURE_DAYS, the app's "known") whose level is behind the learner's (gate_level)
# is asked, in turn, inside a German sentence of a later level with a gap where the word stands, in the form that
# sentence needs: the same card, the same memory, the same grades. Sentences come from the course itself first
# (authored: examples, texts, speak lines, dialogue models), then from Claude (generated, by the daily tidy-up:
# upkeep.py), each checked by valid(). With none ready, the card is asked as it always was.

import hashlib
import json

SENTENCES = 3       # a word's sentences in its rotation: with the word asked alone, one round is four answers
MIN_WORDS, MAX_WORDS = 4, 16  # a sentence long enough to give the form a reason, short enough to read at a glance
EVOLVE_POS = ("noun", "verb", "adj", "adv")  # (phrases, prepositions, pronouns, numbers: not asked in sentences)
# Generated sentences (the daily tidy-up's step "sentences"): words with fewer than GEN_FEW sentences, GEN_WORDS a call,
# GEN_CALLS calls a day, GEN_EACH asked per word; a word is tried GEN_TRIES times per level at most, so one Claude can't
# write for doesn't cost a call every day.
GEN_FEW, GEN_WORDS, GEN_CALLS, GEN_EACH, GEN_TRIES = 2, 15, 2, 3, 2
# A word's generated sentences kept at most (the newest): two levels' worth of GEN_EACH, so the cache stays bounded.
GEN_KEEP = 6
# A generated sentence may hold this many words that are neither a course word up to its level nor a function word:
# room for a word the learner can guess, not for a sentence they can't read.
GEN_UNKNOWN = 2
# ...and one in a sentence of fewer than GEN_SHORT words: two unknown in five is a sentence half unread.
GEN_SHORT = 8
# An English line has at least this many words, and at least half as many as the German: a gloss alone ("work") or a
# fragment is no translation of a sentence, and the English is the only guard on the sense.
EN_MIN_WORDS = 3
# The model that writes them: the card editor's (deutsch.py curate), not the Background model setting, which can be
# Haiku. The German is put in front of a learner who can't yet judge it (critic, problem 7).
GEN_MODEL = "sonnet"
CACHE_V = 1
# Names a generated sentence may use (the prompt gives them): not counted as unknown words.
NAMES = {"Anna", "Ben", "Tom", "Lisa", "Paul", "Maria", "Jonas", "Lena", "Max", "Sara", "Herr", "Frau", "Müller", "Schmidt",
         "Berlin", "München", "Hamburg", "Köln", "Wien", "Zürich", "Deutschland", "Österreich", "Schweiz"}
# Words a German sentence is made of beside its content words: articles, pronouns, prepositions and their contractions,
# conjunctions, the auxiliaries and modals, negation, numbers. Counted as known in a generated sentence.
FUNCTION = set("""der die das den dem des ein eine einen einem einer eines kein keine keinen keinem keiner keines
ich du er sie es wir ihr mich dich sich uns euch mir dir ihm ihn ihnen man jemand niemand etwas nichts alles alle
mein meine meinen meinem meiner meines dein deine deinen deinem deiner sein seine seinen seinem seiner ihre ihren ihrem
ihrer unser unsere unseren unserem euer eure dieser diese dieses diesen diesem jeder jede jedes jeden jedem welcher welche
welches welchen was wer wen wem wessen wie wo wohin woher wann warum weshalb ob dass weil wenn als denn und oder aber
sondern doch sowie damit obwohl während bevor nachdem bis seit ob da so auch nur noch schon sehr nicht nie ja nein mal
gern gerne hier dort da dann jetzt heute morgen gestern immer oft viel viele mehr wenig zu zum zur im ins am an ans auf
aus bei beim mit nach von vom vor für über unter um durch gegen ohne zwischen neben hinter in bin bist ist sind seid war
warst waren wart gewesen habe hast hat haben habt hatte hattest hatten hattet gehabt werde wirst wird werden werdet wurde
wurdest wurden geworden kann kannst können könnt konnte konnten könnte könnten muss musst müssen müsst musste mussten
müsste will willst wollen wollt wollte wollten darf darfst dürfen durfte soll sollst sollen sollte sollten mag magst
mögen möchte möchtest möchten würde würdest würden eins zwei drei vier fünf sechs sieben acht neun zehn elf zwölf zwanzig
hundert""".split())

_AUTHORED = {}  # (content folder, stamp) -> the course's sentences and their index: built once per change of content
_VALID = {}     # (stamp, the word) -> the authored sentences valid for it, before the learner's level and unit are applied
_KNOWN = {}     # (stamp, level) -> every form of every course word up to that level, lower case


def key(de):
    """A sentence's key: the same German, written the same, is the same sentence wherever it comes from."""
    return hashlib.sha1(" ".join(str(de or "").split()).lower().encode("utf-8")).hexdigest()[:10]


def _clean_text(s):
    return " ".join(str(s or "").replace("**", "").split())


def content_stamp(root):
    """When the course's sentences last changed: the unit, dialogue and word bank files."""
    files = [p for d in ("units", "dialogues", "wordbank") for p in (root / d).glob("*.json")] if root else []
    return (len(files), max([p.stat().st_mtime for p in files] or [0]))


def authored(de):
    """The course's own sentences that have an English line, for asking a word inside one: each unit's word examples, its
    text, its speak lines and its guided dialogue's model answers (with their guide), and the word bank's examples. Not
    the exercises nor the exam sets: those must stay unseen. -> {"items": [{k, de, en, lv, unit, pack, owner}], "index":
    {lower-case token: [item numbers]}, "stamp"}; built once per change of content, shared by every profile."""
    ensure_separables(de)
    stamp = content_stamp(de.root)
    hit = _AUTHORED.get(str(de.root))
    if hit and hit["stamp"] == stamp:
        return hit
    items, seen = [], set()

    def add(text, en, lv, unit=None, pack=None, owner=None):
        text, en = _clean_text(text), _clean_text(en)
        if not text or not en or has_frame(text):
            return
        k = key(text)
        if k in seen:  # (the same sentence twice in the course: its first place, the earliest)
            return
        seen.add(k)
        items.append({"k": k, "de": text, "en": en, "lv": lv, "unit": unit, "pack": pack, "owner": owner})

    import deutsch  # (deutsch imports this module: norm_key, read lazily)
    for uid in de.order:
        u = de.unit(uid)
        if not u:
            continue
        lv = de.meta[uid]["level"]
        for w in u.get("words") or []:
            add(w.get("ex"), w.get("ex_en"), lv, unit=uid, owner=deutsch.norm_key(w["de"]))
        for ln in (u.get("text") or {}).get("lines") or []:
            add(ln.get("de"), ln.get("en"), lv, unit=uid)
        for ln in (u.get("speak") or {}).get("lines") or []:
            add(ln.get("de"), ln.get("en"), lv, unit=uid)
        d = deutsch._read_json(de.root / "dialogues" / f"{uid}.json", {})
        for b in d.get("beats") or []:
            add(b.get("model"), b.get("guide"), lv, unit=uid)
    for lv, packs in de.wordbank().items():
        for p in packs:
            for w in p.get("words") or []:
                add(w.get("ex"), w.get("ex_en"), lv, pack=p.get("id"), owner=deutsch.norm_key(w["de"]))
    index = {}
    for i, s in enumerate(items):
        for t in {t.lower() for t in WORD.findall(s["de"])}:
            index.setdefault(t, []).append(i)
    _AUTHORED[str(de.root)] = hit = {"stamp": stamp, "items": items, "index": index}
    _VALID.clear()
    return hit


def plural_forms(w):
    """A noun's plural as running German writes it (the plural, with -n in the dative): what a sentence's gap must not ask,
    since Review never asks the plural."""
    w = _entry(w)
    if vocab.kind_of(w) != "noun":
        return set()
    out = set()
    for f in vocab.safe_parse(w)["pl"]:
        n = f["noun"]
        if " " not in n and n[:1].isupper():
            out |= {n} | ({n + "n"} if not n.endswith(("n", "s")) else set())
    return out


def gap_forms(w):
    """The forms a sentence's gap may ask of word w: any of its forms (word_forms), but for a noun only a singular one,
    and not one that is also its plural unless it is the singular itself (der Lehrer, die Lehrer): Review asks a noun
    with its article, never its plural."""
    forms = word_forms(w)
    w = _entry(w)
    if w.get("pos") == "verb":  # (not a participle used as an adjective, with its ending: "die steigenden Preise")
        inf = _core(w.get("de")) or ""
        parts = str(w.get("forms") or "").split(",")
        part = [t for t in WORD.findall(parts[2]) if t not in AUXILIARIES and t != "sich"] if len(parts) > 2 else []
        adj = {inf + "d"} | {inf + "d" + e for e in ADJ_ENDINGS} | ({part[-1] + e for e in ADJ_ENDINGS} if part else set())
        return frozenset(forms - adj)
    if vocab.kind_of(w) != "noun":
        return forms
    sing, pl = word_forms(w, plural=False), plural_forms(w)
    bare = {f["noun"] for f in vocab.safe_parse(w)["sg"]}
    return frozenset(t for t in sing if t in bare or t not in pl)


EIN_WORDS = {"ein", "kein", "mein", "dein", "sein", "ihr", "unser", "euer"}


def _comparative(tok, w):
    """Whether token tok is adjective w's comparative as written without an ending ("früher", "leiser", "dunkler")."""
    base = _core(w.get("de")) or ""
    if not base:
        return False
    t = tok.lower()
    if base.endswith("e"):
        return t == base + "r"
    return t in {base + "er"} | ({base[:-2] + base[-1] + "er"} if base.endswith(("el", "er")) and len(base) > 4 else set())


def _comparative_en(en, w):
    """Whether English line en asks for a comparative: "more", "less", "than", or one of w's meanings with -er
    ("earlier", "bigger", "nicer")."""
    have = {t.lower() for t in re.findall(r"[A-Za-z]+", str(en or ""))}
    if have & {"more", "less", "than"}:
        return True
    for g in glosses_of(w):
        for x in re.findall(r"[a-z]+", g.lower()):
            if x in GLOSS_FILLER or len(x) < 2:
                continue
            forms = {x + "er", x + "r", x + x[-1] + "er"} | ({x[:-1] + "ier"} if x.endswith("y") else set())
            if have & forms:
                return True
    return False


def _own_example(w, text):
    return " ".join(str(w.get("ex") or "").split()).lower() == " ".join(text.split()).lower()


def valid(text, en, w, known=None):
    """Word w asked inside German sentence `text` (its English `en`): -> {"de": the sentence with "___" where the word
    stands, "a": the word as it stands there}, or None. For every sentence, authored or generated:
    - no slot left open ("…"), MIN_WORDS to MAX_WORDS words;
    - the word stands there exactly once, as one token found by find() (its case rules, no hyphen, no split separable
      verb), and no other form of it stands anywhere in the sentence (case aside), so the gap has one answer;
    - for a noun, the gap asks a singular (gap_forms);
    - the English holds one of the word's meanings (gloss_in): the only guard on the sense, so it is required;
    - not the word's own example, which its card shows after every answer.
    known (a generated sentence): the lower-case forms of the course's words up to the sentence's level; every token
    must be one of them or a function word, but GEN_UNKNOWN, names (NAMES) aside."""
    text = _clean_text(text)
    if not text or has_frame(text) or not en:
        return None
    words = list(WORD.finditer(text))
    if not MIN_WORDS <= len(words) <= MAX_WORDS:
        return None
    forms = word_forms(w)
    hits = find(text, w, forms)
    if len(hits) != 1:
        return None
    n, tok = hits[0]
    if tok not in gap_forms(w) and not (n == 0 and tok[:1].lower() + tok[1:] in gap_forms(w)):
        return None
    folded = {_fold(f) for f in forms}
    if sum(1 for m in words if _fold(m.group(0)) in folded) != 1:
        return None
    if not gloss_in(en, w) or _own_example(w, text):
        return None
    en_words = re.findall(r"[A-Za-z]+(?:'[a-z]+)?", str(en))
    if len(en_words) < max(EN_MIN_WORDS, len(words) // 2):
        return None
    # An adjective's gap in its comparative ("Ich mache heute ___ Feierabend": früher) only when the English asks for
    # one, or after ein, kein, mein… where -er is the plain ending ("ein früher Zug"): else "früh" fits the sentence and
    # its English as well, and is marked down for it.
    prev = words[n - 1].group(0).lower() if n else ""
    if w.get("pos") == "adj" and _comparative(tok, w) and prev not in EIN_WORDS and not _comparative_en(en, w):
        return None
    if known is not None:
        unknown = [m.group(0) for i, m in enumerate(words) if i != n and m.group(0).lower() not in known
                   and m.group(0).lower() not in FUNCTION and m.group(0) not in NAMES]
        if len(unknown) > (GEN_UNKNOWN if len(words) >= GEN_SHORT else 1):
            return None
    m = words[n]
    return {"de": text[:m.start()] + "___" + text[m.end():], "a": tok}


def known_forms(de, level):
    """Every form of every course word of `level` and before, lower case: what a generated sentence may be made of."""
    import deutsch
    cat = de.vocab_catalog()
    k = (cat["stamp"], level)
    if k in _KNOWN:
        return _KNOWN[k]
    top = deutsch.LEVELS.index(level)
    out = set()
    for e in cat["entries"].values():
        if deutsch.LEVELS.index(e["level"]) > top:
            continue
        w = e["w"]
        f = word_forms(w) if w.get("pos") in EVOLVE_POS else frozenset()
        out |= {x.lower() for x in f} or {t.lower() for t in WORD.findall(_plain(w.get("de")))}
    _KNOWN[k] = out = frozenset(out)
    return out


# -- which cards, which sentences --------------------------------------------------------------------------------

def evolved(card, ctx):
    """Whether word card `card` is asked inside a sentence now (ctx: sentence_ctx): the setting is on; a noun, verb,
    adjective or adverb; in review and not out of Review; held three weeks (MATURE_DAYS) and not a seeded word never
    answered since (the app's "known"); its level behind the learner's (gate_level). Not a word just back in Review
    (`returned`: its own next answer decides), nor one whose next answer could make it known for good (retire_on: that
    answer is always the word alone, with its article). A lapse puts a card back in learning, so after a miss the word
    is asked alone again."""
    import deutsch
    if not ctx or card.get("kind") != "word" or card.get("pos") not in EVOLVE_POS:
        return False
    if card.get("state") != "review" or card.get("suspended") or card.get("returned") or card.get("retire_on"):
        return False
    if (card.get("s") or 0) < deutsch.MATURE_DAYS or deutsch._seed_only(card):
        return False
    lv = card.get("level")
    return lv in deutsch.LEVELS and deutsch.LEVELS.index(lv) < deutsch.LEVELS.index(ctx["gate"])


def _authored_valid(de, w):
    """The course's sentences valid for word w (valid()), whatever the learner's level: kept per word until the content
    changes."""
    A = authored(de)
    k = (A["stamp"], w.get("de"), w.get("pos"), w.get("forms"), w.get("plural"), w.get("en"), w.get("ex"))
    if k in _VALID:
        return _VALID[k]
    cand = set()
    for f in word_forms(w):
        cand.update(A["index"].get(f.lower(), ()))
    out = []
    for i in sorted(cand):
        s = A["items"][i]
        if s["owner"] and s["owner"] == str(w.get("id") or "")[2:]:
            continue
        v = valid(s["de"], s["en"], w)
        if v:
            out.append({**v, "k": s["k"], "en": s["en"], "lv": s["lv"], "unit": s["unit"], "pack": s["pack"], "owner": s["owner"]})
    if len(_VALID) > 20000:
        _VALID.clear()
    _VALID[k] = out
    return out


def pool(de, card, ctx):
    """Word card `card`'s sentences, for a learner as ctx (sentence_ctx) describes them, at most SENTENCES: first the
    course's own, of a level after the word's up to the learner's, highest first; then Claude's (generated), of a level
    after the word's up to the learner's. A course sentence counts only where the learner has been: a unit's up to the
    furthest unit they reached in course order (its later units' texts aren't shown before they get there, and their
    grammar isn't asked), a word bank example only of a word they have learnt (its card is past new). Less the ones they
    turned off ("Not a good sentence"). -> [{k, de, a, en, lv, gen}]."""
    import deutsch
    L = deutsch.LEVELS
    lo, hi = L.index(card["level"]), L.index(ctx["gate"])
    off = set(ctx["off"].get(card["id"]) or [])
    pos = ctx["unit_pos"]
    out, seen = [], set()
    authored_ok = [s for s in _authored_valid(de, card)
                   if lo < L.index(s["lv"]) <= hi
                   and (pos.get(s["unit"], 1 << 30) <= ctx["reach"] if s["unit"] else vocab.has_card(ctx["cards"].get("w:" + (s["owner"] or ""))))]
    gen = [s for s in ((ctx["gen"].get(card["id"]) or {}).get("items") or []) if s.get("lv") in L and lo < L.index(s["lv"]) <= hi]
    for group, is_gen in ((authored_ok, False), (gen, True)):
        for s in sorted(group, key=lambda s: (-L.index(s["lv"]), s["k"])):
            if s["k"] in off or s["k"] in seen:
                continue
            seen.add(s["k"])
            out.append({"k": s["k"], "de": s["de"], "a": s["a"], "en": s["en"], "lv": s["lv"], **({"gen": True} if is_gen else {})})
    return out[:SENTENCES]


def _split_forms(w):
    """A separable verb's forms with its prefix apart, as a note writes them ("du fängst an"): (the prefix, those forms
    without it, folded), else ("", empty)."""
    w = _entry(w)
    if w.get("pos") != "verb":
        return "", frozenset()
    inf = _core(w.get("de"))
    parts = [WORD.findall(p) for p in str(w.get("forms") or "").split(",")]
    fin3 = [t for t in (parts[0] if parts else []) if t != "sich"]
    if not inf or len(fin3) < 2 or not inf.startswith(fin3[-1]):
        return "", frozenset()
    pre = fin3[-1]
    return _fold(pre), frozenset(_fold(f[len(pre):]) for f in word_forms(w) if f.startswith(pre) and len(f) > len(pre) + 1)


def _en_parts(s):
    """An English line cut where it goes on to something else: at ";" and a spaced dash, outside brackets. -> [part,
    separator, part, …]."""
    out, cur, depth, i = [], "", 0, 0
    while i < len(s):
        ch = s[i]
        depth = depth + 1 if ch == "(" else max(0, depth - 1) if ch == ")" else depth
        m = re.match(r";|\s[–—-]\s", s[i:]) if not depth else None
        if m:
            out += [cur, m.group(0)]
            cur, i = "", i + len(m.group(0))
            continue
        cur, i = cur + ch, i + 1
    return out + [cur]


def prompt_en(w, answer=None):
    """The English a word asked inside a sentence shows above it: its `en`, less a later part (after ";" or a dash) or
    a note in brackets that holds a form of the word itself, or the sentence's own answer: "to do; Das tut mir leid. =
    I'm sorry." (tut is the gap's very answer), "to work (du arbeitest, er arbeitet)", a separable verb's split form
    "(du fängst an)"; or that gives the German away (vocab's prompt_of rule). Every other note stays ("to live
    (reside)", "to go (on foot)", "to know (a fact)"): it is what tells the word apart from another course word with the
    same English. The first part, the meaning itself, always stays."""
    w = _entry(w)
    en = str(w.get("en") or "")
    own = {_fold(f) for f in word_forms(w)} | ({_fold(answer)} if answer else set())
    pre, split = _split_forms(w)

    def names(text):
        toks = [_fold(t) for t in WORD.findall(text)]
        return any(t in own for t in toks) or bool(pre and pre in toks and any(t in split for t in toks))
    shown = vocab.prompt_of(w, vocab.safe_parse(w) if vocab.kind_of(w) == "noun" else _NOT_NOUN)
    parts = _en_parts(shown)
    kept = parts[0] + "".join(parts[i] + parts[i + 1] for i in range(1, len(parts) - 1, 2) if not names(parts[i + 1]))
    out = re.sub(r"\s*\(([^)]*)\)", lambda m: "" if names(m.group(1)) else m.group(0), kept)
    return " ".join(out.split()).strip(" ;,–—-") or en


_OTHERS = {}  # (catalog stamp, the word's German and English) -> others_for's answer


def others_for(de, card):
    """The other course words that share an English meaning with word card `card` (vocab.glosses, the catalog's
    by_gloss: as the Vocabulary page's answer route finds them), each with its forms, lower case, less any form of the
    card's own word: [{"h": its head, "f": [forms]}]. The page asks again, saying which word is wanted, rather than
    grading, when what was typed in a sentence's gap is one of them: "lebe" for wohnen, "fahren" for gehen, "kenne"
    for wissen are right German for the English shown."""
    cat = de.vocab_catalog()
    k = (cat["stamp"], card.get("de"), card.get("en"), card.get("pos"), card.get("forms"))
    if k in _OTHERS:
        return _OTHERS[k]
    own_key = str(card.get("id") or "")[2:]
    own = {_fold(f) for f in word_forms(card)}
    out = []
    for other in sorted({x for g in vocab.glosses(card.get("en")) for x in cat["by_gloss"].get(g, [])} - {own_key}):
        e = cat["entries"].get(other)
        if not e:
            continue
        # (an entry of more than one word, "nach wie vor", "eine Prüfung ablegen", "viel – mehr – am meisten": none of its
        # words alone is that entry, so none is sent; a verb or adjective with what it takes, "denken an + Akk.", is its
        # own word's, and a noun its article's)
        toks = WORD.findall(_plain(e["w"].get("de")))
        if len(toks) > 1 and e["w"].get("pos") not in ("verb", "adj") and vocab.kind_of(_entry(e["w"])) != "noun":
            continue
        forms = {f.lower() for f in word_forms(e["w"])} or ({toks[0].lower()} if len(toks) == 1 else set())
        forms = sorted(f for f in forms if _fold(f) not in own)
        if forms:  # (every one: the longest list in the course is 12 words, and a word left out would be graded wrong)
            out.append({"h": e["head"], "f": forms[:60]})
    if len(_OTHERS) > 5000:
        _OTHERS.clear()
    _OTHERS[k] = out
    return out


def ask_for(de, card, ctx):
    """How GET review asks word card `card` this time: {k, de, a, en, lv, forms, we, others[, gen]} for a sentence, or
    None for the word alone. we: the word's English as the sentence card shows it (prompt_en); others: the course words
    that mean the same (others_for). The rotation: answer number `reps` takes slot reps % (n + 1) of its n sentences,
    the last slot the word alone, so a noun's article is still asked once a round and no sentence is seen twice
    running."""
    if not evolved(card, ctx):
        return None
    p = pool(de, card, ctx)
    if not p:
        return None
    slot = int(card.get("reps") or 0) % (len(p) + 1)
    if slot == len(p):
        return None
    return {**p[slot], "forms": sorted(word_forms(card)), "we": prompt_en(card, p[slot]["a"]), "others": others_for(de, card)}


# -- the cache of generated sentences and the ones turned off: <progress>/generated/sentences.json ---------------------

def cache_path(prog):
    return prog / "generated" / "sentences.json"


def load_cache(prog):
    """{v, words: {card id: {items: [{k, de, a, en, lv, ts}], tries: {level: n}}}, off: {card id: [keys]}}."""
    try:
        d = json.loads(cache_path(prog).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    d["v"] = CACHE_V
    d["words"] = d.get("words") if isinstance(d.get("words"), dict) else {}
    d["off"] = d.get("off") if isinstance(d.get("off"), dict) else {}
    return d


def save_cache(de, d):
    (de.prog / "generated").mkdir(parents=True, exist_ok=True)
    de._write(cache_path(de.prog), d)


def turn_off(de, card_id, k, off=True):
    """"Not a good sentence": that sentence is never used for that word again (authored or generated); off=False ("Use it
    again") takes that back. Under de.lock."""
    d = load_cache(de.prog)
    keys = d["off"].setdefault(card_id, [])
    if off and k not in keys:
        keys.append(k)
    elif not off and k in keys:
        keys.remove(k)
    if not keys:
        d["off"].pop(card_id, None)
    save_cache(de, d)


# -- writing sentences with Claude (the daily tidy-up's step "sentences") ----------------------------------------------

GEN_SYSTEM = (
    "You write short German example sentences for a learner's review cards. For each word you get, write {each} different "
    "natural sentences at the CEFR level given, each with its English translation. Rules: the word appears exactly once, "
    "as one single word (a separable verb only in a joined form: in a subordinate clause, with a modal verb or zu, or as "
    "a participle; never split), in whatever form the sentence needs; a noun in the singular; 5 to 14 words; everyday "
    "words a learner at that level knows; for names use only: {names}. The English translation must use the word's "
    "English meaning as given, word for word, so the sense is unmistakable. No '…', no gaps, no quotes.").format(
        each=GEN_EACH, names=", ".join(sorted(NAMES - {"Herr", "Frau"})))
GEN_SCHEMA = {"type": "object", "required": ["words"], "properties": {
    "words": {"type": "array", "items": {"type": "object", "required": ["id", "sentences"], "properties": {
        "id": {"type": "string"},
        "sentences": {"type": "array", "items": {"type": "object", "required": ["de", "en"], "properties": {
            "de": {"type": "string"}, "en": {"type": "string"}}}}}}}}}


def wanting(de, cards, ctx, skip=()):
    """The words Claude is asked to write sentences for: asked inside sentences (evolved, at the learner's level now),
    with a form a gap can ask (gap_forms: not a two-word verb or a plural-only noun), with fewer than GEN_FEW in their pool that are the course's own or written by Claude at the learner's level now,
    tried fewer than GEN_TRIES times at that level, not in `skip` (the ids an earlier call today sent); soonest due
    first, GEN_WORDS."""
    if not ctx:
        return []
    out = []
    for c in sorted(cards.values(), key=lambda c: c.get("due") or 0):
        if c.get("id") in skip:
            continue
        # (no form a gap could ask: "Rad fahren", "die Eltern (Pl.)"; no sentence can ever pass valid() for it)
        if not evolved(c, ctx) or not gap_forms(c):
            continue
        rec = ctx["gen"].get(c["id"]) or {}
        if int((rec.get("tries") or {}).get(ctx["gate"]) or 0) >= GEN_TRIES:
            continue
        # (Claude's sentences count only when written at the learner's level now: a word whose sentences were written
        # for an earlier level gets new ones as the learner moves on; pool asks the newest level first)
        if sum(1 for s in pool(de, c, ctx) if not s.get("gen") or s.get("lv") == ctx["gate"]) >= GEN_FEW:
            continue
        out.append(c)
        if len(out) >= GEN_WORDS:
            break
    return out


def gen_prompt(words, level):
    lines = [f"Level to write at: {level}", "Words:"]
    for c in words:
        lines.append(json.dumps({"id": c["id"], "word": c.get("de"), "english": "; ".join(sorted(glosses_of(c))) or c.get("en"),
                                 "part_of_speech": c.get("pos")},
                                ensure_ascii=False))
    return "\n".join(lines)


def keep_generated(de, words, out, level, now):
    """Claude's sentences for `words` (asked at `level`), each kept only when valid() for its word, with the course's words up
    to that level (known_forms), and not a sentence that word already has. Each word sent counts one try at that level.
    Items of other levels are kept: they're chosen by level (pool), so a learner moving back a level loses little; at
    most GEN_KEEP a word, the newest.
    Under de.lock. -> how many were kept."""
    known = known_forms(de, level)
    ensure_separables(de)
    by = {}
    for x in (out or {}).get("words") or []:
        if isinstance(x, dict) and isinstance(x.get("id"), str):
            by.setdefault(x["id"], []).extend(s for s in x.get("sentences") or [] if isinstance(s, dict))
    d = load_cache(de.prog)
    n = 0
    for c in words:
        rec = d["words"].setdefault(c["id"], {"items": [], "tries": {}})
        rec.setdefault("items", [])
        rec.setdefault("tries", {})
        rec["tries"][level] = int(rec["tries"].get(level) or 0) + 1
        have = {s["k"] for s in rec["items"]}
        for s in by.get(c["id"], [])[:GEN_EACH]:
            text, en = _clean_text(s.get("de"))[:200], _clean_text(s.get("en"))[:200]
            v = valid(text, en, c, known=known)
            k = key(text)
            if not v or k in have:
                continue
            have.add(k)
            rec["items"].append({"k": k, "de": v["de"], "a": v["a"], "en": en, "lv": level, "ts": now})
            n += 1
        # (the newest GEN_KEEP: a word asked through several levels keeps the ones of the levels it reached last, and
        # the file stays small)
        rec["items"] = sorted(rec["items"], key=lambda s: s.get("ts") or 0)[-GEN_KEEP:]
    save_cache(de, d)
    return n
