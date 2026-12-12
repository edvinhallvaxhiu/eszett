# Roadmap: what comes next, and why

Where the course stands, and the planned changes ranked by what they would move. The design itself is in
[DESIGN.md](DESIGN.md).

## Where it stands

- **Content:** 64 units from A1 to C1 (12 / 12 / 14 / 14 / 12), about 8,850 words (the units' and the word bank's),
  131 grammar points, 54 explainer cards, and each level's exam (A1-C1). All the course checkers pass
  (`language/tools/check_*.py`).

## Ranked proposals

Each aims at a weak spot a course like this tends to have: speaking and input getting less time than they need, a unit
passed before its words settle, a review queue that grows faster than it is worked off, mistakes too scattered to show
a pattern, and help that is hard to find from where the learner is.

Size: S (a day or less), M (a few days), L (weeks).

| # | Proposal | Size | Status |
| --- | --- | --- | --- |
| 1 | **Review load governor.** New cards per day from the forecast (at most 15 by default), so new words wait when the coming days are full; the queue stays workable instead of piling up past the daily cap. Leeches set aside and pointed at their rule. Review ahead when nothing is due (10 nearly-due cards, outside the daily cap). | M | done (DESIGN §5) |
| 2 | **One mistake taxonomy.** Every mistake filed under one closed set of topics tied to the grammar points (instead of free names), so patterns, practice and the Learner Mind's gaps line up. | M | in progress (left: the Learner Mind's gaps, the Playground's item topics) |
| 3 | **Speaking rebalance.** A weekly speaking target; a speaking block ahead of the unit on Today when behind; a floor of learner turns in a mission; the unit's Speak step done only after N learner turns. | M | |
| 4 | **A real mastery gate.** The Check drawn from items not yet seen in the step, plus generated ones; a cooldown after a failed Check; spaced re-checks of mastered units. | M | |
| 5 | **Explainers in the flow.** "See it explained" in the unit's Grammar step and on a missed review card about a point with a card. | S | done |
| 6 | **An input habit.** One click for "today's story", prefetched and written from the words due. | M | |
| 7 | **A writing rewrite loop.** The attempts at one task kept in one record, with "fixed 4 of 6". | S/M | |
| 8 | **Honest metrics.** Pace over the days since starting (not always 28); projected dates for the next level and B2 as well as C1; "known" words only once their card holds 3 weeks. | S | done (DESIGN §8) |
| 9 | **A placement test**, so a learner who isn't a beginner starts at their level. | M | done (DESIGN §3, Find my level) |
| 10 | **Course content out of the code**, into checked JSON: the role-plays (`language/static/js/speak.js`), the Schreiben tasks (`language/static/js/write.js`), the Sprechen exam scripts, `GRAMMAR_THEMES` and `MISTAKE_KEYS` (`language/app/deutsch.py`), and the English → German grammar terms (`EN_DE` in `language/app/mind.py`). | M | |
| 11 | **Finish the decoupling**: the legacy names kept for compatibility (the Mac app's `practiceDir` setting and `local.practice.language` bundle id, which need a migration for existing installs), and a `/api/<code>/` router instead of `/api/de/` only. | S/M | |
| 12 | ~~**Dutch, and more languages**~~: dropped, German only. | L | dropped |
| 13 | **A docs refresh**: the README and DESIGN describing the course as it is (64 units to C1, the voice order, the caps). | S | done |
| 14 | **Levels on cards.** Every card has a CEFR level; a later level's mistakes and phrases are parked until the learner gets there, and their errors aren't weaknesses in the Learner Mind (an A1 learner's *weil* clause isn't a gap to drill). | M | done (DESIGN §5) |
| 15 | **Unit clear.** One per-unit measure across every skill (words held, grammar right, read, speak, write, Check), so a unit is finished when it holds, not when its Check passes; Test out for a unit the learner knows already. | M | done (DESIGN §3) |

## The streams, done and in progress

- **Quick wins** (5, 8), done: honest pace and projections, honest known words, explainers in the flow.
- **Review load governor** (1), done.
- **Levels on cards** (14), done. Existing cards are levelled from their point or topic, and those that can't be are
  left for Claude to level; a later level's cards are parked, and a Learner Mind gap of a later level leaves the briefs.
- **Unit clear** (15), done. A unit is clear when its words are held and its grammar, reading, speaking, writing and
  Check hold; when several started units aren't clear, Today's note points at the oldest one.
- **Mistake taxonomy** (2). Already moved by the quick wins: `MISTAKE_KEYS` now puts the Modalverb and Perfekt rules
  (and a "Satzklammer mit Modalverb / Perfekt" one) before the bare Satzklammer, so those slips count on the Modalverben and
  the Perfekt on the Grammar page instead of on the separable verbs. A "See it explained" link is only made where one
  point fits.
  Then the taxonomy itself (DESIGN §8): a point per mistake (a grammar id or a kind from `language/content/mistakes.json`),
  named by Claude where it records mistakes and checked by the server, old records resolved at read time (their files
  untouched); Today, Progress and Grammar rank the same points with Practise this and See it explained. With it, every
  wrong answer is filed under a point. Left: the Learner Mind's gaps still match on
  the free labels (`topic:` tags), and the Playground teacher's own exercise items name their topic by a grammar title,
  not an id.
