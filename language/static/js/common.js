// The Deutsch hub's shared pieces: its API, Claude jobs, checking typed German, the German voice, the exercise
// renderer (grammar, checks, practice, comprehension questions) and the study-time clock.
import { $, $$, api, apiHeaders, esc, ICONS, renderMarkdown, toast, store, onPark } from "/js/core.js";
import { hold, mediaCheck, reading, wordsIn, activeSecs } from "./clock.js";

export async function de(path, body) {
  try {
    return await api("/api/de/" + path, body);
  } catch (e) {
    if (/profile no longer exists/i.test(e.message)) import("./profiles.js").then((m) => m.profileGone()); // removed elsewhere
    throw e;
  }
}
// This window's learner (profiles.js): the German teacher's conversation and the browser-side preferences are theirs.
// The original learner keeps the conversation from before profiles ("de").
export const profileId = () => document.documentElement.dataset.profile || "me";
export const deThread = () => (document.documentElement.dataset.profileOriginal ? "de" : "de:" + profileId());
const own = (key) => `de.${profileId()}.${key}`;

/* ---------- server events (voice.*, de.job) ---------- */
const listeners = new Set();
document.addEventListener("server-event", (e) => { for (const fn of listeners) fn(e.detail.type, e.detail.data); });
export function onServer(fn) { listeners.add(fn); return () => listeners.delete(fn); }

/** Run a Claude job (judge, practice, write, reader, debrief…) and wait for its result. */
export async function job(path, body) {
  const release = hold("wait"); // waiting on Claude is part of the study time, and so is reading what came back
  let id;
  try { ({ job: id } = await de(path, body)); } catch (e) { release(); throw e; }
  return waitJob(id, { release });
}
/** Wait for a job already running (one a page started before the learner left it and came back). signal: stop waiting
    (the page went away); the job itself goes on. */
export function waitJob(id, { release, signal } = {}) {
  // (a page left before the wait began: nothing to wait for, and no study-time hold taken)
  if (signal?.aborted) return Promise.reject(new DOMException("Stopped waiting", "AbortError"));
  release ??= hold("wait");
  return new Promise((resolve, reject) => {
    let done = false;
    const stop = () => { done = true; off(); clearInterval(poll); release(); };
    const finish = async () => {
      if (done) return;
      const j = await de("job/" + id).catch((e) => ({ state: "error", error: e.message }));
      if (j.state === "running" || done) return;
      stop();
      if (j.state === "done") reading(wordsIn(j.result));
      j.state === "done" ? resolve(j.result) : reject(new Error(j.error || "Claude couldn't answer."));
    };
    const off = onServer((type, data) => { if (type === "de.job" && data.job === id) finish(); });
    const poll = setInterval(finish, 4000); // the event stream may reconnect in between
    signal?.addEventListener("abort", () => { if (!done) { stop(); reject(new DOMException("Stopped waiting", "AbortError")); } });
  });
}

