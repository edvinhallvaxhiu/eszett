# Practice tests: the upload format

A **practice test** is one JSON file that holds a whole mock exam (for example a telc Deutsch B1 Übungstest): its reading
and language parts with their answer key, its writing task and its speaking tasks. Tests are not part of this repository.
You upload them in the app (**Course → Prüfung → Practice tests → Upload**, or `#/de/tests`), and the app keeps them in
`~/.config/eszett/tests/` (or `$ESZETT_TESTS`), shared by every profile. Each profile keeps its own attempts.

Check a file before uploading it:

```
python3 language/app/testpacks.py my-test.json
```

It prints `0 problems` or one line per problem. The upload runs the same check and refuses a file with problems.

## The file

```json
{
  "format": "language-hub/test@1",
  "id": "b1-mock-test-1",
  "title": "B1 mock test 1",
  "exam": "telc Deutsch B1",
  "level": "B1",
  "source": "Where the material comes from (book, edition, page).",
  "note": "Optional, English: anything the learner should know.",
  "parts": [ ... ]
}
```

| key | type | |
|---|---|---|
| `format` | `"language-hub/test@1"` | required, exactly this |
| `id` | kebab-case string, 3–60 chars | unique in your inventory; uploading a file with an id you already have replaces that test |
| `title` | string | shown in the inventory |
| `exam` | string | the exam it imitates, e.g. `"telc Deutsch B1"`, `"Goethe-Zertifikat B1"` |
| `level` | `"A1"` … `"C1"` | the test is listed on that level's Prüfung page |
| `source` | string, optional | where it comes from |
| `note` | string, optional | English |
| `parts` | list, 1–8 | in the order the exam has them |

## Parts

Every part has:

| key | type | |
|---|---|---|
| `id` | kebab-case string | unique in the test, e.g. `lesen`, `sprachbausteine`, `schreiben` |
| `part` | `"lesen"`, `"sprachbausteine"`, `"hoeren"`, `"schreiben"` or `"sprechen"` | what kind of part it is |
| `title` | string | e.g. `"Leseverstehen"` |
| `minutes` | integer, 1–180 | the time the exam gives it (for a shared block like telc's 90 minutes for Lesen and Sprachbausteine, split it: 60 and 30) |
| `tasks` | list, 1–6 | the exam's Teile, in order |
| `prep_minutes` | integer, 0–60, optional, `sprechen` only | the preparation time before the oral exam (telc B1: `20`); see *Speaking* |

### Choice parts: `lesen`, `sprachbausteine`, `hoeren`

Answered by picking a letter, checked against the key.

A **task**:

| key | type | |
|---|---|---|
| `title` | string | e.g. `"Teil 1"` |
| `instructions` | string | the German instructions as printed |
| `text` | Markdown, optional | the reading text (a gapped text in Sprachbausteine: write each gap as `**(21)**` with the number its question is shown with, its `n`). Adverts to match go in the `pool` instead, not here as well. A Lesen or Sprachbausteine task needs a `text`, a `pool` or texts on its questions |
| `lines` | list of `{"who"?, "de"}`, `hoeren` only | the recording, read aloud by the app's voices; required for `hoeren` |
| `plays` | 1 or 2, `hoeren` only | how often it may be played (default 2) |
| `pool` | list of `{"key", "text"}`, at most 26, optional | options shared by all the task's questions: headings a–j, adverts a–l, a word box a–o. `text` may be Markdown (an advert) |
| `pool_once` | boolean, optional | each pool option fits only one question ("Sie können jede Überschrift nur einmal benutzen"): no two questions may have the same answer, except `x` |
| `questions` | list, 1–20 | |

A **question**:

| key | type | |
|---|---|---|
| `n` | integer, optional | the exam's own number (1–40 in telc); shown instead of a running count |
| `prompt` | string | the statement, situation or question; for a gap just `"Lücke 21"` |
| `text` | Markdown, optional | a text that belongs to this question only (telc Lesen Teil 1: text 1 … 5) |
| `options` | list of at most 26, optional | the question's own options: `[{"key": "a", "text": "…"}, …]`, or plain strings, which get the keys a, b, c… When absent, the task's `pool` is used |
| `answer` | string | the key of the right option. A situation with no matching advert is answered with a pool option such as `{"key": "x", "text": "Keine passende Anzeige"}` |
| `explain` | string | English: why that answer is right, quoting the text. Shown only in the results |
| `key_source` | `"official"`, `"marked"` or `"solved"`, optional | where the answer comes from: the publisher's key, a corrected answer sheet, or worked out from the text |

Keys are lower-case letters (or `x`); a question's keys must be unique. A question needs at least two options to choose
from (its own or the pool).

### Writing: `schreiben`

A **task**:

| key | type | |
|---|---|---|
| `title` | string | e.g. `"Schriftlicher Ausdruck"` |
| `instructions` | string | the situation, in German, as printed |
| `text` | Markdown, optional | the letter or e-mail you are answering |
| `points` | list of 2–6 strings | the Leitpunkte to cover |
| `after` | string, optional | the closing instruction (Betreff, Anrede, Reihenfolge, Schluss…) |
| `task_en` | string | the task in one or two English sentences |
| `min_words` | integer, optional | a minimum length, when the exam sets one |

It opens in the app's writing page, timed, and Claude marks it like an examiner. A part of several tasks (Goethe's
three) is scored on all of them: each task keeps its best, and the part's score is their mean, a task not written yet
counting 0.

