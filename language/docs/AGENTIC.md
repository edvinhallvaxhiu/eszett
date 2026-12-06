# Tandem

Tandem is one endless conversation with a teacher who leads the learner through the course. The teacher opens the
course's own pages beside the chat, writes exercise cards of its own when the unit's aren't enough, hears what the
learner finished, and marks a section of a unit done only once the course's own measure says it is ready. It keeps a
private plan (a timeline of reminders, a scratchpad, today's tasks) that a daily planner starts each day. No other
tutor reads the plan; the learner sees it on their Memories page and may remove items there.

In the code Tandem is still called Teacher mode in places (`teacher-mode.js`, the `teacherMode` flag, `agentic.py`).
This note describes what is there now.

## 1. Principles

- **Shared progress.** Tandem and the manual course share every bit of progress. The learner can switch at any time:
  the sidebar's Tandem item enters it, any other item leaves it. Self-study keeps its own meaning of clear and
  mastered; nothing in Tandem changes it.
- **The chat is the page.** Exercises open beside the chat, never inside it. Everything the learner works on there is
  a card of a day: a card of the teacher's, which records the result (it feeds the measures and the card history), or a
  page of the course opened as a card. The chat records nothing.
- **Reuse first.** The teacher opens what the course already has (a unit's steps, grammar rules and their practice,
  cheat sheets, Review, Vocabulary, Speak, Write, Listen & read, mixed reviews, level tests). It writes a card of its
  own only for more practice, another angle, or a quick probe.
- **Code allows, the teacher decides.** The teacher can mark a section done only while the app measures it as ready;
  it may hold a ready section back.
- **Tools, not text.** The teacher acts in the app only through tool calls, applied on the server at once and answered
  in the same turn. Its chat text is only ever talk.
- **Nothing durable lives only in the conversation.** Claude Code compacts the conversation by itself. The plan, the
  Learner Mind and the progress files reach the teacher as context sections with every message, all of them again
  after a compaction.
- **The learner submits; leaving sends nothing.** Work reaches the teacher as an "[App]" message, a receipt on the
  learner's side of the chat, when the learner submits it: the Submit of a page card, whenever they decide, or the
  submit of something that is an answer in itself (a Check, a writing task's feedback, a conversation's end, a card).
  Practice (an answer, a set or a batch finished, a section crossing its bar), going to another card and closing the
  panel send nothing: what wasn't submitted goes with the learner's next message, seen in passing.

## 2. Layout and routes

Tandem is a layout, a thread and a server profile. It adds no second chat UI and no second page system: the
assistant panel becomes the page, and `#view` (the router's page area) becomes the panel beside it. Everything the
learner works on there is a **card of a day**, and a day is one list of cards: the teacher's own cards and the course's
pages opened as cards. One card is on stage; the chat is beside it.

```
[sidebar] [ chat: thread ag:<pid>, centred column ]         [model][Plan][📅]   the panel closed (#/de/tandem)
                                                                        ¦ rail
[sidebar] [ chat (narrower)              [model][Plan][📅] ] | [ Hallo! · Grammar  Card 1            x ]  a card on stage
                                                         ¦ rail | [ the page itself                       ]
                                                                | [                     Submit · 12 ex. ]
```

- **Mode.** A per-window flag (`sessionStorage` `teacherMode`) and the class `teacher-mode` on `#app`
  (`static/js/teacher-mode.js`, wired from `main.js`). A reload keeps it. The sidebar's Tandem item turns it on; any
  other sidebar item, or the brand, turns it off before the route changes (not the Dictionary's ⌘K badge, which opens
  the lookup over the page). In a narrow window the chat's close button is the way out.
- **The panel closed** (`#/de/tandem`): the chat fills the main area beside the sidebar, unboxed on the page's
  background, its messages and composer in a centred column of at most 760px, its header a quiet top bar. `#view` is
  hidden.
- **A card on stage** (`tm-open`: any other route while in Tandem): the chat keeps the left, about 42% of the area by
  default and at least 380px (dragging the resizer sets its own width, `teacherWidth`; a double click resets it). The
  panel is the frameless right part of the main area, at least 420px, on the page's own background, with a slim head:
  the card on stage (its kind's icon, its name, "Card 3", its day when not today, and "Done with your teacher" when it is
  a unit's step whose section the teacher marked done: the unit's own meters are hidden in the panel), and the panel's close, back to
  `#/de/tandem`. Over a plain view (below) the head says the view and has the way back to the card ("Card 3").
- **The panel's close** (and Esc) closes the panel, not the card: the chat is alone again and the card stays on stage,
  asleep, for when the panel opens again from the rail, a pill or a receipt. A page that runs something live isn't put
  away (below).
- **The rail.** The day's cards, one list: the teacher's cards (a line each, as the Playground canvas's rail) and the page
  cards (a small icon of their kind, with their state), in their order, on the chat's right edge right under the
  calendar, the last button of the top bar, whether the panel is closed or open (then it is beside the card). The card on
  stage is marked; hover says what a card is in one line; a click brings it on stage. In a narrow window the rail stays
  on the chat's edge too, and is the way back to a card (a tick the teacher opened meanwhile has a dot). Today's rail
  starts with a card of the teacher's an earlier day left open ("left open Sat 5 Dec" in its tip), still theirs to
  finish: brought on stage from there, it keeps today's rail and the calendar on Today.
- **Narrow windows** (900px and under): one column, the chat or the card (`tm-pane`). The panel's head has "Back to
  chat". The top bar keeps [model][Plan][calendar] last, the chat's close before them.
- **The top bar**: the model's name (the chat's menu, which in Tandem has only the model; with Default picked, the model
  the conversation's last reply ran on, "Default" only before any reply), Plan, and a calendar button for the day whose
  cards the rail lists; in this order and nothing else between them.
- **Keys**: Alt+↑ / Alt+↓ go to the previous or next card of the rail's day, the teacher's and the page cards alike; from
  the chat alone, to its last or first. They work from the chat, the panel and a card's one-line field (where they do
  nothing else), not from a textarea or a list. The calendar's tooltip says them. Esc closes the panel when nothing
  inside it needs the key.
- **House style**: no divider lines, fade-on-scroll, the chat never scrolls by itself while the learner reads back,
  no page in the panel moves its own scroll (below), the accent tokens only.

| Route | What it shows |
|---|---|
| `#/de/tandem` | The chat alone (`language/static/js/teacher.js`), the day's cards on the rail |
| `#/de/tandem/plan` | The overview, a plain view in the panel, not a card: the top bar's Plan opens it, and pressed again gives the panel back to the card on stage (or closes it when there is none); in a narrow window it is pressed only while the plan is the column showing, so after "Back to chat" one press shows it again. Today's tasks (the open ones, then those done today crossed out with a check; deferred and dropped ones not shown), the current unit's sections (open, ready, or done: a check and its name crossed out), and above it the earlier units still with the teacher (`ag/state` `earlier`: units the course moved past when their Check passed, worked on with the teacher, a section marked or the Check passed in the last week, at most 2; and a unit finished with the teacher today, its Check crossed off and "Done with your teacher", until the next day), what's coming up (the first 5 due reminders, the rest counted, but not one a task of today was made from: that is the task; the waiting count, reviews due), a link to the Tandem tab of Memories. Read-only, from `GET ag/state`; drawn again on the teacher's changes at the same scroll place (its top fade wired again), where what it just closed crosses itself off with a short fade and the tasks slide to their places |
| `#/de/tandem/cards[/<YYYY-MM-DD>[/<n>]]` | The teacher's card n of that day on stage (`playground.js` `renderTandem`), today's by default; an n that is a page card of that day goes to its page, as that card |
| `#/de/teacher[/plan]` | Redirects to `#/de/tandem[/plan]` |
| `#/de/playground/ag-YYYYMMDD` | Redirects to that day's cards |
| a page to work on | Its page card on stage (below) |
| any other route | A plain view in the panel (the Dictionary, Memories, Settings, Progress, Saved, the course map, the Playground). A Playground session followed to from Tandem says its teacher is the Playground's and opens it there, leaving Tandem: Tandem's chat shows its own conversation, so the session's cards would talk to nobody |

### The day's cards

`static/js/teacher-mode.js` keeps the card on stage and the rail; `static/js/core.js` (the router) draws each card's page
in a box of its own; the server keeps the cards (§6).

- **A page card** is a page of the course to work on, opened as a card of its day: each section of a unit (R20), a
  grammar rule and its practice, a cheat sheet and its blocks' practice, an explainer, a word bank level, Review,
  Vocabulary, Speak and each conversation's review, Write and each task, Listen & read and each text, a mixed review, a
  level test and each exam, a practice test, Today. One per page and day (`pageKey`, and agentic.py `page_key`, say when
  two addresses are one page: a unit's section is `unit:<id>/<step>`, its own card with its own Submit and tick, so the
  grammar doesn't go when Read & listen opens (R27); a rule with its practice, a cheat sheet with its blocks' practice, a
  word bank level across its packs, Review with its card list; a conversation's review is `speak:<id>`, but the guided
  dialogue of a card of the teacher's, `card=<day>.<n>` in its address, is that card's, `cards` (§11); a level test
  `level:<L>` and each exam `level:<L>/exam/<id>`; anything else by its first two parts). A unit's bare address
  (`#/de/unit/<id>`) is no card: unit.js puts the address of the step it shows in its place (Tandem only), and the
  server makes the card of that step (`_unit_at`, also for the teacher's `open_page`). An address that starts a speaking
  session (`#/de/speak?mode=…`, `speak?<…>`) is no card either (`starts`, `starts_session`): the session runs in the box
  of the card the learner pressed Start on (a unit's Speak step, the Speak lobby, Today), whose address stays its own, so
  that card opened again (its tick, a key, the calendar, the teacher's `open_card`) never starts another conversation;
  its end goes on to its review, a card. A container from an older build that has one: the rail doesn't list it, and
  `open_card` and `repeat_card` refuse it. It has a number (one count with the teacher's cards of that day), its page's name, its address, its
  submission scope (the page's key), who opened it (the teacher or the learner) and when. A page that isn't something to
  work on (the Dictionary, the Plan, Settings, Memories, Progress, Saved, the course map, the Playground) is a plain view
  in the panel, never a card.
- **Opening.** The teacher's `open_page` makes today's card for the page, or brings it forward at the new address; the
  window brings it on stage (`de.agentic {do: "open", href, label, at, card: {day, n, scope, page}}`). The rail, a pill or
  a receipt in the chat name their card (`#/de/tandem/cards/<day>/<n>` is any card's address: a page card's goes to its
  page). A link the learner follows inside a page card: to the same page (another step of the unit, the rule's other
  half) it stays that card, which points at the new address; to another page to work on, that page's card of today comes
  on stage, made by the learner when there is none (`POST ag/page`); to a plain view, the view, over the card, with "Card
  3" back to it. Back and Forward go by the same rules. Following a link is never "closed" for the teacher: it is where
  the learner went on to. A page card of another day (the calendar, an old receipt, the card on stage a reload kept
  across midnight) comes on stage as today's card for its page, made or pointed by the server, as the teacher's
  `open_card` brings one: the page is as it is now, and what is done on it, and submitted, is today's. A card picked on the
  rail opens where its page itself last was (asleep, or the card on stage: a rule's Exercises half, switched with
  `replaceState`); a page that changed its own address tells the server as it goes behind, so the teacher's `open_card`
  opens it there too.
- **What a page keeps.** The router shows one page at a time elsewhere; in Tandem it asks the holder (`core.js
  setHolder`) for the route's box: the teacher's cards share one (the canvas, any day: it takes another card where it
  is), each page card has its own (its day and page), a plain view one more, never kept. The page on stage, when it goes
  behind, sleeps when it can (`park()` on its page object) and is unmounted otherwise; a sleeping page comes on stage as
  it was when it takes the address (the same one, or its `reroute(hash)`: the canvas takes another card of the same day,
  a rule its other half), else it is dropped and drawn again. Several pages of a kind may sleep side by side where the
  module keeps each page's state in the page (`SEVERAL`: two sections of a unit, two rules, cheat sheets, grammar cards,
  word bank levels, texts, reviews, tests; unit.js keeps each view's cleanup); of the others (Vocabulary, Review, Speak,
  Write…) one at a time; at most `ASLEEP_MAX` (8) in all, the oldest dropped. A page asleep looks its elements up in its
  own box (`core.js $` finds an id put aside there), and takes at render what it paints after an await (a set Claude
  finishes writing, the end of a text read aloud). While a page sleeps its box is hidden and inert, its media are paused, its ids are put
  aside (pages look their elements up by id in the whole document) and what the app keeps about the page on stage
  (`core.js onPark`: the study kind, clock.js) is set aside for it; the exercise the assistant reads and the German voice
  (common.js) go with it, so the teacher always reads the card on stage's. Where each card's page was scrolled to is kept
  as it goes behind and put back when it comes on stage at that address, once, and again a frame and 300 ms later only
  for an element the learner hasn't scrolled since.

| Page | Behind another card, or with the panel closed |
|---|---|
| The canvas (`playground.js`) | Sleeps: what was typed and picked stays. The teacher's next card is drawn meanwhile, but the address and the study kind stay the card on stage's; a take being recorded ends (and is transcribed), the microphone is let go, a card's countdown stands still, a card drawn meanwhile starts with its countdown held (`cards/kit.js` `pauseCards`). Drawn again (another day's canvas took the box, Tandem left, a reload), its open card comes back as the learner left it (§6, what a card keeps) |
| A unit (`unit.js`) | Sleeps on every step but Speak (whose drills hold the microphone mid-drill): a batch of words under way, the answers given, the text's answered questions (its voice stops), the sounds tried (a take under way is dropped, the microphone let go), a Check under way |
| A grammar rule (`grammar.js`), a cheat sheet (`sheets.js`, not fitted for print while behind), a Listen & read text (`input.js`, its voice stops), a grammar card (`explainers.js`, its keys not while asleep) | Sleep, with their half, their place and their answers |
| A word bank pack (`wordbank.js`), Vocabulary (`vocab.js`) | Sleep, a batch or an exercise under way where it was, the voice stopped |
| A level test (`path.js`), a mixed review (`mix.js`), a Prüfung part (`exam.js`), a practice test part (`tests.js`) | Sleep with their answers. An exam's clock is the time of day: it goes on, said again when it comes back; its audio stops and its keys are let go |
| Everything else (Review, Speak, Write, the Plan, a plain view…) | Unmounted as on leaving it, and drawn again at its address, scrolled back; Write's draft is kept by Write itself |

**A page that loads too late.** When the learner (or the teacher) has gone on while a page was loading, the page is
dropped as it lands, and what it drew in its box goes (with the page asleep there, if it painted over one). The page on
stage stays as it is: the router keeps the context provider and what `onPark`'s keepers kept for each page that comes
to the front, and puts them back, since the late page set its own as it loaded; a card's name is taken from the context
the router put in place, never while a page is loading. Pages that change the address or the study kind by themselves
do it only while they are the page on stage (`core.js inFront`).

**Something live isn't left.** A page whose `leaving()` says leaving it would end something it runs (a Speak session; a
role-play card's conversation on the canvas, from the moment its Start is pressed) isn't put behind another card, nor
the panel closed: the learner is told, gently, that a speaking session ends when you leave it. What the teacher opens
meanwhile waits on the rail, marked new. Browser back still leaves it, as before: a page with something live never
sleeps (`core.js sleepPage`), it is unmounted, which ends the conversation.

**Nothing in the panel moves by itself** (R43). The text read aloud (a unit's Read & listen, a Listen & read text) keeps
its spoken line in view only within the text's own scroller, never the page's: in the panel the text and its questions
share one scroller, and the learner may be answering below (`unit.js followLine`); not while the text is hidden (Listen
only), nor once the learner has scrolled the text away from the line. Whatever the teacher opens (a page, a card, one set again)
doesn't take the stage while the card on stage shows a result just submitted (the page's `reading()`: a card's feedback on
the canvas, a unit's Check result, a writing task's feedback, a conversation's debrief, a mixed review's or the level
test's result): the address stays, the new card is marked on the rail and offered in the panel's head ("Card 3 is ready",
`#tm-offer`); the teacher's next card of the same day is offered by the canvas itself (`offer`, its pill and line). A page
drawn in the panel doesn't take the keyboard while the learner types to the teacher, nor when the teacher brought it on
stage, until the learner acts in the panel (`core.js mayFocus`: a rule's practice, a mixed review, a unit's writing task,
Review). A conversation's transcript follows its newest turn only while the learner is at its end (`common.js
followEnd`). A card's scroll is put back as above. What remains moves only on the learner's own action (Next, Back, a
reset, a card they picked).

**The study clock and the reports** go on as before: a sleeping page counts nothing (only the page on stage sets the
study kind; its media and microphone have stopped), and going to another card isn't leaving. A page's own count of
active time (a card's since it was first touched, a batch of words, a set of exercises: `common.js pageSecs`) leaves out
the time it slept behind another card; Submit sends the page's own since its last submission (`secsAt`, in memory).

**Kept.** The card on stage, its address and the scroll places are kept per window and learner (`sessionStorage`
`ag.stage`, with the profile's id: another learner's are dropped), so a reload finds them; they go when Tandem is reset.
The saved tab list of before (`ag.tabs`) is let go. Leaving Tandem keeps the card on stage, for the next visit.

There is no start button. Entering Tandem calls `POST ag/enter`, which sets `used` and starts today's plan when it is
missing (for a learner who used Tandem yesterday the app has usually made it already, when it started: §9). The empty chat is the small spark and "Say hi to begin.", with no suggestion buttons. The conversation starts
with whatever the learner writes. The day's first message waits for today's plan when one is on its way (§9). A window
that enters Tandem on an address of the panel marks what the teacher opened before as seen: closing the panel doesn't
bring it back.

## 3. The thread and the Coach

- **Thread.** In Tandem the panel shows the thread `ag:<profile id>` whatever page is on screen (a page's own thread,
  like the Playground canvas's, is overridden). One thread per learner, for good.
- **Profile.** `ag:` threads get their own assistant profile, the Coach (`language/app/agentic.py`), routed by
  `profiles.py` `for_thread`. `Agentic` is created once per `DeutschAPI` as `de.agentic`; deleting a profile drops its
  `ag:` thread too.
- **System prompt** (`AG_PROMPT`): the role, the panel and the day's cards (everything the learner works on is a card
  of the day, its own and the course's pages; one is on stage, the others wait on the rail: "the rule is still there,
  card 2"), the loop (decide from course, tasks and timeline; open the course's page;
  end the turn and wait for the learner to submit it or write; react to what is submitted, probe if unsure;
  `mark_done` when ready; seen in passing is known, not judged), one exercise at a time
  (a reference page, a rule or a cheat sheet, may be a card of the day beside it; what is already a card of today isn't
  opened again just to show it), no answers while something is open, exercises are cards never chat, the gate, the tools and the rules they
  can't check, the plan, time, after time away, the first message (how Tandem works, with a line on Submit; offer a
  unit's Test out or the level test to someone who knows some German), short replies, exam mode. `open_page` of a
  practice page, while the learner has never submitted anything, reminds the teacher to say once how Submit works (the
  pill leaves that line out). It reuses the Playground's scope rule ("Stay inside what they've
  been taught"), the tutor's notes on the measures, the card catalog and the Learner Mind's part (with `remember` in
  place of `mind` blocks), and ends with a dossier (name, level, skill estimates, coverage, mistakes, what to bring
  back, the mind's brief). It is rendered once per local day: the assistant restarts the Claude process whenever the
  system prompt changes, so it must not change between turns.
- **Process.** The learner's tutor wiring without the explainer skill (`_CoachTutor`), with Tandem's own summary
  instructions (`COMPACT_TEXT`: keep where the course stands, what is open without its answers, what was promised, how
  the learner felt about pace; leave out the plan, which comes back in the context; end with a line saying to read the
  app's sections with `get_state` when the message being answered lists them as unchanged). Claude Code compacts the
  conversation by itself, so they reach its own compaction: the Coach's `--settings` file (`agentic.coach_settings`, 0600
  in the temp folder, gone when the app quits) has the pinned sign-in keys and a `PreCompact` hook for `"auto"` that
  prints them, which Claude Code adds to the summary's instructions. The app's `/compact` carries them itself. Its Read
  rules cover the course and the learner's progress, `agentic/` included. Claude Code setting sources are off.
- **Hooks** (`app/assistant.py`, each looked up with `getattr`, so other profiles are untouched):
  - `on_turn(thread, role, text, origin)`: after a user message was written to the process, and when a reply ends. The
    Coach appends the turn to `chat.jsonl`; a user message also moves what the teacher has seen (`seen_turn`), and only
    then notes what the message carried (`Coach._commit`: a report's `reported_upto`, each submission's claim sent, a card
    reported, the work until then told). `context_block` leaves those out of `since_last_time` as told, but a message
    whose write to the process failed notes nothing: its work is told later, and its submission goes back to the page.
  - `on_turn_lost(thread)`: the turn ended before any of Claude's answer came (an error result, the process gone, the
    watch or Stop): the message never reached the teacher, so what it moved is put back (`Agentic.unsee`): `seen` and
    this process's cursor, what since_last_time told, its submissions' claims (no longer sent: they stand `HANDIN_HOLD`,
    their work seen in passing) and its cards' reports. The next message, or the same one again, carries the catch-up
    after time away and the work done meanwhile. Only what nothing moved since (a later turn, the other server's).
  - `mark_text(name, text)`: what a Tandem tool's logged marker keeps of its result.
  - `RESEND_LOST` and `on_resent(thread)`: a message whose session Claude Code no longer has (it cleans old transcripts
    up) goes again at once by itself in a new session, with the whole context and `recent_chat`, instead of an error
    for the learner to retry; `on_resent` notes it as sent without logging it twice. Once.
  - `on_compacted(thread, session)`: a `{role: "compact"}` line in `chat.jsonl` where it happened (§13), and the
    Learner Mind learns from the conversation now (its transcript on disk still has everything).
  - `epoch()`: the store's reset id (§14).
  - `WANTS_SESSION`: `context_block` is told whether the thread has a session (for `recent_chat`).
- **Model.** The chat's model is the panel's own picker. The page is always sent in Tandem (the manual course's
  "Don't share" doesn't apply), and the conversation compacts by itself (no "Compact now").

## 4. The teacher's tools

The tools are real tool calls of the teacher's Claude Code process (`agentic.TOOLS`, JSON Schemas). Each lands in
`Agentic.tool`, is applied at once whether or not a Tandem window is open, and answers with one short line. A refusal
is an error result with why, which the teacher reads in the same turn. In the chat only what can be opened stays: a
card or a page is a pill in its place in the reply; every other call shows a quiet line only while it runs (§13).

| Tool | What it does |
|---|---|
| `open_page {href}` | Opens one of the course's pages beside the chat as a card of today (a page card, §6; the page's card of today, when it has one, comes forward at that address): Today, a unit or one of its steps (also `testout`, and the grammar step at one rule, `?g=<id>`), a grammar rule or its practice, a cheat sheet and a block's practice, the grammar cards, the word bank (a level, a pack), Review, Vocabulary, Speak, Write (a unit's writing task `?unit=`, a level's exam tasks `?level=`, one of their texts), Listen & read and one of the learner's texts, a mixed review (after every fourth unit of a level: the others have none, and are refused naming those that do), a level test, the practice tests; Saved and a saved card as a view, not a card. Every id is checked; anything else is refused. "Card 3 (ag-YYYYMMDD#3) opened beside the chat: Hallo! · Grammar" ("brought forward" for one there already). A tool that opens something adds "(no window of the app is open right now: it shows when they come back)" when no window is connected |
| `open_card {ref}` | Brings a card (`ag-YYYYMMDD#n`) on stage for the learner to look back at ("Card 2 (ag-YYYYMMDD#2) back on stage, from 5 Dec: …", named as give_card names its card, so its pill links to it from the log too); a page card opens its page again, as today's card for it, refused for a session's start or a page that can't be opened again (never named by its key) |
| `give_card {card, aside?}` | Puts a card of its own on today's canvas and opens it. Refused while another card of today is open, unless `aside: true` sets that one aside, unfinished; a card an earlier day left open is set aside by itself (§6). The card is checked first: one the app refuses sets nothing aside |
| `replace_card {card}` | Changes the card that is open now (same number; what was typed in it is lost). Refused when none is open. One an earlier day left open isn't changed there: it is set aside and this version is a card of today |
| `repeat_card {ref}` | Sets an earlier card again, as a new card on today's canvas (its photos copied while their files exist), and opens it; a page card: its page opened again as a card of today |
| `mark_done {unit, sections, undo?}` | Marks sections done, only those the app measures as ready (§7); `undo: true` takes the teacher's mark off the named ones. The result says a reminder this made due ("Now due: t…: …") |
| `add_reminder` | A reminder: `text`, exactly one of `in_days` / `on` / `when`, optional `until` and `target` (§8) |
| `update_reminder` | Changes a reminder, waiting or due: text, target, expiry or event; closes it (`status` done or dropped); or moves it (`in_days`, 0 = due now, or `on`), which brings a closed one back (an expired one without its old `until`; never one the learner removed). Closing and moving in one call is refused |
| `list_reminders {status?, offset?, limit?}` | The whole timeline, one line each (open by default; or waiting, due, done, dropped, all), 40 at a time: the way past what `timeline` shows |
| `list_tasks {status?, days?}` | The tasks of the last days (7 by default), open, done, deferred and dropped, with their ids |
| `add_task` | Adds a task to today's list after the open ones; with `from` (a live reminder) it brings that reminder forward and takes its text and target when none is given |
| `update_task` | Changes one of today's tasks: text, why, target, or status (done, deferred, dropped, or open to reopen). A task from a reminder that is done closes the reminder too |
| `write_notes {text}` | Rewrites the whole scratchpad (at most 2000 characters) |
| `remember` | Changes the Learner Mind: `add` (a note for the maintainer; with `asked: true` a memory at once), `forget` (only when asked), `evidence`. Personal facts are refused. The source is the thread, `chat:ag:<profile>` |
| `search_cards {query?, type?, since?, limit?}` | Every card it ever made and every page card, newest first, one line each with its ref (a page card's type is `page`, or its page's kind) |
| `get_card {ref}` | One card in full: its items and answers, and how the learner did; a page card's page, who opened it, its submissions that day, the work on it not submitted yet (today's) and its section's state |
| `get_state` | The app's own sections as they are now (today, now, course, open_card, tasks, timeline, scratchpad, reviews; not the transient ones): for after a summary in the middle of a turn, when the message being answered lists them as unchanged, or for the whole picture again |

What changes the screen (`open_page`, `open_card` and every card it places) is published on the hub as
`de.agentic {profile, do: "open", href, label, at, card: {day, n, scope?, page?}}` and kept in `plan.json` as `screen`
(a screen from before page cards has no `card`, and opens by its address). Every Tandem window of the
learner opens it; a Tandem window opened later shows it once, within 6 hours. `mark_done` and the plan tools publish
`{do: "refresh"}` (`mark_done` names its unit, so an open unit page redraws its meters). A submission claimed, sent or let go
publishes `{do: "handed", scope}`: every window showing that page asks its Submit's count again.

**The MCP shim** (`language/app/tandem_tools.py`) is a stdio MCP server with no logic of its own: initialize, ping,
tools/list and tools/call, each forwarded to the app's server as `POST /api/de/ag/tool`. A failed tools/list is an
error, never an empty list. It never uses a proxy (an `HTTP_PROXY` would otherwise see the secret and every input).
Its config (`--mcp-config`) is written by `agentic.mcp_config` when the teacher's process starts: a 0600 file in the
system temp folder, outside every Read rule, removed when the app quits. It names the server's actual URL (server.py
tells `agentic.configure_tools` once it has bound its port), the profile, the secret and the epoch. The Coach's
`--allowedTools` lists `mcp__tandem__<name>` for each tool, with `--strict-mcp-config`; no other thread has them. A
teacher process whose tools didn't load says so in the chat and is started again on the next message.

**The secret.** `ag/tool` asks for the header `X-Tandem-Secret`: random per server start, compared in constant time,
never in a page or an event. Without it the answer is 403. A call also carries `TANDEM_EPOCH`, the reset id its
process started under; a call from a process that outlived a reset (the other server's, mid-turn) is refused and
changes nothing (§14).

**The app's own windows.** Every other `ag/…` route, and the assistant's send, compact and reset for an `ag:` thread,
act in the learner's name, so only a window of the app may call them (server.py `page_token`; otherwise 403 with a line
saying how to open Eszett). The proof is a cookie (HttpOnly, SameSite=Strict) holding the workspace's key
(`<workspace>/.eszett-key`, 0600, made once and kept, so a restarted server or the other one sharing the folder takes
the same and an open window keeps working). No page shows the key. A window gets the cookie from the launch link,
`/?launch=<key>`, which `./run.sh` opens in the browser and the Mac app loads, and which redirects to `/` without it.

## 5. The private store

In the learner's progress folder:

| File | Holds |
|---|---|
| `agentic/plan.json` | `{v, timeline, scratch, tasks, confirmed: {uid: {skill: ts}}, units_done: {uid: ts}, seen: {ts, day, prev_day, states, srv}, used, planned, planning, plan_fail, plan_note, container, screen, epoch, handed: {page: [{from, upto, at, sent}]}, handed_ever, fresh_from}` (`handed`: each page's last submissions, the span each took and whether a message carried it yet, §11; `handed_ever`: the learner has submitted something, so the teacher no longer says how; `fresh_from`: a reset with memory, before which nothing is offered to submit) |
| `agentic/chat.jsonl` | Every turn of the conversation, `{ts, role, text, origin, srv, receipts?}`, and a `{role: "compact"}` line where it was compacted (§13) (`origin`: none for the learner, "app" for a report, "canvas" for a card's; `srv`: the server process that wrote it; `receipts`: what a report submitted, §11). A reply's text has one line per tool call in its place, `[name: result]` or `[name refused: why]` (`agentic.MARKER`; the result without the notes it adds after a card's name, `Coach.mark_text`), kept for the recap and recovery; a message sent again by Retry after a turn lost before any answer is logged once (`unanswered`), as the window shows it once; "Earlier messages" shows those that made or opened a card as its pill, and leaves out the others |
| `agentic/cards.md` | The index of the teacher's cards (generated, §6) |
| `agentic/.lock` | The cross-process lock: two servers can run at once (the Mac app and `./run.sh`) |
| `playground/ag-YYYYMMDD.json` | A day's container of the teacher's cards (§6), with its photos in `playground/img/ag-…/` |

Every write goes through `_mutate` (the profile's lock, an `fcntl.flock`, a strict reread, an atomic write through
`de._write`), as `mind.py` does. A file that can't be parsed or isn't the store's shape is never overwritten: writes
are refused, `ag/state` says so, the teacher gets an `app_note` section instead of the plan, and every course page
keeps working.

**Who reads it.**

| Who | Sees the plan |
|---|---|
| The Tandem teacher (the Coach) | Yes: as context sections, and by Read and Grep (`agentic/`, `cards.md`) |
| The daily planner | Yes: in its prompt |
| The learner | Yes: the Memories page's Tandem tab (`GET ag/memory`: notes, tasks, reminders, sections done), where they may remove a task or a reminder |
| The tutor (`de:`), the Playground teacher (`pg:`), the Learner Mind's maintainer, every other `claude_json.ask` with Read | No |

The others' Read rule on the progress folder gets a matching deny, `Read(/<prog>/agentic/**)` in both spellings of the
path (`agentic.deny_rules`; a deny wins over an allow under `--permission-mode dontAsk`). Every process, the Coach
included, also denies `Read(/<prog>/profiles/**)`: in the legacy layout the first learner's folder holds the other
learners' folders and the reset trash. That deny is there whether or not the folder exists yet, since a process keeps
the rules it started with.

The Learner Mind's ingest of an `ag:` thread keeps only the text blocks of the transcript, so the teacher's tool calls
(the plan's among them) and what a Read returned never reach it. The one exception is `remember`, which comes in as a
line "(already noted: …)" so the ingest doesn't apply it twice. The ingest reads the conversation in turn order, the
"[App]" reports included, in chunks. `mind.brief` is given nothing from the plan. `AG_PROMPT` and `PLAN_SYSTEM` tell
both writers that the learner can read the plan: write plainly and kindly, and respect a removal.

## 6. Cards

**A container per day.** The teacher's cards live in a hidden Playground session per local day, `ag-YYYYMMDD`
("From your teacher"), made on demand; `plan.json` `container` names the latest. The Playground's own machinery does
the rest: `add_card`, `submit`, `_record`, the photo search, `pg/assess`, saving as a drill. For a container:

- `Playground.sessions()` leaves it out; `new()` never ends it; `thread(sid)` is the `ag:` thread; `ingest_record`
  skips it (the conversation's own ingest covers it); it can't be deleted (only Reset moves it away).
- No clock, no minutes, no wrap: `plan`, `choice` and `wrap` cards are refused (the teacher steers in the chat).
- One open card at a time. A card's number is never reused in its container (`next_n`), so a ref in the teacher's
  notes always means the same card.
- A card left open past midnight stays the card in play on its own day, workable there and listed first on today's rail
  (`ag/day`'s `live`), until today's container has a card of the teacher's. It never blocks the next card: the
  teacher's next `give_card`, `replace_card` or `repeat_card`, or the learner's Do it again, puts the new card on today's
  canvas and sets the old one aside (`_set_aside`: state `left`, unfinished, kept in the history with its Do it again;
  the tool's result says so, "Set aside: card 2 of 5 Dec (…), left unfinished"). A card set aside while the canvas draws
  it stops what it ran (its countdown, a recording, a conversation), and a late submit of it is answered "This card was
  set aside". The `open_card` section names it with
  its ref until then. Today's open card is set aside only at the teacher's word: `give_card` with `aside: true` (the
  learner wanted to stop it).
- A picture card whose photo isn't found goes from the canvas, and the container keeps it in `failed` (`{n, type,
  title, error, at, told}`): the first canvas that hears of it claims it (`POST ag/failed {sid, n}` → `{tell}`) and tells
  the teacher ("[App] Card 3 couldn't be shown: …"); with no canvas open, the next message's `open_card` says it. Either
  way once. Its pill in the chat goes, as a refused card's does: live in a window that hears it, and from what a window
  saved or Earlier messages drew, by `ag/day`'s `failed` (the rail's load) and `chat_page`, which leaves its marker out.
- The canvas (`language/static/js/playground.js`) shows the card on stage alone: no head, no rail of its own (the chat's
  rail lists the day's cards), no clock, no time line in messages, no End, Continue or Delete, no kickoff and no "Next
  card": the teacher decides what's next.
- A finished card reports itself to the teacher as "[App] Card n (type · title) done (active 4 min). …", the time the
  learner was at it (§11), with a receipt for the chat.

**Page cards.** A page of the course opened in the panel is a card of its day too (§2): the container keeps them beside
the teacher's cards, `pages: [{n, href, scope, title, by, created, updated}]`, one per page (`scope`, agentic.py
`page_key`) and day, numbered with the cards (`next_n`: a number never comes back, a page's or a card's). `page_card(href,
by, title)` makes today's, or points today's at a new address (the teacher's open makes it "teacher"'s, whoever made it
first); `open_page` and the learner's `POST ag/page {href, title}` call it. A page card is no exercise card in the way: one
can be opened while a card of the teacher's is open. Old containers have none.

**The card history.** Every card the teacher ever made stays in its day's container, and every page card.

- `agentic/cards.md`: one line per card, newest first: ref (`ag-YYYYMMDD#n`), day, type, title, level, state and score,
  the result clipped, missed topics, "again of"; a page card's: ref, day, `page`, its name, its page, its address and who
  opened it. Rewritten under the store's lock whenever a container card is added, replaced, gets its photo or is
  submitted, and whenever a page card is made or moves. The Coach greps it; the other tutors' deny covers it.
- `search_cards` and `get_card` search and read the same cards; `open_card` and `repeat_card` bring one back (a page card
  as today's card for its page).
- `GET ag/cards` → `{today, live, days: [{day, sid, cards, done, open, pages}]}`: the days with cards (page cards
  counted), newest first, and the day of a card an earlier day left open (`live`).
- `GET ag/day[?day=]` → `{today, live, day, sid, cards, pages: [{n, href, scope, kind, title, by, created, status}], failed}`:
  one day's cards for the rail (`failed`: its picture cards that never showed). A page card's `status` is what its tick
  shows: `pending` (its rows not submitted yet, today's, with their `label`), `handed` (the submissions made from this card,
  which a claim names by the card's address; one from before claims named theirs, by its day) and `section` (`{unit, key, state}`: the unit section it
  counts for, a step by its address or a rule's grammar, open, ready or done with the teacher). The tick: a dot while
  there is something to submit, a ring when the section is ready, a check once the teacher marked it done (or, quieter,
  once submitted); its tip says them in words.
- The day's cards are the rail (§2); the calendar button in the top bar picks the day (days with cards are marked; today
  is the default and comes back on the next visit). With the panel open, or in a narrow window, picking a day brings its
  last card on stage (another day's last card of the teacher's: a page card there is the page as it is now, today's).
- A past day's cards are for looking back: finished ones with their feedback, unfinished ones not workable there.
  Any of them, a finished one today and one set aside, has **Do it again**: `POST ag/again {ref}` copies it onto today's
  canvas as a new card (refused while today's card is still open; an earlier day's open card is set aside). Nothing is
  sent (R14, R17): the teacher sees it in `open_card` with the next message ("set again by the learner (their Do it
  again) from ag-…#1"), and the card's own report says what it repeats ("a repeat of ag-…#1").
- **What a card keeps** (R12; `cards/kit.js` `keepOf`): while a card of the teacher's is open, what the learner did on it
  is kept in the browser under the card's key (`ag.work.<sid>.<n>.<rev>`, the profile's): the items checked and their
  answers, the picks and matches, the plays of a recording used, the dictation's lines, the questions asked, the takes
  recorded (a writing card's draft is its own, as before). A reload, another card or day on stage, leaving Tandem: the
  card is drawn again as it was. Each card says it for the teacher in a line or a few ("2 of 4 answered: 1. "einen"
  (right); 2. "der" (wrong)"), never the key of what isn't answered: the canvas's `card_progress` section while it is on
  stage, and from the canvas asleep (behind a page card, or the panel closed) through `tandemContext`. Kept only for
  Tandem's cards (a Playground session's and a saved card's are as before), and let go once the card is finished, set
  aside or replaced.
- **A timed card** (`spec.timer`) at zero is checked as it stands, as before; in Tandem its report then waits for the
  learner's own **Submit** under it (R14: nothing goes that they didn't press). Not submitted, it comes with the next
  message (`since_last_time.your_cards`, as not submitted).

**Saving cards.** Every container card, today's or a past day's, has "Save to do again later" (the bookmark), as in
the Playground; saved cards are on the Saved page (`#/de/drills`). `save_drill` marks the source card (`card.drill`) so
the bookmark shows filled and a second save is no duplicate; deleting the drill unmarks it; a replaced card loses the
mark. The teacher knows the learner can save any card and may suggest it.

## 7. Mastery: the gate

A unit's sections are the keys of `de.unit_skills(st, uid)`: words, grammar, read, speak, write, check (those the unit
has). `section_states` gives each `{state, score, bar, hint, step, confirmed_at, slipped}`:

| State | Means |
|---|---|
| `done` | Confirmed by the teacher, and the measure still reaches its bar |
| `ready` | The measure reaches its bar, not confirmed |
| `open` | The measure doesn't reach its bar (`slipped` when it had been confirmed) |

- `confirm(uid, sections)` (the `mark_done` tool) marks each named section that is ready and refuses the others,
  saying score against bar and what to do ("read isn't ready: 0% against a bar of 100% (…)"; words add that a word missed
  needs Review over days, so go on and come back with a `section_ready` reminder). `undo` takes the teacher's marks off
  (the measure untouched); a unit no longer all done loses its `units_done` date. Then stage 1 fires and expires, so a
  reminder waiting for this is due in the same turn.
- **The Check isn't the sign-off.** Passing a unit's Check moves the course's current unit on by itself, as before. A
  unit the course moved past (before the current one, its Check passed or tested out of) that isn't done with the
  teacher stays in `course` as `not_finished_with_you`, one line each with what's open, ready to mark and done, the
  nearest 4 and the rest counted (`_unfinished`: only those shown, and those once done, are measured), until every
  section is done with the teacher; their sections are in `sections_changed` too. The prompt says the teacher decides
  when to go back, and that units passed on their own before Tandem aren't a debt to work off. The dossier calls such a
  unit "Check passed", not "Completed" (`playground._coverage`'s word, the Playground's own unchanged).
- When every section is done, the unit is done with the teacher (`units_done[uid]`, the first time). A unit that gets
  there again after a slip gets its date in the next sweep. One that slipped isn't listed as done meanwhile.
- The unit page's payload (`unit/<id>` and `de.unit_status`) gains `teacher: {skills: {skill: {state, at}}, done_at}`
  only once the learner has used Tandem. A confirmed meter carries a small mark, its title says when ("Confirmed by
  your teacher on 5 Dec", or that it slipped since), and a unit done with the teacher says "Completed with your
  teacher". The course map marks such units quietly. Nothing shows for a learner who never used Tandem.

## 8. The timeline and tasks

**Reminders.** `{id, text, target: {unit?, section?, point?}, due?, when?, until?, created, when_set, status:
waiting | due | done | dropped, notes, fired, closed?}`.

- The teacher gives `in_days` (1 to 365), `on` (a date, at most a year ahead) or `when`; the server stores a fixed
  local date. Due means on or after that day; dates never shift for days away; lateness is shown.
- `when` is one event:

| Event | Fires when |
|---|---|
| `{"unit_done": uid}` | The unit is done with the teacher, or clear in the manual course |
| `{"section_ready": [uid, section]}` | That section's measure reaches its bar |
| `{"activity": kind}` (speak, write, playground, check) | A log line of that kind after the trigger was set (`when_set`), not one of the teacher's own container cards |
| `{"activity": "review"}` | A Review answer after the trigger was set |

- `until` drops it after that day (note "expired"). At most 60 waiting; text at most 240 characters; the newest 12
  notes kept; ids `t` + 6 hex. Closed reminders are forgotten 30 days after closing.
- **Notes** record the learner's own work on the target since the reminder was set: log lines on the unit (and
  section), the unit's conversations and texts, the section reaching its bar, and answers on the grammar point (one
  line a day, its count kept current). Each piece of work is noted once.

**Tasks.** `{id, text, why, target, from, created, status: open | done | deferred | dropped, day, by, closed?}`, ids `k`
+ 6 hex. The planner makes at most 5 open a day; with the teacher's own, at most 8 open. Closed tasks are forgotten
after 30 days.

**Who changes them.**

| Who | What |
|---|---|
| Stage 1 (code, §9) | Fires due reminders, drops expired ones, adds notes |
| The planner (once a day, §9) | Keeps, drops, adds and carries tasks; leaves what the teacher did today alone |
| The teacher (its tools, any time) | Adds, edits, closes, defers and reopens tasks; sets, edits, closes, moves and reopens reminders; rewrites the scratchpad |
| The learner (Memories) | Removes an open task or reminder: `POST ag/memory/remove {kind, id}` sets it dropped with `removed_by: "learner"`; the teacher hears of it in `since_last_time` |
| Reset with memory (§14) | Empties the plan |

## 9. The daily planner

**Stage 1: `sweep`** (code only, idempotent, cheap). Runs when `Agentic` is created for a learner who used Tandem,
on every `GET ag/state`, before the planner, and when the day's watch sees a new date while the server runs; and
(`fire`) with every message's sections, so a reminder whose event came with the work a message carries is due in that
message, in `mark_done` and the plan tools' own change, and for the Memories page. When it fired or expired something
the windows hear `de.agentic {do: "refresh"}`. **The
day's watch** (`_arm`, `_midnight`) ticks at 5 minutes past local midnight and every `DAY_TICK` (15 min) in between: a
timer counts on the monotonic clock, which stands still while a Mac sleeps, so each tick looks at the wall clock. Each
plan change also fires and expires (a reminder set for today is due at once). It reads the log only as far back as a
waiting event or a reminder's last look needs.

**Stage 2: `plan_day`** (one Claude call a day). Its role is to consolidate yesterday and start the day; during the
day the teacher owns the plan.

- Once per local date (`planned`). Claimed under the lock with `planning: ts`, so two servers never both run it; a
  claim older than 10 minutes is a planner that died and is taken over. The call runs on a background thread and never
  blocks a request. When the app quits, a planner of its own still running gives its claim back.
- Started by `GET ag/state` (not with `?peek=1`) and `POST ag/enter`, and by the app itself (R32, "whenever the app
  runs"): when the profile's `Agentic` is created (the app's first request for that learner) and at each tick of the
  day's watch. The app plans by itself only for a learner who used Tandem yesterday or today (`PLAN_AUTO_DAYS`): after
  days away the plan waits for them to come back (entering Tandem or writing plans the day, and holds the first
  message), so nights of an absence don't each rewrite a list nobody works on. Skipped once Tandem has gone unused for
  7 days (the last turn, else the last entry); entering Tandem is use, so it plans again. Never in a lesson going on
  across midnight (the learner's messages, each within `LESSON_LIVE`, 30 min, of the next and the last that recent, going
  back to one from before midnight: `_lesson_since`), however many they wrote after it: no new list in the middle of it
  and no message held for one; the watch, or the Plan, plans once they pause.
- Failures are kept in the store (`plan_fail`) and back off: 10 minutes, then an hour, then 4 hours, then the next
  day (the watch tries again once a back-off has passed). They never break the chat: without a plan the teacher still
  has stage 1's result and the course, and its `tasks` say the plan couldn't be made, so it plans the day itself.
- `claude_json.ask` with the background model, no tools, a 180 s timeout. `PLAN_SYSTEM` describes the job; the prompt
  is data, never instructions: today, the time and when the learner last wrote, the last Tandem day, the course (as the
  teacher sees it), what happened since the teacher's last turn, due reminders with ids, targets, lateness and notes,
  the waiting count, open and deferred tasks from earlier days, a card of the teacher's still open (one an earlier day
  left, which the teacher's next card sets aside), tasks closed since the start of the last Tandem day (and in the last
  3 days: after days away, what that day finished is what not to repeat), what the learner removed on their Memories
  page in the last 30 days (tasks and reminders: never brought back, `PLAN_SYSTEM`), review cards due, the scratchpad,
  `de.mind.brief`. It is told to reuse
  first, as the teacher is: a re-check or a probe names the course's own page (the rule's practice, the unit's step, the
  mixed review, Review), a short card only when the course has nothing for it.
- The answer `{keep: [id], drop: [id], add: [{text, why, target?, from?}], note}` is checked in every part (`_land`):
  ids must be open or deferred tasks from earlier days; an added task needs text, a target that exists in the course
  and a `from` that is a live reminder; an added task whose text is one the learner removed (however cased or
  punctuated, or nearly) is refused. What the teacher added or changed today, or in the last 6 hours (a lesson across
  midnight), is left as it is and comes first.
  Then: added, kept, and the rest carried over while there is room; what has no room is dropped (`closed_by:
  "planner"`). Kept tasks keep their ids. The note reaches the teacher with the tasks.
- `de.agentic {profile, planned, tasks}` when a plan lands; `{profile, planned: null, failed: true}` when a run ends
  without one. A run that outlived a reset with memory (its epoch changed) says nothing: the new run's plan is what a
  page waits for.

**The day's first message waits.** Once a local day, before the first message is sent, the page calls `POST
ag/enter` (writing to the teacher is use). When its `plan_wait` says a plan is on its way, the message shows at once
with "Your teacher is preparing today's plan…" in place of "Thinking…", and goes once the plan's own `de.agentic`
arrives (one that says `planned`: a submission's or a tool's event doesn't end it). A failed run, a planner no longer on it
(asked every 5 s with `?peek=1`) or 90 seconds end the wait. Stop, or leaving Tandem, cancels it and puts the text back
in the box. It holds every message, the learner's and the app's (a submission, a card's report: `tell` goes through
`send`). A reset (`assistant.reset`, from any window) makes the window ask again before its next message, so the first
one after "reset everything" waits for the new plan.

## 10. What the teacher is told each turn

`Coach.context_block` merges the server's sections with the page's: the page's `exam_mode` first (a running test
never falls past the cap), then the server's sections, then the page's lines about the panel (`PAGE_FIRST`: `panel`,
then `closed`, each cut to its length), then the rest of the page's (one named like a server section is
prefixed `page_`). It calls `tutor_base.context_block` with a cap of 14000 characters. Sections are hashed like the
page's, so only what changed is sent, and all of it again after a compaction. The page's `reported_upto` is taken out
first and is never a section (§11).

`today`, `now`, `course`, `open_card`, `tasks`, `timeline`, `scratchpad` and `reviews` are always there, with a value
that says so when there is nothing ("none open today", "nothing due or waiting", "empty", "none due", "none: every
card of yours is finished"): one that empties arrives as a change, never as "No longer on screen".
`since_last_time`, `missed_chat` and `recent_chat` come and go: when they have nothing to say they are left out. They
are never compared with what was sent before (their hashes are dropped every time): each says what happened since the
teacher's last turn, so the same text again is new news (one more review answer reads like the last one).

| Section | Content |
|---|---|
| `today` | Date, weekday, and the last day before today with a Tandem turn ("yesterday", "N days ago", or "none before today: this is your first day together") |
| `now` | The local time, 24 h, with the part of the day ("08:15 (morning)"; night is 22:00 to 05:00), and, when the learner's last message is more than 20 minutes old, how long ago ("3 h 20 min ago", "yesterday at 21:40", "N days ago (date at HH:MM)"). Changes every message, by design |
| `since_last_time` | What happened since the teacher's last turn that no delivered "[App]" message told: `away` (a new date and at least 6 hours), `their_work` (submissions, one line each, with when: "14:05" today, "Thu 3 Dec 21:40" before), `your_cards` (the teacher's cards finished that no canvas message reported, or that their clock checked and the learner didn't submit, §11), `seen_in_passing` (practice not submitted: what came to its end, each with when, then what is under way summed up, with the span it took: words learnt, exercises, a text's questions and review or vocabulary answers, a step's mark passed), `removed_by_the_learner`, `reminders_expired` (the teacher's reminders whose `until` passed since, "never due while they were here" when so: told once, to the planner too), `sections_changed` (the current unit's, the units not finished with the teacher and the confirmed units'), `where_they_stand` (every other unit they worked on, each section against its bar: a Check passed on their own moves `course` on to the next unit while this one may still have sections open or ready to mark). §11 |
| `missed_chat` | Turns that went to the other server's teacher since this server's last turn (the Mac app and `./run.sh` each run their own Claude process for the one conversation), so this teacher hears what was said there |
| `course` | Level, the current unit with each section's state and score against bar, its grammar rules with their ids (`grammar_rules`, the ids a rule's address needs) and the next unit's, the next unit, `not_finished_with_you` (§7), sections that slipped elsewhere, units done with the teacher |
| `open_card` | The teacher's card that isn't finished yet (today's, with "set again by the learner" when it is their Do it again; or one an earlier day left open, with its ref, which the next card sets aside), that the learner may have closed it, and a card that never showed (its photo wasn't found) since the teacher's last turn, unless the canvas told it |
| `tasks` | Today's open tasks with ids, why, their target with the page that opens it ("[target a1-04 grammar <id>: #/de/grammar/a1-04/<id>]"), "added by you", the reminder they come from, the day they were made if not today, and the planner's note; then "Done today: …", "Deferred today: …", "Dropped today: …" (ids and texts: a summary may have lost them, and a deferred one reopens by its id), "Removed by the learner lately (don't bring back as it was): …" (14 days), and where today's plan stands when it isn't made: "Today's plan is still being prepared: these are from earlier days…", or "Today's plan couldn't be made (…): plan the day yourself with add_task when it helps". "Today's plan is being prepared." alone while a planner holds a live claim and nothing is open; "none open today" first when nothing is open |
| `timeline` | Due reminders (the first 10, with ids, how late, notes), then the waiting ones soonest first with their day or trigger (the first 15); the rest counted with a pointer to `list_reminders` (never the store's file, which is the whole store) |
| `scratchpad` | The teacher's own notes |
| `reviews` | Review cards due |
| `learner_mind_now` | Only once what the course knows about the learner (`mind.brief("teacher")`) differs from the brief in today's system prompt (rendered once a day): the brief as it is now, sent again only when it changes, its going never "no longer on screen". The page's `learner_mind` `mind_rev` says it changed; the prompt says what both mean |
| `recent_chat` | Only when the thread has no session but `chat.jsonl` has turns (a lost session): the last 12 turns, clipped, each with when ("Learner (21:40): …"), with the replies' tool lines, so the conversation goes on |
| `panel` (the page's) | The card on stage, from every Tandem message (teacher-mode.js `tandemContext`): `card 3 of today on stage: "Hallo! · Grammar", a page of the course (#/de/unit/a1-01/grammar), which you opened.`, `card 2 of today on stage: your card "Der neue Nachbar".`, a plain view over a card (`the learner is looking at "Dictionary" in the panel, which isn't a card; card 3 of today is under it: …`), `closed: the chat alone. When it opens again it shows card 3 of today: …`, or `nothing open: the chat alone`. For a page card with a Submit the page also sends its page (`stage_scope`, never a section) and the Coach adds where the learner stands in it (R12, `Agentic.stage_work`): `Not submitted yet since their last submission: 12 exercises in the grammar rule …, 3 wrong.`, or that nothing was done on it. The page's own sections after it are the card on stage's |
| `card_progress` (the page's) | What the learner did on the teacher's open card so far, as the card keeps it (R12, §6): `2 of 4 answered: 1. "einen" (right); 2. "der" (wrong)`, a draft's words, the plays used. From the canvas on stage, or, while it waits behind another card or the panel is closed, from the canvas asleep ("Your card that is open, not on stage now: …") |

A section that can't be put together is replaced by one `app_note` saying so; the conversation goes on (a plan entry
stage 1 can't read too: `fire` never refuses the message).

**Cursors.** `seen.ts` (with the section states then) moves forward at every learner message, after it was written to
the process, and goes back when the turn ends before any answer (`on_turn_lost`, §3). Each server process also keeps its own cursor, the time and section states of its own last turn: when
the other server's teacher had the last turn, `since_last_time` reports from this process's own cursor, so neither
teacher misses work that happened while the other was talking.

## 11. Reports from the app

The teacher hears of the learner's work when the learner **submits it**: a practice page sends nothing by itself,
however far they get. Only something that is an answer in itself (a unit's Check, a writing task's feedback, a
conversation ended with its feedback, a test part, a card of the teacher's) reports on its own submit.

**One table.** `Agentic.ACTIVITY` (agentic.py, next to `report()`) classes every kind of line `DeutschAPI.log` writes,
and the answers that write none, as `done`, `handin`, `progress`, `card` or `none`, by one test: did the learner press
something that means "this is my answer, judge it"? `report()`, `handin()`, `since_last_time` and the page's
`onActivity` all read it: `DeutschAPI.log` publishes `de.activity {profile, type, ts, signal, tandem?}` with the line's class
(`Agentic.activity_class`), and the answers publish `signal: "progress"`. `tandem` says whether the window the work was
done in is in Tandem: every request carries `X-Tandem` (teacher-mode.js, `DeutschAPI.window`), and a line written from a
window of the manual course says `tandem: false`, a line a job logs from its own thread too (writing feedback, a
conversation's end: `DeutschAPI._job` runs it under the window it was asked from). A Tandem window asks for a report only for its own submissions; one
made in the manual course is never a report's, even with Tandem open in another window: it goes with the next message
as `their_work`, in silence (R11).

- `done`: a submission with a result. Reported now, by itself (`ag/report`).
- `handin`: the natural end of practice that has no submit of its own (a batch, a set, a sitting, a step marked done).
  Nothing by itself: it goes with the page's Submit.
- `progress`: part of something under way (words saved midway, an answer). The same, summed up.
- `card`: a card of the teacher's (its line, and a conversation run for it). The canvas reports it.
- `none`: not the learner's work (housekeeping, Claude writing questions).

| Kind | Class | Why |
|---|---|---|
| `step` | progress without `end`; with `end`, done for `write`, `speak` and `check` (`SUBMIT_STEPS`), else handin | A writing task's feedback, a speaking mission's conversation and the Check are submissions (the step goes with the text, conversation or check it was part of). Words, grammar, read and Sounds' "Mark as done" end practice. The grammar step's 80% mark and Sounds' half tried are milestones on the way (`STEP_MARKS`) |
| `words` | handin with `end`, else progress | Saved every 5 words; the batch's last save says `end`, with `batch` (its count) and `secs`; each save keeps the words missed the first time (`missed`). Learning words has no submit. A word bank pack's is named by its title |
| `sitting` | handin | In Tandem only, a page whose sitting reached its end says so (`POST sitting {what, n, wrong, secs, title?, where?, href?}`, common.js `sittingDone`): Review's queue empty, Vocabulary's exercise finished, an exercise set's end reached after answering (a unit's points and More practice, a rule's fresh set, cheat-sheet practice). Reaching the end isn't submitting: the learner may go on |
| `check` | done; handin for a mixed review | A unit's Check and Test out's are submissions; a mixed review is practice, logged as a check when it ends ("mixed review after <unit>"). Its line keeps the points it missed (`missed`) and its try (`at`) |
| `testout` | done | Part of the check, text or conversation that settled it |
| `speak` | done; none with `turns: 0` or a saved drill's or Playground card's `src`; card with a teacher's card's `src` | "End & feedback" is a submission. Now with `id, turns, mins, mode, unit?, src?`. A conversation run for any card is that card's: its `playground` line reports it |
| `write` | done | Asking for feedback on a text; now with `id, words, unit?, band?, secs?` |
| `playground` | done, card for the teacher's container | A Playground or saved card's own submit |
| `level`, `tests` | done | Submitted for a score; `tests` housekeeping ("added", "replaced", "deleted") is none. The written test's line keeps `missed` and `at` |
| `input` | handin | Time logged, a podcast lesson ticked as heard, a unit's real item (`unit`): the learner says they did it, nothing to judge |
| `sheet-practice`, `leech`, `clear`, `levels`, `unparked` | none | Claude writing questions, housekeeping |
| `review`, `vocab`, `answer` | progress | `reviews.jsonl`, `vocab.json`'s attempts, `answers.jsonl` (`DeutschAPI.log_answer`: one exercise or question answered, `{ts, where, ok, key, topic, item, answer, expected, judged?}`; no log line, so the course's own activity list is as before). `where`: a unit's grammar `unit:<id>`, its text's questions `read:<id>`, a rule `grammar:<unit>/<rule>`, a cheat sheet `sheet:<id>/<block>`, a mixed review `mix:<unit>`, a grammar card `explainer:<id>`, a Listen & read text's questions `input:<id>` (the last three, the unit's text and the mixed review are logged per answer only for this: `POST unit/<id>/read/answer`, `mix/<unit>/answer`, `reader/<id>/answer`). `judged`: Claude's word on an answer given a moment ago ("I think mine is right too", from every page): `_answer_rows` makes it that answer's verdict, so a disputed exercise is one exercise |

A section of the unit crossing its bar is no signal of its own: the submission (or a report, or the next message's
`course` and `sections_changed`) says where it stands. `mark_done` still works only while the measure says ready.

**The page asks, the server decides.** `teacher-mode.js` asks `GET ag/report?after=<the window's cursor>` once the
lines have been quiet for 1.5 s after a `done` (a piece of work's lines can come in two requests: a writing task's
feedback, then its step; a conversation's end, then its exam part), each further line starting the wait again, but
never more than 6 s after the first; never for `handin`, `progress`, `card` or `none` (those only bring the Submit's
count up to date); and at once when the route changes. There is no quiet-minute timer.

**`report(after)` → `{text, upto, receipts}`.** It starts after the latest of `after`, the claim (`_claimed`: what a
report handed out, or a message's `since_last_time` told, `told_until`) and the teacher's last turn (`seen.ts`), so
nothing is told twice. The submissions, each a group of the lines of one piece of work (`_digest`: a step, Test out or
a Prüfung or practice test part joins the check, text or conversation it was part of, within `SINCE_CHUNK`), one line
each for the teacher and one receipt each for the chat: `[App] The learner finished:` and the lines (a Check's, a mixed
review's or the written test's with the points it missed), then where the touched units and the current unit stand. With none: `""`, and nothing is claimed. Times are the learner's active time
where the app knows it (a text's since it opened or since its last feedback, a conversation's own minutes); nothing is
said when none is known.

**Submit.** A page card of a practice page (a unit's steps, a grammar rule and its practice, a cheat sheet's practice, a
grammar card's exercises, a word bank level, Review, Vocabulary, a mixed review, Listen & read and each of its texts) on
stage carries its own "Submit" in the card's
foot, under its page at the right: a small primary button with what it would send ("Submit · 12 exercises", "Submit ·
30 words"; the word alone when the card is under 420px), shown only while that page has something not submitted yet.
Its accessible name says the same ("Submit to your teacher: 12 exercises"); there is no shortcut. While it goes and for
a moment after ("Submitting…", "Submitted") it is `aria-disabled`, not disabled, so a keyboard press keeps its focus.
The panel's header has none. Where a page reaches
a natural end in Tandem it offers the same quietly ("Submit to your teacher", a ghost button, common.js
`handInSpot`): beside an exercise set's next actions ("10 of 10 done", a mixed review's end, a grammar card's set), under a
Listen & read text's result once its questions are through, beside the read step's
next step once all its questions are answered, beside Sounds' "Mark as done" once pressed, at the Real German step's
end once an item is marked done or a lesson ticked there, and on a line below the buttons of a words step or a word bank
pack drawn again after a batch ended (unit.js `batchEnded`/`afterBatch`), of Review's end and of Vocabulary's end (rows
whose buttons share their width keep them as they are). Never where nothing ended: a visit to the read step shows none
until its text is through. Outside Tandem there is none: the manual course's buttons are as they were.

- **Scoped to the card on stage.** A page card's scope is its page's key (`pageKey`, `page_key`), and every row of practice maps to one
  (`Agentic._scope_of`): a unit's section `unit:<id>/<step>` (its words `/words`, its points' exercises `/grammar`, its
  text's questions `/read`, its steps by name, its real items `/real`; a card from before section cards, `unit:<id>`,
  takes every section's work no section card took), `grammar:<unit>/<rule>`
  (the rule's fresh exercises), `sheet:<id>` (its blocks' practice), `explainer:<id>` (a grammar card's exercises),
  `words:<level>` (a pack's words), `review`, `vocab`, `mix:<unit>` (its answers midway, then its end), `input:<id>` (a
  text's questions), `input` (time logged; a podcast lesson ticked on a unit's Real German step says its `unit`, and is
  that unit's section). Submit sends that page's only, never what waits on the other cards. It is the page's, not the window's:
  practice done on it in another window, or in the manual course before Tandem, is in the same submission.
- **`GET ag/handin?scope=`** → `{scope, n, label}`: what the button would send (`n` rows not submitted, `label`
  the short count). The page asks when the card on stage changes, after each `handin` or `progress` line (0.6 s after the
  last), and when a page puts its offer in place.
- **`POST ag/handin {scope, secs?, href?}`** → `{text, from, upto, receipts, scope}` (the claim keeps `card`, the card's
  address it came from): the page's rows of class `handin`
  and `progress` in `(from, upto]`, `from` being the later of its last submission that stands and `HANDIN_SPAN` (12 h) ago,
  finished or not, as one message: `[App] The learner handed
  in their work on <page> (active 9 min):`, a line per kind ("Grammar: Wechselpräpositionen: 20 exercises, 16 right
  (80%); 2 sets finished", "Questions on Listen & read · Im Park: 2 of 4 answered, 1 right", "Words, Hallo! (a1-01): 30
  words learnt, 2 batches finished; missed the first time: der Tisch, die Lampe", "Review: 24 cards, 2 Again (der Tisch,
  gehen); the sitting reached its end", "The read and listen step is done, 5 of 6 questions right", a mark passed on the
  way), what was missed ("Missed: "Ich ___ aus Berlin.", they wrote "bin", key "komme" (Verben); …", the first
  `HANDIN_MISSED`, the rest counted by point), the section each counts for against its bar ("The grammar section of … is
  at 78%, its bar is 75%: ready"), then where the unit stands. It says only what the rows show: a set or a sitting
  reaching its end when its line is there, never that one didn't (practice in the manual course writes no such line).
  And one receipt (`kind: "handin"`, the page's title, what it was, the main result in the learner's words, never a
  section's state, which is the teacher's and in Details; the score, the active time, the card's address,
  `#/de/tandem/cards/<day>/<n>`, so the receipt opens the card it came from; a finished mixed review's opens its result). The active time is the larger of the page's own
  since its last submission (`secs`: the study clock less the time it slept behind another card, common.js `pageSecs`) and
  the rows' (a batch's, a set's). Nothing new: `""`, and nothing is claimed.
- **Once.** The claim is the store's (`plan.json` `handed: {scope: [{from, upto, at, sent}]}`, a page's last
  `HANDED_KEEP`, under its lock): a second press, another window or the other server finds nothing. After a submission the
  button shows "Submitted" for a moment, then goes until more is done. The page sends the text with `tell(text,
  agThread(), "app", {handed_in: [{scope, from, upto}], receipts})`; the Coach notes it (`note_handed`) before it puts
  `since_last_time` together: under the store's lock the claim becomes `sent`, and this process keeps its span too, so
  the message that carries it doesn't repeat it.
- **Provisional until it goes.** The message may wait in the page's queue while the teacher answers. `tell` says
  whether it reached the server (a promise): when the send fails, or the queue drops it (Tandem left meanwhile), the page
  lets its claim go at once (`POST ag/handin/release {scope, upto}`), says so ("Your submission didn't reach your teacher.
  It's there to submit again.") and the count comes back. A claim is `sent` only once the message was written to the
  teacher's process (`on_turn`). One lost with the window (a reload while it waited) stands for `HANDIN_HOLD` (15 min),
  then is let go. A submission that never went takes nothing out of `since_last_time` either. Retry on a failed reply sends
  an app's message again with what it carried (its receipts, its submission).
- **After a reset with memory** nothing from before it is offered to submit (`fresh_from`): the new teacher hears of
  that work, if at all, in passing.

**Claimed isn't told.** The page keeps `upto` as its cursor and sends the text with `tell(text, agThread, "app",
{reported_upto, receipts})`; `tell` queues while the teacher is answering, and two reports waiting for the same answer
go as one message (the texts joined, the earlier one's "where it stands" left to the later one's, the receipts
stacked, the higher `reported_upto`): sent apart, the first would carry only its own cursor, and the second's work
would go with it as `since_last_time` and then be told again. `reported_upto` goes with the message's
context, never shown to the teacher: the Coach notes it (`note_reported`) before it puts `since_last_time` together. A
report fetched and never sent is told in `since_last_time` instead. Leaving Tandem drops a report still waiting.

**What goes with the next message.** `since_last_time` holds, since the teacher's last turn: `their_work` (submissions no
delivered report told: in the manual course, or a dropped report), `seen_in_passing` (the practice not submitted: what
came to its end, "Exercises, Verben in Hallo! (a1-01): the set finished, 5 of 6 right", then what is under way, summed
up, "20 words learnt in Hallo! (a1-01); 6 exercises in the grammar rule … (a1-01), 2 wrong; 14 review answers, 2
Again"), `removed_by_the_learner`, `sections_changed` (from what a delivered report said, when one came after the turn)
and `away`. Practice a submission took is left out, only within the span it took (`_taken`: `(from, upto]` of each sent
claim, and this process's own): practice on the page from before that span (older than `HANDIN_SPAN`, say) was never
submitted and stays here; a submission claimed and never sent leaves its work here. Practice that rode with a
message is still the page's to submit later (a submission covers everything since the page's last one), and once handed
in it isn't repeated. Building it moves the claim (`told_until`), so a report asked for a moment later doesn't repeat
a submission. The prompt tells the teacher the difference: submitted is judged and reacted to; seen in passing is
known, mentioned only when it helps with what the learner asked, never judged as a result.

**The teacher's cards.** A card reports itself from the canvas (`[App] Card 2 (dialogue · Der neue Nachbar) done
(active 6 min). …`, origin "canvas"), with its receipt (`playground.js cardReceipt`). Its active time is the card's own
conversation minutes (a dialogue or role-play), else the study clock from the learner's first touch of the card to
its submission; a card touched before a reload says no time. A conversation run for a card carries the card's `src` from
`voice/start` (cards/speak.js; the dialogue's through `de.guided.card` to the Speak page), so its `speak` line is the
card's and never a report of its own. A dialogue or role-play ended with nothing said hands nothing in: the voice
session goes, and the card stays open to start again (only a teacher's card: a Playground or saved card is submitted
with its 0 turns, as before). A card done again says what it repeats ("a repeat of ag-20261205#1"); one its clock
checked says so. The message names its card (`card_reported: [ref]`, popped from the context by the Coach, never a
section): the card is marked `reported`, and `since_last_time.your_cards` tells only the teacher's cards finished since
its last turn that no message reported (the message was lost: a reload or leaving Tandem while it waited, a failed send)
or that the learner left unhanded after its clock ran out.

**A card's guided dialogue** runs on the Speak page, in the card's place: Start goes to
`#/de/speak?mode=guided&help=…&card=<day>.<n>`, whose page key is the canvas's (`cards`), so the dialogue is drawn in
the canvas's box (the panel's head still names the card, nothing new on the rail), and its end goes back to the card,
which draws the canvas afresh: the card submits its review then, as in the Playground. A canvas that wakes or takes
another card submits a dialogue that ended meanwhile too (`handGuided`), so nothing waits for a reload.

**In the chat** (assistant.js `receiptsEntry`): a message that carries receipts is drawn on the learner's side, one
receipt per thing submitted, stacked in one group, on the user bubble's surface: a first line saying what it was
("Der neue Nachbar · Guided dialogue", "Hallo! · Words", "Review · 24 cards", "Hallo! · Check"; "Doing again: Der neue Nachbar" only in an
older log, from when Do it again sent a message), a
quiet second line with how it went (a score badge, "2 of 5 turns · 2 right", "15 words learnt", the active time). Each
is a link to what it was (the card it came from: a card of the teacher's or a page card, on its own day), named in one sentence ("Submitted Der neue
Nachbar (guided dialogue): 40%, 2 of 5 turns, 2 right, 6 min. Opens it."; a Check's, a mixed review's and the written
level test's open that try's result, `?try=<when>` (unit.js, mix.js, path.js: the score, when, the points to look at
again, `common.js pastResult`; the page's own start stays); one with no address is a labelled group; a
"ready" receipt from an older log, when a section crossing its bar was still a signal, is drawn as it was). "Details" under the group shows exactly what the teacher
was told, closed by default. A receipt is `{kind, title, what, result, score?, secs?, href?}`, checked by
`assistant.receipts_of` (at most 8, short strings, an address inside the app only); it is published with
`assistant.user`, kept on the chat entry, and in `chat.jsonl`, so a reload and "Earlier messages" draw the same
receipt. Receipts stay, like the teacher's card pills. An "[App]" message without receipts (one from before them, a
card that couldn't be shown) stays the quiet event line, expandable to the full text.

**Leaving a card sends nothing.** The learner may go to another card, follow a link inside one, or close the panel
whenever they like; none of it is told as "closed" or "left unfinished". The status goes with their next message:
`panel` says which card is on stage (and for a page card the work on it not submitted yet), the page's own context what
is on it, the `open_card` section whether a card of the teacher's still waits, and `since_last_time` what they did
there, seen in passing.

## 12. Time

- `today` says when they last talked; `now` gives the time of day and how long since the learner's last message;
  `since_last_time` says how long they were away (a chat across midnight isn't away).
- Reports say how long the learner was actually at it, where the app knows it (§11); otherwise nothing.
- The prompt's Time section: greet for the time of day; late at night or short on time, keep it short and small; after
  hours away within a day, a quick "welcome back" and re-check what was open. After days away: read
  `since_last_time`, warm up on what slipped, and merge, drop or move overdue reminders rather than replay them all.
- Reminders are fixed dates in local time; the planner runs once per local date; the system prompt is rendered once per
  local date.

## 13. The chat and its log

- **No raw markdown while a reply streams** (R10, `assistant.js settleStream`, every chat's): before each render the
  text so far is settled: a table is held until its separator row has as many cells as its header, a line of only its
  marker (a heading's #, a bullet, a number, a rule's dashes) is held, a link not closed shows as its words, and every
  span still open (code, `**`, `*`, `__`, `_`, `~~`) is closed at the end, the innermost first, or dropped when its
  marker is the last thing in. A finished reply is never settled.
- **Tool calls in the chat** (`static/js/assistant.js` `toolMark`, `ag:` threads only): `assistant.py` publishes
  `assistant.tool_start`, `assistant.tool` and `assistant.tool_result` (with the result's text for `mcp__tandem__*`
  calls). Only what the learner can click stays in the chat; the teacher's own words are the trace of the rest.
  - **A card** (`give_card`, `replace_card`, `repeat_card`, `open_card`, and `open_page`, whose page is a card of the
    day) is one pill, one line tall (`a.tm-pill`): while a card is made or opened (from `tool_start` to its result),
    three dots turn in a triangle with
    fading trails and a light circles the pill's hairline; its words say "Writing your card…" ("Rewriting your card…",
    "Setting the card again…", "Opening a card…"), then the card's title once the call's input is in. When the card is on the canvas the same pill settles: the dots
    spiral into one quiet dot, the light fades out, the words cross-fade to "Der neue Nachbar · Essay · A2", and it is
    a link to the card on its own day, which the result names ("Card 2 (ag-YYYYMMDD#2) on the canvas: …"), named
    "Open card 2: …". It stays as that card's mark, after a reload too (drawn settled, without the animation). A card
    set again or opened has the settled pill at once; its kind and level are looked up from its day's container once.
    A card refused fades out and is gone.
  - **A page card** (`open_page`, or a page card opened or set again) is the same pill with an arrow ("Opening a page…"
    while it goes), settled to the page's name ("Hallo! · Words"), a link to its card ("Card 3 (ag-YYYYMMDD#3) opened
    beside the chat: …" names it; a result from before page cards, "Opened: …", links to its page).
  - **Everything else** (`mark_done`, `remember`, `add_reminder`, `update_reminder`, `list_reminders`, `add_task`,
    `update_task`, `write_notes`, `search_cards`, `get_card`) leaves nothing (R26): while it runs, the reply's one
    working line, "Thinking…", says the action instead, in plain words (`TANDEM_ACTION`: "Saving a note…", "Setting a
    reminder…", "Saving a memory…", "Marking the section…", "Looking through earlier cards…"), then goes back to
    "Thinking…" or gives way to the reply. No line of its own, nothing left in the chat afterwards, after a reload or in
    "Earlier messages" either. Its effects show where they belong (the server's `de.agentic` refresh: the Plan overview,
    the unit's meters, the rail's ticks, Memories). A reply that was only such calls, with no words, shows nothing at all
    (`.msg.is-empty`: not even its gap). The system prompt tells the teacher so: only a card shows, every other result is
    read by it alone, so it says in its own words what changed or why something was refused.
  - Each call has one element (by its id) that `renderEntry` puts back each time the reply is redrawn as its text
    streams in, so nothing restarts. Everything that moves is drawn by one `requestAnimationFrame` loop from the clock
    (not CSS animations, which a browser restarts when the element is moved), running only while something moves. With
    reduced motion: still dots, settled at once, and what goes is gone at once. When a conversation is reset, or its
    entries are trimmed after a compaction, the elements of calls no longer in any thread are let go (`pruneMarks`).
- A stray tagged fence in a Tandem reply (`show`, `card`, `done`, `plan`, `mind`, `action`) is hidden, never applied,
  and the window that sent the message tells the teacher once ("[From the app, not the learner] …: give it with
  give_card now", `strayFence`, at most twice in a row), so a card written as a block isn't waited for. The learner's
  chat shows only its neutral line ("Sent back to your teacher: Your teacher is putting that on a card"). The tutor and the
  Playground teacher keep their blocks.
- **The log.** `chat.jsonl` (§5) is the visible log. The browser keeps the latest 150 entries; "Earlier messages" at
  the top loads older ones from `GET ag/chat?before=<n>&limit=50`: the words, and in their places the pills of the
  cards a reply made or opened (`parts`, from the log's marker lines, `agentic.MARK_TOOLS`; settled, linking to the card,
  their kind and level looked up once), so a card's pill stays in the chat for good (R25, R26); the other calls leave
  nothing there either, and a reply of only those isn't shown. Where the browser's entries start in the log is found by
  counting its messages back from the end (every message went through the log first).
- **After a compaction** (`assistant.compacted`; Claude Code compacts by itself when the conversation is long) every
  entry before it leaves the window's chat and what it saves: the chat starts at the "Conversation compacted" line (put
  before the message it came with, when it came by itself), and "Earlier messages" above it loads the older turns from
  the log again, starting over from there so none is shown twice or skipped. A window that wasn't there to hear it
  (closed, or reloading) does the same when it draws the chat (`missedCompaction`): the log's `compact` line says where
  (`ag/chat`'s `start`, the n where the chat begins, and `start_users`, its messages from there), and the window's own
  messages are matched to the log's by counting them back from the end; a window that came back while a reply was
  coming does it, and fills in a lost reply, once that reply ends (`recheckEarlier`). While Claude Code compacts (its status
  "compacting", until the status ends or its boundary) the assistant's watch allows `COMPACT_LIMIT` (20 min) of silence
  instead of 5 minutes. The teacher, summarised in the middle of a turn, reads the sections the message lists as
  unchanged with `get_state`; the next message carries them all again. The learner's place stays: at the end if
  they were there, else what they were reading stays where it is on screen as far as what's left allows. The Tutor's
  chat keeps its history after a compaction.
- **Lost replies.** A reply the page lost (the tab closed or reloaded while it came: "Interrupted") is filled in from
  the log when Tandem opens again, matched to its message by place, with the pills of the cards it made or opened (the
  log's `parts`), whether or not this window saw their calls come.
- **A lost session.** When Claude Code no longer has the conversation, the message goes again at once in a new one
  (`RESEND_LOST`), with `recent_chat` (the last turns) and the catch-up it carried (§3); the learner sees the answer, not
  an error. A turn that ends in another way before any answer puts back what its message moved, so Retry or the next
  message tells it again.

## 14. Reset and the trash

Settings → Tandem → "Reset Tandem…" opens a modal with two choices, "The conversation only" (the default) and "The
conversation and its memory", and a danger "Reset". It calls `POST ag/reset {memory}` (server.py) →
`Agentic.reset` → `{trash, memory, moved: [names]}`. Nothing is deleted: everything goes under the store's lock to
`<profiles base>/profiles/.trash/tandem-<pid>-<YYYYmmdd-HHMMSS>-<random>/`, beside the profile folders and outside
every Read rule (in the legacy layout the `profiles/**` deny keeps it out).

| | The conversation only | The conversation and its memory |
|---|---|---|
| `chat.jsonl` | Moved to the trash | Moved to the trash |
| What the teacher had seen | `seen.ts`, `states`, `srv` and `screen` forgotten; the day history (`seen.day`, `prev_day`) kept, so `today` still knows when they last talked | Forgotten with the plan |
| Plan, notes, tasks, reminders, sections done | Kept | `plan.json` copied to the trash and emptied (`used` stays); one that can't be read is moved as it is |
| The teacher's cards | Kept | `cards.md` and every `playground/ag-*` container, with its photos and clock, moved. Saved drills stay (the learner's own copies), no longer pointing at their card |
| A planner still running | Lands as usual | Finds its claim gone; its result is dropped and it tells no window anything. The process lets go of it, so the next `ag/enter` or `ag/state` starts the new plan at once, and the first message waits for that one |

A conversation-only reset of a plan that can't be read is refused, and leaves everything where it was.

**Every window forgets.** Only once the reset is done, server.py drops the conversation's assistant thread (stopping
a reply in flight) and publishes `assistant.reset {thread}`. Every open window hears it and clears its copy of the
chat, its "Earlier messages" and what it kept about Tandem (the report cursor, the card on stage and the pages asleep,
the screen, the day of cards on show); a window in Tandem with its panel open closes it. A window that finds the server's log empty while it still shows a
conversation starts afresh too.

**The epoch covers what missed the event.** Every reset writes a new random `epoch` into `plan.json`. The assistant
keeps, per thread, the epoch it last saw; before a send or a compact it compares it with the profile's, and when it
differs (a reset from another window, or on the other server) it forgets the thread's session. A session a page hands
back is resumed only with the epoch it was started under (`assistant.init` carries it; the page sends it back). A reply
from a process started under an older epoch isn't logged, and that process's tool calls are refused. A store that
can't be read isn't a reset: nothing is forgotten.

## 15. Elsewhere in the app

- **Sidebar** (`static/index.html`): "Tandem", after Today, `href="#/de/tandem"`. While in Tandem it stays the active
  item whatever the panel shows.
- **Today** (`today.js`): once Tandem was used and something is waiting (open tasks and due reminders, a reminder a task
  was made from counted once, from `ag/state?peek=1`, never starting a plan), one quiet line, "Tandem: your teacher has
  3 things waiting".
- **Memories** (`mind.js`): once Tandem was used, a Tandem tab after Current: a line explaining it (with a link to
  Settings to clear it all), "Its notes", "Today" (tasks, open first, then those closed today), "Reminders" (Due with
  lateness, Coming up by date or trigger in plain words, closed in the last two weeks folded: done, dropped, expired or
  removed by you), "Done with your
  teacher" (sections per unit). Read-only, except a remove button on open tasks and reminders (with a confirm). It
  follows the teacher's changes live (`de.agentic` events other than `open`). Evidence from Tandem is credited to
  "Tandem" and to "Tandem cards, <day>".
- **Settings** (`settings.js`, `deutsch.py` `SETTINGS`): `background_model` ("Default", Opus, Sonnet, Haiku; Sonnet
  by default, stored as the alias `sonnet`), "Used for Tandem's daily plan and for keeping your memories": the planner
  and the Learner Mind's maintainer read it. The Tandem section has one line on what it is, the note that it uses more
  Claude usage than working on your own, and "Reset Tandem…" (§14).

## 16. Routes

`deutsch.py` hands every `ag/…` path to `Agentic.get` / `Agentic.post`, as it does `pg/…`. All of them need the app's
window cookie (§4) except `ag/tool`, which needs the secret.

| Route | Does |
|---|---|
| `GET ag/state[?peek=1]` | Runs `sweep`, starts today's plan when missing (not with `peek`) → `{thread, used, container, course, earlier (§2's Plan), tasks (open), done_today (the tasks closed as done today, in the day's order), timeline (due, but those an open task came from), waiting, next_due, planning, planned, plan_wait, gap_days, screen, reviews_due}`. `plan_wait`: today's plan is missing and a planner is on it; false when it can't come (never used, idle a week, backing off, failed for the day) |
| `POST ag/enter` | Sets `used`, then `ag/state` |
| `GET ag/report?after=<ts>` | `{text, upto, receipts}` (§11) |
| `GET ag/handin?scope=<page key>` | What the page card's Submit would send → `{scope, n, label}` (§11) |
| `GET ag/day[?day=<YYYY-MM-DD>]` | One day's cards and page cards, for the rail (§6) |
| `POST ag/page {href, title?}` | The learner went on to a page to work on: today's card for it, made or pointed there → `{page, sid, day, made}` (§2, §6) |
| `POST ag/handin {scope, secs?, href?}` | The learner's Submit → `{text, from, upto, receipts, scope}`; claims it in `plan.json` `handed` (§11) |
| `POST ag/handin/release {scope, upto}` | A submission whose message never reached the teacher: its unsent claim is let go → `{released}` (§11) |
| `GET ag/chat?before=<n>&limit=<n>` | Older turns for "Earlier messages" (at most 200 a page) → `{turns, total, more}` |
| `GET ag/cards` | The days with cards (§6) |
| `POST ag/again {ref}` | "Do it again" → `{card, sid, again, aside}`; sends the teacher nothing |
| `POST ag/failed {sid, n}` | A canvas heard that a picture card never showed: `{tell: true}` for the first window only (§6) |
| `GET ag/memory` | The learner's view of the plan, in display order, targets and triggers in words |
| `POST ag/memory/remove {kind, id}` | The learner removes a task or a reminder → the view again |
| `POST ag/reset {memory}` | Reset (server.py, §14) |
| `POST ag/tool {profile, name, input, epoch}` or `{profile, list: true}` | The teacher's tools (server.py, the secret, §4) → `{text, isError}` or the tool list |

## 17. The checks

`language/tools/check_agentic.py` runs against a throwaway progress folder with Claude stubbed out
(`DEUTSCH_MIND_WORKER=0`; nothing outside the temporary folder is written):

```
python3 language/tools/check_agentic.py
```

It covers the store (locking, atomic writes, a file that can't be read or is misshapen never overwritten, two
processes at once); every timeline rule and limit and every op with its refusals; the gate and the unit payload's
`teacher`; the containers and the card index; the context sections through the Coach (hashing, `since_last_time` once,
`recent_chat`, the cap); the panel's line (`panel`, after the server's sections and before the page's own, cut to its
length, with the work on the page card on stage since its last submission; an older window's `closed` gone isn't "no longer
on screen"); page cards (one per page a day, numbered with the teacher's cards, made by `open_page` or the learner's
`ag/page`, the day's list and each page card's state for the rail, the calendar's counts, the index, `search_cards`,
`get_card`, `open_card` and `repeat_card` on one, old containers without pages, and the page's `pageKey` against
agentic.py's `page_key`, run in node); the panel's wiring read from the source (no tabs left, the top bar's order, one
rail in both states, Submit in the card, the Plan a view, pages that sleep, nothing moving its own scroll, the actions in
the thinking line, the findings fixed with it); the teacher's cards and their canvas (`cards_canvas`: a card an
earlier day left open never blocks the next one and is set aside, today's at the teacher's word, the planner told of it;
a finished card no message reported, or one its clock checked, told once with the next message, one the canvas reported
not; Do it again sending nothing and read in `open_card`; Earlier messages' pills; a picture card that never showed told
once; the grammar ids and a task's target; the pages `open_page` can open and refuses; and from the source the guided
dialogue's submission, what a card keeps and tells, the timed card's Submit, the live card on the rail, after midnight,
a Playground session in Tandem, a stray block, the day's first app message); reports and their claim; the learner submits
(the classification covers every kind the app logs and says which is a submission; nothing automatic for any practice
kind, a finished batch, set, sitting, step marked done or mixed review, nor a section crossing its bar; the
submissions, a Check with its Test out, a writing task's feedback, a conversation, a test part, each one report with
one receipt; a submission reports its page's work once, with one receipt, its active time and the section's state; a
second submission with nothing new, from any window or server, reports nothing; submission scoped to the card's page, a
rule's apart from its unit's, a cheat sheet's practice its own; practice not submitted rides with the next message,
seen in passing, and isn't repeated once a later submission took it, while practice before a submission's span (older than
`HANDIN_SPAN`) still goes; a submission is the page's, alike from every window or server; a claim no message carried takes
nothing and is let go after `HANDIN_HOLD`, one carried stands; a podcast lesson ticked on a unit's step is that unit's;
the page's wiring (the span sent back, the receipt opening its card, `aria-disabled`, offers only at an end, the
narrow header); what reaches the teacher (`handin_reach`: what was missed by item, word and card; a disputed exercise
counted once on every page; no set or sitting claimed without its line; a Check's and a level test's missed points and
the try their receipt opens; where a unit stands after a Check passed on their own; a table of every practice page's
address, a row of its practice and its scope, Listen & read texts, the unit's text, a mixed review and a grammar card
submitted midway; a submission let go when its message never went, and told to every window; a reset with memory; a
submission from a window of the manual course never a report; Retry keeping what a message carried; the teacher told
once how Submit works); the prompt's submitted against seen in passing, and
the page asking for a report only on a submission, with its offer to submit in Tandem only; a card's conversation
reported once, by the card, whether the teacher's, a saved drill's or a Playground card's, and `voice/start` keeping
the card's `src` for its `speak` line; a conversation with no turn of the learner's is nothing; durations from active
time, or none; a mixed review's unit and a word bank pack's title and page, submitted; the grammar step's mark handed
in with its set;
the same progress twice still sent with each message; the canvas's card context keeping `assess`, `tell`, `submit` and
`src` as code); receipts checked, kept in the log and its pages; the conversation's log and its pages; the privacy rules in every
other Claude process's arguments; the Learner Mind's ingest without the tool calls; a system prompt that stays the
same all day; the assistant's hooks and the tool lines in the log; the thread's profile and its deletion; the launch
link's cookie; what outlives a reset (a reply in flight, a window's old session, an old card's photo search);
`de.activity` and its signal, and `background_model`; and stage 2 (once a day, the claim and its takeover, the 7-day skip, stable ids,
every check on a bad answer, the back-off, the background thread, the model passed, the `de.agentic` event, and that
a failure leaves `ag/state` and the context sections working); and the day, the planner, compaction and a lost turn
(`lost_turns`, `compaction`, `the_day`: a message that never reached the teacher puts back what it moved, its submission
and card report too, and a lost session's message goes again by itself with the catch-up; the watch during a
compaction; the PreCompact hook's instructions, run as Claude Code would; the log's compaction line and a window that
missed it, `compactedAg` and Earlier messages run in node; `get_state`; the hold of every first message and after a
reset; the app planning when it starts, not after days away, not in a lesson across midnight, leaving the teacher's
late tasks alone; the planner told the time, what the last Tandem day closed and what the learner removed, and refused
when it adds that back; the tasks section's plan states and what was closed today; when work was done; the
scratchpad's rule); the teacher's sign-off after a Check (`signoff`: the unit kept in `ag/state` and in `course`, its
Check crossed off by `justDone` run in node, a section of it ready later told, the dossier's word, many units passed on
their own counted, `undo`, words that need days); the plan between sweeps (`plan_memory`: event reminders due with the
message that brings their work, after `mark_done` and on Memories; a reminder made a task not listed twice; the
pointers to `list_reminders`, its pages, `list_tasks`; a reminder that expired while away told and reopened; a memory
added during the day told once); the panel's rules and the chat's Tandem pieces run in node (`page_logic`: teacher-mode.js whole in a fake page, what the
teacher opens while a result is read, another day's page card, a session's start, a unit's bare address, the rail's own
address, the head, the narrow Plan; assistant.js's stray block, failed pills, the compaction trimmed after a reply, the
first message's hold, the thread's events; Coming up; the focus and lookup rules); this review's server side
(`review_round`: the mixed review's units, a job's window, a card left open across days, a refused card, a card set
aside, failed pills in the log, a submission's card, an unreadable plan entry, the prompt's example, the logged marker);
and the chat (`chat_rendering`: every prefix of sample replies through `settleStream`
and marked in node with no raw markdown, the model button's name, the explainer frame's scrollbars, the classes the
panel hides still in the pages' markup, a section done said in words). It prints each failed check and exits 1 if there were
any. The other `check_*.py` scripts cover the rest of the course and should stay green with Tandem in place.