/* ---------- checking typed German ---------- */
const QUOTES = /[„“”"‚‘’'«»]/g;
export function norm(s) {
  return String(s ?? "").replace(QUOTES, "").replace(/\.{3}/g, "…").replace(/\s+/g, " ").replace(/\s*([,.!?;:])\s*/g, "$1 ")
    .trim().replace(/[.!?;:,]+$/, "").trim();
}
const SPELLED_OUT = { ä: "ae", ö: "oe", ü: "ue", Ä: "Ae", Ö: "Oe", Ü: "Ue", ß: "ss" };
const reEscape = (c) => c.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
/** Whether a is b with any of b's ä/ö/ü/ß written ae/oe/ue/ss, each one either way (vocab.py _spelled_out). Letter by
    letter from b, so a real ue or ss beside an umlaut stays what it is ("Steuererklaerung" is "Steuererklärung"). */
const spelledOut = (a, b) => new RegExp(`^${[...b].map((c) => (SPELLED_OUT[c] ? `(?:${c}|${SPELLED_OUT[c]})` : reEscape(c))).join("")}$`, "u").test(a);
const noUmlaut = (s) => s.replace(/ä/g, "a").replace(/ö/g, "o").replace(/ü/g, "u").replace(/Ä/g, "A").replace(/Ö/g, "O").replace(/Ü/g, "U").replace(/ß/g, "ss");
const capFirst = (s) => s.charAt(0).toUpperCase() + s.slice(1);
/** The words alone: no punctuation, no "…" (which marks a gap in a phrase frame), single spaces. */
const bare = (s) => norm(s).replace(/…/g, " ").replace(/[^\p{L}\p{N}'\s-]/gu, " ").replace(/\s+/g, " ").trim();

const CASE_TAIL = /^(.*\S)\s+\+\s*(Akk|Dat|Gen)\.?(\s*\/\s*(Akk|Dat|Gen)\.?)?$/; // vocab.py CASE_TAIL
const CASE_NAME = /^(Akk|Dat|Gen)\.?$/; // vocab.py CASE_NAME
const PLACEHOLDER = /(?:^(?:mit|für)\s+)?(?<![\p{L}\p{N}_])(jdn|jdm|jds|etw)\.(?=\s|$)/gu; // vocab.py PLACEHOLDER

/** The whole answers in "a / b", which often share words (vocab.py _halves, rule for rule): "Bescheid geben / sagen" is
    Bescheid geben or Bescheid sagen (not "sagen"), "Teilzeit / Vollzeit arbeiten" is Teilzeit arbeiten or Vollzeit
    arbeiten. Spare combinations are harmless; what matters is that a fragment of a phrase alone isn't an answer. */
function halves(plain) {
  const raw = plain.split(" / ");
  if (raw.slice(1).every((p) => CASE_NAME.test(p))) return []; // "laut + Dat. / Gen.": CASE_TAIL's business
  const tails = raw.map((p) => CASE_TAIL.test(p));
  const parts = raw.map((p, i) => (tails[i] ? p.match(CASE_TAIL)[1].trim() : p.trim()));
  const words = parts.map((p) => p.split(" "));
  const longest = Math.max(...words.map((x) => x.length));
  const joined = new Set(parts.map((p) => p.replace(/ /g, ""))).size === 1; // "sodass / so dass"
  const out = parts.filter((p, i) => words[i].length === longest || joined);
  const left = words[0];
  for (const right of words.slice(1)) {
    out.push([...left.slice(0, -1), ...right].join(" ")); // the last word differs
    if (right.length > 1) {
      out.push([...left, ...right.slice(1)].join(" ")); // the first word differs
      if (/[\p{L}\p{N}_]/u.test(right[right.length - 1])) out.push([...left, right[right.length - 1]].join(" ")); // the first words differ
    }
    if (tails[0]) out.push([...left, ...right].join(" ")); // "auf Kosten + Gen. / von + Dat.": auf Kosten von
  }
  return out;
}

/** A noun written with its plural after a comma, as a dictionary does ("die Untersuchung, -en", "der Arzt, ¨-e",
    "das Kind, die Kinder", "die Milch, kein Pl.") -> {de: the noun with its article, plural: the note}, else null. Only
    after an article, so a phrase with a comma in it stays whole. (vocab.py plural_note) */
export function pluralNote(de) {
  const m = String(de || "").match(/^((?:[Dd]er|[Dd]ie|[Dd]as)\s+[^,]+?)\s*,\s*((?:[-–¨"][\p{L}¨"-]*)|–|(?:die\s+)?\p{Lu}[\p{L}-]*|(?:kein|ohne|nur)\s+\p{L}+\.?)$/u);
  return m ? { de: m[1].trim(), plural: m[2].trim() } : null;
}
/** Every form a word entry accepts when typed: the entry itself, a noun without the plural written after it
    (pluralNote), without notes in brackets ("(Pl.)", "(auf + Akk.)"),
    a note's "(auch: …)", the whole answers in "a / b" (halves), each choice of "zum/zur" inside a phrase, and
    (as vocab.py answers_for) without a closing "+ Akk./Dat./Gen." or a placeholder (jdn., jdm., jds., etw., a leading
    etwas): nobody should have to type those to show they know the phrase ("hadern mit" for "hadern mit + Dat."). */
export function answersFor(de) {
  const out = new Set([de]);
  const noun = pluralNote(de); // ("die Untersuchung, -en": the noun is the answer, its plural a note)
  if (noun) { out.add(noun.de); de = noun.de; }
  const plain = de.replace(/\s*\([^)]*\)/g, "").trim();
  out.add(plain);
  for (const m of de.matchAll(/\(auch:\s*([^)]*)\)/g)) out.add(m[1].trim());
  if (plain.includes(" / ")) halves(plain).forEach((h) => out.add(h));
  for (const base of [de, plain]) {
    const m = !base.includes(" / ") && base.match(/([\p{L}]+)\/([\p{L}]+)/u);
    if (m) { out.add(base.replace(m[0], m[1])); out.add(base.replace(m[0], m[2])); }
  }
  for (const a of [...out]) {
    const t = a.match(CASE_TAIL);
    if (t) out.add(t[1].trim());
  }
  for (const a of [...out]) {
    let short = a.replace(PLACEHOLDER, " ").replace(/\s+/g, " ").trim();
    const lead = short.match(/^(sich )?etwas (.+)$/);
    if (lead && (lead[1] || lead[2].includes(" "))) short = (lead[1] || "") + lead[2]; // (not "etwas anderes")
    if (short && short !== a) out.add(short);
  }
  return [...out].filter(Boolean);
}
/** Given and key word by word: equal, or equal once ae/oe/ue/ss are read as ä/ö/ü/ß where the key's word has them
    (so "Strasse" matches "Straße" but "muss" stays "muss" and "teuer" stays "teuer"). The first word's capital is free. */
function sameFolded(g, n) {
  const gw = capFirst(g).split(" "), nw = capFirst(n).split(" ");
  if (gw.length !== nw.length) return false;
  let folded = false;
  for (let i = 0; i < gw.length; i++) {
    if (gw[i] === nw[i]) continue;
    if (!/[äöüÄÖÜß]/.test(nw[i]) || !spelledOut(gw[i], nw[i])) return false;
    folded = true;
  }
  return folded;
}

/** The punctuation marks in s, in order, besides quotes and "…" (a gap in a phrase frame): what a slip can leave out. */
const marks = (s) => String(s ?? "").replace(QUOTES, "").replace(/\.{3}|…/g, "").replace(/[^,.!?;:]/g, "");
/** The note for a right answer: ae/oe/ue/ss for ä/ö/ü/ß, and capitals or punctuation that differ from the key's.
    These are warnings, not mistakes: the answer still passes. */
function slipNote(given, a, { folded = false, caps = false } = {}) {
  const g0 = bare(given).charAt(0), a0 = bare(a).charAt(0); // a free first capital still warns the other way: "ich…" for "Ich…"
  caps ||= g0 !== a0 && g0.toUpperCase() === a0 && a0 !== a0.toLowerCase();
  const off = [caps && "capitals", marks(given) !== marks(a) && "punctuation"].filter(Boolean);
  if (!folded && !off.length) return "";
  return [folded && "Spelled with umlauts/ß", off.length && `${folded ? "mind" : "Mind"} the ${off.join(" and ")}`].filter(Boolean).join(" · ") + `: <b>${esc(a)}</b>`;
}

/** {ok, note, closest, slip}: right when it matches an accepted answer, forgiving what doesn't change the German.
    Capitals and punctuation never fail an answer; they pass with a warning note (slip: true when that's all it is). */
export function check(given, answers) {
  const g = norm(given);
  if (!g) return { ok: false, closest: answers[0] };
  const pass = (a, how = {}) => { const note = slipNote(given, a, how); return { ok: true, closest: a, note, slip: !!note && !how.folded }; };
  for (const a of answers) {
    const n = norm(a);
    if (g === n || capFirst(g) === capFirst(n)) return pass(a);
  }
  for (const a of answers) {
    const n = norm(a);
    if (sameFolded(g, n)) return pass(a, { folded: true });
    if (g.toLowerCase() === n.toLowerCase()) return pass(a, { caps: true });
  }
  for (const a of answers) { // punctuation never decides: "dreizehn ... neunzehn", a missing comma, no "?"
    const gb = bare(g), ab = bare(a);
    if (!gb) continue;
    if (capFirst(gb) === capFirst(ab)) return pass(a);
    if (sameFolded(gb, ab)) return pass(a, { folded: true });
  }
  for (const a of answers) { // nor do capitals with it: "ich glaube dass er in berlin wohnt"
    const gb = bare(g).toLowerCase(), ab = bare(a).toLowerCase();
    if (!gb) continue;
    if (gb === ab) return pass(a, { caps: true });
    if (sameFolded(gb, ab)) return pass(a, { folded: true, caps: true });
  }
  for (const a of answers) {
    if (noUmlaut(g.toLowerCase()) === noUmlaut(norm(a).toLowerCase()))
      return { ok: false, closest: a, note: "Almost: the umlauts (ä ö ü) or ß change the word here." };
  }
  return { ok: false, closest: answers[0] };
}

/** A word-by-word comparison of an answer with the right one, for sentences. */
export function diffWords(given, right) {
  const a = bare(given).split(" "), b = bare(right).split(" ");
  const m = a.length, n = b.length, L = Array.from({ length: m + 1 }, () => new Array(n + 1).fill(0));
  for (let i = m - 1; i >= 0; i--) for (let j = n - 1; j >= 0; j--)
    L[i][j] = a[i].toLowerCase() === b[j].toLowerCase() ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const out = [];
  let i = 0, j = 0;
  while (i < m || j < n) {
    if (i < m && j < n && a[i].toLowerCase() === b[j].toLowerCase()) { out.push(`<span>${esc(b[j])}</span>`); i++; j++; }
    else if (j < n && (i >= m || L[i][j + 1] >= L[i + 1][j])) { out.push(`<ins>${esc(b[j])}</ins>`); j++; }
    else { out.push(`<del>${esc(a[i])}</del>`); i++; }
  }
  return `<span class="wdiff">${out.join(" ")}</span>`;
}

/* ---------- only the spelling was wrong? ---------- */
// Words whose mix-up is grammar, never spelling: articles, pronouns, prepositions, conjunctions (den/dem, das/dass, in/im).
const GRAMMAR_WORDS = new Set([
  ...["ein", "kein", "mein", "dein", "sein", "ihr", "unser", "euer", "eur", "dies", "jed", "jen", "welch", "manch", "solch", "all"]
    .flatMap((w) => ["", "e", "en", "em", "er", "es"].map((e) => w + e)),
  ..."der die das den dem des ich du er sie es wir man mich dich sich uns euch mir dir ihm ihn ihnen wer wen wem wessen was wie wo wann "
    .concat("an auf aus bei bis durch für gegen hinter in mit nach neben ohne seit über um unter von vor zu zwischen am ans aufs beim im ins ")
    .concat("vom zum zur ab außer statt trotz wegen während dass wenn als ob weil denn und oder aber sondern nicht nichts da dann").split(" "),
]);
const ENDINGS = new Set(["", "e", "en", "er", "es", "em", "n", "s", "t", "st", "et", "est", "te", "ten", "test", "tet", "ern"]);
const VOWEL = /[aeiouäöüy]/, UMLAUT = new Set(["aä", "äa", "oö", "öo", "uü", "üu"]);
const stems = (w) => [...ENDINGS].filter((e) => w.endsWith(e) && w.length - e.length >= 2).map((e) => w.slice(0, w.length - e.length));
/** Edits between two words, a swap of neighbours counting once ("Wohnnug"). */
function edits(a, b) {
  const d = Array.from({ length: a.length + 1 }, (_, i) => [i, ...new Array(b.length).fill(0)]);
  for (let j = 1; j <= b.length; j++) d[0][j] = j;
  for (let i = 1; i <= a.length; i++) for (let j = 1; j <= b.length; j++) {
    d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) d[i][j] = Math.min(d[i][j], d[i - 2][j - 2] + 1);
  }
  return d[a.length][b.length];
}
/** 0 when g is the word n (capitals and ae/oe/ue/ss aside); how many edits when it reads as n misspelled; -1 when the
    difference is something else: a grammar word, a number, another form of the word (Tisch/Tische, gehe/geht, ge-). */
function misspelt(g, n) {
  const a = g.toLowerCase(), b = n.toLowerCase();
  if (a === b || spelledOut(a, b)) return 0;
  if (/\p{N}/u.test(a + b) || GRAMMAR_WORDS.has(a) || GRAMMAR_WORDS.has(b) || b.length < 3) return -1; // (a wrong number is no typo)
  if (a.endsWith(b) || b.endsWith(a)) return -1; // a prefix more or less: gemacht/macht, angekommen/gekommen
  let p = 0;
  while (p < a.length && p < b.length && a[p] === b[p]) p++;
  const doubled = p && a.length + b.length - 2 * p === 1 && a.slice(p) + b.slice(p) === a[p - 1]; // "net" for "nett": a letter once, not an ending
  // The same stem under other endings (kleine/kleiner, gutem/guten), or with another vowel (geschwimmt/geschwommen,
  // lest/liest): a form, not a spelling. A missing umlaut alone (Frühstuck) is left to the dictionary: "hatte" is a word.
  const sa = stems(a), sb = stems(b);
  if (!doubled && sa.some((x) => sb.some((y) => x.length === y.length && [...x].every((ch, i) => ch === y[i] || (VOWEL.test(ch) && VOWEL.test(y[i]))) && (x === y || [...x].some((ch, i) => ch !== y[i] && !UMLAUT.has(ch + y[i])))))) return -1;
  const d = edits(a, b);
  return d <= (b.length <= 5 ? 1 : b.length <= 9 ? 2 : 3) ? d : -1;
}
/** An answer as it's shown word by word: [{pre, word, post}], the punctuation around each word kept apart; null when
    a piece isn't one word ("z.B.", "3,5"). A piece of punctuation alone ("…", "–") has no word. */
