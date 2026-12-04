"""Check the exam practice sets in language/content/exams/<level>.json: a guide and two Lesen and two Hören sets per level.

  python3 language/tools/check_exams.py            # every level
  python3 language/tools/check_exams.py A1

A level: {level, guide (Markdown), sets}. A set: {id, part: lesen|hoeren|sprachbausteine, title, minutes, tasks: [{title,
instructions, text | lines, questions}]}. A Lesen task has `text` (Markdown, what's on the page), and so does a Sprachbausteine
task (telc's language-elements part, its gaps numbered in the text). A Hören task has `lines` [{who?, de}] (read aloud, the
transcript shown only after).
A question: {prompt, options (2-4), answer (0-based index), explain}.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "content" / "exams"
LEVELS = ("A1", "A2", "B1", "B2", "C1")
MINUTES = {"A1": 15, "A2": 20, "B1": 25, "B2": 30, "C1": 35}  # the least a set should take
PARTS = ("lesen", "hoeren", "sprachbausteine")
TEXT_PARTS = ("lesen", "sprachbausteine")  # the task is a text on the page


def check_set(s, L, seen, out):
    where = f"{L}/{s.get('id')}"
    if not s.get("id") or s["id"] in seen:
        out.append(f"{where}: id missing or repeated")
    seen.add(s.get("id"))
    if s.get("part") not in PARTS:
        out.append(f"{where}: part is lesen, hoeren or sprachbausteine")
    if not s.get("title"):
        out.append(f"{where}: no title")
    if not isinstance(s.get("minutes"), int) or s["minutes"] < MINUTES[L]:
        out.append(f"{where}: minutes, at least {MINUTES[L]}")
    tasks = s.get("tasks") or []
    if len(tasks) < 2:
        out.append(f"{where}: 2+ tasks (the exam's parts)")
    total = 0
    for i, t in enumerate(tasks):
        at = f"{where} task {i}"
        if not t.get("title") or not t.get("instructions"):
            out.append(f"{at}: title and instructions")
        if s.get("part") in TEXT_PARTS and not (isinstance(t.get("text"), str) and t["text"].strip()):
            out.append(f"{at}: {s['part']} needs text")
        if s.get("part") == "hoeren":
            lines = t.get("lines")
            if not (isinstance(lines, list) and len(lines) >= 2 and all(isinstance(x.get("de"), str) and x["de"].strip() for x in lines)):
                out.append(f"{at}: Hören needs lines (2+, each with de)")
        qs = t.get("questions") or []
        if not qs:
            out.append(f"{at}: no questions")
        total += len(qs)
        for j, q in enumerate(qs):
            opts = q.get("options")
            if not q.get("prompt") or not q.get("explain"):
                out.append(f"{at} q{j}: prompt and explain")
            if not (isinstance(opts, list) and 2 <= len(opts) <= 4 and all(isinstance(o, str) and o for o in opts)):
                out.append(f"{at} q{j}: 2-4 options")
            elif not (isinstance(q.get("answer"), int) and 0 <= q["answer"] < len(opts)):
                out.append(f"{at} q{j}: answer must index options")
    if total < 10:
        out.append(f"{where}: {total} questions, want 10+")


def check_level(L):
    out, path = [], ROOT / f"{L}.json"
    if not path.exists():
        return [f"{L}: no file"]
    d = json.loads(path.read_text(encoding="utf-8"))
    if d.get("level") != L:
        out.append(f"{L}: level field")
    if not (isinstance(d.get("guide"), str) and d["guide"].strip()):
        out.append(f"{L}: guide, a non-empty string")
    sets, seen = d.get("sets") or [], set()
    for part in ("lesen", "hoeren"):
        if sum(s.get("part") == part for s in sets) != 2:
            out.append(f"{L}: want 2 {part} sets")
    for s in sets:
        check_set(s, L, seen, out)
    return out


def main(args):
    out = [p for L in (args or LEVELS) for p in check_level(L)]
    print("\n".join(out))
    print(f"{len(args or LEVELS)} levels, {len(out)} problems")
    return 1 if out else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
