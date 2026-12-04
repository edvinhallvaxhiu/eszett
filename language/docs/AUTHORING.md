# Writing a Deutsch unit

Each unit is one JSON file, `language/content/units/<id>.json`, read by the app's Deutsch hub. The syllabus
(`language/content/syllabus.json`) fixes each unit's id, level, title, title_en, theme, grammar points and sounds focus:
follow it exactly. `language/content/units/a1-01.json` is the reference unit: match its shape, tone and quality.
Validate with `python3 language/tools/check_deutsch.py <id>` until it prints 0 problems.

The learner is an English speaker starting from zero and working towards C1. Everything must be correct, natural,
contemporary standard German (Germany), as a good textbook (Menschen, Netzwerk neu, Schritte) would teach it.

## Fields

- `id`, `level`, `title`, `title_en`: as in the syllabus.
- `can_do`: 3-6 CEFR-style can-do statements in English for this unit.
- `words`: the unit's vocabulary (A1 40-65, A2 45-60, B1/B2 50-70, C1 55-75 entries), on the unit's theme and for its tasks,
  at the unit's level. Prefer high-frequency words, plus useful phrases and, from B1 on, collocations and
  Nomen-Verb-Verbindungen. At C1: idioms, formal and academic register, near-synonyms with the difference spelt out in `en`. Each: `de`, `en`, `pos` (noun|verb|adj|adv|prep|conj|pron|phrase|num|other), `ex` (a
  natural example sentence at the level, using the word), `ex_en` (its translation).
  - Nouns: `de` is "der/die/das Word" (capital), `plural` is "die …" (the full plural form, e.g. "die Äpfel"), "–" (no
    plural in use) or "nur Sg.". Plural-only nouns: `"de": "die Eltern (Pl.)", "plural": "–"`.
  - Verbs: add `forms`: "3rd sg present, Präteritum, Perfekt" e.g. "fährt, fuhr, ist gefahren". Write separable verbs'
    infinitive plainly ("anrufen") and say so in `en` ("to call (on the phone); separable").
  - Adjectives/verbs with fixed prepositions or cases: include them in `de` ("sich interessieren für + Akk.").
  - Don't repeat a1-01's greetings, numbers 0-20 and basic W-words; other overlap between units is fine but keep it low.
- `grammar`: the syllabus's grammar points (usually 2), each:
  - `id` (kebab-case, unique across the course: prefix with the topic, e.g. "akkusativ-artikel"), `title` (German).
  - `explain`: Markdown in English (German examples in bold/italic), 250-600 words: what it is and why, a table of the
    forms, 3-5 examples with translations, how to build it step by step, and the one or two pitfalls English speakers
    hit. At B2 and C1 the explanation may use some German terms, but stays in English; at C1 it also covers register (written vs spoken, formal vs neutral) and the fine distinctions a B2 learner still gets wrong.
  - `exercises`: at least 12, usually 12-16 when first written, mixing at least 4 of these types, easy → harder, using only
    vocabulary up to this unit's level. A unit may go over 16: later additions are appended at the end, so the existing order never changes.
    - `{"type": "gap", "prompt": "Ich ___ einen Kaffee.", "answers": ["möchte"], "en": "optional translation", "hint": "optional"}`
      Several gaps: one answer string with parts separated by " | " ("ist | ist"). List alternative full answers as extra strings.
    - `{"type": "choice", "prompt": "…", "options": ["…", "…", "…"], "answer": <0-based index>, "explain": "why (Markdown)"}`
      Make the wrong options the mistakes learners actually make.
    - `{"type": "order", "words": ["wohnen", "Sie", "Wo", "?"], "answers": ["Wo wohnen Sie?"]}`: the tokens of the first answer, shuffled (punctuation as its own token).
    - `{"type": "transform", "prompt": "Instruction: sentence", "answers": ["…"]}`
    - `{"type": "translate", "prompt": "English sentence", "answers": ["German", "another correct German version"]}`
    The step shows a point's first 10 exercises; the rest wait under "More practice". From B1 on, a point also has `produce`, next to `exercises`: a `{"type": "fix", "prompt": "a sentence with one typical mistake", "answers": [...], "explain": "..."}`, a cloze (a `gap` over a connected text) and a `{"type": "free", "prompt": "a short writing task", "criteria": "what a judge checks", "model": "a model answer"}`.
    Give every common correct variant in `answers` (word-order variants, du/Sie if ambiguous, contractions like im/am).
