"""What the Tandem teacher knows about the course, and how it gets it (language/docs/AGENTIC.md §10a).

Three layers, so the conversation stays lean (R45) while the teacher still knows what every section really holds (R44):
  1. AG_PROMPT's "# The course's parts": a short fixed map of what kinds of parts each step and page has, the same every
     day (it is cached). Kinds and names only, never one unit's facts.
  2. Each message: only what is live (the card on stage and the work on it, what changed since the last message).
  3. Everything else, from a tool when the teacher needs it, answered here from the unit's own content and the pages'
     own rules, so it can't drift from the app:
       unit(ag, uid, step)     get_unit: what this unit has in a step, how far the learner got in each part, the address
                               that opens each part; without a step, one line per step
       catalog(ag, what, ...)  look_up: things with ids the teacher can't otherwise find, and the learner's settings
       result(ag, rid)         get_result: a result's detail, by the id a report line carries ("speak:<id>")
Every answer is compact text, at most CAP characters: never a content file dumped as it is.

Area builders: each step is one function in STEPS (it returns {brief, head, parts}), each catalog one in CATALOGS, each
kind of result one in RESULTS. A part's address is its step's with ?part=<id> when the page can point at it (POINTABLE:
the page opens that part, ready to start; unit.js ctx.part); otherwise the step's own address.
"""

import datetime as dt
import json
import re
import time

CAP = 3600        # one lookup's answer, characters at most (a section with every part listed fits well under it)
LIST_MAX = 30     # lines of a catalog
HANDIN_WRONG = 20  # a submission's wrong exercise answers in full (res_handin; the rest counted): its report's footer says so
ITEM = 160        # a part's own text, clipped
# A unit's steps, in the page's order (deutsch.STEPS, with the extra tabs): the order the parts of the course come in.
ORDER = ("words", "grammar", "read", "sounds", "speak", "write", "check", "real", "testout")
NAME = {"words": "Words", "grammar": "Grammar", "read": "Read & listen", "sounds": "Sounds", "speak": "Speak", "write": "Write",
        "check": "Check", "real": "Real German", "testout": "Test out"}
# The parts a step's page can be pointed at by its address (#/de/unit/<id>/<step>?part=<id>): the page opens that part,
# ready to start (nothing that talks by voice starts before the learner presses). The others open at their step.
POINTABLE = {"speak": ("lines", "rescue", "say", "dialogue", "talk", "guided", "mission"), "read": ("listen",), "testout": ("write",)}
RID = re.compile(r"(speak|write|check|handin|drill|mix|level|tests|rule|sheet|explainer|read|reader|sounds|real|saved|playground):([\w./:@-]{1,160})")


def _clean(s, n=None):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return (s[:n - 1] + "…" if len(s) > n else s) if n else s


def _pc(x):
    return f"{round((x or 0) * 100)}%"


def _plural(n, one, many=None):
    return f"{n} {one if n == 1 else many or one + 's'}"


def _day(ts):
    try:
        d = dt.datetime.fromtimestamp(float(ts))
    except (TypeError, ValueError, OverflowError, OSError):
        return "?"
    return f"{d.day} {d:%b}"


LINE_FLOOR = 240  # a line capped() shortens keeps at least this much


def capped(text, cap=CAP, more=""):
    """A lookup's answer, at most cap characters. Past it the longest lines are cut inside, each saying so, rather than
    whole lines dropped from the end: every line still arrives (a guided dialogue's turns, a text's model answer), shorter.
    Only when that can't fit do the last lines go, said too. more: where the rest is (the page that shows it, or the
    argument that narrows a list), named in the note."""
    text = str(text or "").strip()
    if len(text) <= cap:
        return text
    note = " … (cut to fit" + (f"; the rest: {more}" if more else "") + ")"
    lines = text.split("\n")
    for _ in range(2 * len(lines)):
        total = sum(map(len, lines)) + len(lines) - 1
        if total <= cap:
            break
        i = max(range(len(lines)), key=lambda j: len(lines[j]))
        if len(lines[i]) <= LINE_FLOOR:
            break
        base = lines[i][:-len(note)] if lines[i].endswith(note) else lines[i]
        keep = max(LINE_FLOOR - len(note), len(lines[i]) - (total - cap) - len(note))
        cut = base[:keep]
        b = cut.rfind("; ")  # (at a list's boundary when there is one near: whole items, not half of one)
        lines[i] = (cut[:b] if b > keep * 0.7 else cut).rstrip() + note
    text = "\n".join(lines)
    if len(text) > cap:
        tail = "\n… (more lines than fit" + (f"; the rest: {more}" if more else "") + ")"
        text = text[:cap - len(tail)].rsplit("\n", 1)[0] + tail
    return text


BANK_PAGE = 36  # (look_up word_bank: a level's packs, a line each, this many to a page: a page within CAP)


def paged(lines, offset, again, n=LIST_MAX):
    """A long list's lines from offset, n of them, then how many more and the call that lists them: no list is cut short
    without saying so."""
    try:
        off = max(0, int(offset or 0))
    except (TypeError, ValueError):
        off = 0
    out = list(lines[off:off + n])
    if off + n < len(lines):
        out.append(f"+{len(lines) - off - n} more: {again} offset {off + n}")
    elif off and not out:
        out.append(f"(nothing past {len(lines)}: {again} without offset)")
    return out


def more(xs, n):
    """ " +N more" for a list shown to its first n, or ""."""
    return f" +{len(xs) - n} more" if len(xs) > n else ""


def fit(items, budget, sep="; "):
    """items joined until the next one would pass budget characters, then how many more: "a; b; +3 more"."""
    out, n = [], 0
    for i, x in enumerate(items):
        if out and n + len(sep) + len(x) > budget:
            return sep.join(out) + f"{sep}+{len(items) - i} more"
        out.append(x)
        n += len(x) + (len(sep) if n else 0)
    return sep.join(out)


def stt_state(de):
    """Speech recognition as the learner has it: "ready", "missing", "installing", "error" or another state (None when
    it can't be told)."""
    try:
        return (de.stt.status() or {}).get("state")
    except Exception:
        return None


STT_MISSING = ("speech recognition isn't set up (a one-time download they start on #/de/speak): until then it fails at their "
               "first take")


def part_href(uid, step, part=None):
    return f"#/de/unit/{uid}/{step}" + (f"?part={part}" if part and part in POINTABLE.get(step, ()) else "")


class K:
    """What a step's function reads: the unit, the learner's state, the plan, the section states (read once)."""

    def __init__(self, ag, uid):
        self.ag, self.de, self.uid = ag, ag.de, uid
        self.u = self.de.unit(uid) or {}
        self.meta = self.de.meta[uid]
        self.st = self.de.state()
        try:
            self.data = ag.data()
        except RuntimeError:
            self.data = None
        self.prog = (self.st.get("units") or {}).get(uid) or {}
        self.marked = self.prog.get("steps") or {}
        self._states = None
        self._sessions = None

    @property
    def states(self):
        if self._states is None:
            try:
                self._states = self.ag.section_states(self.st, self.uid, self.data) if self.data is not None else {}
            except Exception:
                self._states = {}
        return self._states

    def section(self, step):
        """The line on the section a step counts for: its state and score against its bar."""
        sec = {"testout": "check"}.get(step, step)
        s = self.states.get(sec)
        if not s:
            return ""
        return f"section {sec}: {s['state']}, {_pc(s['score'])} of {_pc(s['bar'])}" + (f" ({s['hint']})" if s["state"] != "done" and s.get("hint") else "")

    def sessions(self):
        """This unit's kept conversations, newest first (sessions/, as the Speak step lists them)."""
        if self._sessions is None:
            self._sessions = [x for x in self.de._listing("sessions") if x.get("unit") == self.uid]
        return self._sessions

    def record(self, sid):
        """One kept conversation's record (sessions/<id>.json), or None."""
        from deutsch import _read_json
        return _read_json(self.de.prog / "sessions" / f"{sid}.json", None) if re.fullmatch(r"[\w-]{1,40}", str(sid or "")) else None

    def done_mark(self, step):
        ts = self.marked.get(step)
        return f"marked done {_day(ts)}" if ts else ""


def _part(pid, name, what="", state="", href=""):
    return {"id": pid, "name": name, "what": what, "state": state, "href": href}


# ----------------------------------------------------------------------------- the speaking drills (speak-drills.js)
# The Speak step's drills, by the page's own rules (speak-drills.js DRILLS[kind].has and what it asks): whether this unit
# has each, and how much. check_agentic.py runs the page's code in node over every unit and compares.

_SPLIT = re.compile(r"[^.!?…]+(?:[.!?…]+[\"“”»«)]*|$)\s*")
_ABBR = re.compile(r"(?:\d|\b(?:z|B|d|h|u|a|Dr|Nr|Hr|Fr|St|ca|bzw|evtl|ggf|inkl|Mio|Mrd|Tel|Str))\.\s*$")
_LEVELS = ("A1", "A2", "B1", "B2", "C1")


def say_words(t):
    """How many words a sentence is when said (saycheck.js sayKey, split): punctuation is a break, dashes too."""
    s = re.sub(r"\s+", " ", str(t or "").replace("...", "…"))
    s = re.sub(r"\s*([,.!?;:])\s*", r"\1 ", s).strip().lower().replace("ß", "ss")
    s = re.sub(r"[–—-]", " ", s)
    return len("".join(ch for ch in s if ch.isalnum() or ch.isspace()).split())


def _sentences(text):
    out = []
    for p in _SPLIT.findall(str(text or "")):
        if not p:
            continue
        first = p.lstrip()[:1]
        if out and (_ABBR.search(out[-1]) or (first and first.islower())):
            out[-1] += p
        else:
            out.append(p)
    return [s.strip() for s in out if s.strip()]


def _unit_lines(u):
    sp = u.get("speak") or {}
    lines = [l for l in sp.get("lines") or [] if isinstance(l, dict) and l.get("de")]
    return lines or [p for p in sp.get("useful") or [] if p and "…" not in p and " / " not in p]


def _gap_targets(ex):
    p = re.sub(r"\s*\([^)]*\)", "", str(ex.get("prompt") or ""))
    gaps = len(re.findall(r"_{3,}", p))
    if not gaps or re.search(r"[:*→]", p):
        return []
    out = []
    for a in ex.get("answers") or []:
        parts = str(a).split(" | ")
        if len(parts) != gaps:
            continue
        it = iter(parts)
        s = re.sub(r"_{3,}", lambda _: (lambda w: "" if re.fullmatch(r"[–—-]", w) else w)(next(it).strip()), p)
        out.append(re.sub(r" ([.,!?;])", r"\1", re.sub(r"\s+", " ", s)).strip())
    return out


def _say_count(u):
    """How many sentences "Say it in German" has to draw on (speak-drills.js sayItems before it picks 8)."""
    limit = 20 if u.get("level") in _LEVELS[3:] else 14
    usable = lambda t: 2 <= say_words(t) <= limit and not re.search(r"[\d/…_|*→]", str(t))
    seen = set()
    for g in u.get("grammar") or []:
        for ex in g.get("exercises") or []:
            t = ex.get("type")
            targets = (ex.get("answers") or [] if t in ("translate", "transform") and ex.get("prompt") else
                       _gap_targets(ex) if t == "gap" and ex.get("en") else
                       ex.get("answers") or [] if t == "order" and ex.get("words") else [])
            if targets and usable(targets[0]):
                seen.add(" ".join(str(targets[0]).lower().split()))
    words = [w for w in u.get("words") or [] if w.get("ex") and w.get("ex_en") and usable(w["ex"])] if len(seen) < 4 else []
    return len(seen), len(words)


def _dialogue_parts(u):
    lines = [l for l in (u.get("text") or {}).get("lines") or [] if isinstance(l, dict) and l.get("de")]
    speakers = list(dict.fromkeys(l.get("who") for l in lines if l.get("who")))
    dialogue = len(speakers) >= 2
    mx = 16 if dialogue or u.get("level") not in _LEVELS[3:] else 22
    cands = 0
    for l in lines:
        des = _sentences(l["de"])
        if dialogue:
            if 2 <= say_words(l["de"]) <= mx or (len(des) > 1 and 3 <= say_words(des[0]) <= mx):
                cands += 1
        else:
            cands += sum(1 for s in des if 3 <= say_words(s) <= mx)
    return (speakers if dialogue else []), cands


def speak_drills(u):
    """The drills this unit's Speak step has, in the page's order: [(kind, name, what)]."""
    out = []
    lines = _unit_lines(u)
    if lines:
        out.append(("lines", "Your lines", f"{_plural(len(lines), 'sentence')} of this unit to repeat, then make their own"))
    out.append(("rescue", "Rescue phrases", "what to say when they didn't catch something or a word is missing"))
    n, w = _say_count(u)
    if n or w:
        out.append(("say", "Say it in German", f"the unit's grammar said aloud (8 sentences a run, from {n or w})"))
    speakers, cands = _dialogue_parts(u)
    if speakers or cands:
        out.append(("dialogue", "Speak the dialogue" if speakers else "Read the text aloud",
                    f"its lines repeated, then a role ({' or '.join(speakers)})" if speakers else "sentences of the unit's text said aloud"))
    write, level = u.get("write") or {}, u.get("level")
    if (level in _LEVELS[2:] and ((u.get("text") or {}).get("lines"))) or write.get("task_en") or (write.get("points") or u.get("can_do")):
        out.append(("talk", "Short talk", "the same short talk three times, each in less time"
                    + (" (retelling the text)" if level in _LEVELS[2:] and (u.get("text") or {}).get("lines") else " (the writing task said aloud)")))
    return out


# ----------------------------------------------------------------------------- one function per step
# Each returns {"brief": one line for the overview, "head": [lines], "parts": [_part(...)]}. Order the parts as the page
# shows them; say in head the order they are meant to be done in, and what moves the section.

ANYWAY = 5  # unit.js ANYWAY: "Learn 5 anyway", the learner's own choice past today's new words


def words_today(words, cards, nb):
    """What the Words step (or a word bank pack) offers today, by unit.js newBatch: the words not met yet, in order, cut
    to what's left of today's new words (nb: deutsch.new_budget; None: no limit). -> (batch, unseen)."""
    from deutsch import _known
    unseen = [w for w in words if not _known(cards, w)]
    return (unseen if nb is None else unseen[:max(0, nb.get("left") or 0)]), unseen


def word_states(de, words, st=None):
    """A list of words by where each stands, by the unit's words measure (deutsch.unit_skills, word_held): held (in
    Review, a stability of CLEAR_WORD_S days or more, no Again in its last CLEAR_WORD_LAST answers, not set aside, and
    answered in Review on a later day than it was learnt; a word Test out seeded, known for good or practised inside
    another card is held too), met but not held yet, set aside by Review, not met. -> {held, met, aside, new}: lists of
    the words' German."""
    from deutsch import norm_key, _known, word_held
    data = de._clear_data(st or de.state())
    cards = data["cards"]
    out = {"held": [], "met": [], "aside": [], "new": []}
    for w in words:
        c = cards.get("w:" + norm_key(w["de"]))
        if not _known(cards, w):
            out["new"].append(w["de"])
        elif c.get("suspended") and c.get("leech"):
            out["aside"].append(w["de"])
        elif word_held(c, data["last"].get(c["id"])):
            out["held"].append(w["de"])
        else:
            out["met"].append(w["de"])
    return out


def _names(xs, n=40):
    return ", ".join(_clean(x, 40) for x in xs[:n]) + (f" +{len(xs) - n}" if len(xs) > n else "")


def _today_line(batch, unseen, nb):
    """What the Learn button offers today, as the page says it (unit.js newBatch, learnBtns)."""
    if not unseen:
        return "all met: nothing left to learn here"
    if batch:
        return f"today the page offers {len(batch)} (Learn {len(batch)} new words)" + (f"; {len(unseen) - len(batch)} wait for the next days" if len(unseen) > len(batch) else "")
    why = ("they set 0 new words a day" if not (nb or {}).get("want") else "the next days' reviews are full" if (nb or {}).get("full")
           else "today's new words are learnt")
    return f"none today ({why}): only Learn {ANYWAY} anyway, their own choice past the limit"


def step_words(k):
    words = k.u.get("words") or []
    cards = k.de.cards()
    try:
        nb = k.de.new_budget(cards, k.st)
    except Exception:
        nb = None
    batch, unseen = words_today(words, cards, nb)
    ws = word_states(k.de, words, k.st)
    lim = f" ({nb['words']} started today of their {nb['want']} a day)" if nb else ""
    return {"brief": f"{len(words)} words: {len(words) - len(unseen)} met, {len(ws['held'])} held",
            "head": [f"Learn: up to {k.st['settings'].get('word_group') or 15} words (their setting) met one at a time (heard, with its example), then each typed from the English in rounds until it "
                     f"was right 3 times (a noun with its article; a miss takes one back and is typed again correctly). At most their "
                     f"new-words limit a day{lim}, the rest wait for the next days; saved every 5.",
                     "Each word then comes back in Review; the section counts the words held there (answered on a later day than it was "
                     "learnt, stable 3+ days, no Again in the last 3, not set aside): never the day it is learnt. Submit sends the batches with the words missed the first time "
                     "(get_result handin:… lists them all)."],
            "parts": [_part("learn", "Learn a batch", _today_line(batch, unseen, nb), k.done_mark("words") or "", part_href(k.uid, "words")),
                      _part("list", f"All {len(words)} words (the page's list)", "; ".join(f"{name} ({len(ws[key])}): {_names(ws[key])}" for key, name in
                            (("held", "held"), ("met", "met, not held yet"), ("aside", "set aside by Review"), ("new", "not met yet")) if ws[key]),
                            "", part_href(k.uid, "words")),
                      vocab_part(k.uid, len(words), len(words) - len(unseen))]}


def vocab_part(uid, n, met):
    """A Vocabulary exercise on a unit's words: on the ones they have met while some aren't (which=review, Already in Review:
    all would quiz words never learnt; it leaves out a word known for good or set aside), on all of them once every word is met."""
    what = "card practice apart from Review, articles and plurals too; it doesn't move the section"
    if met and met < n:
        return _part("vocab", f"Vocabulary on the {met} words they have met", what, "", f"#/de/vocab?units={uid}&which=review&amount={min(100, met)}")
    return _part("vocab", "Vocabulary on these words", what + ("" if met else "; none met yet, so it asks words they haven't learnt"), "",
                 f"#/de/vocab?units={uid}&which=all&amount={min(100, n)}")


# ----------------------------------------------------------------------------- the grammar step and its pages
# A unit's Grammar step (unit.js grammar): a tab per rule, its Explanation (the step opens there) and its Exercises: the
# rule's first CORE_EXERCISES and its "Use it" tasks (produce), then the "More practice" fold under them: the rule's other
# exercises and "Write 10 more" (ten Claude writes, generated/practice-<unit>.json). Answers are kept by key in state.json
# units.<id>.ex: <rule>:<i>, <rule>:p<i> (Use it), <rule>:x<i> (Write 10 more's). The section counts the authored ones and
# the rule's own page's practice (deutsch.grammar_index), never Write 10 more's.

EX_NAME = {"gap": "fill the gap", "choice": "choose", "order": "put in order", "transform": "transform", "translate": "translate",
           "fix": "fix the mistake", "free": "a sentence of their own, Claude checks it"}
GRAMMAR_PARTS = ("exercises", "more")  # where a rule's address can open besides its Explanation (?g=<id>&part=: unit.js grammar)
PART_NAME = {"step": "the step's own", "use": "Use it", "more": "More practice", "extra": "Write 10 more's", "fresh": "its page's practice"}


def grammar_href(uid, gid, part=None):
    """A rule on its unit's Grammar step: its Explanation, or (part) its Exercises or its More practice, ready to start."""
    return f"#/de/unit/{uid}/grammar?g={gid}" + (f"&part={part}" if part in GRAMMAR_PARTS else "")


def grammar_part(key, g=None):
    """A unit's grammar answer key -> (rule id, part): step (one of its first CORE_EXERCISES), use (a Use it task),
    more (one of its other authored exercises, under More practice), extra (one Write 10 more wrote). None otherwise, and
    for an exercise the rule g (when given) doesn't have."""
    from deutsch import CORE_EXERCISES
    m = re.fullmatch(r"([a-z0-9-]+):(p|x)?(\d+)", str(key or ""))
    if not m or (g and m.group(1) != g.get("id")):
        return None
    i, n = int(m.group(3)), len((g or {}).get({"p": "produce"}.get(m.group(2), "exercises")) or []) if g else None
    if n is not None and m.group(2) != "x" and i >= n:
        return None
    return m.group(1), {"p": "use", "x": "extra"}.get(m.group(2)) or ("step" if i < CORE_EXERCISES else "more")


