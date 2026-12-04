"""Check the cheat sheets (schema in language/content/sheets/README.md): the level sheets (sheets/<level>.json) and the
topic sheets (sheets/topics/<id>.json). The shape of every block, that each cited unit and grammar point exists (so
"#/de/grammar/<unit>/<id>" resolves), that a level's sheet covers every unit of its level, no empty cells, balanced
highlight markers, and that a sheet fits its page budget. A topic sheet's blocks may cite no unit or point (a block of
phrases or words), and it covers no level.

  python3 language/tools/check_sheets.py
"""

import copy
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONTENT = HERE.parent / "content"
SHEETS = CONTENT / "sheets"
TOPICS = SHEETS / "topics"
LEVELS = ("A1", "A2", "B1", "B2", "C1")
PAGES = {"A1": 1, "A2": 1, "B1": 1, "B2": 2, "C1": 2}  # the most a level's sheet may take
TOPIC_PAGES = 2  # the most a topic sheet may take
PARTS = ("lesen", "hoeren", "sprechen", "schreiben", "sprachbausteine")  # an exam part a topic sheet is for (path.js links it)
LINES_PER_PAGE = 120  # estimated lines (layout_lines) one A4 page holds printed in two columns at about 9pt
PHRASE_CHARS = 64  # a phrase and its English longer than this wrap onto a second printed line
ID = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
LEVEL_ID = re.compile(r"^[a-z]\d$")  # a level's own address (#/de/grammar/sheets/b1): no topic sheet may take one
ID_MAX = 60  # a sheet's or block's id, as sheet_practice's routes take them (SHEET_ID, BLOCK_ID)
COMMON = {"id", "type", "title", "subtitle", "units", "points", "note"}
TYPES = {  # type: (required keys, optional keys)
    "table": ({"head", "rows"}, {"rowhead"}),
    "conjugation": ({"persons", "verbs"}, set()),
    "positions": ({"head", "rows"}, set()),
    "patterns": ({"rows"}, set()),
    "scale": ({"top", "bottom", "steps"}, set()),
    "contrast": ({"sides"}, set()),
    "timeline": ({"steps"}, set()),
    "rules": ({"items"}, set()),
    "phrases": ({"rows"}, set()),
}

FAILED = []


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        FAILED.append(what)


def course():
    """({unit id: level}, {"<unit>/<grammar id>"}) from the syllabus and the units, the data GET /api/de/grammar serves."""
    syllabus = json.loads((CONTENT / "syllabus.json").read_text())
    levels = {u["id"]: u["level"] for u in syllabus["units"]}
    points = set()
    for uid in levels:
        unit = json.loads((CONTENT / "units" / f"{uid}.json").read_text())
        points.update(f"{uid}/{g['id']}" for g in unit.get("grammar") or [])
    return levels, points


def marker_problems(text):
    """Why a string's markup is wrong: **…** (highlight) and ~~…~~ (wrong form) must pair up, hold text, and be the
    only markup (a lone * or ~ is a typo, or Markdown the renderer doesn't speak)."""
    out = []
    rest = text
    for mark, name in (("**", "highlight"), ("~~", "strike")):
        if rest.count(mark) % 2:
            out.append(f"unbalanced {mark} ({name})")
            continue
        q = re.escape(mark)
        if any(not inner.strip() for inner in re.findall(q + r"(.*?)" + q, rest)):
            out.append(f"empty {mark}{mark}")
        rest = re.sub(q + r".*?" + q, "", rest)
    if "*" in rest or "~" in rest:
        out.append("a stray * or ~")
    return out


def strings(node, path):
    """(path, string) for every string under node."""
    if isinstance(node, str):
        yield path, node
    elif isinstance(node, list):
        for i, x in enumerate(node):
            yield from strings(x, f"{path}[{i}]")
    elif isinstance(node, dict):
        for k, x in node.items():
            yield from strings(x, f"{path}.{k}")


