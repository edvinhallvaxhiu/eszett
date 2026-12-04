// Deutsch · saying a known sentence aloud: one microphone for a page of sentences, and the check of what Whisper heard
// against what was to be said. Words only: capitals, punctuation and spelling are Whisper's writing, not the learner's,
// and Whisper can't judge a sound, so nothing here marks pronunciation.
import { norm, diffWords, stopSpeaking } from "./common.js";
import { Mic, hear } from "./mic.js";

const NUMBERS = ["null", "eins", "zwei", "drei", "vier", "fünf", "sechs", "sieben", "acht", "neun", "zehn", "elf", "zwölf"];
/** A sentence as it is compared: lower case, no punctuation, ß as ss, 0-12 as words (Whisper writes "3" for "drei"). */
export const sayKey = (t) => norm(t).toLowerCase().replace(/ß/g, "ss").replace(/[–—-]/g, " ").replace(/[^\p{L}\p{N}\s]/gu, "")
  .replace(/\b\d{1,2}\b/g, (d) => NUMBERS[+d] ?? d).replace(/\s+/g, " ").trim();

const NUMWORD = /^(?:eins?|zwei|zwan|drei|vier|fünf|sechs?|sieben|sieb|acht|neun|zehn|elf|zwölf|ssig|zig|hundert|tausend|und)+$/;
const numWord = (w) => NUMWORD.test(w) && w !== "und" && w !== "ein" && !NUMBERS.includes(w);
/** Two words of two keys: the same word, or a number above twelve once in figures and once in words (Whisper writes
    "38" or "achtunddreißig" as it likes, so which number it was isn't checked). */
const ONE = /^eine?[mnrs]?$/; // "1 Uhr" is said "ein Uhr", "1 Kind" "ein Kind": the figure 1 (written "eins" in a key) is any of them
const same = (a, b) => a === b || (/^\d+$/.test(a) && numWord(b)) || (/^\d+$/.test(b) && numWord(a))
  || (a === "eins" && ONE.test(b)) || (b === "eins" && ONE.test(a));
const keyWords = (t) => sayKey(t).split(" ").filter(Boolean);

/** Whisper stuck in a loop writes one sentence again and again: each run of the same sentence, once. */
export function collapseRepeats(text) {
  const parts = String(text || "").match(/[^.!?…]+[.!?…]*\s*/g) || [];
  const out = [];
  for (const p of parts) if (!out.length || sayKey(out[out.length - 1]) !== sayKey(p) || !sayKey(p)) out.push(p);
  return out.join("").trim();
}

/** The words of `target` found in `heard`, in order (longest common subsequence), as a share of the target's. */
function share(heard, target) {
  const a = keyWords(heard), b = keyWords(target);
  if (!b.length) return 0;
  const L = Array.from({ length: a.length + 1 }, () => new Array(b.length + 1).fill(0));
  for (let i = a.length - 1; i >= 0; i--) for (let j = b.length - 1; j >= 0; j--)
    L[i][j] = same(a[i], b[j]) ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  return L[0][0] / Math.max(a.length, b.length);
}

/** What was heard against the sentence(s) it could be: {ok, exact, share, target, html}. ok: the same words, or (a
    sentence of 6 words or more) all but about one in seven of them, since Whisper mishears a short word now and then.
    target: the closest of `targets`; html: the words heard, marked against it (for when it isn't ok). */
export function spokenMatch(heard, targets, { loose = 0.85 } = {}) {
  const list = (Array.isArray(targets) ? targets : [targets]).filter((t) => sayKey(t));
  let best = { ok: false, exact: false, share: 0, target: list[0] || "" };
  for (const t of list) {
    const h = keyWords(heard), w = keyWords(t);
    const exact = h.length === w.length && h.every((x, i) => same(x, w[i])), s = exact ? 1 : share(heard, t);
    const ok = exact || (w.length >= 6 && s >= loose);
    if (s > best.share || (ok && !best.ok)) best = { ok, exact, share: s, target: t };
  }
  return { ...best, html: heard.trim() && best.target ? diffWords(heard, best.target) : "" };
}

const reEscape = (c) => c.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
/** An open phrase ("Mir tut … weh. / Mir tun … weh.") completed aloud: its fixed words in order, and at least one word
    in each gap. {ok, filled}: filled is what stood in the gaps. */
