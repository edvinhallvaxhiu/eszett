"""Practice for one block of a cheat sheet (content/sheets): a bank of exercises Claude writes for that block, kept per
profile in progress/sheet-practice/<sheet>-<block>.json (<sheet>: the level, "a1", or a topic sheet's id), done in runs.

A bank holds at most CAP questions. The first visit asks Claude for FIRST of them, "Generate more" for MORE (fewer when
that would pass the cap). Each question keeps its own history (every answer: when, what was given, right or wrong, in
which run), so deleting a question deletes its history too. A run is one go through the bank: Reset starts a new one
(the answers shown are cleared; the questions and their history stay). A wrong answer is a mistake like any other: it
counts for the grammar point (DeutschAPI._mistake) and becomes a review card through the usual path (_mistake_cards).
A topic sheet's block may link no grammar point (Redemittel, words): its questions rest on the block's own text, and a
wrong answer is a mistake on the block's title, with no point.

The file:
  {"level" (a level's sheet) or "sheet" (a topic sheet's id), "block",
   "questions": [{id, ex, point, added, tries, right, history: [{ts, answer, ok, run, judged?, card?, counted?}]}],
   (counted: what a wrong answer counted as a mistake, its receipt, which a "right too" from Claude takes back; ex's
   unchecked: written when its key couldn't be read once more, DeutschAPI._checked_exercises)
   "run": {id, started, answers: {qid: {ok, answer, ts}}}, "runs": [{id, started, ended}] (the runs before this one),
   "dropped": [what deleted questions tested (ident), so Claude doesn't write them again]}
A question's tries and right count every answer it has had: its history keeps only the last HISTORY_MAX. (Files from
before they were kept count them from the history.)
"""

import json
import re
import time
import uuid

CAP = 100  # questions a block's bank keeps at most
FIRST = 15  # written on the first visit
MORE = 10  # written by "Generate more"
HISTORY_MAX = 200  # answers kept per question
DROPPED_MAX = 300
BLOCK_ID = re.compile(r"[a-z0-9-]{1,60}")
SHEET_ID = re.compile(r"[a-z0-9-]{1,60}")  # a level ("a1") or a topic sheet's id
LEVEL_ID = re.compile(r"[a-z]\d")
LEVEL_NAME = {"A1": "beginner", "A2": "elementary", "B1": "intermediate", "B2": "upper intermediate", "C1": "advanced"}


def _now():
    return time.time()


GAP = re.compile(r"_{3,}")
EXAMPLE = re.compile(r"[A-ZÄÖÜ][^.!?|→():+…\n]*[.!?]")  # a sentence in a block's text (its examples, mostly)


def ident(e):
    """What an exercise tests, to tell one from another: the sentence its key makes, or its prompt with its key (with a
    choice's options when the prompt has no gap). Never its instruction alone: many share one ("Put the words in
    order.", "Which sentence is correct?")."""
    t, prompt = e.get("type"), str(e.get("prompt") or "")
    if t == "order":
        return str((e.get("answers") or [""])[0] or " ".join(e.get("words") or []))
    if t == "gap" or (t == "choice" and GAP.search(prompt)):
        return filled(e, key_answer(e))
    if t == "choice":
        return f"{prompt} {' / '.join(map(str, e.get('options') or []))}"
    k = key_answer(e)
    return f"{prompt} → {k}" if k else prompt


def keys(e):
    """The texts an exercise is a repeat of: its ident, and a prompt that is a sentence of its own (has a gap). That
    also matches what files from before ident kept in "dropped" (the prompt); an instruction-only prompt never does."""
    prompt = str(e.get("prompt") or "")
    return {_same(ident(e))} | ({_same(prompt)} if GAP.search(prompt) else set())


def _same(s):
    return re.sub(r"[\W_]+", " ", str(s).casefold()).strip()


def _words(s):
    return set(re.findall(r"\w+", str(s).replace("**", "").casefold()))


