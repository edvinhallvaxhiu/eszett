"""The Vocabulary page's pure logic: what a word entry's article, singular and plural are, how a typed answer is graded
part by part, how strong a word is, and which words an exercise takes. No files and no state here: deutsch.py reads
vocab.json and the cards and submits them, so tools/check_vocab.py can test all of it directly.

This practice is separate from Review: nothing here (or in deutsch.py's vocab routes) writes a card, state.json or the
Learner Mind. A card is only read, as evidence of how a word is going.
"""

import random
import re
import unicodedata

# -- the numbers behind "weak" and "strong" -------------------------------------------------------------------------
HALF_LIFE_DAYS = 21  # an attempt counts half as much three weeks later: about one Review interval for a word in use
SLOW_SECONDS = 15  # right, but only after this long: known, not yet automatic...
SLOW_WEIGHT = 0.75  # ...so it counts 3/4
WEAK_BELOW = 0.6  # one fresh mistake lands well below this (1/3); it takes two right answers after it to climb back
# Three clean, quick answers in a row reach (3 + 1) / (3 + 2) = 0.8, but an answer counts less as soon as it is made
# (HALF_LIFE_DAYS), so a line at exactly 0.8 would drop them to shaky within minutes. Just below, they stay strong for
# about two days without practice.
STRONG_FROM = 0.79
STRONG_MIN_ATTEMPTS = 3
MAX_ATTEMPTS = 20  # kept per word: at 21 days' half-life older ones hardly count
# How much the weakest part outweighs the word's average: its evidence e gives it e / (e + EVIDENCE_PIVOT) of the say,
# so one old slip on the plural doesn't sink a word the way a repeated, recent one does.
EVIDENCE_PIVOT = 1
# Review's cards are weak evidence, read-only, on the word part only: forgetting there (a lapse) counts for less than a
# mistake here, because Review asks for recognition of a whole entry, and not at all once the card holds CARD_HELD_DAYS
# again (Review's "known": relearnt since; else each right answer there, which dates the card, would bring its old lapses
# back at full weight, and a word answered Good every few weeks would stay weak). A card that never lapsed must not look weak (it
# stays at the bottom of "shaky"), and its right answers stop counting at a cap: Review's schedule says little about
# the article and plural this page asks for, so only practice here can make a word strong.
CARD_LAPSE_WEIGHT = 0.75
CARD_RIGHT_BASE = 0.5  # (0.5 + 1) / (0.5 + 2) = 0.6, the edge of shaky
CARD_RIGHT_PER_REP = 0.25
CARD_RIGHT_CAP = 2
CARD_HELD_DAYS = 21  # (deutsch.MATURE_DAYS)
# Only a mistake can make a word weak. Right answers fade towards the prior of 1/2 like anything else, which would call a
# word never once got wrong "weak" three weeks after one right answer and fill the weak list with what they know: with
# no mistake on record (here or a lapse in Review) a word stops at the bottom of "shaky" and waits for its next turn.
# Mixed exercises: mostly what needs work, some new words, a few strong ones to keep them honest.
MIX = (("work", 0.6), ("new", 0.3), ("strong", 0.1))
# Not every mistake says the same about a word. An attempt keeps, for each part asked, the credit it earned: 1 right,
# 0 not known, and in between for a miss that shows the word is partly there. The credit counts as that much of a
# right answer and the rest as a mistake.
#   Spelling: the word was recalled and written a letter or two off. How much that matters follows the CEFR's
#   orthographic control scale by the learner's own level: at A1/A2 spelling is expected to be approximate ("reasonable
#   phonetic accuracy"), from B1 "accurate enough to be followed", at C1 "accurate apart from occasional slips". So the
#   same slip costs a beginner a quarter of a mistake and an advanced learner most of one. A word always misspelled
#   settles at its credit: shaky at A1 to B1, weak above, never strong.
SPELLING_CREDIT = {"A1": 0.75, "A2": 0.7, "B1": 0.6, "B2": 0.5, "C1": 0.4, "C2": 0.3}
#   No article typed with a right word: the gender wasn't shown, but no wrong one was produced either (an omission says
#   less than a wrong answer). A wrong article is a mistake in full.
NO_ARTICLE_CREDIT = 0.25
#   A right plural under a wrong or missing article: the form, which is the hard part, is known; "die" is one rule.
PLURAL_ARTICLE_CREDIT = 0.75
# And not every part says the same about knowing the word (Nation's form, meaning and use: recalling the form for the
# meaning comes first, its grammar after). A miss on a part counts this much: not knowing the word in full, its gender
# a little less, its plural less again. So of two words with one fresh mistake, the one not known is the weaker.
PART_RELEVANCE = {"word": 1.0, "article": 0.8, "plural": 0.7}  # (above 2/3: a part right only on the repeat stays weak)
RECENT_RIGHT = 86400  # Weak skips a word answered right within a day (unless there aren't enough): it just got its turn
DAY = 86400
PARTS = ("word", "article", "plural")

ARTICLE = re.compile(r"^(der|die|das)\s+(\S.*)$", re.I)
NO_PLURAL = ("–", "-", "—", "nur Sg.", "", None)
CASE_TAIL = re.compile(r"^(.*\S)\s+\+\s*(Akk|Dat|Gen)\.?(\s*/\s*(Akk|Dat|Gen)\.?)?$")
CASE_NAME = re.compile(r"(Akk|Dat|Gen)\.?")
PLACEHOLDER = re.compile(r"(?:^(?:mit|für)\s+)?(?<!\w)(jdn|jdm|jds|etw)\.(?=\s|$)")
GERMAN_ARTICLE = re.compile(r"\b(der|die|das|den|dem|des)\b")
QUOTES = re.compile(r"[„“”\"‚‘’'«»]")


