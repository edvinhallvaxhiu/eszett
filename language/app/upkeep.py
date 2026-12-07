"""The daily tidy-up of the review cards (DESIGN §5, "The daily tidy-up"): a Learner Mind job (mind.py, kind "cards",
ref "upkeep") that runs once a day while the learner is away, so cards keep up with what the learner knows.

Its steps, in order (each safe to run twice; a step done today is not run again):

  unfold   a word practised inside a phrase card that has left Review comes back (also on every request that shows
           the queue: DeutschAPI._cards_ready)
  retire   words that meet the known-for-good rule as they stand (srs.retires, DeutschAPI.retire_at_rest): the ones
           an answer did not already take out (an older copy of the app beside this one, say)
  merge    mistake cards, or phrase cards, that are one exercise (same_exercise: one German sentence answers both, a
           gap in the same place, one kind): the others merged into the one with more answers
  fold     a verb, adjective or adverb due within FOLD_DUE_DAYS that a phrase card already practises, in every one of
           its answers and with its meaning in its English, is practised there instead of on its own card
  sentences  words asked inside sentences (sentences.py) with too few of the course's own get sentences written by
           Claude, each checked (sentences.valid) and kept in <progress>/generated/sentences.json

The merges are decided by the code alone (same_exercise): two cards are merged only when one German sentence answers
both, never on a model's word, so the step needs no call to Claude and never changes a card on a guess.

Every change is a line in editor.jsonl with the card as it was, so the Cards page lists it under "Changed in the
background" with Undo; the day's counts are kept in state.json "card_upkeep" and the run's in an `upkeep` log line.
Nothing is changed while the learner is using the app: the run waits for UPKEEP_QUIET without a request or an answer,
checks again before each step and each call to Claude, and stops when they come back; the next quiet spell goes on
from the step it stopped at, with what is left of the day's limits.
"""

import json
import os
import re

import claude_json
import sentences
from deutsch import (DONE_GAP, EDITED, MATURE_DAYS, _card_name, _now, _seed_only, _today, kept_out, norm_key)

UPKEEP_V = 1  # the shape of state.json "card_upkeep"
# Quiet: no request to the app (any page, any learner action: DeutschAPI.last_request, which starts at the app's start)
# and no answer in reviews.jsonl for this long, the app's own gap between two sittings. A Review page opened and not yet
# answered is a request, so nothing it shows is changed under it; the minutes after the app starts are quiet only
# once they have passed.
UPKEEP_QUIET = DONE_GAP
# One run's time for Claude, checked before each call (a call may take up to UPKEEP_CALL_SECS more): the Mind's own
# jobs wait behind it. A run out of time stops, and the next goes on after UPKEEP_REST.
UPKEEP_SECS = 240
UPKEEP_CALL_SECS = 120
UPKEEP_REST = 600
# A day's limits, so a day's changes can be read on the Cards page in a minute: merges and folds.
UPKEEP_MERGES = 20
UPKEEP_FOLDS = 20
# The file every copy of the app touches on a request (at most once a minute, DeutschAPI._seen), so a run in one copy
# sees the learner using another.
ACTIVE_FILE = ".active"
STEPS = ("unfold", "retire", "merge", "fold", "sentences")
COUNTS = ("unfolded", "retired", "merged", "folded", "sentences")
# A word is folded only when its own next review is this close (days): a fold of a word not due for months saves no
# review, and only takes it out of Review where its own answers would have kept it.
FOLD_DUE_DAYS = 30
# A host's answers are this many words or more: "Wie geht's?", "Vielen Dank", "Sei leise!" are set phrases, whose
# words don't carry their own sense the way a sentence's do (a fold into one takes the word out of Review for nothing).
FOLD_HOST_WORDS = 4
FOLD_POS = ("verb", "adj", "adv")  # (nouns never fold: a noun's card asks its article, which no sentence asks)


class Stop(Exception):
    """The run stops here and goes on later: `why` is "sitting" (the learner is back) or "time" (UPKEEP_SECS)."""

    def __init__(self, why):
        super().__init__(why)
        self.why = why


class ModelError(Exception):
    """Claude couldn't answer: the step is done for today with its error kept (tomorrow tries again)."""


# -- when it runs ------------------------------------------------------------------------------------------------