def examples(b):
    """The block's own example sentences (three words or more), which questions mustn't copy with a word swapped. A
    phrases block has none: its phrases are what's learnt, and a question may use one whole."""
    if b.get("type") == "phrases":
        return []
    return [m.group(0).strip() for m in EXAMPLE.finditer(block_text(b).replace("**", "").replace("~~", "")) if len(_words(m.group(0))) >= 3]


def copies(e, exs):
    """Whether the sentence an exercise's key makes is one of the block's examples with a word or two changed: most of
    its words (three or more) the same."""
    w = _words(filled(e, key_answer(e)))
    return any(len(w & x) >= 3 and len(w & x) / max(len(w), len(x)) >= 0.6 for x in map(_words, exs))


def filled(ex, answer):
    """The sentence the learner made (or the key, given the key's answer): a gap's parts put into its prompt, a choice's
    option into the gap it fills, or after its prompt and options when it has no gap (so the mistake keeps its
    question: a bare "der" would stand for every mistake that is just "der"); any other answer as it is."""
    t, prompt, answer = ex.get("type"), str(ex.get("prompt") or ""), str(answer or "")
    if t == "gap":
        parts = iter(answer.split(" | "))
        return GAP.sub(lambda m: next(parts, "…"), prompt)
    if t == "choice":
        if GAP.search(prompt):
            return GAP.sub(lambda m: answer, prompt, count=1)
        return f"{prompt} ({' / '.join(map(str, ex.get('options') or []))}) → {answer}" if answer else ""
    return answer


def key_answer(ex):
    if ex.get("type") == "choice":
        opts = ex.get("options") or []
        return opts[ex["answer"]] if isinstance(ex.get("answer"), int) and 0 <= ex["answer"] < len(opts) else ""
    return (ex.get("answers") or [""])[0]


def block_text(b):
    """A block as plain lines (sheets.js blockText says the same): for Claude, and the tutor's context."""
    t = b.get("type")
    j = " | ".join
    rows = {
        "table": lambda: [j(b["head"]), *[j(r) for r in b["rows"]]],
        "conjugation": lambda: [j(["", *[v["inf"] for v in b["verbs"]]]), *[j([p, *[v["forms"][i] for v in b["verbs"]]]) for i, p in enumerate(b["persons"])]],
        "positions": lambda: [j(b["head"]), *[f"{r['label']}: {j(r['cells'])}" for r in b["rows"]]],
        "patterns": lambda: [f"{(r.get('label') + ': ') if r.get('label') else ''}{r['pattern']} → {r['example']} ({r['en']})" for r in b["rows"]],
        "scale": lambda: [f"{b['top']} → {b['bottom']}", *[f"{s['word']} ({s['en']})" + (f": {s['example']}" if s.get("example") else "") for s in b["steps"]]],
        "contrast": lambda: [f"{s['label']}: {s['rule']}. {' '.join(s['examples'])}" for s in b["sides"]],
        "timeline": lambda: [f"{s['label']}: {s['form']} → {s['example']} ({s['en']})" for s in b["steps"]],
        "rules": lambda: list(b["items"]),
        "phrases": lambda: [f"{r['de']} ({r['en']})" for r in b["rows"]],
    }.get(t, lambda: [])()
    return "\n".join([f"## {b['title']} ({b.get('subtitle', '')})", *rows, *([b["note"]] if b.get("note") else [])])


MISSES_SHOWN = 12  # the learner's latest misses in the bank Claude is shown when it writes more


