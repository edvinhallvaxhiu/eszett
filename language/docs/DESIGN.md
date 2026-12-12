# Deutsch: from zero to C1, in Eszett

Eszett, an app of its own. It takes a complete beginner through A1, A2,
B1, B2 and C1 of the Common European Framework (CEFR), ending at the level of the Goethe-Zertifikat C1 or
telc Deutsch C1 exams. Claude is a tutor on every page, and in **voice mode** a speaking partner you talk
to out loud.

## 1. What B2 and C1 actually take, and the honest timeline

B2 means you can follow most TV, radio and talks on familiar topics, read newspaper articles, hold a spontaneous
conversation with native speakers without strain on either side, and write a clear argued text. C1 adds long and
demanding texts, implicit meaning, and speech that is fluent, precise and flexible for study and work. The
Goethe-Institut puts B2 at about **600-650 lessons of 45 minutes** of guided study, plus about as much again on your own. That
comes to roughly **1,000 hours to B2 and 1,500 to C1** for an English speaker starting from zero (an estimate, used for the plan and the road on Today).

| Level | Cumulative hours | At 1 h/day | At 1.5 h/day | Can do at the end |
| --- | --- | --- | --- | --- |
| A1 | ~150 | 5 months | 3 months | introduce yourself, shop, ask the way, fill in a form |
| A2 | ~350 | 12 months | 8 months | talk about your past, work, plans; handle everyday errands |
| B1 | ~650 | 21 months | 14 months | travel, work, tell a story, give and justify an opinion |
| B2 | ~1,000 | 33 months | 22 months | discuss abstract topics fluently, read the news, write an argued text |
| C1 | ~1,500 | 49 months | 33 months | follow long, demanding talk and texts, speak precisely and spontaneously, write a well-structured argument |

The app does not promise less. It makes every hour count by spending it on what moves the level (retrieval, speaking,
comprehensible input) and by showing where you are on the road to C1, with projected dates (the next level, B2, C1)
from your actual pace.

## 2. Principles: what gets you there

1. **Speak from day one.** Most learners stall because they never speak. Every unit has its lines to say aloud and
   ends in a spoken mission with Claude, and a short daily voice session is part of the default plan. At A1 Claude
   speaks slowly with very short sentences and shows a translation. By B2 it argues with you at native speed.
2. **Retrieval with spacing, not re-reading.** Words, phrases and *your own mistakes* go into one spaced-repetition
   queue (FSRS). Grammar points come back on a spaced schedule of their own, the **Grammar refresh** (§3). You type
   German answers rather than recognising them. Nouns are always learned with their article and plural.
3. **Your mistakes are the syllabus.** Every speaking session and writing task ends in a debrief that turns your actual
   errors into review cards ("you said / better / why"), grouped by grammar topic. Topics where you keep making the
   same error come back as targeted practice.
4. **Comprehensible input, lots of it.** Graded texts and dialogues at your level, read aloud by a German voice, plus
   a curated path through real material (DW, Easy German, Tagesschau in 100 Sekunden, Langsam gesprochene Nachrichten).
   Time spent listening and reading is logged, because it is most of the 1,000 hours.
5. **Mastery gates.** A unit's Check passed at 80% or more moves you on to the next unit; the unit is *clear* (done
   for its level) when each of its skills reaches its bar, not when its pages have been opened. A level is done when
   its level test, including a spoken part, is passed.
6. **Exam-shaped at the end.** Each level ends in its exam in the Goethe/telc format (A1 to C1): Lesen, Hören,
   Schreiben, Sprechen, timed and scored against the official criteria. Real mock exams (a telc Übungstest, say) can
   be added as **practice tests** (§3b): they stay outside the repository and count for the same Prüfung.
7. **One next step, always.** Today builds a daily plan for your time budget: reviews due, the next step of the current
   unit, the Grammar refresh, a speaking session (from the end of the first unit), input, and writing two or three
   times a week.

## 3. Structure: levels, units, steps

64 units: A1 has 12, A2 has 12, B1 has 14, B2 has 14 and C1 has 12. Each unit has a theme (the CEFR can-do statements of its
level), its words, one or two grammar points and its tasks. The full syllabus is in `language/content/syllabus.json`.

Each unit is worked through in these steps:

| Step | What you do | How it's checked |
| --- | --- | --- |
| **Words** | Meet the unit's words and phrases (audio, example sentence, article and plural), then they join the review queue | FSRS reviews, typed |
| **Grammar** | A short explanation with tables and examples, then exercises: gaps, choices, word order, transformations, translations | Exact match with accepted answers. A miss you think is right (a choice too) goes to Claude to check, told the point it practises: another wording passes only when it uses that structure correctly. When Claude agrees, the slip it counted is taken back |
| **Read & listen** | The unit's dialogue or text, read aloud line by line (a dialogue in a voice for each speaker), with an English line under each one that you can hide. Listen only hides the text (a word can't be looked up then). Comprehension questions follow | Auto-checked: Hören evidence if the text was heard and stayed hidden to the last answer, none if it stayed hidden unheard, else Lesen |
| **Sounds** (every A1 unit, a few at each later level) | Pronunciation focus (ü/ö, ch, r, final devoicing, word stress…): hear, repeat, Whisper transcribes you | The transcript matched against the target |
| **Speak** | The mission's lines, the rescue phrases and the unit's dialogue said aloud; then a spoken mission with Claude in a role (receptionist, landlord, colleague, examiner) with goals to reach; then its corrected sentences said again, and a short talk (§4) | The drills: what Whisper heard against the sentence, on this Mac. The mission: Claude checks off the goals live, then a debrief |
| **Write** | A writing task of the level's kind (A1: a text message; B2: an argued forum post or formal complaint; C1: a discussion contribution or a formal e-mail) | Claude's feedback against the Goethe criteria, with corrections and a rewrite |
| **Check** | A mixed test of the unit's words and grammar, drawn from its exercises and words. It is a test: no hints and no English line under a gap, a wrong answer is marked wrong without its key, and the keys and explanations come with the result. A retake after a failed try draws first from the items that try didn't ask (a mixed review stays practice: keys as you go) | ≥ 80% passes it and moves the current unit on |

**Unit clear.** A passed Check alone doesn't finish a unit: its words may not have settled yet. A unit is *clear* when each
of its skills reaches its bar (`unit_skills`, `CLEAR_BARS` in `language/app/deutsch.py`), shown as a row of small meters under the
unit's title, each linking to its step:

