// Playground cards for listening: a recording with its own voice per speaker (questions, then the transcript), a
// dictation sentence by sentence, and ear training on minimal pairs. Nothing here shows the German before it's heard.
import { $, $$, esc, ICONS, toast } from "/js/core.js";
import { speak, prefetch, stopSpeaking, azureReady, castVoices, voiceCount, germanVoices, sayBtn, check, diffWords } from "../common.js";
import { questionSet, scoreLine, submitBar, cardTimer, clip, itemError, keepOf, answersSaid } from "./kit.js";

const FORMAT = { dialogue: ["Dialogue", "users"], interview: ["Interview", "users"], announcement: ["Announcement", "volume"],
  voicemail: ["Voicemail", "headphones"], radio: ["Radio", "globe"], story: ["Story", "book"] };
const VOICE_TIP = "More voices: System Settings → Accessibility → Spoken Content → System Voice → Manage Voices (German: Petra, Markus, Yannick…)";
const wait = (ms) => new Promise((ok) => setTimeout(ok, ms));

/* ---------- listening ---------- */

/** A recording read by a cast of German voices (the text stays hidden), questions, then the transcript to replay. */
function listening(body, spec, ctx) {
  const speakers = spec.speakers || [], lines = spec.lines, plays = spec.plays || 2;
  const names = new Set(speakers.map((s) => s.name));
  const whoOf = (ln) => (names.has(ln.who) ? ln.who : speakers[0]?.name || "");
  const [fmtLabel, fmtIcon] = FORMAT[spec.format] || FORMAT.dialogue;
  const prior = ctx.result?.answers || {};
  // (Tandem: the plays used and the picks made before, kept with the card, come back: a reload doesn't give plays back)
  const keep = ctx.done ? null : keepOf(ctx), kept = keep?.get() || {};
  let used = ctx.done ? prior.plays || 0 : Math.min(plays, Math.max(0, +kept.used || 0)), playing = false, run = 0, cast = castVoices(speakers);
  let picks = Array.isArray(kept.picks) ? kept.picks : spec.questions.map(() => null);
  const keepNow = () => keep?.set({ used, picks }, `Played ${used} of ${plays} times. ` +
    answersSaid(spec.questions.length, picks.map((p, i) => (Number.isInteger(p) ? `"${spec.questions[i].options[p] ?? ""}" (not checked yet)` : ""))));

  body.innerHTML = `${spec.setting ? `<p class="ls-setting">${ICONS.map}<span>${esc(spec.setting)}</span></p>` : ""}
    <p class="ls-tip muted small" hidden>${esc(VOICE_TIP)}</p>
    <div class="ls-player fmt-${esc(spec.format || "dialogue")}">
      <div class="ls-player-head"><span class="ls-format">${ICONS[fmtIcon] || ICONS.headphones}<span>${fmtLabel}</span></span>
        <span class="ls-timer-host"></span></div>
      <div class="ls-controls"><button type="button" class="btn primary ls-play"></button><span class="ls-count muted small" aria-live="polite"></span></div>
      <div class="ls-progress" aria-hidden="true"><i></i></div>
      ${speakers.length ? `<div class="ls-cast">${speakers.map((s) => `<span class="ls-who-chip" data-name="${esc(s.name)}"><b>${esc(s.name)}</b><span class="ls-voice muted"></span></span>`).join("")}</div>` : ""}
    </div>
    <div class="ls-qs"></div><div class="ls-end"></div>`;
  const btn = $(".ls-play", body), count = $(".ls-count", body), bar = $(".ls-progress i", body), end = $(".ls-end", body);

  const paintCast = () => $$(".ls-who-chip", body).forEach((c) => { $(".ls-voice", c).textContent = cast.get(c.dataset.name)?.label || ""; });
  // Fewer good voices of a gender than its speakers need (and under two): say where to get more. Only once the
  // voices have loaded, or an empty list would always ask.
  const tipCheck = () => {
    if (!germanVoices().length) return;
    const need = { f: 0, m: 0 }, have = voiceCount();
    speakers.forEach((s) => need[s.gender === "m" ? "m" : "f"]++);
    $(".ls-tip", body).hidden = !["f", "m"].some((g) => need[g] > have[g] && have[g] < 2);
  };
  const mark = (who, i) => {
    $$(".ls-who-chip", body).forEach((c) => c.classList.toggle("on", c.dataset.name === who));
    bar.style.width = i == null ? "0" : `${Math.round(((i + 1) / lines.length) * 100)}%`;
  };
  const paint = () => {
    const left = ctx.done || used < plays;
    btn.innerHTML = playing ? `${ICONS.stop}<span>Stop</span>` : left ? `${ICONS.play}<span>${ctx.done ? "Play again" : `Play ${used + 1} of ${plays}`}</span>` : `<span>No plays left</span>`;
    btn.disabled = !playing && !left;
    count.textContent = ctx.done ? "" : used ? `Played ${used} of ${plays}` : `You can play it ${plays === 1 ? "once" : `${plays} times`}`;
  };
  // Each play bumps `run`; a loop whose run is no longer current stops between lines.
  const stop = () => { run++; stopSpeaking(); playing = false; mark(null); paint(); };
  const playAll = async () => {
    const me = ++run;
    if (!ctx.done) { used++; keepNow(); } // stopping half-way still counts the play
    playing = true;
    cast = castVoices(speakers);
    paintCast(); tipCheck(); paint();
    let prev = null;
    for (let i = 0; i < lines.length; i++) {
      const who = whoOf(lines[i]);
      if (i) await wait(who === prev ? 350 : 800); // a breath within a turn, longer when the speaker changes
      if (me !== run) return;
      mark(who, i);
      const v = cast.get(who) || {}, nx = lines[i + 1] && (cast.get(whoOf(lines[i + 1])) || {});
      if (nx) prefetch(lines[i + 1].de, { voice: nx.voice, pitch: nx.pitch }); // ready by the time it's its turn
      await speak(lines[i].de, { voice: v.voice, pitch: v.pitch });
      if (me !== run) return;
      prev = who;
    }
    playing = false; mark(null); paint();
  };
  btn.onclick = () => (playing ? stop() : playAll());
  paintCast(); tipCheck(); paint();
  azureReady.then(() => { if (!playing) { cast = castVoices(speakers); paintCast(); tipCheck(); } }); // cast before Azure's status came

  // The transcript: click a line to hear it in its speaker's voice; EN shows its English.
  const transcript = () => `<div class="ls-script"><div class="ls-script-head"><span class="eyebrow">Transcript</span>
      <button type="button" class="btn small ls-en-all">Show all English</button></div>
    <ol class="ls-lines">${lines.map((ln, i) => `<li class="ls-line">${speakers.length > 1 ? `<span class="ls-who">${esc(whoOf(ln))}</span>` : ""}
      <button type="button" class="ls-say de-text" data-i="${i}" title="Hear this line">${esc(ln.de)}</button>
      ${ln.en ? `<button type="button" class="ls-en-btn" aria-expanded="false" title="English">EN</button><div class="ls-en muted small" hidden>${esc(ln.en)}</div>` : ""}</li>`).join("")}</ol></div>`;
  body.addEventListener("click", async (e) => {
    const say = e.target.closest(".ls-say");
    if (say) {
      if (playing) stop();
      const me = ++run, ln = lines[+say.dataset.i], v = (cast = castVoices(speakers)).get(whoOf(ln)) || {};
      $$(".ls-say.on", body).forEach((x) => x.classList.remove("on"));
      say.classList.add("on");
      await speak(ln.de, { voice: v.voice, pitch: v.pitch });
      if (me === run) say.classList.remove("on");
      return;
    }
    const en = e.target.closest(".ls-en-btn");
    if (en) { const box = en.nextElementSibling; box.hidden = !box.hidden; en.setAttribute("aria-expanded", String(!box.hidden)); return; }
    const all = e.target.closest(".ls-en-all");
    if (all) {
      const show = all.textContent.startsWith("Show");
      $$(".ls-en", body).forEach((x) => (x.hidden = !show));
      $$(".ls-en-btn", body).forEach((x) => x.setAttribute("aria-expanded", String(show)));
      all.textContent = show ? "Hide all English" : "Show all English";
    }
  });

  const qs = $(".ls-qs", body);
  if (ctx.done) {
    const picks = prior.picks || spec.questions.map(() => null);
    questionSet(qs, spec.questions, { prior: picks });
    const right = spec.questions.filter((q, i) => picks[i] === q.answer).length;
    end.innerHTML = scoreLine(right, spec.questions.length) + transcript();
    return () => { run++; stopSpeaking(); };
  }

  let clock = { stop() {} };
  const send = async ({ right, total, answers, missed }) => {
    clock.stop();
    if (playing) stop();
    const miss = missed.map((i) => { const q = spec.questions[i];
      return `Q${i + 1} "${q.prompt}": ${answers[i] == null ? "no answer" : `chose "${q.options[answers[i]]}"`}, right "${q.options[q.answer]}"`; });
    const result = {
      score: right / total,
      summary: clip(`${right}/${total} right (${spec.format || "dialogue"}, played ${used} of ${plays} times).` + (miss.length ? ` Missed: ${miss.join("; ")}` : "")),
      answers: { picks: answers, plays: used },
      missed_topics: miss.length ? (spec.focus || []).slice(0, 2) : [],
    };
    const go = async () => {
      end.innerHTML = `<div class="pg-working"><span class="spark spin">${ICONS.spark}</span>Saving…</div>`;
      try { await ctx.submit(result); }
      catch (e) { end.innerHTML = `<div class="msg-error">${esc(e.message)}</div><div class="pg-sub"></div>`; submitBar($(".pg-sub", end), { label: "Try again", onClick: go }); }
    };
    await go();
  };
  const set = questionSet(qs, spec.questions, { onCheck: send, picked: picks, onPick: (p) => { picks = p; keepNow(); } });
  if (keep && !kept.picks) keepNow();
  paint();
  clock = cardTimer($(".ls-timer-host", body), spec, ctx, () => set.check(), "");
  return () => { run++; clock.stop(); stopSpeaking(); };
}

