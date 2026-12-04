"""The offline German dictionary: Wiktionary's German entries (kaikki.org's machine-readable export of en.wiktionary,
CC BY-SA), downloaded once and built into one SQLite file (language/.dict/dict.db) the app queries.

    python3 language/app/dictionary.py build      # download (~100 MB) and build
    python3 language/app/dictionary.py find ging  # try a search

What is kept per entry: meanings with examples, the forms (a verb's conjugation, a noun's cases, an adjective's
declension), pronunciation, origin and related words. Every inflected form is indexed, so "ging" finds gehen. Search
is by German word or form (exact, then by prefix), by English meaning, and by likeness (trigrams, then edit distance)
when a word is misspelled. Only the standard library; Python 3.9 can run it."""
import contextlib
import gc
import gzip
import json
import math
import os
import re
import sqlite3
import sys
import threading
import time
import unicodedata
import urllib.request
import zlib
from pathlib import Path

URL = "https://kaikki.org/dictionary/German/kaikki.org-dictionary-German.jsonl.gz"
DIR = Path(os.environ.get("DEUTSCH_DICT") or Path(__file__).resolve().parent.parent / ".dict")
SCHEMA = 2  # (a file built by another version of this module is rebuilt)

GENDERS = {"masculine": "der", "feminine": "die", "neuter": "das"}
# Rows of a form list that are not forms, and forms that are whole phrases (the tables build those themselves).
NOT_FORMS = {"table-tags", "inflection-template", "class", "error-unrecognized-form", "romanization"}
NOT_TERMS = NOT_FORMS | {"auxiliary", "multiword-construction", "includes-article"}
# What a meaning's labels may say (the rest is grammar the tables already show).
LABELS = ("transitive", "intransitive", "reflexive", "impersonal", "auxiliary", "modal", "colloquial", "informal", "formal",
          "figuratively", "literary", "archaic", "dated", "obsolete", "rare", "regional", "vulgar", "slang", "derogatory",
          "humorous", "Austria", "Switzerland", "Southern-Germany", "Northern-Germany", "uncountable", "plural-only",
          "with-accusative", "with-dative", "with-genitive", "predicative", "attributive", "separable", "abbreviation")
POS = {"noun": "noun", "verb": "verb", "adj": "adjective", "adv": "adverb", "name": "name", "prep": "preposition",
       "conj": "conjunction", "pron": "pronoun", "det": "determiner", "num": "number", "intj": "interjection",
       "phrase": "phrase", "proverb": "proverb", "prefix": "prefix", "suffix": "suffix", "article": "article",
       "particle": "particle", "contraction": "contraction", "prep_phrase": "phrase", "postp": "postposition"}
POS_ORDER = ["verb", "noun", "adj", "adv", "prep", "conj", "pron", "det", "article", "num", "particle", "intj"]


# -- text -------------------------------------------------------------------------------------------------------------

def fold(s):
    """For matching: case and accents don't matter, ß is ss, and ae/oe/ue are their vowels (fuenf finds fünf)."""
    s = unicodedata.normalize("NFD", str(s or "").casefold().replace("ß", "ss"))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[’'`´]", "", s)
    s = re.sub(r"[^\w\s-]", " ", s)
    return re.sub(r"\s+", " ", re.sub(r"ae|oe|ue", lambda m: m.group(0)[0], s)).strip()


def fold_english(s):
    """An English query as its meanings are indexed: lower case, no accents or punctuation (and no ue → u: blue stays blue)."""
    s = unicodedata.normalize("NFD", str(s or "").casefold())
    s = re.sub(r"[’'`´]", "", "".join(c for c in s if not unicodedata.combining(c)))
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s-]", " ", s)).strip()


def distance(a, b, most=3):
    """Edit distance with swaps of neighbours (a typo's "ie" for "ei" is one slip), or most + 1 once past it."""
    if abs(len(a) - len(b)) > most:
        return most + 1
    prev2, prev = None, list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
            if prev2 and i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        if min(cur) > most:
            return most + 1
        prev2, prev = prev, cur
    return prev[-1]


def _squeeze(s):
    """Doubled letters as one: the commonest slip (wolte for wollte, Kafee for Kaffee) ranks first among the near."""
    return re.sub(r"(.)\1+", r"\1", s)


def _allowed(n):
    """How many slips a word of n letters may have and still be "did you mean"."""
    return 1 if n <= 4 else 2 if n <= 9 else 3


# -- building ---------------------------------------------------------------------------------------------------------

def _pack(o):
    return zlib.compress(json.dumps(o, ensure_ascii=False, separators=(",", ":")).encode("utf-8"), 6)


def _unpack(b):
    return json.loads(zlib.decompress(b).decode("utf-8"))


