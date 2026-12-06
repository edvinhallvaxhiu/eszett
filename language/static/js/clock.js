// The study clock: the stretches of time the learner is engaged on a Deutsch page, reported to the server, which counts
// each second once however many windows report it (deutsch.py add_spans, studytime.py).
//
// Engaged, checked every second:
// - media: audio playing (checks, e.g. common.js speaking()), the mic recording: counts even with the window hidden or
//   covered;
// - a voice conversation or an exam's audio (busyStudying): while there's speech, a reply, audio or input at least
//   every CONVO_IDLE seconds, hidden or not (a conversation left open stops counting);
// - waiting: a Claude job, a transcription, the assistant writing a reply asked here; then a reading allowance for what
//   came back (about 4 words a second, at most 3 minutes): counts while the window is visible;
// - input: a key, click, wheel, typing, focus, the pointer moving over the focused window, an explainer card's own
//   input (explainer-frame.js), within the page kind's idle window (IDLE) while the window has focus, and for 30 s after
//   the last input once another app has it (hovering over a window in the background isn't studying). Loading the page,
//   or coming back to its window, isn't input.
// The kind is the page's (studyKind), else the route's (ROUTE_KIND), so a page that sets none never inherits a stale one;
// on a dashboard, talking with the assistant (typing or clicking in it, its reply being written or read) is "study".
import { apiHeaders, onPark } from "/js/core.js";

