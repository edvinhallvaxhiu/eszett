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
- **The chat is the page.** Exercises open beside the chat, never inside it. Every exercise is a page of the course or
  a card, because a card records the result (which feeds the measures and the card history) and the chat records
  nothing.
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
- **The app reports completions; closing sends nothing.** Completed work reaches the teacher as an "[App]" message, a
  receipt on the learner's side of the chat. Progress on the way (a few words saved, an answer) and closing a page or a
  card send nothing: they go with the learner's next message.

## 2. Layout and routes

Tandem is a layout, a thread and a server profile. It adds no second chat UI and no second page system: the
assistant panel becomes the page, and `#view` (the router's page area) becomes what is open beside it.

```
[sidebar] [ chat: thread ag:<pid>, centred column ]                             nothing open (#/de/tandem)
[sidebar] [ chat (narrower) ] | [ tabs: [Grammar · sein] [Your cards] [x]  ]      something open (tm-open)
                              | [ #view: the tab in front's page, frameless ]
```

- **Mode.** A per-window flag (`sessionStorage` `teacherMode`) and the class `teacher-mode` on `#app`
  (`static/js/teacher-mode.js`, wired from `main.js`). A reload keeps it. The sidebar's Tandem item turns it on; any
  other sidebar item, or the brand, turns it off before the route changes. In a narrow window the chat's close button
  is the way out.
- **Nothing open** (`#/de/tandem`): the chat fills the main area beside the sidebar, unboxed on the page's background,
  its messages and composer in a centred column of at most 760px, its header a quiet top bar. `#view` is hidden.
- **Something open** (`tm-open`: any other route while in Tandem): the chat keeps the left, about 42% of the area by
  default and at least 380px (dragging the resizer sets its own width, `teacherWidth`; a double click resets it). The
  open page is the frameless right part of the main area, at least 420px, on the page's own background, with a slim
  header: a tab for each thing open in the panel (below) and the panel's close, back to `#/de/tandem`.
- **The panel's close** (and Esc) closes the panel, not a tab: the chat is alone again and the tabs are kept, so
  "Show exercise" (shown whenever the panel is closed with tabs in it), a pill or a receipt in the chat opens it again
  on the tab that was in front. A page that runs something live isn't put away (below).
- **Narrow windows** (900px and under): one column, the chat or the open page, with a "Show exercise" / "Back to chat"
  switch; the panel's header there is "Back to chat", the tabs beside it, and the close. "Show exercise" is marked
  when the teacher opened something new.
- **The top bar**: the model's name (the chat's menu, which in Tandem has only the model), Plan (the overview), and a
  calendar button for the day whose cards show.
- **Keys**: Alt+↑ / Alt+↓ move between the day's cards when the cards' tab is in front; from another tab, or from the
  chat, they bring that tab forward (with no cards' tab yet, from the chat they open the day's last or first card); Esc
  closes the panel when nothing inside it needs the key. Within the tabs: ←/→, Home and End move the focus between them,
  Enter or Space brings the focused one forward (moving through the tabs doesn't load each page on the way, nor fill the
  history), Delete closes one; the close buttons are the pointer's, hidden from a screen reader. There is no Ctrl+Tab-like
  cycling (it would clash with the browser's and the Mac app's own shortcuts).
- **House style**: no divider lines, fade-on-scroll, the chat never scrolls by itself while the learner reads back,
  the accent tokens only.

| Route | What it shows |
|---|---|
| `#/de/tandem` | The chat alone (`language/static/js/teacher.js`), and the day's cards as a rail on the chat's right edge |
| `#/de/tandem/plan` | The overview in a tab of the panel (the top bar's Plan opens it, or closes its tab when it is in front): today's tasks (the open ones, then those done today crossed out with a check; deferred and dropped ones not shown), the current unit's sections (open, ready, or done: a check and its name crossed out), what's coming up (due reminders, the waiting count, reviews due), a link to the Tandem tab of Memories. Read-only, from `GET ag/state`; drawn again on the teacher's changes at the same scroll place (its top fade wired again), where what it just closed crosses itself off with a short fade and the tasks slide to their places |
| `#/de/tandem/cards[/<YYYY-MM-DD>[/<n>]]` | One day's cards in the panel (`playground.js` `renderTandem`), today's by default, card n on stage |
| `#/de/teacher[/plan]` | Redirects to `#/de/tandem[/plan]` |
| `#/de/playground/ag-YYYYMMDD` | Redirects to that day's cards |
| any other route | Opens in the panel beside the chat |

### The panel's tabs

`static/js/teacher-mode.js` keeps the tabs; `static/js/core.js` (the router) draws each tab's page in a box of its own.

- **A tab** is one thing open: a course page (a unit's step, a grammar rule and its practice, a cheat sheet, Review,
  Vocabulary, Speak, Write, Listen & read, a mixed review, a level test…), the teacher's cards (one tab for the canvas:
  any day, any card) or the Plan. Its label is the page's own (`pageContext` label without "Deutsch · "; the server's
  label until the page has drawn), cut short with the whole of it as its tooltip, after its kind's icon (the sidebar's,
  where the page has one), with a close. At most four: a fifth pushes out the one used least recently, never the one in
  front. In order of opening.