def need(obj, keys, where, opt=()):
    """Problems with a dict's keys: missing required ones, unknown ones."""
    if not isinstance(obj, dict):
        return [f"{where}: not an object"]
    out = [f"{where}: no {k}" for k in sorted(set(keys) - obj.keys())]
    out += [f"{where}: unknown key {k}" for k in sorted(obj.keys() - set(keys) - set(opt))]
    return out


def is_list(x, lo=1, hi=99):
    return isinstance(x, list) and lo <= len(x) <= hi


def block_problems(b, where, topic=False):
    """Problems with a block's shape. topic: on a topic sheet, where units and points may be left out."""
    out = []
    t = b.get("type") if isinstance(b, dict) else None
    if t not in TYPES:
        return [f"{where}: unknown type {t!r}"]
    req, opt = TYPES[t]
    links = {"units", "points"}
    out += need(b, req | {"id", "type", "title", "subtitle"} | (set() if topic else links), where, opt | {"note"} | links)
    if out:
        return out
    if t in ("table", "positions"):
        head, rows = b["head"], b["rows"]
        if not is_list(head, 2, 6):
            out.append(f"{where}: head needs 2-6 columns")
        elif not is_list(rows, 1, 12):
            out.append(f"{where}: rows needs 1-12 rows")
        for i, r in enumerate(rows if isinstance(rows, list) else []):
            cells = r if t == "table" else (r.get("cells") if isinstance(r, dict) else None)
            if t == "positions":
                out += need(r, {"label", "cells"}, f"{where}.rows[{i}]")
            if not isinstance(cells, list) or len(cells) != len(head):
                out.append(f"{where}.rows[{i}]: {len(cells) if isinstance(cells, list) else 'no'} cells for {len(head)} columns")
        if "rowhead" in b and not isinstance(b["rowhead"], bool):
            out.append(f"{where}: rowhead must be true or false")
    elif t == "conjugation":
        persons, verbs = b["persons"], b["verbs"]
        if not is_list(persons, 2, 8):
            out.append(f"{where}: persons needs 2-8 entries")
        if not is_list(verbs, 1, 6):
            out.append(f"{where}: verbs needs 1-6 verbs")
        for i, v in enumerate(verbs if isinstance(verbs, list) else []):
            out += need(v, {"inf", "forms"}, f"{where}.verbs[{i}]", {"en"})
            if isinstance(v, dict) and (not isinstance(v.get("forms"), list) or len(v["forms"]) != len(persons)):
                out.append(f"{where}.verbs[{i}]: forms must match the {len(persons)} persons")
    elif t == "patterns":
        if not is_list(b["rows"], 2, 8):
            out.append(f"{where}: rows needs 2-8 patterns")
        for i, r in enumerate(b["rows"] if isinstance(b["rows"], list) else []):
            out += need(r, {"pattern", "example", "en"}, f"{where}.rows[{i}]", {"label"})
    elif t == "scale":
        if not is_list(b["steps"], 3, 8):
            out.append(f"{where}: steps needs 3-8 steps")
        for i, s in enumerate(b["steps"] if isinstance(b["steps"], list) else []):
            out += need(s, {"word", "en"}, f"{where}.steps[{i}]", {"example"})
    elif t == "contrast":
        if not is_list(b["sides"], 2, 2):
            out.append(f"{where}: sides needs exactly 2 sides")
        for i, s in enumerate(b["sides"] if isinstance(b["sides"], list) else []):
            out += need(s, {"label", "rule", "examples"}, f"{where}.sides[{i}]")
            if isinstance(s, dict) and not is_list(s.get("examples"), 1, 5):
                out.append(f"{where}.sides[{i}]: examples needs 1-5 sentences")
    elif t == "timeline":
        if not is_list(b["steps"], 2, 6):
            out.append(f"{where}: steps needs 2-6 steps")
        for i, s in enumerate(b["steps"] if isinstance(b["steps"], list) else []):
            out += need(s, {"label", "form", "example", "en"}, f"{where}.steps[{i}]")
    elif t == "rules":
        if not is_list(b["items"], 2, 8):
            out.append(f"{where}: items needs 2-8 rules")
    elif t == "phrases":
        if not is_list(b["rows"], 2, 12):
            out.append(f"{where}: rows needs 2-12 phrases")
        for i, r in enumerate(b["rows"] if isinstance(b["rows"], list) else []):
            out += need(r, {"de", "en"}, f"{where}.rows[{i}]")
    return out