export function answerWords(answer) {
  const out = [];
  for (const t of String(answer ?? "").trim().split(/\s+/)) {
    const w = bare(t);
    if (/\s/.test(w)) return null;
    const m = w ? t.match(/^([^\p{L}\p{N}]*)(.*?)([^\p{L}\p{N}]*)$/u) : null;
    if (m && bare(m[2]) !== w) return null;
    out.push(m ? { pre: m[1], word: m[2], post: m[3] } : { pre: t, word: "", post: "" });
  }
  return out;
}
/** A wrong answer that is an accepted one but for the spelling of some words: {answer, idx} (which of answerWords(answer)
    were misspelled), {given} the words as typed; null when anything else is off (a word missing, the order, an article,
    a preposition, an ending). givens: the answer as typed, and any other way to read it (a gap's word in its sentence). */
export function spellingOnly(givens, answers) {
  let best = null;
  for (const given of givens) {
    const gw = bare(given).split(" ").filter(Boolean);
    for (const answer of answers) {
      const words = answerWords(answer);
      const at = words?.map((w, i) => (w.word ? i : -1)).filter((i) => i >= 0);
      if (!at || !gw.length || at.length !== gw.length) continue;
      const ds = at.map((i, k) => misspelt(gw[k], bare(words[i].word))); // (bare: "geht's" is typed "gehts" here)
      if (ds.includes(-1)) continue;
      const cost = ds.reduce((x, y) => x + y, 0);
      if (cost && (!best || cost < best.cost)) best = { cost, answer, idx: at.filter((_, k) => ds[k]), given: gw.filter((_, k) => ds[k]) };
    }
  }
  return best && { answer: best.answer, idx: best.idx, given: best.given };
}

/* ---------- the German voice ---------- */
// Azure's neural voices when the server has a key (clips cached on the server and here, a monthly allowance), the
// Mac's voices otherwise, and whenever Azure can't answer (offline, the allowance used, too many requests).
let voices = [];
function loadVoices() { voices = (speechSynthesis?.getVoices() || []).filter((v) => /^de(-|_|$)/i.test(v.lang)); }
if ("speechSynthesis" in window) { loadVoices(); speechSynthesis.onvoiceschanged = loadVoices; }
export const germanVoices = () => { loadVoices(); return voices; };
export const voicePrefs = {
  name: store.get(own("voice"), store.get("de.voice", "")), rate: store.get(own("rate"), store.get("de.rate", 0.92)),
  engine: store.get(own("engine"), "azure"), azure: store.get(own("azvoice"), ""), // engine: "azure" (when there) | "mac"
};
export function setVoicePrefs(p) {
  Object.assign(voicePrefs, p);
  store.set(own("voice"), voicePrefs.name);
  store.set(own("rate"), voicePrefs.rate);
  store.set(own("engine"), voicePrefs.engine);
  store.set(own("azvoice"), voicePrefs.azure);
}
export const ownKey = own;
/** Azure's status ({available, voices, default, usage, paused}), asked once and again on refreshAzure(). */
export let azure = { available: false };
export const azureReady = refreshAzure();
export async function refreshAzure() {
  try { azure = await de("tts/status"); } catch { azure = { available: false }; }
  return azure;
}
export const useAzure = () => azure.available && voicePrefs.engine !== "mac";
export const azureVoice = () => (azure.voices?.some((v) => v.name === voicePrefs.azure) ? voicePrefs.azure : azure.default);

function pickVoice() {
  loadVoices();
  if (voicePrefs.name) { const v = voices.find((x) => x.name === voicePrefs.name); if (v) return v; }
  const score = (v) => (/premium/i.test(v.name) ? 40 : /enhanced|erweitert/i.test(v.name) ? 30 : 0)
    + (/anna|petra|markus|helena|yannick|viktor/i.test(v.name) ? 10 : 0) + (/de-DE/i.test(v.lang) ? 5 : 0)
    - (/grandma|grandpa|rocko|shelley|flo|eddy|reed|sandy/i.test(v.name) ? 20 : 0) + (v.localService ? 2 : 0);
  return [...voices].sort((a, b) => score(b) - score(a))[0] || null;
}
export const hasPremiumVoice = () => germanVoices().some((v) => /premium|enhanced|erweitert/i.test(v.name));

// Azure clips by voice, speed, pitch and text: a promise of an object URL (the newest few hundred kept).
const clips = new Map();
function clip(text, voice, rate, pitch) {
  const k = `${voice}|${rate}|${pitch}|${text}`;
  if (!clips.has(k)) {
    const p = fetch("/api/de/tts", { method: "POST", headers: { ...apiHeaders, "Content-Type": "application/json" }, body: JSON.stringify({ text, voice, rate, pitch }) })
      .then(async (r) => {
        if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || `Azure: ${r.status}`);
        const blob = await r.blob();
        return { url: URL.createObjectURL(blob), ...(await voiced(blob)) };
      });
    p.catch(() => clips.delete(k));
    clips.set(k, p);
    if (clips.size > 300) { const [old, op] = clips.entries().next().value; clips.delete(old); op.then((c) => setTimeout(() => URL.revokeObjectURL(c.url), 60000), () => {}); }
  }
  return clips.get(k);
}
// Azure pads every clip with silence (about 0.2 s before, 0.95 s after), so sentences said one after another dragged.
// Where the voice starts and ends, in seconds, to play only that, with a short natural breath kept after it.
let decoder = null;
async function voiced(blob) {
  try {
    decoder ||= new AudioContext();
    const buf = await decoder.decodeAudioData(await blob.arrayBuffer());
    const d = buf.getChannelData(0), sr = buf.sampleRate, quiet = 0.01;
    let a = 0, b = d.length - 1;
    while (a < d.length && Math.abs(d[a]) < quiet) a++;
    while (b > a && Math.abs(d[b]) < quiet) b--;
    if (b <= a) return {};
    return { start: Math.max(0, a / sr - 0.03), end: Math.min(buf.duration, b / sr + 0.35) };
  } catch { return {}; } // can't tell: play it whole
}
/** Fetch a clip ahead (the next sentence of a reply, a dialogue's lines) so it starts at once when it's its turn. */
export function prefetch(text, { rate, voice, pitch } = {}) {
  if (useAzure() && text?.trim() && !(voice && !voice.azure)) clip(text.trim(), voice?.azure || azureVoice(), rate ?? voicePrefs.rate, pitch || 1).catch(() => {});
}

let audio = null, turn = 0, cancel = null;
const warned = new Set(); // each Azure problem said once (a later, different one, like the allowance used, still is)
// A castVoices() voice where Azure doesn't speak: its Mac stand-in, at the Mac cast's pitch (other calls pass through).
const onMac = (opts) => (opts.voice?.azure ? { ...opts, voice: opts.voice.mac, pitch: opts.voice.macPitch } : opts);
// How loud the voice is right now, for the Speak page's orb: the clip's own sound, measured as it plays.
let analyser = null, metered = false, samples = null, macBeat = 0;
function meterAudio(a) {
  metered = false;
  try {
    decoder ||= new AudioContext();
    if (decoder.state !== "running") { decoder.resume().catch(() => {}); return null; } // (through a stopped context it wouldn't be heard)
    if (!analyser) { analyser = decoder.createAnalyser(); analyser.fftSize = 1024; analyser.smoothingTimeConstant = 0; analyser.connect(decoder.destination); samples = new Float32Array(analyser.fftSize); }
    const src = decoder.createMediaElementSource(a);
    src.connect(analyser);
    metered = true;
    return src;
  } catch { return null; }
}
/** 0-1 while something's being said, 0 when it isn't; null when it's being said but can't be measured. */
export function speechLevel() {
  if (audio) {
    if (!metered) return null;
    if (audio.paused) return 0;
    analyser.getFloatTimeDomainData(samples);
    let e = 0; for (const v of samples) e += v * v;
    return Math.min(1, Math.sqrt(Math.sqrt(e / samples.length)) * 1.7);
  }
  if ("speechSynthesis" in window && speechSynthesis.speaking) {
    const since = performance.now() - macBeat; // the Mac's voice gives no sound to measure, only each word's start
    return since < 1200 ? Math.max(0.2, 0.9 * Math.exp(-since / 260)) : null;
  }
  return 0;
}

/** Speak German, cutting off anything still being said (a new word must never wait behind, or talk over, the last).
    Resolves when it has been said (or stopped). voice: from castVoices(), or a Mac voice. */
