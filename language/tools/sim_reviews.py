"""How many reviews a day the app's own scheduler asks over 18 months of words, and what the known-for-good rule and
words asked in sentences change (DESIGN §5, "Known for good" and "Words asked in sentences"). Not a check: a
simulation, with a stated model of the learner, run by hand when the rules or the scheduler change.

The scheduler, the forecast and the retiring rule are the app's (language/app/srs.py: review, forecast, retires); the
new-card governor is new_budget's rule: room = the daily limit less the busiest of the next three days' forecast, and 5
earned words once today's reviews are done. Words only (phrases and mistakes add their own load).

The learner (stated, not measured):
- quick: a first meeting is Again 15%, Easy 40%; a review is wrong with FSRS's own forgetting probability at the real
  time since the last answer, else Hard 8%, Easy 40%, Good the rest;
- slower: first meeting Again 25%, Easy 10%; reviews Hard 12%, Easy 10%.
A learning card is asked again in the same sitting until it is right (90% a try). One sitting a day.

Sentences (--sentences): a word held 21 days or more whose level is behind the learner's (a level lasts LEVEL_DAYS) is
asked inside a sentence in 3 answers of 4 (three sentences, then the word alone), never on an answer that would make it
known for good (GET review serves those alone). Inside a sentence: wrong as often as alone (the same forgetting
probability), Hard as often (a wrong form is Good with a note, not Hard), and Easy at --sentence-easy (default 25%:
reading the sentence first makes fast answers rarer, though the Easy bar allows for it).

Run: python3 language/tools/sim_reviews.py [--learner quick|slower] [--new 15] [--limit 50|0] [--seeds 1] [--days 540]
Each run is a few seconds; the default is four of them, one after another.
"""

import argparse
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import srs  # noqa: E402

DAY = srs.DAY
BASE = 1767265200  # (a sitting at midday every day from 2026-01-01; the date itself doesn't matter)
LEVEL_DAYS = 90  # (a level's words are "behind" once the learner is in the next: about three months a level at this pace)
MATURE_DAYS = 21  # deutsch.MATURE_DAYS: the app's "known"
EARNED = 5  # deutsch.NEW_EARNED
LEARNERS = {"quick": dict(first_again=0.15, first_easy=0.40, hard=0.08, easy=0.40),
            "slower": dict(first_again=0.25, first_easy=0.10, hard=0.12, easy=0.10)}


def run(learner, new_per_day, limit, retire=True, sentences=False, sentence_easy=0.25, days=540, seed=1):
    """-> (per day: (reviews, new words started), words started, words retired, answers inside a sentence)."""
    L = LEARNERS[learner]
    rnd = random.Random(seed)
    cards, load = {}, {}

    def sched(c, g, now):
        old = c.get("due") if c.get("state") == "review" else None
        if old:
            load[srs._day(old)] -= 1
        srs.review(c, g, now, due_by_day=load)
        if c["state"] == "review":
            load[srs._day(c["due"])] = load.get(srs._day(c["due"]), 0) + 1

    def steps(c, now):
        while c["state"] == "learning":
            now += 60
            sched(c, 3 if rnd.random() < 0.9 else 1, now)

    out, retired, in_sentence = [], 0, 0
    for t in range(days):
        now = BASE + t * DAY
        due = [c for c in cards.values() if c["state"] == "review" and not c.get("suspended") and c["due"] <= now]
        due.sort(key=lambda c: srs.recall(c, now))
        asked = due if not limit else due[:limit]
        for c in asked:
            unseen = (now - c["last"]) / DAY
            # Would an answer now make it known for good? Then it is asked alone (the app's retire_on).
            ripe = retire and any(srs.retires(srs.review(dict(c), g, now=now), g, unseen) for g in (3, 4))
            behind = c["born"] // LEVEL_DAYS < t // LEVEL_DAYS
            sentence = (sentences and not ripe and behind and (c.get("s") or 0) >= MATURE_DAYS and c["reps"] % 4 != 3)
            easy = sentence_easy if sentence else L["easy"]
            in_sentence += sentence
            u = rnd.random()
            g = 1 if rnd.random() > srs.retrievability(unseen, c["s"]) else 2 if u < L["hard"] else 4 if u < L["hard"] + easy else 3
            sched(c, g, now)
            steps(c, now)
            if retire and not sentence and c["state"] == "review" and srs.retires(c, g, unseen):
                c["suspended"] = True
                load[srs._day(c["due"])] -= 1
                retired += 1
        waiting = len(due) - len(asked)
        budget = new_per_day
        if limit:
            f = srs.forecast(cards, 4, limit, max(0, limit - len(asked)), now)
            plain = min(new_per_day, max(0, limit - max(f[1:4])))
            budget = plain if waiting else max(plain, min(new_per_day, EARNED))
        for _ in range(budget):
            c = {"kind": "word", "state": "new", "born": t}
            cards[len(cards)] = c
            u = rnd.random()
            sched(c, 1 if u < L["first_again"] else 4 if u < L["first_again"] + L["first_easy"] else 3, now)
            steps(c, now)
        out.append((len(asked), budget))
    return out, len(cards), retired, in_sentence


def month(out, m, i):
    seg = out[(m - 1) * 30:m * 30]
    return sum(x[i] for x in seg) / max(1, len(seg))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--learner", choices=sorted(LEARNERS), default="quick")
    ap.add_argument("--new", type=int, default=15, help="new words a day at most (daily_new)")
    ap.add_argument("--limit", type=int, default=None, help="reviews a day (daily_reviews; 0: none). Default: both 0 and 50")
    ap.add_argument("--seeds", type=int, default=1)
    ap.add_argument("--days", type=int, default=540)
    ap.add_argument("--sentence-easy", type=float, default=0.25)
    a = ap.parse_args(argv)
    months = [m for m in (1, 3, 6, 9, 12, 15, 18, 24, 30, 36) if m * 30 <= a.days]
    cases = (("before (no known for good)", dict(retire=False)), ("known for good", dict(retire=True)),
             (f"known for good + sentences (Easy {a.sentence_easy:.0%} inside one)", dict(retire=True, sentences=True, sentence_easy=a.sentence_easy)))
    for limit in ((0, 50) if a.limit is None else (a.limit,)):
        print(f"\n{a.learner} learner, {a.new} new words a day at most, daily limit {limit or 'none'}, {a.seeds} seed(s), {a.days} days")
        print("  " + " " * 52 + "".join(f"{'m' + str(m):>6}" for m in months))
        for label, kw in cases:
            runs = [run(a.learner, a.new, limit, days=a.days, seed=s, **kw) for s in range(1, a.seeds + 1)]
            n = len(runs)
            print(f"  {label[:50]:<50} reviews/day" + "".join(f"{sum(month(r[0], m, 0) for r in runs) / n:6.0f}" for m in months))
            print(f"  {'':<50}   new/day " + "".join(f"{sum(month(r[0], m, 1) for r in runs) / n:6.1f}" for m in months)
                  + f"   (started {sum(r[1] for r in runs) // n}, known for good {sum(r[2] for r in runs) // n}"
                  + (f", answers in a sentence {sum(r[3] for r in runs) // n}" if kw.get("sentences") else "") + ")")


if __name__ == "__main__":
    main()
