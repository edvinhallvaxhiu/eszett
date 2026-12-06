// The pieces Playground cards are built from: comprehension questions, a recorder that transcribes on the Mac,
// a pictured figure, a timer, the assessment Claude writes for free answers, and the submit bar.
// Each card type (read.js, listen.js, speak.js, write.js, practice.js) renders with these, so every card looks and
// behaves alike. A card renders twice in its life: open (the learner works on it) and done (with its result).
import { $, $$, esc, ICONS, renderMarkdown, toast, ring } from "/js/core.js";
import { de, sayBtn, diffWords, bandName, check } from "../common.js";
import { Mic, hear } from "../mic.js";
import { scoreClass } from "./index.js";

export const pct = (x) => `${Math.round((x || 0) * 100)}%`;
/** A line for the teacher's summary, cut to n characters. */
export const clip = (s, n = 400) => (s.length > n ? s.slice(0, n - 1) + "…" : s);
/** A report's summary within n characters, cutting only its middle (Claude's own summary): the head (what it was) and the
    tail (what wasn't covered, how fixing their own mistakes went) always reach the teacher. */
export const fitSummary = (head, middle, tail, n = 700) => head + clip(middle, Math.max(40, n - head.length - tail.length)) + tail;

/** Comprehension questions: options to pick, all checked together. opts.prior: the answers of a done card (shown
    checked); opts.picked: the picks of an open card kept from before (shown picked, not checked); opts.onPick(picks)
    after each pick; opts.onCheck({right, total, answers, missed}) once checked. Returns {check(), get complete()}. */
export function questionSet(host, questions, { prior = null, picked = null, onPick, onCheck, label = "Check answers", start = 1 } = {}) {
  const picks = prior ? [...prior] : questions.map((q, i) => (Number.isInteger(picked?.[i]) && picked[i] >= 0 && picked[i] < q.options.length ? picked[i] : null));
  host.innerHTML = `<ol class="pg-qs" start="${start}">${questions.map((q, i) => `<li class="pg-q" data-i="${i}">
      <div class="pg-q-prompt">${renderMarkdown(q.prompt)}</div>
      <div class="pg-opts ${q.options.length === 2 ? "two" : ""}">${q.options.map((o, k) =>
        `<button type="button" class="option pg-opt" data-k="${k}"><span class="opt-text">${esc(o)}</span></button>`).join("")}</div>
      <div class="pg-q-explain small" hidden></div></li>`).join("")}</ol>
    ${prior ? "" : `<div class="pg-actions"><button type="button" class="btn primary pg-check" disabled>${esc(label)}</button><span class="muted small pg-left">${questions.length} to answer</span></div>`}`;
  let checked = false;
  const paint = () => $$(".pg-q", host).forEach((li, i) => $$(".pg-opt", li).forEach((b, k) => b.classList.toggle("picked", picks[i] === k)));
  const check = () => {
    if (checked) return;
    checked = true;
    let right = 0;
    const missed = [];
    $$(".pg-q", host).forEach((li, i) => {
      const q = questions[i], ok = picks[i] === q.answer;
      if (ok) right++; else missed.push(i);
      li.classList.add(ok ? "is-right" : "is-wrong");
      $$(".pg-opt", li).forEach((b, k) => { b.disabled = true; b.classList.add(k === q.answer ? "right" : k === picks[i] ? "wrong" : "dim"); });
      if (q.explain) { const ex = $(".pg-q-explain", li); ex.hidden = false; ex.innerHTML = renderMarkdown(q.explain); }
    });
    $(".pg-actions", host)?.remove();
    onCheck?.({ right, total: questions.length, answers: [...picks], missed });
  };
  if (prior) { paint(); check(); return { check, complete: true }; }
  const count = () => {
    const left = picks.filter((p) => p === null).length;
    $(".pg-check", host).disabled = left > 0;
    $(".pg-left", host).textContent = left ? `${left} to answer` : "All answered";
  };
  host.addEventListener("click", (e) => {
    const b = e.target.closest(".pg-opt");
    if (!b || checked) return;
    const i = +b.closest(".pg-q").dataset.i;
    picks[i] = +b.dataset.k;
    paint();
    count();
    onPick?.([...picks]);
  });
  if (picks.some((p) => p !== null)) { paint(); count(); }
  $(".pg-check", host).onclick = check;
  return { check, get complete() { return picks.every((p) => p !== null); } };
}