- **The same thing** is decided by one function, `tabKey(hash)`: the cards (`#/de/tandem/cards…`, and a day's
  `#/de/playground/ag-…`) are `cards`; a unit is `unit:<id>` across its steps; a grammar rule `grammar:<unit>/<id>` with
  its practice; a cheat sheet `sheet:<id>` with its blocks' practice; a word bank level `words:<L>` across its packs;
  Review (and its card list), the Dictionary, Memories, Saved one each; the Speak lobby `speak`, and each speaking
  session its own (`speak:<id>`, or `speak?<what it was started with>`); a level test `level:<L>` and each of its exams
  `level:<L>/exam/<id>`; anything else by its first two parts (`write:<id>`, `input:<id>`, `mix:<id>`, `tests:<id>`…).
  The cheat sheets' bare address (`sheet:`, the learner's level's sheet) becomes that sheet's key once the page says
  which it is (`samePlace`), so asking for it by its own address finds the tab. `#/de/tandem` itself is no tab: the chat
  alone.
- **Opening.** What comes from outside the panel opens in its own tab, or brings forward the tab that holds it, at the
  new address: the teacher's tools (`de.agentic {do: "open"}`), a pill, a receipt or a link in the chat, the Plan, the
  card rail and the calendar. A link inside a page stays in its tab when it is the same thing (another step of the unit),
  else replaces that tab's content (the learner went on), unless what it leads to already has a tab, which comes
  forward. Two exceptions open a tab of its own instead: a link on the cards canvas (a conversation's review: the canvas
  keeps what the learner is doing on the other cards), and Back or Forward (the history's, told by the Navigation API's
  `traverse`; where the browser can't tell, they count as links). So with a rule open, a card the teacher gives comes
  forward in the cards' tab and the rule is one click away.
- **Closing.** Closing the tab in front brings the one used most recently forward; closing the last one closes the
  panel. The panel's own close keeps the tabs. A tab closed while its page is still loading, or whose page keeps nothing
  (Today, the Course, a mixed review), takes its box with it as the router moves on.
- **Kept.** The tabs, their addresses, labels and scroll places, and the one in front are kept per window and learner
  (`sessionStorage` `ag.tabs`, with the profile's id: another learner's are dropped), so a reload finds them; they go
  when Tandem is reset. Leaving Tandem keeps the list (its pages go), for the next visit.

**What a page keeps.** The router shows one page at a time elsewhere; in Tandem it asks the holder (`core.js`
`setHolder`) for the route's box. The page in front, when it goes behind, sleeps when it can (`park()` on its page
object) and is unmounted otherwise; a sleeping page comes forward as it was when it takes the address (the same one, or
its `reroute(hash)`: the canvas takes another card of the same day, a rule its other half), else it is dropped and drawn
again. A sleeping page wakes before it is asked to take another address (its ids back first: the rule's sub-tabs are
looked up by id). Only one sleeping page per kind of tab (a module keeps its page's state in its own variables). While
a page sleeps its box is hidden and inert, its media are paused, its ids are put aside (pages look their elements up by
id in the whole document) and what the app keeps about the page in front (`core.js onPark`: the study kind, clock.js;
the card keys, teacher-mode.js) is set aside for it; the exercise the assistant reads and the German voice
(common.js) go with it, so the teacher always reads the front tab's. Scroll places are saved as a tab goes behind (and
as the window unloads) and put back when it comes forward at the address it was scrolled at (a page drawn again gets
as close as its elements allow; one that wakes at another address, another card or the rule's other half, starts at
the top).

**A page that loads too late.** When the learner (or the teacher) has gone on while a page was loading, the page is
dropped as it lands, and what it drew in its box goes (with the page asleep there, if it painted over one). The page in
front stays as it is: the router keeps the context provider and what `onPark`'s keepers kept for each page that comes
to the front, and puts them back, since the late page set its own as it loaded; a tab's label is taken from the
context the router put in place, never while a page is loading. Pages that change the address, the study kind or the
card keys by themselves do it only while they are the page in front (`core.js inFront`).

| Page | Behind another tab |
|---|---|
| The cards canvas (`playground.js`) | Sleeps: what was typed and picked stays. The teacher's next card is drawn meanwhile, but the address, the study kind and Alt+↑/↓ stay the tab in front's; a take being recorded ends (and is transcribed), the microphone is let go, a card's countdown stands still, a card drawn meanwhile starts with its countdown held (`cards/kit.js` `pauseCards`) |
| A grammar rule (`grammar.js`) | Sleeps, with its Explanation or Exercises half, its place and its answers |
| A cheat sheet (`sheets.js`) | Sleeps (not fitted for print while behind) |
| A unit (`unit.js`) | Sleeps on its words and grammar steps (a batch of words under way, the answers given); the other steps hold the microphone, a text read aloud or a check, and are drawn again |
| Everything else (Review, Vocabulary, Speak, Write, Listen & read, mixed review, tests, the Plan…) | Unmounted as on leaving it, and drawn again at its address, scrolled back; Write's draft is kept by Write itself |