# -- reading an entry -----------------------------------------------------------------------------------------------

def kind_of(w):
    """noun (it has an article and a plural field), verb or other. A noun phrase ("die rhetorische Frage") with a
    plural field is asked as a noun whatever its `pos`."""
    if w.get("pos") == "noun" or "plural" in w:
        return "noun"
    return "verb" if w.get("pos") == "verb" else "other"


def _noun_variant(part):
    """"die Angst vor + Dat." → one form: (article, noun, nouns accepted), the preposition optional when typed.
    None when the part doesn't start with an article."""
    m = ARTICLE.match(part.strip())
    if not m:
        return None
    art, rest = m.group(1).lower(), m.group(2).strip()
    nouns = [rest]
    tail = CASE_TAIL.match(rest)
    if tail:  # "Angst vor + Dat.": "die Angst", "die Angst vor" and the whole of it are all right
        with_prep = tail.group(1).strip()
        bits = with_prep.split(" ")
        rest = " ".join(bits[:-1]) if len(bits) > 1 else with_prep
        nouns = [rest, with_prep, nouns[0]]
    return {"article": art, "noun": rest, "accept": list(dict.fromkeys(nouns))}


def parse_plural(plural):
    """The accepted plurals ([{article, noun, accept}]) of a `plural` field: "die Balkons / die Balkone", "die Labore
    (auch: die Labors)". Empty when there's no plural in use. Raises ValueError for what doesn't read as one."""
    if plural in NO_PLURAL:
        return []
    text = str(plural).strip()
    also = re.findall(r"\(auch:\s*([^)]*)\)", text)
    text = re.sub(r"\s*\([^)]*\)", "", text).strip()
    out = []
    for part in [p for chunk in [text, *also] for p in re.split(r"\s*/\s*", chunk) if p.strip()]:
        v = _noun_variant(part)
        if not v or v["article"] != "die":
            raise ValueError(f"plural {plural!r}")
        out.append(v)
    if not out:
        raise ValueError(f"plural {plural!r}")
    return out


def parse_entry(w):
    """A word entry as the page shows and asks it:
      kind       noun | verb | other
      shape      both (singular and plural boxes) | sg (no plural) | pl (plural-only) | word (one box, not a noun)
      article    der | die | das (nouns), the first form's when an entry has two ("der Lehrer / die Lehrerin")
      singular   ["der Tisch", …] and plural ["die Tische", …]: the forms to show
      sg, pl     the same as [{article, noun, accept}], for grading
    Raises ValueError for a noun that doesn't parse (tools/check_vocab.py reports them)."""
    de, kind = w["de"], kind_of(w)
    out = {"kind": kind, "shape": "word", "article": None, "singular": [], "plural": [], "sg": [], "pl": []}
    if kind != "noun":
        return out
    notes = re.findall(r"\(([^)]*)\)", de)
    plain = re.sub(r"\s*\([^)]*\)", "", de).strip()
    only_plural = any(n.strip() == "Pl." for n in notes)
    forms = []
    for part in re.split(r"\s*/\s*", plain):
        v = _noun_variant(part)
        if not v:
            raise ValueError(f"no article in {de!r}")
        forms.append(v)
    # A note can be another name for it: "die Universität (kurz: Uni)", "die WG (Wohngemeinschaft)". Either is right.
    # A preposition in a note may be typed with it: "der Verstoß (gegen + Akk.)".
    for n in notes:
        alt = re.sub(r"^kurz:\s*", "", n.strip())
        prep = CASE_TAIL.match(alt)
        if prep:
            forms[0]["accept"].append(f"{forms[0]['noun']} {prep.group(1)}")
        elif alt != "Pl." and alt != "Sg." and "+" not in alt:
            forms[0]["accept"].append(alt)
    show = [f"{f['article']} {f['noun']}" for f in forms]
    out["article"] = forms[0]["article"]
    if only_plural:
        out.update(shape="pl", plural=show, pl=forms)
        return out
    pl = parse_plural(w.get("plural"))
    # "der Richter / die Richterin" with only "die Richter" listed: the feminine plural is right too.
    if len(forms) == 2 and len(pl) == 1 and forms[1]["noun"].endswith("in") and forms[1]["noun"] != forms[0]["noun"]:
        fem = forms[1]["noun"] + "nen"
        pl.append({"article": "die", "noun": fem, "accept": [fem]})
    out.update(shape="both" if pl else "sg", singular=show, plural=[f"die {p['noun']}" for p in pl], sg=forms, pl=pl)
    return out


def safe_parse(w):
    """parse_entry, or a plain one-box word for what doesn't parse: one odd entry mustn't take the page down."""
    try:
        return parse_entry(w)
    except ValueError as e:
        print(f"vocab: {e}")
        return {"kind": "other", "shape": "word", "article": None, "singular": [], "plural": [], "sg": [], "pl": []}