def _words(xs, most):
    out = []
    for x in xs or []:
        w = (x.get("word") or "").strip()
        if w and w not in out:
            out.append(w)
        if len(out) >= most:
            break
    return out


def _origin(text):
    """The etymology without Wiktionary's "Etymology tree" (a list of ancestors, one a line, before the sentence)."""
    lines = [x.strip() for x in str(text or "").split("\n") if x.strip()]
    if lines and lines[0].lower().startswith("etymology tree"):
        lines = lines[1:]
        while lines and len(lines[0].split()) < 6:  # (the tree: an ancestor a line)
            lines.pop(0)
    out = " ".join(lines)
    return out if len(out) <= 500 else out[:500].rsplit(" ", 1)[0] + " …"


def _sense(s):
    glosses = [g.strip() for g in s.get("glosses") or [] if g and g.strip()]
    if not glosses:
        return None
    out = {"g": " › ".join(glosses)}
    labels = [t for t in LABELS if t in (s.get("tags") or [])]
    if labels:
        out["l"] = labels
    ex = []
    for x in s.get("examples") or []:
        de, en = (x.get("text") or "").strip(), (x.get("english") or x.get("translation") or "").strip()
        if de and en and len(de) <= 220 and x.get("type", "example") == "example":
            ex.append([de, en])
        if len(ex) == 3:
            break
    if ex:
        out["x"] = ex
    for key, short in (("synonyms", "s"), ("antonyms", "a")):
        ws = _words(s.get(key), 8)
        if ws:
            out[short] = ws
    return out


def _is_link(s):
    return bool(s.get("form_of") or s.get("alt_of"))


def _entry(e):
    """What the app keeps of a kaikki entry → (data, glosses for the English index, the form terms, how common)."""
    senses_raw = [s for s in e.get("senses") or [] if "no-gloss" not in (s.get("tags") or [])]
    real = [s for s in senses_raw if not _is_link(s)]
    senses = [x for x in map(_sense, real or senses_raw) if x]
    tags = set()
    for s in real:
        tags.update(s.get("tags") or [])
    forms, terms = [], set()
    for f in e.get("forms") or []:
        form, ft = (f.get("form") or "").strip(), f.get("tags") or []
        if ":" not in e["word"]:  # (a note in a cell: "older also: daß")
            form = re.sub(r"^(?:older\s+)?also:?\s+", "", form)
        if not form or form == "-" or NOT_FORMS & set(ft) or (":" in form and ":" not in e["word"]):
            continue
        if "alternative" in ft and not f.get("source") and " " in form and " " not in e["word"]:
            continue  # (not a spelling: an author's name, a remark)
        forms.append([form, " ".join(ft)] + (["t"] if f.get("source") else []))
        if not NOT_TERMS & set(ft):
            terms.add(fold(form))
            if form.startswith("am ") and "superlative" in ft:
                terms.add(fold(form[3:]))
    ipa = next((x["ipa"] for x in e.get("sounds") or [] if x.get("ipa")), "")
    head = next((h.get("expansion") or "" for h in e.get("head_templates") or []), "")
    data = {"w": e["word"], "p": e.get("pos") or "", "s": senses}
    genders = [g for g in GENDERS if g in tags]
    if e.get("pos") in ("noun", "name") and genders:
        data["g"] = genders
    for key, val in (("f", forms), ("i", ipa), ("h", head if head != e["word"] else ""), ("o", _origin(e.get("etymology_text"))),
                     ("d", _words(e.get("derived"), 40)), ("r", _words(e.get("related"), 20)),
                     ("y", _words(e.get("synonyms"), 12)), ("a", _words(e.get("antonyms"), 12))):
        if val:
            data[key] = val
    gloss = [s["g"] for s in senses] if real else []
    examples = sum(len(s.get("x") or []) for s in senses)
    common = math.log1p(len(real)) + 0.6 * math.log1p(examples) + 0.4 * math.log1p(len(e.get("derived") or [])) \
        + (0.3 if any(x.get("audio") for x in e.get("sounds") or []) else 0) - (1.5 if e.get("pos") == "name" else 0) \
        - (1 if tags & {"obsolete", "archaic"} and len(real) == 1 else 0)
    return data, gloss, terms, round(common, 3)


def build(src, out, say=lambda *_: None):
    """Read kaikki's .jsonl(.gz) at src into the SQLite file at out (written beside it first, moved when whole)."""
    src, out = Path(src), Path(out)
    tmp = out.with_suffix(".building")
    try:
        return _build(src, out, tmp, say)
    except BaseException:  # (a bad file, a full disk, a stop: leave no half-built file behind)
        gc.collect()  # (closes the connection the failed build held)
        for p in (tmp, Path(str(tmp) + "-journal")):
            if p.exists():
                p.unlink()
        raise


