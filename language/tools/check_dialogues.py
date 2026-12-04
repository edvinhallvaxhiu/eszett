"""Check the guided dialogues (docs/DIALOGUES.md): every content/dialogues/<unit>.json passes the format's check, belongs to
a unit of the course, and keeps that unit's mission scene (title, opener).

Run: python3 language/tools/check_dialogues.py [unit …]
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent / "content"
sys.path.insert(0, str(HERE.parent / "app"))
import dialogues  # noqa: E402


def main():
    want = sys.argv[1:]
    files = sorted((ROOT / "dialogues").glob("*.json"))
    files = [f for f in files if not want or f.stem in want]
    bad = 0
    for f in files:
        uid = f.stem
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except ValueError as e:
            print(f"{uid}: not valid JSON ({e})")
            bad += 1
            continue
        out = dialogues.problems(d, uid)
        unit = ROOT / "units" / f"{uid}.json"
        if not unit.exists():
            out.append("no such unit")
        else:
            sp = json.loads(unit.read_text(encoding="utf-8")).get("speak") or {}
            for k in ("title", "opener"):
                if d.get(k) != sp.get(k):
                    out.append(f'"{k}" isn\'t the mission\'s ({sp.get(k)!r})')
        for p in out:
            print(f"{uid}: {p}")
        bad += len(out)
    print(f"{len(files)} dialogue(s), {bad} problem(s)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