def display(w, parsed=None):
    """(the head, what to show after it): ("der Tisch", "die Tische"), ("der Tisch", "no plural"), ("die Eltern", "plural only")."""
    p = parsed or safe_parse(w)
    if p["shape"] == "word":
        return w["de"], ""
    if p["shape"] == "pl":
        return " / ".join(p["plural"]), "plural only"
    head = re.sub(r"\s*\((Pl\.|Sg\.)\)", "", w["de"]).strip()
    if p["shape"] == "sg":
        return head, "no plural"
    return head, " / ".join(p["plural"])


def prompt_of(w, parsed=None):
    """The English a card shows: `en` without what gives the German away, a note in brackets ("Switzerland (always with
    the article: in der Schweiz, …)") or a later part ("person; die Menschen = people", "student; n-Deklination: den
    Studenten"). The first part stays: a cognate is no secret. `en` itself stays as it is everywhere else."""
    p = parsed or safe_parse(w)
    forms = p["sg"] + p["pl"]
    words = {f["noun"].split(" ")[-1] for f in forms} or {x for x in re.split(r"[\s/,…?!.]+", w["de"]) if len(x) >= 3}
    def gives_away(note):  # a word of the German in it: anywhere when long enough to be sure, whole when short ("Wie alt sind Sie?")
        text = note.lower().replace("-", "")
        return bool(GERMAN_ARTICLE.search(note)) or any(x.lower() in text if len(x) > 3 else re.search(rf"\b{re.escape(x.lower())}\b", text) for x in words)
    out = re.sub(r"\s*\(([^)]*)\)", lambda m: "" if gives_away(m.group(1)) else m.group(0), w.get("en") or "")
    bits = re.split(r"(;\s*|\s[–—]\s)", out)
    out = bits[0] + "".join(sep + part for sep, part in zip(bits[1::2], bits[2::2]) if not gives_away(part))
    return out.strip() or (w.get("en") or "")


GRAMMAR_NOTE = re.compile(r"^(?:not )?(?:in)?separable$|\+\s*(?:Akk|Dat|Gen)\b|\bwith (?:Akk|Dat|Gen)\b|\bWo(?:hin|her)?\?", re.I)


def glosses(en):
    """The separate meanings of an English gloss, for finding words that mean the same. A grammar note isn't one:
    "separable", "Wo? + Dat.", "+ Dat. + Akk.", "n-Deklination: den/dem/des Studenten" (else aufmachen would pass
    for zumachen, and an/auf for each other)."""
    plain = re.sub(r"\([^)]*\)|(?:not )?n-Deklination:[^;]*", "", en or "")
    return {g.strip().lower() for g in re.split(r"[,;/]", plain) if len(g.strip()) >= 3 and not GRAMMAR_NOTE.search(g.strip())}


# -- checking typed German: common.js check() and answersFor(), for the same forgiving rules on the server --------

def _norm(s):
    s = QUOTES.sub("", unicodedata.normalize("NFC", str(s or ""))).replace("...", "…")
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"\s*([,.!?;:])\s*", r"\1 ", s).strip()
    return re.sub(r"[.!?;:,]+$", "", s).strip()


def _cap(s):
    return s[:1].upper() + s[1:]


SPELLED_OUT = {"ä": "ae", "ö": "oe", "ü": "ue", "Ä": "Ae", "Ö": "Oe", "Ü": "Ue", "ß": "ss"}


def _spelled_out(a, b):
    """Whether a is b with any of b's ä/ö/ü/ß written ae/oe/ue/ss, each one either way. Letter by letter from b, so a
    real ue or ss beside an umlaut stays what it is ("Steuererklaerung" is die Steuererklärung, "Ausstoss" der Ausstoß),
    which folding every ae/ue/ss of a at once would turn into "Steürerklärung" and "Außtoß"."""
    rx = "".join(f"(?:{c}|{SPELLED_OUT[c]})" if c in SPELLED_OUT else re.escape(c) for c in b)
    return re.fullmatch(rx, a) is not None


def _no_umlaut(s):
    for a, b in (("ä", "a"), ("ö", "o"), ("ü", "u"), ("Ä", "A"), ("Ö", "O"), ("Ü", "U"), ("ß", "ss")):
        s = s.replace(a, b)
    return s


def _bare(s):
    s = _norm(s).replace("…", " ")
    return re.sub(r"\s+", " ", re.sub(r"[^\w'\s-]", " ", s)).strip()


def _same_folded(g, n):
    """Word by word: equal, or equal once ae/oe/ue/ss are read as ä/ö/ü/ß where the key's word has them ("Strasse"
    matches "Straße", "muss" stays "muss"). The first word's capital is free."""
    gw, nw = _cap(g).split(" "), _cap(n).split(" ")
    if len(gw) != len(nw):
        return False
    folded = False
    for a, b in zip(gw, nw):
        if a == b:
            continue
        if not re.search(r"[äöüÄÖÜß]", b) or not _spelled_out(a, b):
            return False
        folded = True
    return folded


