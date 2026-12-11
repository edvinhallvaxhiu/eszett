// Deutsch · the unit's Speak step around the conversation: the drills before it (the unit's lines, the rescue phrases,
// its grammar said aloud, its dialogue spoken) and after it (the corrected sentences, a short talk said three times).
// Everything is said out loud and checked by the words Whisper heard; nothing here marks pronunciation.
import { $, $$, esc, ICONS, renderMarkdown } from "/js/core.js";
import { de, sayBtn, speak, prefetch, stopSpeaking, LEVELS } from "./common.js";
import { SayMic, sayKey, spokenMatch, frameMatch, speechStats } from "./saycheck.js";

const KEY_SPACE = `<span class="kbd">Space</span>`, KEY_ENTER = `<span class="kbd">↵</span>`;
const wordCount = (t) => sayKey(t).split(" ").filter(Boolean).length;
const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const dayOf = (ts) => new Date(ts * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
const upper = (u) => LEVELS.indexOf(u.level) >= 3; // B2, C1: longer sentences are fair
const fromB1 = (u) => LEVELS.indexOf(u.level) >= 2;
/** A frame with its gaps drawn. */
const gapped = (t) => esc(t).replace(/…|_{3,}/g, `<span class="sd-gap">…</span>`);
/** A sentence to hear and read. */
const shown = (text, en = "") => `<div class="sd-say">${sayBtn(text)}<span class="de-text">${esc(text)}</span></div>${en ? `<div class="muted small">${esc(en)}</div>` : ""}`;

/* ======================= what there is to say ======================= */
/** The unit's lines: speak.lines, or (a unit without them yet) its useful phrases that are whole sentences. */
function unitLines(u) {
  const sp = u.speak || {};
  const lines = (sp.lines || []).filter((l) => l?.de);
  return lines.length ? lines : (sp.useful || []).filter((p) => p && !p.includes("…") && !p.includes(" / ")).map((p) => ({ de: p }));
}

const repeatItem = (l, label = "Repeat") => ({ mode: "repeat", label, de: l.de, targets: [l.de], frame: l.frame, inView: true, ask: shown(l.de, l.en) });
const frameItem = (l, gloss) => ({
  mode: "frame", label: "Make it yours", de: l.de, frame: l.frame,
  ask: `<div class="sd-say de-text">${gapped(l.frame)}</div><div class="muted small">Say a whole sentence of your own with this pattern.</div>`,
  reveal: gloss ? { label: "Show the English", html: `<span class="muted small">${esc(gloss)}</span>` } : null,
});

function linesItems(u) {
  const lines = unitLines(u), opener = u.speak?.opener;
  const items = [...lines.map((l) => repeatItem(l)), ...lines.filter((l) => l.frame?.includes("…")).map((l) => frameItem(l, l.en ? `As in: ${l.en}` : ""))];
  if (opener && lines.length) items.push({
    mode: "free", label: "Answer the opener", context: lines.map((l) => l.de).join(" "),
    ask: `<div>The conversation starts with this. Hear it, then answer in a sentence or two.</div>`,
    reveal: { label: "Hear the opener", say: opener, html: `<div class="sd-say">${sayBtn(opener)}<span class="de-text">${esc(opener)}</span></div>` },
  });
  return items;
}

// What to say when the conversation gets stuck. A frame's `de` is one way to finish it, for the Repeat pass.
const RESCUE = [
  { de: "Noch einmal, bitte.", en: "Once more, please." },
  { de: "Langsamer, bitte.", en: "Slower, please." },
  { de: "Wie bitte?", en: "Pardon?" },
  { de: "Ich verstehe das nicht.", en: "I don't understand that." },
  { frame: "Was bedeutet …?", gloss: "What does … mean?", word: true },
  { frame: "Wie sagt man … auf Deutsch?", gloss: "How do you say … in German?", de: "Wie sagt man das auf Deutsch?", en: "How do you say that in German?" },
  { de: "Einen Moment, bitte.", en: "One moment, please." },
];
const RESCUE_B1 = [
  { de: "Können Sie das bitte anders erklären?", en: "Could you explain that another way?" },
  { de: "Mir fällt das Wort nicht ein.", en: "I can't think of the word." },
  { frame: "Ich meine …", gloss: "I mean …", de: "Ich meine etwas anderes.", en: "I mean something else." },
];
function rescueItems(u, runs = 0) {
  // "Was bedeutet …?" is repeated with a word of this unit in it (a noun without its article)
  const nouns = (u.words || []).map((w) => String(w.de || "").match(/^(?:der|die|das) (\p{Lu}\p{L}{3,})$/u)?.[1]).filter(Boolean);
  const noun = nouns.length ? nouns[runs % nouns.length] : "Rechnung";
  const list = [...RESCUE, ...(fromB1(u) ? RESCUE_B1 : [])].map((p) => (p.word ? { ...p, de: `Was bedeutet ${noun}?`, en: `What does ${noun} mean?` } : p));
  return [...list.map((p) => repeatItem(p)), ...list.filter((p) => p.frame).map((p) => frameItem(p, p.gloss))];
}

/** A gap exercise as the whole sentence(s) to say: its gaps filled with each answer, hints in brackets left out. Nothing
    when the prompt is more than one plain sentence (a label, a source → target pair). */
function gapTargets(ex) {
  const p = String(ex.prompt || "").replace(/\s*\([^)]*\)/g, "");
  const gaps = (p.match(/_{3,}/g) || []).length;
  if (!gaps || /[:*→]/.test(p)) return [];
  return (ex.answers || []).map((a) => String(a).split(" | ")).filter((parts) => parts.length === gaps).map((parts) => {
    let k = 0;
    return p.replace(/_{3,}/g, () => { const w = parts[k++].trim(); return /^[–—-]$/.test(w) ? "" : w; }).replace(/\s+/g, " ").replace(/ ([.,!?;])/g, "$1").trim();
  });
}

