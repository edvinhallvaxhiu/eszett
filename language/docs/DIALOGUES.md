# Guided dialogues

A unit's speaking scene, rehearsed with help before the free conversation (the mission). The scene is written as a plan
of **beats**; Claude plays the other person live, following the beats but fitting every line to what the learner
actually says, and with each reply writes the learner's next turn at three levels of help:

| level | what the learner sees | for |
|---|---|---|
| `task` | the task only: *Ask Leonie where she went to school.* | the hardest: they find the words |
| `guide` | the sentence in English: *And where did you go to school?* | translating on the fly |
| `model` | the sentence in German: *Und wo bist du zur Schule gegangen?* | the first time through: say it aloud |

The learner picks the level when they start; on any turn **More help** shows the next level for that turn only (it's
noted in the review, never counted against them). They speak or type. At the end Claude reviews only their turns: what
they said, a better version, the mistakes, what was good. Attempts are kept with the speaking sessions (mode `guided`)
and can be done again at any level; they don't count towards the Speak step or Unit clear, which stay the mission's.

The Speak step reads: the drills → the guided dialogue → the mission. Every unit, A1 to C1, has a guided dialogue.

## The file

`language/content/dialogues/<unit>.json`, checked by `language/app/dialogues.py` and
`language/tools/check_dialogues.py`:

```json
{
 "format": "language-hub/dialogue@1",
 "unit": "a1-01",
 "title": "Am ersten Kurstag",
 "setting_en": "Your first day at a German language school. You meet another student in the break.",
 "role": "Jonas, a friendly student in the same course, about 25, from Hamburg. Uses 'du'. Very short, simple A1 sentences.",
 "opener": "Hallo! Ich bin Jonas. Wie heißt du?",
 "beats": [
  {"partner": "Greets the learner, says his name and asks theirs.",
   "task": "Greet Jonas and say your name.",
   "guide": "Hi! My name is …",
   "model": "Hallo! Ich heiße …"}
 ]
}
```

- `title`, `setting_en`, `role`, `opener`: the unit's mission scene (its `speak` block), so the dialogue rehearses
  exactly what the mission then asks for freely. `role` says who Claude plays, `du` or `Sie`, and how simple its German
  is at the level.
- `beats`: 6 to 10 in practice (4 to 12 allowed), in the order the scene goes. Each beat is one turn of the learner's:
  - `partner`: in English, what the other person does just before it (beat 1: what the opener does).
  - `task`: one short English instruction, an imperative of at most 12 words: *Ask Jonas where he comes from.*
  - `guide`: what to say, as natural English sentences a learner can translate.
  - `model`: the same in natural German at the unit's level, using the unit's words and grammar where they fit.
  - A fact only the learner knows (their name, country, city, job) is `…` in `guide` and `model`.
- Together the beats cover the mission's goals, and give the learner some turns that ask a question, not only answer.
- No `<` or `>` anywhere; German correct and natural; one learner act per beat.

## How it runs

`talk_prompt` mode `guided` (`language/app/deutsch.py`) turns the beats into the conversation's goals (ticked live as
usual) and tells Claude the plan (`scenario` in `language/app/dialogues.py`). Every reply ends with

```
<next n="3"><task>…</task><guide>…</guide><model>…</model></next>
```

the learner's next turn (beat 3), written for the conversation as it went; `<next n="0">` once every beat is done.
`language/app/voice.py` keeps it in the talk's meta and sends it with `voice.done`; the page shows it above the input.
The first instruction is beat 1 as authored. A learner turn is sent with the beat it answered and the help it showed
(`aid`), so the review knows what they were asked and how much help they had.

## Playground

The Playground's teacher can make a `dialogue` card: the same fields with `level` in place of `unit`. The card opens
the dialogue on the speaking page and gets its review back when it ends.

## Written for a topic

Speak's composer has a Guided mode: the learner types a scene (or none, and Claude picks one) and picks a length, and
`make_dialogue` in `language/app/deutsch.py` writes a dialogue for it on the spot (`DIALOGUE_SYSTEM`, checked by
`problems` in `language/app/dialogues.py`, asked once more with what was wrong): 5, 8 or 12 beats for 5, 10 or 15
minutes. It runs and is reviewed like a unit's, and its record keeps `generated`, `topic` and `len` so Try this again
writes a fresh one on the same topic.