### Speaking: `sprechen`

A **task** is one Teil:

| key | type | |
|---|---|---|
| `title` | string | e.g. `"Teil 2: Über ein Thema sprechen"` |
| `instructions` | string | the German instructions for you (Teilnehmer/in A) |
| `sheet` | Markdown, optional | what is on your sheet: the text or quote you report on, the notes for planning |
| `partner` | Markdown, optional | what your partner (Teilnehmer/in B) has: their text or opinion. Claude plays the partner with it |
| `minutes` | integer, optional | about how long the Teil lasts |

The part opens a spoken exam: Claude is the examiner and your partner, one Teil after another, from these tasks.

**Preparation time.** Give the part `"prep_minutes": 20` (telc Deutsch B1; Goethe B1 and B2 give 15) and it opens on a
preparation screen first, as the exam does: the instructions and sheets of the Teile you prepare (every Teil but a
getting-to-know-each-other one, such as telc's Teil 1 Kontaktaufnahme, told by its title or instructions as the exam
plays it), a countdown and a box for your notes. Nothing starts until you press *Start now* (or *Start the exam* once
the time is over: it never starts by itself, since the microphone and the voices need a click). Your notes are shown
beside your sheet during the exam, for keywords, and kept with the conversation; Claude, as the examiner and your
partner, never sees them. Without `prep_minutes` (or with `0`) the exam starts at once.

## Rules the check enforces

- Only the keys above; no empty strings. `prep_minutes` only on a `sprechen` part.
- `id`s are kebab-case and unique where they must be.
- Every `answer` is one of the question's keys; with `pool_once`, no two questions share one (but `x`).
- At most 26 options to a question or a pool (a … z).
- Every gap `**(21)**` in a task's `text` is the number of one of its questions (its `n`, or else its running count).
- Markdown is plain: no HTML, no images (in any of Markdown's forms).
- At most 2 MB per file.

## In the app

- **Practice tests** (`#/de/tests`; on each level's Prüfung page, the *Practice tests* card): *Choose files* uploads one
  or more test files. Each file's result is shown: added, replaced (a test with that id was there), or the check's
  problems, one per line, to fix in the file. Below: your tests by level, each part with its best score, and *Delete*
  (the file moves to `.trash/` in the tests folder; your attempts are kept, and come back if you upload it again). The
  fold *How to make a test file* shows this page and offers the example file.
- **A test** (`#/de/tests/<id>`): its parts, each with Start, its minutes, your best score and your past attempts.
- **Lesen, Sprachbausteine, Hören** (`#/de/tests/<id>/<part id>`): timed by the part's `minutes`, one task at a time,
  questions shown with their `n`. A task's `pool` is shown once above its questions (adverts as small cards), with the
  questions that took each option; with `pool_once` a taken option is greyed out (an `x` never is). A gap `**(21)**`
  in a text is a box filled with your answer; click it to go to question 21. Keys: a letter answers the question in
  focus, ↑ ↓ move between questions. A Hören task is played as often as `plays` allows. The page gets no answers or
  explanations while the part runs, and the tutor gives no help with its items; once you finish, the server marks it
  (60% passes) and you see each question with your answer, the right one and its `explain` (and a Hören transcript).
- **Schreiben** opens the writing page with the task (`instructions`, `text`, `points`, `after`, `task_en`), counting
  down the part's `minutes` (shared evenly between its tasks). Claude marks it like an examiner; its four criteria give
  the score. Only a task's first marking counts, as in the exam: *Check again* after it is feedback only.
- **Sprechen** opens the speaking exam: Claude plays the examiner (Frau Keller) and your partner (Jonas). The examiner
  announces each Teil; Jonas uses the Teil's `partner` material, and gets to know you, presents and discusses, or plans
  with you, as the Teil's title says (or, when the title doesn't say, its instructions). Your sheet (each Teil's `instructions` and `sheet`) is shown at
  the top, and each Teil is one goal. With `prep_minutes`, the preparation screen comes first (the countdown and
  your notes are kept in that browser tab: a reload or a look at another page doesn't reset them; starting the exam
  resets both, so the next attempt has its own time and a blank page; the notes go with that exam). The page never gets a Teil's `partner` material,
  and the tutor gives no help while you prepare or during the exam.
- Every finished part also counts for the level's Prüfung, like the course's own sets (the best score is kept).

## Where things are kept

- **Tests**: `<id>.json` in `$ESZETT_TESTS`, or `~/.config/eszett/tests/`, exactly as uploaded. A file you
  copy there yourself is used too when it passes the check and is named after its id; one that doesn't is listed
  under *Files that can't be used*, with its problems.
- **Your attempts**, per profile: `tests/<id>.json` in the profile's progress folder (`language/content/progress/` for
  the first one): every finished part (when, which part, the score; for a choice part right of total, your answers and
  the time; for writing and speaking the id of the text or conversation; a speaking exam's preparation notes are kept
  with its conversation, in the profile's `sessions/`) and your best score per part (and per task,
  for a Schreiben part of several). A file there that can't be read is reported, never written over.