def _types(exs):
    return ", ".join(dict.fromkeys(EX_NAME.get(e.get("type"), str(e.get("type"))) for e in exs if isinstance(e, dict)))


def sheet_blocks(de):
    """A grammar rule ("<unit>/<id>") -> the cheat-sheet blocks that cover it, as "<sheet>/<block>" (the level sheets'
    first): what the block's practice address needs (#/de/grammar/sheets/<sheet>/<block>/practice)."""
    out = {}
    for sh in (*de.sheets(), *de.topic_sheets()):
        for b in sh.get("blocks") or []:
            for ref in b.get("points") or []:
                out.setdefault(ref, []).append(f"{sh['id']}/{b.get('id')}")
    return out


def rule_record(prog, g):
    """A rule's answers on its unit's step, by part: {part: [answered, right]} (state.json units.<id>.ex)."""
    out = {}
    for key, ok in (prog.get("ex") or {}).items():
        p = grammar_part(key, g)
        if p:
            x = out.setdefault(p[1], [0, 0])
            x[0] += 1
            x[1] += bool(ok)
    return out


def _got(rec, part, of=None):
    a, r = rec.get(part) or (0, 0)
    return (f"{a} of {of} answered" if of is not None else f"{a} answered") + (f", {r} right" if a else "")


def fresh_line(cur):
    """A rule's own page's practice as it stands (generated/fresh.json): the set on its page and the sets before."""
    if not isinstance(cur, dict) or not cur.get("exercises"):
        return "not opened yet"
    ans = cur.get("answered") or {}
    return (f"set {cur.get('set', 1)}: {len(ans)} of {len(cur['exercises'])} answered, {sum(1 for v in ans.values() if v)} right"
            + (f"; earlier sets {cur.get('done', 0)} answered, {cur.get('right', 0)} right" if cur.get("done") else ""))


def step_grammar(k):
    from deutsch import CORE_EXERCISES, _read_json
    import videos
    uid, de = k.uid, k.de
    extra = _read_json(de.prog / "generated" / f"practice-{uid}.json", {})
    fresh = _read_json(de.prog / "generated" / "fresh.json", {})
    explainers, blocks = de.explainer_index(), sheet_blocks(de)
    vids = videos.for_unit(de.videos, k.u) or {}
    parts = []
    for g in k.u.get("grammar") or []:
        gid, title = g.get("id"), _clean(g.get("title"), 70)
        short = _clean(str(g.get("title") or gid).split(":")[0], 40)
        exs, use = g.get("exercises") or [], g.get("produce") or []
        core, more, wrote = exs[:CORE_EXERCISES], exs[CORE_EXERCISES:], extra.get(gid) if isinstance(extra.get(gid), list) else []
        rec = rule_record(k.prog, g)
        see = [f"{x['title']} [{x['id']}]" for x in explainers.get(f"{uid}/{gid}") or []]
        parts.append(_part(gid, f"{title} [{gid}]", "its explanation" + (", a video" if vids.get(gid) else "")
                           + (f"; See it explained: {'; '.join(see)}" if see else "") + (f"; cheat sheet {', '.join(blocks[f'{uid}/{gid}'])}"
                                                                                           if blocks.get(f"{uid}/{gid}") else ""),
                           "", grammar_href(uid, gid)))
        parts.append(_part(f"{gid}:exercises", f"{short} · Exercises", f"{len(core)} ({_types(core)})" + (f" + {len(use)} Use it ({_types(use)})" if use else ""),
                           _got(rec, "step", len(core)) + (f"; Use it {_got(rec, 'use', len(use))}" if use else ""), grammar_href(uid, gid, "exercises")))
        parts.append(_part(f"{gid}:more", f"{short} · More practice", f"{len(more)} more of its own" + (f", {len(wrote)} written by Write 10 more" if wrote else ", and Write 10 more"),
                           _got(rec, "more", len(more)) + (f"; Write 10 more's {_got(rec, 'extra', len(wrote))}" if wrote else ""), grammar_href(uid, gid, "more")))
        parts.append(_part(f"{gid}:practice", f"{short} · its page's practice", "20 Claude writes", fresh_line(fresh.get(f"{uid}/{gid}")),
                           f"#/de/grammar/{uid}/{gid}/practice"))
    return {"brief": f"{_plural(len(k.u.get('grammar') or []), 'rule')} ({', '.join(g.get('id') for g in k.u.get('grammar') or [])})",
            "head": ["Per rule: its Explanation (the step opens there), then Exercises: the step's own (its first ten, then Use it tasks), "
                     "More practice under them (its other exercises; Write 10 more: ten Claude writes). 80% of the step's own answered "
                     "marks the step done, a mark on the way.",
                     "The section: the share right of the rule's own exercises (step, More practice, its page's practice) over at least "
                     "60% of the step's own; Write 10 more's, explainers' and cheat sheets' don't move it.",
                     "Each exercise has Hint, Skip and Back; under a wrong answer \"I think mine is right too\" has Claude re-check it "
                     "(right when Claude agrees, and the slip it counted taken back).",
                     "A rule's own page #/de/grammar/<unit>/<id>: the explanation, their slips, its explainers; + /practice: 20 exercises "
                     "Claude writes (a wait the first time), kept until they press 20 new exercises; Reset blanks them, counted again. "
                     "Their wrong answers on a rule: get_result rule:<unit>/<id>."],
            "parts": parts}


# ----------------------------------------------------------------------------- Read & listen, Sounds, Real German
# What the pages record of these (deutsch.py): a text's questions in answers.jsonl (read:<unit>, a Listen & read text's
# input:<id>), Sounds' takes there too (sounds:<unit>: what Whisper heard against the item), the words looked up in a text
# (log "lookup", where read:<unit> or input:<id>) and those added to their cards (log "cards" with that where), a Real
# German item or a podcast lesson done (state.json units.<id>.real, "podcast"; log "input").

LOOK_DAYS = 120  # how far back a page's word lookups are read (log.jsonl, from its end)


def latest(rows):
    """answers()'s rows by their key (a question, an item): the last answer to each, in the order first answered."""
    out = {}
    for r in rows:
        out[str(r.get("key"))] = r
    return out


def lookups(de, where):
    """The words looked up on a page (wordPopup: log "lookup" with its where), and those added to their cards from it (log
    "cards" with that where), each list once per word, oldest first. -> (looked up, added)."""
    rows = [r for r in de._log_since(time.time() - LOOK_DAYS * 86400) if r.get("where") == where]
    looked = list(dict.fromkeys(_clean(r.get("detail"), 40) for r in rows if r.get("type") == "lookup" and r.get("detail")))
    added = list(dict.fromkeys(w.strip() for r in rows if r.get("type") == "cards" and r.get("act") == "added"
                               for w in re.sub(r" and \d+ more$", "", str(r.get("detail") or "").split(": ", 1)[-1]).split(", ") if w.strip()))
    return looked, added


def looked_line(looked, added):
    return (f"words looked up: {_names(looked, 15)}" if looked else "") + ("; " if looked and added else "") + \
        (f"added to their cards: {_names(added, 15)}" if added else "")


def q_key(q):
    """A text's question's right answer, as the page checks it (common.js exercise: a choice's option, a gap's answers)."""
    if q.get("type", "choice") == "choice" and isinstance(q.get("answer"), int) and 0 <= q["answer"] < len(q.get("options") or []):
        return str(q["options"][q["answer"]])
    return " / ".join(str(a) for a in (q.get("answers") or [])[:2])


def q_lines(qs, rows):
    """Each question of a text with what they answered last (rows by key: the question's number), for get_result."""
    out = []
    for i, q in enumerate(qs):
        r = rows.get(str(i))
        got = ("not answered" if not r else "right" if r.get("ok") else
               "wrong" + (f": they answered \"{_clean(r.get('answer'), 50)}\"" if r.get("answer") else ""))
        out.append(f"{i + 1}. \"{_clean(q.get('prompt'), 90)}\" (key \"{_clean(q_key(q), 50)}\"): {got}" + (" (Claude agreed on a re-check)" if r and r.get("judged") and r.get("ok") else ""))
    return out


def _answered(rows, n):
    a = len(rows)
    return f"{a} of {n} answered, {sum(1 for r in rows.values() if r.get('ok'))} right" if a else "not answered yet"


def step_read(k):
    t = k.u.get("text") or {}
    uid = k.uid
    lines = [l for l in t.get("lines") or [] if isinstance(l, dict) and l.get("de")]
    who = list(dict.fromkeys(l.get("who") for l in lines if l.get("who")))
    qs = t.get("questions") or []
    kinds = {}
    for q in qs:
        kinds[q.get("type", "choice")] = kinds.get(q.get("type", "choice"), 0) + 1
    rows = latest(answers(k.de, lambda r: r.get("where") == f"read:{uid}"))
    rd = k.prog.get("read") or {}
    state = _answered(rows, len(qs)) if rows else (f"{rd.get('right', 0)} of {rd['n']} right" if isinstance(rd.get("n"), int) and rd["n"] else "not answered yet")
    done = k.done_mark("read")
    looked, added = lookups(k.de, f"read:{uid}")
    kind = f"a dialogue ({', '.join(who)})" if len(who) >= 2 else "a text"
    return {"brief": f"\"{_clean(t.get('title'), 50)}\", {kind}, {_plural(len(qs), 'question')}" + (", done" if done else ""),
            "head": ["The text with a German voice (a dialogue: one per speaker): Play all reads it line by line, a line clicked is heard alone; Listen only hides "
                     "the text (to hear it first; no word lookup then; heard and hidden to the last answer, it counts as listening); English shows each line's translation; a word clicked is looked up by Claude, "
                     "with Add to my cards. Then its questions, beside it.",
                     "The step is done once every question is answered, whatever the score (that is the read section); a wrong "
                     "answer has \"I think mine is right too\". Submit sends their answers and the words they looked up and added "
                     f"(get_result read:{uid} has each question with their answer)."],
            "parts": [_part("text", f"\"{_clean(t.get('title'), 60)}\"", f"{kind}, {_plural(len(lines), 'line')}, read aloud",
                            looked_line(looked, added) or "no word looked up yet", part_href(uid, "read")),
                      _part("listen", "Listen first", "the same step with Listen only on: the text hidden, to hear it before reading",
                            "", part_href(uid, "read", "listen")),
                      _part("questions", "Did you understand?", f"{_plural(len(qs), 'question')} ("
                            + ", ".join(f"{n} {'choice' if t_ == 'choice' else t_}" for t_, n in kinds.items()) + ")",
                            state + (f", step {done}" if done else "") + (f" (get_result read:{uid})" if rows or done else ""), part_href(uid, "read"))]}


def sound_takes(de, uid):
    """Sounds' takes on a unit (answers.jsonl sounds:<unit>, key: the item's number) -> {item: [take, …]}, oldest first."""
    out = {}
    for r in answers(de, lambda r: r.get("where") == f"sounds:{uid}", n=2000):
        out.setdefault(str(r.get("key")), []).append(r)
    return out


def sounds_line(items, takes, n_miss=4):
    """Where Sounds stands: items said, matched (by each item's last take), the ones not matched with what was heard."""
    if not takes:
        return "nothing said yet"
    last = {k: v[-1] for k, v in takes.items()}
    miss = [(int(k), r) for k, r in last.items() if not r.get("ok") and k.isdigit() and int(k) < len(items)]
    return (f"{len(last)} of {len(items)} items said ({sum(len(v) for v in takes.values())} takes), {len(last) - len(miss)} heard as written"
            + ("; not yet: " + "; ".join(f"\"{_clean(items[i].get('de'), 40)}\" heard as \"{_clean(r.get('answer'), 40) or 'nothing'}\"" for i, r in sorted(miss)[:n_miss])
               + (f" +{len(miss) - n_miss}" if len(miss) > n_miss else "") if miss else ""))


def step_sounds(k):
    s = k.u.get("sounds") or {}
    items = s.get("items") or []
    takes = sound_takes(k.de, k.uid)
    done = k.done_mark("sounds")
    return {"brief": f"{_clean(s.get('focus'), 60)}, {_plural(len(items), 'item')}" + (f", {len(takes)} said" if takes else "") + (", done" if done else ""),
            "head": ["Pronunciation, outside the unit's sections (no score or bar; you can't mark it done): one focus explained, then "
                     "words or sentences to hear (½ plays one slowly) and say into the microphone; Whisper writes down what it heard and "
                     "the page shows whether it matched the item, letter for letter (a word diff when not)."
                     + (f" Now {STT_MISSING}." if stt_state(k.de) == "missing" else ""),
                     "Half the items said marks the step done on the way; Mark as done is theirs. Submit sends what was said "
                     f"(get_result sounds:{k.uid}: every item with what was heard)."],
            "parts": [_part("explain", f"Focus: {_clean(s.get('focus'), 80)}", "the explanation", "", part_href(k.uid, "sounds")),
                      _part("items", "Hear it, say it", f"{_plural(len(items), 'item')}: {_names([x.get('de') for x in items], 16)}",
                            sounds_line(items, takes) + (f", step {done}" if done else "") + (f" (get_result sounds:{k.uid})" if takes else ""),
                            part_href(k.uid, "sounds"))]}


def step_speak(k):
    u, uid = k.u, k.uid
    runs = k.de.speak_drills(uid) or {}
    parts = []
    drills = speak_drills(u)
    for kind, name, what in drills:
        if kind == "talk":
            continue
        r = runs.get(kind) if isinstance(runs.get(kind), dict) else {}
        last = r.get("last") if isinstance(r.get("last"), dict) else {}
        state = (f"done {_plural(r.get('runs') or 0, 'time')}, last {_day(r.get('ts'))}" +
                 (f": {last.get('ok', 0)} of {last['n']} said" if isinstance(last.get("n"), int) else "") +
                 (f", {last['misheard']} as misheard" if last.get("misheard") else "") +
                 f" (get_result drill:{uid}/{kind})") if r.get("ts") else "not done yet"
        parts.append(_part(kind, name, f"drill: {what}", state, part_href(uid, "speak", kind)))
    sessions = k.sessions()
    dl = k.de.dialogue_summary(uid)
    if dl:
        tries = [x for x in sessions if x.get("mode") == "guided"]
        state = (f"{_plural(len(tries), 'try', 'tries')}; the last {_day(tries[0].get('ts'))}: {talk_brief(k.record(tries[0].get('id')))}"
                 + (f" (get_result speak:{tries[0]['id']})" if tries[0].get("id") else "")) if tries else "not done yet"
        parts.append(_part("guided", f"Guided dialogue \"{_clean(dl['title'], 60)}\"",
                           f"rehearsal of the mission's scene with help, {dl['beats']} turns; the help on each turn is theirs to pick: "
                           "the task only, the English guide (to translate) or the German shown (to say); &help=task|guide|model on its "
                           "address picks it for them; it doesn't count for the section", state, part_href(uid, "speak", "guided")))
    sp = u.get("speak") or {}
    goals = sp.get("goals") or []
    # (the section counts every conversation on the unit but the guided dialogue: the mission, and Test out's short one)
    missions = [x for x in sessions if x.get("mode") != "guided"]
    best = max(missions, key=lambda x: (x.get("goals_met") or 0, -(x.get("errors") or 0), x.get("ts") or 0), default=None)
    state = (f"{_plural(len(missions), 'conversation')}; the best, {_day(best.get('ts'))}: {talk_brief(k.record(best.get('id')))}"
             + (f" (get_result speak:{best['id']})" if best.get("id") else "")) if best else "no conversation yet"
    from deutsch import goals_needed
    parts.append(_part("mission", f"Mission \"{_clean(sp.get('title'), 60)}\"",
                       f"the conversation that counts: Claude plays the other person by voice and speaks first; {_plural(len(goals), 'goal')}, "
                       f"{goals_needed(len(goals))} needed ({_clean('; '.join(goals), 140)}); ends with End & feedback", state,
                       part_href(uid, "speak", "mission")))
    # (as the page's "After the conversation" row: the newest conversation, not a guided dialogue, with sentences left)
    resay = next((x for x in sessions if x.get("mode") != "guided" and (x.get("resay") or 0) > 0), None)
    parts.append(_part("resay", "Say it again", "after a conversation, on its own card (no Submit there: it reaches you with their next "
                       "message, or with this step's Submit): each sentence Claude corrected, said once reading it, once from memory",
                       f"{_plural(resay['resay'], 'sentence')} to say" if resay else "nothing to say again yet",
                       f"#/de/speak/{resay['id']}" if resay else part_href(uid, "speak")))
    talk = next((d for d in drills if d[0] == "talk"), None)
    if talk:
        r = runs.get("talk") if isinstance(runs.get("talk"), dict) else {}
        wpm = [t.get("wpm") for t in ((r.get("last") or {}).get("takes") or []) if isinstance(t, dict) and t.get("wpm")] if isinstance(r.get("last"), dict) else []
        parts.append(_part("talk", talk[1], f"after the conversation: {talk[2]}",
                           (f"done {_plural(r.get('runs') or 0, 'time')}, last {_day(r.get('ts'))}" + (f": {', '.join(map(str, wpm))} words a minute" if wpm else "")
                            + f" (get_result drill:{uid}/talk)") if r.get("ts") else "not done yet", part_href(uid, "speak", "talk")))
    names = [p["id"] for p in parts]
    return {"brief": f"{len([d for d in drills if d[0] != 'talk'])} drills" + (", a guided dialogue" if dl else "") + ", the mission, Say it again" + (", a short talk" if talk else ""),
            "head": ["Drills are said aloud, checked by the words heard (not pronunciation). A new scene: drills; they freeze: the guided "
                     "dialogue, then with less help; ready alone: the mission.",
                     "Only the mission moves the section (Test out's conversation too): their best, the share of its goals needed less "
                     "their mistakes on the unit's grammar per turn; it needs 2 turns, feedback and (voice set up) at most a third of their words typed. "
                     "Nothing else here does, nor the Speak page.",
                     "In a conversation they speak or type; Again, Slower, English and (not in a guided dialogue) a Hint sit under the "
                     "partner's line (their Hide text keeps it unread until answered); what was heard shows with Redo and Edit before it goes. A guided turn's Show it in English / in "
                     "German gives more help: send them there before you give the German. End & feedback reports it, with how many turns "
                     "were typed and the help used; one left by the back arrow isn't kept.",
                     "A drill run goes with the card's Submit (or in passing). An address opens the step at its part; only their Start "
                     "starts a conversation." + (f" Drills and Say it again: {STT_MISSING}." if stt_state(k.de) == "missing" else "")],
            "parts": parts, "order": names}


HELP_NAME = {"task": "the task only", "guide": "the English guide", "model": "the German shown"}


def how_brief(rec, full=False):
    """How the learner's turns of a conversation were made, from each turn's `how` (speak.js howNow, deutsch._how): said,
    typed, or said and then put right by typing, and the help used on the partner's lines; full (res_speak) adds Again
    and Slower, how long they took to start answering and the pace of what was said. "" for a record without them (a
    card's conversation, or one from before they were kept): nothing is known, so nothing is claimed."""
    mine = [t for t in rec.get("turns") or [] if isinstance(t, dict) and t.get("who") == "you"]
    hows = [t["how"] for t in mine if isinstance(t.get("how"), dict)]
    if not hows:
        return ""
    n = len(hows)
    made = lambda m: sum(1 for h in hows if h.get("mode") == m)
    used = lambda k: sum(1 for h in hows if isinstance(h.get("help"), dict) and h["help"].get(k))
    typed, edited = made("typed"), made("edited")
    out = ["every turn typed, none said" if typed == n else f"{typed} of {n} turns typed (not said)"] if typed else []
    if edited:
        out.append(f"{edited} of {n} said then corrected by typing")
    if not typed and not edited:
        out.append("every turn said")
    names = (("en", "its English shown"), ("hint", "a hint taken"), ("text", "its hidden text shown")) + ((("slower", "played slower"), ("again", "played again")) if full else ())
    helps = [f"{what} on {used(k)}" for k, what in names if used(k)]
    out.append(f"help on the partner's lines ({n} answered): " + ", ".join(helps) if helps else "no help used on the partner's lines")
    if full:
        waits = sorted(h["wait"] for h in hows if isinstance(h.get("wait"), (int, float)) and not isinstance(h.get("wait"), bool))
        if waits:
            out.append(f"started answering {round(waits[len(waits) // 2])} s after the partner's line (median; longest {round(waits[-1])} s)")
        wpm = (rec.get("stats") or {}).get("wpm") if isinstance(rec.get("stats"), dict) else None
        if isinstance(wpm, (int, float)) and not isinstance(wpm, bool) and typed < n:
            out.append(f"{round(wpm)} words a minute in what they said")
    return "; ".join(out)


