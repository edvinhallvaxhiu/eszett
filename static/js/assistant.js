// The assistant panel: a headless Claude Code conversation that sees the page the learner is on.
// Pages describe themselves through pageContext (core.js); the server turns that into an
// <app-context> block and sends only what changed since the last message.
import { $, api, esc, store, ICONS, renderMarkdown, toast, pageContext, go, modKey, hydrateIcons, nextFrame, modal, confirmDialog, refreshBadges, render, isoDate } from "./core.js";
import { isTeacherMode, agThread, leaveTeacherMode, forgetTandemWindow, tandemContext } from "./teacher-mode.js";

/* Conversations are threads: one per learner's German teacher ("de", "de:<id>"), one per Playground session
   ("pg:<id>:<session>") and Teacher mode's endless one ("ag:<id>"), each with its own Claude session on the server. The
   panel shows the thread of the page you're on (in Teacher mode, always the teacher's); events are tagged with their
   thread, so a reply still lands where it was asked. */
const threads = new Map(); // thread -> {entries, session, roleplay, current}
let shown = "main";
let serverSessions = null; // thread -> session id, from /api/status
const isAg = (key) => String(key).startsWith("ag:");
const AG_KEEP = 150; // the endless thread keeps its latest entries in the browser; the rest are in the server's log
function thread(key) {
  if (!threads.has(key)) {
    let saved = store.get("chat.t." + key, null);
    if (!saved && key === "main" && store.get("chat.entries", null)) // from before threads
      saved = { entries: store.get("chat.entries", []), session: store.get("chat.session", null), roleplay: store.get("chat.roleplay", null) };
    const t = { entries: [], session: null, roleplay: null, ...saved, current: null };
    // The server moved on to another session for this thread (a new chat elsewhere): start afresh.
    // If it has none on record, the next message hands it this one to resume. (Teacher mode's conversation never starts
    // afresh: its log is the server's, and a new session carries on from it, so what's shown stays.)
    if (serverSessions?.[key] && t.session && serverSessions[key] !== t.session)
      Object.assign(t, isAg(key) ? { session: serverSessions[key], epoch: null } : { entries: [], session: null, roleplay: null });
    // A reply still coming in when the page was left isn't waited for here any more (initAssistant takes it up
    // again if the server is still answering it); otherwise it would say "Thinking…" for good. In Tandem every reply
    // that hadn't ended is marked (live: set until its done), so recoverReplies fills in the whole of it from the log;
    // elsewhere only one that had nothing yet. (resumed: initAssistant sets it again, after this, on one really resumed.)
    for (const e of t.entries) {
      delete e.resumed;
      if (isAg(key) && (e.pending || e.live)) { e.pending = false; delete e.live; if (!e.meta) e.meta = "Interrupted"; }
      else if (e.pending) { e.pending = false; if (!e.parts?.length && !e.meta) e.meta = "Interrupted"; }
    }
    threads.set(key, t);
  }
  return threads.get(key);
}
const chat = {
  busy: false,
  get thread() { return shown; },
  get entries() { return thread(shown).entries; }, set entries(v) { thread(shown).entries = v; },
  get session() { return thread(shown).session; }, set session(v) { thread(shown).session = v; },
  get current() { return thread(shown).current; }, set current(v) { thread(shown).current = v; },
  get roleplay() { return thread(shown).roleplay; }, set roleplay(v) { thread(shown).roleplay = v; }, // {mode, start, title}
};
const persist = (key = shown) => {
  const t = thread(key);
  let entries = t.entries.filter((e) => !e.transient);
  if (isAg(key) && entries.length > AG_KEEP) {
    entries = entries.slice(-AG_KEEP);
    // (the kept ones start with a message: a reply whose message was cut is the log's, and shows under Earlier messages)
    const i = entries.findIndex((e) => e.role === "user");
    if (i > 0) entries = entries.slice(i);
  }
  // (Tandem: a reply that has ended keeps only the calls that left something to click; the others showed nothing after
  // their result, and aren't kept either. One still coming keeps them all, as it may be taken up again after a reload.)
  if (isAg(key)) entries = entries.map((e) => (e.role === "assistant" && e.parts?.some((p) => p.kind === "tool" && !leavesMark(p))
    && !e.pending && !e.live && !e.resumed && e !== t.current ? { ...e, parts: e.parts.filter((p) => p.kind !== "tool" || leavesMark(p)) } : e));
  // (epoch: the reset the session was started after, assistant.init: the server resumes a session only with its own)
  store.set("chat.t." + key, { entries, session: t.session, epoch: t.epoch ?? null, roleplay: t.roleplay, ...(t.lastTurn ? { lastTurn: t.lastTurn } : {}) });
};

/** Show the conversation of `key` (the page decides: a Playground session has its own; in Teacher mode, the teacher's). */
function showThread(key) {
  if (key === shown) return;
  // (a message held for the day's plan was Tandem's: leaving it ends the wait now, the text back in the box)
  if (planHold && key !== shown) planHold.cancel();
  shown = key;
  pinnedEntry = null;
  renderModeChip();
  renderEarlier();
  renderChat();
  const box = $("#chat");
  box.scrollTop = box.scrollHeight;
  renderWho(); renderBusyNote(); paintModelName();
  if (document.documentElement.dataset.app === "language")
    $("#prompt").placeholder = key.startsWith("pg:") ? "Ask your Playground teacher…" : isAg(key) ? "Write to your teacher…" : "Ask your German teacher…";
  // (Tandem's empty chat is one calm line under the spark, in the middle: no heading, no suggestions; app.css)
  $("#chat-empty").classList.toggle("tm-empty", isAg(key));
  $("#chat-empty h2").textContent = isAg(key) ? "" : EMPTY_HEAD;
  $("#chat-empty p").textContent = key.startsWith("pg:") ? "Your Playground teacher. It builds the cards on the canvas one at a time and adapts to how you do. Ask for anything: more listening, an exam part, a topic you like."
    : isAg(key) ? "Say hi to begin."
    : EMPTY_TEXT;
  if (isAg(key)) checkEarlier(key);
}
/** A Playground session was deleted: so is its conversation (the server drops its session too). The panel goes back
    to the learner's German teacher (in Tandem, a reset Tandem conversation stays, empty). */
export function dropThread(key) {
  threads.delete(key);
  earlier.delete(key);
  store.set("chat.t." + key, null);
  if (shown !== key) return;
  const next = isTeacherMode() && key === agThread() ? key : homeThread();
  if (next === key) shown = null; // (so it draws again, now empty)
  showThread(next);
}
/** The learner's own German teacher: "de" for the original profile, "de:<id>" for the others. */
const homeThread = () => {
  const root = document.documentElement.dataset;
  return root.profileOriginal ? "de" : "de:" + root.profile;
};
let EMPTY_TEXT = "", EMPTY_HEAD = "";

/* ================= public API ================= */
export function openAssistant(focus = false) {
  $("#app").classList.add("show-assistant");
  if (!isTeacherMode()) store.set("assistantOpen", true); // (Teacher mode's chat is always open: not the learner's choice)
  if (focus) setTimeout(() => $("#prompt").focus(), 50);
}
export function toggleAssistant() {
  const app = $("#app");
  if (isTeacherMode()) return $("#prompt").focus(); // (the chat is Teacher mode's main column: it doesn't hide)
  app.classList.toggle("show-assistant");
  store.set("assistantOpen", app.classList.contains("show-assistant"));
  if (app.classList.contains("show-assistant")) $("#prompt").focus();
}

/** A message waiting in the box for the learner to change or send (a page's starter question): the panel opens with it
    and the caret at its end. What they had typed already stays, after it; an earlier starter they left as it was is
    replaced (else asking about one block after another piles up their questions). */
let drafted = "";
export function draft(text) {
  openAssistant();
  const prompt = $("#prompt");
  let had = prompt.value.trim();
  // (the starter line as it was, then what they typed: only what they typed stays; a starter they changed is theirs)
  if (drafted && (had === drafted || had.startsWith(drafted + "\n"))) had = had.slice(drafted.length).trim();
  prompt.value = had && had !== text ? `${text}\n${had}` : text;
  drafted = text;
  prompt.dispatchEvent(new Event("input"));
  setTimeout(() => { prompt.focus(); prompt.setSelectionRange(text.length, text.length); }, 50);
}

/** Send a message as if typed. opts.roleplay: start a role-play in that mode; an ask without one is another
    task, so it ends a role-play that runs (the course's rule). */
export async function ask(text, opts = {}) {
  openAssistant();
  if (chat.busy) return toast("Wait for the current answer, or press stop"); // before arming a role-play it would drop
  if (opts.roleplay) {
    chat.roleplay = { mode: opts.roleplay, start: true, title: opts.title };
    persist();
    renderModeChip();
  } else if (chat.roleplay) {
    chat.roleplay = null;
    persist();
    renderModeChip();
    toast("Role-play ended: ask for the debrief any time");
  }
  return send(text);
}

/** A message from the app itself to the conversation on screen (the Playground reporting a submitted card). While an
    answer is still coming it waits for it, and goes only if that conversation is still the one on screen. text may be
    a function, called when the message goes (so what it says, like the time, is as of then). extra: keys added to the
    message's context (Tandem's report: how far it reported, reported_upto, or which page's work it submits and how
    far, handed_in; the server notes them only once the message is sent), and `receipts`: what the message submits,
    drawn on the learner's side of the chat (receiptsEntry), never sent to Claude.
    -> a promise of whether the message reached the server (false: it failed, or was dropped from the queue because its
    conversation is no longer on screen), so Tandem's Submit can offer the work again (teacher-mode.js handIn). */
const queued = [];
// (a Tandem report: the app's message that says how far it reported, or what the learner's Submit covered)
const isReport = (q) => q.origin === "app" && typeof q.text === "string" && (Number.isFinite(q.extra?.reported_upto) || Array.isArray(q.extra?.handed_in));
// (a where line's unit, "- A1 unit 3 (a1-03)", or its "- Prüfung A1": what a later line about the same thing replaces)
const whereKey = (l) => (l.match(/^- (Prüfung [^:]+|[^(:]*\([^)]*\))/) || [, l])[1];
/** Two queued reports as one text: the earlier's lines, then the later's, then "Where it stands now:" with the earlier's
    where lines the later doesn't repeat, then the later's. */
function mergeReports(a, b) {
  const split = (t) => { const i = t.indexOf("\nWhere it stands now:\n"); return i < 0 ? [t, []] : [t.slice(0, i), t.slice(i + 22).split("\n").filter(Boolean)]; };
  const [ha, wa] = split(a), [hb, wb] = split(b.replace(/^\[App\]\s*/, "")), later = new Set(wb.map(whereKey));
  const where = [...wa.filter((l) => !later.has(whereKey(l))), ...wb];
  return ha + "\n" + hb + (where.length ? "\nWhere it stands now:\n" + where.join("\n") : "");
}
export function tell(text, key = shown, origin = "canvas", extra = null) {
  if (chat.busy) {
    // Two reports (or submissions) waiting for the same answer go as one: sent apart, the first would carry only its own
    // cursor, so the second's work would also go with it as since_last_time and be told twice. The earlier one's
    // "where it stands" lines stay, but a unit (or Prüfung) the later one names again goes by its newer line: the later
    // report lists only what moved since the earlier (agentic.py report, _told), so dropping the rest would tell it
    // nowhere. Their receipts stack in one group.
    return new Promise((done) => {
      const q = { text, key, origin, extra, done: [done] }, prev = isReport(q) && queued.findLast((x) => x.key === key && isReport(x));
      if (prev) {
        prev.text = mergeReports(prev.text, text);
        const upto = [prev.extra.reported_upto, extra.reported_upto].filter(Number.isFinite);
        const handed = [...(prev.extra.handed_in || []), ...(extra.handed_in || [])];
        prev.extra = { ...prev.extra, ...extra, receipts: [...(prev.extra.receipts || []), ...(extra.receipts || [])],
          ...(upto.length ? { reported_upto: Math.max(...upto) } : {}), ...(handed.length ? { handed_in: handed } : {}) };
        prev.done.push(done);
      } else queued.push(q);
    });
  }
  if (key !== shown) return Promise.resolve(false);
  return send(typeof text === "function" ? text() : text, origin, extra);
}
/** The assistant is free again (an answer ended, or the conversation was reset): the next queued message goes, in
    order. One for a conversation no longer on screen is dropped, and the one after it goes instead; if the assistant
    got busy meanwhile, the queue waits, as it was, for the next answer to end. */
function sendQueued() {
  if (!queued.length) return;
  setTimeout(() => {
    while (queued.length && !chat.busy) {
      const q = queued.shift(), went = (ok) => q.done?.forEach((f) => f(ok));
      if (q.key === shown) return send(typeof q.text === "function" ? q.text() : q.text, q.origin, q.extra).then(went);
      went(false);
    }
  }, 300);
}
export const assistantBusy = () => chat.busy;
export function endRoleplay(debrief = true) {
  if (!chat.roleplay) return;
  chat.roleplay = null;
  persist();
  renderModeChip();
  if (debrief) send("End the role-play here, and debrief me against its rubric.");
}

/* ================= sending ================= */
function setBusy(busy) {
  chat.busy = busy;
  if (!busy) busyThread = null;
  // (Eszett's study clock: waiting on a reply this window asked for counts as the page's study time)
  window.dispatchEvent(new CustomEvent("assistant-busy", { detail: { busy, here: !!chat.sentHere } }));
  const btn = $("#send");
  btn.classList.toggle("stop", busy);
  btn.innerHTML = busy ? ICONS.stop : ICONS.enter;
  btn.title = busy ? "Stop" : "Send (Enter)";
  btn.type = busy ? "button" : "submit";
  renderBusyNote();
}

/* Eszett: what a page without a description says about itself (it failed to load, or sets none), not "today". */
function noPageContext() {
  const failed = $("#view .empty-state h2")?.textContent === "Couldn't load this page";
  return { label: failed ? "A page that didn't load" : "This page", context: { page: failed ? "Eszett: a page that couldn't load (the learner sees an error)" : `Eszett: ${location.hash || "#/de"}` } };
}
/* What goes with a message: the learner mind's revision (the tutor rereads mind/index.md when it changes) and their exam,
   then what the learner is doing, then the rest, as the block is cut at 8000 characters. During a test (examMode) the
   tutor is told so even with sharing off, and gets no key, no "nudge" and no pointer to the unit's file. */
const CONTEXT_FIRST = ["exam_mode", "learner_mind", "page", "exercise", "rule", "options", "state", "their_answer", "result", "key", "task", "draft", "feedback"];
function tutorContext(ctx, off) {
  if (off && !ctx.examMode) return null;
  const all = off ? {} : { ...ctx.context };
  if (ctx.examMode) { delete all.key; delete all.state; delete all.unit_file; all.exam_mode = "on: a test is running. No answers and no hints on its items, even when asked directly; don't read the unit or exam files of this level."; }
  if (!off && mindHead) all.learner_mind = mindHead;
  if (typeof all.page === "string") all.page = all.page.replace(/^Deutsch hub\b/, "Eszett");
  const first = {};
  for (const k of CONTEXT_FIRST) if (k in all) first[k] = all[k];
  return { ...first, ...all };
}

/** Whether the page goes with the next message: the learner's choice, except in Tandem, which can't teach without it. */
const sharingOff = () => store.get("ctxOff", false) && !isAg(shown);
function pagePayload() {
  const ctx = pageContext.get() || noPageContext();
  const off = sharingOff();
  // A role-play is never a timed attempt (the course's rule): its messages aren't interview mode, nor tutor hints.
  const payload = { label: ctx.label, context: off ? null : ctx.context, timed: !!ctx.timed && !chat.roleplay };
  payload.context = tutorContext(ctx, off);
  // Tandem: the card on stage, what it is (the page's sections are its page's), and for a page card its page, whose work
  // since its last submission the server adds (agentic.py Coach.context_block puts the panel's line first among the page's)
  if (isAg(shown) && payload.context) Object.assign(payload.context, tandemContext());
  if (chat.roleplay) {
    payload.roleplay = chat.roleplay.mode;
    payload.roleplayStart = !!chat.roleplay.start;
  }
  return { payload, ctx };
}

// Typed by hand, a short "end the role-play" or "debrief me" ends a role-play like its End button (the sprint's
// briefs say: say "end" for the debrief); "let's wrap up here" doesn't. A reply with a "## Debrief" heading ends it too.
const RP_END_RX = new RegExp(String.raw`^\s*(?:(?:ok(?:ay)?|alright|all right|right|thanks|thank you|great|cool|fine)\b[\s,.!-]*)?(?:please\s+)?`
  + String.raw`(?:(?:let'?s|let us|can we|could we|i'?d like to|i want to)\s+)?(?:(?:end|stop|finish|wrap up)\b.{0,40}\b(?:role-?play|mock|interview|simulation)\b`
  + String.raw`|(?:(?:time (?:to|for)|give me|can i (?:get|have))\s+(?:a |the |my )?)?debrief(?:\s+me)?\b`
  + String.raw`|(?:end|stop)(?:\s+(?:it|here|now|please)){0,2}\s*[.!]*\s*$)`, "i");