def _halves(plain):
    """The whole answers in "a / b", which often share words: "Bescheid geben / sagen" is Bescheid geben or Bescheid sagen
    (not "sagen"), "Teilzeit / Vollzeit arbeiten" is Teilzeit arbeiten or Vollzeit arbeiten. Spare combinations are
    harmless: nobody types "auf von"; what matters is that a fragment of a phrase alone isn't an answer."""
    raw = plain.split(" / ")
    if all(CASE_NAME.fullmatch(p) for p in raw[1:]):  # "laut + Dat. / Gen.": CASE_TAIL's business
        return []
    tails = [bool(CASE_TAIL.match(p)) for p in raw]
    parts = [(CASE_TAIL.match(p).group(1).strip() if t else p.strip()) for p, t in zip(raw, tails)]
    words = [p.split(" ") for p in parts]
    longest = max(len(x) for x in words)
    joined = len({p.replace(" ", "") for p in parts}) == 1  # "sodass / so dass"
    out = [p for p, x in zip(parts, words) if len(x) == longest or joined]
    left = words[0]
    for right in words[1:]:
        out.append(" ".join(left[:-1] + right))  # the last word differs
        if len(right) > 1:
            out.append(" ".join(left + right[1:]))  # the first word differs
            if re.search(r"\w", right[-1]):
                out.append(" ".join(left + right[-1:]))  # the first words differ
        if tails[0]:
            out.append(" ".join(left + right))  # "auf Kosten + Gen. / von + Dat.": auf Kosten von
    return out


PLURAL_NOTE = re.compile(r"^((?:[Dd]er|[Dd]ie|[Dd]as)\s+[^,]+?)\s*,\s*((?:[-–¨\"][\w¨\"-]*)|–|(?:die\s+)?[A-ZÄÖÜ][\w-]*|(?:kein|ohne|nur)\s+\w+\.?)$")


def plural_note(de):
    """A noun written with its plural after a comma ("die Untersuchung, -en", "der Arzt, ¨-e", "das Kind, die Kinder")
    -> (the noun with its article, the note), else None (common.js pluralNote)."""
    m = PLURAL_NOTE.match(str(de or ""))
    return (m.group(1).strip(), m.group(2).strip()) if m else None


def answers_for(de):
    """Every form a word entry accepts when typed: the entry, without notes in brackets, a note's "(auch: …)", the whole
    answers in "a / b", each choice of "zum/zur", and (beyond common.js) without a closing "+ Akk." or a placeholder
    (jdn., jdm., etw., a leading etwas): nobody should have to type those to show they know the phrase."""
    out = [de]
    noun = plural_note(de)  # (the noun is the answer, its plural a note)
    if noun:
        de = noun[0]
        out.append(de)
    plain = re.sub(r"\s*\([^)]*\)", "", de).strip()
    out.append(plain)
    out += [x.strip() for x in re.findall(r"\(auch:\s*([^)]*)\)", de)]
    if " / " in plain:
        out += _halves(plain)
    for base in (de, plain):
        if " / " not in base:
            m = re.search(r"(\w+)/(\w+)", base)
            if m:
                out += [base.replace(m.group(0), m.group(1)), base.replace(m.group(0), m.group(2))]
    for a in list(out):
        t = CASE_TAIL.match(a)
        if t:
            out.append(t.group(1).strip())
    for a in list(out):
        short = re.sub(r"\s+", " ", PLACEHOLDER.sub(" ", a)).strip()
        lead = re.fullmatch(r"(sich )?etwas (.+)", short)
        if lead and (lead.group(1) or " " in lead.group(2)):  # not "etwas anderes"
            short = (lead.group(1) or "") + lead.group(2)
        if short and short != a:
            out.append(short)
    return list(dict.fromkeys(a for a in out if a))


def _marks(s):
    """The punctuation marks in s, in order, besides quotes and "…" (common.js marks)."""
    return re.sub(r"[^,.!?;:]", "", re.sub(r"\.{3}|…", "", QUOTES.sub("", str(s or ""))))


def _slip_note(given, a, folded=False, caps=False):
    """common.js slipNote: ae/oe/ue/ss for ä/ö/ü/ß, and capitals or punctuation unlike the key's, as a warning."""
    g0, a0 = _bare(given)[:1], _bare(a)[:1]  # a free first capital still warns the other way: "ich…" for "Ich…"
    caps = caps or (g0 != a0 and g0.upper() == a0 and a0 != a0.lower())
    off = [w for w, on in (("capitals", caps), ("punctuation", _marks(given) != _marks(a))) if on]
    if not folded and not off:
        return ""
    parts = (["Spelled with umlauts/ß"] if folded else []) + ([f"{'mind' if folded else 'Mind'} the {' and '.join(off)}"] if off else [])
    return " · ".join(parts) + f": {a}"


def check_answer(given, answers):
    """common.js check(): {ok, note, closest, slip}. Capitals and punctuation never fail an answer; they pass with a
    warning note (slip: True when that's all it is)."""
    g = _norm(given)
    if not g:
        return {"ok": False, "note": "", "closest": answers[0]}

    def ok(a, folded=False, caps=False):
        note = _slip_note(given, a, folded, caps)
        return {"ok": True, "note": note, "closest": a, "slip": bool(note) and not folded}

    for a in answers:
        n = _norm(a)
        if g == n or _cap(g) == _cap(n):
            return ok(a)
    for a in answers:
        n = _norm(a)
        if _same_folded(g, n):
            return ok(a, folded=True)
        if g.lower() == n.lower():
            return ok(a, caps=True)
    for a in answers:
        gb, ab = _bare(g), _bare(a)
        if gb and _cap(gb) == _cap(ab):
            return ok(a)
        if gb and _same_folded(gb, ab):
            return ok(a, folded=True)
    for a in answers:  # nor do capitals with it
        gb, ab = _bare(g).lower(), _bare(a).lower()
        if gb and gb == ab:
            return ok(a, caps=True)
        if gb and _same_folded(gb, ab):
            return ok(a, folded=True, caps=True)
    for a in answers:
        if _no_umlaut(g.lower()) == _no_umlaut(_norm(a).lower()):
            return {"ok": False, "note": "Almost: the umlauts (ä ö ü) or ß change the word here.", "closest": a}
    return {"ok": False, "note": "", "closest": answers[0]}