def talk_brief(rec):
    """A kept conversation's result in a few words (a report line, get_unit): what help it had, then its turns right (a
    guided dialogue) or its goals, level and mistakes, or that no feedback was written and why; a Test out's part. The
    detail is res_speak's."""
    from deutsch import _errors_kept, _goals_counted, goals_needed, band_name
    if not isinstance(rec, dict):
        return "its record is gone"
    mine = [t for t in rec.get("turns") or [] if isinstance(t, dict) and t.get("who") == "you"]
    d = rec.get("debrief") if isinstance(rec.get("debrief"), dict) else None
    out = [f"with {HELP_NAME.get(rec['help'], rec['help'])}"] if rec.get("help") in HELP_NAME else []
    turns = [t for t in (d or {}).get("turns") or [] if isinstance(t, dict)]
    if not d:
        out.append("its feedback couldn't be written (its page's Get feedback again writes it)" if rec.get("debrief_error") else
                   f"too short for feedback ({_plural(len(mine), 'turn')} of theirs): nothing was judged")
    elif rec.get("mode") == "guided" and turns:
        lv = list(HELP_NAME)
        base = lv.index(rec["help"]) if rec.get("help") in lv else 0
        more = sum(1 for t in mine if isinstance(t.get("aid"), dict) and t["aid"].get("help") in lv and lv.index(t["aid"]["help"]) > base)
        out.append(f"{sum(1 for t in turns if t.get('ok'))} of {len(turns)} turns right" + (f", {more} with more help shown" if more else ""))
    else:
        goals = [g for g in rec.get("goals") or [] if isinstance(g, dict) and not g.get("optional")]
        if goals:
            met = len(_goals_counted(d.get("goals_met"), rec["goals"]))
            out.append(f"{met} of {len(goals)} goals met" + (f" ({goals_needed(len(goals))} needed)" if rec.get("mode") == "mission" else ""))
        if isinstance(d.get("band"), (int, float)) and d["band"] > 0:
            out.append(f"level {band_name(float(d['band']))}")
        out.append(_plural(len(_errors_kept(rec)), "mistake"))
    if how_brief(rec):  # (typed or said, and the help on the partner's lines: what the result is worth as speaking)
        out.append("how they answered: " + how_brief(rec))
    if rec.get("mostly_typed"):  # (deutsch.TYPED_MAX: reviewed, but no step, score, Test out or evidence)
        out.append("more than a third typed, so it doesn't count as speaking")
    if isinstance(rec.get("clear"), dict):
        out.append(clear_brief(rec["clear"]))
    return ", ".join(out)


def clear_brief(c):
    """A Test out's speaking part, as its conversation's page says it (speak.js testoutCard)."""
    return "Test out's speaking part: " + ("passed" if c.get("ok") else f"too short to count ({c.get('turns') or 0} turns of theirs, it needs "
                                           f"{c.get('min_turns')})" if c.get("short") else "more than a third typed, so not counted" if c.get("typed")
                                           else "not passed") + ("" if c.get("short") or c.get("typed") else f" ({_pc(c.get('score'))})")


# ----------------------------------------------------------------------------- writing (the Write step, the Write page)
# A text's record (writing/<id>.json) keeps what it was written for (deutsch.WRITE_KINDS, `kind`); older ones are told
# apart by their unit and Test out flag.
WRITE_WHAT = {"free": "free writing", "exam": "an exam-style task, as practice", "pruefung": "a Prüfung's Schreiben (it counts for the Prüfung)",
              "test": "a practice test's Schreiben"}
FEEDBACK_SEEN = ("After Get feedback the page shows (the app's own; don't repeat it): the level shown, four criteria 0-4 (task, "
                 "coherence, vocabulary, structures), each correction with why and its point, phrases to sound more advanced, the "
                 "corrected text, a model answer one level up and a next focus. The corrections become mistakes on their points, and "
                 "review cards when their settings add them. Check again marks the edited text as a new text, a rewrite of the last.")


def text_kind(rec):
    """What a text was written for: its record's kind, or for an older record its Test out flag and unit."""
    k = rec.get("kind")
    return k if k else "testout" if rec.get("testout") else "unit" if rec.get("unit") else None


def text_what(de, rec):
    """A text in a few words, for a report and the lookups: "the writing task of Hallo! (a1-01)", "free writing",
    "an exam-style task, as practice, B1 "Aufgabe 2: ein Forumsbeitrag"" …"""
    k, uid = text_kind(rec), rec.get("unit")
    unit = f"{de.meta[uid]['title']} ({uid})" if uid in de.meta else str(uid or "")
    if k == "unit":
        return f"the writing task of {unit}"
    if k == "testout":
        return f"Test out's short text, {unit}"
    lab, L = _clean(rec.get("label") or rec.get("title"), 60), rec.get("level") or ""
    if k == "pruefung":
        return f"the {L} Prüfung's Schreiben, \"{lab}\" (it counts for the Prüfung)".replace("the  ", "a ")
    if k in WRITE_WHAT:
        return WRITE_WHAT[k] + ("" if k == "free" else f", {L} \"{lab}\"".replace(",  ", ", "))
    return f"a text, \"{_clean(rec.get('title'), 60)}\""


def text_unit_score(de, rec, data=None):
    """A text on a unit's task as the write section counts it (deutsch.text_score) -> (score, mistakes on the unit's
    grammar, the words it needs), or None for a text on no unit."""
    uid = rec.get("unit")
    u = de.unit(uid) if uid in de.meta else None
    if not u:
        return None
    s = de._clear_summary("write", rec)
    if not s:
        return None
    data = data or de._clear_data(de.state())
    mw = (u.get("write") or {}).get("min_words") or 20
    score, n = de.text_score(s, {g["id"] for g in u.get("grammar") or []}, data, mw)
    return score, n, de.write_min(mw)


def _band(b):
    """A band (1.0-5.99) as the page shows it, "A2+"; "?" for none."""
    from deutsch import band_name
    return band_name(float(b)) if isinstance(b, (int, float)) and not isinstance(b, bool) and b > 0 else "?"


def _scores(fb):
    sc = fb.get("scores") if isinstance(fb.get("scores"), dict) else {}
    return ", ".join(f"{k} {sc[k]}/4" for k in ("task", "coherence", "vocabulary", "structures") if isinstance(sc.get(k), (int, float)))


def step_write(k):
    from deutsch import CLEAR_BARS, _read_json
    w = k.u.get("write") or {}
    mw = w.get("min_words") or 20
    floor = k.de.write_min(mw)
    texts = [x for x in k.de._listing("writing") if x.get("unit") == k.uid]
    data = k.de._clear_data(k.st)
    parts = [_part("task", "Writing task", f"\"{_clean(w.get('task_de'), 200)}\" ({_clean(w.get('task_en'), ITEM)}); points: "
                   + "; ".join(_clean(p, 60) for p in w.get("points") or []) + f"; asks about {mw} words, counts from {floor}",
                   f"{_plural(len(texts), 'text')} on it" if texts else "no text yet", part_href(k.uid, "write"))]
    for x in texts[:5]:  # (newest first: each with what it scores for the section, and the address that writes it again)
        rec = _read_json(k.de.prog / "writing" / f"{x['id']}.json", {}) if re.fullmatch(r"[\w-]{1,40}", str(x.get("id") or "")) else {}
        sc = text_unit_score(k.de, rec, data) if rec else None
        parts.append(_part(f"write:{x['id']}", f"their text of {_day(x.get('ts'))}" + (" (Test out)" if text_kind(rec) == "testout" else "")
                           + (f", a rewrite of write:{rec['rewrite_of']}" if rec.get("rewrite_of") else ""),
                           f"{x.get('words') or 0} words, level shown {_band(x.get('band'))}",
                           (f"{_pc(sc[0])} for the section, {_plural(sc[1], 'mistake')} on this unit's grammar" + (f" (under {sc[2]} words: 0)" if (x.get("words") or 0) < sc[2] else "")
                            if sc else "not marked") + f" (get_result write:{x['id']})", f"#/de/write/{x['id']}?rewrite=1"))
    return {"brief": f"the task \"{_clean(w.get('task_en'), 70)}\", about {mw} words",
            "head": ["One task: they write in the box and press Get feedback (from 10 words); it reports itself (no Submit). The step keeps "
                     "the text and its feedback while another card is on stage: ask for the rewrite here. A past text written again: "
                     "#/de/write/<id>?rewrite=1 (the text in the box, its feedback under it).",
                     FEEDBACK_SEEN,
                     f"The write section ({_pc(CLEAR_BARS['write'])}): their best text on this task (this step, the Write page's ?unit=, "
                     f"Test out's text; never free writing, an exam task or a card of yours): 0 under {floor} words (half the task's, at "
                     "least 10), else 100% less one share per sentence for each mistake on this unit's grammar. Other mistakes don't "
                     "lower it: read the feedback before you agree a text is mastered."],
            "parts": parts}


CHECK_GRAMMAR, CHECK_WORDS = 12, 8  # (unit.js runCheck: its grammar exercises and its words, drawn afresh each try, a failed try's last)


def try_line(t, when=True):
    """One try of a Check or a written test: its score, right of how many, when, its active time."""
    return (f"{_pc(t.get('score'))}" + (f" ({t['right']} of {t['n']} right)" if isinstance(t.get("right"), int) and isinstance(t.get("n"), int) else "")
            + (f", {_day(t.get('ts'))}" if when else "") + (f", {max(1, round(t['secs'] / 60))} min" if isinstance(t.get("secs"), int) and t["secs"] > 0 else ""))


def step_check(k):
    from deutsch import PASS
    c = k.prog.get("check") or {}
    tries = [t for t in c.get("tries") or [] if isinstance(t, dict)]
    g = sum(len(x.get("exercises") or []) for x in k.u.get("grammar") or [])
    w = sum(1 for x in k.u.get("words") or [] if x.get("pos") != "num")
    state = (f"{_plural(len(tries), 'try', 'tries')}, best {_pc(c.get('best'))}" + (f", passed {_day(c['passed'])}" if c.get("passed") else ", not passed")
             + (f"; the last {try_line(tries[-1])}" + (" (Test out's)" if tries[-1].get("testout") else "") if tries else "")) if tries else "not taken yet"
    parts = [_part("check", "The Check", "they press Start (one left unfinished in their browser opens where it was)", state, part_href(k.uid, "check"))]
    for t in tries[-3:][::-1]:  # (its last results: each opens as the learner saw it, and its wrong answers are get_result's)
        at = int(t.get("ts") or 0)
        parts.append(_part(f"try:{at}", f"Result of {_day(at)}", try_line(t, when=False) + (", passed" if (t.get("score") or 0) >= PASS else ", not passed")
                           + (f"; points missed: {', '.join(_clean(x, 30) for x in t['missed'][:5])}" if t.get("missed") else ""),
                           f"get_result check:{k.uid}@{at}", f"#/de/unit/{k.uid}/check?try={at}"))
    return {"brief": f"20 questions, {_pc(PASS)} passes",
            "head": [f"20 questions drawn afresh each try: {CHECK_GRAMMAR} of the unit's {g} grammar exercises (More practice's too) and "
                     f"{CHECK_WORDS} of its words (of {w}) typed in German from the English, a noun with its article; a retake after a failed "
                     "try asks first what that try didn't. A test: each is marked right or wrong as they answer, with no key, explanation, "
                     "hint or English line (those come with the result); Finish once all 20 are answered. One left unfinished waits in "
                     "their browser and opens where it was (Start over: new questions).",
                     f"{_pc(PASS)} passes; they may take it as often as they like. Passing moves the current unit on (it isn't your "
                     "sign-off); when every unit of the level is then clear, its result offers the level's Prüfung (look_up pruefung). "
                     "It reports itself when finished: get_result check:<unit>@<when> has each wrong answer, what they wrote and the key."],
            "parts": parts}


def real_state(r):
    """A Real German item marked done (state.json units.<id>.real[url]): when, the minutes and their note."""
    return (f"marked done {_day(r.get('ts'))}, {round(r.get('minutes') or 0)} min" + (f"; their note: \"{_clean(r.get('note'), 120)}\"" if r.get("note") else ", no note")) if r else "not done"


def step_real(k):
    st, uid = k.st, k.uid
    done = k.prog.get("real") or {}
    items = k.u.get("real") or []
    parts = []
    for x in items:
        parts.append(_part(x.get("url"), f"\"{_clean(x.get('title'), 60)}\" ({x.get('source')}, {x.get('kind')}, about {x.get('minutes')} min)",
                           "task: " + _clean(x.get("task"), 140), real_state(done.get(x.get("url"))), part_href(uid, "real")))
    pod = k.de.podcast_for(st, uid)
    heard = pod.get("listened") or {}
    for x in pod.get("lessons") or []:
        h = heard.get(x.get("id"))
        parts.append(_part(x.get("id"), f"{pod.get('title')} {x.get('season')}.{x.get('n', 0):02d} \"{_clean(x.get('title'), 50)}\"", f"a podcast lesson, {x.get('minutes')} min",
                           (f"heard {_day(h.get('ts'))}" + ("" if h.get("minutes") else " (ticked as heard before)")) if h else "not heard", part_href(uid, "real")))
    n_done = sum(1 for x in items if x.get("url") in done)
    lessons = pod.get("lessons") or []
    return {"brief": f"{_plural(len(items), 'item')} ({n_done} done), {_plural(len(lessons), 'podcast lesson')}" + (f" ({len(heard)} heard)" if lessons else ""),
            "head": ["Beside the steps, outside the sections: real German on other sites, each with a task. They open it, do the task, "
                     "then Mark done with the minutes and an optional note (it counts as listening and reading time); Change and Undo. "
                     "Under them the podcast lessons that go with the unit, ticked when heard (Catching up ticks without time).",
                     "Marked done is their word, with no result: to see what they took from one, a short card on its task. Submit sends "
                     f"what they marked (get_result real:{uid}: the tasks and their notes)."],
            "parts": parts}


def step_testout(k):
    from deutsch import TESTOUT_MIN_TURNS, TESTOUT_GOALS, CLEAR_BARS, PASS, goals_needed
    view = k.de._testout_view(k.prog) or {}
    n_goals = min(TESTOUT_GOALS, len((k.u.get("speak") or {}).get("goals") or [])) or TESTOUT_GOALS  # (the mission's first goals: deutsch)
    got = view.get("parts") or {}
    w = k.u.get("write") or {}
    floor = k.de.write_min(w.get("min_words"))

    def state(p):  # (its latest try: score against its bar, passed or not; the Check passed the usual way counts)
        from deutsch import _read_json
        v = got.get(p)
        if not isinstance(v, dict):
            return "not tried"
        short = v.get("short")
        if p == "write" and not v.get("ok") and re.fullmatch(r"[\w-]{1,40}", str(v.get("id") or "")):  # (a text under its words scores 0)
            short = ((_read_json(k.de.prog / "writing" / f"{v['id']}.json", {}) or {}).get("words") or 0) < floor
        return ("passed" if v.get("ok") else "too short" if short else "not passed yet") + f", {_pc(v.get('score'))}" \
            + (" (the unit's own Check, passed)" if v.get("from") == "check" else "") + (f", {_plural(v['mistakes'], 'mistake')} on the unit's grammar" if v.get("mistakes") else "") \
            + (f" (get_result write:{v['id']})" if p == "write" and v.get("id") else f" (get_result speak:{v['id']})" if p == "speak" and v.get("id") else "")
    parts = [_part("check", "Its Check", f"the unit's Check (20 questions), {_pc(PASS)} passes; started on the page", state("check"), part_href(k.uid, "testout")),
             _part("speak", "A short conversation", f"on the mission's first {n_goals} goals ({goals_needed(n_goals)} needed), at least {TESTOUT_MIN_TURNS} turns of theirs, few mistakes on the "
                   f"unit's grammar ({_pc(CLEAR_BARS['speak'])}); they press Start speaking", state("speak"), part_href(k.uid, "testout")),
             _part("write", "A short text", f"the unit's writing task, at least {floor} words, scored as the write section is ({_pc(CLEAR_BARS['write'])}); "
                   "opens with its box ready", state("write"), part_href(k.uid, "testout", "write"))]
    clear = k.de._clear(k.st, k.uid) and not view.get("done")
    left = [x["name"].lower() for x in parts if not str(x["state"]).startswith("passed")]
    return {"brief": ("clear already: nothing to test out of" if clear else "the Check, a short conversation and a short text, for a unit they already know")
            + (" · tested out" if view.get("done") else ""),
            "head": ["For a unit they already know that isn't clear (on a clear unit the page says there's nothing to test out of, and "
                     "open_page refuses it). Each part is started on the page and reports itself (\"Test out\" and whether it passed); "
                     "one not passed can be taken again. Its Check is the unit's Check: passing it there passes the unit's Check and "
                     "moves the course on, and the unit's Check passed before counts.",
                     "All three passed: the unit is clear, every section of it ready for you to mark, and its words go into Review as "
                     "known (spread over the next weeks), without using the day's new words."
                     + (f" Tested out {_day(view['done'].get('ts'))}." if isinstance(view.get("done"), dict) else
                        " This unit is clear already." if clear else f" Still to pass: {', '.join(left)}." if view and left else "")],
            "parts": parts}


STEPS = {"words": step_words, "grammar": step_grammar, "read": step_read, "sounds": step_sounds, "speak": step_speak, "write": step_write,
         "check": step_check, "real": step_real, "testout": step_testout}


def steps_of(de, uid):
    """The steps the unit's page has, in its order: its own (deutsch.unit_steps), Real German when it has any, Test out."""
    u = de.unit(uid) or {}
    have = list(de.unit_steps(uid))
    if u.get("real") or de.podcast_for(de.state(), uid).get("lessons"):
        have.append("real")
    return [s for s in ORDER if s in have] + (["testout"] if have else [])


def parts_of(ag, uid, step):
    """A step's parts' ids (for an address's ?part=: only those the page can be pointed at)."""
    if uid not in ag.de.meta or step not in STEPS:
        return []
    return [p["id"] for p in STEPS[step](K(ag, uid))["parts"] if p["id"] in POINTABLE.get(step, ())]


def part_name(ag, uid, step, part):
    return next((p["name"] for p in STEPS[step](K(ag, uid))["parts"] if p["id"] == part), part)


def _part_line(p):
    return f"- {p['name']}" + (f": {p['what']}" if p["what"] else "") + (f" · {p['state']}" if p["state"] else "") + (f" · {p['href']}" if p["href"] else "")


def unit(ag, uid, step=None):
    """get_unit: a unit's step in full (what it has, how far they got in each part, each part's address), or one line per
    step. ValueError for an id the course doesn't have."""
    de = ag.de
    uid = str(uid or "").strip()
    if uid not in de.meta or not de.unit(uid):
        raise ValueError(f"There's no unit {uid[:20]!r} in the course (course names the current one; ids are like a1-03).")
    steps = steps_of(de, uid)
    k = K(ag, uid)
    m = k.meta
    title = f"{m['title']} ({uid}), {m['level']} unit {m['n']}"
    if step:
        step = str(step).strip().lower()
        if step not in steps:
            raise ValueError(f"{uid} has no step {step!r} (its steps: {', '.join(steps)}).")
        s = STEPS[step](k)
        sec = k.section(step)
        lines = [f"{NAME[step]} step of {title}" + (f" · {sec}" if sec else " · no section of its own"), *s["head"], "Parts:"]
        lines += [_part_line(p) for p in s["parts"]] or ["- none"]
        return capped("\n".join(lines), more=f"the step's page {part_href(uid, step)}")
    lines = [f"{title}. Its steps, in the page's order (each a card of its own; the section it counts for):"]
    for st in steps:
        try:
            s = STEPS[st](k)
        except Exception as e:  # (one step that can't be read doesn't hide the others)
            s = {"brief": f"couldn't be read ({type(e).__name__})"}
        sec = k.section(st)
        lines.append(f"- {st}: {s['brief']}" + (f" · {sec.split(' (')[0]}" if sec else "") + f" · {part_href(uid, st)}")
    lines.append("For a step's parts, how far they got in each and their addresses: get_unit with that step.")
    return capped("\n".join(lines), more="get_unit with one step")


# ----------------------------------------------------------------------------- catalogs (look_up)