export function speak(text, opts = {}) {
  stopSpeaking();
  const my = turn;
  if (!text?.trim()) return Promise.resolve();
  if (!useAzure() || (opts.voice && !opts.voice.azure)) return speakMac(text, onMac(opts));
  const { rate, onstart, voice, pitch } = opts;
  const stopped = new Promise((resolve) => (cancel = resolve)); // stopSpeaking() while the clip is still on its way
  const said = clip(text.trim(), voice?.azure || azureVoice(), rate ?? voicePrefs.rate, pitch || 1)
    .then((c) => new Promise((resolve, reject) => {
      if (my !== turn) return resolve(); // stopped while it was fetched
      const a = (audio = new Audio(c.url));
      const tap = meterAudio(a);
      let started = false, timer = null, done = false;
      const finish = () => { if (done) return; done = true; clearTimeout(timer); tap?.disconnect(); if (audio === a) { audio = null; a.pause(); } resolve(); };
      if (c.start) a.currentTime = c.start;
      a.onplaying = () => {
        if (!started) { started = true; onstart?.(); }
        // Ends where the voice does (plus a breath), not after Azure's trailing silence.
        if (c.end) { clearTimeout(timer); timer = setTimeout(finish, Math.max(0, (c.end - a.currentTime) / (a.playbackRate || 1)) * 1000); }
      };
      a.onended = finish;
      // Stopped by the app; a pause from elsewhere (a media key, headphones gone) waits to resume.
      a.onpause = () => { clearTimeout(timer); if (my !== turn) finish(); };
      a.onerror = () => reject(new Error("The clip didn't play."));
      a.play().catch(reject);
    }))
    .catch((e) => {
      if (my !== turn) return;
      if (!warned.has(e.message)) { warned.add(e.message); console.warn("Azure voice:", e.message); if (/allowance|refused/i.test(e.message)) toast(e.message); }
      return speakMac(text, onMac(opts));
    });
  return Promise.race([said, stopped]);
}
function speakMac(text, { rate, onstart, voice, pitch } = {}) {
  return new Promise((resolve) => {
    if (!("speechSynthesis" in window) || !text?.trim()) return resolve(); // (speak() has already cut off the last)
    const u = new SpeechSynthesisUtterance(text);
    const v = voice || pickVoice();
    if (v) u.voice = v;
    u.lang = v?.lang || "de-DE";
    u.onboundary = () => { macBeat = performance.now(); };
    u.rate = rate ?? voicePrefs.rate;
    if (pitch) u.pitch = pitch;
    u.onstart = () => onstart?.();
    u.onend = u.onerror = () => resolve();
    speechSynthesis.speak(u);
  });
}
/* A voice for each speaker of a dialogue: different voices by gender, the clearest first. With Azure there are plenty
   (Germany, then Austria and Switzerland); with the Mac's, two speakers who must share one get different pitches. */
const FEMALE = /anna|petra|helena|sandy|shelley|grandma|flo|marlene|vicki/i, MALE = /markus|yannick|martin|viktor|eddy|reed|rocko|grandpa|hans/i;
const NOVELTY = /grandma|grandpa|rocko|shelley|flo|eddy|reed|sandy/i;
const quality = (v) => (/premium/i.test(v.name) ? 3 : /enhanced|erweitert/i.test(v.name) ? 2 : 1) * 10 - (NOVELTY.test(v.name) ? 15 : 0) + (/de-DE/i.test(v.lang) ? 1 : 0);
const AZURE_ORDER = ["Katja", "Conrad", "Amala", "Killian", "Louisa", "Christoph", "Seraphina", "Florian", "Tanja", "Bernd", "Klarissa",
  "Kasper", "Maja", "Ralf", "Elke", "Klaus", "Ingrid", "Jonas", "Leni", "Jan"];
const azureRank = (v) => { const i = AZURE_ORDER.findIndex((n) => v.name.includes(n)); return i < 0 ? 99 : i; };
/** speakers: [{name, gender: "f"|"m", age}] → Map(name → {voice, pitch, label}). */
export function castVoices(speakers) {
  const mac = castMac(speakers);
  if (!useAzure()) return mac;
  const pool = { f: [], m: [] };
  for (const v of azure.voices || []) if (!/Gisela/.test(v.name)) pool[v.gender].push(v); // Gisela is a child's voice
  for (const g of ["f", "m"]) pool[g].sort((a, b) => azureRank(a) - azureRank(b));
  const used = new Map(), out = new Map();
  for (const sp of speakers || []) {
    const g = sp.gender === "m" ? "m" : "f";
    const v = pool[g].find((x) => !used.has(x.name)) || pool[g][0], m = mac.get(sp.name);
    if (!v) { out.set(sp.name, m); continue; } // Azure has no voice of this gender: the Mac's casting
    const n = used.get(v.name) || 0;
    let pitch = n ? (n % 2 ? 0.9 : 1.1) : 1;
    if (sp.age === "old") pitch *= 0.95;
    if (sp.age === "young") pitch *= 1.05;
    used.set(v.name, n + 1);
    out.set(sp.name, { voice: { azure: v.name, mac: m?.voice, macPitch: m?.pitch }, pitch: Math.round(pitch * 100) / 100, label: v.label + (v.locale !== "de-DE" ? ` (${v.region})` : "") });
  }
  return out;
}
/** A dialogue's speakers for castVoices, in the order they first speak, when it has two or more ([]: one voice, the
    learner's own): [{name, gender}] from the text's own list (a new Listen & read text has one), else guessed from the
    name (a unit's texts give none): Frau, Oma, a woman's job (-erin, -istin…), a first name in -a or -e are women's. */
const WOMAN = /^(frau|oma|mama|tante)\b|(erin|orin|istin|entin|ärztin)$|^(ayşe|aylin|selin|mei|ines|karin|doris|ruth|birgit|ingrid)\b|^(?!(luca|malte|uwe|ole)\b)[^\s.]+[ae](\s|$)/i;
export function dialogueSpeakers(lines, given) {
  const said = new Map((Array.isArray(given) ? given : []).filter((x) => x?.name).map((x) => [x.name, x.gender === "m" ? "m" : x.gender === "f" ? "f" : null]));
  const names = [...new Set((lines || []).map((l) => l?.who).filter(Boolean))];
  return names.length < 2 ? [] : names.map((name) => ({ name, gender: said.get(name) || (WOMAN.test(name.trim()) ? "f" : "m") }));
}
function castMac(speakers) {
  loadVoices();
  const pool = { f: voices.filter((v) => FEMALE.test(v.name)), m: voices.filter((v) => MALE.test(v.name)) };
  for (const g of ["f", "m"]) pool[g].sort((a, b) => quality(b) - quality(a));
  const used = new Map(), out = new Map();
  for (const sp of speakers || []) {
    const g = sp.gender === "m" ? "m" : "f";
    const free = pool[g].find((v) => !used.has(v.name) && quality(v) > 0) || pool[g].find((v) => !used.has(v.name));
    let voice = free || pool[g][0] || pickVoice(), pitch = 1;
    if (!pool[g].length) pitch = g === "m" ? 0.75 : 1.2; // no voice of this gender: change the one there is
    const n = used.get(voice?.name) || 0;
    if (n) pitch *= n % 2 ? 0.86 : 1.14; // shared with a speaker before: sound different
    if (sp.age === "old") pitch *= 0.92;
    if (sp.age === "young") pitch *= 1.06;
    used.set(voice?.name, n + 1);
    out.set(sp.name, { voice, pitch, label: voice ? voice.name.replace(/\s*\(.*\)$/, "") : "" });
  }
  return out;
}
/** How many distinct good German voices there are, by gender (Azure's, or the Mac's: Settings → Accessibility →
    Spoken Content adds more). */
export function voiceCount() {
  if (useAzure()) return { f: azure.voices.filter((v) => v.gender === "f").length, m: azure.voices.filter((v) => v.gender === "m").length };
  loadVoices();
  const good = voices.filter((v) => !NOVELTY.test(v.name));
  return { f: good.filter((v) => FEMALE.test(v.name)).length, m: good.filter((v) => MALE.test(v.name)).length };
}
export function stopSpeaking() {
  turn++;
  cancel?.();
  cancel = null;
  const a = audio;
  audio = null;
  a?.pause();
  if ("speechSynthesis" in window) speechSynthesis.cancel();
}
export const speaking = () => !!(audio && !audio.paused) || ("speechSynthesis" in window && (speechSynthesis.speaking || speechSynthesis.pending));

/** A small speaker button: <button data-say="…">, handled anywhere on the page. */
export const sayBtn = (text, title = "Listen") => `<button class="say-btn" type="button" data-say="${esc(text)}" title="${esc(title)}">${ICONS.volume}</button>`;
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-say]");
  if (!b) return;
  e.preventDefault();
  stopSpeaking();
  b.classList.add("on");
  speak(b.dataset.say, { rate: e.altKey ? 0.7 : undefined }).then(() => b.classList.remove("on"));
});

