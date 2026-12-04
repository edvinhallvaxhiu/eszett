# Cheat sheets

Two kinds, one schema:

- **Level sheets**, one JSON file per level: `a1.json`, `a2.json`, `b1.json`, `b2.json`, `c1.json`. Each is the grammar
  a learner needs at a glance for that level, taken from what this course teaches there (`syllabus.json` and
  `units/*.json`). A level sheet prints on one A4 page (A1–B1) or two (B2, C1).
- **Topic sheets**, `topics/<id>.json`: one topic across levels (connectors, prepositions, verbs with prepositions, the
  phrases for an exam part, a word list), in German with English meanings. One or two pages.

The Grammar page shows them under its third tab, **Rules | Explainers | Cheat sheets** (`#/de/grammar/sheets`,
`#/de/grammar/sheets/<level>`, `#/de/grammar/sheets/<topic id>`), opening at the learner's current level, with the
level buttons on top and the topic sheets as a row of links under them. A topic sheet with a `part` is also linked from
that part's card on its level's Prüfung page (`#/de/level/<L>`).

Validate with `python3 language/tools/check_sheets.py` until it prints 0 problems.

## Sheet

| key | type | |
|---|---|---|
| `level` | `"A1"` … `"C1"` | must match the file name |
| `title` | string | German, e.g. "A1 auf einen Blick" |
| `subtitle` | string | English |
| `pages` | 1 or 2 | printed pages; at most 1 for A1–B1, 2 for B2/C1 |
| `blocks` | list | 8–14 blocks, in reading order |

Every unit of the level must be cited by at least one block, so the sheet covers the whole level.

## Topic sheet

`topics/<id>.json`, listed by level, then the ones for an exam part last, then by title.

| key | type | |
|---|---|---|
| `id` | kebab-case string, at most 60 characters | must match the file name; never a level's (`b1`), which is that level's address, nor starting like one (`b1-…`), whose practice files could be a level's |
| `title` | string | German, e.g. "Konnektoren A1–B1" |
| `subtitle` | string | English |
| `level` | `"A1"` … `"C1"` | the level it's for: questions are written at it, and no cited unit may be above it |
| `pages` | 1 or 2 | printed pages |
| `part` | optional: `lesen`, `hoeren`, `sprechen`, `schreiben`, `sprachbausteine` | the exam part it prepares for: the Prüfung page of its level links it from that part |
| `blocks` | list | 2–14 blocks, in reading order |

A topic sheet needn't cover a level. Its blocks are as below, except that `units` and `points` may be left out or
empty (0–8): a block of phrases or words links no rule, so its title is plain text, not a link. When a block fits one
of the course's grammar points (connectors, prepositions, verbs with prepositions, indirect questions), link it.

Now: `konnektoren-a1-b1`, `verben-mit-praepositionen`, `praepositionen`, `wortschatz-modelltests`, `telc-b1-sprechen`
(part `sprechen`), `telc-b1-schreiben` (part `schreiben`, two pages). No personal details (a name, age, job, family):
the speaking sheet's self-introduction is a frame with `[placeholders]`.

## Block

Every block has these keys, then the keys of its `type`:

| key | type | |
|---|---|---|
| `id` | kebab-case string, at most 60 characters | unique in the sheet (the block's element id when rendered) |
| `type` | string | one of the types below |
| `title` | string | German |
| `subtitle` | string | English, short |
| `units` | list of unit ids | 1–8 units the block draws on (this level or lower); 0–8 on a topic sheet |
| `points` | list of `"<unit>/<grammar id>"` | 1–8 grammar points (0–8 on a topic sheet); the first is the title's link to `#/de/grammar/<unit>/<grammar id>`, the others are listed under the block. A point's unit must also be in `units` |
| `note` | string, optional | one or two lines under the block: a rule of thumb, a pitfall, an extra example |

### Types

| `type` | keys | renders as |
|---|---|---|
| `table` | `head` (2–6 column titles), `rows` (1–12 lists of cells, one per column), `rowhead` (bool, default `true`: the first column is the row's label) | a grid; with `rowhead`, `head[0]` may be `""` (the corner) |
| `conjugation` | `persons` (the row labels, usually the six persons), `verbs` (1–6 of `{inf, en?, forms}`, `forms` one per person) | a verb grid, one column per verb |
| `positions` | `head` (the slots, e.g. Position 1 · Position 2 · Mittelfeld · Ende), `rows` (`{label, cells}`, one cell per slot) | sentences cut into their slots, aligned |
| `patterns` | `rows` (2–8 of `{label?, pattern, example, en}`) | "structure → example" rows, translation under the example |
| `scale` | `top`, `bottom` (the ends' labels), `steps` (3–8 of `{word, en, example?}`, from top to bottom) | a ladder, e.g. *immer → nie* |
| `contrast` | `sides` (exactly 2 of `{label, rule, examples}`, 1–5 examples each) | two columns side by side |
| `timeline` | `steps` (2–6 of `{label, form, example, en}`, earliest first) | an arrow from past to future |
| `rules` | `items` (2–8 strings) | a short list |
| `phrases` | `rows` (2–12 of `{de, en}`) | set phrases (Redemittel), the English after each; `[Name]`-style placeholders for what the learner fills in |

## Text

All text is plain, with two markers:

- `**…**` highlights the part the block is about (the ending, the verb in position 2, the connector).
- `~~…~~` is a wrong form, struck through: `~~einen Banane~~`.

Markers must pair up and hold text; no other Markdown (no `*italics*`). No cell or string may be empty, except the
`table` corner; write `–` for "no form here" (the plural of *ein*, an empty slot).

German titles and examples, English subtitles, meanings and notes. Example sentences are written for these sheets:
natural, at the sheet's level, and not copied from a textbook or another publication.

## Page budget

`check_sheets.py` estimates printed lines (the title, the note, and a line per row, two per pattern or timeline step,
two for a phrase longer than 64 characters with its English) and allows about 120 per page (two columns). When printing, `sheets.js` picks the largest type from 8.2 down to 6 pt
that fits the sheet's pages.

## Practice per block

Each block's ⋮ menu has **Ask Claude** (the tutor opens with the block as context and a starter question to edit or
send) and **Practice** (`#/de/grammar/sheets/<level or topic id>/<block id>/practice`). The practice page is a bank of
exercises Claude writes for that block (`language/app/sheet_practice.py`, the same exercise types and checking as a
rule's fresh exercises), grounded in the block and the grammar points it links to, or in the block alone when it links
none (a phrases block's phrases may then be used whole, in new situations): 15 on the first visit, 10 more on request,
at most 100 per block. Every answer is kept in its question's history; Reset starts a new run (history stays); deleting
a question deletes its history. Wrong answers become review cards like any other mistake (source `sheet <level> <block>`,
or `sheet <topic id> <block>`) and count for the block's grammar point, or, with none, as a mistake on the block's
title. Kept per profile in `progress/sheet-practice/<level>-<block>.json` or `<topic id>-<block>.json`. A block's `id`
(and a topic sheet's) is part of that address and file name, so renaming one starts its bank afresh. Checked by
`python3 language/tools/check_sheet_practice.py`.