const IDLE = { review: 300, write: 300, speak: 180, input: 180, study: 180, browse: 60 }; // seconds after the last input
const UNFOCUSED = 30; // seconds after the last input, once the window has lost focus
const FLUSH_MS = 15000;
const READ_WPS = 4, READ_MAX = 180;
const CONVO_IDLE = 120; // seconds: a conversation with no speech, reply, audio or input this long stops counting
// The route's kind when the page sets none (#/de, then the path). Today, Progress, Settings, the course map, Mind and the
// card and drill lists are "browse": shown, not learning (a skill's lobby counts as that skill: its page sets it).
const ROUTE_KIND = [
  [/^#\/de\/?$/, "browse"], [/^#\/de\/(progress|settings|path|mind)(\/|\?|$)/, "browse"], [/^#\/de\/review\/cards/, "browse"],
  [/^#\/de\/drills\/?$/, "browse"], [/^#\/de\/review/, "review"], [/^#\/de\/speak/, "speak"], [/^#\/de\/write/, "write"],
  [/^#\/de\/input/, "input"],
];
export const routeKind = (hash) => (ROUTE_KIND.find(([rx]) => rx.test(hash)) || [null, "study"])[1];

let set = { hash: null, kind: "study" };
/** This page's kind of study (until the route changes). */
export function studyKind(k) { set = { hash: location.hash, kind: k }; }
export const currentKind = () => (set.hash === location.hash ? set.kind : routeKind(location.hash));
// (a page that goes to sleep behind another of Tandem's cards keeps its kind for when it comes forward, at its address
// then; the page in front gets its own back after a page that loaded too late set another)
onPark({ save: () => ({ ...set }), put: (s, waking) => { if (s) set = waking ? { hash: location.hash, kind: s.kind } : s; } });

let lastActive = 0, lastAssist = 0; // (lastAssist: input inside the assistant panel)
/** The learner did something (an explainer card's frame, the mic hearing speech). */
export function markActive() { lastActive = Date.now(); }
const onInput = (e) => {
  lastActive = Date.now();
  if (e?.target?.closest?.("#assistant")) lastAssist = lastActive;
};
["keydown", "pointerdown", "wheel", "input", "touchstart"].forEach((t) => window.addEventListener(t, onInput, { passive: true, capture: true }));
window.addEventListener("pointermove", (e) => { if (document.hasFocus()) onInput(e); }, { passive: true, capture: true });

const holds = { media: new Set(), wait: new Set() };
/** Something engaging runs until the returned function is called: "media" (audio, the mic: counts while hidden too) or
    "wait" (Claude, a transcription: while the window is visible). */
export function hold(type = "wait", maxMs = type === "wait" ? 600000 : 0) {
  const token = {};
  holds[type].add(token);
  const release = () => { holds[type].delete(token); clearTimeout(timer); };
  const timer = maxMs ? setTimeout(release, maxMs) : 0; // (a wait that never ends stops counting after 10 minutes)
  return release;
}
const checks = [];
/** fn() true while media plays (checked every second). */
export function mediaCheck(fn) { checks.push(fn); }
let readUntil = 0;
/** Time to read what just came back: `words` words. */
export function reading(words) {
  const secs = Math.min(READ_MAX, Math.max(3, (+words || 0) / READ_WPS));
  readUntil = Math.max(readUntil, Date.now() + secs * 1000);
}
/** How many words a job's result holds (its strings, as far down as they go). */
export function wordsIn(x, depth = 0) {
  if (typeof x === "string") return x.split(/\s+/).filter(Boolean).length;
  if (!x || typeof x !== "object" || depth > 4) return 0;
  return Object.values(x).reduce((a, v) => a + wordsIn(v, depth + 1), 0);
}

let convo = false, lastMedia = 0;
/** A voice conversation or an exam's audio runs (on) or stopped (off): counts, hidden or not, while something happens
    (speech, a reply, audio, input) at least every CONVO_IDLE seconds. */
export function busyStudying(on) {
  convo = !!on;
  if (convo) lastMedia = Date.now();
}
const mediaOn = () => holds.media.size > 0 || checks.some((fn) => { try { return fn(); } catch { return false; } });
const convoLive = (now) => convo && (now - Math.max(lastActive, lastMedia)) / 1000 < CONVO_IDLE;

// The assistant (/js/assistant.js) says when it's writing a reply this window asked for, and when it's done.
// (a reply whose end never arrives, the server dying mid-stream, stops counting after a wait's 10 minutes)
const ASSIST_MAX = 600000;
let assistantHere = false, assistUntil = 0, assistSince = 0;
window.addEventListener("assistant-busy", (e) => {
  const on = !!(e.detail?.busy && e.detail?.here);
  if (on && !assistantHere) assistSince = Date.now();
  assistantHere = on;
});
const assisting = (now) => assistantHere && now - assistSince < ASSIST_MAX;
window.addEventListener("assistant-reply", (e) => { if (e.detail?.here) { reading(e.detail.words); assistUntil = readUntil; } });
/** The kind this second counts as: the page's, except that the assistant on a dashboard is study. */
function kindAt(now) {
  const k = currentKind();
  if (k !== "browse") return k;
  return assisting(now) || now < assistUntil || (now - lastAssist) / 1000 < IDLE.study ? "study" : k;
}

function engaged(now) {
  if (!location.hash.startsWith("#/de")) return false;
  if (mediaOn()) { lastMedia = now; return true; }
  if (convoLive(now)) return true;
  if (document.hidden) return false;
  if (holds.wait.size || assisting(now) || now < readUntil) return true;
  const idle = (now - lastActive) / 1000, limit = IDLE[kindAt(now)] ?? 180;
  return idle < (document.hasFocus() ? limit : Math.min(UNFOCUSED, limit));
}

/* ---------- accrual: 1 s beats into stretches [start, end, kind] (epoch seconds) ---------- */
let spans = [], cur = null, lastBeat = Date.now(), engagedMs = 0;
/** The seconds this window has counted as engaged since it loaded: a page takes it at the start of something and again
    at its end, and the difference is the time the learner was actually at it (what Tandem's reports say, never the
    time a page merely stood open). */
export const activeSecs = () => engagedMs / 1000;
function beat() {
  const now = Date.now();
  // (a beat late by more than a few seconds: the machine slept or the timer was throttled; only media may claim more)
  const media = holds.media.size > 0 || convoLive(now);
  const dt = Math.min(now - lastBeat, media ? 65000 : 5000);
  lastBeat = now;
  if (dt <= 0 || !engaged(now)) { cur = null; return; }
  engagedMs += dt;
  const kind = kindAt(now), s = (now - dt) / 1000, e = now / 1000;
  if (cur && cur[2] === kind && s - cur[1] < 1.5) cur[1] = e;
  else { cur = [s, e, kind]; spans.push(cur); }
}
setInterval(beat, 1000);

/* ---------- transport: every 15 s, and when the page is hidden or left; kept and sent again when it fails ---------- */
let sending = false;
function flush(leaving = false) {
  if (!spans.length || (sending && !leaving) || !apiHeaders["X-Profile"]) return; // (no learner chosen yet: kept for theirs)
  const out = spans.map((s) => [+s[0].toFixed(2), +s[1].toFixed(2), s[2]]);
  const taken = spans;
  spans = []; cur = null; // (the next beat starts a new stretch, which the server joins to this one)
  sending = true;
  fetch("/api/de/time", {
    method: "POST", keepalive: leaving, // (a report as the window closes still arrives)
    headers: { ...apiHeaders, "Content-Type": "application/json" },
    body: JSON.stringify({ spans: out, now: Date.now() / 1000 }),
  }).then((r) => {
    if (!r.ok && r.status >= 500) throw new Error(r.statusText); // (a 4xx won't get better by sending it again)
  }).catch(() => {
    spans = [...taken, ...spans].slice(-2000); // the server restarting, the app relaunching: try again next time
  }).finally(() => { sending = false; });
}
setInterval(flush, FLUSH_MS);
window.addEventListener("pagehide", () => { beat(); flush(true); });
document.addEventListener("visibilitychange", () => { if (document.hidden) { beat(); flush(true); } });