/* ---------- exercises ---------- */
/** A cheat sheet's text without its two markers (**highlight**, ~~a wrong form~~): a label, the tutor's subject. */
export const plain = (s) => String(s ?? "").replace(/\*\*|~~/g, "");
// A letter or an advert keeps its line breaks in Markdown (which would run "Viele Grüße\nTom" into one line); lists,
// tables and headings are left as they are. (A practice test's texts: tests.js, write.js.)
export const hardBreaks = (s) => String(s || "").replace(/([^\n|])\n(?!\n|\s*(?:[-*+]\s|\d+[.)]\s|[|#>]))/g, "$1  \n");
export const TYPE_LABEL = { gap: "Fill the gap", choice: "Choose", order: "Put in order", transform: "Transform", translate: "Translate", fix: "Fix the mistake", free: "Write it yourself" };
/** The exercises of a grammar point that make up its step; the rest wait under "More practice" (deutsch.py keeps the same number). */
export const CORE_EXERCISES = 10;

/* The exercise the learner is on, for the assistant: what's asked, and once they've answered, their answer and the key. */
let activeEx = null;
export const setActiveExercise = (a) => { activeEx = a; };
/* A page that goes to sleep behind another of Tandem's cards (core.js onPark) takes its exercise with it, so the teacher
   reads the front tab's (a box asleep is still in the document, and inert), and the German voice stops. The study clock
   still runs for the card on stage: naps keeps how long each box slept on it, so a page's own count (pageSecs: a card's,
   a batch's, a set's) leaves out the time spent on another card. */
const parkedEx = new WeakMap(); // a box asleep -> the exercise it had
const naps = new WeakMap(); // a box -> {slept: seconds of the study clock it slept, since: when it went to sleep, or null}
onPark({
  park(box) {
    stopSpeaking();
    if (activeEx?.host && box.contains(activeEx.host)) { parkedEx.set(box, activeEx); activeEx = null; }
    const z = naps.get(box) || { slept: 0, since: null };
    z.since ??= activeSecs();
    naps.set(box, z);
  },
  wake(box) {
    if (parkedEx.has(box)) { activeEx = parkedEx.get(box); parkedEx.delete(box); }
    const z = naps.get(box);
    if (z?.since != null) { z.slept += activeSecs() - z.since; z.since = null; }
  },
});
/** The study clock (activeSecs) as the page that el is in counts it: less the time it slept behind another card. */
export function pageSecs(el) {
  const now = activeSecs();
  for (let n = el; n; n = n.parentElement) {
    const z = naps.get(n);
    if (z) return now - z.slept - (z.since != null ? now - z.since : 0);
  }
  return now;
}
export function exerciseContext() {
  if (!activeEx?.host?.isConnected || activeEx.host.closest("[inert]")) return null;
  const { ex, topic, answer, ok, test, blind } = activeEx;
  const asked = ex.prompt || (ex.words || []).join(" / ");
  const out = { exercise: `${TYPE_LABEL[ex.type] || ex.type}: ${asked}`.slice(0, 500), rule: topic || "" };
  if (ex.options) out.options = ex.options.join(" / ");
  if (answer === undefined) out.state = "not answered yet: nudge, don't give the answer";
  else {
    out.their_answer = String(answer).slice(0, 500);
    if (!blind) out.result = ok ? "right" : "wrong";
    if (!test) out.key = ex.type === "choice" ? ex.options[ex.answer] : ex.type === "free" ? ex.model : (ex.answers || []).join(" / ");
  }
  return out;
}
const shuffle = (arr, seed = 1) => { const a = [...arr]; let s = seed; for (let i = a.length - 1; i > 0; i--) { s = (s * 9301 + 49297) % 233280; const j = Math.floor((s / 233280) * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; } return a; };

/** What an answer's request tells Tandem of it (deutsch.py log_answer): what was asked, what they wrote, the key, its
    point, and whether it is Claude's word on an answer given a moment ago (counted as that answer's verdict, not one
    more). The manual course keeps what it kept: these only go to answers.jsonl. */
export const answerOf = (r) => ({ item: r.item, answer: r.answer, expected: r.expected, topic: r.topic, judged: !!r.judged });

/* ---------- an answer box that grows ---------- */
// A sentence to type is a textarea of one row (class free-grow, GROW() below): one line looks like the one-line box, and
// a long sentence wraps and the box grows with it, so all of it stays in view. It holds one line of text: Enter is its
// page's (check, next box), and a pasted line break becomes a space.
export const GROW = (cls = "") => `class="free-in free-grow${cls ? " " + cls : ""}" rows="1" autocomplete="off" autocapitalize="off" spellcheck="false"`;
const grown = new WeakSet();
const growWatch = typeof ResizeObserver === "undefined" ? null : new ResizeObserver((es) => es.forEach((e) => fit(e.target)));
function fit(ta) {
  ta.style.height = "auto";
  ta.style.height = ta.scrollHeight ? `${ta.scrollHeight + 2}px` : ""; // (+ its border; out of sight: its one line, by the CSS)
}
/** Size a growing answer box to its text: after its value is set by the page (typing does it by itself). From then on
    it follows its own width too (a panel opened beside it, the box shown after being hidden). */
export function grow(ta) {
  if (!ta?.matches?.("textarea.free-grow")) return;
  if (!grown.has(ta)) { grown.add(ta); growWatch?.observe(ta); }
  fit(ta);
}
document.addEventListener("input", (e) => {
  const ta = e.target;
  if (!ta?.matches?.("textarea.free-grow")) return;
  if (/[\r\n]/.test(ta.value)) { const at = ta.selectionStart; ta.value = ta.value.replace(/\s*[\r\n]+\s*/g, " "); ta.setSelectionRange(at, at); }
  grow(ta);
});

/** Render one exercise into host. onResult({ok, answer, judged, topic, item, expected, explain?, better?}) once it's
    checked (item: what it asked; expected: its key; explain, better: Claude's word on a disputed one, in a test). test:
    a test's item (a unit's Check): no Hint, no English line under a gap, and a wrong answer is marked wrong without its
    key or explanation, nor a choice's right option (the test's result shows them); its dispute says only Claude's
    verdict, and the teacher's context never has its key. blind: marked but not shown, only "Answered" (a test whose key
    comes at its end: Find my level); no Hint or English line either, no "I think mine is right too", and the teacher's context has neither its key nor
    whether it was right. Returns {focus, check}. */
export function exercise(host, ex, { onResult, n, seed = 7, topic = "", answered = null, restore = null, test = false, blind = false } = {}) {
  host.classList.add("ex");
  // (no Hint and no English line in a test, Find my level's blind one too; the hint's text not in the page without its button)
  const hint = ex.hint && !test && !blind;
  // (unchecked: one Claude wrote whose key couldn't be read once more before it was saved, deutsch.py _checked_exercises)
  const label = `<div class="ex-top"><span class="eyebrow">${[n, ex.type === "choice" ? "" : TYPE_LABEL[ex.type], ex.unchecked ? "key not double-checked" : ""].filter(Boolean).join(" · ")}</span>${hint ? `<button class="hint-btn" type="button">Hint</button>` : ""}</div>`;
  let body = "";
  if (ex.type === "gap") {
    let k = 0;
    const html = esc(ex.prompt).replace(/_{3,}/g, () => `<input class="gap-in" data-k="${k++}" autocomplete="off" autocapitalize="off" spellcheck="false" size="8">`);
    body = `<div class="ex-prompt de-text">${html}</div>`;
  } else if (ex.type === "choice") {
    body = `<div class="ex-prompt">${renderMarkdown(ex.prompt, { wordsOnly: true })}</div><div class="options single">${ex.options.map((o, i) =>
      `<button class="option" type="button" data-i="${i}"><span class="opt-text">${renderMarkdown(o, { wordsOnly: true })}</span></button>`).join("")}</div>`;
  } else if (ex.type === "order") {
    body = `<div class="order-built" aria-label="Your sentence"></div><div class="order-pool">${shuffle(ex.words, seed).map((w, i) =>
      `<button class="tok" type="button" data-i="${i}">${esc(w)}</button>`).join("")}</div>`;
  } else if (ex.type === "free") {
    body = `<div class="ex-prompt">${renderMarkdown(ex.prompt, { wordsOnly: true })}</div><textarea class="free-in free-long" rows="3" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="Auf Deutsch…"></textarea>`;
  } else {
    body = `<div class="ex-prompt">${renderMarkdown(ex.prompt, { wordsOnly: true })}</div><textarea ${GROW()} placeholder="${ex.type === "translate" ? "Auf Deutsch…" : "Your answer…"}"></textarea>`;
  }
  host.innerHTML = `${label}${body}${ex.en && ex.type === "gap" && !test && !blind ? `<div class="ex-en muted small">${esc(ex.en)}</div>` : ""}
    ${hint ? `<div class="ex-hint muted small" hidden>${esc(ex.hint)}</div>` : ""}
    <div class="ex-foot">${ex.type !== "choice" ? `<button class="btn small primary ex-check" type="button">Check</button>` : ""}<span class="ex-result"></span></div>
    <div class="ex-more"></div>`;
  const result = $(".ex-result", host), more = $(".ex-more", host), checkBtn = $(".ex-check", host);
  let done = false;
  const me = { host, ex, topic, test: test || blind, blind };
  // (a choice's options once picked: the pick right or wrong, and the right one shown too, except in a test)
  const opt = (k, i, ok = i === ex.answer) => (k === i ? (ok ? "right" : "wrong") : !test && k === ex.answer ? "right" : "dim");
  const item = String(ex.prompt || (ex.words || []).join(" / ")).slice(0, 300);
  const activate = () => setActiveExercise(me);
  host.addEventListener("focusin", activate);
  host.addEventListener("pointerdown", activate);
  $(".hint-btn", host)?.addEventListener("click", () => { $(".ex-hint", host).hidden = false; });

  const finish = (ok, answer, extra = "", judged = false) => {
    done = true;
    Object.assign(me, { answer, ok });
    activate();
    if (blind) {
      host.classList.add("is-answered");
      $$("input, textarea, .tok, .option", host).forEach((x) => (x.disabled = true));
      result.innerHTML = `<span class="muted">Answered</span>`;
      return onResult?.({ ok, answer, topic, judged: false, item, expected: ex.type === "choice" ? ex.options[ex.answer] : (ex.answers || [])[0] });
    }
    host.classList.toggle("is-right", ok);
    host.classList.toggle("is-wrong", !ok);
    $$("input, textarea, .tok, .option", host).forEach((x) => (x.disabled = true));
    if (checkBtn) checkBtn.disabled = true;
    result.innerHTML = ok ? `<span class="ok-text">${ICONS.check} Richtig!</span>` : `<span class="bad-text">Not quite</span>`;
    const right = ex.type === "choice" ? ex.options[ex.answer] : ex.type === "free" ? ex.model : (ex.answers || [])[0];
    more.innerHTML = `${!ok && !test && ex.type !== "choice" && ex.type !== "free" ? `<div class="ex-answer">Answer: <b class="de-text">${esc(right)}</b> ${sayBtn(String(right).replace(/ \| /g, " … "))}${ex.type !== "gap" ? `<div class="small">${diffWords(answer, right)}</div>` : ""}</div>` : ""}
      ${extra}${ex.explain && !test ? `<div class="ex-explain">${renderMarkdown(ex.explain, { wordsOnly: true })}</div>` : ""}
      ${!ok && !judged ? `<button class="btn small ghost judge-btn" type="button">${ICONS.spark}I think mine is right too</button>` : ""}`;
    $(".judge-btn", more)?.addEventListener("click", async (e) => {
      const b = e.currentTarget;
      b.disabled = true;
      b.innerHTML = `<span class="spark spin">${ICONS.spark}</span>Asking Claude…`;
      try {
        // (a choice goes with its options and the key's: one of the others may be right too)
        const choice = ex.type === "choice";
        const r = await job("judge", { type: ex.type, prompt: choice ? `${ex.prompt}\nOptions: ${ex.options.join(" / ")}` : ex.prompt || ex.words?.join(" "),
          answers: choice ? [right] : ex.answers, answer, topic: ex.topic || topic || "" });
        b.remove();
        more.insertAdjacentHTML("afterbegin", test // (in a test: the verdict only; why, and the key, come with its result)
          ? `<div class="judge ${r.correct ? "ok" : "bad"}">${r.correct ? `${ICONS.check} <b>Claude: that's right too.</b>` : "<b>Claude: it isn't right.</b> Why comes with your result."}</div>`
          : `<div class="judge ${r.correct ? "ok" : "bad"}">${r.correct ? `${ICONS.check} <b>Claude: that's right too.</b>` : `<b>Claude:</b>`} ${esc(r.explain)}${r.better && !r.correct ? `<div>Better: <b class="de-text">${esc(r.better)}</b></div>` : ""}</div>`);
        me.ok = r.correct;
        if (r.correct) {
          host.classList.add("is-right"); host.classList.remove("is-wrong"); result.innerHTML = `<span class="ok-text">${ICONS.check} Richtig!</span>`;
          $$(".option.wrong", host).forEach((o) => o.classList.replace("wrong", "right"));
        }
        onResult?.({ ok: r.correct, answer, judged: true, topic: r.topic || topic, item, expected: right, explain: r.explain || "", better: r.better || "" });
      } catch (err) { b.disabled = false; b.textContent = "Try asking again"; toast(err.message); }
    });
    onResult?.({ ok, answer, topic, judged, item, expected: right });
  };

  const checkNow = () => {
    if (done) return;
    if (ex.type === "gap") {
      const parts = $$(".gap-in", host).map((i) => i.value.trim());
      if (parts.some((p) => !p)) return $$(".gap-in", host).find((i) => !i.value.trim())?.focus();
      const answer = parts.join(" | ");
      const variants = ex.answers.map((a) => a.split(" | "));
      const r = variants.map((v) => v.map((part, k) => check(parts[k], [part]))).find((rs) => rs.every((x) => x.ok));
      const note = r?.map((x) => x.note).filter(Boolean).join(" ");
      if (!blind) $$(".gap-in", host).forEach((inp, k) => inp.classList.add(r ? "right" : check(parts[k], variants.map((v) => v[k])).ok ? "right" : "wrong"));
      finish(!!r, answer, note ? `<div class="small muted">${note}</div>` : "");
    } else if (ex.type === "order") {
      const answer = $$(".order-built .tok", host).map((t) => t.textContent).join(" ").replace(/ ([.,!?;:])/g, "$1");
      if (!answer) return;
      finish(check(answer, ex.answers).ok, answer);
    } else if (ex.type === "free") {
      const inp = $(".free-in", host);
      if (!inp.value.trim()) return inp.focus();
      const btn = checkBtn;
      if (btn.disabled) return; // (already with Claude)
      btn.disabled = true;
      btn.innerHTML = `<span class="spark spin">${ICONS.spark}</span>Claude is reading it…`;
      job("judge", { type: "free", prompt: `${ex.prompt}\nWhat a correct answer must do: ${ex.criteria}`, answers: [ex.model], answer: inp.value, topic })
        .then((r) => finish(r.correct, inp.value, `<div class="judge ${r.correct ? "ok" : "bad"}">${esc(r.explain)}${r.better && !r.correct ? `<div>Better: <b class="de-text">${esc(r.better)}</b></div>` : ""}</div><div class="small muted">Model: <span class="de-text">${esc(ex.model)}</span></div>`, true))
        .catch((e) => { btn.disabled = false; btn.textContent = "Check"; toast(e.message); });
    } else if (ex.type !== "choice") {
      const inp = $(".free-in", host);
      if (!inp.value.trim()) return inp.focus();
      const r = check(inp.value, ex.answers);
      finish(r.ok, inp.value, r.note ? `<div class="small muted">${r.note}</div>` : "");
    }
  };
  checkBtn?.addEventListener("click", checkNow);
  host.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.target.matches("input, .free-grow") || (e.metaKey && e.target.matches("textarea")))) { e.preventDefault(); checkNow(); } });
  if (ex.type === "choice") $$(".option", host).forEach((b) => b.addEventListener("click", () => {
    if (done) return;
    const i = +b.dataset.i;
    $$(".option", host).forEach((o, k) => o.classList.add(blind ? (k === i ? "picked" : "dim") : opt(k, i)));
    finish(i === ex.answer, ex.options[i]);
  }));
  if (ex.type === "order") {
    const built = $(".order-built", host), pool = $(".order-pool", host);
    host.addEventListener("click", (e) => {
      const t = e.target.closest(".tok");
      if (!t || done) return;
      (t.parentElement === pool ? built : pool).appendChild(t);
    });
  }
  if (restore) { // answered before (a check left and come back to): shown as answered, with what was typed or picked
    const a = String(restore.answer ?? "");
    if (ex.type === "gap") $$(".gap-in", host).forEach((inp, k) => { inp.value = a.split(" | ")[k] || ""; inp.classList.add(restore.ok ? "right" : "wrong"); });
    else if (ex.type === "choice") { const i = ex.options.indexOf(a); $$(".option", host).forEach((o, k) => o.classList.add(opt(k, i, !!restore.ok))); }
    else if (ex.type === "order") { $(".order-built", host).innerHTML = `<span class="tok">${esc(a)}</span>`; $(".order-pool", host).hidden = true; }
    else { const inp = $(".free-in", host); if (inp) { inp.value = a; grow(inp); } }
    finish(!!restore.ok, a, "", !!restore.judged);
  }
  if (answered) { // already done earlier: show it as done, not as a blank exercise
    host.classList.add(answered.ok ? "was-right" : "was-wrong");
  }
  return { focus: () => $("input, textarea", host)?.focus(), check: checkNow, activate, get done() { return done; } };
}

/* ---------- study time ---------- */
// The clock itself is clock.js (engaged stretches, reported to the server); pages say what kind of study they are.
export { studyKind, busyStudying, activeSecs } from "./clock.js";
mediaCheck(() => speaking()); // (the German voice playing counts, whatever the page)

/* ---------- Tandem: a sitting that reached its end, and submitting ---------- */
// (Tandem is a class on #app, teacher-mode.js: read here, so this module doesn't import the assistant.)
export const inTandem = () => !!document.getElementById("app")?.classList.contains("teacher-mode");
/** In Tandem, a page whose sitting reached its end says so (agentic.py ACTIVITY "sitting"): Review's or Vocabulary's
    queue empty, an exercise set's last one answered. It sends the teacher nothing: it is what the learner's Submit
    says of the set (how many, how many right, its active time), or what the next message carries in passing.
    body: {what: review | vocab | exercises, n, wrong, secs, title?, where?, href?}. Elsewhere nothing is sent: the
    manual course's log stays as it was. */
export function sittingDone(body) {
  if (!inTandem() || !(body?.n > 0)) return;
  de("sitting", { ...body, secs: Math.round(body.secs || 0) }).catch(() => {}); // (nothing lost: its answers are there)
}
/** In Tandem, the quiet offer to hand this page's work in to the teacher, where the page reaches a natural end (an
    exercise set's last one, a batch of words, a sitting, a step marked done), after the page's own next actions: beside
    them in a row, or `below` a row whose buttons share its width. "" in the manual course, whose buttons stay as they
    are. It starts hidden: teacher-mode.js shows it while the card on stage has something new to submit, and its click
    is that card's Submit (the button in the card's foot). */
export function handInSpot({ below = false } = {}) {
  if (!inTandem()) return "";
  setTimeout(() => window.dispatchEvent(new Event("tandem-handin-spot")), 0); // (once the page has put it in place)
  return `<button class="btn ghost tm-handin-inline${below ? " below" : ""}" type="button" hidden>Submit to your teacher</button>`;
}

/** A result taken earlier, as its page shows it when a receipt in Tandem's chat opens it (?try=<when>): the score,
    passed or not, when, and the points it missed. The page's own Start stays as it was. */
export function pastResult({ score, head, ts, missed = [] }) {
  return `<section class="card check-result past-result ${head.pass ? "pass" : ""}">
    <div class="big-score">${Math.round((score || 0) * 100)}%</div>
    <h2>${esc(head.text)}</h2>
    <p>${ts ? `${esc(head.what)}, ${esc(fmtDate(ts * 1000))}.` : ""}${missed?.length ? ` To look at again: <b>${missed.map(esc).join(", ")}</b>.` : ""}</p></section>`;
}

/* ---------- a live transcript that follows its newest line ---------- */
/** A transcript growing at its end (a conversation's turns): follow() keeps its newest line in view only while the
    learner is at its end, as a chat does; once they scroll back up to read, it stays where they are until they come
    back down (R43: a page never moves under the learner by itself). Its own scrolls don't count as theirs. */
export function followEnd(scroller, { smooth = false } = {}) {
  let atEnd = true, mine = 0;
  scroller?.addEventListener("scroll", () => {
    if (Date.now() - mine < 700) return; // (the scroll it made itself, still on its way)
    atEnd = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 60;
  }, { passive: true });
  return () => {
    if (!scroller || !atEnd) return;
    mine = Date.now();
    if (smooth) scroller.scrollTo({ top: scroller.scrollHeight, behavior: "smooth" });
    else scroller.scrollTop = scroller.scrollHeight;
  };
}

/* ---------- small pieces ---------- */
const HUBS = [
  [["Speak", "#/de/speak"], ["Listen & read", "#/de/input"], ["Write", "#/de/write"], ["Playground", "#/de/playground"], ["Saved", "#/de/drills"]],
  [["Progress", "#/de/progress"], ["Memories", "#/de/mind"], ["Settings", "#/de/settings"]],
];
/** The strip at the top of a section's pages (Practice, You). on: the page's name in HUBS. */
export function hubTabs(on) {
  const hub = HUBS.find((h) => h.some(([name]) => name === on)) || [];
  return `<nav class="tabs hub-tabs">${hub.map(([name, href]) => `<a class="tab ${name === on ? "on" : ""}" href="${href}">${esc(name)}</a>`).join("")}</nav>`;
}
/** A section that opens on demand. */
export const fold = (title, body, { open = false, meta = "", cls = "" } = {}) => `<details class="card fold ${cls}" ${open ? "open" : ""}><summary><span class="fold-title">${title}</span>${meta ? `<span class="muted small">${meta}</span>` : ""}<span class="fold-mark">${ICONS.chevron || ""}</span></summary><div class="fold-body">${body}</div></details>`;
/** A podcast lesson as a row: a tick (heard or not), its number and the episode's own title (a link to it; under it the topic, where the title doesn't say), then `units` (chips, where
    the page shows them) and when it was heard. x: the lesson (podcast.json), r: its record when heard. */
export const podRow = (x, r, units = "") => `<div class="pod-row ${r ? "is-done" : ""}" data-pod="${esc(x.id)}">
  <button class="pod-tick" type="button" aria-pressed="${r ? "true" : "false"}" title="${r ? "Heard: click to take it back" : "Mark as heard"}">${ICONS.check}</button>
  <span class="pod-main"><a class="pod-title" href="${esc(x.url)}" target="_blank" rel="noopener" title="${x.show ? `Open the lesson (in podcast apps: “${esc(x.show)}”)` : "Open the lesson"}"><span class="muted">${x.season}.${String(x.n).padStart(2, "0")}</span> ${esc(x.title)}${ICONS.external}</a>${x.topic ? `<span class="muted small pod-topic">${esc(x.topic)}</span>` : ""}</span>${units}
  <span class="muted small pod-when">${r ? (r.minutes ? `${fmtDate(r.ts * 1000)} · ${fmtDuration(r.minutes)}` : "heard before") : `about ${fmtDuration(x.minutes)}`}</span></div>`;
/** The tick of a podRow clicked: heard (its time logged, or none when catching up on lessons heard before) or taken
    back. Returns every lesson heard, as the server has it now. */
export async function podTick(x, was, catchUp, unit = "") {
  // (unit: ticked on that unit's Real German step, so Tandem's Submit there takes it; Listen & read's has none)
  const r = await de("podcast/listened", was ? { id: x.id, undo: true } : { id: x.id, ...(catchUp ? { minutes: 0 } : {}), ...(unit ? { unit } : {}) });
  toast(was ? "Taken back" : catchUp ? "Marked as heard" : `${fmtDuration(x.minutes)} logged`);
  return r.listened;
}
/** The switch over a list of podRows: lessons heard before this app are ticked without logging time today. */
export const podCatchUp = (on) => `<label class="pod-catch muted small"><input type="checkbox" class="pod-catch-in" ${on ? "checked" : ""}> Catching up: tick lessons I heard before, without logging time</label>`;

/** One duration format everywhere (deutsch.py fmt_dur says the same, to the character), from minutes: "45 min" under an
    hour, "1 h 32 min" (or "2 h") up to 10 h, then hours: "27.9 h", "1,500 h". Hours go in as hours × 60. The spaces are
    non-breaking (a duration never splits across lines). approx (a pace, an estimate): rounded to 5 min past an hour, to
    the half hour past three ("3.5 h"). hours (a total against the course's hours): hours with one decimal from an hour
    on ("4.4 h"). */
export function fmtDuration(min, { approx = false, hours = false } = {}) {
  const raw = min == null || min === "" ? NaN : Math.max(0, +min);
  if (!Number.isFinite(raw)) return "?";
  if (raw > 0 && raw < 0.5) return "<1\u00a0min";
  let m = Math.round(raw);
  if (approx && m >= 180) return `${Math.round(m / 30) / 2}\u00a0h`;
  if (approx && m >= 60) m = Math.round(m / 5) * 5;
  if (m < 60) return `${m}\u00a0min`;
  if (m < 600 && !hours) return `${Math.floor(m / 60)}\u00a0h${m % 60 ? `\u00a0${m % 60}\u00a0min` : ""}`;
  const h = m / 60;
  return h < 100 ? `${(Math.round(h * 10) / 10).toFixed(1).replace(/\.0$/, "")}\u00a0h` : `${Math.round(h).toLocaleString("en")}\u00a0h`;
}
/** One date format everywhere: 4 Nov 2026. */
export const fmtDate = (ts) => new Date(ts).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
const fmtMonth = (iso) => new Date(iso + "T12:00").toLocaleDateString("en-GB", { month: "short", year: "numeric" });
/** The hours projections (deutsch.py hours()): the next level, B2 and C1 at the learner's pace, as "A2 hours by
    Mar 2027 · B2 by … · C1 by …"; "" until there's a pace. */
export const goalsLine = (h) => (h.goals || []).filter((g) => g.eta).map((g, i) => `${g.level}${i ? "" : " hours"} by <b>${fmtMonth(g.eta)}</b>`).join(" · ");

export const LEVEL_NAME = { A1: "Beginner", A2: "Elementary", B1: "Intermediate", B2: "Upper intermediate", C1: "Advanced" };
/** The course's levels in order (deutsch.py LEVELS): every page's level list and band scale comes from here. */
export const LEVELS = Object.keys(LEVEL_NAME);
export const STEP = {
  words: ["Words", "layers"], grammar: ["Grammar", "type"], read: ["Read & listen", "book"], sounds: ["Sounds", "volume"],
  speak: ["Speak", "mic"], write: ["Write", "pencil"], check: ["Check", "target"],
  real: ["Real German", "globe"], // not a step: the unit's videos and episodes, outside the unit's progress
};
export const bandName = (x) => !x ? "—" : x < 1 ? "pre-A1" : LEVELS[Math.min(LEVELS.length - 1, Math.floor(x) - 1)] + (x - Math.floor(x) >= 0.5 && x < LEVELS.length ? "+" : "");
/** A level's middle on the band scale (A1 → 1.5 … C1 → 5.5), for evidence from work pitched at that level; 1 for none. */
export const levelBand = (L) => (LEVELS.includes(L) ? LEVELS.indexOf(L) + 1.5 : 1);
/** The skill a text's answered questions are evidence of (Listen & read, a unit's Read & listen): Hören only when the
    text stayed hidden until the last answer and was heard; seen before that, Lesen (it could be read); hidden and never
    heard, none (the answers were guesses). */
export const textSkill = ({ shown, heard }) => (shown ? "lesen" : heard ? "hoeren" : null);
/** Text with every word wrapped as a clickable .w span, escaped piece by piece (so &quot; stays one character). */
export function clickableWords(s) {
  return String(s ?? "").split(/([A-Za-zÄÖÜäöüß][A-Za-zÄÖÜäöüß-]*)/).map((p, i) => (i % 2 ? `<span class="w">${esc(p)}</span>` : esc(p))).join("");
}
/** A text's lines ({de, en, who?, p?}) as the reader shows them: a dialogue one line per speaker turn; a story or
    article as paragraphs of running text, each line an inline .line (clicked, played, highlighted as before) and the
    paragraph's English below it. A paragraph starts at a line marked p (readers written since paragraphs came in);
    a text without marks is cut at line ends into paragraphs of about 40 words. */
export function linesHtml(lines) {
  if (lines.some((l) => l.who)) return `<div class="lines dialogue">${lines.map((l, i) => `<div class="line" data-i="${i}">
    ${l.who ? `<span class="who">${esc(l.who)}</span>` : ""}<span class="de-text line-de">${clickableWords(l.de)}</span>
    <span class="line-en muted small" hidden>${esc(l.en)}</span></div>`).join("")}</div>`;
  const marked = lines.some((l, i) => i && l.p);
  const paras = [];
  let words = 0;
  lines.forEach((l, i) => {
    if (!paras.length || (marked ? l.p : words >= 40)) { paras.push([]); words = 0; }
    paras[paras.length - 1].push(i);
    words += l.de.split(/\s+/).length;
  });
  return `<div class="lines text">${paras.map((ix) => `<div class="para"><p class="para-de de-text">${ix.map((i) =>
    `<span class="line" data-i="${i}"><span class="line-de">${clickableWords(lines[i].de)}</span></span>`).join(" ")}</p>
    <p class="line-en muted small" hidden>${ix.map((i) => esc(lines[i].en)).join(" ")}</p></div>`).join("")}</div>`;
}

/** For searching words: case and accents don't matter, ß is ss. */
export const foldText = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/ß/g, "ss");

