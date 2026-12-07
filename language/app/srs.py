"""Spaced repetition with FSRS-5 (the scheduler Anki uses since 23.10), default parameters.

A card's memory is two numbers: stability S (days until recall drops to 90%) and difficulty D (1-10). Each review
grades it 1 Again, 2 Hard, 3 Good, 4 Easy; the next review is due when predicted recall falls to RETENTION.
A new card, or one just forgotten, is asked again in the same session (STEPS) before it gets a day interval.
An interval can move a little to the lightest day around it (spread), so cards learned together don't all return together.
forecast() says how many cards each of the next days will ask, under the daily cap (and how many wait beyond it):
deutsch.py takes today's new cards from it.
retires() says when a word never forgotten has a next gap so long that it leaves Review as known for good.
"""

import datetime as dt
import math
import time

W = (0.40255, 1.18385, 3.173, 15.69105, 7.1949, 0.5345, 1.4604, 0.0046, 1.54575, 0.1192,
     1.01925, 1.9395, 0.11, 0.29605, 2.2698, 0.2315, 2.9898, 0.51655, 0.6621)
DECAY = -0.5
FACTOR = 19 / 81  # so that R(S, S) = 0.9
RETENTION = 0.9
MAX_DAYS = 365 * 3
DAY = 86400
STEPS = {1: 60, 2: 6 * 60}  # learning: Again in 1 minute, Hard in 6 (seconds); Good/Easy graduate


def retrievability(elapsed_days, s):
    return (1 + FACTOR * elapsed_days / s) ** DECAY


def interval(s):
    days = s / FACTOR * (RETENTION ** (1 / DECAY) - 1)
    return min(MAX_DAYS, max(1, round(days)))


def recall(card, now=None):
    """How likely this card is remembered right now (0-1): the lowest are the closest to being forgotten."""
    s = card.get("s")
    if not s or not card.get("last"):
        return 0.0
    return retrievability(max(0.0, ((now or time.time()) - card["last"]) / DAY), s)


def _day(ts):
    return dt.date.fromtimestamp(ts).toordinal()


def load(cards):
    """How many cards come due on each day: {day: n}."""
    out = {}
    for c in cards.values():
        if c.get("state") == "review" and c.get("due") and not c.get("suspended"):
            out[_day(c["due"])] = out.get(_day(c["due"]), 0) + 1
    return out


def forecast(cards, days=14, cap=0, left_today=None, now=None, waiting=False):
    """How many cards Review asks on each of the next `days` days, today first (with everything overdue): a list.
    cap: the most review cards it asks in a day (0: no limit), so what a day can't take waits for the next one, as it
    will; left_today: what's left of today's cap (the cap itself when None). Cards in their learning steps count on the
    day they're due but not against the cap: Review asks them before the others, whatever is left (deutsch.py due).
    waiting: also return, for each day, the review cards due by then that wait for a later day -> (asks, waiting)."""
    now = now or time.time()
    first = _day(now)
    due, learning = [0] * days, [0] * days
    for c in cards.values():
        if c.get("state") in ("review", "learning") and c.get("due") and not c.get("suspended"):
            i = max(0, _day(c["due"]) - first)
            if i < days:
                (due if c["state"] == "review" else learning)[i] += 1
    asks, wait, carry = [0] * days, [0] * days, 0
    for i in range(days):
        n = due[i] + carry
        take = n if not cap else min(n, cap if i or left_today is None else left_today)
        carry = wait[i] = n - take
        asks[i] = take + learning[i]
    return (asks, wait) if waiting else asks


def spread(days, now, due_by_day):
    """The lightest day within 10% of `days` (at least a day either way), the nearest of those if it's a tie."""
    if days < 3:
        return days
    reach = max(1, round(days * 0.1))
    return min(range(days - reach, min(MAX_DAYS, days + reach) + 1),
               key=lambda n: (due_by_day.get(_day(now + n * DAY), 0), abs(n - days)))


def _d0(g):
    return min(10.0, max(1.0, W[4] - math.exp(W[5] * (g - 1)) + 1))


def _next_d(d, g):
    d2 = d - W[6] * (g - 3) * (10 - d) / 9  # linear damping towards the bounds
    return min(10.0, max(1.0, W[7] * _d0(4) + (1 - W[7]) * d2))  # mean reversion


def _recall_s(d, s, r, g):
    hard = W[15] if g == 2 else 1
    easy = W[16] if g == 4 else 1
    return s * (math.exp(W[8]) * (11 - d) * s ** -W[9] * (math.exp(W[10] * (1 - r)) - 1) * hard * easy + 1)