def last_answer(de):
    """The time of the last answer in reviews.jsonl (its last line), 0 without one. Reads the file's end only."""
    path = de.prog / "reviews.jsonl"
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 8192))
            tail = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return 0
    for line in reversed(tail):
        try:
            ts = json.loads(line).get("ts")
        except (ValueError, AttributeError):
            continue
        if isinstance(ts, (int, float)):
            return ts
    return 0


def last_seen(de):
    """The last request to this profile from any copy of the app: this process's own (de.last_request) or another's,
    which touches <progress>/.active (DeutschAPI._seen; the Mac app and ./run.sh can serve one progress folder side by
    side, and only one of them holds the Mind's lease)."""
    try:
        other = os.stat(de.prog / ACTIVE_FILE).st_mtime
    except OSError:
        other = 0
    return max(de.last_request or 0, other)


def quiet(de, now=None):
    """Whether the learner is away: no request for UPKEEP_QUIET (in any copy of the app: last_seen), and no answer in
    Review for as long."""
    now = now or _now()
    return now - last_seen(de) >= UPKEEP_QUIET and now - last_answer(de) >= UPKEEP_QUIET


def due(de, now=None):
    """Whether today's tidy-up has work left and may run now (mind.py's _schedule queues the job then). Cheap when it
    has run today (remembered in memory). Never raises: the worker calls it on every turn."""
    try:
        today = _today()
        if de.closed or de.upkeep_day == today:
            return False
        now = now or _now()
        if not quiet(de, now):
            return False
        rec = de.state().get("card_upkeep") or {}
        if rec.get("day") == today and rec.get("ts"):
            de.upkeep_day = today
            return False
        return not (rec.get("day") == today and (rec.get("next_at") or 0) > now)
    except Exception as e:
        print(f"cards: upkeep check failed ({type(e).__name__}: {e})")
        return False


def _record(st):
    """Today's record in state.json "card_upkeep": the one there when it is today's, else a fresh one."""
    rec = st.get("card_upkeep") or {}
    if rec.get("day") == _today() and rec.get("v") == UPKEEP_V:
        rec.setdefault("steps", [])
        return rec
    return {"v": UPKEEP_V, "day": _today(), "steps": [], **{k: 0 for k in COUNTS}, "sentence_calls": 0, "error": "", "stopped": None,
            "started": _now(), "ts": None}


def _save(de, rec):
    with de.lock:
        st = de.state()
        st["card_upkeep"] = rec
        de.save(st)


class _Run:
    """One run: the day's record, when the run started, what it changed (for its log line)."""

    def __init__(self, de, rec):
        self.de, self.rec, self.t0 = de, rec, _now()
        self.changed = {k: 0 for k in COUNTS}

    def add(self, what, n=1):
        self.rec[what] = int(self.rec.get(what) or 0) + n
        self.changed[what] += n

    def check(self, model=False):
        """Before a step or a call to Claude: stop when the learner is back, or (a call) when the run's time is up."""
        if not quiet(self.de):
            raise Stop("sitting")
        if model and _now() - self.t0 >= UPKEEP_SECS:
            raise Stop("time")


def run(de):
    """Today's tidy-up, from the step it stopped at: -> today's record. Each step reads cards.json fresh under the lock,
    picks again only cards still as it expects, applies, logs each change with the card as it was, and saves; Claude is
    asked outside the lock. A failure of Claude is today's error (the Cards page and Tandem's teacher see it), and the
    rest goes on; anything else fails the job, which the Mind tries again later."""
    with de.lock:
        rec = _record(de.state())
    if rec.get("ts"):
        de.upkeep_day = rec["day"]
        return rec
    r = _Run(de, rec)
    try:
        for name in STEPS:
            if name in rec["steps"]:
                continue
            r.check()
            try:
                STEP_RUN[name](r)
            except ModelError as e:
                rec["error"] = str(e)[:300]
            rec["steps"].append(name)
            _save(de, rec)
        rec.update(ts=_now(), stopped=None, next_at=None)
        de.upkeep_day = rec["day"]
    except Stop as s:
        rec["stopped"] = s.why
        rec["next_at"] = _now() + UPKEEP_REST if s.why == "time" else None
    _save(de, rec)
    if any(r.changed.values()):
        de.log("upkeep", summary(r.changed), **{k: v for k, v in r.changed.items() if v})
        de.hub.publish("de.cards", {"profile": de.profile.get("id")})
    return rec