def cat_settings(ag, **_):
    de = ag.de
    st = de.state()
    s = st.get("settings") or {}
    from deutsch import explain_language, _today
    mins = round(sum(v for v in ((st.get("time") or {}).get(_today()) or {}).values() if isinstance(v, (int, float))))
    try:
        nb = de.new_budget(de.cards(), st)
        new = f"{s.get('daily_new')} a day (today {nb.get('words', 0)} started, {max(0, nb.get('left') or 0)} more allowed)"
    except Exception:
        new = f"{s.get('daily_new')} a day"
    voice = {"ready": "set up", "idle": "set up", "starting": "set up", "missing": "not set up (they set it up on #/de/speak, a one-time "
             "download): the drills, Sounds, Say it again and Review's Say it can't run; a conversation can be typed",
             "installing": "being installed now", "error": "set up, but it failed to start"}.get(voice := stt_state(de), f"unknown ({voice})")
    return "\n".join([
        f"Daily time goal: {s.get('daily_minutes')} min; studied today: {mins} min.",
        f"Review: at most {s.get('daily_reviews') or 'no limit on'} cards a day; new words: {new}.",
        f"Explanations: {explain_language(de, st)} (their setting: {s.get('explain_lang')}).",
        f"Mistakes become review cards by themselves: {'yes' if s.get('auto_cards') else 'no'}.",
        f"Old words asked in sentences (Review): {'on' if s.get('evolve_cards') else 'off'}.",
        f"Speaking: corrections {s.get('corrections')} ({'a fix under each turn' if s.get('corrections') == 'live' else 'in the feedback only'}); "
        f"turns {'hands-free' if s.get('turns') != 'hold' else 'hold Space to talk'}; partner model {s.get('talk_model')}.",
        f"Speech recognition: {voice}.",
        "They change these on #/de/settings (open_page); you can't change them yourself."])


def cat_word_bank(ag, level=None, id=None, offset=None, **_):
    de = ag.de
    if id:  # (one pack: its words, met or not, and what today's new words allow)
        lvl, p = next(((L, p) for L, ps in de.wordbank().items() for p in ps if p.get("id") == id), (None, None))
        if not p:
            raise ValueError(f"There's no word bank pack {str(id)[:40]!r} (look_up word_bank with a level lists them).")
        cards = de.cards()
        try:
            nb = de.new_budget(cards, de.state())
        except Exception:
            nb = None
        batch, unseen = words_today(p["words"], cards, nb)
        ws = word_states(de, p["words"])
        return "\n".join([f"{p['title']} ({_clean(p.get('title_en'), 60)}), the {lvl} word bank, {len(p['words'])} words · #/de/words/{lvl}/{id}",
                          "Learnt as a unit's words (met, then typed; the same daily new words), then kept in Review; no unit's section: "
                          "they count toward the level's words known. Learn: " + _today_line(batch, unseen, nb) + "."] +
                         [f"{name} ({len(ws[key])}): {_names(ws[key], 60)}" for key, name in (("held", "Held"), ("met", "Met, not held yet"),
                                                                                              ("aside", "Set aside by Review"), ("new", "Not met yet")) if ws[key]])
    out = []
    for b in de.bank_summary():
        if level and b["id"] != level:
            continue
        out.append(f"{b['id']} (#/de/words/{b['id']}): {b['known']} of {b['n']} met, {len(b['packs'])} packs, "
                   f"{sum(1 for p in b['packs'] if p['known'])} started")
        if level:  # (every pack, a page at a time: id: title · met/words; its address #/de/words/<level>/<id>)
            out.append(f"Its packs (id: title · words met of all; a pack opens at #/de/words/{b['id']}/<id>):")
            out += paged([f"- {p['id']}: {_clean(p['title'], 40)} · {p['known']}/{p['n']}" for p in b["packs"]], offset,
                         f"look_up word_bank level {b['id']}", BANK_PAGE)
    return "\n".join(out or ["The word bank has nothing" + (f" for {level}" if level else "") + "."]) + ("\nWith id: a pack's words." if level else "\nWith level: its packs.")


def review_set(de, cards, id):
    """A set of their review cards the teacher may open (deutsch.PICKS, picked): `id` is <set>[:<topic>]. Its cards as
    they'd be asked, a line each with what a choice needs (kind, topic, when it is due, lapses, how likely it is
    remembered now), and the address that opens them."""
    from urllib.parse import quote
    from deutsch import PICKS, PICK_N, PICK_MAX, _card_name
    import srs
    pick, _, topic = str(id or "").partition(":")
    pick, topic = pick.strip().lower(), " ".join(topic.split())[:60]
    if pick not in PICKS:
        raise ValueError(f"A set is {', '.join(PICKS)}, with :<topic> to narrow it (mistakes:Dativ, words:a1-03), not {str(id)[:40]!r}.")
    rows, of = de.picked(cards, pick, topic, PICK_MAX)
    href = f"#/de/review?pick={pick}" + (f"&topic={quote(topic)}" if topic else "")
    if not rows:
        return f"Review set \"{PICKS[pick]}{' about ' + topic if topic else ''}\": none of their cards can be asked now (a card answered today waits a day)."
    now = time.time()

    def due(c):
        d = ((c.get("due") or 0) - now) / 86400
        return "due now" if d <= 0 else "due today" if d < 1 else f"due in {round(d)} d"
    return "\n".join(
        [f"Review set \"{PICKS[pick]}{' about ' + topic if topic else ''}\": {_plural(of, 'card')} can be asked now, "
         f"{'the most forgotten' if pick == 'lapsed' else 'the closest to being forgotten'} first. Open {href}&n=<how many, 1-{PICK_MAX}; {PICK_N} without it>: "
         "it asks the first n, due or not, graded as any review (early, a right answer gains less; a slip is a lapse)."]
        + [f"{i}. {_clean(_card_name(c), 50)} ({c.get('kind')}" + (f", {_clean(c.get('topic') or c.get('unit'), 30)}" if c.get("topic") or c.get("unit") else "") + f") · {due(c)}"
           + (f" · {_plural(c['lapses'], 'lapse')}" if c.get("lapses") else "") + f" · recall {_pc(srs.recall(c, now))}" for i, c in enumerate(rows, 1)]
        + ([f"… and {of - len(rows)} more: narrow it with :<topic>."] if of > len(rows) else []))


def cat_review(ag, id=None, **_):
    """Review as it stands for them (deutsch.card_stats, the card list's folds), and how it asks; with `id`, a set of
    its cards to ask now (review_set)."""
    from deutsch import _card_name, AHEAD_BATCH, PICKS
    de = ag.de
    st, cards = de.state(), de.cards()
    if id:
        return review_set(de, cards, id)
    cs = de.card_stats(cards, st)
    lim = st["settings"].get("daily_reviews")
    now = (f"{cs['due']} due now" + (f" (today's limit: at most {lim} review cards a day)" if lim else "") +
           (f"; {cs['waiting']} more due past that limit, theirs to choose: #/de/review?more" if cs["waiting"] else "") +
           (f"; nothing due: {min(cs['ahead'], AHEAD_BATCH)} can be done ahead of their day: #/de/review?ahead" if not cs["due"] and not cs["waiting"] and cs["ahead"] else "") +
           f"; {cs['learning']} still being learnt; {cs['tomorrow']} for the next 24 hours.")
    lines = ["Review (#/de/review): spaced repetition of their cards: the words they learnt (English to German, a noun with its article), "
             "their own mistakes (from conversations, texts and cheat-sheet practice, rewritten as say it in German, fill the gap or "
             "correct the sentence; one from a conversation is answered aloud) and phrases. Typed, or said (Say it); a word and a "
             "rewritten mistake are marked by their answer, the rest they grade (Again, Hard, Good, Easy). A sitting takes 60 at most.",
             f"Now: {now}",
             f"Cards: {cs['total']}; {cs['known']} words known (stable 3+ weeks; a unit's words count as held from 3 days and an answer on a later day); "
             f"{cs['mistakes']} mistake cards."]
    if cs.get("retired"):
        lines.append(f"Known for good ({cs['retired']}): never forgotten and next review 100 days or more away, so out of Review; still "
                     "held and known; back when missed in a Check, a level test, Vocabulary or a Words session, looked up in a text, added again "
                     "or named in feedback, or with Bring back on #/de/review/cards.")
    if cs.get("folded"):
        lines.append(f"Practised inside a phrase card ({cs['folded']}): out of Review, still held and known; back when that card is "
                     "missed, answered without the word or leaves Review, or with Bring back on #/de/review/cards.")
    up = de.upkeep_status(st)  # (the daily tidy-up, upkeep.py: only when it changed something or failed)
    ctx = de.sentence_ctx(st, cards)  # (words asked inside sentences: sentences.py; a line only when it says something)
    if ctx:
        import sentences
        # (the words that have a sentence to be asked in, not the ones that could: a word with none is asked alone)
        n = sum(1 for c in cards.values() if sentences.evolved(c, ctx) and sentences.pool(de, c, ctx))
        if n:
            lines.append(f"Asked inside a sentence ({n}): words known (3+ weeks) of a level behind theirs ({ctx['gate']}) take turns with "
                         "being asked alone, in sentences of a later level (their setting, on #/de/settings).")
    if up and (any(up.get(k) for k in ("retired", "unfolded", "merged", "folded", "sentences")) or up.get("error")):
        from upkeep import summary
        lines.append(f"Last tidy-up of their cards {up['day']}: {summary(up)}" + (f"; Claude failed ({up['error'][:80]})" if up.get("error") else "")
                     + "; each change listed with Undo on #/de/review/cards.")
    aside = [c for c in cards.values() if c.get("leech") and c.get("suspended")]
    if aside:
        lines.append(f"Set aside ({len(aside)}), forgotten again past 3 lapses: out of their reviews (and their unit's words) until they bring "
                     "one back on #/de/review/cards: " + "; ".join(f"{_card_name(c)} ({c.get('lapses')} lapses)" for c in aside[:10]))
    if cs["queued"]:
        lines.append(f"Waiting to start ({cs['queued']}): added past the day's new cards; they start by themselves, or Start now on #/de/review/cards.")
    parked = {}
    for c in cards.values():
        if c.get("state") == "parked" and not c.get("suspended"):
            L = c.get("parked_for") or c.get("level") or "?"
            parked[L] = parked.get(L, 0) + 1
    if parked:
        lines.append("Parked for a later level (mistakes and phrases on what it teaches: they come in when they reach it, or Bring in now on "
                     "#/de/review/cards): " + ", ".join(f"{L} {n}" for L, n in sorted(parked.items())))
    lines.append(f"A set of your choosing, asked now whether due or not: look_up review with id <{'|'.join(PICKS)}>[:<topic>] lists its cards "
                 "and gives the address that opens them.")
    lines.append("What they answered in a sitting they submitted, and the cards answered Again: get_result handin:review@… (its report).")
    return "\n".join(lines)


def cat_vocabulary(ag, level=None, **_):
    """The Vocabulary page: how strong their words are (vocab.py), the weakest, and the addresses of its exercises."""
    from deutsch import LEVELS as LV
    de = ag.de
    st = de.state()
    mine = level or (de.level_label(st) or "A1")[:2]
    mine = mine if mine in LV else "A1"
    upto = LV[:LV.index(mine) + 1]
    rows = [r for r in de.vocab_rows().values() if r["level"] in upto]
    count = lambda c: sum(1 for r in rows if r["cls"] == c)
    heads = de.vocab_catalog()["entries"]
    weak = sorted((r for r in rows if r["cls"] == "weak"), key=lambda r: r["value"] or 0)
    low = lambda r: [p for p, v in (r.get("parts") or {}).items() if v < 0.5]
    cur = de.current_unit(st)
    return "\n".join([
        "Vocabulary (#/de/vocab): every word of the course, practised as cards: the English, and the German typed (a noun's singular "
        "and plural, each with its article); a word missed comes back at the end, up to 3 times. Its end shows articles, plurals "
        "and words wrong. Apart from Review: it keeps its own strength per word (new, weak, shaky, strong) and never changes a "
        "review card (except that a word known for good comes back when it is got wrong here) or a unit's section. For articles and plurals, or to probe a unit's words; not to make words held.",
        f"Their words, {'-'.join(dict.fromkeys([upto[0], upto[-1]]))} ({len(rows)}): {count('strong')} strong, {count('shaky')} shaky, "
        f"{count('weak')} weak, {count('new')} not practised.",
        "The weakest: " + ("; ".join(f"{heads[r['key']]['head']}" + (f" ({', '.join(low(r))})" if low(r) else "") for r in weak[:10]) or "none"),
        "Exercises (the page's own choices; it starts at once): #/de/vocab?weak (their 20 weakest); #/de/vocab?units=<unit id,…> or "
        "?levels=<A1,…>, with &which=mixed|weak|shaky|new|review|all (review: the words met that Review still asks; new: not "
        "practised here yet; all: every word, met or not), &amount=<1-100>, &kind=noun" +
        (f"; e.g. the current unit's words they have met: #/de/vocab?units={cur}&which=review&amount=20" if cur else "") + ".",
        "An exercise they submitted: its report names the words wrong and which part (article, plural, word); get_result handin:vocab@… "
        "has what they typed."])


def _bank(de, sid, bid):
    """A cheat-sheet block's question bank (sheet_practice.py) as it stands: (questions, this run's answered, right), or None."""
    try:
        data = de.sheet_practice.load(sid, bid)
    except Exception:  # (a file that can't be read: the page says so when it opens)
        return None
    ans = (data.get("run") or {}).get("answers") or {}
    return len(data.get("questions") or []), len(ans), sum(1 for a in ans.values() if isinstance(a, dict) and a.get("ok"))


def cat_cheat_sheets(ag, level=None, id=None, **_):
    de = ag.de
    sid = (id or (level or "")).lower()
    if sid:
        sh = de.sheet(sid)
        if not sh:
            raise ValueError(f"There's no cheat sheet {sid!r} (look_up cheat_sheets lists them).")
        lines = [f"{sh.get('title') or sid} (#/de/grammar/sheets/{sid}; ?block=<id> opens it at a block; printable). Each block has its "
                 "practice (+ /<block id>/practice): a bank of questions Claude writes for them, 15 the first time (a short wait), "
                 "Generate 10 more up to 100, done in runs; ?n=10|20|30|50 and ?order=weak|new|random on its address pick a run's "
                 "size and order (Weakest first, Not tried first), ?show=history every answer by run. Reset starts a new run. A wrong "
                 "answer becomes a review card and a mistake on the block's rule; none of it moves a unit's section. Detail: get_result "
                 "sheet:<sheet>/<block>. Its blocks:"]
        blocks = sh.get("blocks") or []
        for b in blocks[:LIST_MAX]:
            bank = _bank(de, sid, b.get("id"))
            lines.append(f"- {b.get('id')}: {_clean(b.get('title'), 50)}" + (f" (rules: {', '.join(b['points'][:2])}{' …' if len(b['points']) > 2 else ''})" if b.get("points") else "")
                         + (f" · {bank[0]} questions, run: {bank[1]} answered, {bank[2]} right" if bank and bank[0] else " · not practised yet")
                         + f" · #/de/grammar/sheets/{sid}/{b.get('id')}/practice")
        return "\n".join(lines + ([f"+{len(blocks) - LIST_MAX} more blocks (their ids: {', '.join(x.get('id') for x in blocks[LIST_MAX:])})"] if len(blocks) > LIST_MAX else []))
    lines = [f"- {L.lower()}: the {L} cheat sheet" for L in _LEVELS]
    topics = de.topic_sheets()
    lines += [f"- {x['id']}: {_clean(x.get('title'), 60)} (topic sheet)" for x in topics][:LIST_MAX] + ([f"+{len(topics) - LIST_MAX} more topic sheets: "
                                                                                                         + ", ".join(x["id"] for x in topics[LIST_MAX:])] if len(topics) > LIST_MAX else [])
    return "Cheat sheets (#/de/grammar/sheets/<id>, lower case; with id: its blocks, each with its practice):\n" + "\n".join(lines)


def cat_explainers(ag, level=None, id=None, offset=None, **_):
    """The explainers (the learner's Grammar page calls them that; their address and old name: grammar cards): by level,
    a level's with the rules each is about and how far they got in its exercises, or one."""
    xs = ag.de.explainer_list()
    head = ("Explainers (#/de/grammar/cards/<id>, + /practice for its exercises): one grammar idea shown visually, with exercises of "
            "its own (a wrong one is a mistake on its rule; they don't move a unit's section). Only some rules have one: get_unit "
            "grammar names a unit's. The course's, and any the tutor outside Tandem made for them; you can't make one here.")
    if id:
        c = next((c for c in xs if c.get("id") == id), None)
        if not c:
            raise ValueError(f"There's no explainer {str(id)[:40]!r}" + _near(id, [x.get("id") for x in xs]) + ".")
        return "\n".join([head, f"{c['id']}: {_clean(c.get('title'), 70)} ({c.get('level')}{', made by Claude' if c.get('source') == 'claude' else ''}) · "
                          f"#/de/grammar/cards/{c['id']}", f"About: {_clean(c.get('summary'), 200)}",
                          f"Its rules: {', '.join(c.get('points') or []) or 'none named'}",
                          f"Exercises: {c.get('exercises', 0)}; {c.get('done', 0)} answered, {c.get('right', 0)} right"
                          + (f" (their wrong ones: get_result explainer:{c['id']})" if c.get("done") else "")])
    if level:
        mine = [c for c in xs if c.get("level") == level]
        return "\n".join([head, f"{level} ({len(mine)}):"] + paged([f"- {c['id']}: {_clean(c.get('title'), 50)} · rules {', '.join(c.get('points') or [])[:90] or '-'}"
                                                                    + (f" · {c.get('done')}/{c.get('exercises')} done" if c.get("done") else "") for c in mine],
                                                                   offset, f"look_up explainers level {level}"))
    return "\n".join([head, "Their ids by level (with level: titles, rules, progress; with id: one):"] +
                     [f"- {L} ({len(ids)}): " + ", ".join(ids) for L in _LEVELS if (ids := [c["id"] for c in xs if c.get("level") == L])])


def _near(x, names):
    """ "; the nearest: a, b" for an id that isn't there (or "")."""
    import difflib
    near = difflib.get_close_matches(str(x or "").lower(), [n for n in names if n], n=3, cutoff=0.5)
    return f"; the nearest: {', '.join(near)}" if near else ""


def cat_mistakes(ag, **_):
    """What trips them up (the Grammar page's "What trips you up", deutsch.top_mistakes), with where to work on each."""
    de = ag.de
    st = de.state()
    blocks = sheet_blocks(de)
    rows = de.top_mistakes(st, 8)
    if not rows:
        return "No mistakes recorded yet."
    # (the Grammar refresh: earlier units' points back at spaced intervals, the weak ones first; what Today's line says is
    # left of it, not every point due, which a set done today leaves for the next days)
    left = de.refresh_left(st)
    lines = ["What trips them up, most first (recent mistakes weigh more; the Grammar page #/de/grammar shows it too; the Grammar "
             f"refresh #/de/refresh asks the points of units passed again, spaced, the weak first: {left} question{'' if left == 1 else 's'} left today):"]
    for m in rows:
        lately = f", lately {m['lately']['wrong']} of {m['lately']['of']} wrong" if m.get("lately") else ""
        if m.get("kind") == "grammar":
            ref = f"{m['unit']}/{m['point']}"
            lines.append(f"- {_clean(m['topic'], 60)} [{ref}] {m['n']}×{lately} · practise {m['practise']} · step "
                         f"{grammar_href(m['unit'], m['point'], 'exercises')}" + "".join(f" · explainer {x['id']}" for x in (m.get("explainers") or [])[:1])
                         + (f" · cheat sheet {blocks[ref][0]}" if blocks.get(ref) else "") + f" · their wrong answers: get_result rule:{ref}")
        else:
            lines.append(f"- {_clean(m['topic'], 60)} (a kind of mistake) {m['n']}×{lately}" + (f" · practise {m['practise']}" if m.get("practise") else ""))
    return "\n".join(lines)


# ----------------------------------------------------------------------------- the teacher's cards, Saved, the Playground
# (the playground-cards area of R44). A card of the teacher's is get_card's; a saved card (playground/drills.json: its spec,
# every attempt's score, the last attempt in full) and a Playground session's card (playground/<session id>.json, with
# its own teacher) are looked up here.

def _from(d):
    """Where a saved card came from: one of the teacher's (ag-…#n), a Playground session's, or saved as it was."""
    f = d.get("from") if isinstance(d.get("from"), dict) else {}
    sid = str(f.get("sid") or "")
    return f"from your card {sid}#{f.get('n')}" if sid.startswith("ag-") else "from a Playground session" if sid else "saved as it was"


def _tries(att, n=6):
    xs = [a for a in att if isinstance(a, dict)]
    return ", ".join((f"{_pc(a['score'])}" if isinstance(a.get("score"), (int, float)) else "done") + f" ({_day(a.get('ts'))})" for a in xs[-n:])


def cat_saved(ag, offset=None, **_):
    items = ag.de.playground.drills().get("items") or []
    if not items:
        return ("No saved cards yet. Any card (yours, or a Playground session's) can be saved with the bookmark in its corner, "
                "to do again from Saved (#/de/drills) as often as they like.")
    lines = [f"Saved cards, newest saved first ({len(items)}): the Saved page (#/de/drills), filtered there by kind and level. Each opens "
             "with open_page #/de/drills/<id> (a view, not a card of the day), fresh each time; every attempt reports itself "
             "(\"Saved card …\"); the last attempt in full: get_result saved:<id>."]
    rows = []
    for d in items:
        sp, att = d.get("spec") or {}, d.get("attempts") or []
        rows.append(f"- {d.get('id')} · {sp.get('type')} · {sp.get('level')} · \"{_clean(sp.get('title'), 50)}\" · {_from(d)} · "
                    + (f"done {len(att)}×: {_tries(att, 3)}" if att else "not done yet"))
    return "\n".join(lines + paged(rows, offset, "look_up saved"))