def plain(s):
    return str(s).replace("**", "").replace("~~", "")


def layout_lines(b):
    """A rough count of printed lines: the title, the note, and one line per row (two for a pattern or a timeline
    step, which print an example under the structure; two for a phrase that's long with its English)."""
    t, n = b["type"], 1 + (1 if b.get("note") else 0)
    n += {"table": lambda: len(b["rows"]) + 1, "positions": lambda: len(b["rows"]) + 1,
          "conjugation": lambda: len(b["persons"]) + 1, "patterns": lambda: 2 * len(b["rows"]),
          "scale": lambda: len(b["steps"]), "contrast": lambda: 1 + max(len(s["examples"]) for s in b["sides"]),
          "timeline": lambda: 2 * len(b["steps"]), "rules": lambda: len(b["items"]),
          "phrases": lambda: sum(1 + (len(plain(r["de"])) + len(r["en"]) > PHRASE_CHARS) for r in b["rows"])}[t]()
    return n


def blocks_problems(blocks, level, name, units, points, topic=False):
    """(problems, units cited) for a sheet's blocks. level: the sheet's level (no unit above it); name: how problems
    name the sheet."""
    out, seen, cited = [], set(), set()
    rank = {lvl: i for i, lvl in enumerate(LEVELS)}
    lo = 0 if topic else 1
    for i, b in enumerate(blocks):
        where = f"{name} block {i} ({b.get('id') if isinstance(b, dict) else '?'})"
        p = block_problems(b, where, topic)
        out += p
        if p:
            continue
        if not isinstance(b["id"], str) or not ID.fullmatch(b["id"]) or len(b["id"]) > ID_MAX:
            out.append(f"{where}: id must be kebab-case, at most {ID_MAX} characters")
        if b["id"] in seen:
            out.append(f"{where}: id used twice")
        seen.add(b["id"])
        bu, bp = b.get("units", []), b.get("points", [])
        if not is_list(bu, lo, 8) or not is_list(bp, lo, 8):
            out.append(f"{where}: needs {lo}-8 units and {lo}-8 points")
            continue
        for u in bu:
            if u not in units:
                out.append(f"{where}: no unit {u}")
            elif rank[units[u]] > rank[level]:
                out.append(f"{where}: unit {u} is {units[u]}, above {level}")
        cited.update(bu)
        if len(set(bp)) != len(bp):
            out.append(f"{where}: a point listed twice")
        for pt in bp:
            if pt not in points:
                out.append(f"{where}: no grammar point {pt} (#/de/grammar/{pt} would not resolve)")
            elif pt.split("/")[0] not in bu:
                out.append(f"{where}: point {pt} is from a unit the block doesn't cite")
        corner = "head[0]" if b["type"] == "table" and b.get("rowhead", True) else None
        for path, s in strings({k: v for k, v in b.items() if k not in ("id", "type", "units", "points")}, where):
            if not s.strip() and not path.endswith(f".{corner}"):
                out.append(f"{path}: empty")
            out += [f"{path}: {m}: {s!r}" for m in marker_problems(s)]
    return out, cited


def budget_problems(sheet, name, topic=False):
    lines = sum(layout_lines(b) for b in sheet["blocks"] if isinstance(b, dict) and not block_problems(b, "", topic))
    if isinstance(sheet["pages"], int) and lines > LINES_PER_PAGE * sheet["pages"]:
        return [f"{name}: about {lines} lines, more than {sheet['pages']} page(s) hold ({LINES_PER_PAGE} each)"]
    return []