def summary(counts):
    """A day's or a run's changes in a few words: "3 known for good, 1 practised inside a phrase card, 2 merged"."""
    parts = [(counts.get("retired"), "known for good"), (counts.get("folded"), "practised inside a phrase card"),
             (counts.get("merged"), "merged"), (counts.get("unfolded"), "back from a phrase card that left Review"),
             (counts.get("sentences"), "sentences written by Claude for words asked in sentences")]
    return ", ".join(f"{n} {what}" for n, what in parts if n) or "nothing to change"


# -- the steps -----------------------------------------------------------------------------------------------------

def unfold_orphans(de, cards):
    """Words practised inside a card that has left Review (gone, suspended, parked, merged or dropped) come back, their
    memory as it was (DeutschAPI._return, "host", "gone"). Changes `cards`; -> the names of the words back."""
    back = []
    for c in list(cards.values()):
        if not (kept_out(c) and c.get("folded_into") and not c.get("retired")):
            continue
        host = cards.get(c["folded_into"])
        if host and not host.get("suspended") and host.get("state") in ("learning", "review"):
            continue
        if de._return(cards, c, "host", "gone"):
            back.append(_card_name(c))
    return back


def _step_unfold(r):
    de = r.de
    with de.lock:
        cards = de.cards()
        back = unfold_orphans(de, cards)
        if back:
            de.save_cards(cards)
            de._cards_log("came back", back, why="host", via="gone")
        r.add("unfolded", len(back))
        _save(de, r.rec)  # (with the cards, as every step: a run killed between the two doesn't count them twice)


def _step_retire(r):
    de = r.de
    with de.lock:
        cards = de.cards()
        out = de.retire_at_rest(cards)
        for c in out:
            de._retire(c, "never forgotten; next review nine months or more away (found by the daily tidy-up)")
        if out:
            de.save_cards(cards)
        r.add("retired", len(out))
        _save(de, r.rec)


def _live(de, c):
    """A mistake or phrase card the tidy-up may merge: kept by the card editor, asked in Review now (learning or review,
    not parked, pending or set aside), and not one the learner kept (an Undo of a merge sets `kept`)."""
    return (c.get("kind") in EDITED and c.get("curated") and de.reviewable(c) and c.get("state") in ("learning", "review")
            and not c.get("kept") and c.get("prompt") and c.get("answers"))


def gains(before, into):
    """The answers a card merged away (`before`, as it was) gives the one it goes into: each it accepted that `into`
    doesn't, when the two are the same task on the same prompt (a gap's answers belong to its own gap). -> [answers]."""
    if before.get("task") != into.get("task"):
        return []
    if into.get("task") == "gap" and _gapped(before) != _gapped(into):
        return []
    have = {norm_key(str(a)) for a in into.get("answers") or []}
    out = []
    for a in before.get("answers") or []:
        if isinstance(a, str) and a.strip() and norm_key(a) not in have:
            have.add(norm_key(a))
            out.append(a)
    return out


def _merge(de, cards, drop, into, reason):
    """One card merged into another of the same exercise: suspended with `merged_into` (Review's 409, the card list's
    "merged into another card" with its Undo), logged with the card as it was. The one that stays is asked on the
    earlier of the two dates, so the weaker memory is the one honoured, and takes every answer the other accepted
    (gains: an answer the learner's card took yesterday isn't marked wrong today). Its due and last answer before the
    merge, and the answers it gained, are in the log line (`into_was`); the dropped card carries the line's change id
    (`merge_change`), so a line whose change never reached cards.json (a run stopped between the two) is never offered
    for undo. DeutschAPI.editor_undo rebuilds the one that stays from the merges still standing, in any order. A word
    practised inside the dropped card moves to the one that stays, or is given back (_refold). -> how many were given
    back (the day's `unfolded`)."""
    before = dict(drop)
    was = {"due": into.get("due"), "last": into.get("last")}
    gained = gains(before, into)
    drop.update(suspended=True, merged_into=into["id"], merged=_now())
    if (drop.get("due") or 0) < (into.get("due") or 0):
        into["due"] = drop["due"]
    if gained:
        into["answers"] = list(into.get("answers") or []) + gained
        was["gained"] = gained
    folds = _refold(de, cards, drop, into)
    drop["merge_change"] = de._editor_log(drop, "merge", reason, before, into=into["id"], into_was=was, folds=folds)
    return sum(1 for f in folds if not f["moved"])