export function frameMatch(heard, frame) {
  const said = sayKey(heard);
  for (const alt of String(frame || "").split(" / ")) {
    if (!alt.includes("…")) continue;
    const parts = alt.split("…").map(sayKey);
    const re = new RegExp("^" + parts.map(reEscape).join(" ?(\\S.*?) ?") + "$", "u");
    const m = said.match(re);
    if (m) return { ok: true, filled: m.slice(1).map((x) => x.trim()) };
  }
  return { ok: false, filled: [] };
}

/** How a take went: {secs, words, wpm, pauses, longest}. secs: from the first sound to the last; pauses: silences of
    0.7 s or more inside it; longest: the longest of them, in seconds. pcm: 16 kHz mono Int16Array. */
export function speechStats(pcm, text) {
  const RATE = 16000, FRAME = 480; // 30 ms
  const rms = [];
  for (let i = 0; i + FRAME <= pcm.length; i += FRAME) {
    let s = 0;
    for (let k = i; k < i + FRAME; k++) s += pcm[k] * pcm[k];
    rms.push(Math.sqrt(s / FRAME) / 32768);
  }
  const sorted = [...rms].sort((x, y) => x - y);
  const floor = Math.max(0.006, (sorted[Math.floor(sorted.length * 0.9)] || 0) * 0.12); // loud is relative to the take's own voice
  const loud = rms.map((v) => v > floor);
  const first = loud.indexOf(true), last = loud.lastIndexOf(true);
  const words = String(text || "").trim().split(/\s+/).filter((w) => /\p{L}|\p{N}/u.test(w)).length;
  if (first < 0) return { secs: 0, words, wpm: 0, pauses: 0, longest: 0 };
  let pauses = 0, longest = 0, run = 0;
  for (let i = first; i <= last; i++) {
    if (loud[i]) { if (run * FRAME / RATE >= 0.7) { pauses++; longest = Math.max(longest, run * FRAME / RATE); } run = 0; } else run++;
  }
  const secs = (last - first + 1) * FRAME / RATE;
  return { secs: Math.round(secs * 10) / 10, words, wpm: secs >= 2 ? Math.round(words / (secs / 60)) : 0, pauses, longest: Math.round(longest * 10) / 10 };
}

/** One microphone for a page of things to say: a take at a time. */
export class SayMic {
  constructor() { this.mic = null; this.live = null; }
  /** The key of the take being recorded now, or null. */
  get recording() { return this.live?.key ?? null; }
  /** Record one take for `key` and hear it: {text, secs, pcm}, or null when nothing was said or the take was dropped
      (another one began, cancel(), close()). Called again with the key that is recording, it ends that take (as its
      Stop button does) and returns undefined. onState("rec" | "hearing" | "idle") follows the take; onLevel(0-1) is the
      voice level while it records. plain: false for free speech (no known sentence to hear it against). Throws when there is no microphone, or Whisper isn't set up (the message says so). */
  async take(key, { context = "", silenceMs = 1000, maxSecs = 8, plain = true, onState = () => {}, onLevel = null } = {}) {
    if (this.live && this.live.key === key) { this.mic?.stopRecording(); return undefined; }
    this.cancel();
    const live = (this.live = { key, onState, onLevel });
    try {
      if (!this.mic) {
        const mic = new Mic({ onLevel: (v) => this.live?.onLevel?.(v) });
        await mic.open();
        if (this.closed || this.mic) { // closed meanwhile, or another take opened one first: this one isn't needed
          mic.close();
          if (this.closed) return null;
        } else this.mic = mic;
      }
    } catch (e) { if (this.live === live) this.live = null; throw e; }
    if (this.live !== live) return null; // dropped while the microphone opened
    stopSpeaking();
    onState("rec");
    const got = await this.mic.record({ silenceMs, maxSecs });
    if (this.live !== live) return null; // dropped: cancel() has said "idle"
    this.live = null;
    if (!got) { onState("idle"); return null; }
    onState("hearing");
    try {
      const { text } = await hear(got.pcm, "de", { plain, context }); // plain: a known sentence; false: free speech (a short talk)
      return { text: collapseRepeats(text), secs: got.secs, pcm: got.pcm };
    } finally { onState("idle"); }
  }
  /** End the take being recorded: it is heard as it stands. */
  stop() { this.mic?.stopRecording(); }
  /** Drop the take being recorded. */
  cancel() {
    const live = this.live;
    this.live = null;
    if (live) { this.mic?.cancelRecording(); live.onState("idle"); }
  }
  /** Let go of the microphone (leaving the page). */
  close() { this.closed = true; this.cancel(); this.mic?.close(); this.mic = null; }
}
