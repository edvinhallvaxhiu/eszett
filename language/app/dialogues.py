"""Guided dialogues (docs/DIALOGUES.md): a unit's scene as a plan of beats that Claude plays live, with the learner's
next turn given at three levels of help: the task only, an English guide, a German model.

content/dialogues/<unit>.json holds a unit's dialogue; a Playground card carries one of its own (the same shape, with
"level" instead of "unit"). This module reads and checks them; deutsch.py runs them (talk_prompt's "guided" mode).
"""

import json
import re
from pathlib import Path

FORMAT = "language-hub/dialogue@1"
HELP = ("task", "guide", "model")  # the least help first: the task only, then an English guide, then the German model
BEATS = (4, 12)  # a dialogue's beats: fewest, most (a unit's 6-10 in practice; one written for a 15-minute session, 12)
TEXT = ("partner", "task", "guide", "model")
WORDS = {"task": 14, "guide": 30, "model": 24}


def path(root, uid):
    return Path(root) / "dialogues" / f"{uid}.json"


def load(root, uid):
    """The unit's dialogue, or None when it has none (or uid isn't a unit id)."""
    if not re.fullmatch(r"[a-z0-9-]+", uid or ""):
        return None
    try:
        return json.loads(path(root, uid).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def problems(d, uid=None):
    """What's wrong with a dialogue, as plain sentences (empty when it's fine). uid: the unit it must belong to; a
    Playground card has none and names its level instead."""
    out = []
    if not isinstance(d, dict):
        return ["a dialogue is a JSON object"]
    if uid is not None:
        if d.get("format") != FORMAT:
            out.append(f'"format" must be "{FORMAT}"')
        if d.get("unit") != uid:
            out.append(f'"unit" must be "{uid}"')
    for k in ("title", "setting_en", "role", "opener"):
        if not isinstance(d.get(k), str) or not d[k].strip():
            out.append(f'"{k}" is missing')
    beats = d.get("beats")
    if not isinstance(beats, list) or not BEATS[0] <= len(beats) <= BEATS[1]:
        return out + [f'"beats" must be a list of {BEATS[0]} to {BEATS[1]} beats']
    for i, b in enumerate(beats, 1):
        if not isinstance(b, dict):
            out.append(f"beat {i} must be an object")
            continue
        for k in TEXT:
            v = b.get(k)
            if not isinstance(v, str) or not v.strip():
                out.append(f'beat {i}: "{k}" is missing')
            elif "<" in v or ">" in v:
                out.append(f'beat {i}: "{k}" can\'t contain < or >')
            elif k in WORDS and len(v.split()) > WORDS[k]:
                out.append(f'beat {i}: "{k}" is {len(v.split())} words; at most {WORDS[k]}')
        extra = set(b) - set(TEXT)
        if extra:
            out.append(f"beat {i}: unknown field(s) {', '.join(sorted(extra))}")
    return out


def first_next(d):
    """The learner's first instruction: beat 1 as authored (the partner's opener is fixed, so it fits)."""
    b = d["beats"][0]
    return {"n": 1, "task": b["task"], "guide": b["guide"], "model": b["model"]}


def scenario(d):
    """What Claude is told of the scene and its plan (deutsch.py adds the reply protocol)."""
    beats = "\n".join(f"{i}. You: {b['partner']} → Learner: {b['task']} (for example: {b['model']})"
                      for i, b in enumerate(d["beats"], 1))
    return (
        f"GUIDED DIALOGUE: {d['setting_en']}\nYou play: {d['role']}\n"
        f"The scene follows this plan of beats, in order: what you do, then what the learner does in their next turn.\n"
        f"{beats}\n"
        "How to play it:\n"
        "- Follow the beats in order, but say your lines in your own words so that they fit what the learner actually "
        "said (their city, their job, their answer): never read a line that ignores them.\n"
        "- One beat per turn. Keep your lines short and at their level, and end each one so that the learner's next "
        "beat follows naturally (usually with the question that invites it).\n"
        "- Tick in <goals> every beat the learner has done so far, also one done early, out of order or in passing (they "
        "said where their sister lives before you asked): never ask for a beat already done; go on from the first one "
        "still open.\n"
        "- If their turn missed its task, react naturally in role and invite it once more, more simply. If they miss the "
        "same beat a second time, let it go: say something that leads to the next beat and give that one (the missed "
        "beat stays unticked; the review will help them with it). Never ask for the same thing a third time.\n"
        "- After the learner's last beat, close the scene in one or two friendly lines.\n"
        "- Don't correct them during the dialogue: they get a full review of their turns at the end.\n"
        "After every reply, after the other tags, add the learner's next turn, written for the conversation as it "
        "actually is now:\n"
        '<next n="k"><task>…</task><guide>…</guide><model>…</model></next>\n'
        "k: the number of the beat they should do now. task: one short English instruction (\"Ask Leonie what her "
        "favourite subject was.\"). guide: what to say, as English sentences they can translate (\"And what was your "
        "favourite subject?\"). model: the same in natural German at their level, fitting exactly what was just said; "
        "for a fact only they know (their name, city, job), write … in its place in guide and model. "
        'When every beat is done, write <next n="0"></next> instead.'
    )