def struggles(data, titles):
    """What this block's bank says the learner gets wrong, for Claude writing more: each point's record (its questions'
    answers, every run), then their latest misses, one per question, newest first, the ones still wrong first (what
    was asked, what they wrote, the key). titles: point id -> its title. "" before any answer."""
    per, misses = {}, []
    for q in data["questions"]:
        h = q.get("history") or []
        tries, right = q.get("tries", len(h)), q.get("right", sum(1 for x in h if x.get("ok")))
        if tries:
            t = per.setdefault(q.get("point") or "", [0, 0])
            t[0] += tries
            t[1] += right
        wrong = [x for x in h if x.get("ok") is False]
        if wrong:
            misses.append((h[-1] is not wrong[-1], -(wrong[-1].get("ts") or 0), q, wrong[-1]))
    if not per:
        return ""
    lines = [f"- {titles.get(ref, ref or 'the block')}: {r} of {n} right ({round(100 * r / n)}%)"
             for ref, (n, r) in sorted(per.items(), key=lambda kv: kv[1][1] / kv[1][0])]
    out = "How the learner has done on this block's exercises so far, weakest point first:\n" + "\n".join(lines) + "\n\n"
    if misses:
        rows = []
        for fixed, _, q, x in sorted(misses, key=lambda m: m[:2])[:MISSES_SHOWN]:
            ex = q["ex"]
            t, prompt = ex.get("type"), str(ex.get("prompt") or "")
            # (what was asked, then the sentence they made and the key's; a choice with no gap: just the two options)
            plain = t == "choice" and not GAP.search(prompt)
            task = " ".join(filter(None, [prompt, f"({' / '.join(map(str, ex.get('options') or []))})" if plain else "",
                                          f"[words: {' / '.join(map(str, ex.get('words') or []))}]" if ex.get("words") else ""]))
            ans = str(x.get("answer") or "").strip()
            gave = (ans if plain else filled(ex, ans).strip()) if ans else "(skipped)"
            key = key_answer(ex) if plain else filled(ex, key_answer(ex)).strip()
            rows.append(f"- [{titles.get(q.get('point'), q.get('point') or '')}] {t}: {task[:300]} | they wrote: {gave[:200]} "
                        f"| right: {str(key)[:200]}{' (right since)' if fixed else ''}")
        out += ("Their latest wrong answers here (still wrong first):\n" + "\n".join(rows) + "\n\n"
                "Aim about a third of your exercises at what these show they get wrong: the same rule or form in new sentences "
                "(never one of these again, nor the same sentence with a word swapped), and the rest across the block as asked.\n\n")
    return out


SYSTEM_EXTRA = (" These exercises practise one block of the learner's cheat sheet: only the forms, rules, phrases or words "
                "that block shows, and nothing from a later level. Every sentence is your own (not the sheet's examples "
                "with a word swapped, not from a textbook).{point} For translate and transform, answers lists every correct "
                "version a learner at this level might write: each word order that is right, and each common verb or word "
                "that fits.")
POINT_RULE = " Give each exercise the point it practises (one of the ids you're given)."
PHRASES_RULE = ("The phrases are set expressions to learn as they are: an exercise may use one whole, in a new situation (a "
                "word of it to fill in, the phrase that fits a situation, an English line to say in German).\n\n")
SHOWN_DROPPED = 50  # deleted questions Claude is shown (after every question the bank has)


def _plain(s):
    """A sheet's text without its two markers (common.js plain): a mistake's topic."""
    return str(s or "").replace("**", "").replace("~~", "")