def sheet_problems(sheet, level, units, points):
    """Every problem with one level's sheet (an empty list: it's good)."""
    out = need(sheet, {"level", "title", "subtitle", "pages", "blocks"}, level)
    if out:
        return out
    if sheet["level"] != level:
        out.append(f"{level}: level says {sheet['level']!r}")
    if not isinstance(sheet["pages"], int) or not 1 <= sheet["pages"] <= PAGES[level]:
        out.append(f"{level}: pages must be 1-{PAGES[level]}")
    blocks = sheet["blocks"]
    if not is_list(blocks, 8, 14):
        return out + [f"{level}: 8-14 blocks, not {len(blocks) if isinstance(blocks, list) else 'none'}"]
    p, cited = blocks_problems(blocks, level, level, units, points)
    out += p
    missing = sorted(u for u, lvl in units.items() if lvl == level and u not in cited)
    if missing:
        out.append(f"{level}: no block cites {', '.join(missing)}")
    return out + budget_problems(sheet, level)


def topic_problems(sheet, sid, units, points):
    """Every problem with one topic sheet (sid: its file's name): like a level's sheet, but its level is the one it's
    for, it needn't cover a level, it may take 1-2 pages and 2-14 blocks, and a block may cite no unit or point."""
    out = need(sheet, {"id", "level", "title", "subtitle", "pages", "blocks"}, sid, {"part"})
    if out:
        return out
    if sheet["id"] != sid:
        out.append(f"{sid}: id says {sheet['id']!r}, not the file's name")
    # (nor start like one, "b1-…": a block's practice file is <sheet>-<block>.json, and b1 + redemittel-meinung is
    # the file of b1-redemittel + meinung)
    if not isinstance(sid, str) or not ID.fullmatch(sid) or LEVEL_ID.match(sid) or re.match(r"[a-z]\d-", sid) or len(sid) > ID_MAX:
        out.append(f"{sid}: the id must be kebab-case, at most {ID_MAX} characters, and not a level's (a1 … c1) or start with one (b1-…)")
    if sheet["level"] not in LEVELS:
        return out + [f"{sid}: level must be one of {', '.join(LEVELS)}"]
    if not isinstance(sheet["pages"], int) or not 1 <= sheet["pages"] <= TOPIC_PAGES:
        out.append(f"{sid}: pages must be 1-{TOPIC_PAGES}")
    if "part" in sheet and sheet["part"] not in PARTS:
        out.append(f"{sid}: part must be one of {', '.join(PARTS)}")
    for k in ("title", "subtitle"):
        if not isinstance(sheet[k], str) or not sheet[k].strip():
            out.append(f"{sid}: {k} is empty")
    blocks = sheet["blocks"]
    if not is_list(blocks, 2, 14):
        return out + [f"{sid}: 2-14 blocks, not {len(blocks) if isinstance(blocks, list) else 'none'}"]
    out += blocks_problems(blocks, sheet["level"], sid, units, points, topic=True)[0]
    return out + budget_problems(sheet, sid, topic=True)


def bank_problems(sheets):
    """Two blocks whose practice questions would share a file (sheet_practice: <sheet>-<block>.json, both kebab-case):
    {sheet id: sheet} of every sheet, level and topic."""
    owner, out = {}, []
    for sid, sheet in sheets.items():
        for b in sheet.get("blocks") or [] if isinstance(sheet, dict) else []:
            if isinstance(b, dict) and isinstance(b.get("id"), str):
                name = f"{sid.lower()}-{b['id']}"
                if name in owner and owner[name] != (sid, b["id"]):
                    out.append(f"{sid} block {b['id']}: its practice file {name}.json is also {owner[name][0]} block {owner[name][1]}'s")
                owner.setdefault(name, (sid, b["id"]))
    return out