export function wordLine(w) {
  return `<span class="de-text">${esc(w.de)}</span>${w.plural && w.plural !== "–" && w.plural !== "nur Sg." ? `<span class="muted small"> · ${esc(w.plural)}</span>` : ""}${w.use === "recognise" ? `<span class="word-use" title="You need to understand this one more than use it">to recognise</span>` : ""}`;
}

/** What cards/add did, for its toast: how many were added, and how many wait for a later day (today's new cards used up). */
export const addedText = (res, what = "added to your review cards") => `${res.added} ${what}${res.queued ? ` · ${res.queued === res.added ? (res.added === 1 ? "it starts" : "they start") : `${res.queued} start`} on the next days` : ""}${res.parked ? ` · ${res.parked} kept for a later level` : ""}${res.back ? ` · ${res.back} known for good back in your reviews` : ""}`;

/** The next 14 days' reviews (deutsch.py new_budget's forecast: what Review asks each day) as bars against the daily
    limit (a dashed line, labelled). Above a full day, hatched: the cards still waiting after it, carried to the next
    days, so a backlog shows as what it is. Each column has a hover tip. */
export function loadStrip(nb) {
  const f = nb.forecast || [], w = nb.waiting || [], cap = nb.cap || 0;
  const top = Math.max(10, cap, ...f.map((n, i) => n + (w[i] || 0))) * 1.08;
  const day = (i) => { const d = new Date(); d.setDate(d.getDate() + i); return d; };
  const pct = (n) => `${((n / top) * 100).toFixed(1)}%`;
  const tip = (n, i) => `<b>${i ? day(i).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }) : "Today"}</b>`
    + `<span>${n} review${n === 1 ? "" : "s"}${!i && nb.later_today ? ` (${nb.later_today} due later today)` : ""}</span>`
    + (w[i] ? `<span>${w[i]} more wait for the next days</span>` : "");
  const label = (i) => i ? `<span class="ld-wide">${day(i).toLocaleDateString("en-GB", { weekday: "short" })}</span><span class="ld-narrow">${day(i).toLocaleDateString("en-GB", { weekday: "narrow" })}</span>`
    : "Today";
  return `<div class="load-strip">
    <div class="load-plot">
      ${cap ? `<span class="load-cap" style="bottom:${pct(cap)}"><span>${cap}/day</span></span>` : ""}
      <div class="load-bars">${f.map((n, i) => `<div class="load-col${i ? "" : " today"}" tabindex="0">
        <i class="load-due" style="height:${pct(n)}"></i><i class="load-over" style="height:${pct(w[i] || 0)}"></i>
        <div class="load-tip" role="tooltip">${tip(n, i)}</div></div>`).join("")}</div>
    </div>
    <div class="load-days">${f.map((_, i) => `<span>${label(i)}</span>`).join("")}</div>
    ${w.some(Boolean) ? `<div class="load-key muted small"><span><i class="load-due"></i>Reviews</span><span><i class="load-over"></i>Over the limit, carried to later days</span></div>` : ""}
  </div>`;
}