// The same shuffle every time for one exercise (common.js keeps its own to itself).
function shuffled(list, seed) {
  const a = [...list];
  let s = seed || 1;
  for (let i = a.length - 1; i > 0; i--) { s = (s * 9301 + 49297) % 233280; const j = Math.floor((s / 233280) * (i + 1)); [a[i], a[j]] = [a[j], a[i]]; }
  return a;
}

/** One grammar exercise as a sentence to produce aloud, or null when it has none: read as exercise() in common.js reads it. */
function produceItem(ex, usable, seed) {
  const md = (t) => renderMarkdown(String(t || ""), { wordsOnly: true });
  let targets = [], ask = "", label = "Say it in German";
  if (ex.type === "translate" && ex.prompt) { targets = ex.answers || []; ask = `<div class="sd-en">${md(ex.prompt)}</div>`; }
  else if (ex.type === "transform" && ex.prompt) { targets = ex.answers || []; ask = `<div class="sd-en">${md(ex.prompt)}</div>`; label = "Change it and say it"; }
  else if (ex.type === "gap" && ex.en) { targets = gapTargets(ex); ask = `<div class="sd-en">${esc(ex.en)}</div><div class="de-text">${gapped(ex.prompt)}</div>`; label = "Say the whole sentence"; }
  else if (ex.type === "order" && ex.words?.length) {
    targets = ex.answers || [];
    ask = ex.en ? `<div class="sd-en">${esc(ex.en)}</div>`
      : `<div class="sd-words">${shuffled(ex.words.filter((w) => /[\p{L}\p{N}]/u.test(w)), seed).map((w) => `<span class="chip de-text">${esc(w)}</span>`).join("")}</div>`;
    label = ex.en ? label : "Put it in order and say it";
  }
  if (!targets.length || !usable(targets[0])) return null;
  targets = targets.filter(usable);
  return { mode: "produce", label, de: targets[0], targets, ask };
}

/** "Say it in German": 8 sentences from the unit's grammar, spread over its points and exercise types; a later run
    starts further down the list. A unit with next to none says its words' example sentences instead. */
function sayItems(u, runs = 0) {
  const limit = upper(u) ? 20 : 14;
  const usable = (t) => { const n = wordCount(t); return n >= 2 && n <= limit && !/[\d/…_|*→]/.test(t); }; // (Whisper writes a number as it likes)
  const TYPES = ["translate", "transform", "gap", "order"], seen = new Set();
  const perPoint = (u.grammar || []).map((g, gi) => {
    const byType = TYPES.map((t) => (g.exercises || []).filter((ex) => ex.type === t).map((ex, k) => produceItem(ex, usable, gi * 100 + k + 1)).filter(Boolean));
    const out = [];
    for (let r = 0; byType.some((b) => b[r]); r++) for (let t = 0; t < TYPES.length; t++) { const it = byType[(t + gi) % TYPES.length][r]; if (it) out.push(it); }
    return out;
  });
  const all = [];
  for (let r = 0; perPoint.some((p) => p[r]); r++) for (const p of perPoint) {
    if (!p[r] || seen.has(sayKey(p[r].de))) continue;
    seen.add(sayKey(p[r].de));
    all.push(p[r]);
  }
  const pick = (list, n) => list.length <= n ? list : Array.from({ length: n }, (_, i) => list[(runs * n + i) % list.length]);
  const items = pick(all, 8);
  if (all.length < 4) {
    const words = (u.words || []).filter((w) => w.ex && w.ex_en && usable(w.ex) && !seen.has(sayKey(w.ex)))
      .map((w) => ({ mode: "produce", label: "Say it in German", de: w.ex, targets: [w.ex], ask: `<div class="sd-en">${esc(w.ex_en)}</div>` }));
    items.push(...pick(words, 8 - items.length));
  }
  return items;
}