/** A dropdown per row (match a paragraph to a heading, a situation to an ad, a statement to a person). cls and attrs
    add to the <select> (attrs: trusted HTML attributes). */
export function matchSelect(choices, value = null, { none = false, disabled = false, cls = "", attrs = "" } = {}) {
  return `<select class="pg-select ${cls}" ${attrs} ${disabled ? "disabled" : ""}><option value="">Choose…</option>
    ${none ? `<option value="-1" ${value === -1 ? "selected" : ""}>None of them</option>` : ""}
    ${choices.map((c, k) => `<option value="${k}" ${value === k ? "selected" : ""}>${esc(c)}</option>`).join("")}</select>`;
}

/* ---------- the microphone ---------- */
// One microphone for every recorder on the page, opened on the first take and closed when the last recorder goes.
let mic = null, micOpening = null, users = 0, active = null, warmed = 0;
async function openMic() {
  if (mic?.ctx) return mic;
  if (!micOpening) micOpening = (async () => { const m = new Mic({}); await m.open(); mic = m; return m; })().finally(() => (micOpening = null));
  return micOpening;
}
export function closeMic() { mic?.cancelRecording(); mic?.close(); mic = null; }

/* ---------- a canvas behind another of Tandem's cards (playground.js park) ----------
   Asleep, a canvas keeps its cards as they are, but nothing of it runs: a take being recorded ends (and is transcribed
   as if Stop was pressed), the microphone is let go (the next take opens it again), and the countdowns stand still until
   it comes forward, those of a card drawn while it sleeps (the teacher's next one) too. A conversation can't sleep:
   talkingIn says one is live, or starting, and the canvas isn't left while it is. */
const clocks = new Set(); // the countdowns running: {host, pause(), resume()}
const asleep = new Set(); // the canvases asleep (their stage)
const talks = new Set(); // the elements of the conversations under way (a role-play's body)
const sleeping = (el) => [...asleep].some((root) => root.contains(el));
export const talkingIn = (root) => [...talks].some((el) => root.contains(el));
export function talkStarted(el) { talks.add(el); }
export function talkEnded(el) { talks.delete(el); }
/** Whether el is on a canvas asleep behind another card (what it would start now waits, or doesn't start). */
export const isAsleep = (el) => sleeping(el);
export function pauseCards(root) {
  asleep.add(root);
  if (active?.host && root.contains(active.host)) active.stop();
  // (once the take has come back from the microphone: closing it before would cut it off)
  setTimeout(() => { if (mic && !active) { mic.close(); mic = null; } }, 50);
  for (const c of clocks) if (root.contains(c.host)) c.pause();
}
export function resumeCards(root) { asleep.delete(root); for (const c of clocks) if (root.contains(c.host)) c.resume(); }

/** Record the learner and transcribe it on the Mac (Whisper). onText({text, secs}) after each take; the learner can
    record again. opts: maxSecs, silenceMs (a pause this long ends the take; long for monologues), plain + context (one
    word or sentence: Whisper writes what it heard), label. Returns {stop(), destroy()}. */