**Something live isn't left.** A page whose `leaving()` says leaving it would end something it runs (a Speak session; a
role-play card's conversation on the canvas, from the moment its Start is pressed) isn't put behind another tab, nor
the panel closed: the learner is told, gently, that a speaking session ends when you leave it, and to end it first or
close its tab (closing its tab ends it, as leaving the page always has). What the teacher opens meanwhile waits in its
tab, marked new. Browser back still leaves it, as before: a page with something live never sleeps (`core.js
sleepPage`), it is unmounted, which ends the conversation.

**The study clock and the reports** go on as before: a sleeping page counts nothing (only the page in front sets the
study kind; its media and microphone have stopped), and switching tabs isn't leaving. A page's own count of active
time (a card's since it was first touched, a batch of words, a set of exercises: `common.js pageSecs`) leaves out the
time it slept behind another tab. Each tab remembers whether the
teacher opened it (`teacher`) and what it opened there not yet reported on (`opened`): closing such a tab, or replacing
its content by a link inside it, or its being pushed out by a fifth the learner opened, with nothing handed in, is
"closed" (§11), noted once the reports have settled.

There is no start button. Entering Tandem calls `POST ag/enter`, which sets `used` and starts today's plan when it is
missing. The empty chat is the small spark and "Say hi to begin.", with no suggestion buttons. The conversation starts
with whatever the learner writes. The day's first message waits for today's plan when one is on its way (§9).

## 3. The thread and the Coach

- **Thread.** In Tandem the panel shows the thread `ag:<profile id>` whatever page is on screen (a page's own thread,
  like the Playground canvas's, is overridden). One thread per learner, for good.
- **Profile.** `ag:` threads get their own assistant profile, the Coach (`language/app/agentic.py`), routed by
  `profiles.py` `for_thread`. `Agentic` is created once per `DeutschAPI` as `de.agentic`; deleting a profile drops its
  `ag:` thread too.
- **System prompt** (`AG_PROMPT`): the role, the panel and its tabs (what it opens comes forward beside what was there:
  "the rule is still open in the other tab"), the loop (decide from course, tasks and timeline; open the course's page;
  end the turn and wait for the "[App]" report; react, probe if unsure; `mark_done` when ready), one exercise at a time
  (a reference page, a rule or a cheat sheet, may stay open in another tab; what is already in a tab isn't opened again
  just to show it), no answers while something is open, exercises are cards never chat, the gate, the tools and the rules they
  can't check, the plan, time, after time away, the first message (offer a unit's Test out or the level test to someone
  who knows some German), short replies, exam mode. It reuses the Playground's scope rule ("Stay inside what they've
  been taught"), the tutor's notes on the measures, the card catalog and the Learner Mind's part (with `remember` in
  place of `mind` blocks), and ends with a dossier (name, level, skill estimates, coverage, mistakes, what to bring
  back, the mind's brief). It is rendered once per local day: the assistant restarts the Claude process whenever the
  system prompt changes, so it must not change between turns.
- **Process.** The learner's tutor wiring without the explainer skill (`_CoachTutor`), with Tandem's own `/compact`
  instruction (keep where the course stands, what is open without its answers, what was promised, how the learner felt
  about pace; leave out the plan, which comes back in the context). Its Read rules cover the course and the learner's
  progress, `agentic/` included. Claude Code setting sources are off except the pinned sign-in settings.
- **Hooks** (`app/assistant.py`, each looked up with `getattr`, so other profiles are untouched):
  - `on_turn(thread, role, text, origin)`: after a user message was written to the process, and when a reply ends. The
    Coach appends the turn to `chat.jsonl`; a user message also moves what the teacher has seen (`seen_turn`).
  - `on_compacted(thread, session)`: the Learner Mind learns from the conversation now (its transcript on disk still
    has everything).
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
| `open_page {href}` | Opens one of the course's pages beside the chat, in a tab of its own (a page already in a tab comes forward there, at that address): Today, a unit or one of its steps (also `testout`), a grammar rule or its practice, a cheat sheet, Review, Vocabulary, Speak, Write, Listen & read, a mixed review, a level test. Unit, step, grammar and sheet ids are checked; anything else is refused. "Opened: Hallo! · Grammar" |
| `open_card {ref}` | Opens an earlier card of its own (`ag-YYYYMMDD#n`) for the learner to look back at |
| `give_card {card}` | Puts a card of its own on today's canvas and opens it. Refused while another card is open |
| `replace_card {card}` | Changes the card that is open now (same number; what was typed in it is lost). Refused when none is open |
| `repeat_card {ref}` | Sets an earlier card again, as a new card on today's canvas (its photos copied while their files exist), and opens it |
| `mark_done {unit, sections}` | Marks sections done, only those the app measures as ready (§7) |
| `add_reminder` | A reminder: `text`, exactly one of `in_days` / `on` / `when`, optional `until` and `target` (§8) |
| `update_reminder` | Changes a reminder, waiting or due: text, target, expiry or event; closes it (`status` done or dropped); or moves it (`in_days`, 0 = due now, or `on`). Closing and moving in one call is refused |
| `list_reminders {status?}` | The whole timeline (open by default; or waiting, due, done, dropped, all) |
| `add_task` | Adds a task to today's list after the open ones; with `from` (a live reminder) it brings that reminder forward and takes its text and target when none is given |
| `update_task` | Changes one of today's tasks: text, why, target, or status (done, deferred, dropped, or open to reopen). A task from a reminder that is done closes the reminder too |
| `write_notes {text}` | Rewrites the whole scratchpad (at most 2000 characters) |
| `remember` | Changes the Learner Mind: `add` (a note for the maintainer; with `asked: true` a memory at once), `forget` (only when asked), `evidence`. Personal facts are refused. The source is the thread, `chat:ag:<profile>` |
| `search_cards {query?, type?, since?, limit?}` | Every card it ever made, newest first, one line each with its ref |
| `get_card {ref}` | One card in full: its items and answers, and how the learner did |

What changes the screen (`open_page`, `open_card` and every card it places) is published on the hub as
`de.agentic {profile, do: "open", href, label, at}` and kept in `plan.json` as `screen`. Every Tandem window of the
learner opens it; a Tandem window opened later shows it once, within 6 hours. `mark_done` and the plan tools publish
`{do: "refresh"}` (`mark_done` names its unit, so an open unit page redraws its meters).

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
| `agentic/plan.json` | `{v, timeline, scratch, tasks, confirmed: {uid: {skill: ts}}, units_done: {uid: ts}, seen: {ts, day, prev_day, states, srv}, used, planned, planning, plan_fail, plan_note, container, screen, epoch}` |
| `agentic/chat.jsonl` | Every turn of the conversation, `{ts, role, text, origin, srv, receipts?}` (`origin`: none for the learner, "app" for a report, "canvas" for a card's; `srv`: the server process that wrote it; `receipts`: what a report handed in, §11). A reply's text has one line per tool call in its place, `[name: result]` or `[name refused: why]` (`agentic.MARKER`), kept for the recap and recovery and left out of "Earlier messages" |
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
- A card left open past midnight stays the card in play on its own day: `replace_card` changes it there, and no new
  card is given until it is submitted. The `open_card` section names it with its ref.
- The canvas (`language/static/js/playground.js`) shows no clock, no time line in messages, no End, Continue or
  Delete, no kickoff and no "Next card": the teacher decides what's next. Its back link goes to `#/de/tandem`.
- A finished card reports itself to the teacher as "[App] Card n (type · title) done (active 4 min). …", the time the
  learner was at it (§11), with a receipt for the chat.

**The card history.** Every card the teacher ever made stays in its day's container.

- `agentic/cards.md`: one line per card, newest first: ref (`ag-YYYYMMDD#n`), day, type, title, level, state and score,
  the result clipped, missed topics, "again of". Rewritten under the store's lock whenever a container card is added,
  replaced, gets its photo or is submitted. The Coach greps it; the other tutors' deny covers it.
- `search_cards` and `get_card` search and read the same cards; `open_card` and `repeat_card` bring one back.
- `GET ag/cards` → `{today, live, days: [{day, sid, cards, done, open}]}`: the days with cards, newest first, and the
  day of a card an earlier day left open (`live`).
- On the chat page the day's cards are a rail on the right edge (the Playground canvas's rail, ticks and tip); a tick
  opens that card in the panel. The calendar button in the top bar picks the day (days with cards are marked; today is
  the default and comes back on the next visit). Under 900px there is no rail beside the chat: picking a day opens its
  cards in the panel, whose canvas keeps its own rail.
- A past day's cards are for looking back: finished ones with their feedback, unfinished ones not workable there.
  Any of them, and a finished one today, has **Do it again**: `POST ag/again {ref}` copies it onto today's canvas as a
  new card (refused while a card is still open) and tells the teacher with an "[App]" line.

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
  saying score against bar and what to do ("read isn't ready: 0% against a bar of 100% (…)").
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
| The teacher (its tools, any time) | Adds, edits, closes, defers and reopens tasks; sets, edits, closes and moves reminders; rewrites the scratchpad |
| The learner (Memories) | Removes an open task or reminder: `POST ag/memory/remove {kind, id}` sets it dropped with `removed_by: "learner"`; the teacher hears of it in `since_last_time` |
| Reset with memory (§14) | Empties the plan |

## 9. The daily planner

**Stage 1: `sweep`** (code only, idempotent, cheap). Runs when `Agentic` is created for a learner who used Tandem,
on every `GET ag/state`, before the planner, and on a timer at 5 minutes past local midnight while the server runs. Each
plan change also fires and expires (a reminder set for today is due at once). It reads the log only as far back as a
waiting event or a reminder's last look needs.

**Stage 2: `plan_day`** (one Claude call a day). Its role is to consolidate yesterday and start the day; during the
day the teacher owns the plan.

- Once per local date (`planned`). Claimed under the lock with `planning: ts`, so two servers never both run it; a
  claim older than 10 minutes is a planner that died and is taken over. The call runs on a background thread and never
  blocks a request. When the app quits, a planner of its own still running gives its claim back.
- Started by `GET ag/state` (not with `?peek=1`), `POST ag/enter`, and the midnight timer. Skipped once Tandem has
  gone unused for 7 days (the last turn, else the last entry); entering Tandem is use, so it plans again.
- Failures are kept in the store (`plan_fail`) and back off: 10 minutes, then an hour, then 4 hours, then the next
  day. They never break the chat: without a plan the teacher still has stage 1's result and the course.
- `claude_json.ask` with the background model, no tools, a 180 s timeout. `PLAN_SYSTEM` describes the job; the prompt
  is data, never instructions: today and the last Tandem day, the course (as the teacher sees it), what happened since
  the teacher's last turn, due reminders with ids, targets, lateness and notes, the waiting count, open and deferred
  tasks from earlier days, tasks closed in the last 3 days, review cards due, the scratchpad, `de.mind.brief`.
- The answer `{keep: [id], drop: [id], add: [{text, why, target?, from?}], note}` is checked in every part (`_land`):
  ids must be open or deferred tasks from earlier days; an added task needs text, a target that exists in the course
  and a `from` that is a live reminder. What the teacher added or changed today is left as it is and comes first.
  Then: added, kept, and the rest carried over while there is room; what has no room is dropped (`closed_by:
  "planner"`). Kept tasks keep their ids. The note reaches the teacher with the tasks.
- `de.agentic {profile, planned, tasks}` when a plan lands; `{profile, planned: null, failed: true}` when a run ends
  without one.

**The day's first message waits.** Once a local day, before the first message is sent, the page calls `POST
ag/enter` (writing to the teacher is use). When its `plan_wait` says a plan is on its way, the message shows at once
with "Your teacher is preparing today's plan…" in place of "Thinking…", and goes once `de.agentic` arrives. A failed
run, a planner no longer on it (asked every 5 s with `?peek=1`) or 90 seconds end the wait. Stop, or leaving Tandem,
cancels it and puts the text back in the box.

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
| `since_last_time` | What happened since the teacher's last turn that no delivered "[App]" report told: `away` (a new date and at least 6 hours), `their_work` (completions, one line each), `in_progress` (progress summed up: words learnt, exercises and review or vocabulary answers, a step's mark passed), `removed_by_the_learner`, `sections_changed` (the current unit's and the confirmed units'). §11 |
| `missed_chat` | Turns that went to the other server's teacher since this server's last turn (the Mac app and `./run.sh` each run their own Claude process for the one conversation), so this teacher hears what was said there |
| `course` | Level, the current unit with each section's state and score against bar, the next unit, sections that slipped elsewhere, units done with the teacher |
| `open_card` | The teacher's card that isn't finished yet (today's, or one an earlier day left open, with its ref), and that the learner may have closed it |
| `tasks` | Today's open tasks with ids, why, "added by you", the reminder they come from, the day they were made if not today, and the planner's note; "Today's plan is being prepared." while a planner holds a live claim |
| `timeline` | Due reminders (the first 10, with ids, how late, notes), then the waiting ones soonest first with their day or trigger (the first 15, the rest counted; all of them in `agentic/plan.json`) |
| `scratchpad` | The teacher's own notes |
| `reviews` | Review cards due |
| `recent_chat` | Only when the thread has no session but `chat.jsonl` has turns (a lost session): the last 12 turns, clipped, with the replies' tool lines, so the conversation goes on |
| `panel` (the page's) | The panel's tabs, from every Tandem message (teacher-mode.js `tandemContext`): `"Your cards · Today" (you opened it) in front; also open in a tab behind it: "Grammar · sein…" (you opened it)`, or `closed: the chat alone. Its tab is kept for when the learner opens it again: …`, or `nothing open: the chat alone`. The page's own sections after it are the front tab's |
| `closed` (the page's) | What the teacher opened that the learner closed unfinished (§11), while it holds; once gone it isn't "no longer on screen" |

A section that can't be put together is replaced by one `app_note` saying so; the conversation goes on.

**Cursors.** `seen.ts` (with the section states then) moves forward at every learner message, after it was written to
the process. Each server process also keeps its own cursor, the time and section states of its own last turn: when
the other server's teacher had the last turn, `since_last_time` reports from this process's own cursor, so neither
teacher misses work that happened while the other was talking.

## 11. Reports from the app

The teacher is told only when the learner **completed** something; partial progress never makes it take a turn.

**One table.** `Agentic.ACTIVITY` (agentic.py, next to `report()`) classes every kind of line `DeutschAPI.log` writes,
and the answers that write none, as `done`, `progress`, `card` or `none`. `report()`, `since_last_time` and the page's
`onActivity` all read it: `DeutschAPI.log` publishes `de.activity {profile, type, ts, signal}` with the line's class
(`Agentic.activity_class`), and the answers publish `signal: "progress"`.

| Kind | Class | Notes |
|---|---|---|
| `step` | done with `end`, else progress | The page says `end` when it saw the step through: the words step after the batch that finished it, all of a text's questions, Sounds' "Mark as done", a writing task's feedback. The grammar step's 80% mark and Sounds' half tried are milestones the learner goes on from (`STEP_MARKS` says which). The grammar step's mark goes with the point's set it was reached in ("with it the grammar step counts as done"), else with the next message |
| `words` | done with `end`, else progress | Saved every 5 words; the batch's last save says `end`, with `batch` (its count) and `secs`. A word bank pack's is named by its title, and its receipt opens `#/de/words/<level>/<pack>` |
| `sitting` | done | In Tandem only, a page whose sitting reached its end says so (`POST sitting {what, n, wrong, secs, title?, where?, href?}`, common.js `sittingDone`): Review's queue empty, Vocabulary's exercise finished, an exercise set's end reached after answering (a unit's points and More practice, a rule's fresh set, cheat-sheet practice) |
| `check` | done | A unit's Check, Test out's, a mixed review (its unit from "mixed review after <unit>") |
| `testout` | done | Part of the check, text or conversation that settled it |
| `speak` | done; none with `turns: 0` or a saved drill's or Playground card's `src`; card with a teacher's card's `src` | Now with `id, turns, mins, mode, unit?, src?`. A conversation run for any card is that card's: its `playground` line reports it |
| `write` | done | A round of feedback; now with `id, words, unit?, band?, secs?` |
| `playground` | done, card for the teacher's container | A Playground or saved card |
| `input`, `level`, `tests` | done | `tests` housekeeping ("added", "replaced", "deleted") is none |
| `sheet-practice`, `leech`, `clear`, `levels`, `unparked` | none | Claude writing questions, housekeeping |
| `review`, `vocab`, `answer` | progress | `reviews.jsonl`, `vocab.json`'s attempts, `answers.jsonl` (`DeutschAPI.log_answer`: a unit's or a rule's graded exercise, `{ts, where, ok}`; no log line, so the course's own activity list is as before) |