def _forget_s(d, s, r):
    return min(s, W[11] * d ** -W[12] * ((s + 1) ** W[13] - 1) * math.exp(W[14] * (1 - r)))


def review(card, grade, now=None, due_by_day=None):
    """Update `card` (a dict: s, d, state, due, last, reps, lapses) in place for `grade` (1-4); returns it.
    due_by_day: load() of the other cards, to spread its next review."""
    now = now or time.time()
    g = int(grade)
    state = card.get("state", "new")
    s, d = card.get("s"), card.get("d")
    if state == "new" or s is None:
        s, d = W[g - 1], _d0(g)
    else:
        elapsed = max(0.0, (now - (card.get("last") or now)) / DAY)
        if elapsed < 1:  # again on the same day (a learning step): short-term stability
            s = s * math.exp(W[17] * (g - 3 + W[18]))
        else:
            r = retrievability(elapsed, s)
            s = _recall_s(d, s, r, g) if g > 1 else _forget_s(d, s, r)
        d = _next_d(d, g)
    s = max(0.1, s)
    card.update(s=round(s, 4), d=round(d, 4), last=now, reps=card.get("reps", 0) + 1)
    if g == 1 and state == "review":
        card["lapses"] = card.get("lapses", 0) + 1
    if g in STEPS and state != "review" or g == 1:
        card["state"] = "learning"
        card["due"] = now + STEPS[g]
    else:
        card["state"] = "review"
        days = interval(s)
        card["due"] = now + (spread(days, now, due_by_day) if due_by_day is not None else days) * DAY
    return card


# Known for good (DESIGN §5, "Retiring well-known words"): a word never forgotten whose next review is 100 days or more
# away leaves Review. Its memory is kept; deutsch.py brings it back when the learner shows they don't know it.
# RETIRE_DAYS is read from stability, not from the due date: interval(s) is round(s) at RETENTION 0.9, so it is the gap
# FSRS sets before spread() moves it by up to 10%, the same however the days around it are loaded. 100: the all-Good
# path at its nominal gaps (3, 11, 35, 101 days) reaches 100.7 at its fourth answer; with the spread and answers ahead
# the real paths land on either side of it (about half of all-Good words leave at the fourth answer, the rest at the
# fifth), so the rule is the threshold, not an answer count, and pages say "100 days or more". It was 265 (nine
# months) at first: that saved 0 to 3 reviews a day in 18 months, 100 saves about 11 (tools/sim_reviews.py), and what
# brings a word back when it is missed anywhere is the same.
RETIRE_DAYS = 100
# The retiring answer must be a real recall after three weeks or more (the measure "held" uses): the all-Good path's
# fourth answer comes after about 35 days, 25 at the least when answered ahead. It stops a second Easy answer 16 days
# after the first (stability 150) from sending a word out after two answers, and guards hand-edited cards.
RETIRE_UNSEEN = 21
# …and at least the word's third answer. A word met once and then left overdue gets a large stability from one right
# answer (FSRS reads a recall after a long gap as strong): a learner three weeks behind would see most of their
# backlog leave on its second answer, known "for good" after two. The all-Good path leaves at its fourth or fifth.
RETIRE_ANSWERS = 3


def retires(card, grade, unseen_days, back=False):
    """Whether this answer makes the word known for good: `card` as srs.review left it after `grade`, `unseen_days`
    the days since the answer before it. A word (phrases have no signal outside Review that could bring one back;
    mistakes keep their own rule); never forgotten (no lapse, never brought back from set aside); answered Good or Easy
    (Hard is slow or misspelt, not well known); its next gap RETIRE_DAYS or more; RETIRE_UNSEEN days or more since it was
    last seen and at least its RETIRE_ANSWERS-th answer (`reps`, this one counted), unless it came back from known for
    good (back: its first answer since decides, so a right one retires it again however soon); and not kept in Review
    by the learner."""
    return bool(card.get("kind") == "word" and not (card.get("lapses") or 0) and card.get("leech_back") is None
                and int(grade) >= 3 and card.get("state") == "review" and (card.get("s") or 0) >= RETIRE_DAYS
                and (back or (unseen_days >= RETIRE_UNSEEN and (card.get("reps") or 0) >= RETIRE_ANSWERS))
                and not card.get("kept"))


def grade_from(ok, ms, hinted=False):
    """The grade a typed answer earns: wrong is Again, right with a hint or slowly is Hard, quick is Easy."""
    if not ok:
        return 1
    if hinted or ms > 25000:
        return 2
    return 4 if ms < 4000 else 3