/** A text as its sentences (an abbreviation's or a date's full stop doesn't end one). */
function sentences(text) {
  const out = [];
  for (const p of String(text || "").match(/[^.!?…]+(?:[.!?…]+["“”»«)]*|$)\s*/g) || []) {
    const prev = out[out.length - 1];
    if (prev !== undefined && (/(?:\d|\b(?:z|B|d|h|u|a|Dr|Nr|Hr|Fr|St|ca|bzw|evtl|ggf|inkl|Mio|Mrd|Tel|Str))\.\s*$/.test(prev) || /^\s*\p{Ll}/u.test(p))) out[out.length - 1] = prev + p;
    else out.push(p);
  }
  return out.map((s) => s.trim()).filter(Boolean);
}

/** The unit's text for speaking: {speakers, lines, repeat}. speakers: who talks in it, in order (under two: not a
    dialogue). repeat: up to 8 short sentences spread over the text, to say with the text in view. */
function dialogueParts(u, runs = 0) {
  const lines = (u.text?.lines || []).filter((l) => l?.de);
  const speakers = [...new Set(lines.map((l) => l.who).filter(Boolean))];
  const isDialogue = speakers.length >= 2, max = isDialogue || !upper(u) ? 16 : 22;
  const cands = [];
  for (const l of lines) {
    const des = sentences(l.de), ens = sentences(l.en);
    if (isDialogue) {
      // a line as it is, or the first sentence of a long one
      if (wordCount(l.de) >= 2 && wordCount(l.de) <= max) cands.push({ who: l.who, de: l.de, en: l.en });
      else if (des.length > 1 && wordCount(des[0]) >= 3 && wordCount(des[0]) <= max) cands.push({ who: l.who, de: des[0], en: ens.length === des.length ? ens[0] : "" });
    } else des.forEach((s, k) => { if (wordCount(s) >= 3 && wordCount(s) <= max) cands.push({ de: s, en: ens.length === des.length ? ens[k] : "" }); });
  }
  const step = cands.length / 8;
  const repeat = cands.length <= 8 ? cands : Array.from({ length: 8 }, (_, i) => cands[Math.floor(i * step + (runs % Math.ceil(step)))]);
  return { speakers: isDialogue ? speakers : [], lines, repeat };
}

/** The scene with the learner as `me`: one item for each of their lines, led in by what the others say before it. */
const sceneLine = (x) => `<div class="sd-line"><span class="who">${esc(x.who || "")}</span><span class="sd-say">${sayBtn(x.de)}<span class="de-text">${esc(x.de)}</span></span></div>`;
function roleItems(lines, me) {
  const items = [];
  let lead = [];
  for (const l of lines) {
    if (l.who !== me) { lead.push(l); continue; }
    items.push({
      mode: "repeat", label: "Take a role", de: l.de, targets: [l.de], once: true, lead, me,
      ask: `<div class="sd-scene">${lead.map(sceneLine).join("")}
        <div class="sd-line sd-cue"><span class="who">${esc(me)} · you</span><span>${esc(l.en || "Your line")}</span></div></div>`,
      reveal: { label: "Show the line", html: `<div class="sd-say">${sayBtn(l.de)}<span class="de-text">${esc(l.de)}</span></div>`, shows: true },
    });
    lead = [];
  }
  if (lead.length && items.length) items[items.length - 1].tail = lead.slice(0, 2); // the answer to the learner's last line (not the rest of a scene a small role leaves early)
  return items;
}

/* ======================= one sentence at a time ======================= */
const micError = (e) => {
  const msg = e instanceof DOMException ? `Microphone: ${e.message}` : e?.message || "The microphone didn't answer";
  return `<span class="bad-text">${esc(msg)}</span>${/set up/.test(msg) ? ` <a href="#/de/speak">Set up voice</a>` : ""}`;
};
const QUIET = `<span class="muted">Didn't hear you: speak a little louder or closer</span>`;

/** What stood in a frame's gap, as it was heard (frameMatch gives it in lower case, without punctuation). */
function asSaid(heard, filled) {
  const orig = heard.trim().split(/\s+/), keys = orig.map(sayKey), want = filled.split(" ");
  if (keys.some((k) => !k || k.includes(" "))) return filled;
  for (let i = 0; i + want.length <= keys.length; i++)
    if (want.every((w, k) => keys[i + k] === w)) return orig.slice(i, i + want.length).join(" ").replace(/^[^\p{L}\p{N}]+|[^\p{L}\p{N}]+$/gu, "");
  return filled;
}

/** The runner of every drill but the short talk: `items` one at a time in `body`, each said into the microphone and
    checked; one skipped comes round once more at the end. end({n, ok, misheard?, missed?, read?, helped?, takes}) after
    the last (read: of those right, how many were said with the German in view, a repeat or after it was shown; helped:
    sentences whose help was opened; takes: every take, so takes over n says how many tries it needed).
    An item: {mode, label, ask, de, targets?, frame?, context?, inView?, reveal?: {label, html, say?, shows?}, lead?, once?}
    mode "repeat" / "produce": right when the words of one of `targets` were heard; "frame": the frame completed (or
    `de` itself); "free": two words or more. lead: lines the app speaks first (a role play); once: a miss doesn't come back. */
function runItems(env, body, items, { note = "", end }) {
  const gen = env.live, dead = () => env.live !== gen;
  const queue = items.map((it) => ({ it, again: false })), total = items.length;
  const right = new Set(), misheard = new Set(), readOff = new Set(), helped = new Set();
  let pos = 0, cur = null, phase = "ready", revealed = false, takes = 0, lastRead = false;
  let turn = 0; // the take or item under way: a take that comes back to another one is dropped
  let lead = 0; // the lines being spoken before a role-play line: anything else that speaks or records ends them

  body.innerHTML = `${note ? `<p class="muted small sd-note">${esc(note)}</p>` : ""}<div class="sd-item">
      <div class="sd-top"><span class="eyebrow sd-label"></span><span class="muted small sd-count"></span></div>
      <div class="sd-ask"></div><div class="sd-more"></div><div class="sd-heard" aria-live="polite"></div><div class="row-gap sd-acts"></div></div>`;
  const el = (c) => $(`.sd-${c}`, body);
  const acts = (html) => { el("acts").innerHTML = html; };
  const micBtn = (label) => `<button class="btn primary rec" type="button" data-sd="mic">${ICONS.mic}${label}${KEY_SPACE}</button>`;
  const revealBtn = () => (cur.it.reveal && !revealed ? `<button class="btn" type="button" data-sd="reveal">${esc(cur.it.reveal.label)}</button>` : "");
  const skipBtn = () => `<button class="btn ghost" type="button" data-sd="skip">${cur.it.once ? "Go on" : "Skip"}</button>`;
  const ready = (again = false, more = "") => { phase = "ready"; acts(`${micBtn(again ? "Try again" : "Say it")}${revealBtn()}${more}`); };
  const inView = () => !!(cur.it.inView || cur.seen);
  const targetRow = (t) => (inView() ? "" : `<div class="sd-say sd-target">${sayBtn(t)}<span class="de-text">${esc(t)}</span></div>`);

  const show = () => {
    cur = queue[pos];
    turn++; lead++;
    revealed = false;
    stopSpeaking();
    el("label").textContent = cur.it.label;
    el("count").textContent = cur.again ? `Once more · ${pos - total + 1} of ${queue.length - total}` : `${pos + 1} of ${total}`;
    el("ask").innerHTML = cur.it.ask;
    el("more").innerHTML = el("heard").innerHTML = "";
    ready();
    if (cur.it.lead?.length) playLead(cur.it.lead);
  };

  // The other speakers' lines, one after another, each lit while it is said.
  const playLead = async (lines) => {
    const my = ++lead, rows = $$(".sd-line:not(.sd-cue)", body), on = () => my === lead && !dead();
    for (let i = 0; i < lines.length && on(); i++) {
      rows.forEach((r, k) => r.classList.toggle("on", k === i));
      if (lines[i + 1]) prefetch(lines[i + 1].de);
      await speak(lines[i].de);
      if (on()) await sleep(250);
    }
    if (on()) rows.forEach((r) => r.classList.remove("on"));
  };

  const reveal = () => {
    const r = cur.it.reveal;
    if (!r || revealed) return;
    revealed = true;
    helped.add(cur.it);
    if (r.shows) cur.seen = true;
    el("more").innerHTML = r.html;
    $('[data-sd="reveal"]', body)?.remove();
    if (r.say) { lead++; speak(r.say); }
  };

  const say = async () => {
    if (phase === "rec") return env.mic.stop(); // a second press: done talking
    if (phase !== "ready") return; // (the microphone is opening, or Whisper is still writing the last take down)
    const my = ++turn, it = cur.it, n = wordCount(it.de || "");
    const reading = it.mode === "repeat" && inView(); // read off the page: no thinking time needed
    lead++;
    phase = "open";
    let got;
    try {
      got = await env.mic.take("say", {
        context: it.context ?? (it.mode === "frame" ? it.frame.replace(/…/g, " ") : it.targets.join(" ")),
        silenceMs: reading ? 1200 : 2200, maxSecs: it.mode === "free" ? 20 : reading ? Math.ceil(6 + n * 0.7) : 10 + n,
        onLevel: (v) => $(".rec.live", body)?.style.setProperty("--lvl", v.toFixed(2)),
        onState: (s) => {
          if (my !== turn || dead()) return;
          if (s === "rec") { phase = "rec"; acts(`<button class="btn rec live" type="button" data-sd="mic"><span class="rec-dot"></span>Stop${KEY_SPACE}</button>`); el("heard").innerHTML = `<span class="muted">Speak now…</span>`; }
          if (s === "hearing") { phase = "busy"; acts(`<button class="btn rec" type="button" aria-disabled="true">…</button>`); el("heard").innerHTML = `<span class="muted">Listening back…</span>`; }
        },
      });
    } catch (e) {
      if (my !== turn || dead()) return;
      el("heard").innerHTML = micError(e);
      return ready(true, skipBtn());
    }
    if (my !== turn || dead()) return;
    if (!got?.text?.trim()) { el("heard").innerHTML = QUIET; return ready(true, skipBtn()); }
    takes++;
    lastRead = it.mode !== "free" && (inView() || !!cur.model); // (said with the German in view: read, not produced)
    judge(got.text.trim());
  };

  const judge = (heard) => {
    const it = cur.it, said = `<span class="de-text">${esc(heard)}</span>`;
    let ok = false, marked = said, more = "", target = it.de;
    if (it.mode === "free") {
      ok = wordCount(heard) >= 2;
      if (!ok) more = `<div class="muted small">Say a little more: a whole sentence.</div>`;
    } else if (it.mode === "frame") {
      const f = frameMatch(heard, it.frame);
      ok = f.ok || spokenMatch(heard, [it.de]).ok;
      more = f.ok ? `<div class="muted small">In the gap: <span class="de-text">${esc(f.filled.map((x) => asSaid(heard, x)).join(" · "))}</span></div>`
        : ok ? "" : `<div class="muted small">Keep the words of the pattern and put your own in the gap. One way to say it:</div>${shown(it.de)}`;
      if (!ok) cur.model = true; // (a way to say it is in view from here on)
    } else {
      const m = spokenMatch(heard, it.targets);
      ok = m.ok || (!!it.frame && frameMatch(heard, it.frame).ok); // (a line with a gap for your own name or number: yours counts)
      target = m.target || it.de;
      if (!ok) marked = m.html || said;
      const row = targetRow(target); // (under the prompt, not with what was heard: the next take's "Speak now…" leaves it there)
      if (row) el("more").innerHTML = row;
      cur.seen = true; // the sentence is in view from here on: a second try is read off the page
      revealed = true;
    }
    if (ok) {
      phase = "right";
      right.add(it);
      lastRead ? readOff.add(it) : readOff.delete(it);
      el("heard").innerHTML = `<div class="ok-text sd-ok">${ICONS.check}${said}</div>${more}`;
      acts(`<button class="btn primary" type="button" data-sd="next">${pos === queue.length - 1 && !it.tail ? "Finish" : "Next"}${KEY_ENTER}</button>`);
    } else {
      el("heard").innerHTML = `<div class="sd-got" title="What Whisper heard${it.targets ? ", against the sentence" : ""}">${marked}</div>${more}`;
      ready(true, `${it.mode === "free" ? "" : `<button class="btn" type="button" data-sd="misheard">It misheard me</button>`}${skipBtn()}`);
    }
  };

  const next = () => {
    turn++; lead++;
    if (cur.it.tail && !cur.tailShown) { // a role play: the scene's last lines are the others', said before it ends
      cur.tailShown = true;
      phase = "right";
      stopSpeaking();
      el("ask").innerHTML = `<div class="sd-scene"><div class="sd-line sd-cue"><span class="who">${esc(cur.it.me)} · you</span><span class="de-text">${esc(cur.it.de)}</span></div>${cur.it.tail.map(sceneLine).join("")}</div>`;
      el("more").innerHTML = el("heard").innerHTML = "";
      acts(`<button class="btn primary" type="button" data-sd="next">Finish${KEY_ENTER}</button>`);
      return playLead(cur.it.tail);
    }
    if (++pos < queue.length) return show();
    stopSpeaking();
    // (which sentences weren't said right, for the teacher to look up: the first few)
    const missed = items.filter((it) => !right.has(it)).map((it) => String(it.de || it.ask || "").replace(/<[^>]*>/g, "").slice(0, 160)).filter(Boolean).slice(0, 8);
    end({ n: total, ok: right.size, ...(misheard.size ? { misheard: misheard.size } : {}), ...(missed.length ? { missed } : {}),
      read: [...right].filter((it) => readOff.has(it)).length, helped: helped.size, takes });
  };
  const skip = () => { if (!cur.again && !cur.it.once) queue.push({ it: cur.it, again: true }); next(); };
  const wasRight = () => { right.add(cur.it); misheard.add(cur.it); lastRead ? readOff.add(cur.it) : readOff.delete(cur.it); next(); };

  env.click = (b) => ({ mic: say, reveal, next, skip, misheard: wasRight })[b.dataset.sd]?.();
  env.keys = { space: () => { phase === "right" ? next() : say(); return true; }, enter: () => phase === "right" && (next(), true) };
  env.quiet = () => { lead++; };
  show();
}

/** A drill's last page: how it went, kept on the server (the list shows it from then on). */
function endDrill(env, body, kind, result, html, back) {
  const gen = env.live, { ctx } = env;
  body.innerHTML = `<div class="sd-end">${html}<div class="sd-heard small"></div>
    <div class="row-gap sd-acts"><button class="btn primary" type="button" data-sd="done">Done${KEY_ENTER}</button></div></div>`;
  const save = async () => {
    $(".sd-heard", body).innerHTML = "";
    try {
      const r = await de(`unit/${ctx.id}/speak-drill`, { kind, result });
      if (r?.speak_drills) ctx.d.speak_drills = r.speak_drills;
    } catch (e) {
      if (env.live !== gen) return;
      $(".sd-heard", body).innerHTML = `<span class="bad-text">Not saved: ${esc(e.message)}</span> <button class="btn" type="button" data-sd="save">Save again</button>`;
    }
  };
  env.click = (b) => ({ done: back, save })[b.dataset.sd]?.();
  env.keys = { space: () => false, enter: () => (back(), true) };
  env.quiet = null;
  save();
}
const saidHtml = (r) => `<div class="sd-result">${r.ok} of ${r.n} said</div>${r.misheard ? `<div class="muted small">${plural(r.misheard, "sentence")} counted as misheard.</div>` : ""}`;

/* ======================= the drills ======================= */
const runsOf = (ctx, kind) => ctx.d.speak_drills?.[kind]?.runs || 0;

function runDialogue(env, body, back) {
  const { u } = env.ctx, parts = dialogueParts(u, runsOf(env.ctx, "dialogue"));
  const finish = (r) => endDrill(env, body, "dialogue", r, saidHtml(r), back);
  if (!parts.speakers.length) return runItems(env, body, parts.repeat.map((l) => repeatItem(l, "Read it aloud")), { end: finish });
  const short = (who) => parts.lines.filter((l) => l.who === who && wordCount(l.de) <= 16).length;
  const mine = parts.speakers.reduce((a, b) => (short(b) > short(a) ? b : a));
  const start = (who) => runItems(env, body, roleItems(parts.lines, who), { end: finish }); // the result is this part's lines
  const pick = () => {
    stopSpeaking();
    body.innerHTML = `<div class="sd-item"><div class="sd-top"><span class="eyebrow">Take a role</span></div>
      <div class="sd-ask">Who are you? The app speaks the other part. At your lines you see the English and say the German.</div>
      <div class="row-gap sd-acts">${parts.speakers.map((who) => `<button class="btn${who === mine ? " primary" : ""}" type="button" data-sd="role" data-who="${esc(who)}">${esc(who)}${who === mine ? KEY_ENTER : ""}</button>`).join("")}</div></div>`;
    env.click = (b) => b.dataset.sd === "role" && start(b.dataset.who);
    env.keys = { space: () => false, enter: () => (start(mine), true) };
    env.quiet = null;
  };
  if (parts.repeat.length) runItems(env, body, parts.repeat.map((l) => repeatItem(l)), { end: pick });
  else pick();
}

/** The short talk's task: {limits, prompt, html}. Up to A2 the unit's writing task said aloud; from B1 its text retold. */
function talkPlan(ctx) {
  const { u, id } = ctx;
  const list = (points) => (points.length ? `<ul class="sd-points">${points.map((p) => `<li>${esc(p)}</li>`).join("")}</ul>` : "");
  const text = u.text;
  if (fromB1(u) && text?.lines?.length) {
    let guide = (text.questions || []).filter((q) => q.type !== "gap" && q.prompt && !/_{3,}/.test(q.prompt) && /\?\s*$/.test(q.prompt) && !/\bNICHT\b|^Was bedeutet/.test(q.prompt)).map((q) => q.prompt).slice(0, 5);
    if (guide.length < 3) {
      // no questions to go by: the unit's words that the text uses
      const body = text.lines.map((l) => l.de).join(" ").toLowerCase();
      guide = (u.words || []).map((w) => String(w.de || "").replace(/^(?:der|die|das) /, "")).filter((w) => w && !w.includes(" ") && body.includes(w.toLowerCase())).slice(0, 5);
    }
    return { limits: [120, 90, 60], prompt: `Retell: ${text.title || u.title}`.slice(0, 200),
      html: `<div>Retell the text${text.title ? ` <span class="de-text">${esc(text.title)}</span>` : ""} in your own words, without looking at it.</div>${list(guide)}
        <a class="small" href="#/de/unit/${id}/read">Read it again first</a>` };
  }
  const task = u.write?.task_en || "";
  const points = (u.write?.points?.length ? u.write.points : u.can_do || []).slice(0, 4);
  if (!task && !points.length) return null;
  return { limits: [45, 35, 25], prompt: (task || u.title_en || u.title || "").slice(0, 200),
    html: `<div>${task ? "This unit's writing task, said aloud instead of written." : `Talk about this unit's topic: ${esc(u.title_en || u.title || "")}.`}</div>
      ${task ? `<div class="sd-en">${esc(task)}</div>` : ""}${list(points)}` };
}

const clockText = (secs) => { const s = Math.ceil(secs); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
const takeStats = (t) => [plural(t.words, "word"), t.wpm ? `${t.wpm} words a minute` : "", plural(t.pauses, "pause")].filter(Boolean).join(" · ");
/** The first take against the last, in one sentence. */
function talkCompared(a, b) {
  if (!a.wpm || !b.wpm) return `${plural(a.words, "word")} in the first take, ${b.words} in the last.`;
  const pauses = a.pauses !== b.pauses ? `, with ${plural(b.pauses, "pause")} where there were ${a.pauses}` : "";
  return b.wpm > a.wpm ? `From ${a.wpm} words a minute in the first take to ${b.wpm} in the last${pauses}.`
    : `${a.wpm} words a minute in the first take, ${b.wpm} in the last${pauses}.`;
}

/** The short talk: the same thing said three times, each take with less time (the 4/3/2 technique). */
function runTalk(env, body, back) {
  const { ctx } = env, plan = talkPlan(ctx), gen = env.live, dead = () => env.live !== gen;
  const context = (ctx.u.words || []).map((w) => w.de).join(", ");
  const takes = [];
  let phase = "ready", turn = 0;
  body.innerHTML = `<div class="sd-ask">${plan.html}</div>
    <p class="muted small sd-note">Say the same thing three times, each time in less time. Saying it again faster is what makes it come more easily.</p>
    <div class="sd-takes"></div>
    <div class="sd-item"><div class="sd-top"><span class="eyebrow sd-label"></span><span class="muted small sd-count"></span></div>
      <div class="sd-clock"></div><div class="sd-heard" aria-live="polite"></div><div class="row-gap sd-acts"></div></div>`;
  const el = (c) => $(`.sd-${c}`, body);
  const acts = (html) => { el("acts").innerHTML = html; };
  const ready = (again = false) => {
    const limit = plan.limits[takes.length];
    phase = "ready";
    el("label").textContent = `Take ${takes.length + 1} of ${plan.limits.length}`;
    el("count").textContent = `${limit} seconds`;
    el("clock").textContent = clockText(limit);
    acts(`<button class="btn primary rec" type="button" data-sd="mic">${ICONS.mic}${again ? "Say it again" : "Start"}${KEY_SPACE}</button>`);
  };
  const take = async () => {
    if (phase === "rec") return env.mic.stop(); // done before the time is up
    if (phase !== "ready") return;
    const my = ++turn, limit = plan.limits[takes.length], mine = () => my === turn && !dead();
    phase = "open";
    let got;
    try {
      got = await env.mic.take("talk", {
        plain: false, silenceMs: 8000, maxSecs: limit, context,
        onLevel: (v) => $(".rec.live", body)?.style.setProperty("--lvl", v.toFixed(2)),
        onState: (s) => {
          if (!mine()) return;
          clearInterval(env.tick);
          if (s === "rec") {
            const t0 = performance.now();
            phase = "rec";
            env.tick = setInterval(() => { const c = el("clock"); if (c) c.textContent = clockText(Math.max(0, limit - (performance.now() - t0) / 1000)); }, 250);
            acts(`<button class="btn rec live" type="button" data-sd="mic"><span class="rec-dot"></span>Stop${KEY_SPACE}</button>`);
            el("heard").innerHTML = "";
          }
          if (s === "hearing") { phase = "busy"; acts(`<button class="btn rec" type="button" aria-disabled="true">…</button>`); el("heard").innerHTML = `<span class="muted">Listening back…</span>`; }
        },
      });
    } catch (e) {
      if (!mine()) return;
      clearInterval(env.tick);
      el("heard").innerHTML = micError(e);
      return ready(true);
    }
    if (!mine()) return;
    clearInterval(env.tick);
    if (!got?.text?.trim()) { el("heard").innerHTML = QUIET; return ready(true); }
    const st = speechStats(got.pcm, got.text);
    if (st.words < 5) {
      el("heard").innerHTML = `<span class="de-text">${esc(got.text)}</span><div class="muted small">Under five words: this take isn't counted. Say it again.</div>`;
      return ready(true);
    }
    takes.push({ limit, secs: st.secs, words: st.words, wpm: st.wpm, pauses: st.pauses, longest: st.longest, text: got.text.trim().slice(0, 300) });
    el("heard").innerHTML = "";
    el("takes").insertAdjacentHTML("beforeend", `<div class="sd-take"><div class="sd-top"><span class="eyebrow">Take ${takes.length}</span><span class="muted small">${takeStats(st)}</span></div>
      <div class="de-text">${esc(got.text)}</div></div>`);
    if (takes.length < plan.limits.length) return ready();
    endDrill(env, body, "talk", { prompt: plan.prompt, takes }, `<div class="sd-takes">${el("takes").innerHTML}</div>
      <table class="sd-table"><thead><tr><th>Take</th><th>Time allowed</th><th>Spoke for</th><th>Words</th><th>Words a minute</th><th>Pauses</th></tr></thead>
        <tbody>${takes.map((t, i) => `<tr><td>${i + 1}</td><td>${t.limit} s</td><td>${Math.round(t.secs)} s</td><td>${t.words}</td><td>${t.wpm || "—"}</td><td>${t.pauses}</td></tr>`).join("")}</tbody></table>
      <p>${esc(talkCompared(takes[0], takes[takes.length - 1]))}</p>`, back);
  };
  env.click = (b) => b.dataset.sd === "mic" && take();
  env.keys = { space: () => (take(), true), enter: () => false };
  env.quiet = null;
  ready();
}

// Each drill: its name on the list, a line on what it is, whether this unit has anything for it, and how it runs.
const simple = (kind, items, note = "") => (env, body, back) => runItems(env, body, items(env.ctx), { note, end: (r) => endDrill(env, body, kind, r, saidHtml(r), back) });
const isDialogue = (u) => dialogueParts(u).speakers.length > 0;
const DRILLS = {
  lines: { name: () => "Your lines", what: () => "This unit's sentences: repeat them, then make them your own.",
    has: (ctx) => unitLines(ctx.u).length > 0, run: simple("lines", (ctx) => linesItems(ctx.u)) },
  rescue: { name: () => "Rescue phrases", what: () => "What to say when you didn't catch something or a word is missing.",
    has: () => true, run: simple("rescue", (ctx) => rescueItems(ctx.u, runsOf(ctx, "rescue")), "Use these in the conversation: Claude will repeat, slow down or explain.") },
  say: { name: () => "Say it in German", what: () => "This unit's grammar out loud: sentences to build and say.",
    has: (ctx) => sayItems(ctx.u).length > 0, run: simple("say", (ctx) => sayItems(ctx.u, runsOf(ctx, "say"))) },
  dialogue: { name: (ctx) => (isDialogue(ctx.u) ? "Speak the dialogue" : "Read the text aloud"),
    what: (ctx) => (isDialogue(ctx.u) ? "Repeat its lines, then take a role: the app speaks the other part." : "Sentences from this unit's text, said one at a time."),
    has: (ctx) => { const p = dialogueParts(ctx.u); return p.speakers.length > 0 || p.repeat.length > 0; }, run: runDialogue },
  talk: { name: () => "Short talk", what: () => "The same short talk three times, each time in less time.", has: (ctx) => !!talkPlan(ctx), run: runTalk },
};

/* ======================= the step's cards ======================= */
const doneState = (s) => (!s?.ts ? "" : s.last?.n ? `${s.last.ok ?? 0} of ${s.last.n} · ${dayOf(s.ts)}` : dayOf(s.ts));
function talkState(s) {
  const wpm = (s?.last?.takes || []).map((t) => t.wpm).filter(Boolean);
  return wpm.length ? `Last time: ${wpm.join(", ")} words a minute` : s?.ts ? dayOf(s.ts) : "";
}
const drillRow = (ctx, kind, state) => `<div class="sd-row"><span class="sd-main"><span class="sd-name">${esc(DRILLS[kind].name(ctx))}</span><span class="muted small">${esc(DRILLS[kind].what(ctx))}</span></span>
  <span class="muted small sd-state">${esc(state)}</span><button class="btn" type="button" data-drill="${kind}">Start</button></div>`;

function listHtml(ctx, mission, sessions) {
  const done = ctx.d.speak_drills || {};
  const before = ["lines", "rescue", "say", "dialogue"].filter((k) => DRILLS[k].has(ctx));
  // the newest conversation that still has sentences to say again (a newer one without any doesn't hide it)
  const newest = sessions.filter((x) => x.resay > 0).reduce((a, b) => (!a || (b.ts || 0) > (a.ts || 0) ? b : a), null);
  return `${before.length ? `<section class="card sd-list"><div class="card-head"><h3>Before you talk</h3></div>${before.map((k) => drillRow(ctx, k, doneState(done[k]))).join("")}</section>` : ""}
    ${mission}
    <section class="card sd-list"><div class="card-head"><h3>After the conversation</h3></div>
      <div class="sd-row"><span class="sd-main"><span class="sd-name">Say it again</span>${newest?.resay > 0
        ? `<a class="small" href="#/de/speak/${esc(newest.id)}">${plural(newest.resay, "corrected sentence")} to say</a>`
        : `<span class="muted small">Appears after a conversation: the sentences Claude corrected, for you to say right.</span>`}</span></div>
      ${DRILLS.talk.has(ctx) ? drillRow(ctx, "talk", talkState(done.talk)) : ""}
    </section>`;
}

/** The step's drills as the learner sees them, for Tandem's teacher (unit.js's page context): {before, after}, each drill
    this unit has by its name with how it last went, and Say it again. sessions: as listHtml's. */
export function drillsLine(ctx, sessions = []) {
  const done = ctx.d.speak_drills || {};
  const one = (k) => { const s = done[k]; return `${DRILLS[k].name(ctx)}${s?.ts ? ` (${k === "talk" ? talkState(s) : doneState(s)})` : " (not done)"}`; };
  const newest = sessions.filter((x) => x.resay > 0).reduce((a, b) => (!a || (b.ts || 0) > (a.ts || 0) ? b : a), null);
  return { before: ["lines", "rescue", "say", "dialogue"].filter((k) => DRILLS[k].has(ctx)).map(one).join(", "),
    after: [`Say it again (${newest ? `${plural(newest.resay, "sentence")} to say` : "nothing yet"})`, ...(DRILLS.talk.has(ctx) ? [one("talk")] : [])].join(", ") };
}

/** The Speak step's cards in `host`: the drills before the conversation, `mission` (the step's own card, as HTML) and
    what comes after it. sessions: this unit's conversations, as GET sessions lists them. onChange(name | null): a drill
    was opened, or the list is back. open: a drill to open at once (the step's address pointed at it, ?part=<kind>): it
    waits for the learner's own Start of each take, as when they open it. Returns the cleanup, which lets go of the
    microphone. */
export function mountSpeakDrills(host, ctx, { mission = "", sessions = [], onChange = () => {}, open: first = "" } = {}) {
  // live: counts up whenever what is on the page is dropped, so a take or a voice that comes back late is ignored
  const env = { host, ctx, live: 0, mic: null, keys: null, click: null, quiet: null, tick: 0 };
  let held = false; // this Space press went to the microphone: its key-up is not the page's either
  const drop = () => {
    env.live++;
    clearInterval(env.tick);
    env.mic?.close(); // (a closed SayMic stays closed: each drill opens its own)
    env.mic = env.keys = env.click = env.quiet = null;
    stopSpeaking();
  };
  const list = () => { drop(); host.innerHTML = listHtml(ctx, mission, sessions); onChange(null); };
  const open = (kind) => {
    const d = DRILLS[kind];
    if (!d?.has(ctx)) return;
    drop();
    env.mic = new SayMic();
    host.innerHTML = `<section class="card sd-drill"><div class="card-head"><h3>${esc(d.name(ctx))}</h3>
      <button class="icon-btn" type="button" data-sd="back" title="Back to speaking" aria-label="Back to speaking">${ICONS.x}</button></div><div class="sd-body"></div></section>`;
    onChange(d.name(ctx));
    d.run(env, $(".sd-body", host), list);
    // The drill stands where three cards stood: when that leaves it above the window, bring it back into view.
    const card = host.firstElementChild, scroller = host.closest(".scroll");
    if (card && scroller && card.getBoundingClientRect().top < scroller.getBoundingClientRect().top) card.scrollIntoView({ block: "start" });
  };
  const onClick = (e) => {
    if (e.target.closest("[data-say]")) env.quiet?.(); // a listen button: the role play's own voice stops for it
    const start = e.target.closest("[data-drill]");
    if (start) return open(start.dataset.drill);
    const b = e.target.closest("[data-sd]");
    if (!b) return;
    if (b.dataset.sd === "back") { e.preventDefault(); return list(); }
    env.click?.(b);
  };
  // Space is the microphone and Enter is Next while a drill is open, unless the learner is typing somewhere.
  const onKey = (e) => {
    if (!env.keys || e.metaKey || e.ctrlKey || e.altKey) return;
    const t = e.target instanceof Element ? e.target : null;
    if (t?.closest("input, textarea, select, [contenteditable], #assistant") || document.querySelector(".modal-back")) return;
    if (e.code === "Space" || e.key === " ") {
      if (e.type === "keyup") { if (held) e.preventDefault(); held = false; return; }
      if (e.repeat) { if (held) e.preventDefault(); return; }
      if (env.keys.space()) { e.preventDefault(); held = true; } // (no scrolling, and no click on a button that has the focus)
    } else if (e.key === "Enter" && e.type === "keydown" && !e.repeat && !e.defaultPrevented) {
      if (t?.closest("a, button, summary") && !t.closest('[data-sd="mic"], [data-sd="reveal"], [data-say]')) return; // a focused link or button takes its own Enter
      if (env.keys.enter()) e.preventDefault();
    }
  };
  host.addEventListener("click", onClick);
  document.addEventListener("keydown", onKey);
  document.addEventListener("keyup", onKey);
  list();
  if (first && DRILLS[first]?.has(ctx)) open(first);
  return () => {
    host.removeEventListener("click", onClick);
    document.removeEventListener("keydown", onKey);
    document.removeEventListener("keyup", onKey);
    drop();
  };
}
