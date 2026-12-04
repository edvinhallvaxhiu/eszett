"""Explainer cards: one grammar concept as a small HTML page, played in a sandboxed frame on the Grammar page and in the
tutor's chat. A card is one text, a file or a ```explainer block alike:

    <!--card {"id": "dative-plural-n", "title": "…", "level": "A2", "summary": "…", "points": ["a2-03/dativ-verben"]} -->
    <p>…</p><style>…</style><script>…</script>
    <!--exercises [{"type": "gap", "prompt": "…", "answers": ["…"]}, …] -->

content/explainers/ holds the course's pack, <progress>/explainers/ what the tutor made for this learner. No state here:
deutsch.py finds the files and hands in the course's grammar points. tools/check_explainers.py tests all of it.

What keeps a card from doing harm is the frame (static/js/explainer-frame.js: no origin, no network), not these checks:
they tell an author, usually the tutor, what wouldn't work there, so it can send a better card.
"""

import json
import re

MAX_BODY = 60_000
EXERCISES = 20  # on every card: the course's and the tutor's
ID = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
HEAD = re.compile(r"\s*<!--\s*card\s*(\{.*?\})\s*-->", re.S)
TAIL = re.compile(r"<!--\s*exercises\s*(\[.*\])\s*-->\s*$", re.S)
# The frame supplies the document, and everything that would need the network or the app fails in it anyway.
NOT_ALLOWED = (
    (re.compile(r"<\s*(html|head|body|iframe|object|embed|base|meta|link|form)\b", re.I), "no <{}> tags: the app supplies the page around a card"),
    (re.compile(r"(?:src|href|action|poster)\s*=\s*[\"']?\s*(?:https?:)?//|url\(\s*[\"']?\s*(?:https?:)?//|@import", re.I), "no outside files: a card has no network, so everything is inline"),
    # (import( only in lower case, as JavaScript writes it: German "der Import (Pl.)" is a word, not a call)
    (re.compile(r"\b(fetch|XMLHttpRequest|WebSocket|EventSource|importScripts|localStorage|sessionStorage|indexedDB)\b|(?-i:\bimport\s*\()|document\.cookie", re.I), "no network or storage calls: a card can't use them"),
    (re.compile(r"\b(?:window\.)?(?:parent|top|opener)\.\w"), "a card can't reach the app: use Ex.say to speak"),
    (re.compile(r"^```", re.M), "no line may start with ```: it would end the block"),
)


def parse(source):
    """A card's text → (meta, body, exercises). Raises ValueError with what to fix."""
    m = HEAD.match(source or "")
    if not m:
        raise ValueError('a card starts with <!--card {"id": …, "title": …, "level": …, "summary": …} -->')
    try:
        meta = json.loads(m.group(1))
    except ValueError as e:
        raise ValueError(f"the card's head isn't valid JSON: {e}") from None
    if not isinstance(meta, dict):
        raise ValueError("the card's head is one JSON object")
    body, exercises = source[m.end():], []
    tail = TAIL.search(body)
    if tail:
        try:
            exercises = json.loads(tail.group(1))
        except ValueError as e:
            raise ValueError(f"the card's exercises aren't valid JSON: {e}") from None
        body = body[:tail.start()]
    return meta, body.strip(), exercises