def _refold(de, cards, drop, into):
    """The words practised inside card `drop` as it is merged into `into` (the same exercise): each is practised inside
    `into` when that card passes fold_host's tests for it, else given back on its own date and memory, as an Undo of the
    fold gives it (not due today unless that date has come, no "back in Review"). Changes the words; -> [{id, moved, before:
    the word's fold fields as they were}], for the merge's line, so its Undo puts each fold back."""
    out, host = [], None
    for w in cards.values():
        if not (w.get("kind") == "word" and w.get("suspended") and w.get("folded_into") == drop["id"] and not w.get("retired")):
            continue
        before = {k: w.get(k) for k in ("suspended", "folded_into", "folded", "out_change", "due")}
        if host is None:
            sentences.ensure_separables(de)
            host = fold_hosts({into["id"]: into})
        moved = bool(host) and fold_host({**w, "suspended": False}, host) is not None
        if moved:
            w["folded_into"] = into["id"]
        else:
            for k in ("suspended", "folded_into", "folded"):
                w.pop(k, None)
        out.append({"id": w["id"], "moved": moved, "before": before})
    return out


def _plain_sentence(text):
    """A German sentence for comparing: lower case, words only (accented letters too: "Café")."""
    return " ".join(re.findall(r"[a-zäöüßéèàâêîôûçëï0-9]+", str(text or "").lower()))


def _gapped(c):
    """A gap card's prompt for comparing: its words and where the gap is (a space or a full stop more is the same
    prompt: "… Film ___." and "… Film ___ .")."""
    return _plain_sentence(re.sub(r"_{3,}", " gapgapgap ", str(c.get("prompt") or ""), count=1))


def sentences_of(c):
    """The German sentences that answer card c, for comparing: a gap card's prompt filled with each answer, else its
    answers (a translation's or a fix's whole sentence)."""
    ans = [a for a in c.get("answers") or [] if isinstance(a, str) and a.strip()]
    if c.get("task") == "gap":
        ans = [re.sub(r"_{3,}", lambda m, a=a: a, str(c.get("prompt") or ""), count=1) for a in ans]
    return {_plain_sentence(a) for a in ans} - {""}


def same_exercise(a, b):
    """Whether two cards are one exercise, decided by their German alone: two mistake cards or two phrase cards (a
    phrase the learner saved is never merged into a mistake, which retires by its own rule), one German sentence
    answering both (the same answer, or a gap filled into the other's answer), and two gap cards only with the same
    prompt (the gap in the same place: "Ich helfe ___ Mann." and "Ich ___ dem Mann." ask different words). Cards of
    two tasks are never one exercise, whatever sentence they share: "Ich ___ der Frau." asks the verb and "Ich danke
    die Frau." the dative; putting a wrong sentence right asks less than translating the whole of it, and the
    card that stays would be whichever has more answers. Two different sentences on one rule are both worth asking, so
    they stay two cards."""
    if a.get("kind") != b.get("kind") or a.get("id") == b.get("id"):
        return False
    if (a.get("task") or "") != (b.get("task") or ""):
        return False
    if a.get("task") == "gap" and b.get("task") == "gap" and _gapped(a) != _gapped(b):
        return False
    return bool(sentences_of(a) & sentences_of(b))


def settled(c):
    """A card whose memory a merge may stand on: in review, not in a learning step (met a moment ago, or missed and
    being relearnt), and not forgotten lately (a lapse, and not held MATURE_DAYS since). A merge keeps one memory, so
    a pair with one card the learner is still fighting with waits."""
    return c.get("state") == "review" and not ((c.get("lapses") or 0) and (c.get("s") or 0) < MATURE_DAYS)


def _rank(c, holds):
    """The order in which cards of one exercise are kept: one that other cards were merged into already (holds), then
    more answers, then the older, then the id. The memory kept is the one more answers earned."""
    return (0 if c["id"] in holds else 1, -(c.get("reps") or 0), c.get("added") or 0, str(c.get("id")))


def survivor(a, b, holds=()):
    """Of two cards of one exercise, the one that stays (_rank)."""
    return min((a, b), key=lambda c: _rank(c, set(holds)))