| Skill | Score (0-1) | Bar |
| --- | --- | --- |
| Words | the share of the unit's words held: a card in review, stability ≥ 3 days, no Again in its last 3 answers, and answered in Review on a later day than it was learnt (so never on the day of its Words session; read from the card's answers and dates, `deutsch.word_held`). A word known for good (§5) or put in by Test out is held without that later answer | 75% |
| Grammar | the share right of the unit's exercises (the step's and the fresh ones), over at least 60% of them | 75% |
| Read & listen | the step done (it's marked once every question is answered; the score is kept from now on) | done |
| Speak | the best conversation on the unit: the goals met (the mission's pass rule, §4: 4 of 5, 6 of 8), less its mistakes on the unit's grammar per turn (one dropped as misheard isn't counted; one with more than a third typed, §4, scores 0) | 0.7 (≤ 3 in 10 turns) |
| Write | the best text on the unit of at least half the task's words, less its mistakes on the unit's grammar per sentence | 0.7 (≤ 3 in 10 sentences) |
| Check | passed | 80% |

A mistake is "on the unit's grammar" when its point is one of the unit's points, or its topic is. A step marked done
before scores were kept counts as reached. `unit_status` keeps `mastered` (the Check passed): the current unit still
moves on with it, so a learner isn't sent back to an older unit, and so do the learner's level (the current unit's, which
pitches Claude's German) and the card gate (§5). "Clear" is what finishes a unit for the level (its share on Today, the
course map, Progress, and the Prüfung suggested once every unit of the level is clear). Today shows a
quiet note when three or more units are started and not clear, pointing at the oldest one with a step that can be done
today (a unit missing only its words points at Review: words fill in there), and the plan's unit block goes there too.
Grammar's coverage is counted against what the grammar step shows (its core exercises and production tasks); More
practice only adds to what's done and right. Units whose Check was passed before Unit clear existed keep their standing
(`clear_kept`, once, `state.json` `unit_clear`): they count as clear, their meters still show the measure.

**Test out.** On a unit not yet clear: the Check, a short conversation (5-8 turns, the mission's first four goals) and a
short text (half the task's words), each scored as above; the talk needs at least five turns from the learner (one
whose feedback couldn't be written isn't a try: it is scored once *Get feedback again* writes it, unless a later
Test out talk was scored meanwhile), the text's Check again is feedback only (§6: a rewrite doesn't score the part, so
each opening of the text starts afresh, also in Tandem), and a
Check passed the usual way counts for the Check part. All three passed mark the unit clear (`tested_out`, with the
scores) and put its words into Review as known: a review state with a stability of 21-35 days, due on days spread
around that, never one of the day's new cards ("seeded"), nor a review sitting in Done today or a word known until its
first real review. A word already in learning or review keeps its own memory.

**Find my level.** For a learner who knows some German, so they don't start at A1, Unit 1 and test out of every unit
one by one (`#/de/placement`, `language/static/js/placement.js`; `placement_items` and `placement_result` in
`language/app/deutsch.py`). No Claude call: each level is 12 items from its units, 8 grammar exercises (held out of the
step where a point has some, never a free one) and 4 words, spread over the level's units in order, answered as a test
(no Hint, no English line under a gap, no key until the end; an answer typed and not checked is marked as it stands when the level is done, one left empty
counts as not known). It runs from A1; a level passes at 75% and the test goes on to the next, stopping at the first
level not passed. In that level the unit proposed is the first whose item was missed (with every level passed, C1's
first missed, else its last unit; a unit whose Check is passed gives way to the next). The result is kept
(`state.json` `placement`, the latest) and logged, so Tandem's teacher hears of it; the page says the level reached and
the unit in plain words and asks first (its start page offers the last proposal again until the course is there).
Only a yes moves the current unit there, as the teacher's `set_current_unit` does, and records `placed` (`{level, unit,
ts, reached}`). Nothing is marked learnt, no word is seeded as known and no Check is passed: the units before stay open,
and Test out is there for them. A unit passed (its Check or its Test out) moves the current unit on to the next unit
after it in course order that has steps and isn't passed, from `placed`'s unit when none is picked, and back to the first
open unit only when nothing after it is open: so a placed learner goes on from there, not back to A1, Unit 1, and so do
their level, Today and the course map (`current_unit`). Like the unit Check, Find my level is marked in the page and
the server takes the result it is sent (`placement_result` reads each item's right or wrong; the items' keys are in the
page). Today offers it while the learner is on the first unit with fewer than 100 cards and
hasn't taken it; the course map links it always.

When a unit's exercises run out, **More practice** has Claude generate fresh items on the same grammar point, using
the words you already know. They are checked the same way and kept, so they can be done again. Whatever Claude writes
as exercises (More practice, a rule's page, a cheat-sheet block's bank) is read once more before it is kept: a second
call reads each item against its key (a choice: exactly one option right) and corrects the key or drops the item; when
that read fails, the items are kept and each says *key not double-checked*.

**Grammar refresh** (`#/de/refresh`). Grammar learnt in a unit comes back after it, spaced. Each grammar point of a unit
whose Check is passed (or tested out of), and each point of the current unit whose step's exercises are all answered, has
a schedule in `state.json` (`refresh.pts`, `<unit>/<id>`: its rung, its due day): one answered right comes back after the
next gap of a ladder (1, 3, 7, 16, 35, then every 90 days), one missed starts the ladder again and is due tomorrow; a
point never asked here is due. Each day, the first time the page is opened, it makes the day's set without Claude and
keeps it for the day (`refresh.today`): one question for each of up to six points due, those "What trips you up" ranks
(§8) first, then the longest overdue, then those never asked, the one practised longest ago first. The question is one
of the point's own exercises (the unit's, all of them, and its rule's fresh set where there is one; never a free answer,
which is Claude's to mark), one not answered anywhere in the last 7 days where the point has another. It is practice:
marked one by one with the key shown, each answer recorded as the unit's exercises are (the mistakes under its point,
right ones too, and `answers.jsonl`, `where` "refresh" with its `point`; Claude's word that a wrong one is right
after all takes back the mistake it counted), its time counted as study. Today offers it as
one line while points are due and the day's set isn't done ("Grammar refresh: 6 questions", about 40 seconds a
question). The mixed reviews (one after every fourth unit of a level, twelve of the last four units' core exercises,
from the course map) stay as they were.

Grammar also has **cheat sheets**, a level's grammar on one printable page (`language/content/sheets/`). Next to the
levels sit **topic sheets** (`language/content/sheets/topics/`): each on a single subject across levels, written for the
course: connectors, verbs with prepositions, prepositions by case, topic word lists, and the phrases for the speaking and
writing parts of the exam (the Prüfung page links those two from its
Sprechen and Schreiben cards). A topic sheet's block links the course's grammar points where one fits; a block of
phrases or words links none. Each block on a sheet can be asked about (the tutor gets the block as context) or
practised on its own page: Claude writes a bank of exercises for that block (15 at first, more on request, at most
100), grounded in the block and its grammar points (or the block alone when it has none), done in runs that can be
reset, with every answer kept in the question's history and mistakes going to Review like any other. Its list of
questions names an order question by its words until it has been tried, never by its key.

## 3b. The Prüfung and practice tests

Each level ends in its **Prüfung** (`#/de/level/<L>`): a written test of 40 typed items (75% passes), the course's own
Lesen and Hören sets (`language/content/exams/<L>.json`, telc's Sprachbausteine as an extra; a Hören task is played
twice, or as often as its `plays` says, which is once where its instructions say "einmal", as in the exam, the level's
guide saying the same: `language/tools/check_exams.py`), the speaking exam with Claude as examiner and partner, and the
exam's writing tasks. Each part keeps its best score (60% passes it, as at
Goethe); the level's exam is passed when all five are. A writing task counts at its first marking each time it is opened,
as in the exam: *Check again* after the feedback and the model answer is feedback only (`write.js` `firstMarking`).

**Practice tests** are real mock exams the learner adds: a telc Deutsch B1 Übungstest from a book, a Goethe Modellsatz,
typed up as one JSON file in the format of `language/docs/TESTS.md` (checked by `language/app/testpacks.py`, which the
upload runs too). They are not part of the repository: copyrighted papers never enter it, and the learner's own
material stays theirs.

- **Where they live.** One file per test, `<id>.json`, in `$ESZETT_TESTS` or `~/.config/eszett/tests/`
  (beside `azure.env`), shared by every profile and written atomically; a deleted test moves to `.trash/` there. An id
  from a request is never a path: it must be a format id and resolve inside that folder (`language/app/testbank.py`). Each profile
  keeps its attempts in `tests/<id>.json` in its progress folder: every finished part (when, score, right of total and
  the answers for a choice part, the text's or conversation's id for writing and speaking) and the best per part.
- **Practice tests** (`#/de/tests`, linked from each Prüfung page's *Practice tests* card): upload one or more files
  (each file's result is shown: added, replaced, or the check's problems, one per line, so the file can be fixed), the
  tests by level with each part's best score, delete, and a fold with the format's documentation and the example file.
- **A test** (`#/de/tests/<id>`): its parts, each with Start, its minutes, the best score and past attempts.
- **Lesen, Sprachbausteine, Hören** (`#/de/tests/<id>/<part>`): `language/static/js/tests.js`, in the manner of the course's sets
  (`language/static/js/exam.js`, whose Hören playback it shares): timed, task by task, the exam's own numbers; a shared pool shown once
  (headings as a list, adverts as small cards) with which questions took which option; a gapped text's gaps as boxes
  filled by the answers, each going to its question. Letters a-z answer the question in focus. The page gets the
  questions without their key; the server marks the answers when the part is finished, and the results show each
  question's answer, the right one and why. A past attempt opens marked again.
- **Schreiben** opens the writing page with the test's task (`#/de/write?test=<id>&part=<part>`), timed; Claude marks
  it on the four criteria and their share is the score. **Sprechen** opens the voice exam
  (`#/de/speak?mode=exam&level=<L>&test=<id>&part=<part>`): the server writes the examiner's and partner's script from
  the test's Teile (the examiner announces each; the partner gets to know the learner, presents and discusses with the
  `partner` material, or plans with them, by what each Teil asks), one goal per Teil, and the learner's sheet.
- Every finished part also counts for its level's Prüfung (the best kept), and while a part runs the tutor is in exam
  mode.

## 4. Voice mode: speaking with Claude

The core of the hub. It runs entirely on your Mac apart from Claude itself.

```
mic ─▶ Web Audio (16 kHz mono, echo cancellation) ─▶ voice activity detection (end of turn)
    ─▶ POST /api/de/voice/hear (PCM) ─▶ Whisper large-v3-turbo on MLX (on-device, ~0.5 s) ─▶ your words
    ─▶ the session's Claude process (stream-json, no tools) ─▶ <say>…</say><fix>…</fix><en>…</en>
    ─▶ sentences spoken as they arrive (Azure neural voice, else the Mac's voice) ─▶ mic again
```

- **Hearing:** OpenAI's Whisper (large-v3-turbo) running on the Mac's GPU through MLX. It's private, accurate on
  learner German, and needs no API key. It runs in its own Python environment (`language/.voice/`, set up from the app with one
  click, ~1.6 GB), as a long-lived worker so the model is loaded once. Whisper is told to transcribe verbatim, so your
  mistakes are kept, not tidied up.
- **Turn taking:** *Hands-free* (it detects when you stop talking. The pause it waits for is longer at A1, because
  beginners pause mid-sentence) or *Push to talk* (hold Space). Claude's voice is muted while you speak, and
  pressing Space interrupts it.