def check_rules(units, points, good):
    """The checker refuses what it should, on copies of a good sheet."""
    def why(change):
        s = copy.deepcopy(good)
        change(s)
        return sheet_problems(s, "A1", units, points)
    first = next(i for i, b in enumerate(good["blocks"]) if b["type"] == "table")
    check(why(lambda s: None) == [], "the A1 sheet passes as it is")
    check(any("no grammar point" in p for p in why(lambda s: s["blocks"][0]["points"].append("a1-01/nope"))), "a point that doesn't exist is refused")
    check(any("unbalanced **" in p for p in why(lambda s: s["blocks"][first]["rows"][0].__setitem__(1, "**der Tisch"))), "an unbalanced ** is refused")
    check(any("unbalanced ~~" in p for p in why(lambda s: s["blocks"][0].__setitem__("note", "~~x"))), "an unbalanced ~~ is refused")
    check(any("stray" in p for p in why(lambda s: s["blocks"][0].__setitem__("note", "*Ich* bin"))), "Markdown italics are refused")
    check(any("empty" in p for p in why(lambda s: s["blocks"][first]["rows"][0].__setitem__(2, " "))), "an empty cell is refused")
    check(any("cells for" in p for p in why(lambda s: s["blocks"][first]["rows"][0].pop())), "a short row is refused")
    check(any("unknown type" in p for p in why(lambda s: s["blocks"][0].__setitem__("type", "chart"))), "an unknown block type is refused")
    check(any("no block cites" in p for p in why(lambda s: [b.__setitem__("units", [u for u in b["units"] if u != "a1-04"] or ["a1-01"]) for b in s["blocks"]])), "a sheet that skips a unit is refused")
    check(any("8-14 blocks" in p for p in why(lambda s: s.__setitem__("blocks", s["blocks"][:3]))), "too few blocks are refused")
    check(any("no points" in p for p in why(lambda s: s["blocks"][0].pop("points"))), "a level's block with no points is refused")


# A small topic sheet of its own for the self-tests (the real ones may change): a block of phrases with no grammar point,
# and a table linked to one.
TOPIC_SAMPLE = {
    "id": "probe", "level": "B1", "title": "Probe", "subtitle": "A test sheet", "pages": 1, "part": "sprechen",
    "blocks": [
        {"id": "vorschlaege", "type": "phrases", "title": "Vorschläge", "subtitle": "Suggesting",
         "rows": [{"de": "**Wie wäre es**, wenn …?", "en": "How about …?"}, {"de": "Wir **könnten** …", "en": "We could …"}]},
        {"id": "verben", "type": "table", "title": "Verben mit Präpositionen", "subtitle": "Verbs with prepositions",
         "units": ["a2-07"], "points": ["a2-07/verben-mit-praepositionen"], "head": ["Verb", "meaning"],
         "rows": [["warten **auf** + A", "wait for"]]},
    ]}