export function recorder(host, { maxSecs = 120, silenceMs = 3500, plain = false, context = "", label = "Record", onText, onState } = {}) {
  users++;
  host.classList.add("pg-rec");
  host.innerHTML = `<button type="button" class="btn primary rec pg-rec-btn">${ICONS.mic}<span>${esc(label)}</span></button>
    <span class="pg-rec-status muted small"></span>`;
  const btn = $(".pg-rec-btn", host), status = $(".pg-rec-status", host);
  let state = "idle", t0 = 0, tick = null, dead = false;
  const set = (s, text = "") => {
    state = s;
    host.dataset.state = s;
    btn.classList.toggle("live", s === "recording");
    btn.innerHTML = s === "recording" ? `<span class="rec-dot"></span><span>Stop</span>` : s === "hearing" ? `<span class="spark spin">${ICONS.spark}</span><span>Transcribing…</span>` : `${ICONS.mic}<span>${esc(s === "idle-again" ? "Record again" : label)}</span>`;
    btn.disabled = s === "hearing";
    status.textContent = text;
    onState?.(s);
  };
  // Whisper starts warming once for a card's recorders (a shadowing card has ten), not once each.
  if (Date.now() - warmed > 60000) { warmed = Date.now(); de("voice/warm", {}).catch(() => {}); }
  const me = { host };
  btn.onclick = async () => {
    if (state === "recording") return mic?.stopRecording();
    if (state !== "idle" && state !== "idle-again") return; // opening the mic, or transcribing
    set("opening");
    btn.disabled = true;
    try { await openMic(); } catch (e) { set("idle"); return toast("The microphone isn't available: " + e.message); }
    if (dead) { if (!users) closeMic(); return; } // the card went while the mic opened: it mustn't stay on
    if (active && active !== me) { active.stop(); await new Promise((r) => setTimeout(r, 50)); } // another take ends first
    active = me;
    me.stop = () => mic?.stopRecording();
    btn.disabled = false;
    mic.opts.onLevel = (x) => { if (state === "recording") btn.style.setProperty("--lvl", x.toFixed(2)); };
    set("recording", "Listening… press Stop when you're done");
    t0 = Date.now();
    clearInterval(tick);
    tick = setInterval(() => { status.textContent = `${Math.round((Date.now() - t0) / 1000)} s · press Stop when you're done`; }, 500);
    const take = await mic.record({ silenceMs, maxSecs });
    if (active === me) active = null;
    clearInterval(tick);
    btn.style.removeProperty("--lvl");
    if (dead) return;
    if (!take) return set("idle", "Nothing heard. Check the microphone and try again.");
    set("hearing");
    try {
      const { text } = await hear(take.pcm, "de", { plain, context });
      if (dead) return;
      if (!text.trim()) return set("idle", "Nothing understood. Try again, a little louder?");
      set("idle-again", "");
      onText?.({ text: text.trim(), secs: Math.round(take.secs) });
    } catch (e) { set("idle", ""); toast(e.message); }
  };
  set("idle");
  return {
    stop: () => { if (state === "recording") mic?.stopRecording(); },
    destroy: () => {
      if (dead) return;
      dead = true;
      clearInterval(tick);
      if (active === me) { active = null; mic?.cancelRecording(); }
      if (--users === 0) closeMic();
    },
  };
}

/* ---------- pictures ---------- */
/** A card's picture with its credit (Wikimedia Commons). img: {file, credit, license, source}. */
export function figure(img, ctx, cls = "") {
  if (!img?.file) return `<div class="pg-fig missing ${cls}"><span class="muted small">Finding a photo…</span></div>`;
  return `<figure class="pg-fig ${cls}"><img src="${esc(ctx.imageUrl(img.file))}" alt="${esc(img.want || "")}" loading="lazy">
    <figcaption class="muted">${esc(img.credit || "")}${img.license ? ` · ${esc(img.license)}` : ""}${img.source ? ` · <a href="${esc(img.source)}" target="_blank" rel="noopener">Wikimedia Commons</a>` : ""}</figcaption></figure>`;
}

