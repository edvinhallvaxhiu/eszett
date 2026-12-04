"""Study time from the page's activity clock (common.js clock), counted once however many windows report it.

A page reports the stretches of wall time the learner was engaged ({spans: [[start, end, kind], …], now}, epoch seconds
by the page's clock). The server keeps, per day, the union of everything reported (progress/clock.json); a stretch is
credited only for the part no earlier report covered. So two windows of one learner, a retried report or a report that
overlaps the last one never count the same second twice, and a report that failed (the server restarting) can simply be
sent again. Whatever reached the union first keeps its kind, except "browse": a learning kind reported for seconds a
dashboard already claimed (a window left on Today while another reviews) takes them over, and the browse minutes go
back (credit() returns them as negative seconds).

What's credited goes where it always went, minutes per day per kind in state.json's "time" (hours(), plan(), the streak
and the skill bands read that), except "browse": the dashboards and lists (Today, Progress, Settings, Memories, your
cards), kept beside it in state.json's "browse" ({day: minutes}), not counted as learning (and not shown: kept so the
learning minutes can be told apart from it).

Pure functions on plain data; DeutschAPI holds the lock and does the reading and writing.
"""

import datetime as dt

LEARN_KINDS = ("study", "speak", "input", "write", "review")
BROWSE = "browse"
KINDS = LEARN_KINDS + (BROWSE,)
KEEP_DAYS = 14  # how long the union is kept (the Today page reads today's; older days only guard late retries)
MAX_AGE = 2 * 86400  # a report older than this (a laptop asleep with an unsent stretch) isn't credited
MAX_SPAN = 3600  # no single stretch is longer (the page cuts them every flush anyway)
JOIN = 1.0  # stretches of one kind this close are one (the page's 1 s beat)


def _day_of(t):
    return dt.date.fromtimestamp(t).isoformat()


def _next_midnight(t):
    d = dt.date.fromtimestamp(t) + dt.timedelta(days=1)
    return dt.datetime.combine(d, dt.time()).timestamp()


def day_bounds(day):
    """A day's (start, end) in epoch seconds, local midnight to the next (23 or 25 hours on a clock change)."""
    d = dt.date.fromisoformat(day)
    return (dt.datetime.combine(d, dt.time()).timestamp(), dt.datetime.combine(d + dt.timedelta(days=1), dt.time()).timestamp())


def clean(spans, now, client_now=None):
    """The reported stretches as [start, end, kind], shifted onto the server's clock (by how far the page's `now` was
    off), clipped to now, split at local midnight. Bad entries are dropped, not errors: a page is never refused."""
    try:
        offset = now - float(client_now) if client_now is not None else 0.0
    except (TypeError, ValueError):
        offset = 0.0
    if abs(offset) < 2:  # (the same machine: network latency, not skew)
        offset = 0.0
    out = []
    for sp in (spans if isinstance(spans, list) else [])[:2000]:
        try:
            s, e = float(sp[0]) + offset, float(sp[1]) + offset
            kind = sp[2] if len(sp) > 2 and sp[2] in KINDS else "study"
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        e = min(e, now)
        s = max(s, e - MAX_SPAN, now - MAX_AGE)
        while e - s > 0.01:
            cut = min(e, _next_midnight(s))
            out.append([s, cut, kind])
            s = cut
    return out


def _uncovered(day, s, e):
    """The parts of [s, e) no stretch in `day` (sorted, disjoint) covers."""
    free, at = [], s
    for a, b, _k in day:
        if b <= at:
            continue
        if a >= e:
            break
        if a > at:
            free.append((at, min(a, e)))
        at = max(at, b)
        if at >= e:
            break
    if at < e:
        free.append((at, e))
    return [(a, b) for a, b in free if b - a >= 0.05]  # (slivers: the stored stretches' rounding, not new time)


def _merge(day):
    day.sort(key=lambda x: x[0])
    out = []
    for s, e, k in day:
        if out and out[-1][2] == k and s - out[-1][1] <= JOIN:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e, k])
    return out


def _take_browse(day, s, e):
    """Frees [s, e) of `day`'s browse stretches (changed in place) for a learning kind; returns the seconds freed."""
    out, freed = [], 0.0
    for a, b, k in day:
        if k != BROWSE or b <= s or a >= e:
            out.append([a, b, k])
            continue
        freed += min(b, e) - max(a, s)
        if a < s:
            out.append([a, s, k])
        if b > e:
            out.append([e, b, k])
    day[:] = out
    return freed


def credit(union, spans):
    """Adds `spans` (clean()'s) to `union` ({day: [[s, e, kind], …]}, changed in place) and returns what was new:
    {day: {kind: seconds}} (browse negative when a learning kind took its seconds over)."""
    got = {}
    touched = set()
    for s, e, k in sorted(spans, key=lambda x: x[0]):
        day = _day_of(s)
        cur = union.setdefault(day, [])
        freed = _take_browse(cur, s, e) if k != BROWSE else 0.0
        if freed:
            got.setdefault(day, {})
            got[day][BROWSE] = got[day].get(BROWSE, 0.0) - freed
            touched.add(day)
        free = _uncovered(cur, s, e)
        if not free:
            continue
        for a, b in free:
            cur.append([round(a, 2), round(b, 2), k])
            got.setdefault(day, {})
            got[day][k] = got[day].get(k, 0.0) + (b - a)
        cur.sort(key=lambda x: x[0])
        touched.add(day)
    for day in touched:
        union[day] = _merge(union[day])
    for day in got:
        got[day] = {k: v for k, v in got[day].items() if abs(v) >= 0.01}
    return {d: v for d, v in got.items() if v}


def prune(union, today=None):
    today = dt.date.fromisoformat(today) if today else dt.date.today()
    for day in list(union):
        try:
            old = (today - dt.date.fromisoformat(day)).days >= KEEP_DAYS
        except ValueError:
            old = True
        if old:
            del union[day]
    return union