def check_topic_rules(units, points):
    """The checker takes a good topic sheet and refuses what it should, on copies of TOPIC_SAMPLE."""
    def why(change, sid="probe"):
        s = copy.deepcopy(TOPIC_SAMPLE)
        change(s)
        return topic_problems(s, sid, units, points)
    check(why(lambda s: None) == [], "a topic sheet with a block of phrases and no points passes")
    check(any("no grammar point" in p for p in why(lambda s: s["blocks"][1]["points"].append("a2-07/nope"))), "a topic block's point that doesn't exist is refused")
    check(any("doesn't cite" in p for p in why(lambda s: s["blocks"][1].__setitem__("units", []))), "a topic block's point without its unit is refused")
    check(any("above B1" in p for p in why(lambda s: s["blocks"][1]["units"].append("b2-01"))), "a unit above the topic sheet's level is refused")
    check(any("no en" in p for p in why(lambda s: s["blocks"][0]["rows"][0].pop("en"))), "a phrase with no English is refused")
    check(any("unbalanced **" in p for p in why(lambda s: s["blocks"][0]["rows"][1].__setitem__("de", "Wir **könnten …"))), "an unbalanced ** in a phrase is refused")
    check(any("not a level's" in p for p in why(lambda s: s.__setitem__("id", "b1"), sid="b1")), "a topic id that is a level's is refused")
    check(any("start with one" in p for p in why(lambda s: s.__setitem__("id", "b1-redemittel"), sid="b1-redemittel")), "… or starts like one (its practice files could be a level's)")
    check(any("at most 60" in p for p in why(lambda s: s.__setitem__("id", "x" * 61), sid="x" * 61)), "a topic id over 60 characters is refused (practice can't open it)")
    check(any("at most 60" in p for p in why(lambda s: s["blocks"][0].__setitem__("id", "y" * 61))), "… and a block id over 60")
    check(bank_problems({"b1": {"blocks": [{"id": "redemittel-meinung"}]}, "telc-b1": {"blocks": [{"id": "schreiben-brief"}]},
                         "telc-b1-schreiben": {"blocks": [{"id": "brief"}]}, "probe": TOPIC_SAMPLE}) != []
          and bank_problems({"probe": TOPIC_SAMPLE, "a1": {"blocks": [{"id": "vorschlaege"}]}}) == [],
          "two blocks whose practice files would be the same one are refused (and distinct ones pass)")
    check(any("not the file's name" in p for p in why(lambda s: s.__setitem__("id", "other"))), "an id that isn't the file's name is refused")
    check(any("part must be" in p for p in why(lambda s: s.__setitem__("part", "grammatik"))), "an unknown exam part is refused")
    check(any("2-14 blocks" in p for p in why(lambda s: s.__setitem__("blocks", s["blocks"][:1]))), "a topic sheet of one block is refused")
    long = {"de": "Ich würde gern wissen, ob man das auch online erledigen kann.", "en": "I'd like to know whether it can be done online."}
    check(any("more than 1 page" in p for p in why(lambda s: s.__setitem__("blocks", [{**s["blocks"][0], "id": f"b{i}", "rows": [long] * 12} for i in range(5)]))),
          "a topic sheet over its page budget is refused (a long phrase counts two lines)")


def main():
    units, points = course()
    sheets = {}
    for level in LEVELS:
        path = SHEETS / f"{level.lower()}.json"
        try:
            sheets[level] = json.loads(path.read_text())
        except (OSError, ValueError) as e:
            check(False, f"{path.name} reads as JSON ({e})")
            continue
        problems = sheet_problems(sheets[level], level, units, points)
        for p in problems:
            print("      " + p)
        n = len(sheets[level].get("blocks") or [])
        lines = sum(layout_lines(b) for b in sheets[level].get("blocks") or [] if not block_problems(b, ""))
        check(not problems, f"{level}: {n} blocks, about {lines} lines, {sheets[level].get('pages')} page(s)")
    extra = sorted(p.name for p in SHEETS.glob("*.json") if p.stem.upper() not in LEVELS)
    check(not extra, "no sheet for a level outside the course" + (f" ({', '.join(extra)})" if extra else ""))
    topics = {}
    for path in sorted(TOPICS.glob("*.json")):
        try:
            sheet = json.loads(path.read_text())
        except (OSError, ValueError) as e:
            check(False, f"topics/{path.name} reads as JSON ({e})")
            continue
        topics[path.stem] = sheet
        problems = topic_problems(sheet, path.stem, units, points)
        for p in problems:
            print("      " + p)
        blocks = sheet.get("blocks") if isinstance(sheet, dict) and isinstance(sheet.get("blocks"), list) else []
        lines = sum(layout_lines(b) for b in blocks if not block_problems(b, "", topic=True))
        check(not problems, f"topic {path.stem}: {len(blocks)} blocks, about {lines} lines, {sheet.get('pages') if isinstance(sheet, dict) else '?'} page(s)")
    banks = bank_problems({**{L.lower(): s for L, s in sheets.items()}, **topics})
    for p in banks:
        print("      " + p)
    check(not banks, "every block's practice questions have a file of their own")
    if "A1" in sheets:
        check_rules(units, points, sheets["A1"])
    check_topic_rules(units, points)
    print(f"\n{len(FAILED)} problem(s)")
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