/* ---------- time ---------- */
/** A countdown chip; onEnd() at zero. Returns {stop(), elapsed()}. */
export function timer(host, secs, { onEnd, label = "" } = {}) {
  let t0 = Date.now(), held = 0; // (held: since when it stands still, behind another of Tandem's cards)
  const ran = () => (held || Date.now()) - t0;
  host.classList.add("pg-timer");
  const paint = () => {
    const left = Math.max(0, secs - Math.floor(ran() / 1000));
    host.innerHTML = `${ICONS.clock}<span>${label ? esc(label) + " " : ""}${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}</span>`;
    host.classList.toggle("low", left <= 30);
    if (!left) { stop(); onEnd?.(); }
  };
  let iv = null;
  const me = { host,
    pause: () => { if (held) return; held = Date.now(); clearInterval(iv); },
    resume: () => { if (!held) return; t0 += Date.now() - held; held = 0; iv = setInterval(paint, 1000); paint(); } };
  function stop() { clearInterval(iv); clocks.delete(me); }
  clocks.add(me);
  // (a card drawn on a canvas asleep: its clock starts held, and runs once the canvas comes forward)
  if (sleeping(host)) held = t0;
  else iv = setInterval(paint, 1000);
  paint();
  return { stop, elapsed: () => Math.round(ran() / 1000) };
}
/** An open card's exam clock (spec.timer) in host; at zero, onEnd() checks what's there and submits it. In Tandem the
    canvas is told first (ctx.timeUp): the card is checked as before, but its report waits for the learner's own Submit
    (R14: nothing goes to the teacher that they didn't press). A card without one (or a done card) gets a clock that does
    nothing. Returns {stop(), elapsed()}. */
export function cardTimer(host, spec, ctx, onEnd, label = "Time left") {
  if (ctx.done || !spec.timer || !host) return { stop() {}, elapsed() {} };
  return timer(host, spec.timer, { onEnd: () => { ctx.timeUp?.(); onEnd?.(); }, label });
}

/* ---------- Tandem: what the learner did on an open card, kept ----------
   A card of the teacher's keeps what the learner did on it while it is open (ctx.keep, the canvas's: Tandem's cards
   only; a Playground session's and a saved card's are as before), in the browser under the card's key: a reload, going
   to another card or another day, or leaving Tandem doesn't lose it, and the card is drawn again as it was. The teacher
   reads it too, with each message (the canvas's card_progress, R12): `said` is what the card says of it in a line or
   a few, their answers so far and which were checked right, never the key of what isn't answered. keep.get() -> the
   state the card kept, or null; keep.set(state, said). */
export const keepOf = (ctx) => ctx.keep || null;
/** "3 of 5 answered" and each answer as the teacher reads it: n. "their answer" (right / wrong / not checked yet). */
export function answersSaid(total, items, head = "answered") {
  const done = items.filter(Boolean);
  if (!done.length) return `Nothing ${head} yet (${total} to do).`;
  return clip(`${done.length} of ${total} ${head}: ` + items.map((x, i) => (x ? `${i + 1}. ${x}` : "")).filter(Boolean).join("; "), 900);
}

/* ---------- Claude's assessment of a free answer ---------- */
/** Ask Claude to assess an answer (writing, a spoken transcript). Shows a working line in `host` meanwhile. */
export async function assess(host, ctx, payload, { hold = false } = {}) {
  host.innerHTML = `<div class="pg-working"><span class="spark spin">${ICONS.spark}</span>Claude is reading your answer…</div>`;
  try {
    const fb = await ctx.assess(payload);
    host.innerHTML = feedback(fb, { hold: hold && (fb.errors || []).length > 0 });
    return fb;
  } catch (e) {
    host.innerHTML = `<div class="msg-error">${esc(e.message)}</div>`;
    throw e;
  }
}

/** The assessment as HTML: score, summary, the points covered, errors (wrong → right, why), corrected text, model.
    hold: the learner is about to fix their mistakes themselves (fixIt), so the corrections and the model wait. */