def plan_merges(de, cards, room=None):
    """The merges the code makes now: [(drop, into)]. Among live, settled mistake and phrase cards (_live, settled), every
    pair that is one exercise (same_exercise); each card, in _rank order, keeps the ones after it that are one exercise
    with it. A card that other cards were merged into, in this run or before, is never merged away, and a card merged
    away is never merged into: no chains, so every Undo has one card to rebuild. At most `room`."""
    live = [c for c in cards.values() if _live(de, c) and settled(c)]
    holds = {c.get("merged_into") for c in cards.values() if c.get("suspended") and c.get("merged_into")}
    by = {}
    for c in live:
        for s in sentences_of(c):
            by.setdefault((c.get("kind"), s), []).append(c)
    partners = {}
    for same in by.values():
        for a in same:
            for b in same:
                if a is not b and same_exercise(a, b):
                    partners.setdefault(a["id"], {})[b["id"]] = b
    out, gone, stays = [], set(), set()
    for c in sorted((c for c in live if c["id"] in partners), key=lambda c: _rank(c, holds)):
        if c["id"] in gone:
            continue
        for p in sorted(partners[c["id"]].values(), key=lambda c: _rank(c, holds)):
            if room is not None and len(out) >= room:
                return out
            if p["id"] in gone or p["id"] in stays or p["id"] in holds or _rank(p, holds) < _rank(c, holds):
                continue
            out.append((p, c))
            gone.add(p["id"])
            stays.add(c["id"])
    return out


def _room(r, what, cap):
    return max(0, cap - int(r.rec.get(what) or 0))


def _step_merge(r):
    de = r.de
    with de.lock:
        cards = de.cards()
        todo = plan_merges(de, cards, _room(r, "merged", UPKEEP_MERGES))
        given = 0
        for drop, into in todo:
            given += _merge(de, cards, drop, into, f"the same exercise as “{_card_name(into)}”: one German sentence answers both")
        if todo:
            back = unfold_orphans(de, cards)
            de.save_cards(cards)
            if back:
                de._cards_log("came back", back, why="host", via="gone")
            given += len(back)
        r.add("merged", len(todo))
        r.add("unfolded", given)
        _save(de, r.rec)


def fold_hosts(cards):
    """The cards a word may be practised inside (see fold_host), each with its answers' tokens for a quick look first:
    [(card, [the set of tokens of each answer])]. Not a card with a partner in Review that is the same exercise
    (same_exercise, neither kept by the learner): a later merge could take that card away from under the word."""
    out = []
    by = {}
    for c in cards.values():
        if c.get("kind") == "phrase" and not c.get("suspended") and not c.get("kept") and c.get("answers"):
            for s in sentences_of(c):
                by.setdefault(s, []).append(c)
    for h in cards.values():
        if not (h.get("kind") == "phrase" and h.get("curated") and h.get("task") == "translate" and h.get("state") == "review"
                and not h.get("suspended") and h.get("prompt") and h.get("answers")):
            continue
        if not h.get("kept") and any(p is not h and same_exercise(h, p) for s in sentences_of(h) for p in by.get(s, ())):
            continue
        answers = [a for a in h["answers"] if isinstance(a, str) and a.strip()]
        # (FOLD_HOST_WORDS: a phrase of three words or fewer is mostly a set phrase, whose words aren't used in their own sense)
        if answers and not any(sentences.has_frame(a) or len(sentences.WORD.findall(a)) < FOLD_HOST_WORDS for a in answers):
            out.append((h, [{t.lower() for t in sentences.WORD.findall(a)} for a in answers]))
    return out


def fold_host(w, hosts, now=None):
    """The phrase card word card `w` can be practised inside, from fold_hosts, or None. Strict, because a wrong fold
    takes a word out of Review that nothing practises (sentences.py says how forms are matched):
    - the word: a verb, adjective or adverb (never a noun: its card asks the article), in review, not set aside or out
      of Review, its own next review within FOLD_DUE_DAYS (a fold of a word due in months saves nothing), not a word Test
      out put in Review that nobody has answered since (_seed_only: its stability is the seeding's, not earned), held
      three weeks or more (MATURE_DAYS), never forgotten, not kept in Review by the learner, not just
      back in Review (`returned`: its own next answer comes first), and never folded before and then brought back by
      its host's answers (`unfolded`: the host was missed, or answered right without it; a fold the learner's own
      answers undid isn't made again, into that host or any other);
    - the host: a phrase card (a mistake card retires after three right answers, which would undo the fold within
      weeks), kept by the card editor as "say it in German" (an English prompt to check the sense against; a gap or a
      fix has none), in review and not set aside, and asked at least as often as the word (stability no higher);
    - every accepted answer of the host holds a one-token form of the word, none is a frame with a slot left open, and
      the host's English holds one of the word's meanings.
    Of the hosts that pass, the one asked most often (lowest stability)."""
    if not (w.get("kind") == "word" and w.get("pos") in FOLD_POS and w.get("state") == "review" and not w.get("suspended")
            and (w.get("s") or 0) >= MATURE_DAYS and not (w.get("lapses") or 0) and not w.get("kept") and not w.get("returned")
            and not w.get("unfolded") and w.get("leech_back") is None and not _seed_only(w)
            and (w.get("due") or 0) - (now or _now()) <= FOLD_DUE_DAYS * 86400):
        return None
    forms = sentences.word_forms(w)
    low = {f.lower() for f in forms}
    if not forms:
        return None
    best = None
    for h, toks in hosts:
        if (h.get("s") or 0) > (w.get("s") or 0) or h.get("id") == w.get("id"):
            continue
        if not all(low & t for t in toks):  # (a quick look: some answer has no token that could be a form)
            continue
        if not all(sentences.find(a, w, forms) for a in h["answers"] if isinstance(a, str) and a.strip()):
            continue
        if not sentences.gloss_in(h["prompt"], w):
            continue
        if best is None or (h.get("s") or 0) < (best.get("s") or 0):
            best = h
    return best