const DEBRIEF_RX = /^#{1,3}\s*\**debrief\b/im;

/* Eszett: this tab's send, per thread, survives a reload (chat.sentHere doesn't), so the side effects of a reply that
   ends after one still happen here. */
const PENDING = "chat.pending.";
const markPending = (key) => { try { sessionStorage.setItem(PENDING + key, "1"); } catch {} };
const clearPending = (key) => { try { sessionStorage.removeItem(PENDING + key); } catch {} };
const hasPending = (key) => { try { return sessionStorage.getItem(PENDING + key) === "1"; } catch { return false; } };
function dropOtherPending(keep) {
  try { for (const k of Object.keys(sessionStorage)) if (k.startsWith(PENDING) && k !== PENDING + keep) sessionStorage.removeItem(k); } catch {}
}

/** -> whether the message reached the server (tell's callers learn it). */
async function send(text, origin = null, extra = null) {
  text = text.trim();
  if (!text) return false;
  if (chat.busy) { toast("Wait for the current answer, or press stop"); return false; }
  // Tandem: the day's first message waits for the day's plan, so the teacher's first reply already has its tasks; one
  // from the app too (a card submitted, a report), drawn as it will be meanwhile.
  if (isAg(shown) && !(await waitForPlan(text, origin, extra))) return false;
  // The learner (or the canvas, or Teacher mode's report of their work) spoke: the app may ask for fixes again.
  const report = isAg(shown) && /^\[App\]/.test(text);
  if (origin !== "app" || report) fixTries = 0;
  // (a report or a submission went to the teacher: the rail's ticks say it; `handed`, the pages a submission alone covered)
  const handed = Array.isArray(extra?.handed_in) && !Number.isFinite(extra?.reported_upto) ? extra.handed_in.map((h) => h?.scope) : null;
  if (report) window.dispatchEvent(new CustomEvent("teacher-report", { detail: { handed } }));
  const ending = !origin && !!chat.roleplay && text.length <= 80 && RP_END_RX.test(text);
  if (ending) { chat.roleplay = null; persist(); renderModeChip(); } // the server then says it ended: debrief now
  const { payload, ctx } = pagePayload();
  const { receipts, ...more } = extra || {};
  if (Object.keys(more).length) payload.context = { ...(payload.context || {}), ...more }; // (even with nothing else shared: the server needs it)
  if (receipts?.length) payload.receipts = receipts; // (kept with the turn in the server's log, and published with it)
  if (ending) payload.timed = false; // the message that ends a role-play is part of it
  if (clicked.length && payload.context) { payload.context.learner_clicked = clicked.join("; "); clicked = []; }
  $("#as-undo")?.remove();
  busyThread = shown;
  markPending(shown);
  chat.sentHere = true; // only the tab that sent the message applies Playground blocks
  setBusy(true);
  // (kept with the message's entry when it comes back as assistant.user: Retry sends it again as it was, receipts and all)
  sentExtra = extra ? { text, extra } : null;
  try {
    askedIn = shown;
    sending++;
    await api("/api/assistant/send", { text, page: payload, model: $("#model").value, thread: shown, session: chat.session, epoch: thread(shown).epoch ?? null, origin })
      .finally(() => sending--);
    if (chat.roleplay?.start) { chat.roleplay.start = false; persist(); }
    return true;
  } catch (e) {
    setBusy(false);
    // it never went: what they wrote is back in the box
    clearPending(shown);
    const prompt = $("#prompt");
    if (!origin && !prompt.value.trim()) { prompt.value = text; prompt.dispatchEvent(new Event("input")); }
    chat.entries.push({ role: "assistant", parts: [{ kind: "error", message: e.message }] });
    renderChat();
    return false;
  }
}
let sentExtra = null; // {text, extra}: what the message this window sent last carried (send)
let sending = 0; // messages on their way (send): until the server has taken one, its status can't show it as answering

/** The event stream came back after it dropped (events.js: a server restarted, the network): the events it missed are
    never sent again, and a server started again never ends a reply its old process was giving (its watch, IDLE_LIMIT,
    went with it). So, as initAssistant does at load, /api/status says where things stand: a reply this window still
    waits for that the server no longer runs is over ("Interrupted"; Tandem's is filled in from the log, recoverReplies,
    and the queue goes on); one still running is taken up again, its end bringing its whole text (settleResumed). */
export async function resyncAssistant() {
  if (!chat.busy || planHold || sending) return;
  const status = await api("/api/status").catch(() => null);
  if (!status?.assistant || !chat.busy || planHold || sending) return;
  const a = status.assistant, key = busyThread || shown, t = thread(key), cur = t.current;
  if (a.busy && (a.thread || "main") === key) { if (cur && !cur.compact) cur.resumed = true; return; }
  if (cur?.compact && !cur.compact.done) t.entries = t.entries.filter((e) => e !== cur);
  else if (cur) {
    cur.pending = false;
    delete cur.live;
    delete cur.summarising;
    if (isAg(key) || !cur.parts.length) cur.meta = "Interrupted"; // (as thread() does for a reply a reload cut off)
    dirtyEntries.add(cur);
  }
  clearPending(key);
  chat.sentHere = false;
  t.current = null;
  setBusy(false);
  if (a.busy) { busyThread = a.thread; setBusy(true); } // (another conversation's reply is coming: its end frees the box)
  persist(key);
  if (key === shown) renderChat();
  if (isAg(key)) await recoverReplies(key);
  sendQueued();
}

/* ================= Tandem: the day's first message waits for the day's plan =================
   Once a local day: POST ag/enter (writing to the teacher is use, so a week away doesn't stop the plan; it starts the
   planner when today's plan is missing) says whether a plan is on its way (plan_wait). If it is, the message shows at
   once with a quiet line in place of "Thinking…", and goes to the teacher once the plan has landed (de.agentic). Never
   for long: a failed run (de.agentic failed), a planner that stops being on it (asked again every 5 s) or 90 seconds
   end the wait; Stop, or leaving Tandem, cancels it and puts the text back in the box. */
let planReadyDay = null, planHold = null;
const PLAN_WAIT_MAX = 90000;
async function waitForPlan(text, origin = null, extra = null) {
  const today = isoDate();
  if (planReadyDay === today) return true;
  const st = await api("/api/de/ag/enter", {}).catch(() => null);
  if (!st?.plan_wait) { planReadyDay = today; return true; }
  const key = shown, t = thread(key);
  const u = { role: "user", text, transient: true, held: true, ...(origin ? { origin } : {}), ...(extra?.receipts?.length ? { receipts: extra.receipts } : {}) };
  const a = { role: "assistant", parts: [], pending: true, transient: true, waitPlan: true };
  t.entries.push(u, a);
  pinnedEntry = u; scrollOnNextSync = true;
  busyThread = key;
  setBusy(true);
  scheduleFrame();
  const pid = document.documentElement.dataset.profile || "me";
  const proceed = await new Promise((resolve) => {
    let poll = null, timer = null;
    const done = (v) => { document.removeEventListener("server-event", onEv); clearInterval(poll); clearTimeout(timer); planHold = null; resolve(v); };
    // (the plan landed, or its run ended without one: an event that says `planned`; the plan tools' refresh, a submission's
    // claim or a page opened are other de.agentic events, and don't end the wait)
    const onEv = (e) => { const { type, data } = e.detail; if (type === "de.agentic" && data.profile === pid && "planned" in data) done(true); };
    document.addEventListener("server-event", onEv);
    timer = setTimeout(() => done(true), PLAN_WAIT_MAX);
    poll = setInterval(() => api("/api/de/ag/state?peek=1").then((s) => { if (!s.plan_wait) done(true); }, () => done(true)), 5000);
    planHold = { cancel: () => done(false) };
  });
  t.entries = t.entries.filter((e) => e !== u && e !== a);
  if (pinnedEntry === u) pinnedEntry = null;
  setBusy(false);
  renderChat();
  // (Stop, or Tandem left meanwhile, whose message it was: what they wrote is back in the box, sent to no one. The app's
  // own message is dropped as a queued one is: the server tells what it carried with the next message, since_last_time)
  if (!proceed || shown !== key || !isTeacherMode()) {
    const prompt = $("#prompt");
    if (!origin && !prompt.value.trim()) { prompt.value = text; prompt.dispatchEvent(new Event("input")); }
    return false;
  }
  planReadyDay = today;
  return true;
}

/* ================= events from the server ================= */
function lastText(entry) {
  const p = entry.parts[entry.parts.length - 1];
  if (p && p.kind === "text") return p;
  const np = { kind: "text", text: "" };
  entry.parts.push(np);
  return np;
}

let fixTries = 0; // app messages sent this turn asking the assistant to fix a rejected block
let askedIn = null; // the thread of the message in flight, for events from a server that doesn't tag them
let busyThread = null; // Eszett: whose reply is coming (only one runs at a time, maybe not the one on screen)
let lastSaved = 0; // when a reply being streamed was last saved, so a reload keeps most of it
export function onAssistantEvent(type, data) {
  const key = data.thread || askedIn || shown, t = thread(key), here = key === shown;
  const cur = t.current;
  switch (type) {
    case "assistant.user": {
      // (Teacher mode: a report the app sent while the learner reads further up doesn't move the chat)
      const quiet = isAg(key) && here && data.origin && readingBack();
      if (!quiet) scrollOnNextSync = true;
      busyThread = key;
      if (t.entries.length) dirtyEntries.add(t.entries[t.entries.length - 1]); // (its Retry goes)
      t.entries.push({ role: "user", origin: data.origin, text: data.text, context: data.context, gone: data.gone, kind: data.kind, contextBlock: data.contextBlock, roleplay: data.roleplay,
        ...(data.receipts?.length ? { receipts: data.receipts } : {}), ...(data.origin && sentExtra?.text === data.text ? { extra: sentExtra.extra } : {}) });
      if (sentExtra?.text === data.text) sentExtra = null;
      if (here && !quiet) pinnedEntry = t.entries[t.entries.length - 1];
      // (Tandem: live until its done, saved with it, so a reply that ended while the page was away is recovered whole)
      t.current = isAg(key) ? { role: "assistant", parts: [], pending: true, live: true } : { role: "assistant", parts: [], pending: true };
      t.entries.push(t.current);
      setBusy(true);
      break;
    }
    case "assistant.compact_start": // a one-line note in the chat while it summarises
      t.current = { role: "assistant", parts: [], compact: { done: false } };
      t.entries.push(t.current);
      busyThread = key;
      setBusy(true);
      break;
    case "assistant.compacting": // (Claude Code summarising by itself inside a reply: the working line says so)
      if (cur && !cur.compact) { if (data.on) cur.summarising = true; else delete cur.summarising; }
      break;
    case "assistant.compacted":
      if (cur?.compact) cur.compact = { done: true, before: data.before, after: data.after };
      if (cur) delete cur.summarising;
      if (isAg(key)) compactedAg(key, t, cur, data);
      break;
    case "assistant.init":
      t.session = data.session;
      t.epoch = data.epoch ?? null;
      if (data.model) t.model = data.model;
      if (key === shown) paintModelName(); // (with Default picked, the button names the model that answers)
      break;
    case "assistant.text_start":
      if (cur) lastText(cur);
      break;
    case "assistant.text_delta":
      if (cur) {
        cur.pending = false;
        const part = lastText(cur), opens = !part.text.includes("```explainer");
        streamInto(cur, part, data.text);
        if (opens && part.text.includes("```explainer")) persist(key); // a reload mustn't lose the start of a card's block
        else if (Date.now() - lastSaved > 2000) { lastSaved = Date.now(); persist(key); }
      }
      return; // frequent: the reveal loop renders, and nothing is persisted per delta
    case "assistant.tool_start": // (the call is being written: its line shows from now, before its input is there)
      if (cur && data.id && !cur.parts.some((p) => p.kind === "tool" && p.id === data.id)) { cur.pending = false; cur.parts.push({ kind: "tool", id: data.id, name: data.name, input: {}, done: false, writing: true }); }
      break;
    case "assistant.tool": {
      const early = cur?.parts.find((p) => p.kind === "tool" && p.id === data.id);
      if (early) Object.assign(early, { input: data.input, writing: false });
      else if (cur) { cur.pending = false; cur.parts.push({ kind: "tool", id: data.id, name: data.name, input: data.input, done: false }); }
      break;
    }
    case "assistant.tool_result":
      if (cur) {
        const t = cur.parts.find((p) => p.kind === "tool" && p.id === data.id);
        if (t) {
          t.done = true; t.isError = data.isError;
          if (data.text != null) t.text = data.text;
          t.day ??= isoDate(); // (the day its card went into: the pill links there on any later day too)
        }
        cur.pending = true;
      }
      break;
    case "assistant.error":
      (cur || t.entries[t.entries.length - 1] || { parts: [] }).parts?.push({ kind: "error", message: data.message, retry: true });
      break;
    case "assistant.done":
      if (cur) {
        cur.pending = false;
        delete cur.live;
        delete cur.summarising;
        if (cur.resumed) settleResumed(cur, data.text);
        if (data.isError) {
          const t = cur.parts.find((p) => p.kind === "text" && p.text.trim() === (data.message || "").trim());
          if (t) { t.kind = "error"; t.message = t.text; t.retry = true; } else cur.parts.push({ kind: "error", message: data.message, retry: true });
        }
        if (data.stopped && !cur.parts.some((p) => p.kind === "error")) cur.meta = "Stopped";
        cur.parts = cur.parts.filter((p) => p.kind !== "text" || p.text.trim());
        // (Every window hears every thread: only one of this window's learner may write a reply's blocks, which go
        // to this window's profile. Another learner's reply here would land in the wrong folder and memory.)
        const sent = (chat.sentHere || hasPending(key)) && ownThread(key);
        if (sent && !data.stopped && !data.isError) { applyMind(cur, key); applyPlayground(cur, key); strayFence(cur, key); }
        if (!data.isError && ownThread(key)) applyExplainers(cur, key, sent && !data.stopped); // (a finished card is kept even after Stop or a reload)
        if (!data.isError && !data.stopped) applyActions(cur, key, sent);
        if (data.durationMs != null) t.lastTurn = { model: t.model || null, ms: data.durationMs };
        // It stepped out of the character and debriefed (past its length, or asked in other words): the role-play is over.
        if (t.roleplay && !t.roleplay.start && cur.parts.some((p) => p.kind === "text" && DEBRIEF_RX.test(p.text))) {
          t.roleplay = null;
          if (here) renderModeChip();
          toast("Debriefed: the role-play has ended");
        }
      }
      if (cur && chat.sentHere) // the study clock's reading allowance for the reply
        window.dispatchEvent(new CustomEvent("assistant-reply", { detail: { here: true, words: cur.parts.reduce((a, p) => a + (p.kind === "text" ? p.text.split(/\s+/).length : 0), 0) } }));
      clearPending(key);
      chat.sentHere = false;
      t.current = null;
      setBusy(false);
      // (a window that came back while this reply was coming couldn't trim a compaction it missed, nor fill in a lost
      // reply: it does now, before anything else is sent)
      if (isAg(key) && earlier.get(key)?.recheck) setTimeout(() => recheckEarlier(key), 0);
      sendQueued();
      break;
    case "assistant.reset":
      if (here) pinnedEntry = null;
      // (Tandem reset with its memory starts a new plan: this window's next message waits for it again, as the day's first)
      if (isAg(key)) planReadyDay = null;
      clearPending(key); t.lastTurn = null;
      t.entries = [];
      t.session = null;
      t.epoch = null;
      t.current = null;
      t.roleplay = null;
      // (what was still being shown is shown whole: another conversation's reply that has just ended is drawn once more,
      // with the pills that waited for its words)
      for (const th of threads.values()) for (const e of th.entries) for (const p of e.parts || []) if (streaming.has(p)) { revealed.delete(p); dirtyEntries.add(e); }
      streaming.clear();
      // (a reply coming in another conversation isn't over because this one was reset)
      if (!busyThread || busyThread === key) setBusy(false);
      sendQueued();
      // Tandem reset (here or in another window): its earlier messages and what this window knew of its pages go too.
      if (isAg(key)) { earlier.delete(key); if (here) renderEarlier(); }
      if (key === agThread()) forgetTandemWindow();
      pruneMarks(); // (its pills let go: nothing will draw them again)
      if (here) renderModeChip();
      break;
  }
  persist(key);
  if (cur) dirtyEntries.add(cur);
  if (here || type === "assistant.reset") scheduleFrame();
}