def cat_playground(ag, offset=None, **_):
    pg = ag.de.playground
    xs = [x for x in pg.sessions() if x.get("cards") or x.get("status") == "open"]
    head = ("The Playground (#/de/playground, under Practice; its home opens as a view): timed sessions of 20 to 60 minutes with "
            "its own teacher, who builds cards from the same catalog as yours (and plan, choice and wrap cards) in a conversation "
            "of its own. A session runs only there, outside Tandem: you can't open or start one. Each card they finish there "
            "reaches you as \"Playground session card …\" with their next message; its detail: get_result playground:<session>/<n>.")
    if not xs:
        return head + "\nNo Playground sessions yet."
    return "\n".join([head, f"Their sessions, newest first ({len(xs)}):"] + paged([
        f"- {x['id']} · {_day(x.get('worked') or x.get('created'))} · \"{_clean(x.get('title') or x.get('focus') or 'untitled', 50)}\" · "
        f"{x.get('status')} · {_plural(x.get('cards') or 0, 'card')}" + (f" ({', '.join(x.get('types') or [])})" if x.get("types") else "")
        + (f" · average {_pc(x['score'])}" if isinstance(x.get("score"), (int, float)) else "") for x in xs], offset, "look_up playground"))


def card_brief(spec):
    """A card's task in a line or two (what was asked): its kind, title, level, intro and focus, and how much it holds."""
    sp = spec if isinstance(spec, dict) else {}
    n = {k: len(sp[k]) for k in ("questions", "items", "sentences", "pairs", "beats", "gaps", "fields", "parts", "words", "goals", "tasks")
         if isinstance(sp.get(k), list)}
    return (f"{sp.get('type')} · {sp.get('level')} · \"{_clean(sp.get('title'), 60)}\"" + (f" ({sp['exam']})" if sp.get("exam") else "")
            + (f": {_clean(sp.get('intro'), 200)}" if sp.get("intro") else "") + (f" Focus: {', '.join(map(str, sp.get('focus') or []))}." if sp.get("focus") else "")
            + (" Holds " + ", ".join(f"{v} {k}" for k, v in n.items()) + "." if n else "") + (f" Timer {sp['timer']} s." if sp.get("timer") else ""))


CARD_TEXTS = ("text", "passage", "source", "body", "scenario", "setting", "prompt", "question", "topic")  # (a card's own text or task)
CARD_LISTS = ("items", "questions", "sentences", "pairs", "beats", "gaps", "fields", "parts", "words", "goals", "tasks", "points", "lines", "statements")
_ASK = ("prompt", "q", "question", "en", "front", "task", "text", "say", "line", "statement", "label", "de")
_KEY = ("answers", "answer", "a", "key", "correct", "back", "de", "true")
CARD_ITEMS_SHARE = 1400  # (res_saved, res_playground: a card's items, characters)


def _answer_list(r):
    """A card result's answers as one list, item by item (exercises: [{ok, answer}], read: picks, a form: fields…)."""
    a = (r or {}).get("answers") if isinstance(r, dict) else None
    if isinstance(a, list):
        return a
    if isinstance(a, dict):
        return next((a[k] for k in ("picks", "fields", "parts", "results", "said", "added") if isinstance(a.get(k), list)), None)
    return None


def card_items(spec, r=None, budget=CARD_ITEMS_SHARE):
    """What a card asks, compactly, to teach from: its own text or task (clipped), then each item with what it asks, its
    key and, from the last attempt r, what they answered. [] for a card with none of these."""
    sp = spec if isinstance(spec, dict) else {}
    out = [f"{k.capitalize()}: {_clean(sp[k], 300)}" for k in CARD_TEXTS if isinstance(sp.get(k), str) and sp[k].strip()][:2]
    given = _answer_list(r)
    for k in CARD_LISTS:
        xs = sp.get(k)
        if not isinstance(xs, list) or not xs:
            continue
        rows = []
        for i, x in enumerate(xs):
            if isinstance(x, dict):
                ak = next((a for a in _ASK if isinstance(x.get(a), str) and x[a].strip()), None)
                ask = x[ak] if ak else " / ".join(map(str, x["words"])) if isinstance(x.get("words"), list) else ""
                kk = next((a for a in _KEY if a != ak and x.get(a) not in (None, "", [])), None)
                key = x.get(kk) if kk else None
                if kk == "answer" and isinstance(key, int) and isinstance(x.get("options"), list) and 0 <= key < len(x["options"]):
                    key = x["options"][key]
                key = " | ".join(map(str, key[:2])) if isinstance(key, list) else key
                row = f"{i + 1}. {_clean(ask, 70)}" + (f" (options: {_clean(' / '.join(map(str, x['options'])), 60)})" if isinstance(x.get("options"), list) else "") \
                    + (f" → {_clean(key, 50)}" if key not in (None, "") else "")
            else:
                row = f"{i + 1}. {_clean(x, 80)}"
            g = given[i] if isinstance(given, list) and i < len(given) else None
            if isinstance(g, dict) and ("answer" in g or "ok" in g):
                row += f"; they: \"{_clean(g.get('answer'), 40)}\"" + (" ✓" if g.get("ok") else " ✗" if g.get("ok") is False else "")
            elif isinstance(g, (str, int, float)) and str(g).strip():
                row += f"; they: {_clean(g, 40)}"
            rows.append(row)
        out.append(f"{k.capitalize()} ({len(xs)}): " + fit(rows, budget))
    return out


def card_result(r):
    """A card's result, to teach from: the score and level shown, the summary (what was missed, by item), each mistake as
    said and as right, the points not covered, what they wrote or said, and how fixing their own mistakes went."""
    r = r if isinstance(r, dict) else {}
    out = []
    if isinstance(r.get("score"), (int, float)) or isinstance(r.get("band"), (int, float)):
        from deutsch import band_name
        out.append("Score " + (_pc(r["score"]) if isinstance(r.get("score"), (int, float)) else "none (not graded)")
                   + (f", level shown {band_name(float(r['band']))}" if isinstance(r.get("band"), (int, float)) and r["band"] > 0 else "")
                   + (" (its time ran out: checked as it stood)" if r.get("time_up") else ""))
    if r.get("summary"):
        out.append(f"Summary: {_clean(r['summary'], 700)}")
    errs = [e for e in r.get("errors") or [] if isinstance(e, dict) and e.get("wrong")]
    if errs:
        out.append(f"Mistakes ({len(errs)}): " + "; ".join(f"\"{_clean(e.get('wrong'), 70)}\" → \"{_clean(e.get('right'), 70)}\""
                                                           + (f" ({_clean(e.get('topic'), 30)})" if e.get("topic") else "") for e in errs[:8]))
    fb = r.get("feedback") if isinstance(r.get("feedback"), dict) else {}
    pts = [x for x in fb.get("points") or [] if isinstance(x, dict) and x.get("point")]
    if pts and any(not x.get("met") for x in pts):
        out.append(f"Not reached ({sum(1 for x in pts if not x.get('met'))} of {len(pts)}): " + "; ".join(_clean(x["point"], 70) for x in pts if not x.get("met"))[:500])
    a = r.get("answers") if isinstance(r.get("answers"), dict) else {}
    said = a.get("text") or a.get("transcript")
    if isinstance(said, str) and said.strip():
        out.append(("Written" if a.get("text") or a.get("written") else "Said") + f": \"{_clean(said, 400)}\"")
    if isinstance(a.get("record"), str) and re.fullmatch(r"[\w-]{1,40}", a["record"]):
        out.append(f"Its conversation's review: #/de/speak/{a['record']} (get_result speak:{a['record']}: turn by turn)")
    if r.get("missed_topics"):
        out.append("Missed topics: " + ", ".join(_clean(t, 40) for t in r["missed_topics"][:6]))
    return out


def res_saved(ag, key):
    if not re.fullmatch(r"[\w-]{1,40}", key):
        raise ValueError("A saved card's result is saved:<id>, as look_up saved names it.")
    d = next((x for x in ag.de.playground.drills().get("items") or [] if x.get("id") == key), None)
    if not d:
        raise LookupError(f"There's no saved card {key} (look_up saved lists them).")
    att = d.get("attempts") or []
    f = d.get("from") if isinstance(d.get("from"), dict) else {}
    mine = f" (get_card {f['sid']}#{f.get('n')} has it too)" if str(f.get("sid") or "").startswith("ag-") else ""
    out = [f"saved:{key} · {card_brief(d.get('spec'))}", f"{_from(d)}{mine}; saved {_day(d.get('saved'))} · #/de/drills/{key}"]
    out += card_items(d.get("spec"), d.get("last") if isinstance(d.get("last"), dict) else None)
    out.append(f"Attempts ({len(att)}): {_tries(att, 10)}" if att else "Not done yet.")
    if isinstance(d.get("last"), dict):
        out += [f"The last attempt ({_day(att[-1].get('ts')) if att else '?'}):"] + card_result(d["last"])
    elif att:
        out.append("Only the score of its first attempt is kept (its session's own result: get_card or get_result playground: for it).")
    return "\n".join(out)


def res_playground(ag, key):
    m = re.fullmatch(r"([\w-]{1,40})/(\d{1,4})", key)
    if not m:
        raise ValueError("A Playground session's card is playground:<session id>/<card number>, as its report names it.")
    sid, n = m.group(1), int(m.group(2))
    if sid.startswith("ag-"):
        raise ValueError(f"{sid}#{n} is one of your cards: get_card shows it.")
    try:
        s = ag.de.playground.session(sid)
    except (LookupError, RuntimeError):
        raise LookupError(f"There's no Playground session {sid} (look_up playground lists them).")
    c = next((c for c in s.get("cards") or [] if c.get("n") == n), None)
    if not c:
        raise LookupError(f"The Playground session {sid} has no card {n}.")
    out = [f"playground:{key} · card {n} of the Playground session \"{_clean(s.get('title') or s.get('focus') or 'untitled', 50)}\" "
           f"({_day(s.get('created'))}, with the Playground teacher, not you) · {c.get('state')}" + (f" · saved: #/de/drills/{c['drill']}" if c.get("drill") else ""),
           card_brief(c.get("spec"))] + card_items(c.get("spec"), c.get("result") if c.get("state") == "done" else None)
    return "\n".join(out + (card_result(c.get("result")) if c.get("state") == "done" else ["Not finished."]))


def cat_mixed_reviews(ag, **_):
    """The mixed reviews (deutsch.mix_points, mix): which units have one, the units each covers, where they stand."""
    from deutsch import MIX_SET
    de = ag.de
    st = de.state()
    mix = st.get("mix") or {}
    cur = de.current_unit(st)
    here = next((u for u in de.mix_points() if cur and de.order.index(u) >= de.order.index(cur)), None)
    lines = [f"Mixed reviews (#/de/mix/<unit id>), one after every fourth unit of a level (no other unit has one): {MIX_SET} exercises "
             "(the grammar steps' own) from the four units up to it, the same set all day (new ones tomorrow); each marked as they "
             "answer, the end says the points to look at again. 80% marks it done on the course map. It is practice: Submit sends it "
             "(the report has the misses; get_result mix:<unit>@<when> each answer of a finished one, with its rule's practice)."]
    for u in de.mix_points():
        at = de.order.index(u)
        covers = [x for x in de.order[max(0, at - 3):at + 1] if de.meta[x]["level"] == de.meta[u]["level"]]
        r = mix.get(u) or {}
        tries = [t for t in r.get("tries") or [] if isinstance(t, dict)]
        lines.append(f"- after {u} ({_clean(de.meta[u]['title'], 30)}; {covers[0]} to {covers[-1]}): "
                     + (f"best {_pc(r.get('best'))}, {_plural(len(tries), 'try', 'tries')}, the last {_day(tries[-1].get('ts'))} "
                        f"(get_result mix:{u}@{int(tries[-1].get('ts') or 0)})" if tries else f"best {_pc(r['best'])}" if r.get("best") is not None else "not taken")
                     + (" · the current unit's block" if u == here else "") + f" · #/de/mix/{u}")
    return "\n".join(lines)


PRUEFUNG_PARTS = (("written", "Written"), ("lesen", "Lesen"), ("hoeren", "Hören"), ("sprachbausteine", "Sprachbausteine"),
                  ("sprechen", "Sprechen"), ("schreiben", "Schreiben"))


def exam_sets(de, L):
    """A level's Prüfung sets (content/exams/<L>.json), as the page lists them."""
    from deutsch import _read_json
    return [x for x in _read_json(de.root / "exams" / f"{L}.json", {}).get("sets") or [] if isinstance(x, dict) and x.get("id")]


def cat_pruefung(ag, level=None, **_):
    """A level's Prüfung page (path.js renderLevelTest): its parts in the page's order, what each is and its pass mark,
    where the learner stands in each, the addresses that point the page at a part, their last results' ids."""
    from deutsch import PASS_WRITTEN, PART_PASS
    de = ag.de
    st = de.state()
    L = level if level in _LEVELS else de.learner_level(st, de.current_unit(st))[0]
    units = [u for u in de.order if de.meta[u]["level"] == L]
    if not units:
        raise ValueError(f"The course has no {L} units.")
    parts = de.level_parts(st, L)
    rec = (st.get("levels") or {}).get(L) or {}
    best = lambda k: (f"best {_pc(parts['scores'][k])}" + (", passed" if parts["ok"].get(k) or (k == "sprachbausteine" and parts["scores"][k] >= PART_PASS) else "")
                      if parts["scores"].get(k) is not None else "not tried")
    sets = exam_sets(de, L)
    mine = rec.get("sets") or {}
    bank = sum(len(p.get("words") or []) for p in de.wordbank().get(L) or [])
    tries = [t for t in rec.get("tries") or [] if isinstance(t, dict)]
    lines = [f"Prüfung {L} (#/de/level/{L}): the level's exam. The level is passed once written, Lesen, Hören, Sprechen and Schreiben "
             f"are each passed (written {_pc(PASS_WRITTEN)}, the others {_pc(PART_PASS)}; each part's best is kept). It places nothing: "
             "no unit is cleared and the current unit doesn't move (Test out clears a unit). Each part reports itself (no Submit). "
             f"#/de/level/{L}?part=<written|sprechen|schreiben|a set's id> opens the page at that part, its start ready: they press it. "
             "The page's fold \"How this exam works\" is the level's guide.",
             f"Now: {sum(1 for u in units if de._clear(st, u))} of {len(units)} units clear; {parts['done']} of {parts['total']} parts passed."]
    for k, name in PRUEFUNG_PARTS:
        ks = [x for x in sets if x.get("part") == k]
        if k == "written":
            lines.append(f"- Written: {28 + 7 + (5 if bank else 0)} questions typed in German from the whole level (28 of its grammar exercises, those "
                         f"past each rule's step first; {'12' if bank else '7'} words{', 5 of them from the word bank' if bank else ''}), no explanations, all "
                         f"answered to Finish; not kept if they leave it · {best(k)}" + (f", {_plural(len(tries), 'try', 'tries')}; the last {try_line(tries[-1])} "
                         f"(get_result level:{L}@{int(tries[-1].get('ts') or 0)}; #/de/level/{L}?try={int(tries[-1].get('ts') or 0)})" if tries else "")
                         + f" · #/de/level/{L}?part=written")
        elif k in ("lesen", "hoeren", "sprachbausteine"):
            if not ks:
                continue
            lines.append(f"- {name}{' (telc only, extra: not needed to pass)' if k == 'sprachbausteine' else ''}: sets in the exam's formats, timed, "
                         + (f"each task's recording played at most twice{' (once where the exam plays it once)' if any(t.get('plays') == 1 for x in ks for t in x.get('tasks') or []) else ''} "
                            "with a voice per speaker, the transcript only at the end; " if k == "hoeren" else "")
                         + f"marked at the end with each question's key and why · {best(k)}")
            for x in ks:
                t = [y for y in (mine.get(x["id"]) or {}).get("tries") or [] if isinstance(y, dict)]
                n = sum(len(y.get("questions") or []) for y in x.get("tasks") or [])
                lines.append(f"  - {x['id']}: \"{_clean(x.get('title'), 50)}\", {x.get('minutes')} min, {n} questions · "
                             + (f"{_plural(len(t), 'try', 'tries')}, the last {_pc(t[-1].get('score'))} {_day(t[-1].get('ts'))} (get_result level:{L}/{x['id']}@{int(t[-1].get('ts') or 0)})"
                                if t else "not taken") + f" · #/de/level/{L}?part={x['id']}")
        elif k == "sprechen":
            lines.append(f"- Sprechen: the oral exam by voice, Claude as the examiner and a partner, scored into this part · {best(k)} · "
                         f"#/de/level/{L}?part=sprechen (its conversations are speak: results, look_up conversations)")
        else:
            lines.append(f"- Schreiben: the exam's writing tasks, scored on its criteria (look_up texts with level {L}) · {best(k)} · "
                         f"#/de/level/{L}?part=schreiben, or one task #/de/write?level={L}&task=<n>")
    sheets = [sh for sh in de.topic_sheets() if sh.get("level") == L and sh.get("part")]
    if sheets:
        lines.append("Phrases to prepare (cheat sheets): " + "; ".join(f"{sh['part']}: {sh['id']}" for sh in sheets))
    tests = [t for t in de.tests.for_level(L)]
    lines.append(f"Practice tests at {L}: " + (", ".join(f"{_clean(t['title'], 40)} [{t['id']}]" for t in tests[:6]) + " (look_up practice_tests)" if tests else "none uploaded") + ".")
    return "\n".join(lines)


def cat_practice_tests(ag, id=None, offset=None, **_):
    """The practice tests (testbank.py): what they are, theirs by level with each part's best, or one test's parts with
    their ids, the addresses that point at each and their attempts' result ids."""
    from testbank import PASS as TPASS
    de = ag.de
    head = ("Practice tests (#/de/tests): mock exams the learner uploaded as files (a telc or Goethe Übungstest; you can't add one). "
            "Parts: Lesen, Sprachbausteine, Hören (timed in the exam's numbers, marked at once with the key and why), Schreiben (on the "
            f"Write page) and Sprechen (the voice exam, with preparation time when the test gives it). {_pc(TPASS)} passes a part; a "
            "part's best counts for that level's Prüfung too. #/de/tests/<id>?part=<part id> opens the test at a part, its Start "
            "ready: they press it (it starts the clock). Each part reports itself.")
    if id:
        try:
            pack = de.tests.load(id)
            rec = de.tests.attempts(id)
        except (LookupError, RuntimeError, ValueError) as e:
            raise ValueError(f"There's no practice test {str(id)[:40]!r} of theirs (look_up practice_tests lists them).") from None
        if not pack:
            raise ValueError(f"There's no practice test {str(id)[:40]!r} of theirs (look_up practice_tests lists them).")
        tries = [dict(a, i=i) for i, a in enumerate(rec["attempts"])]
        lines = [head, f"{_clean(pack.get('title'), 60)} [{id}], {pack.get('exam')}, {pack.get('level')}:"]
        for p in pack.get("parts") or []:
            mine = [a for a in tries if a.get("part") == p["id"]]
            n = sum(len(t.get("questions") or []) for t in p.get("tasks") or []) if p.get("part") in ("lesen", "sprachbausteine", "hoeren") else None
            best = rec["best"].get(p["id"])
            lines.append(f"- {p['id']}: \"{_clean(p.get('title'), 50)}\", {p.get('part')}, {p.get('minutes')} min" + (f" (+{p['prep_minutes']} preparation)" if p.get("prep_minutes") else "")
                         + (f", {n} questions" if n else f", {_plural(len(p.get('tasks') or []), 'task')}") + " · "
                         + (f"best {_pc(best)}" + (", passed" if best >= TPASS else "") + f", {_plural(len(mine), 'try', 'tries')}" if best is not None else "not tried")
                         + f" · #/de/tests/{id}?part={p['id']}")
            for a in mine[-3:][::-1]:
                where = (f"#/de/tests/{id}/{p['id']}?attempt={a['i']}" if n else f"its {'text' if p.get('part') == 'schreiben' else 'conversation'}: "
                         f"get_result {'write' if p.get('part') == 'schreiben' else 'speak'}:{a['record']}" if a.get("record") else "")
                lines.append(f"  - {_day(a.get('ts'))}: {_pc(a.get('score'))}" + (f" ({a['right']} of {a['total']})" if isinstance(a.get("total"), int) else "")
                             + (f", {max(1, round(a['secs'] / 60))} min" if isinstance(a.get("secs"), int) and a["secs"] > 0 else "")
                             + (f" (get_result tests:{id}@{int(a.get('ts') or 0)})" if n else "") + (f" · {where}" if where else ""))
        return "\n".join(lines)
    try:
        tests = de.tests.listing()["tests"]
    except Exception:  # (a folder that can't be read lists none: the page says what's wrong)
        tests = []
    if not tests:
        return head + "\nThey have uploaded none."
    return "\n".join([head, "Theirs (with id: a test's parts, addresses and attempts):"] + paged([
        f"- {t['id']}: {_clean(t['title'], 50)} ({t['exam']}, {t['level']}): " + "; ".join(
            (p["id"] if p["id"] == p["part"] else f"{p['id']} {p['part']}") + " " + (f"best {_pc(p['best'])}" if p.get("best") is not None else "not tried")
            for p in t["parts"]) for t in tests], offset, "look_up practice_tests"))