def exercise_problems(exercises, valid):
    """What's wrong with a card's exercises. valid: deutsch.py's check of one exercise."""
    if len(exercises) != EXERCISES:
        return [f"a card has exactly {EXERCISES} exercises in its <!--exercises […] --> block, this one has {len(exercises)}"]
    out = []
    for i, e in enumerate(exercises):
        if not (isinstance(e, dict) and valid(e)):
            out.append(f"exercise {i + 1} isn't well formed (see the skill for each type's fields)")
        elif re.search(r"<\s*[a-z/!]", json.dumps(e, ensure_ascii=False), re.I):
            out.append(f"exercise {i + 1}: no HTML in an exercise, only text with *emphasis*")
        elif e["type"] == "order":
            bits = lambda s: sorted(re.findall(r"[^\s.,!?;:]+|[.,!?;:]", s))
            if not any(bits(a) == sorted(x for w in e["words"] for x in bits(w)) for a in e["answers"]):
                out.append(f"exercise {i + 1}: no answer uses exactly its words")
    seen = [json.dumps({k: e.get(k) for k in ("prompt", "words")}, sort_keys=True) for e in exercises if isinstance(e, dict)]
    if len(set(seen)) < len(seen):
        out.append("two exercises are the same")
    if len({e.get("type") for e in exercises if isinstance(e, dict)}) < 3:
        out.append("use at least three kinds of exercise")
    return out


def problems(meta, body, levels, known_points):
    """What's wrong with a card, as sentences for its author; none when it's fine."""
    out = []
    if not (isinstance(meta.get("id"), str) and ID.fullmatch(meta["id"]) and 3 <= len(meta["id"]) <= 60):
        out.append('"id": lowercase letters, digits and hyphens, 3 to 60 characters')
    elif meta["id"] == "index":
        out.append('"id": "index" is taken (the API\'s list of cards by grammar point)')
    if not (isinstance(meta.get("title"), str) and 0 < len(meta["title"].strip()) <= 80):
        out.append('"title": at most 80 characters')
    if not (isinstance(meta.get("summary"), str) and 0 < len(meta["summary"].strip()) <= 200):
        out.append('"summary": one sentence, at most 200 characters')
    if meta.get("level") not in levels:
        out.append(f'"level": one of {", ".join(levels)}')
    points = meta.get("points", [])
    if not (isinstance(points, list) and all(isinstance(p, str) for p in points)):
        out.append('"points": a list of "<unit>/<grammar id>"')
    else:
        out += [f'"points": the course has no {p} (the form is "<unit>/<grammar id>", from units/<unit>.json)' for p in points if p not in known_points]
    if not body:
        out.append("the card has no content")
    elif len(body) > MAX_BODY:
        out.append(f"too long: {len(body):,} characters, at most {MAX_BODY:,}")
    for rx, why in NOT_ALLOWED:
        hit = rx.search(body or "")
        if hit:
            out.append(why.format((hit.group(1) or "").lower() if rx.groups else ""))  # (an alternative without the group: None)
    for tag in ("script", "style"):
        if len(re.findall(rf"<{tag}\b", body or "", re.I)) != len(re.findall(rf"</{tag}\s*>", body or "", re.I)):
            out.append(f"a <{tag}> isn't closed")
    if "ex-flash" not in (body or ""):
        out.append('a card ends with something to try: at least one .ex-flash')
    return out


def author_problems(body):
    """What a card the tutor wrote may not have: scripts of its own. The kit's steps and CSS animations are enough, and
    the frame blocks anything else for these cards anyway (explainer-frame.js), so such a card would just not work."""
    if re.search(r"<\s*script\b|\son\w+\s*=|javascript:", body or "", re.I):
        return ["no <script>, on…= or javascript: in a card you write: use the kit's data- attributes and CSS animations"]
    return []


def plain_text(body):
    """A card as words, for the tutor's context and the search: no code, no tags."""
    text = re.sub(r"<(script|style)\b.*?</\1\s*>", " ", body, flags=re.S | re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    for a, b in (("&nbsp;", " "), ("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&rarr;", "→")):
        text = text.replace(a, b)
    return re.sub(r"\s+", " ", text).strip()


def listing(meta, body, source, theme, mtime):
    """What the Cards page knows about a card without its code."""
    return {"id": meta["id"], "title": meta["title"], "level": meta["level"], "summary": meta["summary"], "points": meta.get("points", []),
            "source": source, "theme": theme, "at": round(mtime), "words": plain_text(body)[:4000]}