export function feedback(fb, { answer = "", hold = false } = {}) {
  if (!fb) return "";
  const errs = hold ? [] : fb.errors || [];
  // (a part's "better" is a correction too: a translation's verdicts show without it until the fix is done)
  if (hold) fb = { ...fb, corrected: "", model: "", items: (fb.items || []).map(({ better, ...it }) => it) };
  return `<div class="pg-fb">
    <div class="pg-fb-head">${ring(fb.score || 0, 48, 4, pct(fb.score))}<div><b>${fb.band ? `Shows about ${bandName(fb.band)}` : "Feedback"}</b>
      <div class="small">${esc(fb.summary || "")}</div></div></div>
    ${(fb.points || []).length ? `<ul class="pg-points">${fb.points.map((p) => `<li class="${p.met ? "met" : "unmet"}">${p.met ? ICONS.check : ICONS.x}<span>${esc(p.point)}${p.note ? ` <span class="muted">· ${esc(p.note)}</span>` : ""}</span></li>`).join("")}</ul>` : ""}
    ${(fb.items || []).length ? `<ol class="pg-items">${fb.items.map((it) => `<li class="${it.ok ? "met" : "unmet"}">${it.ok ? ICONS.check : ICONS.x}<span>${esc(it.note)}${it.better ? ` → <b class="de-text">${esc(it.better)}</b>` : ""}</span></li>`).join("")}</ol>` : ""}
    ${errs.length ? `<div class="pg-errs"><div class="eyebrow">To fix</div>${errs.map((e) => `<div class="pg-err"><span class="de-text"><del>${esc(e.wrong)}</del> → <ins>${esc(e.right)}</ins></span><span class="muted small">${esc(e.why)}</span></div>`).join("")}</div>` : ""}
    ${(fb.strengths || []).length ? `<div class="pg-strengths small"><b>Good:</b> ${fb.strengths.map(esc).join(" · ")}</div>` : ""}
    ${fb.corrected && answer && fb.corrected.trim() !== answer.trim() ? `<details class="pg-more"><summary>Your answer, corrected</summary><div class="de-text small">${diffWords(answer, fb.corrected)}</div></details>` : ""}
    ${fb.model ? `<details class="pg-more"><summary>A model answer</summary><div class="de-text pg-model">${esc(fb.model).replace(/\n/g, "<br>")} ${sayBtn(fb.model)}</div></details>` : ""}
  </div>`;
}

/** After the feedback: the learner corrects their own mistakes before the right forms are shown (doing the fix is what
    makes it stick). Each wrong phrase is in a box to edit, with why it's wrong; "Check" compares with the right form,
    forgivingly. Resolves {fixed, total, still: [{wrong, right, tried}]}, or null when there's nothing to fix. */
export function fixIt(host, errors) {
  const errs = (errors || []).filter((e) => e.wrong && e.right).slice(0, 8);
  if (!errs.length) return Promise.resolve(null);
  return new Promise((resolve) => {
    host.innerHTML = `<div class="pg-fix"><div class="eyebrow">Fix your mistakes</div>
      <p class="muted small">Correct each part yourself first: the right forms show once you've tried.</p>
      ${errs.map((e, i) => `<label class="pg-fix-row"><span class="muted small">${esc(e.why || e.topic || "")}</span>
        <input class="free-in pg-fix-in de-text" lang="de" spellcheck="false" autocomplete="off" data-i="${i}" value="${esc(e.wrong)}">
        <span class="pg-fix-res small"></span></label>`).join("")}
      <div class="pg-fix-sub"></div></div>`;
    const ins = $$(".pg-fix-in", host);
    ins.forEach((x, i) => x.addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); ins[i + 1] ? ins[i + 1].focus() : bar.button.click(); } }));
    ins[0]?.focus({ preventScroll: true });
    const bar = submitBar($(".pg-fix-sub", host), { label: "Check my fixes", extra: `<button type="button" class="btn small ghost pg-fix-skip">Show the answers</button>`,
      onClick: async () => finish(true) });
    $(".pg-fix-skip", host).onclick = () => finish(false);
    function finish(tried) {
      const res = errs.map((e, i) => ({ wrong: e.wrong, right: e.right, tried: ins[i].value.trim(), ok: tried && check(ins[i].value, [e.right]).ok }));
      ins.forEach((x, i) => {
        x.readOnly = true;
        x.closest(".pg-fix-row").classList.add(res[i].ok ? "is-right" : "is-wrong");
        x.nextElementSibling.innerHTML = res[i].ok ? `${ICONS.check} Richtig` : `<span class="muted">Right:</span> <b class="de-text">${esc(errs[i].right)}</b>`;
      });
      $(".pg-fix-sub", host).innerHTML = "";
      resolve({ fixed: res.filter((r) => r.ok).length, total: res.length, tried, still: res.filter((r) => !r.ok) });
    }
  });
}