def _build(src, out, tmp, say):
    for p in (tmp, Path(str(tmp) + "-journal")):
        if p.exists():
            p.unlink()
    db = sqlite3.connect(str(tmp))
    db.executescript("""
        PRAGMA journal_mode = OFF; PRAGMA synchronous = OFF;
        CREATE TABLE meta (k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE entries (id INTEGER PRIMARY KEY, word TEXT, fold TEXT, pos TEXT, lemma INTEGER, common REAL, gloss TEXT, data BLOB);
        CREATE TABLE terms (term TEXT, id INTEGER, kind INTEGER, PRIMARY KEY (term, id)) WITHOUT ROWID;
        CREATE VIRTUAL TABLE english USING fts5(gloss, content='', tokenize="unicode61 remove_diacritics 2");
        CREATE VIRTUAL TABLE alike USING fts5(term, tokenize='trigram', detail='none');
    """)
    opener = gzip.open if src.suffix == ".gz" else open
    total = src.stat().st_size
    by_word, links, n = {}, [], 0  # folded headword → [(id, pos)]; (id, word, pos, the words it is a form of)
    with open(src, "rb") as raw, opener(raw, "rt", encoding="utf-8") as lines:
        for line in lines:
            if not line.strip():
                continue
            e = json.loads(line)
            if e.get("lang_code", "de") != "de" or not e.get("word") or e.get("pos") in ("character", "symbol", "punct"):
                continue
            data, gloss, terms, common = _entry(e)
            if not data["s"]:
                continue
            n += 1
            f = fold(e["word"])
            targets = []
            for s in e.get("senses") or []:
                targets += [(x.get("word") or "").strip() for x in (s.get("form_of") or []) + (s.get("alt_of") or [])]
            lemma = 1 if gloss else 0
            if targets:
                links.append((n, f, e.get("pos"), [t for t in dict.fromkeys(targets) if t]))
            summary = "; ".join(gloss or [s["g"] for s in data["s"]])
            db.execute("INSERT INTO entries VALUES (?,?,?,?,?,?,?,?)",
                       (n, e["word"], f, e.get("pos") or "", lemma, common, summary[:160], _pack(data)))
            db.execute("INSERT OR IGNORE INTO terms VALUES (?,?,0)", (f, n))
            if lemma:
                by_word.setdefault(f, []).append((n, e.get("pos")))
                db.executemany("INSERT OR IGNORE INTO terms VALUES (?,?,1)", [(t, n) for t in terms if t and t != f])
                db.execute("INSERT INTO english (rowid, gloss) VALUES (?,?)", (n, " ; ".join(gloss)))
            if n % 5000 == 0:
                say("building", raw.tell() / total * 0.9)
    # A form's own page ("ging: preterite of gehen") leads to its word; only a form of a word we don't have stays.
    drop = []
    for i, f, pos, targets in links:
        found = []
        for t in targets:
            hits = by_word.get(fold(t)) or []
            found += [h for h, p in hits if p == pos] or [h for h, _ in hits]
            if not hits:  # "gieng: obsolete form of ging", and ging is itself a form: on to gehen
                found += [r[0] for r in db.execute("SELECT id FROM terms WHERE term = ? AND kind = 1 LIMIT 4", (fold(t),))]
        found = [h for h in dict.fromkeys(found) if h != i]
        db.executemany("INSERT OR IGNORE INTO terms VALUES (?,?,1)", [(f, h) for h in found])
        if found and not db.execute("SELECT lemma FROM entries WHERE id = ?", (i,)).fetchone()[0]:
            drop.append((f, i))  # (its only term is its own spelling)
    db.executemany("DELETE FROM terms WHERE term = ? AND id = ?", drop)
    db.executemany("DELETE FROM entries WHERE id = ?", [(i,) for _, i in drop])
    say("building", 0.93)
    db.execute("INSERT INTO alike (term) SELECT DISTINCT term FROM terms WHERE length(term) BETWEEN 3 AND 40")
    say("building", 0.97)
    kept = db.execute("SELECT count(*) FROM entries").fetchone()[0]
    db.executemany("INSERT INTO meta VALUES (?,?)", [("schema", str(SCHEMA)), ("entries", str(kept)), ("built", str(int(time.time()))),
                                                     ("source", "en.wiktionary.org via kaikki.org (CC BY-SA 4.0)")])
    db.commit()
    db.execute("VACUUM")
    db.close()
    os.replace(tmp, out)
    return kept


# -- the tables of forms ----------------------------------------------------------------------------------------------

CASES = [("nominative", "Nominativ"), ("accusative", "Akkusativ"), ("dative", "Dativ"), ("genitive", "Genitiv")]
ARTICLES = {"masculine": ["der", "den", "dem", "des"], "feminine": ["die", "die", "der", "der"],
            "neuter": ["das", "das", "dem", "des"], "plural": ["die", "die", "den", "der"]}