def _listing(ag, folder, what, fmt, offset=None, again=""):
    xs = ag.de._listing(folder)
    return "\n".join([f"{what}, newest first ({len(xs)}):"] + paged([fmt(x) for x in xs], offset, again)) if xs else f"No {what.lower()} yet."


def cat_conversations(ag, offset=None, **_):
    return _listing(ag, "sessions", "Their conversations", lambda x: f"- speak:{x.get('id')} · {_day(x.get('ts'))} · {x.get('mode')} · "
                    f"{_clean(x.get('title'), 50)}" + (f" ({x['unit']})" if x.get("unit") else ""), offset, "look_up conversations")


# The Speak page's kinds of conversation (speak.js MODES and its buttons), in the page's order: (show=, name, what it is).
SPEAK_KINDS = (("free", "Conversation", "free talk on a topic they type, a topic chip, or none"),
               ("guided", "Guided", "a guided dialogue written on the spot for a scene they name, with the same three help levels"),
               ("thema", "Thema", "a short talk alone on a card's points, then follow-up questions; feedback on the points covered, "
                                  "structure and linking"),
               ("picture", "Picture", "a photo to describe, then talk about"),
               ("shadow", "Shadowing", "repeat after the partner"),
               ("exam", "Prüfung: Sprechen", "the level's oral exam with an examiner, scored into the level's Prüfung"),
               ("roleplay", "Role-plays", "three scenes per level, each with goals and useful phrases"))


def speak_page_lists():
    """The Speak page's role-plays and topic chips by level ({level: [title]}, {level: [topic]}), read from speak.js
    itself, where they live (check_agentic.py runs that file's lists in node and compares)."""
    from pathlib import Path
    try:
        js = (Path(__file__).resolve().parent.parent / "static" / "js" / "speak.js").read_text(encoding="utf-8")
    except OSError:
        return {}, {}
    block = lambda name: js[js.index(f"const {name} = {{"):js.index("\n};", js.index(f"const {name} = {{"))] if f"const {name} = {{" in js else ""
    rp, tp = block("ROLEPLAYS"), block("TOPICS")
    cuts = [(m.group(1), m.end()) for m in re.finditer(r"^\s*(A1|A2|B1|B2|C1): \[", rp, re.M)]
    roles = {L: re.findall(r"\btitle: \"((?:[^\"\\]|\\.)*)\"", rp[a:(cuts[i + 1][1] if i + 1 < len(cuts) else len(rp))]) for i, (L, a) in enumerate(cuts)}
    topics = {m.group(1): re.findall(r"\"((?:[^\"\\]|\\.)*)\"", m.group(2)) for m in re.finditer(r"^\s*(A1|A2|B1|B2|C1): \[(.*)\],?\s*$", tp, re.M)}
    return roles, topics


def cat_speak_page(ag, level=None, **_):
    """The Speak page: its kinds of conversation with the address that points the page at each (they press Start), and
    its role-plays and topic chips at their level (or the level asked)."""
    de = ag.de
    st = de.state()
    L = level or (de.level_label(st) or "A1")[:2]
    L = L if L in _LEVELS else "A1"
    roles, topics = speak_page_lists()
    cur = de.current_unit(st)
    lines = ["The Speak page (#/de/speak): voice conversations outside a unit, at a level they pick, about 5, 10 or 15 min. None of "
             "them moves a unit's section. Each ends with End & feedback, which reports itself (one left by the back arrow isn't kept). "
             "#/de/speak?show=<kind>[&level=<A1…C1>][&topic=<text>] opens the page set to that kind; they press Start:"]
    lines += [f"- {k}: {name}, {what}" for k, name, what in SPEAK_KINDS]
    if cur:
        lines.append(f"- its chip \"Unit {de.meta[cur]['n']} mission\": the current unit's mission, the same as its Speak step's (#/de/unit/{cur}/speak?part=mission)")
    if roles.get(L):
        lines.append(f"Role-plays at {L} (&rp=<n> with show=roleplay points at one): " + "; ".join(f"{i} {t}" for i, t in enumerate(roles[L])))
    if topics.get(L):
        lines.append(f"Topic chips at {L}: " + "; ".join(topics[L]))
    lines.append("Their conversations, with ids for get_result: look_up conversations; one's page (its feedback, Say it again): #/de/speak/<id>.")
    return "\n".join(lines)


def cat_texts(ag, level=None, offset=None, **_):
    """The Write page (write.js): what it has with the address that opens each, the exam's writing tasks at their level (or
    the level asked), and their texts, each with what it was written for."""
    from deutsch import _read_json
    de = ag.de
    st = de.state()
    mine = de.learner_level(st, de.current_unit(st))[0]  # (the level write.js's exam-style tasks are at: the state's)
    L = level if level in _LEVELS else mine
    ex = de.writing_tasks()
    tasks = (ex["tasks"].get(L) or ex["tasks"].get("A1") or [])
    lines = ["The Write page (#/de/write), one card across its tasks (a unit's task is its Write step, #/de/unit/<id>/write, which keeps "
             "the text while another card is on stage; this page draws its last text and feedback again). Each text reports itself on "
             "Get feedback; only a unit's own task counts for its write section.",
             "- Free writing, anything they want to say (20 words asked): #/de/write?free=1",
             f"- Exam-style tasks at their level ({mine}), as practice: #/de/write?exam=<n>",
             f"- A level's Prüfung Schreiben ({ex['minutes'].get(L, '?')} min in the exam): a task's first marking counts for that level's Schreiben part "
             "(best kept, 60% passes; Check again is feedback only): #/de/write?level=<A1…C1>[&task=<n>]; open it as the exam, not as practice",
             "- A practice test's Schreiben: the test at its part, #/de/tests/<id>?part=<part id> (they press Start: its tasks are timed; its first marking counts)",
             f"- Their texts: #/de/write/<id> to read (read-only); ?rewrite=1 opens its task with that text and its feedback, to write it again. {FEEDBACK_SEEN}",
             f"The exam's writing tasks at {L} (n: as ?exam= at their level, or ?level={L}&task=):"]
    lines += [f"{i + 1}. {_clean(t.get('label'), 60)}, about {t.get('min_words')} words: {_clean(t.get('task_en'), 140)}" for i, t in enumerate(tasks)]
    xs = de._listing("writing")
    if not xs:
        return "\n".join(lines + ["They have written no text yet."])
    lines.append(f"Their texts, newest first ({len(xs)}):")
    rows = []
    for x in xs:
        rec = _read_json(de.prog / "writing" / f"{x['id']}.json", {}) if re.fullmatch(r"[\w-]{1,40}", str(x.get("id") or "")) else {}
        rows.append(f"- write:{x.get('id')} · {_day(x.get('ts'))} · {text_what(de, rec or x)} · {x.get('words') or 0} words"
                    + (f" · level shown {_band(x['band'])}" if x.get("band") else "") + (f" · a rewrite of write:{rec['rewrite_of']}" if rec.get("rewrite_of") else ""))
    return "\n".join(lines + paged(rows, offset, "look_up texts", 20))


INPUT_KINDS = {"read": "a story to read", "listen": "a dialogue to listen to"}


def input_href(kind=None, level=None, topic=None, season=None):
    """The Listen & read page prepared for them (input.js): a new text's form filled in (?kind=&level=&topic=: they press
    its button), or the podcast first (?show=podcast&season=)."""
    from urllib.parse import urlencode
    if season is not None or kind is None:
        return "#/de/input?" + urlencode({"show": "podcast", **({"season": season} if season is not None else {})})
    return "#/de/input?" + urlencode({k: v for k, v in (("kind", kind), ("level", level), ("topic", topic)) if v})


def cat_readers(ag, level=None, **_):
    """The Listen & read page: what it has, their texts with how far they got in each, the podcast by season, the real
    media of their level (or the level asked), and the addresses that open each."""
    de = ag.de
    st = de.state()
    L = level or (de.level_label(st) or "A1")[:2]
    L = L if L in _LEVELS else "A1"
    lines = ["Listen & read (#/de/input), in the page's order:",
             "1. A new text Claude writes for them (a short wait: written, then checked by a second reader): a level (theirs by default), a topic (one of four ideas or their own), "
             "a story to read or a dialogue to listen to (its text hidden until its questions are answered; shown sooner, it counts as reading). Each has a German voice (one per speaker), "
             "English, words to look up, 4-5 choice questions and a word list to add to their cards. "
             f"{input_href('listen', L, 'Im Café')} opens the form filled in (kind=read|listen, level, topic): they press its button.",
             "2. Their texts (below): one opens at #/de/input/<id>; its questions are its result, Submit sends them (get_result reader:<id>).",
             f"3. The {de.podcast().get('title') or 'podcast'} course, ticked when heard: {input_href(season=1)} puts it first, at a season.",
             "4. Real German by level, outside links with Log time (their word, no result; each entry has Undo). Only a text's questions have a result."]
    xs = de._listing("readers")
    if xs:
        rows = answers(de, lambda r: str(r.get("where") or "").startswith("input:"), n=3000)
        by = {}
        for r in rows:
            by.setdefault(r["where"][6:], {})[str(r.get("key"))] = r
        lines.append(f"Their texts, newest first ({len(xs)}" + (", the 12 newest" if len(xs) > 12 else "") + "):")
        for x in xs[:12]:
            got = by.get(x.get("id")) or {}
            lines.append(f"- {x.get('id')} · {_day(x.get('ts'))} · {x.get('level')} {'listening' if x.get('kind') == 'listen' else 'reading'} · "
                         f"\"{_clean(x.get('title'), 50)}\" · " + (f"{len(got)} answered, {sum(1 for r in got.values() if r.get('ok'))} right" if got else "questions not answered"))
    else:
        lines.append("They have no texts yet.")
    pod = de.podcast()
    heard = st.get("podcast") or {}
    for sn in pod.get("seasons") or []:
        ls = sn.get("lessons") or []
        nxt = next((x for x in ls if x["id"] not in heard), None)
        lines.append(f"Season {sn.get('n')} (mostly {sn.get('level')}): {sum(1 for x in ls if x['id'] in heard)} of {len(ls)} heard"
                     + (f"; next {sn.get('n')}.{nxt.get('n', 0):02d} \"{_clean(nxt.get('title'), 50)}\"" if nxt else ""))
    try:
        res = (json.loads((de.root / "resources.json").read_text(encoding="utf-8")).get("levels") or {}).get(L) or []
    except (OSError, ValueError):
        res = []
    if res:
        lines.append(f"Real German at {L}: " + "; ".join(f"{_clean(r.get('title'), 40)} ({r.get('kind')})" for r in res[:8]))
    lines.append("A unit's own real items and podcast lessons are its Real German step (get_unit real).")
    return "\n".join(lines)


def cat_course(ag, **_):
    """The course's size and their place in it: units per level, the hours a level takes (Goethe's guidance), their time."""
    from deutsch import HOURS
    de = ag.de
    st = de.state()
    cur = de.current_unit(st)
    total = sum(sum(v.values()) for v in (st.get("time") or {}).values() if isinstance(v, dict)) / 60
    lines = [f"The course: {len(de.order)} units. Their current unit: {cur} ({de.meta[cur]['level']} unit {de.meta[cur]['n']}); "
             f"{round(total, 1)} h studied in all." if cur else f"The course: {len(de.order)} units."]
    prev = 0
    for L in _LEVELS:
        us = [u for u in de.order if de.meta[u]["level"] == L]
        lines.append(f"- {L}: {len(us)} units ({us[0]} to {us[-1]}), about {HOURS[L] - prev} hours of study (from zero: {HOURS[L]})" if us else f"- {L}: no units")
        prev = HOURS[L]
    # (the manual course's own estimates, deutsch.plan: what Today plans a day with)
    lines.append("How long things take, as the course's own plan counts them: a unit's step about 20 min; Review about 15 s a card "
                 "due; a conversation 10 to 15 min; a word bank pack's new words 10 min; Listen & read 15 min; a Prüfung 30 min.")
    return "\n".join(lines)


# (look_up's "what": one function each)
CATALOGS = {"settings": cat_settings, "course": cat_course, "review": cat_review, "vocabulary": cat_vocabulary, "word_bank": cat_word_bank, "cheat_sheets": cat_cheat_sheets, "explainers": cat_explainers,
            "mistakes": cat_mistakes,
            "saved": cat_saved, "playground": cat_playground, "mixed_reviews": cat_mixed_reviews, "pruefung": cat_pruefung, "practice_tests": cat_practice_tests,
            "conversations": cat_conversations, "texts": cat_texts, "readers": cat_readers, "speak_page": cat_speak_page}


def catalog(ag, what, **args):
    fn = CATALOGS.get(str(what or ""))
    if not fn:
        raise ValueError(f"look_up knows {', '.join(CATALOGS)}, not {str(what)[:30]!r}.")
    return capped(fn(ag, **{k: v for k, v in args.items() if v not in (None, "")}), more=f"look_up {what} with a level, an id or an offset")


# ----------------------------------------------------------------------------- results (get_result)
# A report line names its result by id (kind:key) and stays one or two lines; the detail is here.

MISTAKES_SHARE, TURNS_SHARE = 900, 1500  # (res_speak: a conversation's mistakes and a guided dialogue's turns, characters)
CORRECTIONS_SHARE = 1000                 # (res_write: a text's corrections)


def _shortest(make, clips, budget, sep="; "):
    """make(clip) -> a list's items with each text clipped at clip: the longest clip whose items fit in budget, else the shortest."""
    for c in clips:
        xs = make(c)
        if sum(map(len, xs)) + len(sep) * max(0, len(xs) - 1) <= budget:
            return xs
    return make(clips[-1])


def res_speak(ag, key):
    from deutsch import _read_json, _errors_kept
    if not re.fullmatch(r"[\w-]{1,40}", key):
        raise ValueError("A conversation's id is like speak:20261206-101500.")
    rec = _read_json(ag.de.prog / "sessions" / f"{key}.json", None)
    if not isinstance(rec, dict):
        raise LookupError(f"There's no conversation {key} of theirs (look_up conversations lists them).")
    mode = rec.get("mode")
    what = ("Test out's short conversation" if rec.get("testout") else
            {"mission": "the unit's mission", "guided": "a guided dialogue", "free": "a free conversation", "thema": "a Thema talk",
             "picture": "a picture talk", "exam": "the speaking exam", "roleplay": "a role-play", "shadow": "shadowing"}.get(mode, mode or "a conversation"))
    mine = [t for t in rec.get("turns") or [] if isinstance(t, dict) and t.get("who") == "you"]
    d = rec.get("debrief") if isinstance(rec.get("debrief"), dict) else None
    goals = [g for g in rec.get("goals") or [] if isinstance(g, dict) and not g.get("optional")]
    met = set(d.get("goals_met") or []) if d else set()
    lines = [f"speak:{key} · {_day(rec.get('ts'))} · {what}: \"{_clean(rec.get('title'), 60)}\"" + (f" of unit {rec['unit']}" if rec.get("unit") else "")
             + (f", with {({'task': 'the task only', 'guide': 'the English guide', 'model': 'the German shown'}).get(rec.get('help'), rec.get('help'))}" if rec.get("help") else "")
             + f" · {_plural(len(mine), 'turn')} of theirs, {rec.get('minutes') or '?'} min · #/de/speak/{key}"]
    if how_brief(rec):
        lines.append("How they answered: " + how_brief(rec, full=True) + ("; more than a third typed, so it doesn't count as speaking" if rec.get("mostly_typed") else ""))
    if not d:
        lines.append("No feedback: " + (_clean(rec.get("debrief_error"), 120) if rec.get("debrief_error") else "too short to judge (it needs 2 turns and 8 words of theirs)."))
        if isinstance(rec.get("clear"), dict):
            lines.append(clear_brief(rec["clear"]))
        return "\n".join(lines + [f"Their turns: {_clean(' / '.join(str(t.get('text') or '') for t in mine), 400)}"] if mine else lines)
    if goals:
        lines.append(f"Goals: {sum(1 for g in goals if g.get('n') in met)} of {len(goals)} met" +
                     ("; not met: " + "; ".join(_clean(g.get("text"), 70) for g in goals if g.get("n") not in met) if any(g.get("n") not in met for g in goals) else ""))
    if isinstance(rec.get("clear"), dict):
        lines.append(clear_brief(rec["clear"]))
    if isinstance(d.get("band"), (int, float)) and d["band"] > 0:
        from deutsch import band_name
        lines.append(f"Level {band_name(float(d['band']))} ({d['band']})" + (f": {_clean(d.get('band_why'), 140)}" if d.get("band_why") else ""))
    if d.get("summary"):
        lines.append(f"Summary: {_clean(d['summary'], 300)}")
    if isinstance(d.get("talk"), dict):  # (a Thema talk: the card's points it covered)
        lines.append(f"Points covered: {len(d['talk'].get('covered') or [])} of {len(rec.get('points') or [])}")
    errs = _errors_kept(rec)
    # (each list has its own share of the answer, its items clipped shorter as there are more, so the turn-by-turn review
    # always arrives: MISTAKES_SHARE, TURNS_SHARE)
    if errs:
        mk = lambda c: [f"\"{_clean(e.get('you_said'), c)}\" → \"{_clean(e.get('better'), c)}\"" + (f" ({_clean(e.get('topic'), 30)})" if e.get("topic") else "") for e in errs]
        lines.append(f"Mistakes ({len(errs)}): " + fit(_shortest(mk, (60, 45, 32), MISTAKES_SHARE), MISTAKES_SHARE))
        said, dropped = sum(1 for e in errs if (e.get("resaid") or 0) >= 2), sum(1 for e in (d.get("errors") or []) if isinstance(e, dict) and e.get("dropped"))
        lines.append(f"Said again (Say it again, on its page): {said} of {len(errs)} from memory" + (f"; {dropped} taken off as misheard" if dropped else ""))
    turns = [t for t in d.get("turns") or [] if isinstance(t, dict)]
    if turns:  # (a guided dialogue's review, turn by turn: what each asked and the help on screen, from the learner's turns)
        mine_aid = [t.get("aid") if isinstance(t.get("aid"), dict) else {} for t in mine]
        aid = lambda n: mine_aid[n - 1] if isinstance(n, int) and 0 < n <= len(mine_aid) else {}
        tk = lambda c: [f"{t.get('n')}. {'right' if t.get('ok') else 'not right'}: \"{_clean(t.get('said'), c)}\""
                        + ("" if t.get("ok") else f" → \"{_clean(t.get('better'), c)}\"")
                        + (f" ({_clean(t.get('notes'), c + 10)})" if t.get("notes") and not t.get("ok") else "")
                        + (f" [{_clean(aid(t.get('n')).get('task'), c)}" + (f", {HELP_NAME.get(aid(t.get('n')).get('help'), '')}" if aid(t.get('n')).get('help') else "") + "]"
                           if aid(t.get("n")).get("task") else "") for t in turns]
        lines.append("Turns: " + fit(_shortest(tk, (50, 36, 26, 20), TURNS_SHARE), TURNS_SHARE))
    if d.get("next_focus"):
        lines.append(f"Next focus: {_clean(d['next_focus'], 160)}")
    return "\n".join(lines)