def _step_fold(r):
    de = r.de
    room = _room(r, "folded", UPKEEP_FOLDS)
    n, now = 0, _now()
    with de.lock:
        cards = de.cards()
        sentences.ensure_separables(de)
        hosts = fold_hosts(cards)
        words = sorted((c for c in cards.values() if c.get("kind") == "word" and c.get("pos") in FOLD_POS),
                       key=lambda c: c.get("due") or 0)  # (the soonest due first: their reviews are the ones saved first)
        for w in words if hosts else []:
            if n >= room:
                break
            h = fold_host(w, hosts, now)
            if not h:
                continue
            before = dict(w)
            w.update(suspended=True, folded_into=h["id"], folded=_now())  # (its memory kept, frozen while it is out)
            # (out_change: the line that took it out, as DeutschAPI._retire)
            w["out_change"] = de._editor_log(w, "fold", f"“{_card_name(h)}” practises it: answering that card is answering this word", before, into=h["id"])
            n += 1
        if n:
            de.save_cards(cards)
        r.add("folded", n)
        _save(de, r.rec)


def _step_sentences(r):
    """Sentences by Claude for the words asked inside sentences that have fewer than sentences.GEN_FEW of their own
    (sentences.wanting): GEN_WORDS words a call, GEN_CALLS calls a day, with the card editor's model (sentences.GEN_MODEL,
    not the Background model: the German is put in front of a learner who can't judge it yet). Only the ones valid
    for their word are kept. Nothing when the learner turned the setting off."""
    de = r.de
    while int(r.rec.get("sentence_calls") or 0) < sentences.GEN_CALLS:
        with de.lock:
            st, cards = de.state(), de.cards()
            ctx = de.sentence_ctx(st, cards)
            # (not a word an earlier call today sent: Claude's sentences for it were all refused, and the same words
            # again would only be refused again)
            words = sentences.wanting(de, cards, ctx, skip=set(r.rec.get("sentence_sent") or []))
        if not words:
            return
        r.check(model=True)
        r.rec["sentence_calls"] = int(r.rec.get("sentence_calls") or 0) + 1
        r.rec["sentence_sent"] = list(r.rec.get("sentence_sent") or []) + [c["id"] for c in words]
        _save(de, r.rec)  # (counted before the call: a run killed during it still has the call in today's limit)
        try:
            out = claude_json.ask(sentences.gen_prompt(words, ctx["gate"]), sentences.GEN_SCHEMA, sentences.GEN_SYSTEM,
                                  model=sentences.GEN_MODEL, effort="low", timeout=UPKEEP_CALL_SECS)
        except RuntimeError as e:
            raise ModelError(str(e))
        try:
            with de.lock:
                n = sentences.keep_generated(de, words, out, ctx["gate"], _now())
                r.add("sentences", n)
                _save(de, r.rec)
        except Exception as e:  # (an answer the code didn't expect: today's error, so the day's limit holds, not the Mind's retries)
            raise ModelError(f"Claude's sentences couldn't be used ({type(e).__name__}: {e})")


STEP_RUN = {"unfold": _step_unfold, "retire": _step_retire, "merge": _step_merge, "fold": _step_fold, "sentences": _step_sentences}