PERSONS = [("ich", {"first-person", "singular"}), ("du", {"second-person", "singular"}), ("er/sie/es", {"third-person", "singular"}),
           ("wir", {"first-person", "plural"}), ("ihr", {"second-person", "plural"}), ("sie/Sie", {"third-person", "plural"})]
TENSES = [("Präsens", {"indicative", "present"}), ("Präteritum", {"indicative", "preterite"}), ("Perfekt", {"indicative", "perfect"}),
          ("Plusquamperfekt", {"indicative", "pluperfect"}), ("Futur I", {"indicative", "future-i"}),
          ("Konjunktiv I", {"subjunctive-i"}), ("Konjunktiv II", {"subjunctive-ii"})]
MARKED = {"rare", "archaic", "obsolete", "dated", "alternative", "nonstandard", "uncommon", "proscribed", "dialectal", "colloquial",
          "informal", "regional", "poetic", "literary", "humorous", "hypercorrect", "error-unknown-tag"}


def _pick(forms, need, never=frozenset()):
    """The forms whose tags hold all of need and none of never, the usual ones first, once each."""
    hits = [(f[0], set(f[1].split())) for f in forms if need <= set(f[1].split()) and not never & set(f[1].split())]
    usual = [w for w, t in hits if not t & MARKED] or [w for w, _ in hits]
    return list(dict.fromkeys(usual))


def _cell(xs):
    return " / ".join(xs[:3])


def verb_tables(forms):
    table = [f for f in forms if len(f) > 2]
    if not table:
        return [], {}
    tenses = []
    for name, need in TENSES:
        never = {"subordinate-clause"} | ({"future", "multiword-construction"} if name.startswith("Konjunktiv") else set())
        rows = [_cell(_pick(table, need | who, never)) for _, who in PERSONS]
        if any(rows):
            tenses.append((name, rows))
    tables = []
    for title, names in (("Indicative", ["Präsens", "Präteritum", "Perfekt"]), ("More tenses", ["Plusquamperfekt", "Futur I"]),
                         ("Subjunctive", ["Konjunktiv I", "Konjunktiv II"])):
        cols = [t for t in tenses if t[0] in names]
        if cols:
            tables.append({"title": title, "head": [""] + [c[0] for c in cols],
                           "rows": [[p] + [c[1][i] for c in cols] for i, (p, _) in enumerate(PERSONS)]})
    imp = [("du", _pick(table, {"imperative", "singular"})), ("ihr", _pick(table, {"imperative", "plural"}))]
    if any(x for _, x in imp):
        tables.append({"title": "Imperative", "head": ["", "Imperativ"], "rows": [[p, _cell(x)] for p, x in imp if x]})
    main = {"Infinitive with zu": _cell(_pick(table, {"infinitive-zu"})),
            "Partizip I": _cell(_pick(table, {"participle", "present"})),
            "Partizip II": _cell(_pick(table, {"participle", "past"})),
            "Auxiliary": _cell(_pick([f for f in forms if len(f) == 2], {"auxiliary"}) or _pick(table, {"auxiliary"}))}
    return tables, {k: v for k, v in main.items() if v}


def noun_table(forms, genders):
    table = [f for f in forms if len(f) > 2]
    if not table:
        return []
    arts = [" / ".join(dict.fromkeys(ARTICLES[g][i] for g in genders)) for i in range(4)] if genders else [""] * 4
    rows, any_pl, any_sg = [], False, False
    weak = {"weak"} if any("weak" in f[1].split() for f in table) else set()  # (der Beamte: beside the article, the weak forms)
    for i, (tag, name) in enumerate(CASES):
        sg = _pick(table, {tag, "singular"} | weak) or _pick(table, {tag, "singular"})
        pl = _pick(table, {tag, "plural"} | weak) or _pick(table, {tag, "plural"})
        any_sg, any_pl = any_sg or bool(sg), any_pl or bool(pl)
        rows.append([name, (arts[i] + " " if arts[i] and sg else "") + _cell(sg), (ARTICLES["plural"][i] + " " if pl else "") + _cell(pl)])
    cols = [0] + ([1] if any_sg else []) + ([2] if any_pl else [])
    head = ["", "Singular", "Plural"]
    return [{"title": "Declension", "head": [head[c] for c in cols], "rows": [[r[c] for c in cols] for r in rows]}] if len(cols) > 1 else []