- **Heard early (hands-free): built, switched off** (`HEAR_EARLY` in `static/js/speak.js`; every clip is heard whole,
  after the pause). Why: the rule below sees speech in the pause only when it rises above the room's level, and in a
  room within about 20 dB of the voice (a fan, a hum) a soft afterthought stays under it while Whisper still writes
  it from the whole clip. In a re-check "… mit Milch. Bitte." went on as "… mit Milch." in 48 of 662 pairs (none with
  the voice 24 dB or more over the room), in 6 more when the room fell quiet while the afterthought was said, and in
  2 a quiet speaker's first word was dropped. Before it is switched on: cut an early copy only when the turn's speech
  stood 25-30 dB over the room, measured on a high-passed signal (a low hum masks most); at the turn's end hold the
  loudest stretch since the cut against the room as it ended; and let an empty early transcript stand while a heard
  turn is in view (heard again whole, a cough then sends that turn later when Whisper is slow). As built: Whisper
  doesn't wait for that pause to end. Once the microphone has been back at the
  room's own level for 300 ms, the turn so far goes to Whisper as an *early copy* (`static/js/mic.js` onPause), and the
  pause runs on as before. The room's level is the quietest 170 ms heard since the microphone began listening (before
  the turn and in it; kept while it is off for under a second, as when the learner goes on at once after a heard turn
  shows), and every 170 ms stretch of the pause is held against it (within 1.25×), not against the turn's own quieter
  moments. If the
  pause ends with every stretch since the cut at the room's level, that copy holds the whole turn but its closing
  quiet, and its transcript is the turn's: Whisper's time (0.3-0.5 s) is spent inside the pause. Otherwise (anything
  above the room after the cut, no room heard before the turn, or the copy failed or came back empty) the whole clip is
  heard, as it always was. What can still differ: Whisper reads a clip without its closing quiet a little differently
  now and then (1 to 3 turns in 100 in tests, better as often as worse: "Nein, danke." for "Mein Danke.", "Brot" for
  "Boot", but "super" for "Suppe"), and the
  microphone, back about 0.35 s sooner, catches a little more of a turn begun at once. Speech in the pause that never
  rises above 1.25× the room's level over 170 ms (about 2.5 dB under the room's own noise) isn't seen. None past 15 s
  of clip: Whisper takes longer on long clips (0.6 s at 25 s, 1-3 s past 50 s), and a copy let go when the learner
  went on could then still be running when the turn ends. The worker hears one clip at a time (`STT` in
  `language/app/voice.py`): an early copy is sent only when the worker is free, else held, and the page's next clip
  takes the place of one still held; one already being heard is let finish, so a clip that comes meanwhile (the
  turn's whole clip, a drill take or *Say it again* from another window) can wait for the rest of that one pass, half
  a second at most. Not in exams (their turns go as heard, graded, with no preview to put a different reading right),
  a Thema talk, push to talk or the drills.
- **Speaking back:** Claude replies in tagged parts: `<say>` is spoken and shown, `<fix>` is a gentle correction of
  what you just said, and `<en>` is the translation, hidden until you click. Speaking starts at the first full
  sentence, so the reply begins within a second or two; the last sentence goes once its `</say>` is in, not after the
  tags that follow it (the microphone still opens only when the reply is done and nothing is playing). The voice and
  speed (0.6×-1.15×) can be chosen. With an Azure
  Speech key (`~/.config/eszett/azure.env`) every clip is an Azure neural voice first (`language/app/tts.py`,
  cached on disk, with a monthly guard under the free tier, over kept HTTPS connections, through the system's proxy when one is set: a clip skips the lookup and
  handshakes; one that fails before its answer begins, or gives none within 5 s, is let go and the clip asked for on
  a new one without pausing Azure, and one idle for 100 s, the Mac's sleep counted, isn't used again); without one,
  or when a clip fails, the text is too long
  for one clip or the month's allowance is used up, the Mac's German voice speaks it (`speechSynthesis`). Settings can
  choose the Mac's voice always. Of those, the premium macOS voices (Anna, Petra, Markus) sound best; the app says how
  to add them.
- **Corrections:** *After the session* (default: Claude only recasts naturally while you talk, and the debrief lists
  everything) or *As we go* (a short fix under your line each turn).
- **Session types:**
  - *Unit mission*: the unit's role-play with its goals, the middle of the unit's Speak step (below).
  - *Free conversation*: a topic you or Claude picks, kept at your level plus a little.
  - *Role-play*: everyday scenarios from Café bestellen to Wohnungsbesichtigung, Arztbesuch, Bewerbungsgespräch and
    Reklamation.
  - *Shadowing*: Claude says a sentence, you repeat it, and the transcript is compared word by word.
  - *Exam (A1-C1)*: the level's Goethe Sprechen, part by part (at B1-C1 a presentation and a discussion), timed,
    with an examiner persona and an exam partner. A practice test's Sprechen (§3b) runs the same way from the test's
    own Teile.
- **Goals:** A conversation has goals, each one act the learner does ("Say what hurts", "Ask when you can come"),
  never two joined by "and" or "then". A unit's mission has 5-8 of them (`speak.goals`), and all of them are in the
  conversation as written; the planner adds each goal's *check* and at most one optional extra. The check is one plain
  sentence said to the learner about what counts ("You say which day suits you."): it shows under the goal in focus,
  and under any other open goal once it's clicked. Claude ticks goals off live. The pass rule is the same everywhere
  (`goals_needed` in `language/app/deutsch.py`): of `n` required goals, `n − max(1, n // 4)` met, so 3 of 4, 4 of 5, 6 of 7, 6 of
  8. It marks the unit's Speak step done and is the goals' part of the speaking score (§3). While a required goal is
  open the partner doesn't close the scene or say goodbye, however finished it feels: it keeps the scene open in role
  ("Sonst noch etwas?", or what's missing brought up as the role would) and waits. Only an exam ends by its script.
- **Heard, before it's sent:** What Whisper heard stays in view for a moment (2.5 s) before it goes to the partner:
  *Redo* says it again, *Edit* puts it in the text box to put right, *Send* (Enter) sends it now. A mishearing is then
  not answered as the learner's German. Not in an exam, whose turns go as they are heard, nor in a guided dialogue,
  where the wait slowed each short turn down: there the words go to the partner as soon as they are heard. Talking on adds to the turn
  and starts the 2.5 s again; a sound that adds nothing (too short to be a turn, or no words in it) lets the countdown
  go on from where it stopped, at least 1 s, and the bar shows the time really left.
- **Help with a line:** Under the partner's latest line: *Again*, *Slower* (0.65×), *English* (the translation) and
  *Hint* (what counts for the open goal, with a phrase for it from the mission's lines). They are the page's own: the
  partner hears nothing of them and they count against nothing. The review's writer sees a turn answered after the
  English or a Hint marked (`_how_mark`): a goal met by reading out the hint's phrase is met, and its summary says so.
- **Hide text** (a switch under the answer box, kept per profile, off at first): for listening, the partner's line is
  said and its text shows only once the learner has answered it, or when they tap *Show the text*, which is help on
  that line like its English (`help.text` in the turn's `how`).
- **Typed turns:** A turn can be typed instead of said (the box under the microphone), and must be where speech
  recognition isn't set up. Where it is, a conversation counts as speaking (the unit's Speak step and score, a Test
  out's speaking part, a Prüfung's or practice test's Sprechen, the speaking evidence) only when at most a third of
  the learner's words were typed (`TYPED_MAX`, counted in words: a typed turn's all, a turn heard and then edited its
  words beyond those heard, `said_words`, which the page sends with every edited turn; a said turn, and a turn from
  before turns said how they were made, none). So a typed sentence sent as an edit of a heard "Ja" is typed, and so is a
  typed Thema talk, while one word put right isn't. One over that still gets its whole feedback and its mistake cards,
  but its page says plainly that more than a third was typed (the words) and it doesn't count for speaking, and
  nothing of it is booked as speaking (`mostly_typed` on the record). One too short for a review isn't judged (it
  counts for nothing anyway). Without speech recognition, or when the page couldn't open the microphone, typing
  counts.
- **Leaving:** A conversation ends when its page goes, without feedback. Once the learner has said something, leaving
  it by the sidebar, a link or the back key asks first, in the words Tandem's role-play card uses ("A conversation ends
  when you leave it. End it first (End & feedback)."): *Leave* goes on, *Cancel* stays (`speak.js onNav`, where the
  browser lets a navigation wait: the Navigation API). In Tandem the panel keeps a live page itself (AGENTIC.md).
- **Rescue phrases:** What a learner says when they're lost, honoured by the partner in role: "Noch einmal, bitte.",
  "Langsamer, bitte.", "Wie bitte?", "Ich verstehe das nicht.", "Was bedeutet …?", "Wie sagt man … auf Deutsch?",
  "Einen Moment, bitte."; from B1 also "Können Sie das bitte anders erklären?", "Mir fällt das Wort nicht ein." and
  "Ich meine …" (`RESCUE`, `RESCUE_B1` in `language/app/deutsch.py`, the same list the Speak step drills). Asked to repeat or slow
  down, or told it wasn't understood, the partner says its last line again, shorter and simpler; asked what a word
  means, it explains it in simple German (the `<en>` line carries the English); asked how to say something, it gives
  the German. None of it ends the scene or counts against the learner.
- **Misheard turns:** Speech recognition mishears. A turn that makes no sense in the scene (at the doctor's: "Ich bin
  ein Kind") isn't built on: the partner asks back briefly, in role ("Wie bitte?", "Sie sind …?"). At A1 and A2 it
  asks one question a turn.
- **Debrief** (structured JSON from Claude, kept with the transcript):
  - your errors as *you said / better / why / grammar topic*
  - three words or phrases that would have raised the level
  - fluency: words per minute, average utterance length, how much English you used
  - an estimated CEFR band for speaking, with the reason
  - one thing to focus on next time

  Errors and useful phrases become review cards with one click (or automatically, a setting). Feedback that couldn't
  be written (Claude failed: `debrief_error`; or the app closed while it was being written: the record is kept as
  cut off, `DEBRIEF_CUT`, until the review is in) leaves the conversation kept, and its page offers *Get feedback again*
  (`POST session/<sid>/review`, `_do_review_again`): the same review from the saved record (its turns, goals and
  beats), then all a first one does (the step, the cards, the evidence, a Test out's part, a Prüfung's Sprechen).
- **Say it again:** On the debrief each error's better sentence is said aloud, twice: once with it in view, once from
  memory (*Peek* shows it). What Whisper heard is checked on this Mac against the sentence (`language/static/js/saycheck.js`: the same
  words, capitals and punctuation aside; from six words on, all but about one in seven, since Whisper mishears a
  short word now and then), and *It misheard me* passes a take that was right. The stage is kept on the error
  (`resaid`: 1, then 2; `POST session/<sid>/resaid` keeps the higher), and the conversation's row in the list says how
  many are still to say (`resay`).
- **Not what I said:** An error that is Whisper's and not the learner's is dropped (`dropped` on the error,
  `POST session/<sid>/error-drop`; `undo` takes it back). A dropped error counts nowhere: not in the row's count of
  errors, not in the unit's speaking score, not in a Test out's speaking part (scored again when the conversation is
  its latest try). Its mistake card goes too, when it is this conversation's own and was never reviewed, and so does
  the count it added to the weakness (the receipt of it is kept on the error as `counted`; a conversation debriefed
  before receipts were kept leaves its count). Undo puts the card and the count back.

**The unit's Speak step.** The mission sits between spoken drills, all checked on this Mac against sentences that
are known (Whisper's transcript against the text; no call to Claude):

| When | Drill | What you say |
| --- | --- | --- |
| before | Your lines (`lines`) | the mission's lines (`speak.lines`: 6-10 sentences the learner will need in the scene, each a complete sentence; one with a `frame`, "Mir tut … weh.", is one way to fill an open pattern) |
| before | Rescue phrases (`rescue`) | the phrases above |
| before | Say it in German (`say`) | 8 sentences from the unit's grammar exercises (translations, transformations, gaps, word order), produced aloud; a unit with next to none says its words' example sentences |
| before | Speak the dialogue (`dialogue`) | the unit's dialogue, aloud |
| | Guided dialogue | the mission's scene with help: Claude plays the other person live from a plan of beats and, on each of the learner's turns, shows the task, the English guide or the German model (their choice, with More help per turn); speak or type; a review of every turn at the end ([DIALOGUES.md](DIALOGUES.md)) |
| | The mission | the conversation, as above |
| after | Say it again | the conversation's corrected sentences, on its debrief |
| after | Short talk (`talk`) | a prompt answered freely in timed takes. Nothing is right or wrong: each take is measured (seconds spoken, words, words per minute, pauses of 0.7 s or more, the longest pause) |

What was done is kept per unit and drill in `speak-drills.json`: `{ts, runs, last}`, `last` being the latest result
as the page sent it (`{n, ok, misheard}` for the four drills on sentences; `{prompt, takes}` for the short talk, which
also keeps a `log` of its last 10 results, oldest first, so a talk can be read against the ones before it). The unit's
payload carries it (`speak_drills`), and `POST unit/<id>/speak-drill {kind, result}` adds to it. The drills are
practice: the step is marked done, and the unit's speaking score made, by the mission alone. A guided dialogue is kept with the speaking sessions (mode `guided`, with its help level and
beats) and listed on its own card; it counts towards neither.

## 5. Spaced repetition (FSRS)

One queue for every kind of card:

| Card | Front | You answer |
| --- | --- | --- |
| Word | English + hint (noun: with der, die or das; verb…) | the German, typed, a noun with its article (its plural is shown after the answer, never asked) |
| Word in a sentence (a word known, 3+ weeks, of a level behind yours, in turn) | the English, and a German sentence of a later level with a gap | the word in the form the sentence needs |
| Phrase | an English situation ("ask for the bill") | the German phrase |
| Mistake, or a phrase the card editor rewrote | say it in German, fill the gap, or correct this sentence | the German, checked against every accepted answer |

Typed answers are checked leniently where it doesn't matter and strictly where it does:
- *ae/oe/ue/ss* are accepted for *ä/ö/ü/ß*, with a reminder.
- Punctuation is ignored.
- A wrong article is marked wrong and shown, because that is the point of a noun's card.

With speech recognition set up, any card can be answered aloud (*Say it*, or Space while the answer box is empty): what
Whisper hears is checked like a typed answer. A mistake card from a conversation (`src` "speaking <sid>") opens that
way round: it was made aloud, so it is put right aloud, with the answer box behind *Type instead* (chosen once, it
stays for the session) and there at once when the microphone can't be used.

The grade comes from the result (wrong is Again, slow or with a hint is Hard, otherwise Good, very fast is Easy), and
FSRS-5 schedules the next review. Reviews are capped per day (`daily_reviews`, default 50; *Review … more* goes past
it), the cards closest to being forgotten first; the rest wait for the next days. A session asks 60 at most: when cards
are still due after one (a limit above 60, or none), its end says how many and offers *Review the next …*, never that
the reviews are done.

**Review ahead.** With nothing due and nothing held by the limit, Review offers *Review 10 ahead*: review cards due on
a later day (from the next local midnight), at most 20% of their gap early (`due - now <= 0.2 × (due - last)`), due
within 3 days and last answered a day or more ago, closest to being forgotten first, 10 at a time (`ahead` in
`language/app/deutsch.py`, `review?ahead=1`; the end of a batch offers the next and says how many cards moved later). Cards in their
learning steps never go early, and a card due later today is today's review, not ahead. FSRS schedules an early answer
from the real time since the last one, so it gains less stability (the day or more keeps it on the recall formula, so
even Hard never lowers it), but the card still moves later and the coming days get lighter. Answered ahead (due on a
later day, decided by the server when it's graded) it isn't today's limit's count (`st["reviewed"]`), `reviews.jsonl`
marks it `"ahead": true`, and Today counts it as a review card answered, once.

**The load governor.** New cards are budgeted per day, so the reviews stay manageable (`new_budget` in `language/app/deutsch.py`):

- *The forecast.* `srs.forecast` says how many cards Review asks on each of the next 14 days, today first with
  everything overdue, as Review will: a day's review cards up to the cap (today: what's left of today's cap), the rest
  waiting for the next day (counted once, on the day it asks them, and reported as waiting), and cards in their learning
  steps on the day they're due, on top (Review asks them first, whatever is left of the cap). Today's bar is the whole
  of today, so it can hold cards not due yet; its tooltip says how many come due later today. With the card editor
  failing, a pending mistake Review asks as it is counts as a review card.
- *Today's budget.* Up to `daily_new` new words a day (default 15; Settings: 5, 10, 15, 20 or 30, and any other value
  set before shows too). Fewer when the next
  three days (where today's new cards first come back: Hard in a day, Good in three) leave less room: the budget is
  `daily_reviews` minus the busiest of those days, as forecast without today's new cards, so learning more today doesn't
  push them over the cap. With no review limit there's no room to keep: the budget is `daily_new`. With `daily_new`
  at 0 (the server takes 0 to 100) new words are off, and Today and the unit say it's the learner's setting.
- *How a word is learnt.* In a unit's Words step, a word bank pack and the teacher's words card alike (`common.js
  wordRounds`): a group of words, 15 by default (the setting `word_group`, "New words at a time": Settings offers 5 to 30,
  the server takes 5 to 100; a longer batch goes in even groups of that many at most), is met one at a time (heard, with an example), then each is typed from its English in
  shuffled rounds until it has been right 3 times. A miss takes one right answer back, never resets the count and is
  typed once correctly before going on (only the first answer to an asking counts); the
  same word never comes twice running, and when one word is left a learnt one is asked in between, so its last answer
  is recalled and not copied. A word is saved once it gets there (in a unit or a pack: every 5 words, at the batch's
  end and as the page closes, so a reload loses none, and the server takes a word once; a batch under way is kept in
  the browser for that page and learner, and started again the same day it goes on where it was: a word tried, or in a
  group whose practice had begun, is not met again, and a word only shown before the reload is shown again; its end
  counts every word the batch learnt that day, those saved before a reload too).
  Its first answer sets its first review: missed is Again, right is Good. Never Easy: a word typed minutes after it was
  shown says little about whether it will last, and Easy would put its first review 16 days out (Good: 3).
- *What counts.* New vocabulary: a unit's Words step, a word bank pack, and words and phrases the learner adds (the word
  popup, a reader's glossary, a Playground words card, a debrief's phrase upgrades, the tutor's *Add to Review*). The
  learner's own mistakes (from a debrief or a text, once the card editor keeps them) don't use the words' budget, which
  would starve one or the other, but have an allowance of their own of `daily_new` a day; both share the room the
  forecast leaves. Mistakes start by themselves (kept by the card editor, released from the queue) and words only when
  the learner sits down to them, so with little room the mistakes would take all of it every day: they take at most
  half the room, the rest is the words'.
- *Earned words.* The next days stay full for a learner who reviews a lot (what's answered Again or Hard today is
  back tomorrow), so the forecast alone could keep new words shut for days. A learner who is through today's reviews
  (nothing due now but today's own new cards) may start `NEW_EARNED` (5) words whatever the forecast says; while
  reviews are still due, Today and the unit say that finishing them opens these (`after_reviews`). They are for words
  the learner starts: cards released from the queue keep to the forecast. A card counts on the day it starts: its `intro` when it waited in the queue, else its `added`, so
  older cards count as they are. A pending mistake Review asks as it is (the card editor failing) counts too.
- *Past the budget.* A Words session offers today's share of the unit's (or pack's) unseen words; the others wait, in
  order, and the plan goes on with the unit's next step ("the unit's words go on tomorrow", or "wait for room" when
  the next three days are at the cap with today's new cards in, so tomorrow has no room either). *Learn 5 anyway* is the
  learner's own call past it. A card added past the budget, or a kept mistake past its allowance, is made as `queued`
  (nothing is lost) and starts on a later day, oldest first, as the budget allows (when Today or Review opens, not the
  Playground; a word learnt in a Words session starts there and then). *Start now* on a queued card in *Your cards*
  (`#/de/review/cards`, reachable from Today, Review and Vocabulary, whose word row says a queued word starts later,
  whatever is due) starts it today, the learner's
  call past the budget. Undoing the editor's change to a new mistake sends it through the budget again. Today shows
  *new today N/budget* (*N (B in the budget)* when the learner started more than the forecast allows: the budget is
  what the forecast allows, not raised by what they started) and the next 14 days as bars of what Review asks against the cap (a day at the cap with more
  waiting in the warning colour), with why the budget is lower when it is.
- *The word bank* is offered on Today while today's budget has room and the current unit's words are learnt; it is no
  longer hidden because reviews are waiting.

**Leeches.** A card forgotten again after 3 lapses (FSRS's lapse count: Again on a card in review) is set aside when
it's graded: suspended, with `leech` set, at that moment and never by a pass over old cards. Review says so, and points
to what's behind it instead of looping: the explainer cards and grammar point its topic is surely about (the explainer
index), or, for a word, the unit or word bank pack it came from. *Keep it in my reviews* there, and *Bring back* in
the *Set aside* list of *Your cards* (`#/de/review/cards`, also in its card list and under Review when nothing is due),
undo it; Today's *N set aside* and Vocabulary's *bring it back* link there. A card brought back is set aside again only
after two more lapses.

**Known for good.** A word never forgotten whose next review is 100 days or more away leaves Review on that answer
(`srs.retires`): a word card (phrases have no signal outside Review that could bring one back; mistakes keep their own
rule), no lapse and never brought back from *Set aside*, answered Good or Easy (Hard is slow or misspelt), stability
`RETIRE_DAYS` (100) or more after the answer (the next gap FSRS sets, before the spread moves it), and the answer came
`RETIRE_UNSEEN` (21) days or more after the one before (a real recall: no word leaves after two Easy answers 16 days apart, and it guards hand-edited cards), as the word's third answer or a later one (`RETIRE_ANSWERS`: one right answer on a word left overdue for weeks earns a large stability, and a learner behind would see their backlog leave after two answers). A word answered Good every time leaves at its fourth or fifth answer, about two to five months after it was met. Never on a word's
first real answer after Test out seeded it (`_seed_only`: its stability is the seeding's, which no answer earned, and a
break or the daily limit can leave it unasked for three weeks), so the earliest a tested-out word leaves is its second
answer. Not on *I was right (typo)* or *It misheard me* (`override`: the page marked that answer wrong), nor on an answer
inside a sentence, and never for a card the learner kept (`kept`). The card stays as it was, `state` "review" and its memory, with `suspended` and `retired`
(`kept_out` in `language/app/deutsch.py`): Review, the forecast and the load leave it out; the words known, a unit's words
held, Unit clear and the plan keep counting it. A word set aside or suspended by hand counts in none of them, and
Vocabulary's *Already in Review* leaves out all three. The answer that retires a word says so when Review can tell beforehand
(GET review serves `retire_on`, the grades that would), with *Keep it in my reviews* (`keep`); a toast says it otherwise.
Each retirement is a line in `editor.jsonl` (with Undo), and the card carries that line's change id (`out_change`), so a
line whose change never reached `cards.json` is not listed. The words that already met the rule when it came left once, on
the first request that shows the queue (`retire_at_rest`, which takes a card's last answer only from a line of
`reviews.jsonl` written at the card's `last`, and for a word Test out seeded only a line after its seeding; `state.json`
`card_retire`; an `upkeep` line in the log, which Tandem's
teacher reads as the app's, not the learner's work). *Your cards* has the fold *Known
for good* (Bring back) and *Changed in the background* (every change made without the learner, with Undo; the editor's
rewrites of new cards on request). Pages never promise a lighter day: under the daily limit the reviews stay where the limit holds them, and what
leaving buys is room for new words. A simulation with the app's scheduler (`language/tools/sim_reviews.py`, a quick
learner, 15 new words a day, 3 seeds) puts month 18 at 60 reviews a day against 71 with no limit, and at 9.9 new
words a day against 8.1 under the limit of 50; a slower learner at 94 against 111. (The rule was nine months at
first, `RETIRE_DAYS` 265: that saved 0 to 3 reviews a day, since FSRS asks such words rarely anyway.) The load is
still set mostly by the new words a day.

A word comes back (`_return`, one path for every signal, `returned` {ts, why, was, where} on its face until its next answer):
missed in a unit Check or a level test (an item of topic *Wortschatz*, whose key is the word itself), in Vocabulary (the
word or its article wrong outright: not a slip, a missing article, the plural or another word for the same English; the
one change Vocabulary makes to a review card) or in a Words session (graded Again; other grades leave it be); looked up in
a text, added again, or named by writing feedback or a debrief (an error's optional `word`, matched by
`word_card_id`: a form with a capital and no article names a noun before the lower-case key, *Essen* das Essen and *essen*
the verb; a lower-case form never names a noun by its bare form; each half of "der Lehrer / die Lehrerin" and an entry
without its "(Pl.)" count; only ever one card, none when two could be meant); the card it was practised in missed; or
*Bring back* (then `kept`). It comes back due now, first among the review cards, with its memory
untouched, so a wrong tie costs nothing and Review's own answer decides by today's rules: wrong is a real lapse (and
*I was right (typo)* is there, which a Check doesn't have), right makes it known for good again at once (no three weeks)
when it had left as known for good (`returned.was` "retired"); a word back from a phrase card it was practised in
(`was` "folded") waits the three weeks like any other. The card's face says why it is back, and adds "Your answer here
decides whether it leaves again" only when an answer now could (`retire_on`).
A mistake card has its own rule: right three times in a row, its stability a week or more, it leaves Review (`retired`,
a line in `editor.jsonl` with Undo). Made again (`_mistake_again`: in a text, a debrief, the Playground or a cheat
sheet's practice), it comes back as a word does, due now with its memory and its right answers in a row kept, so a right
answer back takes it out again; one merged into another card brings that card back; one the card editor dropped stays
dropped (no real mistake, it judged); one in Review is left as it is. Its face says "you made it again in your writing".
A conversation's error dropped as misheard sends the card it brought back out again as it was, while not answered since.
A card that left Review while a page held it is refused when graded (409, `gone`). Undo of a word's change that has
reversed itself already is refused, and the list says *back in your reviews*, or *left Review again since* when a later
change took it out once more (that change has the Undo).

*Undo* and *Bring back* differ. **Undo** (on *Changed in the background*) gives a word back as it was before the rule
took it: its own next review and memory (frozen while it was out), not due now, no "back in Review" on its face, not
kept; and one mark that stops the same rule taking it again by itself: after a fold, `unfolded` (as when its phrase card's
answers gave it back: never folded again); after known for good, `retire_undone`, which keeps the daily sweep and the
migration off it, while a real answer in Review may still make it known for good, saying so, with *Keep it in my
reviews*. **Bring back** (under *Known for good*, or on the word's row in *All cards*) puts it in today's reviews and
keeps it there for good (`kept`). The buttons' titles say so, and so does the line above the list. After either, the
focus goes to the row that took the acted-on row's place in the same list, else the list's title.

**The daily tidy-up.** Once a day, while the learner is away, the cards are tidied (`language/app/upkeep.py`): a Learner
Mind job (kind `cards`, ref `upkeep`, queued by `mind.py`'s `_schedule` when `upkeep.due`), so one process runs it, the
queue survives a restart and a failure waits as the Mind's jobs do. Away means 15 minutes (the gap between two sittings)
with no request to the app of any kind (`last_request`, from the app's start, so a Review page opened and not yet
answered counts; and `<progress>/.active`, touched by every copy of the app at most once a minute, so the Mac app and
`./run.sh` on one progress folder see each other's learner) and no answer in `reviews.jsonl`; it is checked again before each step and each call to Claude, and a
run that finds the learner back stops and goes on from that step the next time they're away, with what is left of the
day's limits (`state.json` `card_upkeep`: the day, the steps done, its counts, the sentence calls, `stopped`, `error`). A
run spends at most 4 minutes on Claude (then the next waits 10). Only the sentences step calls Claude; the merges and
folds are decided by the code alone. In order:
1. *Unfold*: a word practised inside a card that has left Review (gone, set aside, parked, merged) comes back, its
   memory as it was (also on every request that shows the queue).
2. *Retire*: words that meet the known-for-good rule as they stand and that an answer didn't take out (`retire_at_rest`,
   never on an overruled answer, `reviews.jsonl` `override`, an answer inside a sentence, a seeded word's first answer,
   nor a word back and not answered since).
3. *Merge*, with no call to Claude: mistake cards in review, or phrase cards in review (a phrase is never merged with a
   mistake, which retires after three right answers and would take the phrase out with it), settled (no learning step,
   no lapse not yet stable three weeks again), that are one exercise by their German (`upkeep.same_exercise`: one German
   sentence answers both, the same answer or a gap filled into the other's answer; two gap cards only with the same
   prompt, the gap in the same place, a space or a full stop more aside; cards of two tasks never, since they ask
   different things of one sentence: "Ich ___ der Frau." the verb, "Ich danke die Frau." the dative, and putting
   a wrong sentence right asks less than translating the whole of it). The one with more answers stays (then the older); the others of its exercise
   are merged into it, which is asked on the earlier date and accepts their answers (same task; a gap's only on its own
   prompt). A card other cards were merged into, now or on an earlier day, is never merged away, and a merged card is
   never merged into: no chains. Undo of a merge is exact in any order (`DeutschAPI._rebuild_into`): the card that
   stayed becomes what the merges still standing make it, in their order (its own answers plus theirs; its own date as
   of its last answer, or the earlier date of a card merged after that answer), so after every Undo it is as it was
   (an answer since is its own memory and keeps its date); the merged card comes back with its right answers in a row,
   and `kept`, so no tidy-up merges it again. The merged card carries its line's change id (`merge_change`): a line a
   run wrote but never saved is not listed and its Undo is refused. A merged card has its own *Undo* in the card list
   (`cards/undo` with its id, found in the whole of `editor.jsonl`), however long ago the merge was. A gap card answered
   right with an answer it gained shows the sentence filled with that answer, not another word under *Richtig!*.
   A word practised inside a card merged away (`upkeep._refold`) is practised inside the card that stays when that
   card passes the fold's own tests for it, else it is given back on its own date and memory, as an Undo of the fold
   gives it (not due today, no "back in Review"; counted in the day's `unfolded`). The merge's line keeps each such
   word as it was (`folds`), so the merge's Undo folds it back into the card it was in, while it is still as the merge
   left it.
4. *Fold*: a verb, adjective or adverb known (stable three weeks), never forgotten and not kept, whose own next review is within
   30 days (`FOLD_DUE_DAYS`: a fold of a word not due for months saves nothing) and that is not a Test-out word nobody
   has answered since (`_seed_only`), is practised inside a phrase card
   (`suspended`, `folded_into`, `folded`; its memory frozen) when that card is a *say it in German* in review with no
   partner of the same exercise still in Review (a merge could take it away from under the word), asked at least as often (stability no higher), every accepted answer holds a one-token form of the word and its English one of
   the word's meanings (`sentences.word_forms`, `find`, `gloss_in`: a verb, adjective or adverb only in lower case, a noun
   only with its capital, no bare verb stem, no part of a hyphenated word, no verb in a clause that ends in a separable
   prefix or whose clause has a separable prefix before a comparison, a subordinate clause or a preposition, no
   gehen/geben/tun/handeln/stehen/kommen beside "es", no answer with a slot left open or of three words or fewer: set
   phrases). Nouns never fold (their card asks the article); mistake cards never host (they retire after three right
   answers). The word comes back when the host is missed, answered right without the word (`given`, *I think mine is
   right too*), leaves Review, or with Undo or *Bring back*. After the host's own answers brought it back (missed, or
   right without it), or an Undo of the fold, `unfolded` is on the word and it never folds again, so the learner's
   answers and choices aren't overruled every day. Vocabulary counts such a word as it counts one known for good
   (strong, unless missed there since it left).
5. *Sentences*: for the words asked inside sentences (below) with fewer than 2 of the course's own and with a form a gap
   can ask (not a two-word verb such as *Rad fahren* nor a plural-only noun such as *die Eltern*, which no sentence can
   ever pass), Claude writes 3 each
   (15 words a call, 2 calls a day, the day's second call never with a word its first sent, each word tried twice per
   level at most), with the card editor's model, Sonnet,
   not the Background model (the German is put in front of a learner who can't judge it yet). Only sentences that pass
   the same check as the course's are kept, plus one of their own: every other word a course word up to that level, a
   function word or a name from the prompt's list, but 2 (1 in a sentence under 8 words). Kept in
   `generated/sentences.json` with their level, the newest 6 a word. Only the ones written at the learner's level now
   count towards the 2, so as the learner moves on a word gets sentences of the new level (asked first: the highest
   level first). Letters with accents (é, è, à…) are letters, so *das Café* is one token.

At most 20 merges and 20 folds a day. Each call to Claude is counted in `state.json` before it is made, and each step's
counts are saved with the cards, so a run stopped or killed midway neither goes over the day's limits nor counts twice;
an answer from Claude the code can't use is the day's error, like a failed call. A change logged and then made again
(the run was stopped between the log line and the cards) is listed once. Each change is a line in `editor.jsonl` (`merge`, `fold` with `into`, `retired`)
with the card as it was: *Changed in the background* on *Your cards* lists it with Undo, under a line saying what the
last day's tidy-up did (or that Claude failed, and it tries again tomorrow). A run that changed something writes an `upkeep` log line (Tandem's teacher reads it as the
app's work), and `look_up review` tells the teacher the last day's changes. Review's tile *Words in review* leaves out
the words known for good and those practised inside a phrase card (and those set aside or suspended); the line under the tiles names both counts, with
the link to *Your cards*.

**Words asked in sentences.** Cards grow with the learner's level (`sentences.py`, setting *Old words asked in
sentences*, `evolve_cards`, on by default). A word card known (stable three weeks, `MATURE_DAYS`), a noun,
verb, adjective or adverb in review, whose level is behind the learner's (`gate_level`), is asked in turn inside a German
sentence of a later level: the English large (`sentences.prompt_en`: its notes in brackets kept, such as "to live
(reside)" or "to go (on foot)", which tell it from another word with the same English, unless a note names the word's
own forms, as "to work (du arbeitest, er arbeitet)" does, or a separable verb's split form, as "(du fängst an)"; a later
part after ";" or a dash goes when it holds a form of the word or the gap's answer, as "to do; Das tut mir leid. = I'm
sorry." does; the first part, the meaning, always stays), the sentence with a gap, its English under it; they type the
word in the form the sentence needs. Answered, the gap of that sentence is filled in place (no second copy below, and
not the word's own example), so the answer stays short beside the Tandem chat. Same card, memory and grades; one round is its sentences (at most 3) and then the word alone,
`slot = reps % (n + 1)`, so a noun's article is still asked once a round and no sentence comes twice running. A lapse
puts the card in its learning steps, where the word is asked alone again; so does a word back in Review (`returned`),
and the answer that would make a word known for good is always the word alone (GET review never serves `ask` with
`retire_on`, and POST review never retires on `as: "sentence"`). The sentences:
- *The course's own first*, of a level after the word's up to the learner's, the highest first: each unit's word
  examples, text lines, speak lines and guided-dialogue models (not exercises or exam sets: they must stay unseen), only
  from units up to the furthest the learner has reached in course order (`reach`: a later unit's text isn't shown early,
  and its grammar isn't asked), and a word bank example only once its own word is learnt. Then Claude's (the tidy-up's
  step 5).
- *Checked* (`sentences.valid`), as the fold is: the word once, as one token (`find`: a verb, adjective or adverb only in
  lower case or first, a noun only with its capital, no bare verb stem, no part of a hyphenated word, no verb in a clause
  ending in a separable prefix, no adverb that ends its clause as a separable prefix would), no other form of it in the
  sentence, a noun's gap a singular (Review never asks the plural), no participle with an adjective's ending, 4 to 16
  words, no slot left open, an English line that holds one of the word's meanings (`gloss_in`: required, the only guard
  on the sense; and a sentence of 3 words or more, at least half as many as the German, not a gloss alone), never the
  word's own example.
- *Graded* as the word is: the gap's form (or the whole sentence) is right; the word with its article, or the right word
  in another form, is right too, with a note ("Right word. Here it needs: …"), and Good, not Hard: the word was recalled,
  and a form the course teaches later must not grade a word lower than asking it alone. Easy is under 5 s plus 0.15 s a
  character of the sentence (reading it first). Another course word for the same English typed in the gap (*lebe*
  where *wohnen* is asked, *fahren* for *gehen*, *kenne* for *wissen*) is not graded: the card asks again, saying it is
  after another word and its first letter, as Vocabulary does (or *I don't know* shows the answer); the server sends
  every such word and its forms with the sentence (`ask.others`, `sentences.others_for`, from the catalog's
  `by_gloss`, at most 10 words in the course; not an entry of several words by one of its words, such as "wie" of *nach
  wie vor*), so no list of pairs is kept by hand.
  *I was right (typo)* stays. *Not a good sentence* (after the answer)
  turns that sentence off for that word (`cards/sentence`, `off` in the cache), the grade unchanged; while the card is
  up the same button reads *Use it again* and takes it back. Claude's say *Sentence written by Claude*. A form written
  with ae/oe/ue/ss is Hard whether it is the gap's form or another, as on any card, so the right form is never graded
  below a wrong one. An adjective's gap in its bare comparative (*früher*) is asked only when the English asks for a
  comparative or after ein/kein/mein…, where -er is the plain ending; else the base form fits as well. `reviews.jsonl` keeps `as: "sentence"` and `sent` (the sentence's key).
- *The load*: a sentence changes no count; what it can change is the grades. A simulation with the app's scheduler
  (`language/tools/sim_reviews.py`, a quick learner, 15 new words a day, 3 seeds) puts it at month 18 at two reviews a
  day more with no limit (62 against 60) and half a new word a day fewer under the limit of 50 (9.3 against 9.9), if
  answers inside a sentence are Easy 25% of the time instead of a word's 40%; at 40% there is no difference. That is why
  a wrong form is Good and the Easy bar allows for reading.

**Levels on cards.** Every card has the CEFR level of what it practises (`level`, and `level_src`: where it came from).
A word has its unit's or pack's. A mistake or phrase gets it from its grammar point (the first unit teaching it), else
from the level Claude gives each error (debrief, writing feedback, the Playground's assessment, the card editor), else
from its topic (`topic_level`: only a sure lookup that names one point, never a loose match or a bare heading like
"Redemittel"; the lowest point its keyword may mean; a topic that also names only a kind of mistake, like spelling,
stays unknown unless it is A1 anyway). A card levelled by its topic alone with five or more reviews is never parked.
The learner works at `gate_level`, from real progress only: the highest of the current unit's level, any unit finished
(Check passed or tested out), and a level done or passed; answering in a later unit moves nothing. A mistake or phrase above it is *parked* (`state: "parked"`,
`parked_for`, `parked_from` keeps the state it had and its FSRS memory): Review, the forecast, the new-card budget and
the counts leave it out. It comes back by itself when they reach that level (a card with reviews to the state it had,
a new one through the budget; overdue ones spread over the next days under the daily limit), or with *Bring in now*
(due now, in today's reviews) in the *Parked for B1* folds of *Your cards* (then never parked
again); *Discard* deletes it. Words are never parked: the learner chose the unit or the pack. A card no source can
level stays in Review while a background job (`classify_async`, 40 cards a call, 10 minutes' wait after a failure)
asks Claude (a run that levels nothing waits 10 minutes too; a card sent twice with no answer isn't sent again); one it
finds later is parked. A new mistake of a later level is parked as soon as it is made, before the card editor; a card
that becomes a later level's before its first answer is parked on the next request; a parked card can't be graded. Old cards were levelled and parked once, on the first request
(`state.json` `card_levels`: what it did). The memory follows: a later level's mistake in their own speaking or writing
is only counted in `parked_mistakes`, never as a weakness (no `mistakes` entry, no evidence, no observation); the
maintainer's records mark such errors "later level, parked"; a Learner Mind gap whose topics are all a later level's
gets `parked_for` and stays out of every brief and the index until then (unless pinned); Today and Progress leave a
later level's points out of *what you get wrong*, while the Grammar page keeps them.

## 6. Writing

Tasks come from the units, plus free writing and exam tasks (B1: e-mails; B2: forum post plus a message; C1: a
discussion contribution plus a (semi-)formal e-mail). The
feedback (structured, from Claude) gives:
- Your text with each error marked, the correction and a one-line why.
- Scores on the Goethe criteria: task, coherence, vocabulary, structures. Each is scored 0 to 4 (4: fully meets the
  task's level; `WRITE_SCHEMA`), shown as four dots; a Prüfung's or a practice test's Schreiben scores their sum over 16.
- An estimated level.
- A model version at one level above yours.
- *Rewrite it*: you fix it yourself and get rechecked. A rewrite (`rewrite_of`) is feedback: it is no evidence of your
  writing level (the corrections and the model answer were to hand), nor for the Learner Mind, it doesn't score or
  replace Test out's text part (the page says so), and only corrections the text it rewrites didn't have (other wrong
  words) count as mistakes and become cards. A unit's task still counts for its unit. A Prüfung's task keeps its draft
  and its last marked text apart from the same task practised on the Write page, so its first marking is its own.

Errors become mistake cards, one for each wrong span and its correction (`mistake_id`: a span is short, "der", so the
same span put right another way is another mistake and another card; the first keeps the id of the span alone), from
the first twelve errors of a text (`MISTAKE_CARDS`). The feedback says what became of them (the record's `cards`): how
many became cards, came back into Review, already had a card, wait for a later level, were dropped by the card editor
before, are a capital letter only, are punctuation only, or came past the twelve; with the setting *Only in the
debrief*, that none did. A correction of capitals only makes no card on purpose: Review never marks capitals wrong (they
pass with a warning), so the card could never be failed; it still counts as a mistake of the kind *capitalisation*. Nor
does a correction of punctuation only, or of punctuation and capitals (`_review_key`), which Review doesn't mark wrong
either. The same error twice in one text is one card, and told once.

## 7. Input: Hören & Lesen

- **Graded readers on demand:** Claude writes a short story or article at your level (only words you know plus about
  5% new: the words you know are the word cards you have met, those that left Review as known for good or inside a
  phrase included, not one set aside or suspended; the generated practice and dialogues are given the same), on a
  topic you choose. It has a glossary and audio, line by line, and four or five multiple-choice comprehension
  questions. Click any word to add it to your cards with its example sentence. Every text stays listed
  (the newest 20, the rest on Show all), and the writer is told the titles and topics of the last 30, so a topic
  chosen again gets a new text. Before you get it, a second reader (the background model) checks the German, the
  questions against the text and their keys, and the glossary, and its corrections are applied. A question or glossary
  entry it found wrong and whose correction can't be used is dropped; a line it corrected unusably leaves the text
  unchecked. A text it couldn't check is kept, says so in a small line, and its glossary isn't offered to Review all
  at once.
- **Listening practice:** a generated dialogue is read out without the text, in a voice for each speaker (Azure's
  German voices; on the Mac's, those it has, at different pitches when they must share), and the text is revealed
  afterwards, with the same four or five multiple-choice questions and as many plays as you like (practice, not the
  exam's format: the Playground's listening card and the Prüfung's Hören limit the plays). Show text shows it sooner,
  and the page says the answers then count as reading: only a text heard and kept hidden to its last answer is Hören
  evidence (one never played and never shown is none). That it was shown is kept with the text (`peeked`, `POST
  reader/<id>/peek`), so a reload doesn't make it unseen. Each question counts once: one disputed with *I think mine is
  right too* and judged again takes its own result's place.
- **The outside path:** a curated list per level (DW *Nicos Weg* A1-B1, Easy German, *Slow German*, *Deutsch – warum
  nicht?*, *Langsam gesprochene Nachrichten*, *Tagesschau in 100 Sekunden*, ARD Mediathek…), each with **Log time**:
  at most 4 hours an entry, the same item a second time in a day only when you say to add more, and the latest entries
  listed under it with Undo.
- Logged minutes count toward the hour target and the projected date.

## 8. Progress and the road to C1

- **Path map:** A1 → C1 with every unit's state (not started, in progress, mastered) and the level tests.
- **Skills:** Hören, Lesen, Schreiben and Sprechen, plus Wortschatz (words known: word cards whose stability has
  reached 3 weeks, those that left Review as known for good (§5) included, not one set aside or suspended, not every card reviewed once, against the level's ~650/1,300/2,400/4,000/8,000) and Grammatik
  (mastered points). Each is estimated from the evidence (checks, debriefs, writing scores), with the latest evidence
  linked.
- **Hours:** study and input time per week, the total against the target, and the **projected dates** for the next
  level's hours, B2 and C1 at your pace: over completed days (today's first minutes are not a day's pace), the last 4
  weeks, or the days since you started when that's sooner (a week's work divided by 28 days would read as a quarter of
  your pace). No date until three completed days have study time. A learner placed or tested past a level with fewer
  hours logged than it takes starts the road at that level's end (placed at B1, at A2's ~350 h), not at zero; Find my
  level's yes (`placed`) keeps it there if they go back to an earlier unit.
- **Mistake patterns ("What trips you up"):** your mistakes are the syllabus, so every mistake is filed under a
  **point**: one of the course's grammar points (their ids in `language/content/units/<id>.json`) or one of a few kinds of mistake that
  aren't grammar (spelling, capital letters, punctuation, words and phrases, pronunciation, register and politeness,
  the task, other), kept with their patterns in `language/content/mistakes.json` and checked by `language/tools/check_mistakes.py`.
  - *Recording:* the Claude calls that find mistakes (writing feedback, the speaking debrief, the Playground's
    assessment, the card editor) are given the points up to the level above the learner's (id and title, one line
    each: an A1 learner reaches for A2's "weil") and return a `point` for each error besides its free German label
    (`topic`), "" for a grammar point that isn't listed. The server keeps it only when it is one of the ids it
    offered, not *other*, and not a grammar point when the label is surely about one it wasn't offered; otherwise the
    label decides. Exercises that know their point file under it themselves (a unit's grammar exercise, a rule's fresh
    exercises, an explainer card's, the Grammar refresh's, and each item of a Check or a mixed review, right answers too, so a point's "lately"
    can mend there), and a mistake card keeps its point. `state.json` counts them per label as before,
    plus, on what is recorded from now on, `pts` (point → wrong answers), `pts_hits` (point → when) and the point on
    each try.
  - *Reading:* nothing is rewritten. One resolver (`_mistake_groups`) files each record's wrong answers under its
    `pts` (each with its own hits, so a point is "just now" only for a mistake filed under it), and the
    rest under the point its label names: a grammar point's title, else a kind's pattern, else `MISTAKE_KEYS` (German
    grammar keywords: a case's name alone is its articles, "bei" and "mit" the dative prepositions), else a kind's
    weaker *after* pattern (a subject like "Familie" is words only when no grammar keyword is there). "A / B" and
    "A – B" are two labels sharing the count and weight half each, so the points add up to the wrong answers ("A und
    B" too when one half is a kind: "Artikel und Rechtschreibung"); what fits nothing is *other*. This files every wrong answer under a point (Rechtschreibung → spelling,
    Wortschatz and Wortwahl → words, du / Sie → register…), many more than the grammar keywords alone would place;
    a bare "Präposition" or "Pronomen" is still a guess, but a fixed one (the first point of its kind in the course
    whose title has the word), so practising a point never moves older mistakes onto it.
  - *Showing:* Today, Progress and Grammar show the same ranking: by point, most first by the age-weighted count
    (a wrong answer counts half after a month), with the count, how long ago and "lately x of 10 wrong" (a try that
    names its point counts for that point, right answers too; a shared label's tries count half, like its count), and the
    labels it was recorded as on hover. A grammar point has **Practise this** (its page's Exercises: fresh ones
    written on that point, whose mistakes are filed under it) and **See it explained** when an explainer card is about
    it (played over the page); words have Practise this in Vocabulary. Grammar's per-point slips are the same counts.

## 9. The tutor panel

The same assistant panel, in a German thread of its own ("de"), with a German teacher's system prompt:
- It knows the current page: the unit, the exercise, your answer, the card, the transcript.
- It explains grammar the way the course does, with a table and two examples.
- It uses the hint ladder on graded items.
- *Explanation language*: Auto (English at A1-A2, mixed at B1, German at B2-C1), English or German.
- It can read the curriculum files.

## 9b. The Playground: a teacher who builds exercises on the fly

A blank canvas (`#/de/playground/<session>`) beside the assistant panel, where the Playground teacher (its own persona
and conversation per session, thread `pg:<profile>:<session>`) builds the session as a timeline of cards. It knows the
learner's history (level, skill estimates, frequent mistakes, units, recent activity, a sample of known words) and what
it remembers from earlier sessions.

- **One card at a time.** The teacher writes one ```` ```card ```` JSON block; the server checks it against the catalog
  (`language/app/playground.py`) and refuses a new card while the last is open. When the learner submits, the teacher
  is told how it went ("[Playground] Card 3 … 6/8 right, missed …") and adapts the next card.
- **Cards** (24 types): reading (text + questions, headings, ads, who-thinks-what, gap text), listening (multi-voice
  dialogues and announcements with limited plays, dictation, ear training), speaking (describe a real photo, live
  role-play, short talk, question cards, shadowing), writing (email with points, form, forum post, picture story,
  register change), grammar and words (a batch of exercises, mini lesson, the session's words), and steering cards
  (plan, choice, wrap-up). Exam formats are labelled (Goethe/telc/ÖSD).
- **Voices.** Each dialogue speaker gets their own German voice (Premium/Enhanced first, by gender; shared voices get
  different pitches). More voices: System Settings → Accessibility → Spoken Content → System Voice → Manage Voices.
- **Photos** come from Wikimedia Commons; Claude looks at the candidates, picks one and describes it, and the
  description is what the learner's description is assessed against.
- **Free answers** (writing, speaking transcripts) are assessed by Claude like an examiner: score, CEFR band, errors
  (which become mistake cards through the card editor), points covered, a model answer.
- **Memories.** When a session ends, the Learner Mind's background maintainer (`language/app/mind.py`) learns from it, with the
  teacher's proposals on the wrap-up card: only what helps teach German (recurring errors, strengths, what works and
  doesn't, how they want to be taught, language goals), never personal facts. Nothing waits for the learner; they may
  edit, pin or forget anything in Memories. Every new session's teacher gets it. A gap the app's records show fixed
  retires by itself as resolved (unless pinned): 5 or more right and none wrong in 14 days, or, for one no longer met,
  no evidence for it and no mistake on its topic in 90 days (`GAP_QUIET`), none wrong in 14 and the records (right
  answers, mistake cards mastered) more against it than for it, two right answers or a mastered card at least (one
  right answer may be a guess). Its daily tidy-up (lint) asks Claude only about what it hasn't judged before as it
  stands, so a finding it left alone is not a call every day.
- **What a card books.** A graded card is evidence for its skill at its level: well done shows that level, a weak
  result a bit below it, an easy card done well (three quarters right, its raw score) nothing. Otherwise only the part
  of its score above what guessing gives counts (`playground.py _chance`: an item picked from two options is half right
  by chance, so half right shows nothing; a typed item can't be guessed); an assessed card's band counts as it is. The topics a card books as missed (or got
  right) are its items' own (a gap's, an exercise's, an error's; a grammar batch's or gap text's item without one
  takes the card's first focus tag), never a hearing card's: a listening question, a dictation sentence or a pair of
  words heard wrong is hearing, not a grammar weakness (a sentence written wrong still becomes a review card).
- **Drills.** Any card can be saved (bookmark in its corner) and done again from Drills, filtered by skill and level;
  each attempt is kept, but only a card's first try is evidence of their level (a skill estimate, the topics missed
  or got right): one done again may be remembered. A card saved while still open has its session's result as its
  first attempt once it's done there (or, tried from Saved first, that try is its first); one saved open before that
  rule has no such attempt, but its session card is done, so its first try from Saved is a repeat too.

## 9c. Tandem

The sidebar's **Tandem** (`#/de/tandem`): one endless conversation (thread `ag:<profile>`, its profile the Coach in
`language/app/agentic.py`) with a teacher who leads the learner through the course. The chat is the page, and whatever
the teacher opens (the router's page area) shows beside it, in the right part of the main area
(`static/js/teacher-mode.js`). The teacher acts only through tools (open a page, give, change or repeat a card of its
own, mark sections done, change its plan, remember something in the Learner Mind (what it adds or takes out at
the learner's word shows on Memories with Undo: it retires a memory, never deletes one), search its cards), served by an MCP
shim (`language/app/tandem_tools.py`) that calls back into the app with a per-start secret; each call is applied at
once on the server and answered in the same turn. Its own cards live in a hidden Playground session per day
(`ag-YYYYMMDD`), indexed in `agentic/cards.md`. It hears "[App]" reports of what the learner finished; closing a page
or a card sends nothing. A section can be marked done only while the course's measure says it is ready. Its private
plan (reminders, a scratchpad, the day's tasks, which a daily planner on the background model starts each day) is kept
in `agentic/`: no other Claude process may read it, and the learner sees it on the Memories page and may remove items.
Settings has its Reset (the conversation, or also its memory; everything goes to the trash). The design:
[AGENTIC.md](AGENTIC.md).

## 10. Architecture

Its own app and repository, **Eszett**: `app/server.py` (port 8766 with `./run.sh`, or 8778 in the Mac app,
built with `desktop/build.sh`) serves the German pages (`#/de/…`) with their sidebar, icon, settings and assistant
conversations. (`--app language` is still accepted, from when the app was started with that flag.)

A few names are legacy names, kept for compatibility so existing installs keep working: in the Mac app the
`practiceDir` setting (the folder the app runs from: `desktop/build.sh` writes it at build time, `desktop/main.js`
reads it) and the bundle id `local.practice.language` (`desktop/build.sh`). Renaming them would break existing installs.
The app's earlier name, Language Hub, lives on in the same way: the data formats' ids (`language-hub/dialogue@1`,
`language-hub/test@1`, `language-hub/mind@1`), which saved data and uploaded tests carry; `~/.config/language-hub/`
(its `azure.env` and `tests/`, still used while they're the ones there: `language/app/tts.py`, `testbank.py`);
`$LANGUAGE_HUB_TESTS` and `$LANGUAGE_HUB_VIDEOS`, honoured after `$ESZETT_TESTS` and `$ESZETT_VIDEOS`; and the Mac app's
`~/Library/Application Support/Language Hub/`, kept where it exists (`desktop/main.js`).

| Piece | Where |
| --- | --- |
| Curriculum (tracked) | `language/content/syllabus.json`, `language/content/units/<id>.json`, `language/content/resources.json`, `language/content/podcast.json` (the Coffee Break German lessons, each with the units it goes with; ticked off on Listen & read and in a unit's Real German, the ticks in the learner's `state.json` under `podcast`; `language/tools/check_podcast.py`), `language/content/mistakes.json` (the kinds of mistake beside the grammar points, §8), `language/content/sheets/` (the cheat sheets: `<level>.json` and `topics/<id>.json`, `language/tools/check_sheets.py`) |
| Your progress (git-ignored) | `language/content/progress/`: `state.json` (units, settings, time log, `logged`: the time logged by hand on Listen & read, the newest 100, each with its Undo), `cards.json` (FSRS), `reviews.jsonl` (Review's answers), `editor.jsonl` (every change made to a card without the learner, with the card as it was: the card editor, a card retired, the daily tidy-up; *Changed in the background* and its Undo), `sessions/` (voice transcripts and debriefs), `speak-drills.json` (the Speak step's drills done, per unit), `writing/`, `generated/` (Claude's practice, and `sentences.json`: the sentences Claude wrote for words asked in sentences, and the ones turned off), `sheet-practice/` (each cheat-sheet block's exercises and answers, `<level or topic sheet id>-<block>.json`), `tests/` (attempts at the practice tests), `log.jsonl`, `backups/<day>/` (before the day's first save, a copy of the small files, `BACKUP_FILES`; the 14 newest days kept). *Settings → Export my progress* downloads the folder as one zip (`progress/export`, without `backups/`, nor, in the legacy layout where the first learner's folder is the base, `profiles/` and `profiles.json`, the other learners'; only in the app's own window, as Tandem's routes, AGENTIC.md §4). A file that doesn't parse is never replaced by an empty one unseen: `state.json`, `cards.json` and the like are read strictly (the request fails and says which file), and a small file read before it is saved again (`clock.json`, `explainers.json`, `generated/`'s practice) is first moved aside as `<name>.corrupt-<time>`. A save is a temporary file renamed over the old one; one that fails (a full disk) removes its temporary file |
| Practice tests (outside the repository) | `$ESZETT_TESTS` or `~/.config/eszett/tests/<id>.json`, shared by the profiles (§3b); the format `language/docs/TESTS.md`, its check `language/app/testpacks.py`, the inventory and marking `language/app/testbank.py` (`/api/de/tests…`) |
| API | `language/app/deutsch.py` under `/api/de/…` |
| FSRS scheduler | `language/app/srs.py` |
| One-shot Claude (structured JSON via `--json-schema`) | `language/app/claude_json.py`: grading, feedback, generated practice and texts, debriefs |
| Voice | `language/app/voice.py` (session Claude processes, the STT worker), `language/app/stt_worker.py` (runs in `language/.voice/`) |
| Pages | `language/static/js/*.js`: today, path, unit, review, vocab, grammar, explainers, speak, write, input, playground, drills, progress, mind, settings, exam (the course's sets), tests (practice tests), mix (a mixed review), refresh (the Grammar refresh) |
| Styles | `language/static/deutsch.css` (the colour tokens of `static/theme.css` and the components of `static/app.css`, `static/learn.css`) |

Unit file schema (abridged):

```json
{ "id": "a1-05", "level": "A1", "title": "Essen und Trinken", "title_en": "Food and drink",
  "can_do": ["Order in a café", "Say what you like to eat"],
  "words": [{"de": "der Apfel", "plural": "die Äpfel", "en": "apple", "pos": "noun",
             "ex": "Ich esse jeden Tag einen Apfel.", "ex_en": "I eat an apple every day."}],
  "grammar": [{"id": "akkusativ", "title": "Der Akkusativ", "explain": "markdown…",
               "exercises": [{"type": "gap", "prompt": "Ich möchte ___ Kaffee.", "answers": ["einen"], "en": "I'd like a coffee."},
                             {"type": "choice", "prompt": "…", "options": ["…"], "answer": 1, "explain": "…"},
                             {"type": "order", "words": ["…"], "answers": ["…"]},
                             {"type": "transform", "prompt": "…", "answers": ["…"]},
                             {"type": "translate", "prompt": "I'd like a water.", "answers": ["Ich möchte ein Wasser."]}]}],
  "text": {"title": "Im Café", "kind": "dialogue", "lines": [{"who": "Kellner", "de": "…", "en": "…"}],
           "questions": [{"type": "choice", "prompt": "…", "options": ["…"], "answer": 0}]},
  "sounds": {"focus": "ü and u", "explain": "…", "items": [{"de": "Tür", "en": "door"}]},
  "speak": {"title": "Im Café bestellen", "setting_en": "…", "role": "…", "goals": ["…"], "opener": "…",
            "lines": [{"de": "Ich möchte einen Kaffee.", "en": "I'd like a coffee.", "frame": "Ich möchte …"}], "useful": ["…"]},
  "write": {"task_en": "…", "task_de": "…", "points": ["…"], "min_words": 30} }
```

## 11. Daily plan (default 60 minutes; 20, 40, 60 or 90)

| Block | Minutes | Source |
| --- | --- | --- |
| Reviews | 10-15 | FSRS due (up to the daily cap) + new cards within the day's budget (§5) |
| Unit step | 15-20 | the next step of the current unit |
| Grammar refresh | 1-4 | up to six questions on earlier grammar, while points are due and today's set isn't done (§3) |
| Speaking | 10-15 | a conversation with Claude, from the end of the first unit, until 10 minutes are spoken that day |
| Input | 15 | a graded reader, listening, or the outside path (logged) |
| Writing | 15, 2-3×/week | the unit task or a free one |

Shorter budgets drop blocks in reverse order but always keep reviews, the course's next step (the unit step, or the
level's Prüfung once its units are clear: with many cards due, reviews alone would fill a 20-minute day) and speaking.
A Prüfung or exam block of another level than the current unit's (an earlier level's part not passed while the learner
is on the next, an exam above where they are) isn't that step: the unit step is, its room kept first, and the other
level's block comes only when it fits beside it.
Speaking joins the plan once the learner is past the first unit (a later unit is current, by its steps or placed
there): before that, speech recognition still needs its download and they have little to say, and the unit's own Speak
step has them saying its lines aloud.

The learner's exam (Settings: exam, level, date, the parts to focus on) changes the plan in its last 6 weeks
(`EXAM_WEEKS`): a block of one of its parts comes first, on the level's Prüfung page (a focus part first, the one with
the lowest score), and is the step a short budget keeps while the current unit is on the exam's level. Under the countdown Today says in one line whether the hours
forecast (§8) reaches the exam's level before the date or after it; once the date has passed the countdown says how many
days ago, and the plan is as before. Tandem's planner is told the same (`PLAN_SYSTEM`).

## 12. Build order

1. Data and engine: syllabus, unit files (A1 first), `language/app/deutsch.py`, `language/app/srs.py`, `language/app/claude_json.py`.
2. Pages: Today, Path, Unit (steps), Review.
3. Voice: STT worker and setup, session bridge, Speak page, debrief → cards.
4. Write, Hören & Lesen (generated readers, outside path), Progress.
5. Tutor thread and prompt; level tests; exam mode.
6. The remaining units (A2-C1), validated against the schema by `language/tools/check_deutsch.py`.
7. Explainer cards, the Playground, the Learner Mind. What comes next, and why: [ROADMAP.md](ROADMAP.md).
