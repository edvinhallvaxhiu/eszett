# Tandem (agentic mode): design and implementation plan

One endless conversation with a teacher that drives the learner through the course: it opens the course's own
sections beside the chat, probes, and moves on only once a section is mastered. It keeps a private plan (a timeline,
a scratchpad, today's tasks) that a daily background planner keeps in order.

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
- **Driving.** The teacher writes fenced blocks, applied when its reply ends (the pattern `card`, `mind` and
  `action` blocks already use): `show`, `card`, `done`, `plan`, `mind`.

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

- Runs once per local date (`planned`), claimed under the lock with `planning: ts` (stale after 10 minutes) so two
  servers never both run it. In a background thread; never blocks a request. Failures back off (no retry storm) and
  never break the chat: without a plan the teacher still gets stage 1's result.
- Skipped when `used` is older than 7 days; `GET ag/state` (opening Tandem) starts it when today's is missing.
- `claude_json.ask` with the background model, no tools. Prompt: stage 1's result, yesterday's open tasks with ids,
  the scratchpad, `de.mind.brief("teacher")`, the course position and section states, reviews due, today's date.
- Schema: `{keep: [task id], drop: [task id], add: [{text, why, target?, from?: timeline id}], note}`; the result is
  3 to 5 open tasks. Kept tasks keep their ids. Task: `{id, text, why, target, from, created, status:
  open|done|deferred|dropped, day}`.

**The teacher's `plan` block ops** (`apply_plan(ops)`; each op validated; a bad op is refused with a reason and the
rest still apply; at most 12 ops a block)

- `{"op": "remind", "text", "in_days"|"on"|"when", "until"?, "target"?}`
- `{"op": "reminder", "id", "status": "done"|"dropped"}` and `{"op": "reschedule", "id", "in_days"|"on"}`
- `{"op": "task", "id", "status": "done"|"deferred"|"dropped"}`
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
| `since_last_time` | what happened since `seen.ts` outside this conversation: log lines (grouped, clipped), units or sections that changed state, the gap. Empty when nothing did. |
| `course` | level, current unit, each section's state with score against bar, the next unit; units done with the teacher |
| `tasks` | today's open tasks with ids and why (or "today's plan is being prepared") |
| `timeline` | due and overdue reminders with ids, how late, their notes; how many are waiting |
| `scratchpad` | the teacher's own notes |
| `reviews` | cards due |
| `recent_chat` | only when the thread has no session yet but `chat.jsonl` has turns (a lost session): the last turns, clipped, so the conversation goes on |

`seen.ts` moves forward in `Coach.on_turn` (below), after the message was written to the process.

**Routes** (`deutsch.py` hands every `ag/…` path to `Agentic.get` / `Agentic.post`, as it does `pg/…`)

- `GET ag/state` → `{thread, used, container, course (section states of the current unit), tasks, timeline (due),
  waiting, planning, planned, gap_days}`; runs `sweep`, starts stage 2 if today's is missing; sets nothing else.