**The page asks, the server decides.** `teacher-mode.js` asks `GET ag/report?after=<the window's cursor>` once the
lines have been quiet for 1.5 s after a `done` (a piece of work's lines can come in two requests: a writing task's
feedback, then its step; a conversation's end, then its exam part) or 2.5 s after `progress` (only so that a section
crossing its bar is heard of), each further line starting the wait again, but never more than 6 s after the first;
never for `card` or `none`; and at once when the route changes. There is no quiet-minute timer.

Some pages offer no completion: a rule's explanation or a cheat sheet to read, Sounds tried but not marked done, the
Speak step's short drills (which log nothing). What the learner did there goes with their next message; the prompt and
`open_page` say so, so the teacher doesn't wait on a report that won't come.

**`report(after)` → `{text, upto, receipts}`.** It starts after the latest of `after`, the claim (`_claimed`: what a
report handed out, or a message's `since_last_time` told, `told_until`) and the teacher's last turn (`seen.ts`), so
nothing is told twice. In what follows:

- The completions, each a group of the lines of one piece of work (`_digest`: a step, Test out or a Prüfung or
  practice test part joins the words, check, text or conversation it was part of, within `SINCE_CHUNK`), each with the
  progress on the way to it folded in (the batch's words saved midway, the sitting's answers, the set's answers): one
  line each for the teacher, and one receipt each for the chat.
- A section of the current unit that crossed its bar since the teacher last heard (the baseline: the last report's
  section states, or those at its last turn), unless a card of the teacher's did it (the canvas tells that one).
- With neither: `""`, and nothing is claimed: progress alone waits for the learner's next message.
- Otherwise: `[App] The learner finished:` and the lines, `Became ready: …`, `Also since your last turn: …` (the
  progress no completion took), then where the touched units and the current unit stand. A section crossing alone is
  `[App] A section of … became ready: …`.
- Times are the learner's active time where the app knows it: a batch's and a sitting's study-clock seconds (clock.js
  `activeSecs`, counted while the window is engaged), a text's since it opened or since its last feedback, a
  conversation's own minutes. Nothing is said when none is known.

**Claimed isn't told.** The page keeps `upto` as its cursor and sends the text with `tell(text, agThread, "app",
{reported_upto, receipts})`; `tell` queues while the teacher is answering, and two reports waiting for the same answer
go as one message (the texts joined, the earlier one's "where it stands" left to the later one's, the receipts
stacked, the higher `reported_upto`): sent apart, the first would carry only its own cursor, and the second's work
would go with it as `since_last_time` and then be told again. `reported_upto` goes with the message's
context, never shown to the teacher: the Coach notes it (`note_reported`) before it puts `since_last_time` together. A
report fetched and never sent is told in `since_last_time` instead. Leaving Tandem drops a report still waiting.

**What goes with the next message.** `since_last_time` holds, since the teacher's last turn and after what a delivered
report covered: `their_work` (completions no report told: in the manual course, or a dropped report), `in_progress`
(the progress, summed up: "20 words learnt in Hallo! (a1-01); 6 exercises in Hallo! (a1-01), 2 wrong; 14 review
answers, 2 Again"), `removed_by_the_learner`, `sections_changed` (from what a delivered report said, when one came
after the turn) and `away`. Building it moves the claim (`told_until`), so a report asked for a moment later doesn't
repeat it.

**The teacher's cards.** A card reports itself from the canvas (`[App] Card 2 (dialogue · Der neue Nachbar) done
(active 6 min). …`, origin "canvas"), with its receipt (`playground.js cardReceipt`). Its active time is the card's own
conversation minutes (a dialogue or role-play), else the study clock from the learner's first touch of the card to
its hand-in; a card touched before a reload says no time. A conversation run for a card carries the card's `src` from
`voice/start` (cards/speak.js; the dialogue's through `de.guided.card` to the Speak page), so its `speak` line is the
card's and never a report of its own. A dialogue or role-play ended with nothing said hands nothing in: the voice
session goes, and the card stays open to start again (only a teacher's card: a Playground or saved card is handed in
with its 0 turns, as before). "Do it again" names the old card by its number and day ("card 1
of 2026-12-05"; the prompt says that is `ag-20261205#1`), with a receipt for the new one.