# -- grading: the article, the word and the plural apart --------------------------------------------------------------

def _split_article(typed):
    m = ARTICLE.match(typed)
    if m:
        return m.group(1).lower(), m.group(2).strip()
    # "ein Tisch": they know the word; the article asked for is the definite one.
    return None, re.sub(r"^(ein|eine|einen)\s+(?=\S)", "", typed, flags=re.I)


def _match_noun(noun, form):
    """Is the typed noun this form's? "yes", "note" text or "" for its first-letter capital or ae/oe/ue spelling only;
    strict otherwise: an umlaut left out is a different word (die Apfel is not die Äpfel). → (right, note, near)"""
    capital = False
    for n in map(_norm, form["accept"]):
        if noun == n:
            return True, "", True
        if _cap(noun) == _cap(n):
            capital = True
    full = f"{form['article']} {form['noun']}"
    if capital:
        return True, f"Mind the capital: {full}", True
    if any(_same_folded(noun, _norm(n)) for n in form["accept"]):
        return True, f"Spelled with umlauts/ß: {full}", True
    if any(noun.lower() == _norm(n).lower() for n in form["accept"]):  # wrong only in capitals past the first letter
        return False, f"Mind the capitals: {full}", True
    near = any(_no_umlaut(noun.lower()) == _no_umlaut(_norm(n).lower()) for n in form["accept"])
    if near:
        return False, "Almost: the umlauts (ä ö ü) or ß change the word here.", True
    return False, "", any(misspelt(noun, _norm(n)) for n in form["accept"])


def _edits(a, b):
    """Letters added, dropped, changed or swapped with their neighbour, from a to b (Damerau-Levenshtein)."""
    prev2, prev = None, list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        row = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            row[j] = min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                row[j] = min(row[j], prev2[j - 2] + 1)
        prev2, prev = prev, row
    return prev[-1]


def misspelt(typed, word):
    """typed reads as word misspelled: one letter off for a word of 5 to 8 letters, two for a longer one (shorter words
    are a letter away from each other: Hand, Hund, Wand). Not the same word, and not when only the umlauts differ
    (_match_noun's own case)."""
    t, w = typed.lower(), word.lower()
    if t == w or len(w) < 5 or _no_umlaut(t) == _no_umlaut(w):
        return False
    return _edits(t, w) <= (1 if len(w) <= 8 else 2)


def _stem_slip(typed, plural, singulars):
    """A plural misspelled in its stem, with the plural itself formed right: "die Bechprechungen" for die Besprechungen.
    What the plural adds to the singular (its ending) must be there as it is, and the umlauts as they are: a wrong
    ending or a missing umlaut is the plural not known, not its spelling."""
    fold = lambda s: s.lower().translate(str.maketrans("äöü", "aou"))  # (letter for letter, so lengths hold)
    t, p = typed.lower(), plural.lower()
    stem = 0
    for s in singulars:
        fp, fs = fold(p), fold(s)
        k = next((i for i in range(min(len(fp), len(fs))) if fp[i] != fs[i]), min(len(fp), len(fs)))
        stem = max(stem, k)
    ending = p[stem:]
    if stem < 5 or not t.endswith(ending) or len(t) <= len(ending):
        return False
    ts, ps = t[:len(t) - len(ending)], p[:stem]
    if ts.startswith(ps):  # letters added after the stem: another ending (die Lehrern), not a slip in it
        return False
    if ts != ps and _no_umlaut(ts) == _no_umlaut(ps):  # an umlaut off: spelling only if the singular has it too (Mädchen)
        return any(s.lower()[:stem] == ps for s in singulars)
    return misspelt(ts, ps)


def _grade_one(typed, forms):
    """One typed form against a noun's forms: {word, article (None when the word is wrong, so it says nothing), note,
    form}. The form the learner meant is the one whose word and article both fit, else whose word fits. A note in
    brackets is no part of it: "die Universität (kurz: Uni)" is what the card shows, and may be copied."""
    art, noun = _split_article(re.sub(r"\s*\([^)]*\)", "", _norm(typed)).strip())
    best = None
    for f in forms:
        right, note, near = _match_noun(noun, f)
        fits = art == f["article"]
        score = (right, right and fits, near, near and fits)  # (die Lehreri: the half whose article was typed)
        if best is None or score > best["score"]:
            best = {"score": score, "word": right, "article": fits if (right or near) else None, "note": note, "form": f,
                    "typed_article": art, "noun": noun, "slip": not right and near}  # slip: misspelled, or its umlauts off
    return best


def grade_forms(typed, forms):
    """A box's answer: one form, or both halves when typed ("der Lehrer / die Lehrerin"; every one must be right)."""
    parts = [p for p in re.split(r"\s*[/,]\s*", _norm(typed)) if p] or [""]
    graded = [_grade_one(p, forms) for p in parts]
    bad = next((g for g in graded if not g["word"]), None) or next((g for g in graded if g["article"] is False), None)
    g = bad or graded[0]
    return {"word": all(x["word"] for x in graded), "article": g["article"], "note": g["note"], "form": g["form"],
            "slip": all(x["word"] or x["slip"] for x in graded), "no_article": g["typed_article"] is None,
            "missed": [x["noun"] for x in graded if not x["word"]]}