/** A reply taken up again after a reload missed what came while the page was away: its last text is the server's, whole. */
function settleResumed(entry, text) {
  delete entry.resumed;
  if (!text) return;
  const last = entry.parts[entry.parts.length - 1];
  if (last?.kind === "text") { streaming.delete(last); revealed.delete(last); last.text = text; }
  else entry.parts.push({ kind: "text", text });
}

/* ================= a reply's blocks for the Playground =================
   A Playground session's teacher ("pg:…") writes ```card blocks: they go onto its canvas (applyCards, below). */
async function applyPlayground(entry, key) {
  if (key.startsWith("pg:")) return applyCards(entry, key);
}

/* Eszett's Playground: the teacher's ```card blocks go onto the session's canvas (language/static/js/playground.js),
   which checks them with the server; a rejected card goes back to the teacher with the reason. */
async function applyCards(entry, key) {
  const text = entry.parts.filter((p) => p.kind === "text").map((p) => p.text).join("\n");
  const pg = await import("/language/js/playground.js");
  const blocks = pg.cardBlocks(text);
  // A ```card block never closed (no ``` on a line of its own after it) would otherwise be lost without a word.
  const unclosed = !blocks.length && /```card[ \t]*\n/.test(text);
  if (!blocks.length && !unclosed) return;
  const res = unclosed ? { errors: ["the ```card block isn't closed: end it with ``` on a line of its own"] }
    : await pg.applyCards(blocks, key).catch((e) => ({ errors: [e.message] }));
  entry.cardPlaced = !!res.summary; // (what the reply's line says, hidePlaygroundBlocks)
  // (The reply already says "Card on your canvas"; a note only when it went to a canvas that isn't on screen.)
  if (res.summary && !location.hash.startsWith(res.href)) entry.parts.push({ kind: "note", text: res.summary, href: res.href, open: true, icon: "spark" });
  const errors = res.errors || [];
  if (errors.length) entry.parts.push({ kind: "error", message: "The canvas didn't take " + (errors.length > 1 ? `${errors.length} cards` : "the card") + ": " + errors.join("; ") });
  if (errors.length && res.fixable !== false && fixTries < 2 && key === shown) {
    fixTries++;
    // Through the queue: a message the canvas queued meanwhile may already be on its way.
    setTimeout(() => tell(`[From the app, not the learner] The canvas rejected ${errors.length > 1 ? "these cards" : "this card"} from your last reply:\n${errors.map((e) => "- " + e).join("\n")}\nSend only the corrected card, with one short line before it.`, key, "app"), 300);
  }
  persist(key);
  dirtyEntries.add(entry);
  scheduleFrame();
}

/* ================= Tandem's tools in the chat =================
   The teacher acts through tools (language/app/tandem_tools.py → POST ag/tool, applied on the server whether or not a
   page is open). Only what the learner can click stays in the chat: every call that makes or opens a card (give_card,
   replace_card, repeat_card, open_card, and open_page, whose page is a card of the day) is a pill that opens that card,
   a page card's with an arrow, under the reply's words once the reply has ended (renderEntry, toolMark). That pill is the card's mark in the conversation for good, after a reload too. Every other
   call (a section marked done, a reminder, a task, the notes, a memory, a look through earlier cards) leaves nothing: while
   it runs, the reply's one working line ("Thinking…") says it in plain words instead ("Saving a note…", "Setting a
   reminder…"), then goes back to thinking, or gives way to the reply; no line of its own, nothing left afterwards, after
   a reload or in Earlier messages either. The teacher's own words say what came of it, and what it changed shows where
   it belongs (the Plan overview, the unit's meters, the rail's ticks, Memories: the server's de.agentic events). A stray
   tagged fence in a Tandem reply (from habit) is hidden, never applied. */
const AG_STRAY_RX = /```(show|card|done|plan|mind|action)[ \t]*\n([\s\S]*?)\n```[ \t]*(?=\n|$)/g;
const AG_STRAY_OPEN_RX = /```(show|card|done|plan|mind|action)[ \t]*\n[\s\S]*$/;
/** Tandem: a reply with such a fence did nothing with it (R18: an exercise is a card, given with a tool). The teacher is
    told once, in the window that sent the message, so it calls the tool now rather than wait for a report that can't
    come; the learner sees the one quiet "Sent back to your teacher" line. */
function strayFence(entry, key) {
  if (!isAg(key) || key !== shown || fixTries >= 2) return;
  const text = entry.parts.filter((p) => p.kind === "text").map((p) => p.text).join("\n");
  const kinds = [...new Set([...text.matchAll(AG_STRAY_RX)].map((m) => m[1]).concat(AG_STRAY_OPEN_RX.exec(text.replace(AG_STRAY_RX, ""))?.[1] || []))];
  if (!kinds.length) return;
  fixTries++;
  const card = kinds.includes("card") ? " The learner has no card from it: give it with give_card now." : " Use your tools for what it meant.";
  // (the chat draws an app's message by its "- " lines, for the learner: only a neutral line is one; the instruction is
  // the teacher's alone)
  const seen = kinds.includes("card") ? "Your teacher is putting that on a card" : "Your teacher is doing that with the app instead";
  setTimeout(() => tell(`[From the app, not the learner] Your last reply had a \`\`\`${kinds.join(" / ```")} block, which does nothing in Tandem: it isn't applied, and the learner doesn't see it.${card} Don't mention it to them. Their chat shows only this line:\n- ${seen}`, key, "app"), 300);
}
// (the calls whose card stays in the chat as a pill, and what each says while it runs: on its placeholder if it writes
  // a card, which takes time (TANDEM_WRITES), else on the reply's working line for the moment an opening takes)
const TANDEM_TOOL = {
  open_page: "Opening a page…", open_card: "Opening a card…", give_card: "Writing your card…", replace_card: "Rewriting your card…",
  repeat_card: "Setting the card again…",
};
const TANDEM_WRITES = new Set(["give_card", "replace_card"]);
// (what the working line says while a call that leaves nothing runs)
const TANDEM_ACTION = {
  mark_done: "Marking the section…", remember: "Saving a memory…", add_reminder: "Setting a reminder…",
  update_reminder: "Changing a reminder…", list_reminders: "Looking at the reminders…", add_task: "Adding a task…",
  update_task: "Updating a task…", list_tasks: "Looking at the tasks…", write_notes: "Saving a note…", search_cards: "Looking through earlier cards…",
  get_card: "Looking at an earlier card…", get_state: "Looking at the plan…", get_unit: "Looking at the unit…",
  look_up: "Looking it up…", get_result: "Looking at the result…", set_current_unit: "Moving the course…",
};
// (the card types as the cards name themselves: language/static/js/cards/index.js TYPES)
const CARD_KIND = { reading: "Reading", headings: "Headings", ads: "Ads and situations", opinions: "Who thinks what", gap_text: "Gap text",
  listening: "Listening", dictation: "Dictation", ear: "Ear training", picture: "Describe the picture", roleplay: "Role-play",
  dialogue: "Guided dialogue", presentation: "Short talk", question_cards: "Question cards", shadowing: "Shadowing", email: "Email",
  form: "Form", forum: "Forum post", essay: "Essay", picture_story: "Picture story", register: "Formal or informal",
  translation: "Translate into German", exercises: "Exercises", lesson: "Mini lesson", words: "Words from this session" };
const tandemTool = (name) => (String(name || "").startsWith("mcp__tandem__") ? name.slice(13) : null);
/** Whether a tool call stays in the chat: a card it made or opened, to open. */
const leavesMark = (part) => part.kind === "tool" && !!TANDEM_TOOL[tandemTool(part.name)] && !!part.done && !part.isError;
/** Whether a call's card is a page of the course (open_page's, or a page card opened or set again): its pill's arrow. */
const pageResult = (tool, part) => tool === "open_page" || / (?:opened|brought forward) beside the chat\b/.test(String(part.text || ""));
/** Where a tool's pill leads: the card its result names ("Card 3 (ag-YYYYMMDD#3) …", the teacher's or a page card),
    else, for a result from before page cards, the page it opened or the card its call named. */
