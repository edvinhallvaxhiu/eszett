// The assistant panel: a headless Claude Code conversation that sees the page the learner is on.
// Pages describe themselves through pageContext (core.js); the server turns that into an
// <app-context> block and sends only what changed since the last message.
import { $, api, esc, store, ICONS, renderMarkdown, toast, pageContext, go, modKey, hydrateIcons, nextFrame, modal, confirmDialog, refreshBadges, render } from "./core.js";
import { isTeacherMode, agThread, leaveTeacherMode, noteOpened, noteReported } from "./teacher-mode.js";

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
      Object.assign(t, isAg(key) ? { session: serverSessions[key] } : { entries: [], session: null, roleplay: null });
    // A reply still coming in when the page was left isn't waited for here any more (initAssistant takes it up
    // again if the server is still answering it); otherwise it would say "Thinking…" for good.
    for (const e of t.entries) if (e.pending) { e.pending = false; if (!e.parts?.length && !e.meta) e.meta = "Interrupted"; }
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
  if (isAg(key)) entries = entries.slice(-AG_KEEP);
  store.set("chat.t." + key, { entries, session: t.session, roleplay: t.roleplay, ...(t.lastTurn ? { lastTurn: t.lastTurn } : {}) });
};

/** Show the conversation of `key` (the page decides: a Playground session has its own; in Teacher mode, the teacher's). */
function showThread(key) {
  if (key === shown) return;
  shown = key;
  pinnedEntry = null;
  renderModeChip();
  renderEarlier();
  renderChat();
  const box = $("#chat");
  box.scrollTop = box.scrollHeight;
  renderWho(); renderBusyNote();
  if (document.documentElement.dataset.app === "language")
    $("#prompt").placeholder = key.startsWith("pg:") ? "Ask your Playground teacher…" : isAg(key) ? "Write to your teacher…" : "Ask your German teacher…";
  $("#chat-empty h2").textContent = isAg(key) ? "Tandem" : EMPTY_HEAD;
  $("#chat-empty p").textContent = key.startsWith("pg:") ? "Your Playground teacher. It builds the cards on the canvas one at a time and adapts to how you do. Ask for anything: more listening, an exam part, a topic you like."
    : isAg(key) ? "Your teacher takes you through the course in one long conversation. It opens each step beside the chat, sees how it goes, and moves on once you've mastered it."
    : EMPTY_TEXT;
  if (isAg(key)) checkEarlier(key);
}
/** A Playground session was deleted: so is its conversation (the server drops its session too). The panel goes back
    to the learner's German teacher. */