/* ---------- dictation ---------- */

/** Hear each sentence (normal or slow), write it; all checked together, forgivingly, then word by word. */
function dictation(body, spec, ctx) {
  const sents = spec.sentences;
  const answers = ctx.result?.answers || [];
  const play = (i, slow) => `<button type="button" class="btn small ls-hear" data-i="${i}" ${slow ? `data-slow="1" title="Slowly"` : `title="Listen"`}>${ICONS.volume}<span>${slow ? "Slow" : "Play"}</span></button>`;
  body.innerHTML = `<div class="ls-top"><span class="ls-timer-host"></span></div>
    <ol class="ls-dict">${sents.map((s, i) => {
      const a = answers[i] || {};
      return `<li class="ls-row ${ctx.done ? (a.ok ? "is-right" : "is-wrong") : ""}"><div class="ls-row-play">${play(i)}${play(i, true)}</div>
        ${ctx.done ? `<div class="ls-given">${a.ok ? ICONS.check : ICONS.x} ${a.ok ? `<span class="de-text">${esc(a.given)}</span>` : diffWords(a.given || "", s)}
            ${a.note ? `<div class="muted small">${a.note}</div>` : ""}${!a.ok ? `<div class="small"><span class="muted">Right:</span> <b class="de-text">${esc(s)}</b></div>` : ""}</div>`
        : `<label class="ls-input"><span class="ls-sr">Sentence ${i + 1}</span><input type="text" class="free-in de-text" data-i="${i}" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="Write what you hear"></label>`}</li>`;
    }).join("")}</ol>
    ${ctx.done ? scoreLine(answers.filter((a) => a?.ok).length, sents.length) : `<div class="pg-sub"></div>`}`;

  let run = 0;
  body.addEventListener("click", async (e) => {
    const b = e.target.closest(".ls-hear");
    if (!b) return;
    const me = ++run;
    $$(".ls-hear.on", body).forEach((x) => x.classList.remove("on"));
    b.classList.add("on");
    await speak(sents[+b.dataset.i], { rate: b.dataset.slow ? 0.7 : undefined });
    if (me === run) b.classList.remove("on");
  });
  if (ctx.done) return () => { run++; stopSpeaking(); };

  const inputs = $$("input[data-i]", body);
  // (Tandem: what was written before, kept with the card, comes back: kit.js keepOf)
  const keep = keepOf(ctx), kept = keep?.get()?.written || [];
  inputs.forEach((inp, i) => { inp.value = String(kept[i] || ""); });
  const keepNow = () => keep?.set({ written: inputs.map((x) => x.value) },
    answersSaid(sents.length, inputs.map((x) => (x.value.trim() ? `"${clip(x.value.trim(), 80)}" (not checked yet)` : "")), "written"));
  body.addEventListener("input", (e) => { if (e.target.matches("input[data-i]")) keepNow(); });
  if (keep && !kept.length) keepNow();
  inputs.forEach((inp, i) => inp.addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    inputs[i + 1] ? inputs[i + 1].focus() : bar.button.click();
  }));
  let sent = false, clock = { stop() {} };
  const finish = async () => {
    if (sent) return;
    sent = true;
    try {
      const res = sents.map((s, i) => { const given = inputs[i].value.trim(), r = check(given, [s]); return { given, ok: r.ok, note: r.note || "" }; });
      const right = res.filter((r) => r.ok).length;
      const wrong = res.map((r, i) => (r.ok ? null : `${i + 1}. "${sents[i]}" → wrote "${r.given || "(nothing)"}"`)).filter(Boolean);
      clock.stop();
      stopSpeaking();
      await ctx.submit({
        score: right / sents.length,
        summary: clip(`Dictation: ${right}/${sents.length} sentences right.` + (wrong.length ? ` Wrong: ${wrong.join("; ")}` : "")),
        answers: res,
        // A sentence written wrong becomes a review card (spelling and hearing, so no grammar topic is blamed).
        errors: res.map((r, i) => (r.ok ? null : itemError("", r.given, sents[i]))).filter(Boolean),
        missed_topics: wrong.length ? (spec.focus || []).slice(0, 1) : [],
      });
    } catch (e) { sent = false; throw e; }
  };
  const bar = submitBar($(".pg-sub", body), { label: "Check all", onClick: finish });
  clock = cardTimer($(".ls-timer-host", body), spec, ctx, () => finish().catch((e) => toast(e.message)), "");
  return () => { run++; clock.stop(); stopSpeaking(); };
}