function toolHref(tool, part) {
  const named = /^Card (\d+) \(ag-(\d{4})(\d{2})(\d{2})#\d+\)/.exec(part.text || "");
  if (named) return `#/de/tandem/cards/${named[2]}-${named[3]}-${named[4]}/${named[1]}`;
  if (tool === "open_page") {
    // (as the server read it, page_label: "/de/review" and "de/review" are the app's routes, never a server path)
    let h = String(part.input?.href || "").trim();
    if (/^\/?de(\/.*)?$/.test(h)) h = "#" + (h.startsWith("/") ? "" : "/") + h;
    return h.startsWith("#/de") ? h : null;
  }
  const m = /^(ag-(\d{4})(\d{2})(\d{2}))#(\d+)$/.exec(String(part.input?.ref || ""));
  if (tool === "open_card" && m) return `#/de/tandem/cards/${m[2]}-${m[3]}-${m[4]}/${m[5]}`;
  if (!/^(give|replace|repeat)_card$/.test(tool)) return null;
  // (a result from before it named its card's container falls back to the day it came, then today)
  const n = /^Card (\d+) /.exec(part.text || "");
  return n ? `#/de/tandem/cards/${part.day || isoDate()}/${n[1]}` : null;
}
/** The card a call placed or opened, as its pill names it: {n, title, type, level}. Its number and title are the result's
    ("Card 2 (ag-…#2) on the canvas: …", "Card 2 (ag-…#2) back on stage, from 5 Dec: …"; "Opened card 2 of 5 Dec: …" in an older log); its kind and level the call's own card, or, for one
    set again or opened (whose call names only its ref), looked up once (lookUpCard). */
function cardOf(part) {
  const c = part.input?.card || {}, seen = part.card || {}, text = String(part.text || "");
  const m = /^Card (\d+)(?: \(ag-\d{8}#\d+\))? [^:]*: (.*)$/.exec(text) || /^Opened card (\d+) of [^:]*: (.*)$/.exec(text);
  const title = c.title || seen.title || (m ? bareTitle(m[2]) : "");
  return { n: m ? +m[1] : null, title, type: c.type || seen.type || "", level: c.level || seen.level || "" };
}
/** A title as a tool's result ends it, without what the result adds after it (agentic.py _placed: its photo being
    found, a card set aside, no window open; a view that isn't a card). */
// (the card's name alone: what the result adds for the teacher is left out, agentic.py _unseen, _set_aside, _first_handin)
// (a note clipped in an older log, its bracket never closed, goes too)
const bareTitle = (t) => String(t || "").replace(/ \(no window of the app is open right now.*$/, "").replace(/\. Set aside: .*$/, "")
  .replace(/\. They haven't (?:submitted anything|handed anything in) yet: .*$/, "")
  .replace(/ \(its photo is being found\)$/, "").replace(/ \(a view beside the chat, not a card of the day\)$/, "");
/** What a pill says and is named: "Der neue Nachbar · Essay · A2", "Open card 1: Der neue Nachbar"; a page card's
    "Hallo! · Words", "Open card 3: Hallo! · Words". */
function pillLabel(tool, part) {
  if (pageResult(tool, part)) {
    const c = cardOf(part), page = (c.n ? c.title : bareTitle(String(part.text || "").replace(/^Opened: /, ""))) || "the page";
    return { text: page, name: `Open ${c.n ? `card ${c.n}: ` : ""}${page}` };
  }
  const c = cardOf(part), kind = CARD_KIND[c.type] || "";
  const title = c.title && c.title !== c.type ? c.title : ""; // (a card without a title is named by its type, on the server too)
  return { text: [title, kind, c.level].filter(Boolean).join(" · ") || "Your card",
    name: `Open ${c.n ? `card ${c.n}` : "the card"}: ${title || kind || "your card"}` };
}
const looked = new Set(); // tool-call ids whose card was looked up (once a window)
function lookUpCard(part, entry, href) {
  const m = /\/cards\/(\d{4})-(\d{2})-(\d{2})\/(\d+)$/.exec(href || "");
  if (!m || !part.id || looked.has(part.id) || !ownThread(shown)) return;
  looked.add(part.id);
  api(`/api/de/pg/session/ag-${m[1]}${m[2]}${m[3]}`).then((s) => {
    const spec = (s.cards || []).find((c) => c.n === +m[4])?.spec;
    if (!spec) return;
    part.card = { title: spec.title || "", type: spec.type || "", level: spec.level || "" };
    if (entry.earlier) { // (a reply of Earlier messages: its pill's words, now with the card's kind and level)
      const mk = marks.get(part.id), label = pillLabel(tandemTool(part.name), part);
      if (mk) { setText(mk, label.text); mk.el.setAttribute("aria-label", label.name); }
      return;
    }
    saveEntry(entry);
  }, () => {});
}

/* ---------- what stands for a call in the chat: a placeholder, then a pill ----------
   Only a card being written takes time (give_card, replace_card: the teacher writes the whole card), so only it has a
   placeholder: one line under the reply's words so far, three dots turning in a triangle, each with a fading trail, a
   light circling its hairline, its words "Writing your card…" then the card's title. When the card is there (or was
   refused) the placeholder is taken away at once: nothing settles, fades or closes up. A card or page opened, or a card
   set again, is there at once and has no placeholder: the working line says it for the moment it takes.
   The pill, the link to the card, comes with the end of the reply, under its words: one quiet dot (a page's arrow), its
   hairline, the card's name. It is drawn still, in a reply that ended and in Earlier messages alike.
   One element per tool call (by its id), kept while the reply is drawn again and again: renderEntry puts the same
   element back each time, so the placeholder doesn't restart or jump. What moves in it is drawn by one
   requestAnimationFrame loop from the clock (markFrame), not by CSS animations, which a browser restarts when their
   element is taken out and put back; the loop runs only while a card is being written. Reduced motion: still dots. */
const marks = new Map(); // tool-call id -> {key, el, phase: writing (the placeholder) | settled (the pill), …}
const moving = new Set();
let markRaf = 0;
const PILL = { easeIn: 1400, comet: 3200, trail: 10, comets: 10 };
const SVG_NS = "http://www.w3.org/2000/svg";
const TAU = Math.PI * 2;
const stillMotion = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const smoother = (x) => { x = Math.min(1, Math.max(0, x)); return x * x * x * (x * (x * 6 - 15) + 10); };
const frac = (x) => x - Math.floor(x);
function svgEl(tag, attrs) {
  const e = document.createElementNS(SVG_NS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  return e;
}
function move(m) {
  moving.add(m);
  if (!markRaf) markRaf = requestAnimationFrame(markFrame);
}
function markFrame(now) {
  markRaf = 0;
  for (const m of moving) if (!stepPill(m, now)) moving.delete(m);
  if (moving.size) markRaf = requestAnimationFrame(markFrame);
}
/** The pill, and the placeholder before it: an <a> (a link once there's something to open) over its hairline, the edge
    of an SVG that also carries the light while a card is written; then the dots, or a page's arrow; then its words. */
function makePill(key, icon = null) {
  const el = document.createElement("a");
  el.className = "tm-pill";
  const ring = svgEl("svg", { class: "tm-pill-ring", "aria-hidden": "true", focusable: "false" });
  ring.append(svgEl("rect", { class: "tm-pill-edge", x: 0, y: 0, width: "100%", height: "100%", rx: 10, pathLength: 100 }));
  el.append(ring);
  let fig = null;
  if (icon) el.insertAdjacentHTML("beforeend", `<span class="tm-pill-icon">${icon}</span>`);
  else {
    fig = svgEl("svg", { class: "tm-pill-fig", viewBox: "-13 -8 26 16", width: 26, height: 16, "aria-hidden": "true", focusable: "false" });
    fig.append(svgEl("circle", { cx: 0, cy: 0, r: 2.1 }));
    el.append(fig);
  }
  const text = document.createElement("span");
  text.className = "tm-pill-text";
  el.append(text);
  return { key, el, phase: "settled", ring, fig, text };
}
function setText(p, text) {
  if (p.text.textContent !== text) p.text.textContent = text;
}
function startWriting(p) {
  p.phase = "writing";
  p.t0 = performance.now();
  p.frame = 0;
  p.hist = [[], [], []];
  p.el.classList.add("writing");
  p.el.setAttribute("role", "status");
  const still = stillMotion();
  p.fig.replaceChildren();
  if (!still) {
    // (each body's trail: the 10 places it was, every second frame; drawn under the heads)
    const trails = svgEl("g", {});
    p.trails = [0, 1, 2].map(() => Array.from({ length: PILL.trail }, (_, k) => {
      const c = svgEl("circle", { r: (1.25 * 0.86 ** k).toFixed(3), opacity: 0 });
      trails.append(c);
      return c;
    }));
    p.fig.append(trails);
    // The light: ten short dashes on the hairline's path, each a little behind the one before and fainter.
    p.comet = svgEl("g", { class: "tm-pill-comet" });
    p.comets = Array.from({ length: PILL.comets }, (_, i) => {
      const r = svgEl("rect", { x: 0, y: 0, width: "100%", height: "100%", rx: 10, pathLength: 100, "stroke-dasharray": "3.2 96.8", opacity: (0.7 ** i).toFixed(4) });
      p.comet.append(r);
      return r;
    });
    p.ring.append(p.comet);
  }
  // (still: the three dots where they start, at their full size)
  p.heads = [0, 1, 2].map((i) => {
    const ph = (i * TAU) / 3;
    const c = svgEl("circle", { cx: (9.5 * 0.72 * Math.cos(ph)).toFixed(2), cy: (6 * 0.72 * Math.sin(ph)).toFixed(2), r: 1.6 });
    p.fig.append(c);
    return c;
  });
  if (!still) { drawPill(p, p.t0); move(p); }
}
/** One frame of a placeholder; false once it rests. */
function stepPill(p, now) {
  if (!p.el.isConnected) {
    // (off screen a while, its conversation left: it rests, and goes on from the clock once it's drawn again, toolMark)
    p.away ??= now;
    if (now - p.away > 1000) { p.away = null; p.hist = [[], [], []]; return false; }
  } else p.away = null;
  drawPill(p, now);
  return true;
}
function drawPill(p, now) {
  const T = Math.max(0, now - p.t0);
  const amp = smoother(T / PILL.easeIn); // (how far the dots are from the middle: easing in at the start)
  const r = 0.72 + 0.24 * Math.sin(T * 0.0013), at = [];
  for (let i = 0; i < 3; i++) {
    const ph = T * 0.0015 + (i * TAU) / 3;
    at.push([9.5 * r * Math.cos(ph) * amp, 6 * r * Math.sin(ph) * amp]);
  }
  if (++p.frame % 2 === 0) p.hist.forEach((h, i) => { h.unshift(at[i]); if (h.length > PILL.trail) h.length = PILL.trail; });
  if (!p.el.isConnected) return; // (not on screen: its time goes on, and it's drawn as it is now once it's back)
  p.heads.forEach((c, i) => { c.setAttribute("cx", at[i][0].toFixed(2)); c.setAttribute("cy", at[i][1].toFixed(2)); });
  p.trails?.forEach((row, i) => row.forEach((c, j) => {
    const was = p.hist[i][j];
    if (!was) return;
    c.setAttribute("cx", was[0].toFixed(2));
    c.setAttribute("cy", was[1].toFixed(2));
    c.setAttribute("opacity", (0.5 * 0.74 ** j * amp).toFixed(3));
  }));
  p.comets?.forEach((c, i) => c.setAttribute("stroke-dashoffset", (-frac((T - i * 75) / PILL.comet) * 100).toFixed(2)));
}
function linkPill(p, href, name) {
  p.el.setAttribute("href", href);
  p.el.setAttribute("aria-label", name);
}
/** Marks whose call is no longer in any conversation this window holds (one reset, or trimmed after a compaction) let
    go of their elements; those still in one stay, to be put back when it's drawn again. */
function pruneMarks() {
  if (!marks.size && !looked.size) return;
  const held = new Set();
  for (const t of threads.values()) for (const e of t.entries) for (const p of e.parts || []) if (p.kind === "tool") held.add(p.id || p);
  // (and those of Earlier messages on show: the log's replies, drawn with their pills)
  for (const e of earlier.values()) for (const t of e.turns) for (const p of e.drawn?.get(t.n)?.parts || []) if (p.kind === "tool") held.add(p.id);
  for (const [key, m] of marks) if (!held.has(key)) { m.el.remove(); moving.delete(m); marks.delete(key); }
  for (const id of looked) if (!held.has(id)) looked.delete(id);
}
/** What a Tandem tool call shows in its reply, drawn or drawn again (live: the reply is still coming; coming: or its
    words are still being shown): the placeholder of a card being written, the pill of a card made or opened once the
    reply has ended, or nothing. The same element
    each time it is drawn again, by the call's id (the placeholder's while the card is written, then the pill's). */
function toolMark(part, entry, live, coming = live) {
  const tool = tandemTool(part.name), key = part.id || part;
  let m = marks.get(key);
  const drop = () => { if (m) { m.el.remove(); moving.delete(m); marks.delete(key); m = null; } };
  const href = leavesMark(part) ? toolHref(tool, part) : null;
  if (href) {
    if (m?.phase === "writing") drop(); // (written: its placeholder goes at once)
    if (coming) return null; // (its pill comes with the end of the reply, under its words)
    const page = pageResult(tool, part);
    if (!m || (page && !m.icon)) { // (or one that turned out a page's)
      drop();
      m = makePill(key, page ? ICONS.arrowRight : null);
      m.icon = page;
      marks.set(key, m);
    }
    const { text, name } = pillLabel(tool, part);
    setText(m, text);
    linkPill(m, href, name);
    if (!page && !cardOf(part).type) lookUpCard(part, entry, href);
    return m.el;
  }
  if (!part.done && live && TANDEM_WRITES.has(tool)) { // (the card being written: its placeholder, until its result comes)
    if (m?.phase !== "writing") {
      drop();
      m = makePill(key);
      marks.set(key, m);
      startWriting(m);
    } else if (!moving.has(m) && !stillMotion()) move(m); // (back on screen after resting)
    setText(m, TANDEM_TOOL[tool]); // (the card's title comes with its input, a moment before its result: not worth a change of words)
    return m.el;
  }
  // (opening, which takes no time; or done with nothing to click, refused, never heard back: nothing stands for it)
  drop();
  return null;
}

/* ================= Teacher mode's reports in the chat =================
   "[App] …" messages (Teacher mode's reports, the kickoff, a card done on the teacher's canvas) are one quiet event
   line, which opens to the whole text. */
const openEvents = new WeakSet();
function eventSummary(text) {
  const lines = String(text || "").replace(/^\[(?:App|Playground)\]\s*/, "").split("\n").map((l) => l.trim()).filter(Boolean);
  let first = lines[0] || "";
  if (/^The learner finished:?$/.test(first)) {
    const items = [];
    for (const l of lines.slice(1)) { if (!l.startsWith("- ")) break; items.push(l.slice(2)); }
    first = items.length ? `Finished ${items[0].replace(/^([^:]+): /, (_, w) => w.toLowerCase() + " ")}${items.length > 1 ? ` and ${items.length - 1} more` : ""}` : "Finished some work";
  } else if (/opened (?:Teacher mode|Tandem) for the first time/i.test(first)) first = "You started Tandem";
  else first = first.replace(/^The learner left /, "You left ").replace(/^The learner chose /, "You chose ").replace(/\.$/, "");
  return first.length > 160 ? first.slice(0, 159) + "…" : first;
}
function appEvent(entry) {
  const div = document.createElement("div");
  const open = openEvents.has(entry), text = String(entry.text || "");
  div.className = "msg app-note app-event" + (open ? " open" : "");
  const ic = /without finishing/.test(text) ? "arrowLeft" : /finished|done\./i.test(text) ? "check" : "arrowRight";
  div.innerHTML = `<button class="app-event-line" type="button" aria-expanded="${open}" title="${open ? "Hide" : "Show"} what the app told your teacher"><span class="ic">${ICONS[ic]}</span><span>${esc(eventSummary(text))}</span><span class="ic chev">${ICONS.chevron}</span></button>
    ${open ? `<div class="app-event-full">${esc(text.replace(/^\[(?:App|Playground)\]\s*/, ""))}</div>` : ""}`;
  div.querySelector("button").onclick = () => {
    if (openEvents.has(entry)) openEvents.delete(entry); else openEvents.add(entry);
    const fresh = appEvent(entry);
    div.replaceWith(fresh);
    if (entryEls.get(entry) === div) entryEls.set(entry, fresh);
    fresh.querySelector("button").focus(); // (the toggle was replaced: focus stays on it, not on the page)
  };
  return div;
}

/* ================= Tandem: what the learner submitted =================
   A report of something the learner submitted (their Submit, ag/report's submissions, a card from the canvas, Do it
   again) belongs to their side of the chat: one receipt per thing submitted, right-aligned on the user bubble's
   surface, stacked in one group when
   several came together. Its first line says what it was in the learner's words, the second how it went (a score
   badge, a short result, the time they were at it). It opens what it was (a card on its own day). "Details" shows
   exactly what the teacher was told. The receipts come with the turn (data, not parsed text): the server keeps them in
   its log, so a reload and Earlier messages draw them the same. */
const openReceipts = new WeakSet();
const fmtSecs = (s) => (s >= 3600 ? `${Math.floor(s / 3600)} h ${Math.round((s % 3600) / 60)} min` : s >= 60 ? `${Math.round(s / 60)} min` : "under a minute");
function receiptHtml(r) {
  // (again and ready: an older log's, when Do it again sent a message and a section crossing its bar was a signal)
  const again = r.kind === "again", ready = r.kind === "ready";
  const pc = typeof r.score === "number" ? Math.round(r.score * 100) : null;
  const time = r.secs >= 1 ? fmtSecs(r.secs) : "";
  // (a section card's title names its section already, "Hallo! · Grammar": its kind isn't said a second time)
  const kindSaid = !!r.what && String(r.title || "").split(" · ").includes(r.what);
  const head = again ? `Doing again: ${r.title}` : ready ? `${r.title} · ${r.what} is ready`
    : [r.title, kindSaid ? "" : r.what].filter((x, i, a) => x && a.indexOf(x) === i).join(" · ");
  const bits = [r.result, time].filter(Boolean);
  // (its accessible name, one sentence: "Submitted Die neue Nachbarin (guided dialogue): 40%, 2 of 5 turns, 2 right, 6 min. Opens it.")
  const low = (s) => s.charAt(0).toLowerCase() + s.slice(1);
  const what = r.what && r.what !== r.title && !kindSaid ? ` (${low(r.what)})` : "";
  const how = [pc != null ? `${pc}%` : "", ...bits].filter(Boolean).join(", ").replace(/ · /g, ", ");
  const opens = r.href ? (again ? " Opens the new card." : " Opens it.") : "";
  const said = again ? `Doing again: ${r.title}${what}.${opens}` : ready ? `${r.title}, ${low(r.what || "")} is ready${how ? `: ${how}` : ""}.${opens}`
    : `Submitted ${r.title || r.what}${what}${how ? `: ${how}` : ""}.${opens}`;
  // (a link names itself by its label; one without an address is a labelled group, as a plain span's label isn't read)
  const tag = r.href ? "a" : "span";
  return `<${tag} class="receipt${again ? " again" : ""}"${r.href ? ` href="${esc(r.href)}"` : ` role="group"`} aria-label="${esc(said)}">
    <span class="rc-mark" aria-hidden="true">${again ? ICONS.restart : ICONS.check}</span>
    <span class="rc-text" aria-hidden="true"><span class="rc-head">${esc(head)}</span>
      ${pc != null || bits.length || (again && r.what) ? `<span class="rc-result">${pc != null ? `<span class="rc-score">${pc}%</span>` : ""}${again ? esc(r.what || "") : bits.map((b) => `<span>${esc(b)}</span>`).join(`<span class="rc-dot">·</span>`)}</span>` : ""}</span></${tag}>`;
}
function receiptsEntry(entry) {
  const div = document.createElement("div");
  const open = openReceipts.has(entry);
  div.className = "msg user receipts" + (open ? " open" : "");
  const full = esc(String(entry.text || "").replace(/^\[(?:App|Playground)\]\s*/, ""));
  div.innerHTML = `<div class="rc-group">${entry.receipts.map(receiptHtml).join("")}</div>
    <button class="rc-details" type="button" aria-expanded="${open}">Details<span class="ic">${ICONS.chevron}</span></button>
    ${open ? `<div class="rc-full">${full}</div>` : ""}`;
  div.querySelector(".rc-details").onclick = () => {
    if (openReceipts.has(entry)) openReceipts.delete(entry); else openReceipts.add(entry);
    const fresh = receiptsEntry(entry);
    div.replaceWith(fresh);
    if (entryEls.get(entry) === div) entryEls.set(entry, fresh);
    fresh.querySelector(".rc-details").focus(); // (the toggle was drawn again: the focus stays on it)
  };
  return div;
}

/* ================= Teacher mode's earlier messages =================
   The browser keeps the endless thread's latest AG_KEEP entries; the rest are in the server's log (agentic/chat.jsonl),
   loaded on demand above them ("Earlier messages"), plain: no context notes, blocks hidden. */
const earlier = new Map(); // thread -> {total, before (the log's n the shown ones start at), turns, more, busy}
const earlierOf = (key) => { if (!earlier.has(key)) earlier.set(key, { total: null, before: null, turns: [], more: false, busy: false }); return earlier.get(key); };
/** The thread's own entries that are turns of the log (a reply, a message): not a compaction or an error kept here. */
const localTurns = (t) => t.entries.filter((e) => !e.transient && (e.role === "user" || (!e.compact && e.parts?.some((p) => p.kind === "text")))).length;
async function checkEarlier(key) {
  const e = earlierOf(key);
  if (e.total != null) return renderEarlier();
  let head;
  try { head = await api("/api/de/ag/chat?limit=1"); e.total = head.total; } catch { return; }
  // The server has no conversation at all (Tandem was reset, or its data moved away) while this window still shows
  // one: it starts afresh here too. (Not while a first message is on its way: that one isn't logged yet.)
  const t = thread(key);
  if (e.total === 0 && t.entries.length && !chat.busy && !t.entries.some((x) => x.pending || x.held || x.transient)) {
    Object.assign(t, { entries: [], session: null, epoch: null, lastTurn: null, current: null });
    persist(key);
    pruneMarks();
    if (key === shown) renderChat();
    return;
  }
  // (while a reply is coming neither can be done: done again when it ends, recheckEarlier)
  e.recheck = !missedCompaction(key, t, head) || !(await recoverReplies(key));
  e.more = e.more || e.total > localTurns(thread(key));
  if (key === shown) renderEarlier();
}
/** checkEarlier's work that waited for the reply coming as the window loaded (assistant.done). */
async function recheckEarlier(key) {
  const e = earlierOf(key);
  if (!e.recheck || chat.busy) return;
  e.recheck = false;
  let head;
  try { head = await api("/api/de/ag/chat?limit=1"); e.total = head.total; } catch { e.recheck = true; return; }
  e.recheck = !missedCompaction(key, thread(key), head) || !(await recoverReplies(key));
  e.more = e.more || e.total > localTurns(thread(key));
  if (key === shown) renderEarlier();
}
/** A compaction this window wasn't there to hear (it was closed, or reloading, as it happened): what it saved from before
    it leaves the chat as it would have (compactedAg), and the chat starts at the "Conversation compacted" line. The log
    says where (chat_page's start, and start_users, the messages from there on); this window's messages are matched to
    the log's by counting them back from the end, as loadEarlier does. */
function missedCompaction(key, t, head) {
  if (!head?.start) return true;
  if (chat.busy || t.entries.some((x) => x.pending || x.held)) return false; // (not now: when the reply ends)
  const users = t.entries.map((x, i) => [x, i]).filter(([x]) => x.role === "user" && !x.transient);
  const extra = users.length - (head.start_users || 0);
  if (extra <= 0) return true;
  const cut = extra < users.length ? users[extra][1] : t.entries.length;
  const gone = t.entries.slice(0, cut);
  t.entries = [{ role: "assistant", parts: [], compact: { done: true } }, ...t.entries.slice(cut)];
  if (gone.includes(pinnedEntry)) pinnedEntry = null;
  const e = earlierOf(key);
  Object.assign(e, { more: true, before: null, turns: [], gen: (e.gen || 0) + 1 });
  pruneMarks();
  persist(key);
  if (key === shown) renderChat();
  return true;
}
/** Replies this page lost (the tab was closed or reloaded while they came, and they ended meanwhile: "Interrupted" here)
    went on on the server: each one's whole text is the log's turn after the message it answered, with the pills of the
    cards it made or opened in their places (the log keeps them, earlierParts), whether or not this page saw them come.
    Its other calls leave nothing, as always. */
async function recoverReplies(key) {
  const t = thread(key);
  const lost = t.entries.map((e, i) => [e, i]).filter(([e]) => e.role === "assistant" && e.meta === "Interrupted" && !e.compact);
  if (!lost.length) return true;
  if (chat.busy) return false; // (not now: when the reply ends)
  const page = await api("/api/de/ag/chat?limit=80").catch(() => null);
  if (!page) return true;
  for (const [entry, i] of lost) {
    // Its message is found by place, not by text (a later "ja" would be another's): the k-th message from the end here
    // is the k-th from the end in the log, as every message shown went through the log first.
    const asked = t.entries[i - 1];
    if (asked?.role !== "user" || asked.transient) continue;
    const k = t.entries.slice(i - 1).filter((e) => e.role === "user" && !e.transient).length;
    let j = page.turns.length - 1;
    for (let seen = 0; j >= 0; j--) if (page.turns[j].role === "user" && ++seen === k) break;
    const reply = page.turns[j + 1];
    if (j < 0 || page.turns[j].text !== asked.text || reply?.role !== "assistant") continue;
    // (the pills it already had here keep their elements: matched in order, by the tool)
    entry.parts = earlierParts(reply, `rec:${reply.n}`, entry.parts.filter((p) => p.kind === "tool" && leavesMark(p)));
    delete entry.meta;
    dirtyEntries.add(entry);
  }
  pruneMarks(); // (the lines of calls that never heard back went)
  persist(key);
  scheduleFrame();
  return true;
}
/** Tandem's conversation was compacted (Claude Code does it by itself when it gets long; the teacher goes on from its
    summary): what came before leaves this window's chat, which now starts at the "Conversation compacted" line, with
    Earlier messages above it loading those turns again from the server's log. The learner's place stays: at the end if
    they were there; else what they were reading stays where it is on screen, as far as what's left allows. (The Tutor
    keeps its history: only Tandem's chat is endless.) */
function compactedAg(key, t, cur, data) {
  let mark = cur?.compact ? cur : null;
  if (!mark) {
    // (by itself, as a message went in: the line goes before that message, which the teacher read after the summary)
    mark = { role: "assistant", parts: [], compact: { done: true, before: data.before, after: data.after } };
    const i = cur ? t.entries.indexOf(cur) : -1;
    t.entries.splice(i < 0 ? t.entries.length : t.entries[i - 1]?.role === "user" ? i - 1 : i, 0, mark);
  }
  const cut = t.entries.indexOf(mark), gone = t.entries.slice(0, cut);
  const here = key === shown, box = $("#chat");
  // (what stays in view: the first entry kept that's on screen, held at the same height while what's above it goes)
  const anchor = here ? t.entries.slice(cut).map((x) => entryEls.get(x)).find((n) => n?.parentNode === box) : null;
  const atEnd = here && !readingBack(), y = anchor?.getBoundingClientRect().top;
  t.entries = t.entries.slice(cut);
  if (gone.includes(pinnedEntry)) pinnedEntry = null;
  // Earlier messages starts again from the line: which turns this window has is found again (loadEarlier counts its
  // messages back in the log), and nothing loaded before is kept, so none comes twice and none is skipped.
  const e = earlierOf(key);
  e.more = e.more || e.turns.length > 0 || gone.some((x) => !x.transient && (x.role === "user" || x.parts?.some((p) => p.kind === "text")));
  Object.assign(e, { before: null, turns: [], gen: (e.gen || 0) + 1 });
  pruneMarks(); // (the pills of the replies that left: Earlier messages draws them again from the log, earlierParts)
  if (!here) return;
  renderEarlier();
  syncChat();
  if (anchor?.isConnected) box.scrollTop += anchor.getBoundingClientRect().top - y;
  if (atEnd && readingBack()) box.scrollTop = box.scrollHeight - ($("#chat-spacer")?.offsetHeight || 0) - box.clientHeight;
}
async function loadEarlier(key) {
  const e = earlierOf(key);
  if (e.busy) return;
  e.busy = true;
  renderEarlier();
  // (a compaction while this loads starts Earlier messages again from its line, compactedAg: what this was loading for
  // the entries it trimmed would be put in the wrong place, so it's left)
  const gen = e.gen;
  try {
    let before = e.before;
    if (before == null) {
      // Where this browser's entries start in the log: at its U-th message from the end (every message the browser
      // shows went through the server's log first; one held for the day's plan hasn't yet).
      const U = thread(key).entries.filter((x) => x.role === "user" && !x.transient).length;
      let from = null, seen = 0, at = null;
      for (;;) {
        const page = await api(`/api/de/ag/chat?limit=200${from != null ? `&before=${from}` : ""}`);
        if (!U) { at = page.total; break; }
        for (let i = page.turns.length - 1; i >= 0 && at == null; i--) if (page.turns[i].role === "user" && ++seen === U) at = page.turns[i].n;
        if (at != null || !page.more || !page.turns.length) break;
        from = page.turns[0].n;
      }
      before = at ?? 0;
    }
    if (before > 0) {
      const page = await api(`/api/de/ag/chat?before=${before}&limit=50`);
      if (e.gen === gen) Object.assign(e, { turns: [...page.turns, ...e.turns], before: page.turns[0]?.n ?? 0, more: page.more });
    } else if (e.gen === gen) Object.assign(e, { before, more: false });
  } catch (err) { toast(err.message); }
  e.busy = false;
  if (key !== shown) return;
  // (what's added goes above what is on screen: the reading place stays where it was)
  const box = $("#chat"), h = box.scrollHeight;
  renderEarlier();
  box.scrollTop += box.scrollHeight - h;
}
/** A reply from the server's log as the chat draws it: its words, and in their places a settled pill for each card it
    made or opened (agentic.py chat_page's parts, from the log's marker lines: R25, R26 "permanent in the chat"). Pills
    this window already has (had: its tool parts, in order) keep their ids, so their elements stay. */
function earlierParts(t, idBase, had = []) {
  if (!Array.isArray(t.parts)) return t.text ? [{ kind: "text", text: t.text }] : [];
  const left = [...had];
  return t.parts.map((p, i) => {
    if (p.kind !== "tool") return { kind: "text", text: String(p.text || "") };
    const name = "mcp__tandem__" + p.name, mine = left.findIndex((x) => x.name === name);
    const was = mine >= 0 ? left.splice(mine, 1)[0] : null;
    return { ...(was || {}), kind: "tool", id: was?.id || `${idBase}:${i}`, name, text: String(p.text || ""), done: true, isError: false,
      day: was?.day || (t.ts ? isoDate(new Date(t.ts * 1000)) : undefined) };
  }).filter((p) => p.kind === "tool" || p.text.trim());
}
function renderEarlier() {
  let box = $("#chat-earlier");
  if (!box) {
    box = document.createElement("div");
    box.id = "chat-earlier";
    $("#chat-empty").after(box);
  }
  const had = box.contains(document.activeElement); // (the button had focus: it's drawn again, and keeps it)
  box.replaceChildren();
  if (!isAg(shown)) return;
  const e = earlierOf(shown);
  if (e.more || e.busy) {
    const b = document.createElement("button");
    b.className = "btn small ghost earlier-btn";
    // (aria-disabled, not disabled, while it loads: a disabled button can't keep focus; loadEarlier ignores the click)
    if (e.busy) b.setAttribute("aria-disabled", "true");
    b.innerHTML = `${ICONS.up}<span>${e.busy ? "Loading…" : "Earlier messages"}</span>`;
    b.onclick = () => loadEarlier(shown);
    box.append(b);
  }
  for (const t of e.turns) {
    // (a reply that only used tools that leave nothing: nothing to show here, as in the live chat)
    if (t.role !== "user" && !t.text && !t.parts?.some((p) => p.kind === "tool")) continue;
    const entry = t.role === "user" ? { role: "user", origin: t.origin, text: t.text, earlier: true, ...(t.receipts?.length ? { receipts: t.receipts } : {}) }
      : (e.drawn ||= new Map()).get(t.n) || { role: "assistant", parts: earlierParts(t, `earlier:${t.n}`), earlier: true };
    if (t.role !== "user") e.drawn.set(t.n, entry); // (the same parts each time: its pills keep their elements)
    box.append(renderEntry(entry));
  }
  $("#chat-empty").style.display = chat.entries.length || e.turns.length ? "none" : "";
  if (had) {
    // (no button once all is loaded: focus goes to what was loaded, where the button was)
    const b = box.querySelector(".earlier-btn");
    if (!b) box.tabIndex = -1;
    (b || box).focus({ preventScroll: true });
  }
}

/* ================= what the learner mind should remember =================
   Eszett's tutor and Playground teacher note memories in ```mind blocks (language/app/mind.py MIND_BLOCKS). Each
   is applied when the reply ends (mind/note, or action/remember for what the learner asked to keep), and a quiet line
   under the reply says so, with an Undo. An invalid block goes back to the assistant, like a rejected card. */
let mindHead = null; // {mind_rev, exam}: what <app-context> carries about the learner mind (mind_rev: index.md's signature)
let mindRev = null; // the store's rev last seen: a de.mind event with another one rereads the head
const MIND_RX = /```mind[ \t]*\n([\s\S]*?)\n```[ \t]*(?=\n|$)/g;
const MIND_TYPES = ["gap", "strength", "works", "doesnt", "preference", "goal", "error"];
const MIND_NOT_LEARNT = ["life", "interest"]; // personal facts aren't remembered: such a block is just dropped
/** Whether a thread is this window's learner's: their tutor ("de" for the original profile, "de:<id>"), one of their
    Playground teachers ("pg:<id>:<session>"), or their Teacher mode ("ag:<id>"). */
const ownThread = (key) => {
  const root = document.documentElement.dataset, me = root.profile || "me";
  return key === (root.profileOriginal ? "de" : "de:" + me) || String(key).startsWith(`pg:${me}:`) || key === `ag:${me}`;
};
let headSeq = 0; // the latest head asked for: an older answer that arrives after it doesn't overwrite it

async function loadMindHead() {
  const seq = ++headSeq;
  const h = await api("/api/de/mind/head").catch(() => null);
  if (seq !== headSeq) return;
  mindRev = h?.rev ?? null;
  // The index's signature, not the store's rev: that changes with nearly every graded answer, and the tutor rereads
  // index.md each time mind_rev changes.
  mindHead = h && !h.error ? { mind_rev: h.index_rev, ...(h.exam ? { exam: h.exam } : {}) } : null;
}
document.addEventListener("server-event", (e) => {
  const { type, data } = e.detail;
  if (type === "de.mind" && data.profile === (document.documentElement.dataset.profile || "me") && data.rev !== mindRev) loadMindHead();
  if (type === "de.pg" && data.state === "failed") cardFailed(data);
});
/** Tandem: a picture card of the teacher's never showed (no photo fitted it, playground.py): its pill, which would open
    a card that isn't there, goes as a refused card's does. */
function cardFailed(data) {
  const m = /^ag-(\d{4})(\d{2})(\d{2})$/.exec(String(data.session || ""));
  if (!m || data.profile !== (document.documentElement.dataset.profile || "me")) return;
  failedCards(`${m[1]}-${m[2]}-${m[3]}`, [data.n]);
}
/** The cards of a day that never showed, as the server keeps them (ag/day's failed, teacher-mode.js): the pills of a
    reply this window saved, or drew from the log, while no window heard the failure go too. */
export function failedCards(day, ns) {
  const key = agThread(), want = new Set((ns || []).map((n) => `#/de/tandem/cards/${day}/${n}`));
  if (!want.size) return;
  let hit = false;
  // (this window's own entries, and the replies Earlier messages drew from the log)
  for (const en of [...thread(key).entries, ...(earlier.get(key)?.drawn?.values() || [])]) for (const p of en.parts || []) {
    if (p.kind === "tool" && leavesMark(p) && /^(give|replace|repeat)_card$/.test(tandemTool(p.name) || "") && want.has(toolHref(tandemTool(p.name), p))) {
      p.isError = true; p.failed = true; hit = true; dirtyEntries.add(en);
    }
  }
  if (!hit) return;
  persist(key);
  if (key === shown) { renderEarlier(); scheduleFrame(); }
}
function mindProblem(b) {
  if (!b || typeof b !== "object" || Array.isArray(b)) return "a ```mind block holds one JSON object";
  if (b.op === "add") {
    if (!MIND_TYPES.includes(b.type)) return `"type" is one of ${MIND_TYPES.slice(0, -1).join(", ")}`;
    if (!String(b.text || "").trim()) return 'an add needs "text": one sentence';
    if (String(b.text).length > 400) return '"text" is one sentence (at most about 240 characters)';
    return "";
  }
  if (b.op === "forget" || b.op === "evidence") return /^m[0-9a-f]{6,12}$/.test(String(b.id || "")) ? "" : `a ${b.op} needs the item's "id" (m…, from mind/index.md)`;
  return '"op" is add, forget or evidence';
}

function applyMind(entry, key) {
  if (!(key === "de" || key.startsWith("de:") || key.startsWith("pg:"))) return; // (Tandem's teacher calls remember)
  const text = entry.parts.filter((p) => p.kind === "text").map((p) => p.text).join("\n");
  const errors = [], sent = [];
  for (const m of text.matchAll(MIND_RX)) {
    let b = null;
    try { b = JSON.parse(m[1]); } catch { errors.push("a ```mind block isn't valid JSON"); continue; }
    if (b?.op === "add" && MIND_NOT_LEARNT.includes(b.type)) continue;
    const why = mindProblem(b);
    if (why) errors.push(why);
    // One the server turns down (no such memory, say) goes back to the assistant like an invalid one.
    else sent.push(writeMemory(b).then((line) => { if (line) entry.parts.push(line); return null; }, (e) => `${b.op} ${b.op === "add" ? b.type : b.id}: ${e.message}`));
  }
  if (!errors.length && /```mind[ \t]*\n/.test(text.replace(MIND_RX, ""))) errors.push("a ```mind block isn't closed: end it with ``` on a line of its own");
  Promise.all(sent).then((refused) => {
    const all = [...errors, ...refused.filter(Boolean)];
    if (entry.parts.some((p) => p.kind === "memory")) saveEntry(entry);
    if (all.length && fixTries < 2 && key === shown) {
      fixTries++;
      setTimeout(() => tell(`[From the app, not the learner] These \`\`\`mind blocks from your last reply weren't applied:\n${all.map((e) => "- " + e).join("\n")}\nSend only the corrected block, with one short line before it.`, key, "app"), 300);
    }
  });
}

/** One valid ```mind block applied -> the line the chat shows for it, or null. */
async function writeMemory(b) {
  const text = String(b.text || "").trim();
  if (b.op === "add" && b.asked) {
    const r = await api("/api/de/action/remember", { type: b.type, text, tags: b.tags });
    return { kind: "memory", verb: r.id ? "Remembered" : "Already remembered", text, id: r.id || null };
  }
  // A forget can't be undone (its text leaves the history too), so its line has no Undo. What it was is read first.
  const was = b.op === "forget" ? await api("/api/de/mind/item?id=" + encodeURIComponent(b.id)).catch(() => null) : null;
  await api("/api/de/mind/note", { block: b });
  // (at: when it was noted, so its Undo takes back only a memory made from it since, never one that was there before)
  if (b.op === "add") return { kind: "memory", verb: "Remembered", text, type: b.type, noted: true, at: Math.floor(Date.now() / 1000) };
  return b.op === "forget" ? { kind: "memory", verb: "Forgot", text: was?.item?.title || was?.item?.text || "a memory" } : null;
}
function memoryLine(part, entry) {
  const line = document.createElement("div");
  line.className = "mem-line";
  line.innerHTML = `<span>${esc(part.undone ? "Not remembered" : part.verb)}: ${esc(part.text)}</span>`;
  if ((part.id || part.noted) && !part.undone)
    line.append(" · ", undoButton(part, entry, () => (part.id ? api("/api/de/mind/forget", { id: part.id }) : api("/api/de/action/unnote", { type: part.type, text: part.text, since: part.at }))));
  return line;
}
/** A memory line's Undo: run() takes it back; then the part says so (undone) and its entry is saved and drawn again. */
function undoButton(part, entry, run) {
  const undo = document.createElement("button");
  undo.textContent = "Undo";
  undo.disabled = inFlight.has(part);
  undo.onclick = async () => {
    if (inFlight.has(part)) return;
    inFlight.add(part);
    undo.disabled = true;
    try {
      await run();
      part.undone = true;
      inFlight.delete(part);
      saveEntry(entry);
    } catch (e) { inFlight.delete(part); undo.disabled = false; saveEntry(entry); toast(e.message); }
  };
  return undo;
}
/** An entry changed after its reply ended: save its thread and show it again. */
function saveEntry(entry) {
  for (const [k, t] of threads) if (t.entries.includes(entry)) persist(k);
  dirtyEntries.add(entry);
  scheduleFrame();
}

/* ================= what the tutor offers to do =================
   A reply's ```action blocks become chips under it. The server checks each (action/check) and the learner's click
   applies it (action/apply); nothing happens on arrival. One the server refuses goes back to the tutor, like a rejected card. */
const ACTION_RX = /```action[ \t]*\n([\s\S]*?)\n```[ \t]*(?=\n|$)/g;
let clicked = []; // what the learner clicked since their last message: the next one tells the tutor

async function applyActions(entry, key, canFix) {
  if (isAg(key)) return; // (Tandem's teacher acts through its tools: a stray ```action fence is hidden, never applied)
  const text = entry.parts.filter((p) => p.kind === "text").map((p) => p.text).join("\n");
  const errors = /```action[ \t]*\n/.test(text.replace(ACTION_RX, "")) ? ["an ```action block isn't closed: end it with ``` on a line of its own"] : [];
  const actions = [];
  if (pageContext.get()?.examMode) return; // not during a test, whatever the prompt didn't stop
  for (const m of text.matchAll(ACTION_RX)) {
    let block = null;
    try { block = JSON.parse(m[1]); } catch { errors.push("an ```action block isn't valid JSON"); continue; }
    try { const a = await api("/api/de/action/check", { block }); actions.push({ block, label: a.label, op: a.op, cards: a.cards, state: "ready" }); }
    catch (e) { errors.push(e.message); }
  }
  if (actions.length) { entry.actions = actions; saveEntry(entry); }
  if (errors.length && canFix && fixTries < 2 && key === shown) {
    fixTries++;
    setTimeout(() => tell(`[From the app, not the learner] These \`\`\`action blocks weren't shown:\n${errors.map((e) => "- " + e).join("\n")}\nSend only the corrected block, with one short line before it.`, key, "app"), 300);
  }
}
function actionRow(entry) {
  const row = document.createElement("div");
  row.className = "as-actions";
  for (const a of entry.actions) {
    // Cards to add: the words themselves, so the learner sees what the button adds (and, after, what it added).
    const cards = a.op === "add_cards" ? a.cards || a.block?.cards || [] : [];
    // (one component: the words and, under them, the button that adds them)
    let into = row;
    if (cards.length) {
      into = document.createElement("div");
      into.className = "as-cards";
      into.innerHTML = `<ul>${cards.map((c) => `<li><b class="de-text">${esc(c.de)}</b><span>${esc(c.en)}</span></li>`).join("")}</ul>`;
      row.append(into);
    }
    if (a.state === "done") {
      const done = document.createElement("span");
      done.className = "as-action-done";
      done.innerHTML = `${ICONS.check}<span>${esc(a.done)}</span>`;
      if (a.href) done.insertAdjacentHTML("beforeend", `<a href="${esc(a.href)}">Open</a>`);
      if (a.undo) { const b = document.createElement("button"); b.textContent = "Undo"; b.disabled = inFlight.has(a); b.onclick = () => undoAction(entry, a, b); done.append(b); }
      into.append(done);
    } else {
      const b = document.createElement("button");
      b.className = `btn small as-action${cards.length ? " primary" : ""}`;
      b.textContent = a.label;
      b.disabled = inFlight.has(a);
      b.onclick = () => runAction(entry, a, b);
      into.append(b);
    }
  }
  return row;
}
/** After an action changes something a page on screen shows, that page reads it again. */
const refreshPage = () => { refreshBadges(); if (/^#\/de(\/(settings|mind|review|vocab))?$/.test(location.hash)) render(); };
// A chip being applied or undone: the entry is drawn again meanwhile (the reveal, a memory line), and the button drawn
// then must stay disabled too, or a second click applies it twice. (Not on the action itself: that one is saved.)
const inFlight = new WeakSet();
async function runAction(entry, a, btn) {
  if (inFlight.has(a)) return;
  inFlight.add(a);
  btn.disabled = true;
  try {
    const r = await api("/api/de/action/apply", { block: a.block });
    clicked.push(r.done);
    if (a.op !== "open") Object.assign(a, { state: "done", done: r.done, undo: r.undo || null, href: r.href || null });
    inFlight.delete(a);
    saveEntry(entry);
    if (r.href) go(r.href); else refreshPage();
  } catch (e) { inFlight.delete(a); btn.disabled = false; saveEntry(entry); toast(e.message); }
}
async function undoAction(entry, a, btn) {
  if (inFlight.has(a)) return;
  inFlight.add(a);
  btn.disabled = true;
  try {
    const r = await api("/api/de/action/undo", { undo: a.undo });
    clicked.push("Undid: " + a.done);
    Object.assign(a, { state: "ready", done: null, undo: null });
    inFlight.delete(a);
    toast(r.done);
    saveEntry(entry);
    refreshPage();
  } catch (e) { inFlight.delete(a); btn.disabled = false; saveEntry(entry); toast(e.message); }
}

/* ================= explainer cards =================
   Eszett's tutor makes a card with its grammar-card skill and sends it in a ```explainer block. It plays in the
   chat as a row and opens in Grammar, under Explainers; one the server refuses goes back to the tutor. */
const EX_RX = /```explainer[ \t]*\n([\s\S]*?)\n```[ \t]*(?=\n|$)/g;
const isTutor = (key) => key === "de" || key.startsWith("de:");

async function applyExplainers(entry, key, canFix) {
  if (!isTutor(key)) return;
  const text = entry.parts.filter((p) => p.kind === "text").map((p) => p.text).join("\n");
  const blocks = [...text.matchAll(EX_RX)].map((m) => m[1]);
  const errors = /```explainer[ \t]*\n/.test(text.replace(EX_RX, "")) ? ["the ```explainer block isn't closed: end it with ``` on a line of its own"] : [];
  entry.exSaved = [];
  for (const source of blocks) {
    const name = /"id"\s*:\s*"([^"]+)"/.exec(source)?.[1] || "a card";
    try { await api("/api/de/explainers", { source }); entry.exSaved.push(source); }
    catch (e) { errors.push(`${name}: ${e.message}`); }
  }
  if (errors.length) entry.parts.push({ kind: "error", message: "The explainer wasn't saved: " + errors.join("; ") });
  if (errors.length && canFix && fixTries < 2 && key === shown) {
    fixTries++;
    setTimeout(() => tell(`[From the app, not the learner] These \`\`\`explainer cards weren't accepted:\n${errors.map((e) => "- " + e).join("\n")}\n${entry.exSaved.length ? "The others were saved. " : ""}Send only the corrected card${errors.length > 1 ? "s" : ""}, with one short line before.`, key, "app"), 300);
  }
  for (const [k, t] of threads) if (t.entries.includes(entry)) persist(k);
  dirtyEntries.add(entry);
  scheduleFrame();
}

/** A reply's ```explainer blocks as what the chat shows: nothing while being written (the working line says it), then a
 *  slot its card goes in once it's saved. (The slot is there, hidden, from the block's end on, so what follows it keeps
 *  its place among the reply's blocks: a table after it stays the same element, patchEntry.) */
function explainerSlots(text) {
  let i = -1;
  return text
    .replace(EX_RX, () => { i++; return `\n<div data-ex-slot="${i}"></div>\n`; })
    .replace(/```explainer[ \t]*\n[\s\S]*$/, "");
}

/** In the chat a card is one neat row: it plays in Grammar, with its exercises. */
function mountExplainers(md, part, entry) {
  const slots = md.querySelectorAll("[data-ex-slot]");
  if (!slots.length) return;
  const blocks = [...part.text.matchAll(EX_RX)].map((m) => m[1]);
  slots.forEach((slot) => {
    const source = blocks[+slot.dataset.exSlot] || "";
    let card = null;
    try { card = JSON.parse(/^\s*<!--\s*card\s*(\{[\s\S]*?\})\s*-->/.exec(source)[1]); } catch {}
    if (!card || !(entry.exSaved || []).includes(source)) { slot.hidden = true; return; } // only a card that's there to open
    slot.className = "ex-chat";
    slot.innerHTML = `<span class="level-badge lv-${esc(card.level)}">${esc(card.level)}</span><b class="ex-chat-text" title="${esc(card.summary || "")}">${esc(card.title)}</b><a class="btn small ghost" href="#/de/grammar/cards/${esc(card.id)}">Open in Grammar</a>`;
  });
}

/** While it works, one line says what it's doing; once it writes, the line goes. Eszett's tutor only. */
function workingLine(entry) {
  if (entry.waitPlan) return "Your teacher is preparing today's plan…";
  if (entry.summarising) return "Summarising our conversation so far…"; // (it got long: Claude Code compacts it, then the reply goes on)
  const last = entry.parts[entry.parts.length - 1];
  if (last?.kind === "text" && last.text.trim()) return EX_DONE(last.text) ? "" : "Making an explainer…";
  if (last?.kind !== "tool") return "Thinking…";
  const tt = tandemTool(last.name);
  // (a card being written has its placeholder to say so; one opened or set again is there at once: the line says it)
  if (TANDEM_TOOL[tt]) return last.done ? "Thinking…" : TANDEM_WRITES.has(tt) ? "" : TANDEM_TOOL[tt];
  // (a call that leaves nothing: the working line says it in plain words while it runs, then thinking again)
  if (TANDEM_ACTION[tt]) return last.done ? "Thinking…" : TANDEM_ACTION[tt];
  const name = last.name, where = String(last.input?.file_path || last.input?.pattern || last.input?.path || "");
  if (name === "Skill") return "Getting ready to make an explainer…";
  if (name === "WebSearch") return "Searching the web…";
  if (name === "WebFetch") return "Reading a page…";
  if (where.includes("mind/")) return "Checking what I know about you…";
  if (where.includes("explainers")) return "Looking at the explainers…";
  return "Looking through the course…";
}
const EX_DONE = (text) => !text.replace(EX_RX, "").includes("```explainer");

/* ================= smooth streaming =================
   Text arrives in uneven bursts; it is buffered per part and revealed at a steady,
   adaptive rate on animation frames. Only entries that changed are re-rendered. */
const revealed = new WeakMap();
const streaming = new Map();
const entryEls = new WeakMap();
const mdPart = new WeakMap(); // a reply's .md -> its text part (renderEntry; patchEntry keeps that .md)
const dirtyEntries = new Set();
let frame = false, lastFrameAt = 0;

function streamInto(entry, part, text) {
  if (!streaming.has(part)) {
    streaming.set(part, entry);
    if (!revealed.has(part)) revealed.set(part, part.text.length);
  }
  part.text += text;
  scheduleFrame();
}
const shownText = (part) => { const n = revealed.get(part); return n === undefined ? part.text : part.text.slice(0, Math.floor(n)); };
function scheduleFrame() { if (!frame) { frame = true; nextFrame(tick); } }
function tick(now) {
  frame = false;
  // Throttled frames (background tab) get a bigger step so the reveal keeps up.
  const dt = lastFrameAt ? Math.min(now - lastFrameAt, 1000) : 16;
  for (const [part, entry] of streaming) {
    const target = part.text.length, shown = revealed.get(part) ?? target, backlog = target - shown;
    if (backlog <= 0) {
      streaming.delete(part); revealed.delete(part);
      dirtyEntries.add(entry); // all of it is shown: drawn once more as final (settled no more; an explainer's card can play)
      continue;
    }
    // At least ~60 chars/s, and fast enough to drain any backlog in ~400ms.
    const next = Math.min(target, shown + Math.max(dt * 0.06, (backlog * dt) / 400));
    revealed.set(part, next);
    if (Math.floor(next) !== Math.floor(shown)) dirtyEntries.add(entry); // (a fast screen's frame with no new character: not drawn again)
  }
  syncChat();
  if (streaming.size) { lastFrameAt = now; scheduleFrame(); } else lastFrameAt = 0;
}

/* ================= rendering ================= */

/** Eszett's receipt under a message: what the tutor saw, in plain words. */
const CONTEXT_NOUNS = { their_answer: "your answer", exercise: "the exercise", draft: "your draft", feedback: "the feedback", transcript: "the transcript", selection: "what you selected" };
function plainContextNote(entry) {
  if (entry.kind === "unchanged") return "Sees the same page as before";
  if (entry.kind === "off") return "Page not shared";
  const shared = entry.context || [];
  if (shared.includes("exam_mode")) return "Sees that a test is running";
  if (!shared.filter((s) => s !== "learner_mind" && s !== "learner_clicked").length) return (entry.gone || []).length ? "Sees that you left that page" : "Sees the same page as before";
  // (their answer says the exercise too: one is enough)
  const also = [...new Set(shared.map((s) => CONTEXT_NOUNS[s]).filter((n) => n && !(n === "the exercise" && shared.includes("their_answer"))))];
  return "Sees this page" + (also.length ? " and " + also.join(" and ") : "");
}
function contextNote(entry) {
  return plainContextNote(entry);
}

/* ================= streaming without raw flashes =================
   The revealed text is cut anywhere: mid-fence, mid-bold, mid-link, a table's header without its separator yet. Before
   it's rendered, what's incomplete is held back or closed, so the reply never shows raw markdown for a frame: a fence
   still arriving at the very end (```ca, a block about to start) is held until its line is in; a heading or list marker
   alone (a number alone too: "1" may be "1. "), a line of only dashes (a rule, or a heading's underline, still coming), a table until its separator row (as
   many cells as its header: marked needs all of them) and its first row are whole, and its last row until it's whole
   (all its cells closed, not just the one before: rows only ever come, whole, so the chat's table component can append
   them where they are, see patchEntry; in a quote or on a list marker's line too); an unclosed [link
   or (target) shows as plain text; an open `code`, **bold**, *italic*, __bold__, _italic_ or ~~struck~~ span is closed
   at the end, the innermost first (*italic* inside **bold** is "*…***", never "**…*"), or a marker with nothing after
   it yet dropped. Inside an unclosed ordinary code fence nothing changes: marked shows it as code to the end. Cheap:
   only the last paragraph is looked at. A finished reply is never settled, but one stopped or interrupted is: it stays
   as it was shown when it was cut, not with a half row or a header alone. */
const CELLS = (row) => row.trim().replace(/^\|/, "").replace(/(?<!\\)\|$/, "").split(/(?<!\\)\|/); // (an escaped \| is in a cell)
/** The spans still open at the end of `text` (code spans taken out), outermost first: ["**", "*"]. A marker that
 *  can open (something not blank after it) opens; one that can close (something not blank before it) closes the
 *  innermost span of its kind. A star or an underscore inside a word (Lehrer*innen, snake_case) and a list's bullet are
 *  no markers; a run of three stars is a bold and an italic. */
function openSpans(text) {
  const stack = [], rx = /\*{1,3}|_{1,3}|~~/g;
  const word = (c) => !!c && /[\p{L}\p{N}]/u.test(c), blank = (c) => !c || /\s/.test(c);
  let m;
  while ((m = rx.exec(text))) {
    const run = m[0], before = text[m.index - 1], after = text[m.index + run.length];
    if (run[0] !== "~" && word(before) && word(after)) continue;
    if (run[0] === "*" && run.length === 1 && blank(after) && /(^|\n)[ \t]*$/.test(text.slice(0, m.index))) continue;
    // (a run of three: its two marks, in the order that closes the innermost first, or opens the outermost first)
    const marks = run.length === 3 ? [run.slice(0, 2), run[0]] : [run];
    const closing = marks.filter((k) => stack.includes(k)).sort((a, b) => stack.lastIndexOf(b) - stack.lastIndexOf(a));
    let left = marks;
    if (!blank(before) && closing.length) {
      for (const k of closing) stack.splice(stack.lastIndexOf(k), 1);
      left = marks.filter((k) => !closing.includes(k));
    }
    if (!blank(after)) stack.push(...(run.length === 3 ? left.slice().sort((a, b) => b.length - a.length) : left));
  }
  return stack;
}
function settleStream(text) {
  // (a whole closing fence, ``` alone, that closes an open block stays: it's complete)
  const closing = /(^|\n)[ \t]*```[ \t]*$/.test(text) && (text.match(/^[ \t]*```/gm) || []).length % 2 === 0;
  if (!closing) text = text.replace(/(^|\n)[ \t]*`{1,3}[^`\n]*$/, "$1");
  if ((text.match(/^[ \t]*```/gm) || []).length % 2) return text;
  const cut = text.lastIndexOf("\n\n");
  const head = text.slice(0, cut + 1), lines = text.slice(cut + 1).split("\n");
  // (a line with only its marker so far: a heading's #, a list's bullet or number, a rule's or an underline's dashes, a
  // quote's >, a lone backslash; a number alone, which may be a numbered list's start)
  const bare = (l) => /^\s*(#{1,6}|[-*+]|\d+[.)]?|[-=_*]{2,}|>|\\)?\s*$/.test(l) || /^\s*([-*+]|\d+[.)])\s+(\*{1,3}|_{1,3}|~~)\s*$/.test(l);
  const end = () => { while (lines.length && lines[lines.length - 1] === "") lines.pop(); };
  // (a last line of only spaces is the next line's indent arriving, in a list item's table: the line before it is whole)
  if (lines.length > 1 && !lines[lines.length - 1].trim()) lines[lines.length - 1] = "";
  const trail = lines[lines.length - 1] === "" ? "\n" : ""; // (the line break after a whole line: kept)
  end();
  if (lines.length && bare(lines[lines.length - 1]) && lines[lines.length - 1].trim()) lines.pop();
  // A table: held until its header, its separator and its first row are whole, then shown row by row, each row once
  // it's whole: its line has ended, or it has the pipe that closes its last cell (more pipes than the header has cells;
  // a pipe after each cell so far is not the end, and cells past the header's are dropped by marked). A row shown never
  // changes or goes again. (Lines after a table's rows, with no blank line between, are more rows to marked: the last
  // one too waits for its line's end.)
  // (a table in a quote, or on a list marker's line: its lines as the table sees them, the > and the marker taken off)
  const inner = lines.map((l) => l.replace(/^\s*(?:>\s?)*(?:(?:[-*+]|\d+[.)])\s+)?/, "")), pipe = (k) => /^\s*\|/.test(inner[k]);
  let e = lines.length, t;
  while (e > 0 && !pipe(e - 1)) e--;
  for (t = e; t > 0 && pipe(t - 1); t--);
  if (e > t) {
    // (the lines after the last pipe line, to the paragraph's end, are rows of its table too)
    const rows = inner.slice(t), n = CELLS(rows[0]).length;
    const sep = e - t > 1 && CELLS(rows[1]).length === n && CELLS(rows[1]).every((c) => /^\s*:?-+:?\s*$/.test(c));
    // (more unescaped pipes than the header has cells: every cell marked keeps is closed, and the rest it drops)
    const whole = (k) => k < rows.length - 1 || !!trail || (/^\s*\|/.test(rows[k]) && (rows[k].match(/(?<!\\)\|/g) || []).length > n);
    if (!sep) { if (e === lines.length) lines.length = t; } // (pipe lines at the end may be a table's start; text after them: no table)
    else if (rows.length < 3 || !whole(2)) lines.length = t;
    else if (!whole(rows.length - 1)) lines.pop();
  }
  let para = lines.join("\n");
  para = para.replace(/\[([^\]\n]*)\]\([^)\n]*$/, "$1").replace(/\[([^\]\n]*)\]?$/, "$1").replace(/\\$/, "");
  // What can still have a span open is what follows the last fenced block (closed: an open one returned above). A
  // fenced block ends a paragraph, and the markers in it are code; nothing is closed after its closing fence.
  const fences = [...para.matchAll(/^[ \t]*```.*$/gm)], last = fences[fences.length - 1];
  const from = last ? last.index + last[0].length : 0;
  // Code spans (runs of equal length) are literal, blanked out where they are; then a backtick left is one still open:
  // closed (or dropped at the very end), and what follows it is code too.
  // (blanked with a character that is neither a word's nor a space, so a marker beside a code span still opens or closes)
  let open = para.slice(from).replace(/(?<!`)(`+)(?!`)[\s\S]*?(?<!`)\1(?!`)/g, (s) => "\u0001".repeat(s.length));
  const tick = open.replace(/``+/g, (s) => "\u0001".repeat(s.length)).lastIndexOf("`");
  let code = "";
  if (tick >= 0) {
    open = open.slice(0, tick);
    if (para.endsWith("`")) para = para.slice(0, -1);
    else code = "`";
  }
  // A marker at the very end that closes nothing opens nothing yet either (a lone ~ may be the first of ~~): dropped,
  // else it shows as it is.
  const tm = !code && open.match(/(\*{1,3}|_{1,3}|~{1,2})$/);
  if (tm) {
    const prev = openSpans(open.slice(0, tm.index)), marks = tm[1].length === 3 ? [tm[1].slice(0, 2), tm[1][0]] : [tm[1]];
    if (!(tm.index && !/\s/.test(open[tm.index - 1]) && marks.some((k) => prev.includes(k)))) {
      para = para.slice(0, from + tm.index);
      open = open.slice(0, tm.index);
    }
  }
  // The spans still open, closed innermost first (one before a code span still open has that code after it).
  const spans = openSpans(open + (code ? "\u0001" : ""));
  const ws = para.match(/\s*$/)[0];
  para = para.slice(0, para.length - ws.length) + code + spans.reverse().join("") + ws;
  const out = para.split("\n");
  if (out.length && bare(out[out.length - 1]) && out[out.length - 1].trim()) out.pop();
  return head + out.join("\n") + (out.length === lines.length ? trail : "");
}

/** Card, action and mind blocks aren't chat text: a ```card block shows as one line with the card's title, the others
 *  not at all. Nothing of a block shows while it streams in. */
function hidePlaygroundBlocks(text, entry) {
  text = text.replace(ACTION_RX, "").replace(/```action[ \t]*\n[\s\S]*$/, "");
  let cards = 0; // (a reply's first card goes on the canvas: any others are dropped)
  return text
    .replace(MIND_RX, "")
    .replace(/```mind[ \t]*\n[\s\S]*$/, "")
    .replace(/```card[ \t]*\n([\s\S]*?)\n```[ \t]*(?=\n|$)/g, (_, body) => {
      let t = "";
      try { const c = JSON.parse(body); t = String(c?.title || c?.type || ""); } catch {}
      // Only what's been applied says so: a reply this tab didn't send, or one still being checked, has no canvas to speak of.
      const placed = entry?.cardPlaced;
      return `\n> **${placed && !cards++ ? "Card on your canvas" : placed === undefined ? "Card" : "Card not placed"}:** ${t.replace(/[*_`]/g, "")}\n`;
    })
    .replace(/```card[ \t]*\n[\s\S]*$/, "> *Preparing a card…*");
}
const tokens = (n) => (n >= 1000 ? (n / 1000).toFixed(1).replace(/\.0$/, "") + "k" : String(n));
function renderEntry(entry) {
  const div = document.createElement("div");
  div.className = `msg ${entry.role}`;
  if (entry.compact) {
    const c = entry.compact;
    div.className = `msg compact-note ${c.done || entry.meta ? "" : "working"}`;
    const err = entry.parts.find((x) => x.kind === "error");
    if (err) { div.classList.remove("working"); div.textContent = "Couldn't compact: " + err.message; return div; }
    div.innerHTML = `<span class="spark">${ICONS.spark}</span>${c.done ? `Conversation compacted${c.before && c.after ? ` · ${tokens(c.before)} → ${tokens(c.after)} tokens` : ""}` : entry.meta ? "Compaction stopped" : "Compacting the conversation…"}`;
    return div;
  }
  // Teacher mode: what the learner submitted is a receipt on their side; the app's other reports are an event line (and
  // so are reports from before receipts); its requests to fix a block are the line below, as elsewhere.
  if (entry.role === "user" && isAg(shown) && entry.receipts?.length) return receiptsEntry(entry);
  if (entry.role === "user" && isAg(shown) && (entry.origin === "app" || entry.origin === "canvas") && !/^\[From the app/.test(entry.text || "")) return appEvent(entry);
  if (entry.role === "user" && entry.origin === "canvas") { // the Playground telling its teacher how a card went
    div.className = "msg app-note";
    div.innerHTML = `<span class="ic">${ICONS.check}</span><span>${esc(entry.text.replace(/^\[Playground\]\s*/, "").split("\n")[0].slice(0, 160))}</span>`;
    return div;
  }
  if (entry.role === "user" && entry.origin === "app") {
    div.className = "msg app-note";
    div.innerHTML = `<span class="ic">${ICONS.restart}</span><span>Sent back to ${isAg(shown) ? "your teacher" : "the assistant"}: ${esc(entry.text.split("\n").filter((l) => l.startsWith("- ")).map((l) => l.slice(2)).join("; ") || "a block to fix")}</span>`;
    return div;
  }
  if (entry.role === "user") {
    if (entry.roleplay) div.classList.add("in-roleplay");
    const bubble = document.createElement("div");
    bubble.className = "bubble";
    bubble.textContent = entry.text;
    div.appendChild(bubble);
    if (entry.earlier || entry.held || isAg(shown)) return div; // (from the server's log, not sent yet, or Tandem, which always sees the page: no context note)
    const note = document.createElement("button");
    note.className = "ctx-note" + (entry.contextBlock ? " clickable" : "");
    note.innerHTML = ICONS.eye + esc(contextNote(entry));
    if (entry.contextBlock) {
      note.title = "Show exactly what was sent";
      note.onclick = () => {
        const existing = div.querySelector(".ctx-raw");
        if (existing) return existing.remove();
        const pre = document.createElement("pre");
        pre.className = "ctx-raw";
        pre.textContent = entry.contextBlock;
        div.appendChild(pre);
      };
    }
    div.appendChild(note);
    return div;
  }
  // (a reply still arriving, here or after a reload: what's cut mid-token is settled before it's rendered. Only its last
  // part can still grow: a text a tool call followed has ended, and shows as written.)
  const live = !!entry.pending || !!entry.resumed || entry === thread(shown).current;
  const tail = entry.parts[entry.parts.length - 1];
  // (a reply cut off, by Stop or a lost page: its last text as it was shown, settled, not with what was cut mid-row)
  const cutOff = (entry.meta === "Stopped" || entry.meta === "Interrupted") && entry.parts.filter((p) => p.kind === "text").pop();
  const pills = []; // (Tandem: the cards this reply made or opened, or is writing, drawn under its words, in the order they came)
  for (const part of entry.parts) {
    if (part.kind === "text") {
      const md = document.createElement("div");
      md.className = "md";
      let src = shownText(part);
      if ((live && part === tail) || streaming.has(part) || part === cutOff) src = settleStream(src);
      if (isAg(shown)) src = src.replace(AG_STRAY_RX, "").replace(AG_STRAY_OPEN_RX, "");
      md.innerHTML = renderMarkdown(hidePlaygroundBlocks(isTutor(shown) ? explainerSlots(src) : src, entry), { codeActions: "chat" });
      mountExplainers(md, part, entry);
      mdPart.set(md, part);
      div.appendChild(md);
    } else if (part.kind === "tool") {
      // (Tandem's cards: the placeholder of one being written, and once the reply has ended a pill for each card it
      // made or opened, the same element each time; the other calls nothing here, the working line says them while
      // they run. Both go under the reply's words, not where their calls came among them: what to open next is the
      // last thing read.)
      // (still coming: its words too, which a reply that has ended may still be showing little by little. Words after
      // a call mean its result came, whatever this window heard of it: a reply taken up after a reload may have missed it)
      const said = entry.parts.slice(entry.parts.indexOf(part) + 1).some((p) => p.kind === "text" && p.text.trim());
      const mark = isAg(shown) && TANDEM_TOOL[tandemTool(part.name)] ? toolMark(part, entry, live && !said, live || entry.parts.some((p) => streaming.has(p))) : null;
      if (mark) pills.push(mark);
      continue; // (the rest: the working line says what it's doing)
    } else if (part.kind === "note") {
      div.insertAdjacentHTML("beforeend", `<a class="pg-note" href="${esc(part.href)}">${ICONS[part.icon] || ICONS.flask}<span>${esc(part.text)}</span>${part.open ? `<span class="pg-open">Open${ICONS.arrowRight}</span>` : ""}</a>`);
    } else if (part.kind === "error") {
      const auth = /authenticat|log ?in|oauth|api key/i.test(part.message);
      div.insertAdjacentHTML("beforeend", `<div class="msg-error"><strong>Something went wrong.</strong> ${esc(part.message)}${auth ? "<br>Run <code>claude</code> in a terminal and log in, then try again." : ""}</div>`);
      if (part.retry && !chat.busy && chat.entries[chat.entries.length - 1] === entry) {
        const again = document.createElement("button");
        again.className = "btn small as-retry";
        again.textContent = "Retry";
        again.onclick = () => retryReply(entry);
        div.lastElementChild.append(again);
      }
    } else if (part.kind === "memory") {
      div.appendChild(memoryLine(part, entry));
    }
  }
  div.append(...pills);
  if (entry.actions?.length) div.appendChild(actionRow(entry));
  const line = entry.pending || entry === chat.current ? workingLine(entry) : "";
  if (line) div.insertAdjacentHTML("beforeend", `<div class="thinking"><span class="spark">${ICONS.spark}</span>${esc(line)}</div>`);
  if (entry.meta) div.insertAdjacentHTML("beforeend", `<div class="msg-meta">${esc(entry.meta)}</div>`);
  // (Tandem: a reply of calls that left nothing, and no words, shows nothing, not even its gap)
  if (isAg(shown) && !div.childElementCount) div.classList.add("is-empty");
  return div;
}

/** Send the message of a reply that failed again, in its place. */
function retryReply(entry) {
  const i = chat.entries.indexOf(entry), asked = chat.entries[i - 1];
  if (chat.busy || i !== chat.entries.length - 1 || asked?.role !== "user") return;
  chat.entries.splice(i - 1, 2);
  persist();
  renderChat();
  // (an app's message goes again with what it carried: its receipts, and what it reported or submitted)
  send(asked.text, asked.origin, asked.extra || (asked.receipts?.length ? { receipts: asked.receipts } : null));
}

/* ================= a reply drawn again where it stands =================
   A reply still arriving is drawn again on every frame. Swapping the new element in would make every block of it new 60
   times a second: a table's sideways scroll, a selection in it, a row's entrance would all be lost each frame. So a
   reply (not a compact note) keeps its element: each text part's .md is patched (what is equal stays, a text that grew
   is updated where it is, a table's new rows are appended to its body), and the rest of the message (the working line,
   pills, memory lines, actions, meta: what renderEntry has just built or moved) is taken from the new draw as it is.
   The result is the new draw's markup exactly. */
/** A table, or a row of one, that comes in while a reply is live fades in, once: its element stays, so later frames
 *  don't play it again. Still with reduced motion. */
function entrance(el) {
  if (!matchMedia("(prefers-reduced-motion: reduce)").matches) el.animate?.([{ opacity: 0 }, { opacity: 1 }], { duration: 180, easing: "ease-out" });
}
/** `old` made like `fresh` with as few changes as can be: equal children stay, a text node takes the new text, an
 *  element with the same tag and attributes is patched inside, anything else is replaced; `fresh` is used up. A table's
 *  row added at the end fades in (anim). */
function morph(old, fresh, anim) {
  const a = [...old.childNodes], b = [...fresh.childNodes];
  b.forEach((f, i) => {
    const o = a[i];
    if (!o) { old.appendChild(f); if (anim && f.nodeType === 1 && f.matches(".md-table tbody > tr")) entrance(f); }
    else if (o.isEqualNode(f)) return;
    else if (o.nodeType === 3 && f.nodeType === 3) o.data = f.data;
    else if (o.nodeType === 1 && f.nodeType === 1 && o.cloneNode(false).isEqualNode(f.cloneNode(false))) morph(o, f, anim);
    else o.replaceWith(f);
  });
  a.slice(b.length).forEach((o) => o.remove());
}
/** A reply's .md patched to its new draw. A table that wasn't there before fades in (anim), wherever it came: at the
 *  end, in a quote or a list item new with it, in place of a list item's words; one drawn anew in another block's place,
 *  as when the blocks before it change, is not new to the reader and doesn't. */
function patchMd(md, fresh, anim) {
  const had = md.querySelectorAll(".md-table").length;
  morph(md, fresh, anim);
  if (anim) [...md.querySelectorAll(".md-table")].slice(had).forEach(entrance);
}
/** Patch a reply's element `node` to the new draw `fresh` (false: not a reply's, or its parts out of order: swap it). */
function patchEntry(node, fresh, anim) {
  const reply = (m) => m.classList.contains("assistant") && !m.classList.contains("compact-note");
  if (!reply(node) || !reply(fresh)) return false;
  const olds = new Map([...node.children].filter((c) => c.matches(".md") && mdPart.has(c)).map((c) => [mdPart.get(c), c]));
  const plan = [...fresh.childNodes].map((f) => [f, f.nodeType === 1 && f.matches(".md") ? olds.get(mdPart.get(f)) : null]);
  const kept = plan.map(([, o]) => o).filter(Boolean);
  if (kept.some((o, i) => i && !(kept[i - 1].compareDocumentPosition(o) & Node.DOCUMENT_POSITION_FOLLOWING))) return false;
  node.className = fresh.className;
  let at = node.firstChild;
  const drop = (until) => { while (at && at !== until) { const next = at.nextSibling; at.remove(); at = next; } };
  for (const [f, o] of plan) {
    if (!o) { node.insertBefore(f, at); continue; }
    drop(o);
    patchMd(o, f, anim);
    at = o.nextSibling;
  }
  drop(null);
  return true;
}

function syncChat() {
  const box = $("#chat");
  $("#chat-empty").style.display = chat.entries.length || (isAg(shown) && earlierOf(shown).turns.length) ? "none" : "";
  const live = new Set();
  // (an element kept across redraws, a Tandem pill, loses focus when its entry is drawn again: it gets it back)
  const focused = box.contains(document.activeElement) ? document.activeElement : null;
  let prev = null;
  for (const entry of chat.entries) {
    let node = entryEls.get(entry);
    if (!node || dirtyEntries.has(entry)) {
      const fresh = renderEntry(entry);
      // (still coming in: what's left to reveal after its done too, so a table's last rows fade in as the others did)
      const live = !!entry.pending || !!entry.resumed || entry === thread(shown).current || !!entry.parts?.some((p) => streaming.has(p));
      if (!(node && node.parentNode === box && patchEntry(node, fresh, live))) {
        if (node && node.parentNode === box) node.replaceWith(fresh);
        node = fresh;
        entryEls.set(entry, node);
      }
    }
    live.add(node);
    // (a new one goes after the entry before it: at the end, or in its place for one put in before others, as
    // Tandem's "Conversation compacted" line is)
    if (node.parentNode !== box) {
      const first = prev ? null : box.querySelector(":scope > .msg");
      if (prev) prev.after(node); else if (first) first.before(node); else box.appendChild(node);
    }
    prev = node;
  }
  box.querySelectorAll(":scope > .msg").forEach((m) => { if (!live.has(m)) m.remove(); });
  dirtyEntries.clear();
  if (focused?.isConnected && document.activeElement !== focused) focused.focus({ preventScroll: true });
  const pinned = sizeSpacer(box);
  if (scrollOnNextSync && pinned) {
    scrollOnNextSync = false;
    box.scrollTo({ top: pinned.offsetTop - PIN_GAP, behavior: "smooth" });
  }
  updateScrollButton();
}
export function renderChat() { chat.entries.forEach((e) => dirtyEntries.add(e)); syncChat(); }

/* When a message is sent it is scrolled to the top of the chat, with empty space below for
   the reply; the spacer shrinks as the reply grows. There is no auto-follow while streaming. */
const PIN_GAP = 36;
let pinnedEntry = null, scrollOnNextSync = false;
function sizeSpacer(box) {
  const spacer = $("#chat-spacer");
  box.appendChild(spacer);
  const node = pinnedEntry && entryEls.get(pinnedEntry);
  if (!node || node.parentNode !== box) { spacer.style.height = "0px"; return null; }
  const content = box.scrollHeight - spacer.offsetHeight;
  spacer.style.height = Math.max(0, node.offsetTop - PIN_GAP + box.clientHeight - content) + "px";
  return node;
}
/** Whether the learner has scrolled up from the end of the conversation (reading back): its last lines are out of view. */
function readingBack() {
  const box = $("#chat"), content = box.scrollHeight - ($("#chat-spacer")?.offsetHeight || 0);
  return content - box.scrollTop - box.clientHeight > 48;
}
function updateScrollButton() {
  const box = $("#chat");
  $("#scroll-bottom").classList.toggle("show", box.scrollHeight - box.scrollTop - box.clientHeight > 24);
}

/* ================= header chips and the context chip ================= */
function renderModeChip() {
  const c = $("#mode-chip");
  if (!chat.roleplay) { c.hidden = true; return; }
  c.hidden = false;
  c.innerHTML = `${ICONS.users}<span>Role-play: ${esc(chat.roleplay.title || chat.roleplay.mode)}</span>
    <button title="End the role-play and get the debrief">End &amp; debrief</button><button class="x" title="Leave without a debrief">${ICONS.x}</button>`;
  c.querySelector("button").onclick = () => endRoleplay(true);
  c.querySelector("button.x").onclick = () => endRoleplay(false);
}

/* Eszett's header says who's answering; a line over the composer says when a reply is coming in another conversation
   (only one runs at a time, so its Stop would end that one). */
const whoName = (key) => (key.startsWith("pg:") ? "Playground teacher" : isAg(key) ? "Tandem" : "Tutor");
function renderWho() {
  let who = $("#as-who");
  if (!who) {
    who = document.createElement("span");
    who.id = "as-who";
    $(".as-head").prepend(who);
  }
  who.textContent = whoName(shown);
}
function renderBusyNote() {
  const elsewhere = chat.busy && busyThread && busyThread !== shown;
  let note = $("#as-busy-note");
  if (!elsewhere) {
    if (chat.busy) $("#send").title = "Stop";
    return note?.remove();
  }
  if (!note) {
    note = document.createElement("div");
    note.id = "as-busy-note";
    $("#composer").prepend(note);
  }
  note.textContent = `${whoName(busyThread)} is still answering in another conversation. It has to finish first.`;
  $("#send").title = `Stop the reply in the ${whoName(busyThread)}'s conversation`;
}
/** Whether a reply in another conversation may be ended: asked first, as the learner can't see it. */
const mayStop = () => !(chat.busy && busyThread && busyThread !== shown) || confirmDialog({
  title: `Stop the ${whoName(busyThread)}'s reply?`, body: `It's answering in another conversation, which isn't on screen. Stopping cuts that reply off.`, ok: "Stop it", danger: true });

/* Eszett: New conversation keeps the last one on the server until the next, and offers it back. The next message
   then resumes its Claude session, since the server has none on record. */
async function newConversation() {
  const key = shown, t = thread(key);
  if (!(await mayStop())) return;
  if (chat.busy) await api("/api/assistant/stop", {}).catch(() => {});
  const entries = t.entries.filter((e) => !e.transient);
  const kept = entries.length ? await api("/api/de/action/chat-keep", { thread: key, entries, session: t.session, roleplay: t.roleplay, lastTurn: t.lastTurn || null }).then(() => true, () => false) : false;
  await api("/api/assistant/reset", { model: $("#model").value, thread: key }).catch((e) => toast(e.message));
  if (kept) offerRestore(key);
}
function offerRestore(key) {
  $("#as-undo")?.remove();
  const bar = document.createElement("div");
  bar.id = "as-undo";
  bar.innerHTML = `<span>New conversation</span><button>Undo</button>`;
  $("#composer").prepend(bar);
  setTimeout(() => bar.remove(), 20000);
  bar.querySelector("button").onclick = async () => {
    bar.remove();
    const t = thread(key);
    if (t.entries.length || chat.busy) return toast("The new conversation has already started");
    try {
      const r = await api("/api/de/action/chat-restore", { thread: key });
      Object.assign(t, { entries: (r.entries || []).map((e) => ({ ...e, pending: false })), session: r.session || null, roleplay: r.roleplay || null, lastTurn: r.lastTurn || null, current: null });
      persist(key);
      if (key === shown) { pinnedEntry = null; renderModeChip(); renderChat(); }
    } catch (e) { toast(e.message); }
  };
}

/** What the eye on the header shows: the next message's context, as it stands now. */
function previewContext() {
  const c = pagePayload().payload.context;
  const lines = c ? Object.entries(c).filter(([, v]) => v !== "" && v != null).map(([k, v]) => `${k.replace(/_/g, " ")}: ${typeof v === "string" ? v : JSON.stringify(v)}`).join("\n") : "";
  modal({
    title: "What goes with your next message",
    body: c ? `<p class="confirm-text">Your message, and what's here. Parts that haven't changed since your last message aren't sent again.</p><pre class="ctx-raw as-preview">${esc(lines)}</pre>`
      : `<p class="confirm-text">Only your message: you've chosen not to share the page. The tutor can still read your course and progress files.</p>`,
    actions: [{ label: "Close", primary: true, value: () => null }],
  });
}

/** The ⋮ menu in the header: whether the page goes with each message, and which model answers. */
const MODELS = [["", "Default", "Claude Code's own setting"], ["opus", "Opus"], ["sonnet", "Sonnet"], ["haiku", "Haiku"]];
/** The model's name on Tandem's button (R6): the one picked, else, with Default, the one the conversation's last reply
 *  ran on ("claude-opus-…" is Opus), else "Default" (nothing has answered yet). */
function modelName() {
  const v = $("#model")?.value || "";
  if (v) return (MODELS.find(([k]) => k === v) || MODELS[0])[1];
  const t = thread(shown), ran = String(t.model || t.lastTurn?.model || "").toLowerCase();
  const known = MODELS.find(([k]) => k && ran.includes(k));
  if (known) return known[1];
  // (another family than the three: its name from the id, "claude-fable-5-2" is Fable; "Default" only before any reply)
  const fam = /(?:^|[./])claude-([a-z]+)/.exec(ran)?.[1];
  return fam ? fam[0].toUpperCase() + fam.slice(1) : MODELS[0][1];
}
function paintModelName() {
  const named = $("#tm-model");
  if (named) named.textContent = modelName();
}
function lastTurnLine() {
  const last = thread(shown).lastTurn;
  if (!last) return "";
  const secs = Math.round(last.ms / 1000);
  return `<div class="menu-sep"></div><div class="as-last-turn">Last reply: ${esc(last.model || "default model")} · ${secs < 60 ? `${secs} s` : `${Math.floor(secs / 60)} min ${secs % 60} s`}</div>`;
}
function setupMenu() {
  const btn = $("#as-menu-btn"), menu = $("#as-menu"), named = $("#tm-model"); // (named: Tandem's button, the model's name)
  const tick = (on) => (on ? `<span class="tick">${ICONS.check}</span>` : "");
  const paint = () => {
    const off = store.get("ctxOff", false), model = $("#model").value;
    // (Tandem: the model only. It always sees the page, and its conversation is summarised by itself when it's long.)
    const models = `<div class="menu-label">Model</div>
      ${MODELS.map(([v, name, note]) => `<button class="menu-item" role="menuitemradio" data-model="${v}"><span>${name}${note ? `<small>${note}</small>` : ""}</span>${tick(model === v)}</button>`).join("")}${lastTurnLine()}`;
    if (isAg(shown)) { menu.innerHTML = models; return; }
    menu.innerHTML = `<div class="menu-label">Context</div>
      <button class="menu-item" role="menuitemradio" data-ctx="on">Share what's on screen${tick(!off)}</button>
      <button class="menu-item" role="menuitemradio" data-ctx="off"><span>Don't share<small>Stops the page context only: the tutor can still read your course, progress and memories</small></span>${tick(off)}</button>
      <div class="menu-sep"></div><div class="menu-label">Conversation</div>
      <button class="menu-item" data-compact ${chat.busy || !chat.session ? "disabled" : ""}><span>Compact now<small>Summarise it to free up context</small></span></button>
      <div class="menu-sep"></div><div class="menu-label">Model</div>
      ${MODELS.map(([v, name, note]) => `<button class="menu-item" role="menuitemradio" data-model="${v}"><span>${name}${note ? `<small>${note}</small>` : ""}</span>${tick(model === v)}</button>`).join("")}${lastTurnLine()}`;
  };
  const close = () => { menu.hidden = true; btn.setAttribute("aria-expanded", "false"); named?.setAttribute("aria-expanded", "false"); document.removeEventListener("mousedown", outside); document.removeEventListener("keydown", onKey, true); };
  const outside = (e) => { if (!menu.contains(e.target) && !btn.contains(e.target) && !named?.contains(e.target)) close(); };
  // (Escape closes the menu only: caught first, so Tandem's Escape doesn't also close the open page)
  const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); close(); (named?.offsetParent ? named : btn).focus(); } };
  btn.onclick = () => {
    if (!menu.hidden) return close();
    paint(); menu.hidden = false; btn.setAttribute("aria-expanded", "true"); named?.setAttribute("aria-expanded", "true");
    // (Tandem: the menu opens under the model's name, the first of the top bar's buttons)
    // (never past the chat's right edge: beside an open page the column is narrow)
    const left = isAg(shown) && named?.offsetParent ? Math.max(7, Math.min(named.offsetLeft, named.offsetParent.clientWidth - menu.offsetWidth - 7)) : null;
    menu.style.left = left == null ? "" : `${left}px`;
    menu.style.right = left == null ? "" : "auto";
    document.addEventListener("mousedown", outside);
    document.addEventListener("keydown", onKey, true);
  };
  if (named) named.onclick = btn.onclick;
  paintModelName();
  menu.onclick = (e) => {
    const item = e.target.closest(".menu-item");
    if (!item) return;
    if (item.dataset.ctx) { store.set("ctxOff", item.dataset.ctx === "off"); updateContextChip(); }
    if (item.dataset.model !== undefined) { $("#model").value = item.dataset.model; store.set("model", item.dataset.model); paintModelName(); }
    if (item.hasAttribute("data-compact")) api("/api/assistant/compact", { thread: shown, session: chat.session, epoch: thread(shown).epoch ?? null }).catch((e) => toast(e.message));
    close();
  };
}

export function updateContextChip() {
  const ctx = pageContext.get();
  // The one place that decides the conversation on screen: Teacher mode's whatever the page, else the page's own.
  showThread(isTeacherMode() ? agThread() : ctx?.thread || homeThread());
  const off = sharingOff();
  const chipEl = $("#ctx-chip");
  chipEl.classList.toggle("off", off);
  chipEl.querySelector(".txt").textContent = off ? "Not sharing this page" : ctx?.label || "This page";
  chipEl.firstElementChild.innerHTML = off ? ICONS.eyeOff : ICONS.eye;
  $("#interview-badge").hidden = !ctx?.timed && !ctx?.examMode;
  $("#interview-badge").textContent = ctx?.examMode ? "Help limited: exam in progress" : "Interview mode";
  renderSuggestions(ctx);
}

function renderSuggestions(ctx) {
  const box = $("#suggestions");
  // (none in Tandem, whatever the page in its panel suggests: the chat starts with whatever the learner writes)
  const items = ctx?.examMode || isAg(shown) ? [] : ctx?.suggestions || [
    "What should I focus on today?",
    ...(ctx ? ["Quiz me on something I keep missing."] : []), // (a page that failed, or that has nothing on it: nothing to quiz on)
    "Wie sagt man „I'm learning German“?",
  ];
  box.innerHTML = items.slice(0, 3).map((s) => `<button data-suggest="${esc(s)}">${esc(s)}</button>`).join("");
  box.querySelectorAll("[data-suggest]").forEach((b) => (b.onclick = () => send(b.dataset.suggest)));
}

/* ================= code block buttons ================= */
document.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-cb]");
  if (btn?.dataset.cb === "copy") navigator.clipboard.writeText(btn.closest(".codeblock").dataset.code).then(() => toast("Copied"));
});

/* ================= setup ================= */
export async function initAssistant() {
  hydrateIcons($("#assistant"));
  setBusy(false);
  renderModeChip();
  const prompt = $("#prompt");
  const autosize = () => { prompt.style.height = "auto"; prompt.style.height = Math.min(prompt.scrollHeight, 200) + "px"; };
  prompt.addEventListener("input", autosize);
  prompt.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("#composer").requestSubmit(); }
    if (e.key === "Escape" && !isTeacherMode()) { $("#app").classList.remove("show-assistant"); store.set("assistantOpen", false); }
  });
  $("#composer").addEventListener("submit", (e) => {
    e.preventDefault();
    if (chat.busy) return;
    const text = prompt.value;
    if (!text.trim()) return;
    prompt.value = "";
    autosize();
    send(text);
  });
  $("#send").addEventListener("click", async (e) => {
    if (!chat.busy) return;
    e.preventDefault();
    if (planHold) return planHold.cancel(); // (a message held for the day's plan: not sent, back in the box)
    if (await mayStop()) api("/api/assistant/stop", {});
  });
  $("#new-chat").onclick = async () => {
    return newConversation();
  };
  $("#model").value = store.get("model", "");
  setupMenu();
  $("#chat").addEventListener("scroll", updateScrollButton, { passive: true });
  $("#scroll-bottom").onclick = () => $("#chat").scrollTo({ top: $("#chat").scrollHeight, behavior: "smooth" });
  $("#assistant-close").onclick = () => {
    if (isTeacherMode()) return leaveTeacherMode({ closePanel: true }); // (Teacher mode's close: back to the manual course)
    $("#app").classList.remove("show-assistant"); store.set("assistantOpen", false);
  };
  $("#assistant-fab").onclick = () => openAssistant(true);
  const eye = $("#ctx-chip");
  eye.classList.add("clickable");
  eye.title = "See what goes with your next message";
  eye.onclick = previewContext;
  renderWho();
  document.addEventListener("context-change", updateContextChip);
  window.addEventListener("keydown", (e) => {
    if (modKey(e) && (e.key.toLowerCase() === "j" || e.key.toLowerCase() === "i")) { e.preventDefault(); toggleAssistant(); }
  });

  EMPTY_TEXT = $("#chat-empty p").textContent;
  EMPTY_HEAD = $("#chat-empty h2").textContent;
  loadMindHead();
  const status = await api("/api/status").catch(() => null);
  if (status) {
    // Load each thread knowing the server's sessions, so a stale chat isn't shown as live.
    serverSessions = status.assistant.threads || {};
    threads.clear();
    // Shown, never saved: the conversation kept for this thread is still there once Claude Code is found.
    if (!status.assistant.available)
      chat.entries.push({ role: "assistant", transient: true, parts: [{ kind: "error", message: "The `claude` CLI was not found on PATH. Install Claude Code to use the assistant." }] });
    dropOtherPending(status.assistant.busy ? status.assistant.thread : null); // (one that ended while the page was away is over)
    if (status.assistant.busy) {
      busyThread = status.assistant.thread;
      setBusy(true);
      // Still answering the message this page sent before it was reloaded: let the rest of that reply land in it.
      const t = thread(status.assistant.thread || "main"), last = t.entries[t.entries.length - 1];
      if (last?.role === "assistant" && !last.compact && last.meta !== "Stopped") {
        delete last.meta;
        last.pending = !last.parts.length;
        last.resumed = true;
        if (isAg(status.assistant.thread)) last.live = true; // (still not ended: thread() marked it, and took the mark off)
        t.current = last;
      }
    }
  }
  persist();
  renderModeChip();
  renderChat();
  updateContextChip();
}