export function dropThread(key) {
  threads.delete(key);
  store.set("chat.t." + key, null);
  if (shown === key) showThread(homeThread());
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
    a function, called when the message goes (so what it says, like the time, is as of then). */
const queued = [];
export function tell(text, key = shown, origin = "canvas") {
  if (chat.busy) { queued.push({ text, key, origin }); return; }
  if (key !== shown) return;
  send(typeof text === "function" ? text() : text, origin);
}
/** The assistant is free again (an answer ended, or the conversation was reset): the next queued message goes, in
    order. One for a conversation no longer on screen is dropped, and the one after it goes instead; if the assistant
    got busy meanwhile, the queue waits, as it was, for the next answer to end. */
function sendQueued() {
  if (!queued.length) return;
  setTimeout(() => {
    while (queued.length && !chat.busy) {
      const q = queued.shift();
      if (q.key === shown) return send(typeof q.text === "function" ? q.text() : q.text, q.origin);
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

function pagePayload() {
  const ctx = pageContext.get() || noPageContext();
  const off = store.get("ctxOff", false);
  // A role-play is never a timed attempt (the course's rule): its messages aren't interview mode, nor tutor hints.
  const payload = { label: ctx.label, context: off ? null : ctx.context, timed: !!ctx.timed && !chat.roleplay };
  payload.context = tutorContext(ctx, off);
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

async function send(text, origin = null) {
  text = text.trim();
  if (!text) return;
  if (chat.busy) return toast("Wait for the current answer, or press stop");
  // The learner (or the canvas, or Teacher mode's report of their work) spoke: the app may ask for fixes again.
  const report = isAg(shown) && /^\[App\]/.test(text);
  if (origin !== "app" || report) fixTries = 0;
  if (report) window.dispatchEvent(new Event("teacher-report")); // (what the teacher opened has been reported on)
  const ending = !origin && !!chat.roleplay && text.length <= 80 && RP_END_RX.test(text);
  if (ending) { chat.roleplay = null; persist(); renderModeChip(); } // the server then says it ended: debrief now
  const { payload, ctx } = pagePayload();
  if (ending) payload.timed = false; // the message that ends a role-play is part of it
  if (clicked.length && payload.context) { payload.context.learner_clicked = clicked.join("; "); clicked = []; }
  $("#as-undo")?.remove();
  busyThread = shown;
  markPending(shown);
  chat.sentHere = true; // only the tab that sent the message applies Playground blocks
  setBusy(true);
  try {
    askedIn = shown;
    await api("/api/assistant/send", { text, page: payload, model: $("#model").value, thread: shown, session: chat.session, origin });
    if (chat.roleplay?.start) { chat.roleplay.start = false; persist(); }
  } catch (e) {
    setBusy(false);
    // it never went: what they wrote is back in the box
    clearPending(shown);
    const prompt = $("#prompt");
    if (!origin && !prompt.value.trim()) { prompt.value = text; prompt.dispatchEvent(new Event("input")); }
    chat.entries.push({ role: "assistant", parts: [{ kind: "error", message: e.message }] });
    renderChat();
  }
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
      t.entries.push({ role: "user", origin: data.origin, text: data.text, context: data.context, gone: data.gone, kind: data.kind, contextBlock: data.contextBlock, roleplay: data.roleplay });
      if (here && !quiet) pinnedEntry = t.entries[t.entries.length - 1];
      t.current = { role: "assistant", parts: [], pending: true };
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
    case "assistant.compacted":
      if (cur?.compact) cur.compact = { done: true, before: data.before, after: data.after };
      break;
    case "assistant.init":
      t.session = data.session;
      if (data.model) t.model = data.model;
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
    case "assistant.tool":
      if (cur) { cur.pending = false; cur.parts.push({ kind: "tool", id: data.id, name: data.name, input: data.input, done: false }); }
      break;
    case "assistant.tool_result":
      if (cur) { const t = cur.parts.find((p) => p.kind === "tool" && p.id === data.id); if (t) { t.done = true; t.isError = data.isError; } cur.pending = true; }
      break;
    case "assistant.error":
      (cur || t.entries[t.entries.length - 1] || { parts: [] }).parts?.push({ kind: "error", message: data.message, retry: true });
      break;
    case "assistant.done":
      if (cur) {
        cur.pending = false;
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
        if (sent && !data.stopped && !data.isError) { applyMind(cur, key); applyPlayground(cur, key); }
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
      sendQueued();
      break;
    case "assistant.reset":
      if (here) pinnedEntry = null;
      clearPending(key); t.lastTurn = null;
      t.entries = [];
      t.session = null;
      t.current = null;
      t.roleplay = null;
      streaming.clear();
      setBusy(false);
      sendQueued();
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
  if (isAg(key)) return applyTeacher(entry, key);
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

/* ================= Teacher mode's blocks =================
   The teacher ("ag:…", language/app/agentic.py AG_PROMPT) drives the app with ```show, ```card, ```done and ```plan
   blocks (and ```mind, as everywhere). They are applied in the order written when its reply ends, in the tab that sent
   the message; in the chat each becomes one quiet line in its place (entry.agLines). What the app refuses goes back to
   the teacher through the fix loop, with why. */
const AG_RX = /```(show|card|done|plan)[ \t]*\n([\s\S]*?)\n```[ \t]*(?=\n|$)/g;
const AG_OPEN_RX = /```(show|card|done|plan)[ \t]*\n[\s\S]*$/;
// The pages the teacher may open (AG_PROMPT's list): Today, a unit and its steps, a grammar rule and its practice, the
// cheat sheets, Review, Vocabulary, Speak, Write, Listen & read, a mixed review, a level test.
const SHOW_OK = [
  /^#\/de$/,
  /^#\/de\/unit\/[a-z0-9-]+(?:\/(?:words|grammar|read|sounds|speak|write|check|testout))?$/,
  /^#\/de\/grammar\/sheets\/[a-z0-9-]+$/,
  /^#\/de\/grammar\/(?!sheets\/|cards\/)[a-z0-9-]+\/[a-z0-9-]+(?:\/practice)?$/,
  /^#\/de\/(?:review|vocab|speak|write|input)$/,
  /^#\/de\/mix\/[a-z0-9-]+$/,
  /^#\/de\/level\/(?:A1|A2|B1|B2|C1)$/,
];
const SECTION_NAME = { words: "Words", grammar: "Grammar", read: "Reading", speak: "Speaking", write: "Writing", check: "The Check" };
const sectionList = (ks) => { const n = ks.map((k) => SECTION_NAME[k] || k); return (n.length > 1 ? n.slice(0, -1).join(", ") + " and " + n[n.length - 1].replace(/^The/, "the") : n[0] || ""); };
const hrefLabel = (href) => href.replace(/^#\/de\/?/, "").split("/").filter(Boolean).join(" · ") || "Today";

/** Wait for the page at href to be on screen (it has set its context, or failed): its error, or "". */
async function pageSettled(href) {
  const t0 = Date.now();
  await new Promise((r) => setTimeout(r, 80)); // (the hash change renders on the next task: the old page's context goes first)
  while (Date.now() - t0 < 8000) {
    const err = $("#view .empty-state h2")?.textContent;
    if (location.hash === href && (pageContext.get() || err === "Couldn't load this page" || err === "Not found")) break;
    await new Promise((r) => setTimeout(r, 100));
  }
  const err = $("#view .empty-state h2")?.textContent;
  return err === "Couldn't load this page" || err === "Not found" ? ($("#view .empty-state p")?.textContent || err).trim() : "";
}

/** One block -> its line {kind, text, href?, bad?, why?} (why: what the teacher is told). */
async function applyAgBlock(b, state) {
  let o = null;
  try { o = JSON.parse(b.body); } catch {}
  if (b.kind === "show") {
    if (!o || typeof o !== "object") return { kind: b.kind, bad: true, text: "A page wasn't opened", why: "the block isn't valid JSON: {\"href\": \"#/de/...\"}" };
    let href = String(o.href || "").trim();
    if (/^\/?de(\/|$)/.test(href)) href = "#" + (href.startsWith("/") ? "" : "/") + href;
    if (state.shows++) return { kind: b.kind, bad: true, text: "Only one page opens at a time", why: `one show per reply: ${href} wasn't opened (the first one was)` };
    if (!SHOW_OK.some((rx) => rx.test(href))) return { kind: b.kind, bad: true, text: "A page wasn't opened", why: `${href || "(no href)"} isn't one of the pages you may open` };
    if (pageContext.get()?.examMode) return { kind: b.kind, bad: true, text: "A page wasn't opened during a test", why: "a test is running in the pane: wait for its report" };
    noteOpened(href, hrefLabel(href)); // (before the route changes: the teacher moving on isn't the learner leaving)
    go(href);
    const err = await pageSettled(href);
    if (err) { noteReported(); return { kind: b.kind, bad: true, text: "The page didn't open", href, why: `${href} didn't load: ${err}` }; }
    const label = (location.hash === href && pageContext.get()?.label || hrefLabel(href)).replace(/^Deutsch · /, "");
    return { kind: b.kind, text: `Opened: ${label}`, href };
  }
  if (b.kind === "card") {
    try {
      const r = await api("/api/de/ag/card", { spec: b.body });
      const href = `#/de/playground/${r.sid}`;
      noteOpened(href, "your teacher's card");
      go(href);
      return { kind: b.kind, text: `Card ${r.card.n} on the canvas: ${r.card.spec?.title || r.card.spec?.type || ""}`, href };
    } catch (e) { return { kind: b.kind, bad: true, text: `Card not placed: ${e.message}`, why: e.message }; }
  }
  if (!o || typeof o !== "object") return { kind: b.kind, bad: true, text: `The ${b.kind} block wasn't applied`, why: `the ${b.kind} block isn't valid JSON` };
  if (b.kind === "done") {
    try {
      const r = await api("/api/de/ag/done", { unit: o.unit, ...(o.sections ? { sections: o.sections } : {}) });
      const parts = [];
      if (r.marked.length) parts.push(`${sectionList(r.marked)} marked done`);
      if (r.already.length && !r.marked.length) parts.push(`${sectionList(r.already)} already done`);
      if (r.unit_done && r.marked.length) parts.push("the unit is done with your teacher");
      const why = r.refused.map((x) => x.why).join(" ");
      if (why) parts.push(`Not marked: ${why}`);
      window.dispatchEvent(new CustomEvent("teacher-plan", { detail: { unit: r.unit } }));
      return { kind: b.kind, text: parts.join(" · ").replace(/^./, (c) => c.toUpperCase()), bad: !!why && !r.marked.length, why: why && `done for ${r.unit}: ${why}` };
    } catch (e) { return { kind: b.kind, bad: true, text: `Not marked: ${e.message}`, why: e.message }; }
  }
  try { // plan
    const r = await api("/api/de/ag/plan", { ops: Array.isArray(o) ? o : o.ops });
    const said = [...new Set(r.applied.map((x) => x.said).filter(Boolean))];
    const why = r.refused.map((x) => `op ${x.i + 1} (${x.op || "?"}): ${x.why}`).join(" ");
    window.dispatchEvent(new CustomEvent("teacher-plan", { detail: {} }));
    return { kind: b.kind, text: [said.join(" · "), r.refused.length ? `${r.refused.length === 1 ? "One change" : `${r.refused.length} changes`} not saved` : ""].filter(Boolean).join(" · "),
      bad: !said.length, why };
  } catch (e) { return { kind: b.kind, bad: true, text: "Not saved", why: e.message }; }
}

async function applyTeacher(entry, key) {
  const text = entry.parts.filter((p) => p.kind === "text").map((p) => p.text).join("\n");
  const blocks = [...text.matchAll(AG_RX)].map((m) => ({ kind: m[1], body: m[2] }));
  const unclosed = AG_OPEN_RX.test(text.replace(AG_RX, ""));
  if (!blocks.length && !unclosed) return;
  const lines = [], refused = [], state = { shows: 0 };
  for (const b of blocks) {
    let line;
    try { line = await applyAgBlock(b, state); } catch (e) { line = { kind: b.kind, bad: true, text: `The ${b.kind} block wasn't applied`, why: e.message }; }
    lines.push(line);
    entry.agLines = [...lines]; // (each line shows as soon as its block is applied)
    saveEntry(entry);
    if (line.why) refused.push(`${b.kind}: ${line.why}`);
  }
  if (unclosed) refused.push("a block isn't closed: end it with ``` on a line of its own");
  entry.agLines = lines;
  saveEntry(entry);
  if (refused.length && fixTries < 2 && key === shown) {
    fixTries++;
    setTimeout(() => tell(`[From the app, not the learner] Some blocks from your last reply weren't applied:\n${refused.map((e) => "- " + e).join("\n")}\n`
      + "Fix what can be fixed in one short reply, sending only the corrected blocks. A section that isn't ready stays open: don't send it again.", key, "app"), 300);
  }
}
const AG_LINE_ICON = { show: "arrowRight", card: "wand", done: "check", plan: "calendar" };
/** The quiet lines in place of a reply's blocks (renderEntry's slots). */
function mountAgLines(md, entry) {
  md.querySelectorAll("[data-ag-line]").forEach((slot) => {
    const line = entry.agLines?.[+slot.dataset.agLine];
    if (!line?.text) return slot.remove();
    const el = document.createElement(line.href && !line.bad ? "a" : "div");
    el.className = "tm-line" + (line.bad ? " bad" : "");
    if (line.href && !line.bad) el.href = line.href;
    el.innerHTML = `${ICONS[line.bad ? "alert" : AG_LINE_ICON[line.kind]] || ""}<span>${esc(line.text)}</span>`;
    slot.replaceWith(el);
  });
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
  else first = first.replace(/^The learner left /, "You left ").replace(/\.$/, "");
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
  try { e.total = (await api("/api/de/ag/chat?limit=1")).total; } catch { return; }
  e.more = e.total > localTurns(thread(key));
  if (key === shown) renderEarlier();
}
async function loadEarlier(key) {
  const e = earlierOf(key);
  if (e.busy) return;
  e.busy = true;
  renderEarlier();
  try {
    if (e.before == null) {
      // Where this browser's entries start in the log: at its U-th message from the end (every message the browser
      // shows went through the server's log first).
      const U = thread(key).entries.filter((x) => x.role === "user").length;
      let before = null, seen = 0, at = null;
      for (;;) {
        const page = await api(`/api/de/ag/chat?limit=200${before != null ? `&before=${before}` : ""}`);
        if (!U) { at = page.total; break; }
        for (let i = page.turns.length - 1; i >= 0 && at == null; i--) if (page.turns[i].role === "user" && ++seen === U) at = page.turns[i].n;
        if (at != null || !page.more || !page.turns.length) break;
        before = page.turns[0].n;
      }
      e.before = at ?? 0;
    }
    if (e.before > 0) {
      const page = await api(`/api/de/ag/chat?before=${e.before}&limit=50`);
      e.turns = [...page.turns, ...e.turns];
      e.before = page.turns[0]?.n ?? 0;
      e.more = page.more;
    } else e.more = false;
  } catch (err) { toast(err.message); }
  e.busy = false;
  if (key !== shown) return;
  // (what's added goes above what is on screen: the reading place stays where it was)
  const box = $("#chat"), h = box.scrollHeight;
  renderEarlier();
  box.scrollTop += box.scrollHeight - h;
}
function renderEarlier() {
  let box = $("#chat-earlier");
  if (!box) {
    box = document.createElement("div");
    box.id = "chat-earlier";
    $("#chat-empty").after(box);
  }
  box.replaceChildren();
  if (!isAg(shown)) return;
  const e = earlierOf(shown);
  if (e.more || e.busy) {
    const b = document.createElement("button");
    b.className = "btn small ghost earlier-btn";
    b.disabled = e.busy;
    b.innerHTML = `${ICONS.up}<span>${e.busy ? "Loading…" : "Earlier messages"}</span>`;
    b.onclick = () => loadEarlier(shown);
    box.append(b);
  }
  for (const t of e.turns) {
    const entry = t.role === "user" ? { role: "user", origin: t.origin, text: t.text, earlier: true }
      : { role: "assistant", parts: [{ kind: "text", text: t.text }], earlier: true };
    box.append(renderEntry(entry));
  }
  $("#chat-empty").style.display = chat.entries.length || e.turns.length ? "none" : "";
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
});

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
  if (!(key === "de" || key.startsWith("de:") || key.startsWith("pg:") || isAg(key))) return;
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
  if ((part.id || part.noted) && !part.undone) {
    const undo = document.createElement("button");
    undo.textContent = "Undo";
    undo.disabled = inFlight.has(part);
    undo.onclick = async () => {
      if (inFlight.has(part)) return;
      inFlight.add(part);
      undo.disabled = true;
      try {
        await (part.id ? api("/api/de/mind/forget", { id: part.id }) : api("/api/de/action/unnote", { type: part.type, text: part.text, since: part.at }));
        part.undone = true;
        inFlight.delete(part);
        saveEntry(entry);
      } catch (e) { inFlight.delete(part); undo.disabled = false; saveEntry(entry); toast(e.message); }
    };
    line.append(" · ", undo);
  }
  return line;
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

/** A reply's ```explainer blocks as what the chat shows: a line while being written, then a slot its frame goes in. */
function explainerSlots(text, ready) {
  let i = -1;
  return text
    .replace(EX_RX, () => { i++; return ready ? `\n<div data-ex-slot="${i}"></div>\n` : ""; })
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
    if (!card || !(entry.exSaved || []).includes(source)) return slot.remove(); // only a card that's there to open
    slot.className = "ex-chat";
    slot.innerHTML = `<span class="level-badge lv-${esc(card.level)}">${esc(card.level)}</span><b class="ex-chat-text" title="${esc(card.summary || "")}">${esc(card.title)}</b><a class="btn small ghost" href="#/de/grammar/cards/${esc(card.id)}">Open in Grammar</a>`;
  });
}

/** While it works, one line says what it's doing; once it writes, the line goes. Eszett's tutor only. */
function workingLine(entry) {
  const last = entry.parts[entry.parts.length - 1];
  if (last?.kind === "text" && last.text.trim()) return EX_DONE(last.text) ? "" : "Making an explainer…";
  if (last?.kind !== "tool") return "Thinking…";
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
      if (part.text.includes("```explainer")) dirtyEntries.add(entry); // all of it is shown: its card can play now
      continue;
    }
    // At least ~60 chars/s, and fast enough to drain any backlog in ~400ms.
    revealed.set(part, Math.min(target, shown + Math.max(dt * 0.06, (backlog * dt) / 400)));
    dirtyEntries.add(entry);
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
    .replace(/```card[ \t]*\n[\s\S]*$/, "> *Making a card…*");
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
  // Teacher mode: the app's reports are an event line; its requests to fix a block are the line below, as elsewhere.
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
    if (entry.earlier) return div; // (from the server's log: what went with it isn't kept)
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
  let agAt = 0; // (Teacher mode: the reply's blocks are numbered across its text parts, as applyTeacher numbers them)
  for (const part of entry.parts) {
    if (part.kind === "text") {
      const md = document.createElement("div");
      md.className = "md";
      const ready = !entry.pending && !streaming.has(part);
      let src = shownText(part);
      if (isAg(shown)) src = src.replace(AG_RX, () => `\n<div data-ag-line="${agAt++}"></div>\n`).replace(AG_OPEN_RX, "");
      md.innerHTML = renderMarkdown(hidePlaygroundBlocks(isTutor(shown) ? explainerSlots(src, ready) : src, entry), { codeActions: "chat" });
      mountExplainers(md, part, entry);
      if (isAg(shown)) mountAgLines(md, entry);
      div.appendChild(md);
    } else if (part.kind === "tool") {
      continue; // the working line says what it's doing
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
  if (entry.actions?.length) div.appendChild(actionRow(entry));
  const line = entry.pending || entry === chat.current ? workingLine(entry) : "";
  if (line) div.insertAdjacentHTML("beforeend", `<div class="thinking"><span class="spark">${ICONS.spark}</span>${esc(line)}</div>`);
  if (entry.meta) div.insertAdjacentHTML("beforeend", `<div class="msg-meta">${esc(entry.meta)}</div>`);
  return div;
}

/** Send the message of a reply that failed again, in its place. */
function retryReply(entry) {
  const i = chat.entries.indexOf(entry), asked = chat.entries[i - 1];
  if (chat.busy || i !== chat.entries.length - 1 || asked?.role !== "user") return;
  chat.entries.splice(i - 1, 2);
  persist();
  renderChat();
  send(asked.text, asked.origin);
}

function syncChat() {
  const box = $("#chat");
  $("#chat-empty").style.display = chat.entries.length || (isAg(shown) && earlierOf(shown).turns.length) ? "none" : "";
  const live = new Set();
  for (const entry of chat.entries) {
    let node = entryEls.get(entry);
    if (!node || dirtyEntries.has(entry)) {
      const fresh = renderEntry(entry);
      if (node && node.parentNode === box) node.replaceWith(fresh);
      node = fresh;
      entryEls.set(entry, node);
    }
    live.add(node);
    if (node.parentNode !== box) box.appendChild(node);
  }
  box.querySelectorAll(":scope > .msg").forEach((m) => { if (!live.has(m)) m.remove(); });
  dirtyEntries.clear();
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
function lastTurnLine() {
  const last = thread(shown).lastTurn;
  if (!last) return "";
  const secs = Math.round(last.ms / 1000);
  return `<div class="menu-sep"></div><div class="as-last-turn">Last reply: ${esc(last.model || "default model")} · ${secs < 60 ? `${secs} s` : `${Math.floor(secs / 60)} min ${secs % 60} s`}</div>`;
}
function setupMenu() {
  const btn = $("#as-menu-btn"), menu = $("#as-menu");
  const tick = (on) => (on ? `<span class="tick">${ICONS.check}</span>` : "");
  const paint = () => {
    const off = store.get("ctxOff", false), model = $("#model").value;
    menu.innerHTML = `<div class="menu-label">Context</div>
      <button class="menu-item" role="menuitemradio" data-ctx="on">Share what's on screen${tick(!off)}</button>
      <button class="menu-item" role="menuitemradio" data-ctx="off"><span>Don't share<small>Stops the page context only: the tutor can still read your course, progress and memories</small></span>${tick(off)}</button>
      <div class="menu-sep"></div><div class="menu-label">Conversation</div>
      <button class="menu-item" data-compact ${chat.busy || !chat.session ? "disabled" : ""}><span>Compact now<small>Summarise it to free up context</small></span></button>
      <div class="menu-sep"></div><div class="menu-label">Model</div>
      ${MODELS.map(([v, name, note]) => `<button class="menu-item" role="menuitemradio" data-model="${v}"><span>${name}${note ? `<small>${note}</small>` : ""}</span>${tick(model === v)}</button>`).join("")}${lastTurnLine()}`;
  };
  const close = () => { menu.hidden = true; btn.setAttribute("aria-expanded", "false"); document.removeEventListener("mousedown", outside); document.removeEventListener("keydown", onKey); };
  const outside = (e) => { if (!menu.contains(e.target) && !btn.contains(e.target)) close(); };
  const onKey = (e) => { if (e.key === "Escape") { close(); btn.focus(); } };
  btn.onclick = () => {
    if (!menu.hidden) return close();
    paint(); menu.hidden = false; btn.setAttribute("aria-expanded", "true");
    document.addEventListener("mousedown", outside);
    document.addEventListener("keydown", onKey);
  };
  menu.onclick = (e) => {
    const item = e.target.closest(".menu-item");
    if (!item) return;
    if (item.dataset.ctx) { store.set("ctxOff", item.dataset.ctx === "off"); updateContextChip(); }
    if (item.dataset.model !== undefined) { $("#model").value = item.dataset.model; store.set("model", item.dataset.model); }
    if (item.hasAttribute("data-compact")) api("/api/assistant/compact", { thread: shown, session: chat.session }).catch((e) => toast(e.message));
    close();
  };
}

export function updateContextChip() {
  const ctx = pageContext.get();
  // The one place that decides the conversation on screen: Teacher mode's whatever the page, else the page's own.
  showThread(isTeacherMode() ? agThread() : ctx?.thread || homeThread());
  const off = store.get("ctxOff", false);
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
  const items = ctx?.examMode ? [] : ctx?.suggestions || [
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
  $("#send").addEventListener("click", async (e) => { if (chat.busy) { e.preventDefault(); if (await mayStop()) api("/api/assistant/stop", {}); } });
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
        t.current = last;
      }
    }
  }
  persist();
  renderModeChip();
  renderChat();
  updateContextChip();
}