- `text`: the unit's reading/listening text, which will be read aloud by a German voice.
  `{"title", "kind": "dialogue"|"text", "lines": [{"who": "Name (dialogues only)", "de": "…", "en": "…"}], "questions": [...]}`.
  A1: a dialogue of 10-16 short lines. A2: 12-18 lines. B1: a dialogue or a text of 250-350 words (one line per 1-2
  sentences). B2: an authentic-style article, blog post or interview of 350-450 words. C1: a demanding authentic-style text of 450-600 words (feature article, essay, commentary, interview or lecture transcript) with implicit opinions and nuance. Use the unit's words and
  grammar. `questions`: 4-6 exercises (choice, or gap) checking comprehension, in German from A2 on.
- `sounds` (only where the syllabus gives a sounds focus, else omit): `{"focus", "explain" (Markdown, English, how to
  make the sound, the English-speaker trap, 150-400 words), "items": [{"de", "en"}]}` with 10-16 words and short
  sentences to say aloud.
- `speak`: a spoken role-play with Claude (voice):
  `{"title" (German), "setting_en" (the situation for the learner), "role" (who Claude plays, in English: name, age,
  manner, and how complex its German should be for this level), "goals" (5-8 things the learner does, in English, each
  ONE small act of at most 12 words: the pass rule counts them one by one, so no "then" or ";", and not two acts joined
  by "and"; a German cue in parentheses doesn't count towards the 12), "opener" (Claude's first line, in German, at the
  level), "useful" (5-8 German phrases the learner can use), "lines" (6-10 `{"de", "en", "frame"?}`: sentences the
  learner will need in the scene, said aloud before it. `de` is one whole sayable sentence, at most 14 words at A1-B1
  and 20 at B2-C1, with no "…", " / " or brackets; `frame`, for a line with a slot of the learner's own, is the same
  sentence with "…" for each gap, e.g. "Mir tut … weh.")}`.
  B1/B2: include discussion or problem-solving scenarios (planning together, a complaint, a debate, a presentation).
  B2 unit 14: a Goethe B2 Sprechen simulation. C1: Claude speaks at full native complexity; scenarios are presentations,
  negotiations, mediating between positions and academic discussion; C1 unit 12: a Goethe C1 Sprechen simulation.
- `write`: `{"task_en", "task_de", "points" (the Leitpunkte to cover), "min_words"}`. A1 25-40 words (messages, forms),
  A2 40-70 (e-mails, messages), B1 80-120 (personal and semi-formal e-mails, forum posts), B2 150-200 (forum post
  with an argued opinion, formal letter/complaint, Erörterung), C1 200-260 (Goethe C1 Schreiben: an argued forum post or essay that
  connects ideas and sources, a formal letter, a summary or a commentary), in the Goethe exam's style for that level.
  An exam unit's `write` may exceed its level's range, because it holds the whole writing part: a2-12 50, b2-14 250, c1-12 350 words in total.
- `real` (optional): 1-3 pieces of real German for the unit, shown on its "Real German" tab, where the learner marks
  each done and its minutes count as input: `{"title" (exactly as on the page), "source" ("Nicos Weg (DW)", "Easy
  German", …), "kind", "url", "minutes", "task" (English: what to watch or listen for, which exercises to do)}`. One
  specific, free, lasting item each (a lesson, an episode, a video; no homepages, no news that expires), at the unit's
  level and on its theme, with the URL checked. Done items are kept per URL, so changing a URL resets it.

Exam units (a1-12, a2-12, b1-14, b2-14, c1-12) follow the official exam's current format, from its Goethe Modellsatz and
Durchführungsbestimmungen, over the ranges above: parts, tasks, timings and word counts as the exam has them.

Write the file with Python (`json.dump(..., ensure_ascii=False, indent=1)`), not by hand-escaping.

# The word bank

A unit teaches the words its tasks need. `language/content/wordbank/*.json` brings each level up to its size in
`language/content/syllabus.json` (`words_target`, cumulative): one file per set of themes, `{"level": "B1", "packs": [{"id", "title"
(German), "title_en", "words": [...]}]}`. Pack ids are kebab-case and unique (`b1-wb-reisen`). A pack holds 25-40 words
on one theme. Word entries are as in a unit, at the level, with a natural example sentence using grammar taught by that
level. No word may repeat one in any unit or other pack. `language/tools/check_deutsch.py` checks all of it and prints each
level's cumulative total against its target.

# Cheat sheets

The level sheets (`language/content/sheets/<level>.json`, a level's grammar on one printable page) and the topic sheets
(`language/content/sheets/topics/<id>.json`: connectors, prepositions, an exam part's phrases, a word list) share one
schema, its block types and its two markers; `language/content/sheets/README.md` has all of it. German titles and
examples, English for everything else. `language/tools/check_sheets.py` checks both kinds and their page budget.