**In the chat** (assistant.js `receiptsEntry`): a message that carries receipts is drawn on the learner's side, one
receipt per thing handed in, stacked in one group, on the user bubble's surface: a first line saying what it was
("Der neue Nachbar · Guided dialogue", "Hallo! · Words", "Review · 24 cards", "Doing again: Der neue Nachbar"), a
quiet second line with how it went (a score badge, "2 of 5 turns · 2 right", "15 words learnt", the active time). Each
is a link to what it was (a card on its own day), named in one sentence ("Handed in Der neue Nachbar (guided
dialogue): 40%, 2 of 5 turns, 2 right, 6 min. Opens it."; a section that became ready: "Hallo!, words is ready: 85%,
the bar is 80%. Opens it."; one with no address is a labelled group). "Details" under the group shows exactly what the teacher
was told, closed by default. A receipt is `{kind, title, what, result, score?, secs?, href?}`, checked by
`assistant.receipts_of` (at most 8, short strings, an address inside the app only); it is published with
`assistant.user`, kept on the chat entry, and in `chat.jsonl`, so a reload and "Earlier messages" draw the same
receipt. Receipts stay, like the teacher's card pills. An "[App]" message without receipts (one from before them, a
card that couldn't be shown) stays the quiet event line, expandable to the full text.

