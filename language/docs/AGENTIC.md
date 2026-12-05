# Tandem (agentic mode): design and implementation plan

One endless conversation with a teacher that drives the learner through the course: it opens the course's own
sections beside the chat, probes, and moves on only once a section is mastered. It keeps a plan (a timeline,
a scratchpad, today's tasks) that a daily background planner keeps in order. No other tutor reads the plan; the
learner sees it on their Memories page and may remove items there.

This file is the build plan. Once the feature is built, phase 4 trims it to a design note of what exists.

## 1. What was decided (with the user)

- **A sidebar entry**, "Tandem", next to the manual sections. No setup choice. Manual mode and Tandem share
  all progress; the learner can switch any time.
- **One endless conversation** per learner. Claude Code compacts it by itself; nothing durable lives only in the
  conversation (see §3.4).
- **Chat is the main UI.** Exercises are shown beside it, as a split.
- **Reuse first.** The teacher opens what the unit already has (words, grammar, read, speak, write, check, cheat
  sheets, review, mix). Only when it wants more does it write an ad-hoc card, as the Playground teacher does.
- **Mastery: code allows, the teacher decides.** A section can be marked done by the teacher only when the app's own
  measure (`unit_skills`, the Unit clear bars) says it is ready. The teacher may hold back a ready section. A done
  section whose measure later drops is no longer done. The unit page shows the teacher's confirmations. Self-study
  keeps today's meaning of clear and mastered, unchanged.
- **The teacher sees the open page's live state** (the page context every page already gives) and the learner can
  write to the teacher while something is open.
- **Finished work is injected as a message from the app** ("[App] …"), like an async tool result. Leaving something
  unfinished is reported too.
- **Catch-up in silence.** What changed since the teacher's last turn (manual work, days away, reviews due) reaches
  it as hidden context with the learner's next message.
- **Timeline memory.** The teacher writes reminders as relative ("in 5 days"), a date, or an event ("when unit 6 is
  done"). The app stores fixed dates. Due means on or after; dates never shift for absence; lateness is shown.
  Reminders may carry an expiry and a target (unit, section). Manual work on the target is noted on the reminder, and
  the teacher decides whether to close it.
- **A daily planner** in two stages: stage 1 is code (collect due reminders, expire, annotate, check event triggers)
  and runs whenever the app runs; stage 2 is one Claude call a day that turns it into 3 to 5 active tasks with stable
  ids. Stage 2 is skipped when Tandem hasn't been used for 7 days, and runs when it is next opened.
- **Private store.** Timeline, scratchpad and tasks are read only by the Tandem teacher and the planner.
  Durable facts about the learner still go to the shared Learner Mind.
- **Models.** A "Background model" setting (default: the latest Sonnet, stored as the alias `sonnet`) for the planner
  and memory management (the Learner Mind's maintainer). The teacher's chat model is the panel's own picker.

## 2. The shape of the solution

Tandem is **a layout, a thread and a server profile**. It adds no second chat UI and no second page system.

- **Layout.** In Tandem the existing assistant panel becomes the page: the chat fills the main area beside the
  sidebar, unboxed, in a centred reading column. `#view` (the router's page area) is the content: when a route other
  than `#/de/tandem` is on screen it opens as a floating panel beside the chat, like a chat app's artifact. In-panel
  navigation (unit tabs, Next step) is the ordinary router.
- **Thread.** In Tandem the panel shows the thread `ag:<profile id>` whatever page is on screen (a page's own
  `thread`, like the Playground canvas's, is overridden).
- **Profile.** `ag:` threads get a new assistant profile, the Coach (`language/app/agentic.py`), with its own system
  prompt, its own context sections computed on the server, and its own Read rules.
- **Driving.** The teacher acts through tools, real tool calls of its Claude Code process: a stdio MCP server
  (`language/app/tandem_tools.py`) that forwards each call to the app's own server, which applies it at once and answers
  with one line (a refusal as an error result, which the teacher reads in the same turn). Actions apply whether or not a
  page is open; the page follows the server.

```
[sidebar] [ chat: thread ag:<pid> (the page) ]                     nothing open (#/de/tandem)
[sidebar] [ chat (narrower) ] | [ #view: any route, a floating panel ]   something open
```

## 3. Server

### 3.1 New module `language/app/agentic.py`

`class Agentic` (one per `DeutschAPI`, as `de.agentic`, created after `de.playground`) and `class Coach` (the
assistant profile, like `playground.Teacher`).

Files, in the learner's progress folder under `agentic/`:

| File | Holds |
|---|---|
| `agentic/plan.json` | `{v, timeline: [...], scratch: str, tasks: [...], confirmed: {uid: {skill: ts}}, units_done: {uid: ts}, seen: {ts, ...}, used: ts, planned: "YYYY-MM-DD", planning: ts, container: sid}` |
| `agentic/chat.jsonl` | every turn of the endless conversation `{ts, role, text, origin}` (the visible log, and the recap after a lost session) |
| `agentic/.lock` | cross-process write lock (two servers can run: the Mac app and `./run.sh`) |

All writes go through one `_mutate(fn)` (the profile's lock, an `fcntl.flock`, strict reread, atomic write through
`de._write`), as `mind.py` does. A file that can't be parsed is never overwritten.

**Sections and the gate**

- A unit's sections are the keys of `de.unit_skills(st, uid)` (words, grammar, read, speak, write, check).
- `section_states(st, uid)` → per skill `{state, score, bar, hint, step, confirmed_at, slipped}`:
  - `done`: confirmed by the teacher and the measure is still ok;
  - `ready`: the measure is ok, not confirmed;
  - `open`: the measure is not ok (`slipped: true` when it had been confirmed).
- `confirm(uid, skills)`: for each skill, refuse unless `ok` (the refusal names score and bar in words). When every
  section of the unit is done, set `units_done[uid]`. Returns what was marked and what was refused, with reasons.
- `de.unit_status(...)` and the `unit/<id>` payload gain `teacher: {skills: {skill: {state, at}}, done_at}` only when
  the learner has used Tandem (`used` set). Nothing else about clear or mastered changes.

**Timeline**

- Item: `{id, text, target: {unit?, section?, point?}, due: "YYYY-MM-DD"?, when: {...}?, until: "YYYY-MM-DD"?,
  created, status: waiting|due|done|dropped, notes: [{ts, text}], fired: ts?}`.
- The teacher gives `in_days` (1..365), `on` (a date), or `when`; the server computes `due` from today's local date.
  `when` is one of `{"unit_done": uid}`, `{"section_ready": [uid, skill]}`, `{"activity": kind}` (a log line of that
  kind after `created`: speak, write, review, playground, check).
- At most 60 waiting items; text at most 240 characters; ids are short and stable (`t` + 6 hex).

**Stage 1: `sweep(now=None)`** (code only; idempotent; cheap)

- Marks waiting items `due` when `due <= today` or their `when` holds; sets `fired`.
- Drops items past `until` (status `dropped`, note "expired").
- Annotates items with manual work on their target since `created` (from `log.jsonl` and the unit's status), once
  per piece of work.
- Computes `gap_days` (days since `used`), sections that slipped, reviews due.
- Runs on: `Agentic` creation when `used` is set, every `GET ag/state`, and a daemon timer to the next local
  midnight plus 5 minutes while the server lives.

**Stage 2: `plan_day()`** (one Claude call; phase 2)

Its role: consolidate yesterday and start the day. During the day the teacher owns the plan (the ops below, in real
time); the planner doesn't run again until the next day, and what the teacher added, changed, closed, deferred or moved
that day it leaves as it is (the teacher's open tasks of the day come first in it). The teacher sees its whole backlog:
the `timeline` section lists the due reminders, then the waiting ones soonest first (the next 15, the rest counted;
all of them in `agentic/plan.json`).

- Runs once per local date (`planned`), claimed under the lock with `planning: ts` (stale after 10 minutes) so two
  servers never both run it. In a background thread; never blocks a request. Failures back off (no retry storm) and
  never break the chat: without a plan the teacher still gets stage 1's result.
- Skipped when `used` is older than 7 days; `GET ag/state` (opening Tandem) starts it when today's is missing.
- `claude_json.ask` with the background model, no tools. Prompt: stage 1's result, yesterday's open tasks with ids,
  the scratchpad, `de.mind.brief("teacher")`, the course position and section states, reviews due, today's date.
- Schema: `{keep: [task id], drop: [task id], add: [{text, why, target?, from?: timeline id}], note}`; the result is
  3 to 5 open tasks. Kept tasks keep their ids. Task: `{id, text, why, target, from, created, status:
  open|done|deferred|dropped, day}`.

**The plan's ops** (`apply_plan(ops)`, which the plan tools call: add_reminder, update_reminder, add_task, update_task,
write_notes; each op validated; a bad op is refused with a reason and the rest still apply)

- `{"op": "remind", "text", "in_days"|"on"|"when", "until"?, "target"?}`
- `{"op": "reminder", "id", "text"?, "target"?, "until"?, "when"?, "status"?}` edits a reminder, waiting or due
  ("status": done | dropped closes it; "when" makes it wait for an event); `{"op": "reschedule", "id", "in_days"|"on"}`
  moves one to a day (`in_days: 0` or today: due now). Quiet lines: "Reminder updated", "Reminder moved to today"…
- `{"op": "task", "text", "why"?, "target"?, "from"?}` (no id) adds a task to today's list after the open ones,
  `by: "teacher"`; with `from` (a live reminder) and no text it takes the reminder's text and target: bringing the
  backlog forward. At most 8 open tasks.
- `{"op": "task", "id", "text"?, "why"?, "target"?, "status"?}` edits one (status done | deferred | dropped, or open to
  reopen it; a closed one is reopened before it can be closed otherwise). A task with `from` that is done closes its
  reminder too (with a note); dropping it leaves the reminder as it was.
- `{"op": "scratch", "text"}` (replaces the whole scratchpad; at most 2000 characters)

**Ad-hoc cards: the Playground's machinery, unchanged**

- The teacher's cards live in a hidden Playground session, the container: id `ag-YYYYMMDD` (a new one per local
  day, made on demand; `plan.json` `container` names the current one). `Playground.add_card`, `submit`, `_record`,
  the photo search, `pg/assess` and Save as drill then work as they are.
- `Playground.sessions()` leaves out ids starting `ag-`; `Playground.new()` never ends them; `Playground.thread(sid)`
  returns the `ag:` thread for them; `ingest_record` skips them (the conversation's own ingest covers them).
- Container sessions have no clock, no minutes and no wrap: `plan`, `choice` and `wrap` cards are refused there
  (`CardError`: the teacher steers in the chat).

**What the teacher is told each turn: server context sections**

`Coach.context_block(context, label, mode, old, rp_line)` merges server sections with the page's own, then calls
`tutor_base.context_block` (give it an optional `cap`; the Coach uses 14000). Sections are hashed like the page's,
so only what changed is sent, and all of it again after a compaction (the assistant already clears the hashes).
Order: server sections first.

| Section | Content |
|---|---|
| `today` | date, weekday, days since the last Tandem turn |
| `now` | the machine's local time, 24 h, with the part of the day ("08:15 (morning)"; night is 22:00 to 05:00), and when the learner's last message (chat.jsonl's last learner turn) is more than 20 min old: "their last message was 3 h 20 min ago" / "yesterday at 21:40" / "N days ago (date at HH:MM)". Sent every message, by design. |
| `since_last_time` | what happened since `seen.ts` outside this conversation: log lines (grouped, clipped), units or sections that changed state, the gap, and `removed_by_the_learner` (reminders and tasks the learner removed on the Memories page). Empty when nothing did. |
| `course` | level, current unit, each section's state with score against bar, the next unit; units done with the teacher |
| `tasks` | today's open tasks with ids and why (or "today's plan is being prepared") |
| `timeline` | due and overdue reminders with ids, how late, their notes; how many are waiting |
| `scratchpad` | the teacher's own notes |
| `reviews` | cards due |
| `recent_chat` | only when the thread has no session yet but `chat.jsonl` has turns (a lost session): the last turns, clipped, so the conversation goes on |

`seen.ts` moves forward in `Coach.on_turn` (below), after the message was written to the process.

**Routes** (`deutsch.py` hands every `ag/…` path to `Agentic.get` / `Agentic.post`, as it does `pg/…`)

- `GET ag/state` → `{thread, used, container, course (section states of the current unit), tasks, timeline (due),
  waiting, next_due, planning, planned, plan_wait, gap_days, reviews_due}`; runs `sweep`, starts stage 2 if today's is
  missing (`?peek=1`: never starts it); sets nothing else. `plan_wait`: today's plan is missing and a planner is on it
  (started by this call or before), so the day's first message is worth holding for it; false when it can't come
  (never used, idle a week, backing off, failed for the day).
- `de.agentic` on the hub: `{profile, planned, tasks}` when a plan lands, `{profile, planned: null, failed: true}` when a
  run ends without one.
- `POST ag/enter` → sets `used` (each entry), starts today's plan at once, returns `ag/state`.
- `POST ag/again` `{ref: "ag-YYYYMMDD#n"}` (the page's "Do it again"): that card's spec copied onto today's container
  as a new card (its photos copied while their files exist, else searched again; one open card at a time; meta cards
  refused) → `{card, sid, again}`. The teacher's own actions are tools (below), not page routes.
- `POST ag/tool` `{profile, name, input}` or `{profile, list: true}`: Tandem's tools (server.py; only with the header
  `X-Tandem-Secret`, random per server start, compared in constant time, never in a page or an event; else 403) →
  `Agentic.tool` → `{text, isError}`, or the tool list.

**The teacher's tools** (`agentic.TOOLS`, JSON Schemas; `tandem_tools.py` serves them over MCP stdio: initialize,
tools/list, tools/call, ping; its config (`--mcp-config`, 0600, in the temp folder, outside every Read rule, removed at
exit) names the server's actual URL (server.py tells `agentic.configure_tools` once it has bound its port), the
profile and the secret; the Coach's `--allowedTools` lists `mcp__tandem__<name>`, no other thread's does):
open_page {href} (the allow-list, unit, step and grammar ids checked), open_card {ref}, give_card {card},
replace_card {card}, repeat_card {ref}, mark_done {unit, sections}, add_reminder, update_reminder (edit, close, move:
in_days 0 = due now), list_reminders {status?}, add_task, update_task, write_notes {text}, remember (add / forget /
evidence, as a `mind` block did), search_cards {query?, type?, since?, limit?}, get_card {ref}. What changes the screen
is published as `de.agentic {profile, do: "open", href, label, at}` and kept as plan.json `screen`, which a Tandem
window opened later shows once (within 6 hours); mark_done and the plan tools publish `{do: "refresh"}`.
- `GET ag/cards` → `{today, days: [{day, sid, cards, done, open}]}`: the days with cards, newest first.
- `GET ag/memory` → the learner's view of the plan (the Memories page), in display order: `{used, notes, tasks: [{id,
  text, why, status, day, by, removed, target}] (open first, then those closed today), reminders: {due: [{id, text, when,
  late_days, notes, target}], waiting: [{id, text, when, until, target}] (dated soonest first, then events, their
  triggers in plain words: "when unit 6 (A2) is done", "after your next speaking session"), closed: [{id, text, status,
  closed, removed}] (14 days)}, units: [{unit, label, done_at, sections: [{section, at, state}]}]}`. Targets in words.
- `POST ag/memory/remove` `{kind: "reminder" | "task", id}`: the learner removes one: status `dropped`, `closed` now,
  `removed_by: "learner"` (a reminder also gets the note "removed by the learner"); refused for a closed one; publishes
  `{do: "refresh"}` → the view again. The teacher hears of it in `since_last_time`.
- `POST ag/reset` `{memory: bool}` (server.py, not `Agentic.post`: it first drops the conversation's assistant
  thread, stopping a reply in flight) → `Agentic.reset` → `{trash, memory, moved: [names]}`. Under the store's lock;
  nothing is deleted, everything is moved to `<profiles base>/profiles/.trash/tandem-<pid>-<YYYYmmdd-HHMMSS>/` (beside
  the profile folders, so outside every Read rule). Conversation only: `chat.jsonl` moved; `seen` and `screen`
  forgotten; plan, notes, tasks, reminders and cards stay. With memory, also: `plan.json` copied to the trash and reset
  to empty (`used` stays), `cards.md` and every `playground/ag-*` container with its photos and clock moved (an open
  card too). Saved drills stay (they are the learner's, in `drills.json`). A planner still running finds its claim
  (`planning`) gone, so its result is dropped.
- `agentic/cards.md` (generated): one short line per card ever made, newest first, with its stable ref
  (`ag-YYYYMMDD#n`), day, type, title, level, state and score, the result clipped, missed topics, "again of";
  rewritten whenever a container card is added, replaced, gets its photo or is submitted. The Coach greps it; the
  other tutors' deny rule covers it.
- `GET ag/report?after=<ts>` → `{text, upto}`: what was finished since `after`, as the "[App]" message's text: each
  activity with its result, then the affected sections' state against their bar. Empty text when nothing counts.
- `GET ag/chat?before=<n>&limit=50` → older turns from `chat.jsonl` for "Earlier messages".

### 3.2 `app/assistant.py` and `app/server.py`

- `server.py`: `profiles={"de": ..., "pg": ..., "ag": self.deutsch}`.
- `profiles.py` `for_thread`: `ag:<pid>` → `self.api(pid).agentic.coach()`; `chat_left` for `ag:` threads →
  `api.agentic.chat_left(thread, session)` (queues the Learner Mind's chat ingest, as the tutor's does).
  Deleting a profile drops its `ag:` thread too.
- `assistant.py`: two optional profile hooks, both guarded with `getattr` so other profiles are untouched:
  - `on_turn(thread, role, text, origin)`: called after a user message was written to the process, and at `result`
    with the reply's text. The Coach appends to `chat.jsonl` and moves `seen.ts`.
  - on `compact_boundary`: `on_compacted(thread, session)` → the Coach queues the chat ingest now (the transcript on
    disk still has everything, so nothing is lost by harvesting after the fact).
- `Coach.tutor`: the learner's `_Tutor` without the Skill (as `_NoSkills`), with `COMPACT` replaced by a
  Tandem instruction (keep: where the course stands, what is open and unfinished without its answers, what was
  promised, how the learner felt about pace; the plan, tasks and scratchpad come back in app-context, so don't
  restate them).

### 3.3 Privacy of the plan store (from the other tutors)

- The tutor (`de:`), the Playground teacher (`pg:`), the Learner Mind's maintainer and every `claude_json.ask` that
  has Read must not read `agentic/**`: their allow rule `Read(/<prog>/**)` gets a matching deny,
  `--disallowedTools "Read(/<prog>/agentic/**)"` (both path spellings, as `read_rules` does). Verify with a real
  call that the deny wins under `--permission-mode dontAsk`; if the CLI flag behaves differently, keep the store
  outside what they may read instead (never rely on the prompt).
- The Coach may Read the course and the learner's progress, including `agentic/`.
- The mind's chat ingest of an `ag:` thread strips fenced `plan` blocks from the text it is shown.
- `mind.brief` is not given anything from the plan store.
- It is not secret from the learner: the Memories page shows notes, tasks, reminders and sections done (`ag/memory`).
  `AG_PROMPT` and `PLAN_SYSTEM` say so: write plainly and kindly, and respect a removal.

### 3.4 Why compaction can't lose anything

- Durable state is never only in the conversation: it is in `plan.json`, the Learner Mind and the progress files,
  and reaches the teacher as context sections, all resent after a compaction.
- The system prompt holds the rules, the card catalog and a slow dossier (name, level, coverage, mistakes, the
  mind's brief) rendered **once per local day** and cached in memory with its date. It must not change between
  turns: the assistant restarts the process whenever the system prompt changes.
- The visible log is `chat.jsonl`; the page keeps only the latest entries locally.

### 3.5 The Coach's system prompt (`AG_PROMPT`)

Write it in the voice of `PG_PROMPT` and `TUTOR_PROMPT`, reusing `CATALOG`, `MIND_BLOCKS`, the scope rule ("Stay
inside what they've been taught") and the measuring notes. It must say:

- You lead one endless conversation; you see the page beside the chat through app-context; "[App]" messages are the
  app's reports, never the learner.
- The loop: decide what's next from `course`, `tasks`, `timeline` → `show` the course's own section first → wait
  for the "[App]" report → respond, probe from another angle if unsure → `done` when ready and you agree → next.
- One thing open at a time. While something is open, never give its answers; nudge, then hint.
- Reuse first; a `card` only for more practice than the unit has, a different angle, or a probe.
- `done` works only for sections the app shows as `ready`; if refused, the app says why. You may hold a ready
  section back, and say why in a line.
- The tools: what each is for, and the rules the schemas can't hold (one thing open at a time; after opening a page or
  giving a card, end the turn and wait for the "[App]" report; no exercise in the chat; never claim an action a tool
  didn't confirm). No fenced-block syntax; the Learner Mind's part says `remember` instead of `mind` blocks.
- The plan: the plan tools; the scratchpad is yours (short, rewritten whole); reminders for what must come back,
  with a target when there is one. Other tutors can't read it; the learner sees it on Memories and may remove items
  (write plainly and kindly; respect removals). Facts about how they learn go to `remember`. The learner can save any
  card to their Saved page.
- Time: greet for the time of day (`now`); late at night or short on time, keep it short and small; after hours away
  within a day, a quick "welcome back" and re-check what was open; reports may say how long a card took.
- After time away: read `since_last_time`, re-check before going on (a short warm-up on what slipped), don't replay
  every overdue reminder: merge, drop, reschedule.
- A new learner: ask what they know; offer Test out (`#/de/unit/<id>/testout`) or the level test rather than
  guessing.
- The learner may take over at any time (skip, "I know this", pick something else): follow, then replan.
- Chat replies short; explanation language as the tutor's; exam mode as the tutor's.

open_page's targets: Today, a unit and its steps (also `testout`), a grammar rule and its practice, cheat sheets,
Review, Vocabulary, Speak, Write, Listen & read, mix, a level test. Anything else is refused by the server with a reason.

## 4. Front end

### 4.1 Tandem (`static/js/teacher-mode.js`, new, small; wired from `main.js`)

- State: `sessionStorage` flag per window (`teacherMode`), plus a class on `#app` (`teacher-mode`).
- Enter: the sidebar's Tandem item (`#/de/tandem`; the old `#/de/teacher` redirects). Leave: any other sidebar item (a click handler on
  `#nav-de .nav-item` clears the flag before the route changes). Reload keeps the mode.
- While on, the panel shows `ag:<pid>` (assistant.js: one place decides the shown thread; in Tandem it is the
  `ag:` thread whatever `pageContext` says), is always open, and its close button leaves Tandem.
- Layout (CSS in `static/app.css`, tokens only): with nothing open (`#/de/tandem`) the chat fills the main area,
  unboxed, its messages and composer in a centred column (760px at most), its header a quiet top bar. With something
  open (`tm-open`: any other route) the chat keeps the left (about 42% beside the sidebar, min 380px; the resizer keeps
  its own width key) and the page floats on the right in a rounded panel (min 420px) with a slim header (its label and
  a close back to `#/de/tandem`). Narrow windows (under 900px): chat only; while something is open, a "Show exercise" /
  "Back to chat" switch.
- Keep the house style: floating rounded surfaces, no divider lines, fade-on-scroll, never auto-scroll the chat
  while the learner reads back, petrol accent tokens only (`--act*`), no new colours.

### 4.2 The Tandem page (`language/static/js/teacher.js`, routes `#/de/tandem` and `#/de/tandem/plan`)

`#/de/tandem` is the chat alone (`#view` stays empty). The overview (the teacher's plan for today, where the course
stands: the current unit's sections as open / ready / done, what's waiting on the timeline: count, next due) opens in
the panel at `#/de/tandem/plan`, from the Plan button in the chat's top bar. Quiet, read-only; from `GET ag/state`.

There is no start button: Tandem is a chat. Entering it calls `ag/enter` (which starts the day's plan); the empty chat
is almost nothing: the small spark and "Say hi to begin.", centred, the composer below; no suggestion buttons
anywhere while an `ag:` thread is shown (the Tandem page contexts carry none, and `renderSuggestions` gives none for
`ag:`). The note that Tandem uses more Claude usage lives in Settings. The conversation starts with whatever the
learner writes. The day's first message waits for the day's plan when one is
on its way (`plan_wait`): it shows at once with "Your teacher is preparing today's plan…" in place of "Thinking…" and
goes once `de.agentic` arrives; a failed run, a planner no longer on it (checked every 5 s) or 90 s end the wait, and
Stop cancels it (the text goes back in the box). The chat's menu in Tandem has only the model: it always sends the
page (the manual course's "Don't share" doesn't apply) and compacts by itself.

The day's cards: a rail on the chat page's right edge (the Playground canvas's own rail, ticks and tip), today's by
default, with a day filter on top (a pop-up of the days with cards, "Today" first; back to today on the next visit);
a tick opens that card in the panel (`#/de/tandem/cards/<YYYY-MM-DD>/<n>`), where the canvas shows only the card on
stage and the panel's header has the same day filter. Alt+↑ / Alt+↓ move between the day's cards (from the chat they
open the last or the first); Esc closes the panel. A past day's cards are for looking back: finished ones with their
feedback, unfinished ones not workable there; any of them, and a finished one today, has "Do it again", which sets it
on today's canvas (`ag/card {again}`) and tells the teacher with an "[App]" line. `#/de/playground/ag-…` redirects to
the day's cards. No rail under 900px (the shortcuts still work).

### 4.3 Tools in the chat (`static/js/assistant.js`, for `ag:` threads only)

- `assistant.py` publishes `assistant.tool` and `assistant.tool_result`; for `mcp__tandem__*` calls the result event
  carries the result's text. Each such call is one quiet line in its place in the reply: while it runs, a calm line of
  what it's doing ("Preparing a card…", "Opening a page…"), then its result ("Opened: Hallo! · Grammar", "Reminder set
  for 8 Dec", "Not marked: …"; the teacher's ids are left out of the line; a refusal says what didn't happen). Lines
  that opened something link to it. The lookups (search_cards, get_card, list_reminders) stay out of the text, as a
  Read does: the working line says them.
- No fix loop for tools: the teacher has the refusal in the same turn. A stray tagged fence in a Tandem reply is hidden,
  never applied; the Tutor and the Playground teacher keep their blocks.
- The page follows the server (`teacher-mode.js` `showScreen`): `de.agentic {do: "open"}` opens the page in every Tandem
  window of the learner, recorded as what the teacher opened (for the unfinished report); `ag/state.screen` brings it
  to a window opened later, once. A reply lost by the page (the tab closed or reloaded while it came; "Interrupted")
  is filled in from the log when Tandem opens again.
- For every thread, the streamed text is settled before it's rendered: a fence still arriving, an open bold or code
  span, a half-written link, a table without its separator row are held back or closed; the blocks the Tutor and the
  Playground teacher write show a placeholder while they stream ("Preparing a card…").

Exercises are cards, never chat (AG_PROMPT and PLAN_SYSTEM say so, with the reason: a card records the result, which
feeds the measures and the history; the chat records nothing).

### 4.4 Reports from the app

- `DeutschAPI.log` also publishes `de.activity` `{profile, type, ts}` on the hub.
- In Tandem, `teacher-mode.js` listens: on activity it waits 1.5 s (so a step's lines arrive together), asks
  `GET ag/report?after=<last reported ts>`, and when there is text sends it with `tell(text, agThread, "app")`.
  `tell` already queues while the teacher is answering.
- Container cards keep the canvas's own report ("[Playground] Card n … done"), worded "[App]" for `ag-` sessions and
  with how long it took ("done, took 4 min": the card's `created` to its `done_at`, the server's times).
- Closing what the teacher opened sends nothing: the learner may close a page or a card whenever they like. The
  status goes with their next message: the page's own context says what is open, the server's `open_card` section
  says whether a card of the teacher's still waits on today's canvas, and the chat page's context notes what they
  closed without finishing.
- "[App]" messages render as one small event line in the chat (not a learner bubble), expandable to the full text.

### 4.5 The canvas for container sessions (`language/static/js/playground.js`)

For a session whose id starts `ag-`: no clock, no time line in messages, no End / Continue / Delete, no kickoff, no
"Next card" button (the teacher decides), title "From your teacher", back link to `#/de/tandem`. Everything else
as it is, including "Save to do again later" (the bookmark) on every card, today's or a past day's (the past-day
placeholder has it too). `save_drill` marks the source card (`card.drill`) so the bookmark shows filled on reopen and a
second save is no duplicate; deleting the drill unmarks it.

### 4.6 Elsewhere

- `static/index.html`: the sidebar item, after Today: `<a class="nav-item" href="#/de/tandem"
  data-nav="de/tandem">` with an existing icon and the name "Tandem".
- Unit page (`unit.js` `clearRow`): when the payload has `teacher`, a meter the teacher confirmed carries a small
  mark and its title says so ("Confirmed by your teacher on 5 Dec"); a unit done with the teacher shows "Completed
  with your teacher" in the head. The course map (`path.js`) marks such units quietly. Nothing shows for learners who
  never used Tandem.
- Today (`today.js`): when Tandem was used and something is due or open, one quiet line: "Your teacher has 3
  things waiting", linking to `#/de/tandem`. No Claude call.
- Settings: a Tandem section: one line on what it is, the muted usage note, and "Reset Tandem…": an app modal with
  two choices, "The conversation only" (default) and "The conversation and its memory", and a danger "Reset" →
  `POST ag/reset`; then a toast, the local Tandem chat dropped (shown again
  empty when Tandem is on screen), the Tandem window's session keys cleared.
- Memories (`mind.js`): once Tandem was used, a Tandem tab (after Current): an explanation line with a link to
  Settings, "Its notes", "Today" (tasks, open first), "Reminders" (Due with lateness, Coming up by date or trigger,
  closed in the last two weeks folded), "Done with your teacher" (sections per unit). Read-only, except a remove button
  on open tasks and reminders (confirm → `ag/memory/remove`). It follows the teacher's changes live (`de.agentic` events,
  other than `open`, reload `ag/memory`).
- The Plan overview (`#/de/tandem/plan`) shows due reminder texts ("due today", "N days late"), the waiting count and
  a link "All of it in Memories" (opens the Tandem tab).
- Settings (`settings.js`, `deutsch.py` `SETTINGS` and its validation): `background_model` (`sonnet` default; the
  same choices as the panel's model picker), described as "Used for the daily plan and for keeping your memories".
  `mind.py`'s three `model="sonnet"` (ingest, lint, import) and the planner read it.
- Endless thread in the browser: for `ag:` threads `persist` keeps the latest 150 entries; "Earlier messages" at the
  top of the chat loads older ones from `ag/chat` (rendered plain, blocks hidden).
- `README.md`: a short paragraph under the feature list. `language/docs/DESIGN.md`: a section pointing here.

## 5. Phases

Each phase ends with every `language/tools/check_*.py` passing (run them all), `node --check` clean on every changed
`.js` file, and the server starting on a throwaway progress folder.

| Phase | Scope | Done when |
|---|---|---|
| 1 | Server core: `agentic.py` (store, sections and gate, timeline, sweep, context sections, routes, container cards, report, chat log), the Coach and `AG_PROMPT`, the assistant hooks, the `ag` profile wiring, privacy rules, `de.activity`, the `background_model` setting (stored and validated only), `check_agentic.py` | the new check covers every rule in §3.1 to §3.3 with Claude stubbed, and passes |
| 2 | The planner (stage 2), its scheduling and claim, the background model in `mind.py` and the planner, checks for both | `check_agentic.py` covers once-a-day, the 7-day skip, the claim, stable ids, failure back-off; `check_mind.py` still passes |
| 3 | Front end: §4 | a Tandem session works end to end in the browser against a throwaway folder |
| 4 | Live verification with real Claude calls, fixes, docs (trim this file to what was built) | the test script below passes by hand |

Phases 2 and 3 can run at the same time after phase 1 (they touch different files: 2 is `agentic.py`'s planner part,
`mind.py`, checks; 3 is `static/` and `language/static/`, plus `index.html`).

### End-to-end script (phase 4)

1. Open Tandem on a fresh profile and write "hi": it waits for the day's plan, then the teacher greets, says how
   Tandem works and asks where to begin.
2. The teacher shows unit 1's words; do the step; an "[App]" line appears and the teacher reacts.
3. Ask a question mid-exercise: the teacher answers without giving the key away.
4. The teacher sends an ad-hoc card; submit it; it reacts.
5. Ask it to mark a section done that isn't ready: refused with the reason. Bring one to its bar: marked, and the
   unit page shows the confirmation.
6. "Remind me of this in 3 days": a reminder is stored with a fixed date; not readable by the tutor's process.
7. Leave to manual mode, do a grammar step, come back: the teacher knows (since_last_time) without a visible message.
8. Force a compaction (the panel's Summarize): the next reply still knows the plan, tasks and section states.
9. Move the clock (a test hook or edited file dates): the reminder is due, the planner makes tasks, and they reach
   the teacher with the first message of the day.

## 6. Constraints for whoever builds this

- Python standard library only; vanilla JS modules; no new dependencies; no build step.
- Match the code's style: module docstrings that explain the design, comments that say why, small helpers.
- Never read or write the real learner data (`language/content/progress`, `profiles/`): checks and trial runs use a
  temporary folder (`DEUTSCH_PROGRESS`), and trial servers use port 8799 and their own `--workspace`.
- Nothing personal in tracked files (no names, no `/Users/…` paths, no usage numbers).
- Format ids, the bundle id and config folders named `language-hub` stay as they are.
- Don't commit or push; leave the work in this checkout.
- Deviations from this plan are fine when the code shows a better way: note each one, with the reason, in the
  final report.