/** A line for the teacher: how the learner did fixing their own mistakes. */
export const fixLine = (f) => (!f ? "" : !f.tried ? ` They didn't try to fix their ${f.total} errors (asked for the answers).`
  : ` Fixing their own errors afterwards: ${f.fixed}/${f.total} right` + (f.still.length ? `; still wrong: ${f.still.slice(0, 4).map((x) => `"${x.tried}" (right: "${x.right}")`).join("; ")}.` : "."));

/** A wrong item as an error, which becomes one of the learner's review cards (playground.py _record): the sentence as
    they had it and as it should be. A prompt with gaps (___) is filled both ways; otherwise their answer and the right
    one stand alone, and the prompt (an English sentence, an instruction) goes in why for context. */
export function itemError(prompt, given, right, { why = "", topic = "" } = {}) {
  const fill = (parts) => { const p = String(parts ?? "").split(" | "); let i = 0; return String(prompt).replace(/_{3,}/g, () => p[i++] ?? "…"); };
  const gapped = /_{3,}/.test(prompt || "");
  const wrong = gapped ? fill(given) : String(given ?? "").trim(), ok = gapped ? fill(right) : String(right ?? "").trim();
  if (!String(given ?? "").trim() || !ok) return null;
  return { wrong, right: ok, why: [gapped || !prompt ? "" : `Task: ${String(prompt).replace(/\s+/g, " ").slice(0, 200)}`, why].filter(Boolean).join(" · ").slice(0, 300), topic: topic || "" };
}

/** The line under a checked card: "4 of 5 right" and a verdict. */
export function scoreLine(right, total) {
  const s = total ? right / total : 0;
  return `<div class="pg-score ${scoreClass(s)}"><b>${right} of ${total} right</b><span class="muted small">${s >= 0.9 ? "Sehr gut!" : s >= 0.75 ? "Gut gemacht." : s >= 0.5 ? "Halfway there: look at what you missed." : "This one was hard: your teacher will come back to it."}</span></div>`;
}

/** The bar at the bottom of an open card: a primary button (and whatever else is passed), which disables itself and
    shows progress while onClick runs. */
export function submitBar(host, { label = "Submit", onClick, extra = "", disabled = false } = {}) {
  host.innerHTML = `<div class="pg-actions"><button type="button" class="btn primary pg-submit" ${disabled ? "disabled" : ""}>${esc(label)}</button>${extra}</div>`;
  const b = $(".pg-submit", host);
  b.onclick = async () => {
    b.disabled = true;
    const was = b.innerHTML;
    b.style.minWidth = `${b.offsetWidth}px`; // (the mark takes the label's place: the button keeps its width)
    b.innerHTML = `<span class="spark spin">${ICONS.spark}</span>`;
    try { await onClick(); } catch (e) { toast(e.message); b.disabled = false; b.innerHTML = was; }
  };
  return { enable(on = true) { b.disabled = !on; }, button: b };
}

/** Words of a German text a learner can click to hear (and only that: the reader's word popup needs a unit). */
export function sayable(text) {
  return `<span class="de-text">${esc(text)}</span> ${sayBtn(text)}`;
}