def adj_tables(forms):
    table = [f for f in forms if len(f) > 2 and not {"comparative", "superlative"} & set(f[1].split())]
    out = []
    for title, need in (("After der/die/das (weak)", {"weak"}), ("After ein/kein (mixed)", {"mixed"}), ("No article (strong)", {"strong"})):
        rows = []
        for tag, name in CASES:
            cells = [need | {tag, g, "singular"} for g in GENDERS] + [need | {tag, "plural"}]
            rows.append([name] + [_cell(_pick(table, c | {"includes-article"}) or _pick(table, c)) for c in cells])
        if any(c for r in rows for c in r[1:]):
            out.append({"title": title, "head": ["", "Maskulin", "Feminin", "Neutrum", "Plural"], "rows": rows})
    return out


def present(data):
    """An entry as the page shows it."""
    forms, pos = data.get("f") or [], data.get("p")
    head = [f for f in forms if len(f) == 2]
    out = {"word": data["w"], "pos": pos, "kind": POS.get(pos, pos), "ipa": data.get("i", ""), "head": data.get("h", ""),
           "senses": [{"gloss": s["g"], "labels": s.get("l", []), "examples": s.get("x", []), "synonyms": s.get("s", []),
                       "antonyms": s.get("a", [])} for s in data.get("s") or []],
           "origin": data.get("o", ""), "derived": data.get("d", []), "related": data.get("r", []),
           "synonyms": data.get("y", []), "antonyms": data.get("a", []), "tables": [], "main": {}}
    genders = data.get("g") or []
    if genders:
        out["article"] = " / ".join(GENDERS[g] for g in genders)
    if pos == "verb":
        out["tables"], main = verb_tables(forms)
        out["main"] = {**{k: v for k, v in (("Present (er/sie/es)", _cell(_pick(head, {"present", "third-person"}))),
                                            ("Past", _cell(_pick(head, {"past"}, {"participle", "subjunctive"})))) if v}, **main}
        if "Partizip II" not in out["main"]:
            pp = _cell(_pick(head, {"participle", "past"}))
            aux = _cell(_pick(head, {"auxiliary"}))
            out["main"].update({k: v for k, v in (("Partizip II", pp), ("Auxiliary", aux)) if v})
    elif pos in ("noun", "name"):
        out["tables"] = noun_table(forms, genders)
        out["main"] = {k: v for k, v in (("Genitive", _cell(_pick(head, {"genitive"}))), ("Plural", _cell(_pick(head, {"plural"}))),
                                         ("Diminutive", _cell(_pick(head, {"diminutive"}))), ("Feminine", _cell(_pick(head, {"feminine"}, {"diminutive"}))),
                                         ("Masculine", _cell(_pick(head, {"masculine"}, {"diminutive"})))) if v}
    elif pos == "adj":
        out["tables"] = adj_tables(forms)
        out["main"] = {k: v for k, v in (("Comparative", _cell(_pick(head, {"comparative"}))),
                                         ("Superlative", _cell(_pick(head, {"superlative"})))) if v}
    if not out["tables"]:
        rest = [[f[1].replace("-", " "), f[0]] for f in forms if len(f) > 2][:40]
        if rest:
            out["tables"] = [{"title": "Forms", "head": ["", ""], "rows": rest}]
    return out


# -- searching --------------------------------------------------------------------------------------------------------

