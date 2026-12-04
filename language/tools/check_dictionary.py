"""Check the offline dictionary (language/app/dictionary.py) on a small sample of Wiktionary's entries
(tools/fixtures/dictionary.jsonl): the one-time setup (download, build, clean-up), finding a word by itself, by one of
its forms, by its English meaning and by a misspelling, the tables an entry shows, and the app's routes.

  python3 language/tools/check_dictionary.py

Nothing outside a temporary folder is written, and nothing is downloaded. Prints each failed check and exits 1 if any.
"""

import gzip
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "app"))

import dictionary as D  # noqa: E402

FAILED = []


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        FAILED.append(what)


def main():
    tmp = Path(tempfile.mkdtemp(prefix="dict-check-"))
    try:
        run(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{len(FAILED)} failed" if FAILED else "\nAll dictionary checks passed.")
    sys.exit(1 if FAILED else 0)


def run(tmp):
    # -- the small pieces --
    check(D.fold("Straße") == D.fold("STRASSE") == "strasse", "fold: ß and ss are one spelling")
    check(D.fold("fuenf") == D.fold("fünf") == D.fold("funf"), "fold: ue, ü and u are one spelling")
    check(D.distance("banhof", "bahnhof") == 1 and D.distance("shcon", "schon") == 1, "distance: a missing letter and a swap are one edit")
    check(D.distance("haus", "schmetterling", 2) > 2, "distance: stops counting past the limit")

    # -- setup: nothing yet → "download" (a local file) → built, the download removed --
    src = tmp / "source.jsonl.gz"
    with open(HERE / "fixtures" / "dictionary.jsonl", "rb") as f, gzip.open(src, "wb") as g:
        shutil.copyfileobj(f, g)
    folder = tmp / "dict"
    d = D.Dictionary(folder, url=src.as_uri())
    st = d.status()
    check(st["state"] == "missing" and not st["outdated"] and not st["error"], "status: missing before setup")
    check(d.search("gehen")["results"] == [] and d.word("gehen") == [], "search and word answer empty before setup")
    seen = []
    d.setup(wait=True, say=lambda state, p: seen.append(state))
    st = d.status()
    check(st["state"] == "ready" and st["entries"] > 10, f"setup: builds the dictionary ({st.get('entries')} entries)")
    check("downloading" in seen and "building" in seen, "setup: reports downloading, then building")
    check(sorted(p.name for p in folder.iterdir()) == ["dict.db"], "setup: leaves only dict.db behind")

    bad = D.Dictionary(tmp / "none", url=(tmp / "nothing.gz").as_uri())
    bad.setup(wait=True)
    st = bad.status()
    check(st["state"] == "missing" and st["error"], "setup: a failed download is reported, not raised")
    junk = tmp / "junk.gz"
    junk.write_bytes(b"<html>not the dictionary</html>")
    bad = D.Dictionary(tmp / "junk", url=junk.as_uri())
    bad.setup(wait=True)
    check(bad.status()["error"] and not (tmp / "junk").exists() or not list((tmp / "junk").iterdir()), "setup: a download that isn't the dictionary is thrown away, with nothing half-built left")

    def top(q, n=1):
        return [r["word"] for r in d.search(q)["results"][:n]]

    def first(q):
        rs = d.search(q)["results"]
        return rs[0] if rs else {"word": "", "via": "", "matched": ""}

    # -- finding words --
    r = first("gehen")
    check(r["word"] == "gehen" and r["via"] == "word" and r["kind"] == "verb", "search: a headword finds itself")
    r = first("ging")
    check(r["word"] == "gehen" and r["via"] == "form" and r["matched"] == "ging", "search: ging → gehen, as a form")
    check(first("gieng")["word"] == "gehen", "search: an old spelling of a form still reaches its verb (gieng → ging → gehen)")
    r = first("Häuser")
    check(r["word"] == "Haus" and r.get("article") == "das", "search: Häuser → das Haus, ahead of the name Hauser")
    check(first("besseren")["word"] == "gut", "search: besseren → gut")
    check(first("angerufen")["word"] == "anrufen", "search: angerufen → anrufen")
    check(first("wollte")["word"] == "wollen", "search: wollte → wollen")
    check(first("Strasse")["word"] == "Straße" and first("fuenf")["word"] == "fünf", "search: ss for ß and ue for ü")
    check(first("HAUS")["word"] == "Haus", "search: capitals don't matter")
    check("Bahnhof" in top("train station", 2), "search: English finds the German (train station → Bahnhof)")
    check("Schmetterling" in top("butterfly", 2), "search: butterfly → Schmetterling")
    for wrong, right in (("Banhof", "Bahnhof"), ("schmeterling", "Schmetterling"), ("kafee", "Kaffee"), ("shcön", "schön")):
        r = first(wrong)
        check(r["word"] == right and r["via"] == "alike", f"search: a misspelling finds the word ({wrong} → {right})")
    parts = d.search("das Haus ist schön")["results"]
    check({"Haus", "schön"} <= {r["word"] for r in parts}, "search: a phrase finds its words")
    check(d.search("")["results"] == [] and d.search("   ")["results"] == [] and d.search("xqzvw")["results"] == [], "search: nothing typed, or nonsense, finds nothing")
    check(all(isinstance(d.search(q)["results"], list) for q in ('"', "a*", "(", "NEAR", "a AND", "'--", "%", "-")), "search: punctuation and search operators are just text")

    # -- an entry --
    es = d.word("gehen")
    e = es[0] if es else {}
    check(e.get("pos") == "verb" and e.get("senses") and e["senses"][0]["gloss"], "word: gehen has meanings")
    cells = [c for t in e.get("tables", []) for row in t["rows"] for c in row]
    check(any("gehe" == c or c.endswith(" gehe") for c in cells) and any("ging" in c for c in cells) and any("gegangen" in c for c in cells),
          "word: gehen's tables hold gehe, ging and gegangen")
    check(any("Präsens" in t["head"] for t in e.get("tables", [])), "word: the conjugation is headed by tense")
    es = d.word("Haus")
    e = es[0] if es else {}
    cells = [c for t in e.get("tables", []) for row in t["rows"] for c in row]
    check(e.get("article") == "das" and "des Hauses" in " | ".join(cells) and any("Häuser" in c for c in cells), "word: Haus has its article and its cases")
    check(len(es) > 1 or e.get("also"), "word: the other entries or spellings of a word come along (Haus the name, haus)")
    es = d.word("gut")
    check(es and es[0]["pos"] == "adj" and any("besser" in str(v) for v in es[0]["main"].values()), "word: gut is the adjective first, with besser")
    check(d.word("gibtsnicht") == [], "word: an unknown word has no entries")
    check(d.word("") == [] and d.word("?") == [] and d.word("...") == [], "word: nothing, or only punctuation, has no entries")
    check(D.fold_english("Blue") == "blue" and D.fold_english("to rescue!") == "to rescue", "English keeps its ue (blue is not blu)")
    long = d.search("das Haus war schön und besser, glaube ich")["results"]
    named = {r["word"]: r["matched"] for r in long}
    check({"Haus", "schön", "gut"} <= set(named) and named["gut"] == "besser" and not named["Haus"],
          "search: in a long sentence each word is named by its own typed word")
    es = d.word("gehen")
    check(es and es[0]["main"].get("Past") == "ging", "word: gehen's past is ging alone (not the Konjunktiv)")

    # -- the routes --
    code, body = d.handle("GET", "dict", {})
    check(code == 200 and body["state"] == "ready", "GET dict → the status")
    code, body = d.handle("GET", "dict/search", {"q": "ging"})
    check(code == 200 and body["results"][0]["word"] == "gehen", "GET dict/search?q=")
    code, body = d.handle("GET", "dict/word", {"w": "Bahnhof"})
    check(code == 200 and body["word"] == "Bahnhof" and body["entries"][0]["article"] == "der", "GET dict/word?w=")
    code, body = d.handle("GET", "dict/known", {"w": "ging,bahnhof,Banhof,Bahnhöfe,Bahnhoefe,"})
    check(code == 200 and body["known"] == ["ging", "bahnhof", "Bahnhöfe"], f"GET dict/known?w= → the real words as spelled, umlauts and all ({body.get('known')})")
    check(d.handle("GET", "dict/nothing", {})[0] == 404 and d.handle("POST", "dict/nothing", {})[0] == 404, "unknown routes → 404")

    # -- an older build is asked to be rebuilt --
    import sqlite3
    db = sqlite3.connect(str(folder / "dict.db"))
    db.execute("UPDATE meta SET v = '0' WHERE k = 'schema'")
    db.commit()
    db.close()
    st = D.Dictionary(folder).status()
    check(st["state"] == "missing" and st["outdated"], "status: a build from an older version reads as outdated")


if __name__ == "__main__":
    main()