def res_write(ag, key):
    from deutsch import _read_json
    if not re.fullmatch(r"[\w-]{1,40}", key):
        raise ValueError("A text's id is like write:20261206-101500.")
    rec = _read_json(ag.de.prog / "writing" / f"{key}.json", None)
    if not isinstance(rec, dict):
        raise LookupError(f"There's no text {key} of theirs (look_up texts lists them).")
    from deutsch import CLEAR_BARS
    de = ag.de
    fb = rec.get("feedback") if isinstance(rec.get("feedback"), dict) else {}
    lines = [f"write:{key} · {_day(rec.get('ts'))} · {text_what(de, rec)} · {rec.get('words') or '?'} words" + (f" (the task asks {rec['min_words']})" if rec.get("min_words") else "")
             + (f" · level shown {_band(rec['band'])}" if rec.get("band") else "") + f" · #/de/write/{key} (?rewrite=1 to write it again)"]
    if rec.get("task") or rec.get("title"):
        lines.append(f"Task: {_clean(rec.get('task') or rec.get('title'), 300)}" + (f" Points: {'; '.join(_clean(p, 60) for p in rec['points'])}" if rec.get("points") else ""))
    if _scores(fb):
        lines.append(f"Criteria (0-4): {_scores(fb).replace('/4', '')}")
    sc = text_unit_score(de, rec)
    if sc:  # (a text on a unit's task: what it scores for the write section, as deutsch.text_score counts it)
        lines.append(f"For the unit's write section: {_pc(sc[0])} of {_pc(CLEAR_BARS['write'])}" + (f" (under {sc[2]} words, so 0)" if (rec.get("words") or 0) < sc[2] else "")
                     + f", {_plural(sc[1], 'mistake')} on this unit's grammar")
    c = rec.get("clear") if isinstance(rec.get("clear"), dict) else None
    if c:
        lines.append(f"Test out's text: {_pc(c.get('score'))} of {_pc(c.get('bar'))}, {'passed' if c.get('ok') else 'not passed'}" + ("; the unit is tested out" if c.get("tested_out") else ""))
    if fb.get("summary"):
        lines.append(f"Summary: {_clean(fb['summary'], 300)}")
    errs = [e for e in fb.get("errors") or [] if isinstance(e, dict)]
    if errs:
        ck = lambda c: [f"\"{_clean(e.get('wrong'), c)}\" → \"{_clean(e.get('right'), c)}\"" + (f" ({_clean(e.get('topic'), 30)})" if e.get("topic") else "")
                        + (f": {_clean(e.get('why'), c + 20)}" if e.get("why") else "") for e in errs]
        lines.append(f"Corrections ({len(errs)}): " + fit(_shortest(ck, (50, 38, 28), CORRECTIONS_SHARE), CORRECTIONS_SHARE))
    old = _read_json(de.prog / "writing" / f"{rec['rewrite_of']}.json", None) if re.fullmatch(r"[\w-]{1,40}", str(rec.get("rewrite_of") or "")) else None
    if isinstance(old, dict):  # (a rewrite: what the corrections of the text it rewrites became)
        was = [e for e in (old.get("feedback") or {}).get("errors") or [] if isinstance(e, dict) and e.get("wrong")]
        now = {str(e.get("wrong")) for e in errs}
        still = [e for e in was if e["wrong"] in now or e["wrong"] in str(rec.get("text") or "")]
        gone = [e for e in was if e not in still]
        lines.append(f"A rewrite of write:{rec['rewrite_of']} ({_plural(len(was), 'correction')} then, {len(errs)} now)" + (
            "; put right: " + "; ".join(f"\"{_clean(e['wrong'], 40)}\" → \"{_clean(e.get('right'), 40)}\"" for e in gone[:6]) if gone else "")
            + ("; still there: " + "; ".join(f"\"{_clean(e['wrong'], 40)}\"" for e in still[:6]) if still else "")
            # (a text marked before rewrites were feedback only has no `cards`: it was counted then, so it isn't said)
            + ("; feedback only: no evidence of their level, and the corrections it had already weren't counted or carded again"
               + ("; it doesn't score Test out's text" if rec.get("kind") == "testout" else "") if "cards" in rec else ""))
    n = rec.get("cards") if isinstance(rec.get("cards"), dict) else {}  # (what became of them as cards, deutsch._mistake_cards' tally)
    said = {"new": "new", "back": "back in Review (made again)", "had": "had one", "later": "parked for a later level", "dropped": "dropped by the editor before",
            "old": "in the text it rewrites", "caps": "a capital only (no card)",
            "punct": "punctuation only (no card)", "over": f"past the {n.get('max')} a text makes"}
    if n.get("off") or any(n.get(k) for k in said):
        lines.append("As review cards: " + ("none (their setting: only in the debrief)" if n.get("off") else ", ".join(f"{n[k]} {v}" for k, v in said.items() if n.get(k))))
    if fb.get("upgrades"):
        lines.append("Shown to sound more advanced: " + "; ".join(_clean(u.get("de"), 60) for u in fb["upgrades"][:4] if isinstance(u, dict)))
    if fb.get("next_focus"):
        lines.append(f"Next focus: {_clean(fb['next_focus'], 160)}")
    lines.append(f"Their text: {_clean(rec.get('text'), 600)}")
    if fb.get("model_text"):
        lines.append(f"The model answer they were shown (one level up): {_clean(fb['model_text'], 500)}")
    return "\n".join(lines)


def _the_try(tries, at):
    return next((t for t in tries or [] if isinstance(t, dict) and abs(int(t.get("ts") or 0) - at) <= 1), None)


def wrong_lines(t):
    """A Check's or written test's wrong answers (its try's `wrong`, deutsch._wrong_items): the words missed by name, then
    each one with what was asked, what they wrote and the key, by its point."""
    wrong = [w for w in t.get("wrong") or [] if isinstance(w, dict)]
    if not wrong:
        return ["Points it missed: " + (", ".join(t.get("missed") or []) or "none"),
                "Its wrong answers weren't kept (a try from before they were, or one past the last few)." if t.get("missed") else "Nothing was wrong."]
    words = [w for w in wrong if w.get("topic") == "Wortschatz"]
    # (an item with nothing asked kept, a try from before the pages sent a word-order exercise's words: its answer alone)
    asked = lambda w: f"\"{_clean(w.get('item'), 80)}\": they" if _clean(w.get("item")) else "They"
    out = [f"Wrong ({len(wrong)}), as asked: " + "; ".join(f"{asked(w)} wrote \"{_clean(w.get('answer'), 40) or '(nothing)'}\", key "
                                                       f"\"{_clean(w.get('expected'), 40)}\"" + (f" ({_clean(w.get('topic'), 30)})" if w.get("topic") else "") for w in wrong)]
    if words:
        out.append("Words missed: " + ", ".join(_clean(w.get("expected"), 30) for w in words))
    return out


def res_check(ag, key):
    from deutsch import PASS
    m = re.fullmatch(r"([a-z0-9-]+)@(\d+)", key)
    if not m or m.group(1) not in ag.de.meta:
        raise ValueError("A Check's result is check:<unit>@<when>, as a report names it.")
    uid, at = m.group(1), int(m.group(2))
    c = ((ag.de.state().get("units") or {}).get(uid) or {}).get("check") or {}
    t = _the_try(c.get("tries"), at)
    if not t:
        raise LookupError(f"There's no Check of {uid} at that time (get_unit {uid} check lists its last results).")
    return "\n".join([f"check:{key} · {_day(t.get('ts'))} · {'Test out' + chr(39) + 's Check' if t.get('testout') else 'the Check'} of {ag.de.meta[uid]['title']} ({uid}): "
                      f"{try_line(t, when=False)}" + (" (passed)" if (t.get("score") or 0) >= PASS else f" (not passed), {_pc(PASS)} passes") + f" · as they saw it: #/de/unit/{uid}/check?try={at}",
                      "The questions were drawn for that try (a test: no key or explanation was shown while it ran; its result shows each wrong one's key and its exercise's own note: explain them now).", *wrong_lines(t)])


def res_level(ag, key):
    """The written level test (level:<L>@<when>) or a Prüfung set (level:<L>/<set>@<when>): each wrong answer; a set's
    questions from the content, with what they picked, the key and why."""
    from deutsch import PASS_WRITTEN, PART_PASS
    de = ag.de
    m = re.fullmatch(r"(A1|A2|B1|B2|C1)(?:/([a-z0-9-]+))?@(\d+)", key)
    if not m:
        raise ValueError("A Prüfung result is level:<L>@<when> (its written test) or level:<L>/<set id>@<when> (a set), as a report names it.")
    L, sid, at = m.group(1), m.group(2), int(m.group(3))
    rec = (de.state().get("levels") or {}).get(L) or {}
    if not sid:
        t = _the_try(rec.get("tries"), at)
        if not t:
            raise LookupError(f"There's no written test of {L} at that time (look_up pruefung lists the last).")
        return "\n".join([f"level:{key} · {_day(t.get('ts'))} · the Prüfung {L}'s written test: {try_line(t, when=False)}" + (" (passed)" if (t.get("score") or 0) >= PASS_WRITTEN else f" (not passed), {_pc(PASS_WRITTEN)} passes")
                          + f" · as they saw it: #/de/level/{L}?try={at}", *wrong_lines(t)])
    x = next((x for x in exam_sets(de, L) if x["id"] == sid), None)
    t = _the_try(((rec.get("sets") or {}).get(sid) or {}).get("tries"), at)
    if not x or not t:
        raise LookupError(f"There's no try at the set {sid} of {L} at that time (look_up pruefung lists the sets and their last tries).")
    given = t.get("answers") if isinstance(t.get("answers"), list) else []
    out = [f"level:{key} · Prüfung {L}, {x.get('part')} set \"{_clean(x.get('title'), 50)}\": {t.get('right', '?')} of {t.get('total', '?')} right ({_pc(t.get('score'))}), "
           + ("passed" if (t.get("score") or 0) >= PART_PASS else f"not passed ({_pc(PART_PASS)} passes)")
           + (f", {max(1, round(t['secs'] / 60))} of {x.get('minutes')} min" if isinstance(t.get("secs"), int) else "") + (", time ran out" if t.get("timeup") else "")
           + f" · {_day(t.get('ts'))} · the set again: #/de/level/{L}?part={sid}"]
    for ti, task in enumerate(x.get("tasks") or []):
        qs = task.get("questions") or []
        g = given[ti] if ti < len(given) and isinstance(given[ti], list) else []
        pick = lambda k: g[k] if k < len(g) else None
        out.append(f"{_clean(task.get('title'), 50)}: {sum(1 for k, q in enumerate(qs) if pick(k) == q.get('answer'))} of {len(qs)} right")
        for k, q in enumerate(qs):
            if pick(k) != q.get("answer"):
                opts = q.get("options") or []
                said = "no answer" if pick(k) is None else f"picked \"{_clean(opts[pick(k)] if pick(k) < len(opts) else '?', 50)}\""
                out.append(f"  {k + 1}. {_clean(q.get('prompt'), 90)}: {said}, right \"{_clean(opts[q['answer']] if q.get('answer') is not None and q['answer'] < len(opts) else '?', 50)}\". "
                           f"{_clean(q.get('explain'), 140)}")
    return "\n".join(out)


def res_mix(ag, key):
    """A finished mixed review (mix:<unit>@<when>): each of its answers on that run (answers.jsonl mix:<unit>), the wrong
    ones with what they wrote, the key and the rule's practice."""
    de = ag.de
    m = re.fullmatch(r"([a-z0-9-]+)@(\d+)", key)
    if not m or m.group(1) not in de.mix_points():
        raise ValueError("A mixed review's result is mix:<unit>@<when> (look_up mixed_reviews: the units that have one).")
    uid, at = m.group(1), int(m.group(2))
    tries = [t for t in ((de.state().get("mix") or {}).get(uid) or {}).get("tries") or [] if isinstance(t, dict)]
    t = _the_try(tries, at)
    if not t:
        raise LookupError(f"There's no mixed review after {uid} at that time.")
    before = max([float(x.get("ts") or 0) for x in tries if float(x.get("ts") or 0) < float(t["ts"]) - 1] + [float(t["ts"]) - 6 * 3600])
    rows = latest([r for r in answers(de, lambda r: r.get("where") == f"mix:{uid}", n=600) if before < float(r.get("ts") or 0) <= float(t["ts"]) + 1])
    wrong = [r for r in rows.values() if not r.get("ok")]
    out = [f"mix:{key} · the mixed review after {de.meta[uid]['title']} ({uid}): {_pc(t.get('score'))}, {_day(t.get('ts'))} · {len(rows)} answered, "
           f"{len(rows) - len(wrong)} right · as they saw it: #/de/mix/{uid}?try={at}"]
    out.append("Points it missed: " + (", ".join(t.get("missed") or []) or "none"))
    for r in wrong[:12]:
        pt = r.get("point")
        out.append(f"- \"{_clean(r.get('item'), 80)}\": they wrote \"{_clean(r.get('answer'), 40)}\", key \"{_clean(r.get('expected'), 40)}\""
                   + (f" ({_clean(r.get('topic'), 30)})" if r.get("topic") else "") + (f" · its rule's practice #/de/grammar/{pt}/practice" if pt else ""))
    return "\n".join(out)


def res_tests(ag, key):
    """A practice test's choice part, one attempt (tests:<test>@<when>): marked again against the test, each question
    missed with what was picked, the key and why (testbank.review)."""
    from testbank import PASS as TPASS
    de = ag.de
    m = re.fullmatch(r"([a-z0-9-]+)@(\d+)", key)
    if not m:
        raise ValueError("A practice test's result is tests:<test id>@<when>, as a report or look_up practice_tests names it.")
    tid, at = m.groups()
    try:
        pack = de.tests.load(tid)
        tries = de.tests.attempts(tid)["attempts"]
    except (LookupError, RuntimeError, ValueError):
        pack = None
    n = next((i for i, a in enumerate(tries) if abs(int(a.get("ts") or 0) - int(at)) <= 1), None) if pack else None
    if n is None:
        raise LookupError(f"There's no attempt at the practice test {tid} at that time (look_up practice_tests with its id lists them).")
    a = tries[n]
    part = next((p for p in pack.get("parts") or [] if p.get("id") == a.get("part")), None)
    if not part or part.get("part") not in ("lesen", "sprachbausteine", "hoeren"):
        return f"tests:{key} · {_clean(pack.get('title'), 50)}, {a.get('part')}: {_pc(a.get('score'))}" + (
            f"; its {'text' if a.get('kind') == 'schreiben' else 'conversation'}: get_result {'write' if a.get('kind') == 'schreiben' else 'speak'}:{a['record']}" if a.get("record") else "")
    r = de.tests.review(tid, part["id"], n)
    out = [f"tests:{key} · practice test {_clean(pack.get('title'), 50)}, {_clean(part.get('title'), 40)} ({part['part']}): {r['right']} of {r['total']} ({_pc(r['score'])}), "
           + ("passed" if r["score"] >= TPASS else f"not passed ({_pc(TPASS)} passes)") + (f", {max(1, round(a['secs'] / 60))} of {part.get('minutes')} min" if isinstance(a.get("secs"), int) else "")
           + f" · {_day(a.get('ts'))} · as they saw it: #/de/tests/{tid}/{part['id']}?attempt={n}"]
    k = 0
    for ti, rt in enumerate(r["review"]):
        out.append(f"{_clean(rt.get('title'), 50)}: {rt.get('right')} of {len(rt.get('questions') or [])} right")
        for qi, row in enumerate(rt.get("questions") or []):
            k += 1
            q = part["tasks"][ti]["questions"][qi]
            if not row.get("ok"):
                out.append(f"  {q.get('n', k)}. {_clean(q.get('prompt'), 90)}: " + (f"picked {row['given']} \"{_clean(row.get('given_text'), 40)}\"" if row.get("given") else "no answer")
                           + f", right {row.get('answer')} \"{_clean(row.get('answer_text'), 40)}\". {_clean(row.get('explain'), 140)}")
    return "\n".join(out)


def drill_how(r):
    """How a drill's sentences were said, from its run (speak-drills.js runItems): of those right, how many with the
    German in view (a repeat, or after it was shown) and how many without; the sentences whose help was opened; the
    takes. "" for a run from before these were kept."""
    num = lambda v: isinstance(v, int) and not isinstance(v, bool)
    if not num(r.get("takes")) or not num(r.get("ok")):
        return ""
    read = r.get("read") if num(r.get("read")) else 0
    return (f"; of those, {read} with the German in view (a repeat, or after it was shown) and {max(0, r['ok'] - read)} without it"
            + (f"; help opened on {r['helped']}" if num(r.get("helped")) and r["helped"] else "") + f"; {_plural(r['takes'], 'take')} in all")


def res_drill(ag, key):
    m = re.fullmatch(r"([a-z0-9-]+)/(\w+)", key)
    if not m or m.group(1) not in ag.de.meta:
        raise ValueError("A drill's result is drill:<unit>/<kind>, as get_unit names it.")
    r = (ag.de.speak_drills(m.group(1)) or {}).get(m.group(2))
    if not isinstance(r, dict):
        raise LookupError(f"They haven't done the {m.group(2)} drill of {m.group(1)}.")
    last = r.get("last") if isinstance(r.get("last"), dict) else {}
    u = ag.de.unit(m.group(1)) or {}
    name = next((d[1] for d in speak_drills(u) if d[0] == m.group(2)), m.group(2))
    out = [f"drill:{key} · {name}, Speak step of {_clean(u.get('title'), 40)} ({m.group(1)}) · {_plural(r.get('runs') or 0, 'run')}, the last {_day(r.get('ts'))}"
           f" · #/de/unit/{m.group(1)}/speak?part={m.group(2)}"]
    if isinstance(last.get("n"), int):
        out.append(f"Last run: {last.get('ok', 0)} of {last['n']} said" + (f", {last['misheard']} counted as misheard (they pressed It misheard me)" if last.get("misheard") else "")
                   + drill_how(last))
    if last.get("prompt"):  # (the short talk: what it was about, then each take)
        out.append(f"Talk: {_clean(last['prompt'], 160)}")
    for i, t in enumerate(x for x in last.get("takes") or [] if isinstance(x, dict)):
        out.append(f"- take {i + 1}: {t.get('words')} words in {round(t.get('secs') or 0)} s of {t.get('limit')} s, {t.get('wpm') or '?'} words a minute, "
                   f"{t.get('pauses')} pauses" + (f": \"{_clean(t['text'], 300)}\"" if t.get("text") else ""))
    missed = [x for x in last.get("missed") or [] if isinstance(x, str)]
    if missed:
        out.append("Not said right (skipped, or still wrong at the end): " + "; ".join(f"\"{_clean(x, 80)}\"" for x in missed[:8]))
    elif isinstance(last.get("n"), int) and last.get("ok", 0) < last["n"]:
        out.append("Which sentences were missed wasn't recorded on that run.")
    return "\n".join(out)