class Dictionary:
    """The built file, and the one-time setup that makes it. Every call opens its own read-only connection."""

    def __init__(self, folder=None, url=URL):
        self.dir = Path(folder or DIR)
        self.url = url
        self.db = self.dir / "dict.db"
        self.lock = threading.Lock()
        self.job = {"state": "", "progress": 0.0, "error": ""}

    def _open(self):
        db = sqlite3.connect(f"file:{self.db}?mode=ro", uri=True, check_same_thread=False)
        db.row_factory = sqlite3.Row
        return db

    def _meta(self):
        if not self.db.exists():
            return {}
        try:
            db = self._open()
            try:
                return {r["k"]: r["v"] for r in db.execute("SELECT k, v FROM meta")}
            finally:
                db.close()
        except sqlite3.Error:
            return {}

    def status(self):
        with self.lock:
            job = dict(self.job)
        if job["state"] in ("downloading", "building"):
            return {"state": job["state"], "progress": round(job["progress"], 3)}
        meta = self._meta()
        if meta.get("schema") == str(SCHEMA):
            return {"state": "ready", "entries": int(meta.get("entries") or 0), "built": int(meta.get("built") or 0), "source": meta.get("source", "")}
        return {"state": "missing", "error": job["error"], "outdated": bool(meta), "size_mb": 100}

    def setup(self, wait=False, keep=False, say=None):
        """Download and build, once: in the background unless wait. → status"""
        with self.lock:
            if self.job["state"] in ("downloading", "building"):
                return {"state": self.job["state"], "progress": self.job["progress"]}
            self.job = {"state": "downloading", "progress": 0.0, "error": ""}
        if wait:
            self._setup(keep, say)
        else:
            threading.Thread(target=self._setup, args=(keep, say), daemon=True, name="dictionary-setup").start()
        return self.status()

    def _step(self, state, progress):
        with self.lock:
            self.job.update(state=state, progress=progress)

    def _setup(self, keep, say):
        def tell(state, progress):
            self._step(state, progress)
            if say:
                say(state, progress)
        gz = self.dir / "kaikki-German.jsonl.gz"
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            if not gz.exists():
                part = gz.with_suffix(".part")
                req = urllib.request.Request(self.url, headers={"User-Agent": "eszett-dictionary"})
                with contextlib.ExitStack() as stack:
                    stack.callback(lambda: part.exists() and part.unlink())  # (whatever is left when this ends is partial)
                    r = stack.enter_context(urllib.request.urlopen(req, timeout=60))
                    f = stack.enter_context(open(part, "wb"))
                    total, done = int(r.headers.get("Content-Length") or 0), 0
                    while True:
                        chunk = r.read(1 << 18)
                        if not chunk:
                            break
                        f.write(chunk)
                        done += len(chunk)
                        tell("downloading", done / total if total else 0.0)
                    if total and done != total:
                        raise OSError("The download stopped early. Try again.")
                    f.close()
                    os.replace(part, gz)
            tell("building", 0.0)
            try:
                build(gz, self.db, tell)
            except (EOFError, gzip.BadGzipFile, zlib.error, UnicodeDecodeError, ValueError):
                if gz.exists():
                    gz.unlink()  # (not the file we expected: fetch it again next time)
                raise
            if not keep:
                gz.unlink()
            with self.lock:
                self.job = {"state": "", "progress": 0.0, "error": ""}
        except Exception as e:  # (shown on the page: no network, a full disk, a changed file)
            with self.lock:
                self.job = {"state": "", "progress": 0.0, "error": f"{type(e).__name__}: {e}"[:300]}

    # -- queries --

    def _rows(self, db, ids):
        if not ids:
            return {}
        marks = ",".join("?" * len(ids))
        return {r["id"]: r for r in db.execute(f"SELECT id, word, fold, pos, lemma, common, gloss FROM entries WHERE id IN ({marks})", list(ids))}

    def _alike(self, db, q, most=8):
        """Terms that look like q: by shared trigrams, then by edit distance. → [(term, distance)]"""
        if len(q) < 3:
            return []
        grams = list(dict.fromkeys(q[i:i + 3] for i in range(len(q) - 2)))
        match = " OR ".join('"' + g.replace('"', '""') + '"' for g in grams)
        allowed = _allowed(len(q))
        try:
            rows = db.execute("SELECT term FROM alike WHERE alike MATCH ? AND length(term) BETWEEN ? AND ? ORDER BY rank LIMIT 600",
                              (match, len(q) - allowed, len(q) + allowed)).fetchall()
        except sqlite3.Error:
            return []
        terms = {r["term"] for r in rows}
        if len(q) <= 14:  # one slip away, by trying each: a short word's trigrams all break on a single swap
            abc = "abcdefghijklmnopqrstuvwxyz"
            cuts = [(q[:i], q[i:]) for i in range(len(q) + 1)]
            tries = {a + b[1:] for a, b in cuts if b} | {a + b[1] + b[0] + b[2:] for a, b in cuts if len(b) > 1} \
                | {a + c + b[1:] for a, b in cuts if b for c in abc} | {a + c + b for a, b in cuts for c in abc}
            tries = sorted(tries - {q})
            for i in range(0, len(tries), 400):
                part = tries[i:i + 400]
                terms.update(r[0] for r in db.execute(f"SELECT DISTINCT term FROM terms WHERE term IN ({','.join('?' * len(part))})", part))
        scored = []
        for t in terms:
            d = distance(q, t, allowed)
            if 0 < d <= allowed:
                scored.append((d, t[0] != q[0], abs(len(t) - len(q)), t))
        return [(t, d) for d, _, _, t in sorted(scored)[:most * 8]]  # nearest first; then the same first letter

    def search(self, query, limit=30):
        """→ {"results": [{id, word, pos, kind, article, gloss, via, matched}], "query"}: German words and forms first
        (exact, then starting with it), then by English meaning, then words that look alike (a typo, a guess)."""
        q = fold(query)
        out, seen = [], set()
        if not q or not self.db.exists():
            return {"query": query, "results": []}
        db = self._open()
        try:
            def add(ids, via, matched="", key=None):
                rows = self._rows(db, [i for i in dict.fromkeys(ids) if i not in seen])
                order = sorted(rows.values(), key=key or (lambda r: (-r["lemma"], -r["common"])))
                for r in order:
                    seen.add(r["id"])
                    out.append({"id": r["id"], "word": r["word"], "pos": r["pos"], "kind": POS.get(r["pos"], r["pos"]),
                                "gloss": r["gloss"], "via": via, "matched": matched if fold(matched) != r["fold"] else ""})

            german = re.sub(r"^(der|die|das|ein|eine|sich) (?=\S)", "", q)
            english = re.sub(r"^(to|the|a|an) (?=\S)", "", fold_english(query))
            def exactly(term, typed, word="word", form="form", most=99):
                hits = db.execute("SELECT id, kind FROM terms WHERE term = ? ORDER BY kind", (term,)).fetchall()
                heads = self._rows(db, [h["id"] for h in hits if h["kind"] == 0])
                # The word as typed first; then its forms and its other spellings (Hauser for Häuser), by how common.
                same = [i for i, r in heads.items() if typed.casefold().endswith(r["word"].casefold())]
                add(same, word)
                rest = self._rows(db, [h["id"] for h in hits if h["id"] not in seen])
                ids = sorted(rest, key=lambda i: -rest[i]["common"])[:max(0, most - len(same))]
                before = len(out)
                add(ids, form, typed, key=lambda r: -r["common"])
                for r in out[before:]:
                    if r["id"] in heads:
                        r["via"], r["matched"] = word, ""

            for term in dict.fromkeys([q, german]):
                exactly(term, re.sub(r"\s+", " ", query.strip()))
            exact = len(out)
            # English: every word of the query in the meanings; a meaning that is just the query comes first.
            words = re.findall(r"\w+", english)
            if words:
                match = " ".join('"' + w + '"' for w in words[:-1]) + (" " if len(words) > 1 else "") + '"' + words[-1] + '"' + ("*" if len(words[-1]) >= 3 and not exact else "")
                try:
                    ids = [r[0] for r in db.execute("SELECT rowid FROM english WHERE english MATCH ? ORDER BY rank LIMIT 300", (match,))]
                except sqlite3.Error:
                    ids = []
                rows = self._rows(db, ids)

                def weight(r):
                    parts = [re.sub(r"^(to|the|a|an) ", "", re.sub(r"\s*\([^)]*\)", "", p).strip().lower()) for p in re.split(r"[;,›]", r["gloss"])]
                    where = next((n for n, p in enumerate(parts) if p == english or (p.startswith(english + " ") and len(p.split()) <= len(words) + 2)), 99)
                    return (0 if where < 3 else 1 if where < 99 else 2, -r["common"] + 0.3 * where)

                ranked = sorted(rows.values(), key=weight)
                strong = [r["id"] for r in ranked if weight(r)[0] < 2][:12]
                add(strong, "english", key=weight)
                loose = [i for i in ids if i in rows and weight(rows[i])[0] == 2][:6]  # (as the index ranks them)
            else:
                strong, loose = [], []
            if len(german) >= 2:
                hits = db.execute("""SELECT t.id FROM terms t JOIN entries e ON e.id = t.id WHERE t.term >= ? AND t.term < ? AND t.kind = 0
                                     ORDER BY length(t.term), e.common DESC LIMIT 12""", (german, german + "￿")).fetchall()
                add([h["id"] for h in hits], "starts")
            parts = 0
            if not exact and not strong and " " in german:  # a phrase we don't have: its words, one by one
                typed, ws = re.sub(r"[^\w\s-]", " ", re.sub(r"[’'`´]", "", query)).split(), german.split(" ")
                skip = len(typed) - len(ws)  # (a leading der/ein/sich was dropped from german)
                for n, w in enumerate(ws[:6]):
                    exactly(w, typed[skip + n] if skip >= 0 else w, "part", "part", 2)
                parts = len(out)
            order = {i: n for n, i in enumerate(loose)}
            add(loose, "english", key=lambda r: order[r["id"]])
            if not exact and not parts:
                # Misspelled, or half remembered: the nearest words. With English hits already, only the very near.
                near = self._alike(db, german)
                best = near[0][1] if near else 0
                reach = 1 if strong else best + 1 if len(german) >= 8 else best
                behind = {}  # each near term's entries, the commonest first: of equally near words, the usual one wins
                for term, d in [(t, d) for t, d in near if d <= reach]:
                    behind[term] = (d, db.execute("SELECT t.id, e.common FROM terms t JOIN entries e ON e.id = t.id WHERE t.term = ? "
                                                  "ORDER BY e.common DESC LIMIT 3", (term,)).fetchall())
                near = sorted((t for t in behind if behind[t][1]), key=lambda t: (behind[t][0], _squeeze(t) != _squeeze(german), t[0] != german[0], -behind[t][1][0]["common"]))
                for term in near[:3 if strong else 8]:
                    hits = behind[term][1]
                    before = len(out)
                    add([h["id"] for h in hits], "alike", key=lambda r: -r["common"])
                    for r in out[before:]:
                        if fold(r["word"]) != term:
                            r["matched"] = term
            ids = [r["id"] for r in out[:limit]]
            arts = {}
            for r in db.execute(f"SELECT id, data FROM entries WHERE pos IN ('noun','name') AND id IN ({','.join('?' * len(ids))})", ids):
                g = _unpack(r["data"]).get("g") or []
                arts[r["id"]] = " / ".join(GENDERS[x] for x in g)
            for r in out:
                r["article"] = arts.get(r["id"], "")
            return {"query": query, "results": out[:limit]}
        finally:
            db.close()

    def word(self, word):
        """Every entry spelled like word (sein the verb, sein the determiner), the commonest kinds first."""
        if not self.db.exists():
            return []
        db = self._open()
        try:
            key = fold(word)  # (nothing but punctuation folds to "": only that very spelling then, "@" for "@")
            rows = db.execute("SELECT id, word, pos, common, data FROM entries WHERE " + ("fold = ?" if key else "word = ? AND word != ''"),
                              (key or str(word or "").strip(),)).fetchall()
            same = [r for r in rows if r["word"] == word] or [r for r in rows if r["word"].lower() == word.lower()] or rows
            rank = {p: i for i, p in enumerate(POS_ORDER)}
            same.sort(key=lambda r: (-r["common"], rank.get(r["pos"], 99)))
            others = sorted({r["word"] for r in rows if r not in same})
            return [{**present(_unpack(r["data"])), "id": r["id"], "also": others} for r in same]
        finally:
            db.close()

    def known(self, words):
        """Which of words are German as spelled, umlauts and all (a headword or one of its forms): the ones a learner can't
        have merely misspelled. Case is free. None without the dictionary: nothing can be said then."""
        if not self.db.exists():
            return None
        try:
            db = self._open()
        except sqlite3.Error:
            return None
        try:
            out = []
            for w in dict.fromkeys(str(x or "").strip() for x in words):
                key, cf = fold(w), w.casefold()
                if not key or " " in key:
                    continue
                ids = [r[0] for r in db.execute("SELECT id FROM terms WHERE term = ? LIMIT 40", (key,))]
                rows = db.execute(f"SELECT word, data FROM entries WHERE id IN ({','.join('?' * len(ids))})", ids).fetchall() if ids else []
                if any(r["word"].casefold() == cf or any(cf in (f[0].casefold(), f[0].casefold().removeprefix("am ")) for f in _unpack(r["data"]).get("f") or [])
                       for r in rows):
                    out.append(w)
            return out
        except sqlite3.Error:  # (an unreadable file is no dictionary)
            return None
        finally:
            db.close()

    def entry(self, i):
        if not self.db.exists():
            return None
        db = self._open()
        try:
            r = db.execute("SELECT id, data FROM entries WHERE id = ?", (i,)).fetchone()
            return {**present(_unpack(r["data"])), "id": r["id"]} if r else None
        finally:
            db.close()

    def handle(self, method, path, query):
        """The app's routes: GET dict (status), dict/search?q=, dict/word?w=, dict/known?w=a,b; POST dict/setup."""
        if method == "POST":
            return (200, self.setup()) if path == "dict/setup" else (404, {"error": "Not found"})
        if path == "dict":
            return 200, self.status()
        if path == "dict/search":
            return 200, self.search((query.get("q") or "")[:80])
        if path == "dict/word":
            w = (query.get("w") or "")[:80]
            return 200, {"word": w, "entries": self.word(w)}
        if path == "dict/known":
            return 200, {"known": self.known([w[:80] for w in (query.get("w") or "").split(",")[:12]])}
        return 404, {"error": "Not found"}


if __name__ == "__main__":
    d = Dictionary()
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "build":
        last = [""]

        def show(state, progress):
            line = f"{state} {int(progress * 100)}%"
            if line != last[0]:
                last[0] = line
                print("\r" + line + "   ", end="", flush=True)
        d.setup(wait=True, keep="--keep" in sys.argv, say=show)
        st = d.status()
        print("\r" + (f"ready: {st['entries']} entries in {d.db}" if st["state"] == "ready" else f"failed: {st.get('error')}"))
        sys.exit(0 if st["state"] == "ready" else 1)
    elif cmd == "find" and len(sys.argv) > 2:
        for r in d.search(" ".join(sys.argv[2:]))["results"]:
            print(f"{r['via']:8} {(r['article'] + ' ' if r['article'] else '') + r['word']:28} {r['kind']:12} {r['gloss'][:70]}" + (f"   [{r['matched']}]" if r["matched"] else ""))
    else:
        print(__doc__)