**Closing what the teacher opened sends nothing.** The learner may close a tab whenever they like. The status goes with
their next message: `panel` says which tabs are open now and which is in front, the front tab's own context what is on
it, the `open_card` section whether a card of the teacher's still waits, and `closed` carries one line, "The learner
closed "…", which you opened, without finishing it", until something else is opened or reported. That line is written
only once the reports have settled (a step finished just before leaving reports itself first), for a tab the teacher
opened that is closed, or whose content a link inside it replaced, with no report since. Switching tabs, moving between
the teacher's cards, or closing the panel (which keeps its tabs) isn't leaving.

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

- **Tool calls in the chat** (`static/js/assistant.js` `toolMark`, `ag:` threads only): `assistant.py` publishes
  `assistant.tool_start`, `assistant.tool` and `assistant.tool_result` (with the result's text for `mcp__tandem__*`
  calls). Only what the learner can click stays in the chat; the teacher's own words are the trace of the rest.
  - **A card** (`give_card`, `replace_card`, `repeat_card`, `open_card`) is one pill, one line tall (`a.tm-pill`): while
    `give_card` or `replace_card` is written (from `tool_start` to its result), three dots turn in a triangle with
    fading trails and a light circles the pill's hairline; its words say "Writing your card…" ("Rewriting your card…"),
    then the card's title once the call's input is in. When the card is on the canvas the same pill settles: the dots
    spiral into one quiet dot, the light fades out, the words cross-fade to "Der neue Nachbar · Essay · A2", and it is
    a link to the card on its own day, which the result names ("Card 2 (ag-YYYYMMDD#2) on the canvas: …"), named
    "Open card 2: …". It stays as that card's mark, after a reload too (drawn settled, without the animation). A card
    set again or opened has the settled pill at once; its kind and level are looked up from its day's container once.
    A card refused fades out and is gone.
  - **A page** (`open_page`) is the same pill settled, with an arrow and the page's label ("Hallo! · Words").
  - **Everything else** (`mark_done`, `remember`, `add_reminder`, `update_reminder`, `add_task`, `update_task`,
    `write_notes`) leaves nothing: while it runs a quiet shimmering line says what it's doing ("Noting it…",
    "Checking the section…"), and when its result comes, done or refused, the line fades and closes up in about 0.3 s.
    Its effects show where they belong (the server's `de.agentic` refresh: the Plan overview, the unit's meters,
    Memories). A reply that has ended isn't saved with those calls, and a reply that was only such calls, with no
    words, shows nothing at all (`.msg.is-empty`: not even its gap). The lookups (`search_cards`, `get_card`,
    `list_reminders`) stay out of the text; the working line says them. The system prompt tells the teacher so: only a
    card or a page shows, every other result is read by it alone, so it says in its own words what changed or why
    something was refused.
  - Each call has one element (by its id) that `renderEntry` puts back each time the reply is redrawn as its text
    streams in, so nothing restarts. Everything that moves is drawn by one `requestAnimationFrame` loop from the clock
    (not CSS animations, which a browser restarts when the element is moved), running only while something moves. With
    reduced motion: still dots, settled at once, and what goes is gone at once. When a conversation is reset, or its
    entries are trimmed after a compaction, the elements of calls no longer in any thread are let go (`pruneMarks`).