def _phrase_slip(typed, answers):
    """A word or phrase typed with every word there, some misspelled (or an umlaut left out): → those words as typed,
    or None when it's something else."""
    t = _bare(typed).lower().split(" ")
    for a in answers:
        n = _bare(a).lower().split(" ")
        if len(n) == len(t) and all(x == y or misspelt(x, y) or (len(y) >= 4 and _no_umlaut(x) == _no_umlaut(y)) for x, y in zip(t, n)):
            return [x for x, y in zip(t, n) if x != y]
    return None


def grade(w, singular="", plural="", parsed=None, level="A1", real=None):
    """Grade typed answers against an entry. → {ok, parts: {word, article, plural} (True, False, or None for not asked),
    credit: the same parts as 1 (right) down to 0 (not known), see SPELLING_CREDIT; messages (what was wrong, for the
    card), notes (what was forgiven), wrong: boxes to retype}. level: the learner's, for what a spelling slip costs.
    real(word): it's German as it stands (the dictionary, the course), so typed for another word it's no misspelling:
    der Fisch for der Tisch, schon for schön."""
    other = lambda words: bool(real) and any(real(x) for x in words)
    p = parsed or safe_parse(w)
    parts = {"word": None, "article": None, "plural": None}
    messages, notes, wrong = [], [], []
    spelling = SPELLING_CREDIT.get(level, SPELLING_CREDIT["A1"])
    credit = {}
    def done(ok):
        full = {k: None if v is None else 1 if v else round(credit.get(k, 0), 2) for k, v in parts.items()}
        return {"ok": ok, "parts": parts, "credit": full, "messages": messages, "notes": notes, "wrong": wrong}
    if p["shape"] == "word":
        r = check_answer(singular, answers_for(w["de"]))
        parts["word"] = r["ok"]
        off = None if r["ok"] or not _norm(singular) else _phrase_slip(singular, answers_for(w["de"]))
        if off and not other(off):
            credit["word"] = spelling
            messages.append(f"Only the spelling: {r['closest']}")
        elif r["note"]:
            (notes if r["ok"] else messages).append(r["note"])
        if not r["ok"]:
            wrong.append("sg")
        return done(r["ok"])
    if p["shape"] == "pl":
        box, typed, forms = "pl", plural, p["pl"]
    else:
        box, typed, forms = "sg", singular, p["sg"]
    g = grade_forms(typed, forms)
    parts["word"], parts["article"] = g["word"], g["article"]
    right = f"{g['form']['article']} {g['form']['noun']}"
    if g["word"] and g["article"] is False:
        missing = not _split_article(_norm(typed))[0]
        messages.append(f"Right word, {'no' if missing else 'wrong'} article: {right}")
    elif not g["word"] and g["slip"] and not other(g["missed"]):
        credit["word"] = spelling
        messages.append(("Only the spelling: " if g["article"] is not False else f"The spelling, and {'no' if g['no_article'] else 'the wrong'} article: ") + right)
    elif not g["word"]:
        if g["slip"] and not g["note"]:  # another word (der Reis for die Reise): its article says nothing of this one
            parts["article"] = None
        messages.append(("Plural only: " if box == "pl" else "The word: ") + right)
    if parts["article"] is False and g["no_article"]:
        credit["article"] = NO_ARTICLE_CREDIT
    if g["note"]:
        (notes if g["word"] else messages).append(g["note"])
    if not (g["word"] and parts["article"] is not False):
        wrong.append(box)
    if p["shape"] == "both":
        ok, note, how, missed = _grade_plural(plural, p["pl"], [f["noun"] for f in p["sg"]])
        parts["plural"] = ok
        if how == "spelling" and other(missed):
            how = ""
        if how:
            credit["plural"] = spelling if how == "spelling" else PLURAL_ARTICLE_CREDIT
        if not ok:
            messages.append(f"{'Plural, only the spelling' if how == 'spelling' else 'Plural'}: {' / '.join(p['plural'])}")
            wrong.append("pl")
        if note:
            (notes if ok else messages).append(note)
    ok = all(v is not False for v in parts.values()) and parts["word"] is True
    return done(ok)


def _bare_forms(w, parsed=None):
    """An entry's words without articles or notes, lower case: what a slip is measured against."""
    p = parsed or safe_parse(w)
    if p["shape"] == "word":
        return {_norm(a).lower() for a in answers_for(w["de"]) if _norm(a)}
    return {_norm(f["noun"]).lower() for f in p["sg"] + p["pl"]}