/* ---------- ear training ---------- */

/** Minimal pairs: hear one word, pick which it was; checked at once, both words to replay after. */
function ear(body, spec, ctx) {
  const pairs = spec.pairs;
  // (Tandem: the pairs answered before, kept with the card, come back answered: kit.js keepOf)
  const keep = ctx.done ? null : keepOf(ctx), kept = keep?.get()?.picks || [];
  const picks = ctx.done ? [...(ctx.result?.answers?.picks || pairs.map(() => null))]
    : pairs.map((p, i) => (Number.isInteger(kept[i]) && kept[i] >= 0 && kept[i] < p.options.length ? kept[i] : null));
  const keepNow = () => keep?.set({ picks: [...picks] }, answersSaid(pairs.length, picks.map((k, i) => (k == null ? ""
    : `"${pairs[i].options[k]}" (${k === pairs[i].answer ? "right" : "wrong"})`))));
  body.innerHTML = `<div class="ls-top"><span class="muted small">Listen, then pick the word you heard.</span><span class="ls-timer-host"></span></div>
    <ol class="ls-ear">${pairs.map((p, i) => `<li class="ls-pair" data-i="${i}">
      <button type="button" class="btn small ls-hear" data-i="${i}" aria-label="Play word ${i + 1}">${ICONS.volume}<span>Play</span></button>
      <div class="pg-opts ls-opts">${p.options.map((o, k) => `<span class="ls-opt-wrap"><button type="button" class="option pg-opt ls-opt" data-k="${k}"><span class="de-text">${esc(o)}</span></button><span class="ls-replay"></span></span>`).join("")}</div>
      <span class="ls-mark"></span></li>`).join("")}</ol><div class="ls-end"></div>`;
  const end = $(".ls-end", body);

  // An answered pair: marked right or wrong, its buttons locked, and each word playable on its own.
  const settle = (i) => {
    const li = $(`.ls-pair[data-i="${i}"]`, body), p = pairs[i], ok = picks[i] === p.answer;
    li.classList.add(ok ? "is-right" : "is-wrong");
    $(".ls-mark", li).innerHTML = picks[i] == null ? `${ICONS.x}<span class="small muted">no answer</span>` : ok ? ICONS.check : ICONS.x;
    $$(".ls-opt", li).forEach((b, k) => {
      b.disabled = true;
      b.classList.add(k === p.answer ? "right" : k === picks[i] ? "wrong" : "dim");
      b.nextElementSibling.innerHTML = sayBtn(p.options[k], `Hear “${p.options[k]}”`);
    });
  };
  const score = () => pairs.filter((p, i) => picks[i] === p.answer).length;

  let run = 0, sent = false, clock = { stop() {} };
  body.addEventListener("click", async (e) => {
    const h = e.target.closest(".ls-hear");
    if (h) {
      const me = ++run, p = pairs[+h.dataset.i];
      $$(".ls-hear.on", body).forEach((x) => x.classList.remove("on"));
      h.classList.add("on");
      await speak(p.options[p.answer]);
      if (me === run) h.classList.remove("on");
      return;
    }
    const b = e.target.closest(".ls-opt");
    if (!b || ctx.done || sent) return;
    const i = +b.closest(".ls-pair").dataset.i;
    if (picks[i] != null) return;
    picks[i] = +b.dataset.k;
    settle(i);
    keepNow();
    if (picks.every((x) => x != null)) finish();
  });
  if (!ctx.done) { picks.forEach((k, i) => { if (k != null) settle(i); }); if (!kept.length) keepNow(); }

  if (ctx.done) {
    pairs.forEach((_, i) => settle(i));
    end.innerHTML = scoreLine(score(), pairs.length);
    return () => { run++; stopSpeaking(); };
  }

  async function finish() {
    if (sent) return;
    sent = true;
    clock.stop();
    pairs.forEach((_, i) => { if (picks[i] == null) settle(i); });
    const right = score();
    const confused = pairs.map((p, i) => (picks[i] === p.answer ? null
      : `heard "${p.options[p.answer]}", ${picks[i] == null ? "no answer" : `picked "${p.options[picks[i]]}"`}`)).filter(Boolean);
    const result = {
      score: right / pairs.length,
      summary: clip(`Ear training: ${right}/${pairs.length} right.` + (confused.length ? ` Confused: ${confused.join("; ")}` : "")),
      answers: { picks: [...picks] },
      missed_topics: confused.length ? (spec.focus || []).slice(0, 2) : [],
    };
    const go = async () => {
      end.innerHTML = scoreLine(right, pairs.length);
      try { await ctx.submit(result); }
      catch (e) { end.innerHTML += `<div class="msg-error">${esc(e.message)}</div><div class="pg-sub"></div>`; submitBar($(".pg-sub", end), { label: "Try again", onClick: go }); }
    };
    await go();
  }
  clock = cardTimer($(".ls-timer-host", body), spec, ctx, finish, "");
  return () => { run++; clock.stop(); stopSpeaking(); };
}

export const renderers = { listening, dictation, ear };