- A stray tagged fence in a Tandem reply (`show`, `card`, `done`, `plan`, `mind`, `action`) is hidden, never applied.
  The tutor and the Playground teacher keep their blocks.
- **The log.** `chat.jsonl` (§5) is the visible log. The browser keeps the latest 150 entries; "Earlier messages" at
  the top loads older ones from `GET ag/chat?before=<n>&limit=50`: the words only, without the tool calls (a reply that
  only used tools isn't shown there). Where the browser's entries start in the log is found by counting its messages
  back from the end (every message went through the log first).
- **After a compaction** (`assistant.compacted`; Claude Code compacts by itself when the conversation is long) every
  entry before it leaves the window's chat and what it saves: the chat starts at the "Conversation compacted" line (put
  before the message it came with, when it came by itself), and "Earlier messages" above it loads the older turns from
  the log again, starting over from there so none is shown twice or skipped. The learner's place stays: at the end if
  they were there, else what they were reading stays where it is on screen as far as what's left allows. The Tutor's
  chat keeps its history after a compaction.
- **Lost replies.** A reply the page lost (the tab closed or reloaded while it came: "Interrupted") is filled in from
  the log when Tandem opens again, matched to its message by place.
- **A lost session.** When Claude Code no longer has the conversation, the next message starts a new one and
  `recent_chat` carries the last turns.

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
| A planner still running | Lands as usual | Finds its claim gone; its result is dropped |