- `POST ag/enter` → sets `used` (first use; and each entry), returns `ag/state`.
- `POST ag/plan` `{ops}` → `apply_plan`; `POST ag/done` `{unit, sections?}` → `confirm`.
- `POST ag/card` `{spec}` → `add_card` into the container (making today's when needed) → `{card, sid}`.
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

### 3.3 Privacy of the private store

- The tutor (`de:`), the Playground teacher (`pg:`), the Learner Mind's maintainer and every `claude_json.ask` that
  has Read must not read `agentic/**`: their allow rule `Read(/<prog>/**)` gets a matching deny,
  `--disallowedTools "Read(/<prog>/agentic/**)"` (both path spellings, as `read_rules` does). Verify with a real
  call that the deny wins under `--permission-mode dontAsk`; if the CLI flag behaves differently, keep the store
  outside what they may read instead (never rely on the prompt).
- The Coach may Read the course and the learner's progress, including `agentic/`.
- The mind's chat ingest of an `ag:` thread strips fenced `plan` blocks from the text it is shown.
- `mind.brief` is not given anything from the private store.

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
- The blocks, with one example each, and what the app does with them. Never claim what a block didn't do.
- Private memory: `plan` ops; the scratchpad is yours (short, rewritten whole); reminders for what must come back,
  with a target when there is one. Facts about how they learn go in `mind` blocks.
- After time away: read `since_last_time`, re-check before going on (a short warm-up on what slipped), don't replay
  every overdue reminder: merge, drop, reschedule.
- A new learner: ask what they know; offer Test out (`#/de/unit/<id>/testout`) or the level test rather than
  guessing.
- The learner may take over at any time (skip, "I know this", pick something else): follow, then replan.
- Chat replies short; explanation language as the tutor's; exam mode as the tutor's.

`show`: `{"href": "#/de/unit/a1-03/grammar"}`. Allowed targets: Today, a unit and its steps (also `testout`), a
grammar rule and its practice, cheat sheets, Review, Vocabulary, Speak, Write, Listen & read, mix, a level test.
Anything else is refused by the page with a reason.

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
the panel at `#/de/tandem/plan`, from the Plan button in the chat's top bar. Quiet, read-only; from `GET ag/state`. On
first use the chat's empty state says what Tandem is and that it uses more Claude usage than the manual course, with a
Start button that sends the kickoff message ("[App] The learner opened Tandem for the first time…").

### 4.3 Blocks (`static/js/assistant.js`, for `ag:` threads only)

Applied when a reply ends, in the tab that sent the message (as `applyCards` is):

- `card` → `POST ag/card`, then `go("#/de/playground/<container sid>")`. Rejections go back to the teacher through
  the existing fix loop (`[From the app, not the learner] …`, at most 2 tries).
- `show` → validate against the allow-list, then `go(href)`. One per reply.
- `done` → `POST ag/done`; a quiet line under the reply ("Grammar marked done" / "Not marked: …"); a refusal is told
  to the teacher once.
- `plan` → `POST ag/plan`; a quiet line ("Reminder set for 10 Dec", "2 notes saved"); refusals told once.
- `mind` → as today.
- Blocks are hidden in the chat text (as `hidePlaygroundBlocks` does), each replaced by its one quiet line.

### 4.4 Reports from the app

- `DeutschAPI.log` also publishes `de.activity` `{profile, type, ts}` on the hub.
- In Tandem, `teacher-mode.js` listens: on activity it waits 1.5 s (so a step's lines arrive together), asks
  `GET ag/report?after=<last reported ts>`, and when there is text sends it with `tell(text, agThread, "app")`.
  `tell` already queues while the teacher is answering.
- Container cards keep the canvas's own report ("[Playground] Card n … done"), worded "[App]" for `ag-` sessions.
- Leaving unfinished: when the route changes away from something the teacher opened (`show` or a card) and no
  report was sent since it opened, send "[App] The learner left <label> without finishing." with the page's last
  context summary (take `pageContext.get()` just before the route changes).
- "[App]" messages render as one small event line in the chat (not a learner bubble), expandable to the full text.

### 4.5 The canvas for container sessions (`language/static/js/playground.js`)

For a session whose id starts `ag-`: no clock, no time line in messages, no End / Continue / Delete, no kickoff, no
"Next card" button (the teacher decides), title "From your teacher", back link to `#/de/tandem`. Everything else
as it is.

### 4.6 Elsewhere

- `static/index.html`: the sidebar item, after Today: `<a class="nav-item" href="#/de/tandem"
  data-nav="de/tandem">` with an existing icon and the name "Tandem".
- Unit page (`unit.js` `clearRow`): when the payload has `teacher`, a meter the teacher confirmed carries a small
  mark and its title says so ("Confirmed by your teacher on 5 Dec"); a unit done with the teacher shows "Completed
  with your teacher" in the head. The course map (`path.js`) marks such units quietly. Nothing shows for learners who
  never used Tandem.
- Today (`today.js`): when Tandem was used and something is due or open, one quiet line: "Your teacher has 3
  things waiting", linking to `#/de/tandem`. No Claude call.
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

1. Open Tandem on a fresh profile: first-use text, Start, the teacher greets and asks where to begin.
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