// How many times a new word is typed right before it counts as learned, and how many words are met before they are
// practised: the learner's setting (Settings, "New words at a time": word_group, 5 at least), 15 unless they chose.
export const WORD_RIGHT = 3, WORD_GROUP = 15, WORD_GROUP_MIN = 5;
/** The learner's words at a time, read when a batch starts (so a change in Settings counts from the next batch). */
export const wordGroupSize = () => de("state").then((s) => Math.max(WORD_GROUP_MIN, Math.round(+s?.settings?.word_group) || WORD_GROUP)).catch(() => WORD_GROUP);
/** New words practised in rounds until each has been right `need` times (a unit's Words step, a word bank pack, the
    words card). `ids`: the words of one group, met just before. Each round asks every word still open once, shuffled,
    never the same word twice running. A miss takes one right answer back (never below none), so a word that keeps
    slipping gets more rounds without starting over. When one word is left it would be asked straight after its own
    answer was shown: a word of the group already learnt is asked in between (counts: false, its answer changes
    nothing), so the last right answer is recalled, not copied. */
export function wordRounds(ids, need = 3, was = null) {
  // (was: {right, missed, tries}, each by id: where a practice left off, to go on from there)
  const from = (k) => new Map(ids.map((i) => [i, Math.max(0, Math.round(+was?.[k]?.[i]) || 0)]));
  const right = from("right"), missed = from("missed"), tries = from("tries");
  let round = [], last = null, between = false;
  const open = () => ids.filter((i) => right.get(i) < need);
  return {
    need, open,
    right: (i) => right.get(i), missed: (i) => missed.get(i), tries: (i) => tries.get(i),
    /** The next word to ask, {id, counts}, or null when every one has been right `need` times. */
    next() {
      if (!open().length) return null;
      if (!round.length) {
        round = open();
        for (let k = round.length - 1; k > 0; k--) { const j = Math.floor(Math.random() * (k + 1)); [round[k], round[j]] = [round[j], round[k]]; }
        if (round.length > 1 && round[0] === last) round.push(round.shift());
      }
      if (round[0] === last && !between) { // (the only one left, just answered: another one first)
        const others = ids.filter((i) => i !== last);
        if (others.length) { between = true; return { id: others[Math.floor(Math.random() * others.length)], counts: false }; }
      }
      between = false;
      last = round.shift();
      return { id: last, counts: true };
    },
    /** An answer to the word just asked. -> whether it has now been right `need` times. */
    answer(id, ok, counts = true) {
      if (!counts) return false;
      tries.set(id, tries.get(id) + 1);
      if (ok) right.set(id, right.get(id) + 1);
      else { missed.set(id, missed.get(id) + 1); right.set(id, Math.max(0, right.get(id) - 1)); }
      return right.get(id) >= need;
    },
  };
}
/** A list cut into groups of `max` at most, of even size (8 by 6: 4 and 4, not 6 and 2). */
export function evenGroups(list, max = WORD_GROUP) {
  const parts = Math.ceil(list.length / max) || 1, size = Math.ceil(list.length / parts);
  return Array.from({ length: parts }, (_, g) => list.slice(g * size, (g + 1) * size)).filter((g) => g.length);
}