def res_handin(ag, key):
    """A submission (handin:<scope>@<upto>): everything it took, the first HANDIN_WRONG answers it got wrong in full (the
    rest counted; the report names the first few)."""
    m = re.fullmatch(r"([a-z]+(?::[\w./-]{1,100})?)@(\d+(?:\.\d+)?)", key)
    if not m:
        raise ValueError("A submission is handin:<page>@<when>, as its report names it.")
    scope, upto = m.group(1), float(m.group(2))
    data = ag.data()
    # (the claim nearest that time: two submissions of a page within a second are two)
    claim = min((c for c in ag._claims(data).get(scope, []) if abs(float(c.get("upto") or 0) - upto) < 1),
                key=lambda c: abs(float(c.get("upto") or 0) - upto), default=None)
    if not claim:
        raise LookupError(f"There's no submission of {scope} at that time (it may be older than the last few kept).")
    frm = float(claim.get("from") or (upto - 12 * 3600))
    rows = [r for r in ag._work(frm)[0] if r["ts"] <= claim["upto"] and ag._in_scope(ag._scope_of(r), scope)]
    wrong = [r for r in rows if r.get("type") == "answer" and not r.get("ok")]
    out = [f"handin:{key} · {_day(claim.get('at'))} · {_plural(len(rows), 'row')} of practice on {scope}"]
    # (a unit's grammar answer says which part of its rule it was: the step's own, Use it, More practice, Write 10 more's)
    part = lambda r: (lambda gp: f" [{PART_NAME[gp[1]]}]" if gp else "")(grammar_part(r.get("key"))) if str(r.get("where")).startswith("unit:") else ""
    said = lambda r: str(r.get("where") or "").startswith("sounds:")  # (Sounds: something said, and what Whisper heard)
    if wrong:
        out.append(f"Wrong ({len(wrong)}): " + "; ".join((f"\"{_clean(r.get('item'), 70)}\" heard as \"{_clean(r.get('answer'), 40) or 'nothing'}\"" if said(r) else
                                                         f"\"{_clean(r.get('item'), 70)}\": they wrote \"{_clean(r.get('answer'), 40)}\", key \"{_clean(r.get('expected'), 40)}\"")
                                                        + (f" ({_clean(r.get('topic'), 30)})" if r.get("topic") else "") + part(r)
                                                        + (f" [rule {r['point']}]" if r.get("point") else "") for r in wrong[:HANDIN_WRONG])
                   + (f"; +{len(wrong) - HANDIN_WRONG} more" if len(wrong) > HANDIN_WRONG else ""))
    out += _review_detail(ag, [r for r in rows if r.get("type") == "review"])
    out += _vocab_detail(ag, [r for r in rows if r.get("type") == "vocab"])
    learnt = [w for r in rows if r.get("type") == "words" for w in (r.get("learnt") or []) if isinstance(w, str)]
    if learnt:  # (which words the batches took: a card on "the words you just learnt" needs them)
        out.append(f"Words learnt ({len(set(learnt))}): " + ", ".join(dict.fromkeys(learnt)))
    missed = [w for r in rows if r.get("type") == "words" for w in (r.get("missed") or []) if isinstance(w, str)]
    if missed:
        out.append("Words missed the first time: " + ", ".join(dict.fromkeys(missed)))
    slipped = [w for r in rows if r.get("type") == "words" for w in (r.get("slipped") or []) if isinstance(w, str)]
    if slipped:  # (right the first time, then missed in a later round: the words that took long)
        out.append("Right the first time, then missed in a later round: " + ", ".join(dict.fromkeys(slipped)))
    out += [x[0].upper() + x[1:] for x in ag._cards_lines([r for r in rows if r.get("type") in ("leech", "cards")])]
    # (the Speak step's drills: each run's sentences said, the ones missed are its drill's result; Say it again after a
    # conversation; what they say they did outside, each item's latest line; the words looked up in a text)
    drills = [r for r in rows if r.get("type") == "speak-drill"]
    for r in drills:
        uid, kind = r.get("unit"), str(r.get("drill") or str(r.get("detail") or "").split(" · ")[-1])
        name = next((d[1] for d in speak_drills(ag.de.unit(uid) or {}) if d[0] == kind), kind) if uid in ag.de.meta else kind
        out.append(f"Drill {name}: " + (f"{r.get('ok', 0)} of {r['n']} said" if isinstance(r.get("n"), int) else "run to its end")
                   + (f" (the sentences missed: get_result drill:{uid}/{kind})" if uid in ag.de.meta and isinstance(r.get("n"), int) and r.get("ok", 0) < r["n"] else ""))
    resaid = {}
    for r in rows:
        if r.get("type") == "resaid":
            x = resaid.setdefault(str(r.get("id") or ""), {"drop": 0})
            x.update(last=r, drop=x["drop"] + (1 if r.get("dropped") is True else -1 if r.get("dropped") is False else 0))
    out += [ag._resaid_line(x["last"], x["drop"]) for x in resaid.values()]
    out += [ag._describe({"rows": [r], "took": [], "lead": r})[0] for r in ag._latest_inputs(rows) if r.get("type") == "input"]
    looked = list(dict.fromkeys(_clean(r.get("detail"), 40) for r in rows if r.get("type") == "lookup"))
    if looked:
        out.append("Words looked up: " + ", ".join(looked))
    can_wrong = any(r.get("type") in ("answer", "review", "vocab", "words") for r in rows)
    wrongs = wrong or any(not r.get("ok") for r in rows if r.get("type") in ("review", "vocab")) or missed
    return "\n".join(out + (["Nothing in it was wrong."] if can_wrong and not wrongs else []))


def _review_prompt(c, r=None):
    """A review card as Review asks it, and its right answer (review.js showCard). r: the answer's row (reviews.jsonl
    `as`: a word asked inside a sentence)."""
    task = {"translate": "say it in German", "gap": "fill the gap", "fix": "correct this sentence"}
    if c.get("kind") == "word":
        how = ", asked inside a sentence" if (r or {}).get("as") == "sentence" else ""
        return f"word \"{_clean(c.get('en'), 40)}\"{how}", _clean(c.get("de"), 40)
    if c.get("curated") and c.get("prompt") and c.get("answers"):
        ans = str(c["answers"][0])
        right = re.sub(r"_{3,}", ans, str(c["prompt"]), count=1) if c.get("task") == "gap" else ans
        return f"{c.get('kind')}, {task.get(c.get('task'), 'correct this sentence')}: \"{_clean(c['prompt'], 70)}\"", _clean(right, 70)
    if c.get("kind") == "mistake":
        return f"mistake, say it correctly: \"{_clean(c.get('front'), 70)}\"", _clean(c.get("back") or c.get("de"), 70)
    return f"phrase \"{_clean(c.get('front') or c.get('en'), 50)}\"", _clean(c.get("de") or c.get("back"), 50)


def _review_detail(ag, rows):
    """Review's answers in a submission: how many, typed or said, ahead of their day; each card answered Again with what
    it asked, the right answer and what they gave (reviews.jsonl `given`)."""
    if not rows:
        return []
    cards = ag.de.cards()
    said, ahead = sum(1 for r in rows if r.get("mode") == "voice"), sum(1 for r in rows if r.get("ahead"))
    out = [f"Review: {_plural(len(rows), 'answer')} on {_plural(len({r.get('card') for r in rows}), 'card')}" + (f", {said} said aloud" if said else "")
           + (f", {ahead} ahead of their day" if ahead else "") + f", {sum(1 for r in rows if not r.get('ok'))} Again"]
    for r in [r for r in rows if not r.get("ok")][:15]:
        c = cards.get(r.get("card"))
        if not isinstance(c, dict):
            out.append(f"- a card since discarded ({r.get('card')})")
            continue
        asked, right = _review_prompt(c, r)
        given = r.get("given")
        out.append(f"- {asked} → \"{right}\"" + (f" ({_clean(c.get('topic'), 30)})" if c.get("topic") else "") +
                   (f"; they {'said (as heard)' if r.get('mode') == 'voice' else 'wrote'} \"{_clean(given, 80)}\"" if given else ""))
    return out


def _vocab_detail(ag, rows):
    """Vocabulary's answers in a submission: each wrong one, the word with its forms, which part was wrong (word, article,
    plural; a spelling slip), and what they typed (vocab.json `g`)."""
    if not rows:
        return []
    entries = ag.de.vocab_catalog()["entries"]
    out = [f"Vocabulary: {_plural(len(rows), 'answer')} on {_plural(len({r.get('word') for r in rows}), 'word')}, {sum(1 for r in rows if not r.get('ok'))} wrong"]
    for r in [r for r in rows if not r.get("ok")][:15]:
        e = entries.get(r.get("word")) or {}
        parts = list(r.get("parts") or []) + [f"{x} (a slip)" for x in r.get("slips") or []]
        out.append(f"- {_clean(e.get('head') or r.get('word'), 40)}" + (f" · {_clean(e.get('plural'), 30)}" if e.get("plural") else "") +
                   f" = {_clean((e.get('w') or {}).get('en'), 40)}: {', '.join(parts) or 'wrong'}" + (f"; they typed \"{_clean(r['g'], 80)}\"" if r.get("g") else ""))
    return out


def answers(de, keep, n=300):
    """answers.jsonl's rows that keep() keeps, oldest first, the last n; Claude's word on an answer given a moment ago
    ("I think mine is right too", judged) taking that answer's place, as Tandem counts it (Agentic._answer_rows)."""
    try:
        lines = (de.prog / "answers.jsonl").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    out, at = [], {}
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if not isinstance(r, dict) or not keep(r):
            continue
        k = (r.get("where"), r.get("key"))
        if r.get("judged") is True and r.get("key") and k in at:
            out[at[k]] = {**out[at[k]], "ok": r.get("ok"), "judged": True}
            continue
        at[k] = len(out)
        out.append(r)
    return out[-n:]


def _wrong_line(r, where=""):
    return (f"{_day(r.get('ts'))}{', ' + where if where else ''}: \"{_clean(r.get('item'), 80)}\"" + (f", they wrote \"{_clean(r.get('answer'), 50)}\"" if r.get("answer") else "")
            + (f", key \"{_clean(r.get('expected'), 50)}\"" if r.get("expected") else ""))


def res_rule(ag, key):
    """A grammar rule's record: its answers by part (the step's own, Use it, More practice, Write 10 more's, its page's
    practice), its mistakes, how it went in the Grammar refresh and when it comes back there, and their wrong answers on it
    lately wherever they were (the step, its page, a cheat sheet's block on it, an explainer about it, the Grammar
    refresh), newest first."""
    from deutsch import _read_json
    de = ag.de
    m = re.fullmatch(r"([a-z0-9-]+)/([a-z0-9-]+)", key)
    g = next((g for g in (de.unit(m.group(1)) or {}).get("grammar") or [] if g.get("id") == m.group(2)), None) if m and m.group(1) in de.meta else None
    if not g:
        raise ValueError("A rule is rule:<unit>/<grammar id>, as get_unit grammar names it" + (f" ({m.group(1)}'s: {', '.join(x['id'] for x in de.unit(m.group(1))['grammar'])})"
                                                                                                if m and de.unit(m.group(1)) else "") + ".")
    uid, gid = m.groups()
    st = de.state()
    rec = rule_record((st.get("units") or {}).get(uid) or {}, g)
    cur = _read_json(de.prog / "generated" / "fresh.json", {}).get(f"{uid}/{gid}")
    cards = [x["id"] for x in de.explainer_index().get(f"{uid}/{gid}") or []]
    out = [f"rule:{key} · {_clean(g.get('title'), 70)} ({de.meta[uid]['level']}, {de.meta[uid]['title']}) · {grammar_href(uid, gid)} · its page #/de/grammar/{uid}/{gid}",
           "Answered: " + "; ".join(f"{PART_NAME[p]} {_got(rec, p)}" for p in ("step", "use", "more", "extra") if rec.get(p)) + ("; " if rec else "")
           + f"its page's practice {fresh_line(cur)}"]
    try:
        grp = de._mistake_groups(st, de.grammar_index(st)).get(gid) or {}
        if grp.get("n"):
            out.append(f"Mistakes recorded on it: {de._count(grp['n'])}, the last {_day(grp.get('last'))}")
    except Exception:
        pass
    title = g.get("title")
    where = lambda r: {"unit": PART_NAME.get((grammar_part(r.get("key"), g) or ("", ""))[1], "the step"), "grammar": "its page's practice", "refresh": "the Grammar refresh"}.get(
        str(r.get("where")).split(":")[0]) or str(r.get("where")).replace("sheet:", "cheat sheet ").replace("explainer:", "explainer ")
    rows = answers(de, lambda r: (r.get("where") == f"unit:{uid}" and bool(grammar_part(r.get("key"), g))) or r.get("where") == f"grammar:{uid}/{gid}"
                   or (str(r.get("where")).startswith("sheet:") and r.get("topic") == title) or r.get("where") in [f"explainer:{c}" for c in cards]
                   or (r.get("where") == "refresh" and r.get("point") == key))
    wrong = [r for r in rows if not r.get("ok")][::-1]
    rf, sched = [r for r in rows if r.get("where") == "refresh"], ((st.get("refresh") or {}).get("pts") or {}).get(key)
    if rf or isinstance(sched, dict):  # (when it comes back there: deutsch.refresh_answer's ladder)
        out.append(f"The Grammar refresh: {sum(1 for r in rf if r.get('ok'))} of its last {len(rf)} answers there right"
                   + (f"; due there again {sched.get('due')}" if isinstance(sched, dict) and sched.get("due") else ""))
    out.append(f"Wrong lately ({len(wrong)} of their last {len(rows)} answers on it), newest first: " + "; ".join(_wrong_line(r, where(r)) for r in wrong[:12])
               if wrong else f"None of their last {len(rows)} answers on it was wrong." if rows else "No answers on it recorded yet.")
    return "\n".join(out)


def res_sheet(ag, key):
    """A cheat-sheet block's practice (sheet_practice.py's file): the bank, this run, and the questions most often wrong
    with their last wrong answer."""
    from sheet_practice import key_answer, CAP as BANK
    de = ag.de
    m = re.fullmatch(r"([a-z0-9-]+)/([a-z0-9-]+)", key.lower())
    sh = de.sheet(m.group(1)) if m else None
    b = next((b for b in (sh or {}).get("blocks") or [] if b.get("id") == m.group(2)), None) if sh else None
    if not b:
        raise ValueError("A block's practice is sheet:<sheet>/<block id>, as look_up cheat_sheets names it" + (_near(m.group(2), [x.get("id") for x in sh["blocks"]]) if sh else "") + ".")
    try:
        data = de.sheet_practice.load(sh["id"], b["id"])
    except Exception as e:
        raise LookupError(f"That block's practice can't be read ({type(e).__name__}).") from None
    qs = [q for q in data.get("questions") or [] if isinstance(q, dict)]
    ans = (data.get("run") or {}).get("answers") or {}
    out = [f"sheet:{sh['id']}/{b['id']} · {_clean(sh.get('title'), 40)} · {_clean(b.get('title'), 60)} · #/de/grammar/sheets/{sh['id']}/{b['id']}/practice",
           f"Bank: {len(qs)} of {BANK} questions; run {(data.get('run') or {}).get('id', 1)} (since {_day((data.get('run') or {}).get('started'))}): "
           f"{len(ans)} answered, {sum(1 for a in ans.values() if isinstance(a, dict) and a.get('ok'))} right; {len(data.get('runs') or [])} runs before"]
    asked = lambda ex: ex.get("prompt") or (ex.get("answers") or [""])[0] or " ".join(ex.get("words") or [])
    tried = [q for q in qs if q.get("history")]
    wrong = sorted((q for q in tried if any(not x.get("ok") for x in q["history"])),
                   key=lambda q: (-sum(1 for x in q["history"] if not x.get("ok")), -q["history"][-1].get("ts", 0)))
    for q in wrong[:10]:
        h = q["history"]
        last = next(x for x in reversed(h) if not x.get("ok"))
        out.append(f"- \"{_clean(asked(q.get('ex') or {}), 80)}\": {sum(1 for x in h if x.get('ok'))} of {len(h)} right; last wrong {_day(last.get('ts'))}, "
                   f"they wrote \"{_clean(last.get('answer'), 50)}\", key \"{_clean(key_answer(q.get('ex') or {}), 50)}\"")
    out.append(f"Never wrong: {len(tried) - len(wrong)}; not tried yet: {len(qs) - len(tried)}." if qs else "No questions written yet.")
    return "\n".join(out)


def res_explainer(ag, key):
    """An explainer's exercises: how far they got, and each one now wrong with what they wrote (answers.jsonl)."""
    de = ag.de
    c = next((c for c in de.explainer_list() if c.get("id") == key), None)
    if not c:
        raise ValueError(f"There's no explainer {key[:40]!r}" + _near(key, [x.get("id") for x in de.explainer_list()]) + ".")
    rows = answers(de, lambda r: r.get("where") == f"explainer:{key}")
    last = {}
    for r in rows:
        last[str(r.get("key"))] = r
    wrong = [r for r in last.values() if not r.get("ok")]
    return "\n".join([f"explainer:{key} · {_clean(c.get('title'), 60)} ({c.get('level')}) · #/de/grammar/cards/{key}/practice · rules {', '.join(c.get('points') or []) or '-'}",
                      f"Exercises: {c.get('exercises', 0)}; {c.get('done', 0)} answered, {c.get('right', 0)} right"]
                     + (["Wrong now: " + "; ".join(_wrong_line(r) for r in wrong[:12])] if wrong else []))


def _uid_of(ag, key, what):
    if key not in ag.de.meta or not ag.de.unit(key):
        raise ValueError(f"{what} is named by its unit, as get_unit names it ({what.split()[0].lower()}:a1-01).")
    return key


def res_read(ag, key):
    """A unit's Read & listen step: each question with their last answer and the key, the words looked up and added."""
    uid = _uid_of(ag, key, "A text's result")
    de = ag.de
    t = (de.unit(uid) or {}).get("text") or {}
    qs = t.get("questions") or []
    rows = latest(answers(de, lambda r: r.get("where") == f"read:{uid}"))
    rd = (((de.state().get("units") or {}).get(uid) or {}).get("steps") or {}).get("read")
    looked, added = lookups(de, f"read:{uid}")
    return "\n".join([f"read:{uid} · \"{_clean(t.get('title'), 60)}\", the text of {de.meta[uid]['title']} ({uid}) · {_answered(rows, len(qs))}"
                      + (f" · step done {_day(rd)}" if rd else "") + f" · #/de/unit/{uid}/read", *q_lines(qs, rows)]
                     + ([looked_line(looked, added)[0].upper() + looked_line(looked, added)[1:]] if looked or added else []))


def res_reader(ag, key):
    """A Listen & read text of theirs: what it is, each question with their last answer, the words looked up and added."""
    from deutsch import _read_json
    de = ag.de
    r = _read_json(de.prog / "readers" / f"{key}.json", None) if re.fullmatch(r"[\w-]{1,60}", key) else None
    if not isinstance(r, dict):
        raise LookupError(f"There's no Listen & read text {key[:40]!r} of theirs (look_up readers lists them).")
    qs = [q for q in r.get("questions") or [] if isinstance(q, dict)]
    rows = latest(answers(de, lambda x: x.get("where") == f"input:{key}"))
    looked, added = lookups(de, f"input:{key}")
    return "\n".join([f"reader:{key} · {_day(r.get('ts'))} · \"{_clean(r.get('title'), 60)}\", {r.get('level')} "
                      f"{'listening dialogue (hidden until its questions are answered)' if r.get('kind') == 'listen' else 'reading text'}"
                      + (f" on \"{_clean(r.get('topic'), 50)}\"" if r.get("topic") else "") + (" · not checked (the second reading failed)" if r.get("checked") is False else "")
                      + f" · {_answered(rows, len(qs))} · #/de/input/{key}",
                      *q_lines([{"type": "choice", **q} for q in qs], rows)]
                     + ([looked_line(looked, added)[0].upper() + looked_line(looked, added)[1:]] if looked or added else []))


def res_sounds(ag, key):
    """A unit's Sounds step: every item with its takes (what Whisper heard, matched or not), the ones not said yet."""
    uid = _uid_of(ag, key, "Sounds' result")
    s = (ag.de.unit(uid) or {}).get("sounds") or {}
    items = s.get("items") or []
    if not items:
        raise LookupError(f"{uid} has no Sounds step.")
    takes = sound_takes(ag.de, uid)
    out = [f"sounds:{uid} · {_clean(s.get('focus'), 70)} ({ag.de.meta[uid]['title']}) · {sounds_line(items, takes, 0).split('; not yet')[0]} · #/de/unit/{uid}/sounds"]
    for i, it in enumerate(items):
        ts = takes.get(str(i)) or []
        heard = [f"\"{_clean(t.get('answer'), 40) or '(nothing caught)'}\"{' ✓' if t.get('ok') else ''}" for t in ts[-3:]]
        out.append(f"{i + 1}. \"{_clean(it.get('de'), 50)}\": " + (("matched" if ts[-1].get("ok") else "not matched") + f", heard {', '.join(heard)}"
                                                                     + (f" ({len(ts)} takes)" if len(ts) > 3 else "") if ts else "not said"))
    return "\n".join(out)


def res_real(ag, key):
    """A unit's Real German step: each item with its task, whether they marked it done, the minutes and their note; the
    podcast lessons heard."""
    uid = _uid_of(ag, key, "Real German's result")
    k = K(ag, uid)
    st = step_real(k)
    if not st["parts"]:
        raise LookupError(f"{uid} has no Real German.")
    return "\n".join([f"real:{uid} · Real German of {k.meta['title']} ({uid}) · {st['brief']} · #/de/unit/{uid}/real",
                      "What they say they did, with no result of its own:"]
                     + [f"- {p['name']}: {p['state']}" + (f"; {_clean(next((x.get('task') for x in k.u.get('real') or [] if x.get('url') == p['id']), ''), 300)}"
                                                         if p["id"].startswith("http") else "") for p in st["parts"]])


# (get_result's kinds: one function each, from what their pages record)
RESULTS = {"speak": res_speak, "write": res_write, "check": res_check, "level": res_level, "mix": res_mix, "tests": res_tests,
           "drill": res_drill, "handin": res_handin,
           "rule": res_rule, "sheet": res_sheet, "explainer": res_explainer,
           "read": res_read, "reader": res_reader, "sounds": res_sounds, "real": res_real,
           "saved": res_saved, "playground": res_playground}


def result(ag, rid):
    rid = str(rid or "").strip()
    if REF_CARD.fullmatch(rid):
        raise ValueError(f"{rid} is a card: get_card shows it.")
    m = RID.fullmatch(rid)
    if not m or m.group(1) not in RESULTS:
        raise ValueError(f"A result's id is kind:key, as a report or get_unit names it ({', '.join(RESULTS)}), not {rid[:40]!r}.")
    kind, key = m.groups()
    more = {"speak": f"sessions/{key}.json in their progress folder", "write": f"writing/{key}.json in their progress folder"}.get(
        kind, "the page its report's receipt opens")
    return capped(RESULTS[kind](ag, key), more=more)


REF_CARD = re.compile(r"ag-\d{8}#\d{1,4}")


def result_id(kind, key):
    """The id a report line carries for its result, and how it says it: " (details: get_result speak:…)"."""
    return f" (details: get_result {kind}:{key})"