def _one_off(a, b):
    """At most one letter added, dropped or changed."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = next((k for k in range(len(a)) if a[k] != b[k]), len(a))
    return a[i + (len(a) == len(b)):] == b[i + 1:]


def near(typed, w, parsed=None):
    """Typed (its article aside) one letter off a form of entry w (die Berüfe for die Berufe): a slip on that word,
    for words long enough (5 letters) for one letter not to make another word."""
    t = _split_article(_norm(typed))[1].lower()
    return len(t) >= 5 and any(_one_off(t, f) for f in _bare_forms(w, parsed))


def first_letter(head):
    """The letter a word starts with, its article and "sich" aside: the clue when another word was typed."""
    bare = re.sub(r"^sich\s+", "", _split_article(_norm(head))[1], flags=re.I)
    return bare[:1].upper()


def _grade_plural(typed, forms, singulars=()):
    """Strict: the article die is part of it, an umlaut left out is wrong. Only the first letter's capital and ae/oe/ue
    for ä/ö/ü are forgiven, with a note. → (ok, note, how it's nearly right when it's wrong: "article" (the plural
    itself is right) or "spelling" (formed right, its stem misspelled), else "", the nouns typed wrong)."""
    if not _norm(typed):
        return False, "", "", []
    # (as grade_forms: separators alone, "/" or " / ", are no plural; all() over nothing would pass them)
    results = [_grade_one(p, forms) for p in [p for p in re.split(r"\s*[/,]\s*", _norm(typed)) if p] or [""]]
    ok = all(r["word"] and r["article"] for r in results)
    if ok:
        return True, next((r["note"] for r in results if r["note"]), ""), "", []
    miss = next(r for r in results if not (r["word"] and r["article"]))
    if all(r["word"] for r in results):
        return False, "A plural takes the article die.", "article", []
    missed = [r["noun"] for r in results if not r["word"]]
    if miss["word"]:
        return False, "A plural takes the article die.", "", missed
    # (the article too must be die for it to be the spelling alone)
    slip = all(r["word"] and r["article"] or r["typed_article"] == "die" and not r["word"]
               and any(_stem_slip(r["noun"], _norm(n), singulars) for f in forms for n in f["accept"]) for r in results)
    return False, miss["note"], "spelling" if slip else "", missed


def accepted(w, parsed=None):
    """What retyping must match (common.js check() on the page): {sg: [...], pl: [...]}."""
    p = parsed or safe_parse(w)
    if p["shape"] == "word":
        return {"sg": answers_for(w["de"]), "pl": []}
    full = lambda forms: [f"{f['article']} {n}" for f in forms for n in f["accept"]]
    return {"sg": list(dict.fromkeys(full(p["sg"]) + ([w["de"]] if p["sg"] else []))), "pl": full(p["pl"])}


def attempt_from(result, seconds, now, given=()):
    """One attempt as vocab.json keeps it: t, s (seconds), and word/article/plural where asked: 1 right, 0 wrong, or the
    credit between for a miss that counts less (see SPELLING_CREDIT). given: parts not asked this time (already right
    and filled in on a card's repeat): they say nothing new, so they're left out."""
    # (t as it is: Tandem compares it with log lines and its cursors, and a time rounded up could pass a line written after)
    a = {"t": now, "s": round(max(0.0, float(seconds or 0)), 1)}
    for part, v in result["parts"].items():
        if v is not None and part not in given:
            c = (result.get("credit") or {}).get(part)
            a[part] = 1 if v else c if c else 0
    return a


def attempt_ok(a):
    return all(a.get(part, 1) == 1 for part in PARTS)


# -- strength -------------------------------------------------------------------------------------------------------

def _weight(t, now):
    return 0.5 ** (max(0.0, now - t) / DAY / HALF_LIFE_DAYS)


def part_evidence(attempts, part, now):
    """(right, wrong) for a part, each attempt weighted by age. Its credit (1 right, 0 wrong, between for a slip) is
    the share that counts as right, a slow answer SLOW_WEIGHT of that; the rest counts as a mistake."""
    right = wrong = 0.0
    for a in attempts:
        if part not in a:
            continue
        w = _weight(a["t"], now)
        credit = min(1.0, max(0.0, float(a[part])))
        right += w * credit * (SLOW_WEIGHT if a.get("s", 0) > SLOW_SECONDS else 1)
        wrong += w * (1 - credit)
    return right, wrong


def card_evidence(card, now):
    """(right, wrong) that a Review card lends the word part, or (0, 0) with no card. See the numbers above."""
    if not has_card(card):
        return 0.0, 0.0
    lapses, reps = card.get("lapses") or 0, card.get("reps") or 0
    right = min(CARD_RIGHT_CAP, CARD_RIGHT_BASE + CARD_RIGHT_PER_REP * max(0, reps - lapses - 1))
    wrong = 0.0 if (card.get("s") or 0) >= CARD_HELD_DAYS else CARD_LAPSE_WEIGHT * lapses * _weight(card.get("last") or now, now)
    return right, wrong


def has_card(card):
    return bool(card) and card.get("state", "new") not in ("new", "queued", "parked")  # (queued: added, waiting to start; parked: a later level's)


def strength(attempts, card=None, now=0):
    """A word's strength in 0..1, and each part's: {value, parts}. Each part is a Beta estimate, (right + 1) / (right +
    wrong + 2): with no evidence it's 1/2, and evidence moves it. The word is its weakest part, pulled towards the
    average of its parts when that weakest part rests on little evidence. value is None with no evidence at all."""
    est, evidence, slipped = {}, {}, False
    card_r, card_w = card_evidence(card, now)
    # A word out of Review and still known (known_for_good): a miss here from before it left Review the last time was
    # answered since, in Review, by the answer that sent it out again; only a later one says it is weak now.
    since = out_since(card)
    recent = attempts if since is None else [a for a in attempts if (a.get("t") or 0) > since]
    for part in PARTS:
        r, w = part_evidence(attempts, part, now)
        asked = any(part in a for a in attempts)
        if part == "word" and has_card(card):
            r, w, asked = r + card_r, w + card_w, True
        if asked:
            est[part] = (r + 1) / (r + w * PART_RELEVANCE[part] + 2)  # (a miss counts as far as the part matters)
            evidence[part] = r + w
            # (a real miss: a spelling slip or a plural short of its article lowers the word, but doesn't make it weak)
            slipped = slipped or any(part in a and float(a[part]) < WEAK_BELOW for a in recent) or (part == "word" and card_w > 0)
    if not est:
        return {"value": None, "parts": {}}
    low = min(est, key=est.get)
    e = evidence[low]
    pull = e / (e + EVIDENCE_PIVOT)
    mean = sum(est.values()) / len(est)
    value = pull * est[low] + (1 - pull) * mean
    if not slipped:
        value = max(value, WEAK_BELOW)
        if known_for_good(card):  # (strong, as classify says: its Review memory is the evidence the cap holds back)
            value = max(value, STRONG_FROM)
    return {"value": round(value, 4), "parts": {k: round(v, 3) for k, v in est.items()}}


def out_since(card):
    """When a word card left Review while still counting as known (deutsch.py kept_out): known for good (`retired`: never
    forgotten, next review 100 days or more away) or practised inside a phrase card (`folded_into`, since `folded`).
    -> that time, or None for any other card."""
    if not (card and card.get("kind", "word") == "word" and card.get("suspended")):
        return None
    if card.get("retired"):
        return card["retired"]
    if card.get("folded_into"):
        return card.get("folded") or 0
    return None


def known_for_good(card):
    """A word card out of Review and still known (out_since): known for good, or practised inside a phrase card. It has
    no turn of its own in Review, so the Review-only cap above would hold it at shaky for as long as it is out."""
    return out_since(card) is not None


def classify(attempts, card, value):
    """new (no attempts and no card), weak, shaky or strong. A word out of Review and still known (known_for_good: known
    for good, or practised inside a phrase card) is strong unless a mistake here since it left made it weak: getting it
    wrong outright here brings it back to Review anyway."""
    if not attempts and not has_card(card):
        return "new"
    if value is None or value < WEAK_BELOW:
        return "weak"
    if known_for_good(card):
        return "strong"
    # Strong rests on answers to the whole card: a repeat with the right boxes filled in asks only the rest.
    asked = {p for a in attempts for p in PARTS if p in a}
    whole = [a for a in attempts if all(p in a for p in asked)]
    if value >= STRONG_FROM and len(whole) >= STRONG_MIN_ATTEMPTS and attempt_ok(whole[-1]):
        return "strong"
    return "shaky"


# -- choosing words -------------------------------------------------------------------------------------------------

def matching(rows, which):
    """The words an exercise of this kind draws from. rows: dicts with key, cls, value, attempts (count), in_review,
    right_at (when last answered right, if the last answer was right). Static: vocab.js counts with the same rules."""
    if which in ("weak", "shaky"):
        return [r for r in rows if r["cls"] == which]
    if which == "new":
        return [r for r in rows if not r["attempts"]]
    if which == "review":
        return [r for r in rows if r["in_review"]]
    return list(rows)  # mixed, all


def choose(rows, which, amount, now, rng=None):
    """The keys of an exercise, in random order. Weak and Shaky: lowest strength first, skipping words answered right in
    the last day unless there aren't enough. Mixed: MIX's shares, random within each, any shortfall filled from the rest."""
    rng = rng or random
    amount = max(0, int(amount))
    pool = matching(rows, which)
    if which in ("weak", "shaky"):
        rested = sorted((r for r in pool if not r.get("right_at") or now - r["right_at"] >= RECENT_RIGHT), key=lambda r: r["value"] or 0)
        recent = sorted((r for r in pool if r.get("right_at") and now - r["right_at"] < RECENT_RIGHT), key=lambda r: r["value"] or 0)
        picked = (rested + recent)[:amount]
    elif which == "mixed":
        groups = {"work": [r for r in pool if r["cls"] in ("weak", "shaky")],
                  "new": [r for r in pool if r["cls"] == "new"], "strong": [r for r in pool if r["cls"] == "strong"]}
        picked = []
        for name, share in MIX:
            group = groups[name]
            rng.shuffle(group)
            take = round(amount * share)
            picked += group[:take]
            groups[name] = group[take:]
        rest = [r for g in groups.values() for r in g]
        rng.shuffle(rest)
        picked = (picked + rest)[:amount]
    else:
        rng.shuffle(pool)
        picked = pool[:amount]
    keys = [r["key"] for r in picked]
    rng.shuffle(keys)
    return keys


def fold_key(s):
    """For sorting: as common.js foldText, without the article."""
    s = unicodedata.normalize("NFD", ARTICLE.sub(r"\2", str(s or "").strip()).lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn").replace("ß", "ss")


def merge_duplicates(first, later):
    """One word listed in several places: the lowest level's entry, but a plural listed anywhere wins over "no plural"
    (the units are stricter about what's in use at their level than the language is), other glosses are kept, and a
    later entry fills in the verb forms or example the first one lacks."""
    out = dict(first)
    for field in ("forms", "ex"):
        if not out.get(field):
            src = next((w for w in later if w.get(field)), None)
            if src:
                out[field] = src[field]
                if field == "ex":
                    out["ex_en"] = src.get("ex_en")
    if kind_of(first) == "noun" and first.get("plural") in NO_PLURAL and "(Pl.)" not in first["de"]:
        plural = next((w["plural"] for w in later if w.get("plural") not in NO_PLURAL), None)
        if plural:
            out["plural"] = plural
    out["also"] = list(dict.fromkeys(w["en"] for w in later if w.get("en") and w["en"] != first.get("en")))
    return out