class SheetPractice:
    """Addressed by the sheet's id (a level's, "a1", or a topic sheet's) and the block's: the sheet's level is the
    CEFR level the questions are written at."""

    def __init__(self, de):
        self.de = de
        self.running = {}  # "<sheet>/<block>" -> the job writing questions for it

    # -- the block and its file ------------------------------------------------

    def block(self, sid, bid):
        sheet = self.de.sheet(sid) if SHEET_ID.fullmatch(str(sid).lower()) else None
        b = next((b for b in (sheet or {}).get("blocks") or [] if b.get("id") == bid), None) if BLOCK_ID.fullmatch(str(bid)) else None
        if not b:
            raise LookupError("There's no such block on this cheat sheet.")
        return sheet, b

    def points(self, b):
        """The block's grammar points that exist in the course: [(ref, unit id, grammar)]."""
        out = []
        for ref in b.get("points") or []:
            uid, _, gid = ref.partition("/")
            g = next((g for g in (self.de.unit(uid) or {}).get("grammar") or [] if g["id"] == gid), None) if uid in self.de.meta else None
            if g:
                out.append((ref, uid, g))
        return out

    def path(self, sid, bid):
        return self.de.prog / "sheet-practice" / f"{sid.lower()}-{bid}.json"

    def load(self, sid, bid):
        from deutsch import _read_json
        data = _read_json(self.path(sid, bid), None, strict=True)  # (one that doesn't parse isn't written over)
        if not isinstance(data, dict):
            data = {}
        if LEVEL_ID.fullmatch(sid.lower()):
            data.setdefault("level", sid.upper())
        else:
            data.setdefault("sheet", sid.lower())
        data.setdefault("block", bid)
        data.setdefault("questions", [])
        data.setdefault("runs", [])
        data.setdefault("dropped", [])
        if not isinstance(data.get("run"), dict):
            data["run"] = {"id": 1, "started": int(_now()), "answers": {}}
        data["run"].setdefault("answers", {})
        return data

    def save(self, level, bid, data):
        self.de._write(self.path(level, bid), data)

    # -- what the page shows -----------------------------------------------------

    @staticmethod
    def stats(q):
        h = q.get("history") or []
        return {"tries": q.get("tries", len(h)), "right": q.get("right", sum(1 for x in h if x.get("ok"))), "last_ok": h[-1]["ok"] if h else None,
                "last": h[-1]["ts"] if h else None}

    def payload(self, sid, bid):
        sheet, b = self.block(sid, bid)
        L, sid = sheet["level"], sheet["id"]
        data = self.load(sid, bid)
        jid = self.running.get(f"{sid}/{bid}")
        job = self.de.jobs.get(jid) if jid else None
        runs = [*data["runs"], {**{k: data["run"][k] for k in ("id", "started")}, "ended": None}]
        for r in runs:  # (counted in questions, each by its last answer in the run, as the practice bar counts them)
            last = [xs[-1] for q in data["questions"] if (xs := [x for x in q.get("history") or [] if x.get("run") == r["id"]])]
            r.update(done=len(last), right=sum(1 for x in last if x.get("ok")))
        return {"level": L, "sheet": sheet["title"], "sheet_id": sid, "kind": sheet["kind"], "cap": CAP,
                "block": {k: b.get(k) for k in ("id", "type", "title", "subtitle")}, "text": block_text(b),
                "points": [{"ref": ref, "title": g["title"]} for ref, _, g in self.points(b)],
                "questions": [{**q, **self.stats(q)} for q in data["questions"]],
                "run": data["run"], "runs": runs[::-1],
                "job": jid if job and job.get("state") == "running" else None,
                "error": job.get("error") if job and job.get("state") == "error" and not data["questions"] else None}

    # -- writing questions (a job: DeutschAPI._do_sheet_practice) ------------------

    def generate(self, sid, bid):
        """Starts Claude writing questions for this block (or says which job already is): FIRST for an empty bank, else
        MORE, never past CAP."""
        sheet, b = self.block(sid, bid)
        sid = sheet["id"]
        key = f"{sid}/{bid}"
        with self.de.lock:
            jid = self.running.get(key)
            if jid and (self.de.jobs.get(jid) or {}).get("state") == "running":
                return jid
            have = len(self.load(sid, bid)["questions"])
            room = CAP - have
            if room <= 0:
                raise ValueError(f"This block has {CAP} questions, the most it keeps. Delete some to make room.")
            jid = self.de._job("sheet-practice", {"sheet": sid, "block": bid, "n": min(FIRST if not have else MORE, room)})
            self.running[key] = jid
            return jid

    def write(self, req):
        """The job: Claude writes req["n"] new questions for the block; they're added to its bank (deduplicated against
        what it has and what was deleted, and trimmed to the room left when they're saved)."""
        import claude_json
        from deutsch import PRACTICE_SCHEMA, PRACTICE_SYSTEM, EXERCISE, _valid_exercise
        sheet, b = self.block(req.get("sheet") or req["level"], req["block"])  # ("level": a job from before topic sheets)
        L, sid, bid = sheet["level"], sheet["id"], b["id"]
        pts = self.points(b)
        refs = [ref for ref, _, _ in pts] or list(b.get("points") or [])  # (none: a topic sheet's block of phrases or words)
        data = self.load(sid, bid)
        n = max(1, min(int(req.get("n") or MORE), CAP - len(data["questions"])))
        # (what it has, all of it, before the newest deleted ones: a long "dropped" never crowds the bank out)
        used = [ident(q["ex"]) for q in data["questions"]] + data["dropped"][-SHOWN_DROPPED:]
        have = {k for q in data["questions"] for k in keys(q["ex"])} | {_same(x) for x in data["dropped"]}
        exs = examples(b)
        schema = json.loads(json.dumps(PRACTICE_SCHEMA))
        if refs:  # (the course's exercise, with the point it practises; with no point, the exercise as it is)
            schema["properties"]["exercises"]["items"] = {**EXERCISE, "required": ["type", "point"],
                                                          "properties": {**EXERCISE["properties"], "point": {"type": "string", "enum": refs}}}
        explain = "\n\n".join(f"### {g['title']} (point id {ref}, unit {uid})\n{g['explain'][:1800]}" for ref, uid, g in pts)
        name = (f"Cheat sheet {L} ({LEVEL_NAME.get(L, '')})" if sheet["kind"] == "level"
                else f"Topic cheat sheet \"{sheet['title']}\" ({sheet.get('subtitle', '')}; for {L}, {LEVEL_NAME.get(L, '')})")
        weak = struggles(data, {ref: g["title"] for ref, _, g in pts})
        items = []
        for attempt in range(3):  # (a reply can come up short, or repeat one: asked again only when it's well short)
            if attempt and len(items) >= n - 2:
                break
            seen = [*used, *map(ident, items)]
            prompt = (f"{name}, block \"{b['title']}\" ({b.get('subtitle', '')}). What the block shows "
                      f"(test only {'these forms and rules' if pts else 'what it shows'}):\n{block_text(b)}\n\n" +
                      (PHRASES_RULE if b.get("type") == "phrases" else "") +
                      (f"The block's own example sentences (don't reuse their frames, not even with a word or two swapped):\n" +
                       "\n".join(f"- {x}" for x in exs) + "\n\n" if exs else "") +
                      (f"Background only, the course's explanation of the grammar points it links to (leave out anything only "
                       f"this mentions, such as forms another block covers):\n{explain}\n\n" if pts else "") +
                      f"Exercises this block already has, with their answers (none of yours may repeat or closely copy these: "
                      f"vary the sentence frames, the people and the nouns, not only the wording):\n" +
                      ("\n".join(f"- {x}" for x in seen[-(CAP + SHOWN_DROPPED):]) or "(none yet)") +
                      f"\n\nWords the learner knows: {', '.join(self.de._known_words(100))}\n\n" +
                      weak +
                      self.de._brief("practice", [g["title"] for _, _, g in pts] or [_plain(b["title"])],
                                     "What the course knows about the learner (aim some items at their gaps here)") +
                      f"Write {n - len(items)} new exercises on what this block shows, at {L} level, easy to harder, mixing at "
                      f"least 4 types and spread over the block's rows and rules. Use only vocabulary and grammar of {L} and the "
                      f"levels before it." + (f" Set point to the id of the grammar point each one practises: {', '.join(refs)}." if refs else ""))
            try:
                out = claude_json.ask(prompt, schema, PRACTICE_SYSTEM + SYSTEM_EXTRA.format(point=POINT_RULE if refs else ""), model=None)
            except RuntimeError:
                if not items:  # (a later try failing keeps what the earlier ones wrote)
                    raise
                break
            got = out.get("exercises") if isinstance(out, dict) else None
            for e in got if isinstance(got, list) else []:
                if isinstance(e, dict) and _valid_exercise(e) and not keys(e) & have and not copies(e, exs) and len(items) < n:
                    items.append(e)
                    have |= keys(e)
        # (each read once more against its key before it's kept: DeutschAPI._checked_exercises)
        items = self.de._checked_exercises(items, f"{name}, block \"{b['title']}\" ({b.get('subtitle', '')}), at {L} level"
                                           + (f"; its grammar points: {', '.join(g['title'] for _, _, g in pts)}" if pts else ""))
        if not items:
            raise RuntimeError("Claude didn't write any usable questions. Try again.")
        with self.de.lock:  # (saved against the bank as it is now: questions may have been deleted or added meanwhile)
            data = self.load(sid, bid)
            have = {k for q in data["questions"] for k in keys(q["ex"])}
            room = CAP - len(data["questions"])
            fresh = [e for e in items if not keys(e) & have][:max(0, room)]
            t = int(_now())
            for e in fresh:
                point = e.pop("point", None)
                data["questions"].append({"id": uuid.uuid4().hex[:10], "ex": e, "point": point if point in refs else (refs[0] if refs else None),
                                          "added": t, "history": []})
            self.save(sid, bid, data)
        self.de.log("sheet-practice", f"{L if sheet['kind'] == 'level' else sheet['title']} · {b['title']} · {len(fresh)} new questions")
        return {"added": len(fresh), "total": len(data["questions"])}

    # -- answering, deleting, starting again -----------------------------------

    def answer(self, sid, bid, req, st):
        """One answer: kept in the question's history and the run's answers. judged: Claude's word on the answer just
        given (common.js "I think mine is right too"), which replaces its result instead of adding an answer. For the
        grammar point, a judged-right answer takes back what the wrong one before it counted (its receipt, "counted" on
        that answer: DeutschAPI._mistake_back; the key was too narrow, not the learner wrong) and counts a right try; a
        judged-wrong one adds nothing (that mistake is counted already). A question with no grammar point of the block's
        (none, or one it no longer lists) counts it as a mistake on the block's title instead."""
        sheet, b = self.block(sid, bid)
        sid = sheet["id"]
        data = self.load(sid, bid)
        q = next((q for q in data["questions"] if q["id"] == req.get("q")), None)
        if not q:
            raise LookupError("This question was deleted.")
        if req.get("run") is not None and req.get("run") != data["run"]["id"]:
            raise LookupError("These questions were reset since this page opened. Reload it to start again.")
        ok, answer, t, run = bool(req.get("ok")), str(req.get("answer") or "")[:300], int(_now()), data["run"]["id"]
        h = q.setdefault("history", [])
        last = h[-1] if h else None
        count, s, back = True, self.stats(q), None
        if req.get("judged") and last and last.get("run") == run and not last.get("ok"):
            back = last.pop("counted", None) if ok else None
            last.update(ok=ok, judged=True)
            q.update(tries=s["tries"], right=s["right"] + ok)
            count = ok
            if ok and last.get("card"):  # Claude says it was right: the mistake card it made goes, unless reviewed already
                cards = self.de.cards()  # (curated or not: the card editor often finishes before the judge does)
                c = cards.get(last["card"])
                if c and c.get("src") == self.src(sheet, bid) and not c.get("reps"):
                    del cards[last["card"]]
                    self.de.save_cards(cards)
                last.pop("card", None)
        else:
            last = {"ts": t, "answer": answer, "ok": ok, "run": run}
            h.append(last)
            del h[:-HISTORY_MAX]
            q.update(tries=s["tries"] + 1, right=s["right"] + ok)
            if not ok:
                cid = self.card(sheet, b, q, answer)
                if cid:
                    last["card"] = cid
        data["run"]["answers"][q["id"]] = {"ok": ok, "answer": answer, "ts": t}
        ref = q.get("point") or ""
        g = next((g for r, _, g in self.points(b) if r == ref), None)
        src, key = f"sheet:{sid}-{bid}", f"sheet:{sid}-{bid}:{q['id']}:{run}:{q['tries']}:{'ok' if ok else 'x'}"
        if back:
            self.de._mistake_back(st, back)
        if count:  # it counts for the grammar point, like a rule's own exercises (no point for it: a block of phrases or
            # words, or a question saved before the block had one, or whose point went: a mistake on what the block is about)
            r = self.de._mistake(st, g["title"], ok=ok, src=src, point=g["id"], key=key) if g else self.de._mistake(st, _plain(b["title"]), ok=ok, src=src, key=key)
            if r and not ok:
                last["counted"] = r  # (what a "right too" from Claude takes back)
        if back or count:
            self.de.save(st)
        self.save(sid, bid, data)
        # (Tandem's practice on this sheet, for its Submit. Claude's word on the answer just given is that answer's verdict:
        # Tandem folds it into the answer of the same question in this run, as for every page: log_answer's judged)
        self.de.log_answer(f"sheet:{sid}/{bid}", ok, {**req, "topic": req.get("topic") or _plain(b["title"])}, key=f"{q['id']}:{run}")
        return {"question": {**q, **self.stats(q)}}

    @staticmethod
    def src(sheet, bid):
        """A card's source: "sheet A1 <block>" for a level's sheet, "sheet <sheet id> <block>" for a topic sheet."""
        return f"sheet {sheet['level'] if sheet['kind'] == 'level' else sheet['id']} {bid}"

    def card(self, sheet, b, q, answer):
        """A wrong answer as a review card, through the course's one way of making mistake cards (_mistake_cards: the
        same id for the same mistake from anywhere, the card editor after). The card's id when this answer made it."""
        ex = q["ex"]
        if ex.get("type") == "free":
            return None
        wrong, right = filled(ex, answer).strip(), filled(ex, key_answer(ex)).strip()
        if not wrong or not right:
            return None
        g = next((g for r, _, g in self.points(b) if r == q.get("point")), None)
        task = ex.get("prompt") or " / ".join(ex.get("words") or [])
        where = sheet["level"] if sheet["kind"] == "level" else f"{sheet['title']} ({sheet['level']})"
        made = self.de._mistake_cards([{"wrong": wrong, "right": right, "why": ex.get("explain"), "topic": g["title"] if g else _plain(b["title"]),
                                        **({"point": g["id"]} if g else {})}], self.src(sheet, b["id"]),
                                      lambda said_: {"task": f"{ex.get('type')}: {task}", "sheet": f"{where} · {_plain(b['title'])}"})
        return made[0] if made else None

    def delete(self, sid, bid, ids):
        sid = self.block(sid, bid)[0]["id"]
        ids = {str(i) for i in ids or []}
        data = self.load(sid, bid)
        gone = [q for q in data["questions"] if q["id"] in ids]
        if gone:
            data["questions"] = [q for q in data["questions"] if q["id"] not in ids]
            for q in gone:
                data["run"]["answers"].pop(q["id"], None)
            data["dropped"] = [*data["dropped"], *(ident(q["ex"]) for q in gone)][-DROPPED_MAX:]
            self.save(sid, bid, data)
        return {"deleted": len(gone)}

    def reset(self, sid, bid):
        """A new run: the answers on screen cleared, the questions and every answer's history kept."""
        sid = self.block(sid, bid)[0]["id"]
        data = self.load(sid, bid)
        if data["run"]["answers"] or any(x.get("run") == data["run"]["id"] for q in data["questions"] for x in q.get("history") or []):
            data["runs"].append({"id": data["run"]["id"], "started": data["run"]["started"], "ended": int(_now())})
            data["run"] = {"id": data["run"]["id"] + 1, "started": int(_now()), "answers": {}}
            self.save(sid, bid, data)
        return {"run": data["run"]}