A conversation-only reset of a plan that can't be read is refused, and leaves everything where it was.

**Every window forgets.** Only once the reset is done, server.py drops the conversation's assistant thread (stopping
a reply in flight) and publishes `assistant.reset {thread}`. Every open window hears it and clears its copy of the
chat, its "Earlier messages" and what it kept about Tandem (the report cursor, the panel's tabs and what the teacher
opened in them, the screen, the closed line, the day of cards on show); a window in Tandem with its panel open closes it. A window that finds the server's log empty while it still shows a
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
- **Today** (`today.js`): once Tandem was used and something is waiting (open tasks and due reminders, from
  `ag/state?peek=1`, never starting a plan), one quiet line, "Tandem: your teacher has 3 things waiting".
- **Memories** (`mind.js`): once Tandem was used, a Tandem tab after Current: a line explaining it (with a link to
  Settings to clear it all), "Its notes", "Today" (tasks, open first, then those closed today), "Reminders" (Due with
  lateness, Coming up by date or trigger in plain words, closed in the last two weeks folded), "Done with your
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
| `GET ag/state[?peek=1]` | Runs `sweep`, starts today's plan when missing (not with `peek`) → `{thread, used, container, course, tasks (open), done_today (the tasks closed as done today, in the day's order), timeline (due), waiting, next_due, planning, planned, plan_wait, gap_days, screen, reviews_due}`. `plan_wait`: today's plan is missing and a planner is on it; false when it can't come (never used, idle a week, backing off, failed for the day) |
| `POST ag/enter` | Sets `used`, then `ag/state` |
| `GET ag/report?after=<ts>` | `{text, upto, receipts}` (§11) |
| `GET ag/chat?before=<n>&limit=<n>` | Older turns for "Earlier messages" (at most 200 a page) → `{turns, total, more}` |
| `GET ag/cards` | The days with cards (§6) |
| `POST ag/again {ref}` | "Do it again" → `{card, sid, again}` |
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
`recent_chat`, the cap); the panel's lines (`panel`, then `closed`, after the server's sections and before the page's
own, each cut to its length; `closed` gone isn't "no longer on screen"); reports and their claim; only completions reported (the classification covers every kind the
app logs; progress alone sends nothing and goes with the next message, summed up and never repeated; a completion is
one report with one receipt, the progress on the way folded in; a section crossing its bar; a card's conversation
reported once, by the card, whether the teacher's, a saved drill's or a Playground card's, and `voice/start` keeping
the card's `src` for its `speak` line; a conversation with no turn of the learner's is nothing; durations from active
time, or none; a mixed review's unit and a word bank pack's title and page; the grammar step's mark told with its set;
the same progress twice still sent with each message; the canvas's card context keeping `assess`, `tell`, `submit` and
`src` as code); receipts checked, kept in the log and its pages; the conversation's log and its pages; the privacy rules in every
other Claude process's arguments; the Learner Mind's ingest without the tool calls; a system prompt that stays the
same all day; the assistant's hooks and the tool lines in the log; the thread's profile and its deletion; the launch
link's cookie; what outlives a reset (a reply in flight, a window's old session, an old card's photo search);
`de.activity` and its signal, and `background_model`; and stage 2 (once a day, the claim and its takeover, the 7-day skip, stable ids,
every check on a bad answer, the back-off, the background thread, the model passed, the `de.agentic` event, and that
a failure leaves `ag/state` and the context sections working). It prints each failed check and exits 1 if there were
any. The other `check_*.py` scripts cover the rest of the course and should stay green with Tandem in place.
