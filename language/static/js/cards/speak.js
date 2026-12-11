// Playground cards for speaking: describe a picture, a role-play with a live partner, a short talk, question cards
// and shadowing. The learner records; Whisper (on the Mac) writes down what it heard; Claude assesses free answers,
// shadowing is compared with the sentence here. The role-play talks to the same Talk process as the Speak page.
import { $, $$, esc, ICONS, toast, apiHeaders } from "/js/core.js";
import { de, job, onServer, speak, stopSpeaking, sayBtn, check, diffWords, bandName, LEVELS, followEnd } from "../common.js";
import { MAX_SECS } from "../mic.js";
import { recorder, figure, timer, cardTimer, assess, feedback, fixIt, fixLine, scoreLine, submitBar, clip, fitSummary, talkStarted, talkEnded, isAsleep, keepOf, answersSaid } from "./kit.js";

const levelNum = (L) => LEVELS.indexOf(L) + 1; // A1 → 1 … C1 → 5; 0 for an unknown level
const said = (text, secs, written) => (text ? `<div class="sp-said"><div class="eyebrow">${written ? "What you wrote" : `What Whisper heard${secs ? ` · ${secs} s of speech` : ""}`}</div><p class="de-text">${esc(text)}</p></div>` : "");
const words = (s) => (String(s).trim().match(/\S+/g) || []).length;
const unmet = (fb) => (fb.points || []).filter((p) => !p.met).map((p) => p.point);

/* ---------- one take, assessed: the picture and the short talk ---------- */
/** o: top (the task's HTML), label, maxSecs, silenceMs, target (seconds to aim for), prep (seconds to prepare first),
    note (for Claude), kind (for the teacher's summary), canWrite (a "Write it instead" for when speaking isn't possible:
    it's assessed as writing). */
function monologue(body, spec, ctx, o) {
  const a = ctx.result?.answers || {};
  if (ctx.done) {
    body.innerHTML = o.top + said(a.transcript, a.secs, a.written) + (a.transcript ? "" : `<p class="muted small">Nothing was recorded.</p>`)
      + feedback(ctx.result?.feedback, { answer: a.transcript || "" });
    return;
  }
  body.innerHTML = `${o.top}<div class="sp-ctrl">
      <div class="sp-prep" ${o.prep ? "" : "hidden"}></div>
      <div class="sp-bar" ${o.prep ? "hidden" : ""}><div class="sp-rec"></div><span class="sp-target"></span><span class="sp-exam"></span></div>
      ${o.canWrite ? `<div class="sp-write" hidden><textarea class="write-box de-text sp-write-box" rows="6" maxlength="6000" placeholder="Schreiben Sie hier…" aria-label="Your answer, in writing"></textarea>
        <div class="sp-write-foot"><span class="muted small sp-wc"></span><button type="button" class="linklike small sp-mode" data-to="speak">Speak instead</button></div></div>
      <button type="button" class="linklike small sp-mode sp-offer" data-to="write">Can't speak right now? Write it instead</button>` : ""}
      <div class="sp-take"></div><div class="sp-sub"></div></div><div class="sp-out"></div>`;
  const ctrl = $(".sp-ctrl", body), out = $(".sp-out", body), bar = $(".sp-bar", body);
  let take = null, recState = "idle", target = null, prep = null, fb = null, going = null, timeUp = false, fix;
  // (Tandem: the last take, kept with the card, comes back to be sent: kit.js keepOf)
  const keep = keepOf(ctx), kept = keep?.get()?.take;
  const keepNow = () => keep?.set({ take }, take ? clip(`${take.written ? `Written instead of spoken, ${words(take.text)} words` : `Recorded, ${take.secs} s`}, not sent for feedback yet: "${take.text}"`, 700)
    : "Nothing recorded yet.");

  // Claude reads the take (once: a failed submit doesn't ask again), then the card is submitted.
  const send = () => (going ||= (async () => {
    ctrl.hidden = true;
    if (!take) return ctx.submit({ score: 0, summary: `${o.kind}: time ran out before they recorded anything.`, answers: { transcript: "", secs: 0 } });
    const w = !!take.written, kind = w ? `${o.kind} (written, not spoken)` : o.kind;
    const hold = !spec.timer;
    fb ||= await assess(out, ctx, { spec, answer: take.text, ...(w ? { written: true } : { secs: take.secs }), note: o.note }, { hold });
    // Not under exam conditions: they fix their own mistakes (typed), then see the corrections and the model.
    if (hold && fix === undefined) {
      const host = document.createElement("div");
      out.appendChild(host);
      fix = await fixIt(host, fb.errors);
      out.firstElementChild.outerHTML = feedback(fb);
    }
    const miss = unmet(fb);
    await ctx.submit({ score: fb.score, band: fb.band, errors: fb.errors, feedback: fb, secs: take.secs, answers: { transcript: take.text, secs: take.secs, ...(w ? { written: true } : {}) },
      fix: fix || undefined,
      summary: fitSummary(`${kind}, ${w ? `${words(take.text)} words` : `${take.secs} s`}: `, fb.summary || "", `${miss.length ? ` Not covered: ${miss.join("; ")}.` : ""}${fixLine(fix)}`, 700) });
  })().catch((e) => { going = null; ctrl.hidden = false; throw e; }));

  const rec = recorder($(".sp-rec", body), { label: o.label, maxSecs: o.maxSecs, silenceMs: o.silenceMs,
    onState: (s) => {
      recState = s;
      if (s === "recording") {
        stopSpeaking();
        target?.stop();
        if (o.target) target = timer($(".sp-target", body), o.target, { label: "Aim for" });
      } else if (s !== "hearing") target?.stop();
      if (timeUp && s.startsWith("idle")) setTimeout(() => send().catch((e) => toast(e.message))); // after onText
    },
    onText: (t) => { take = t; fb = null; fix = undefined; $(".sp-take", body).innerHTML = said(t.text, t.secs) + `<p class="muted small">Not happy with it? Record again: only the last take counts.</p>`; sub.enable(); keepNow(); } });
  const sub = submitBar($(".sp-sub", body), { label: "Get feedback", disabled: true, onClick: send });
  if (kept?.text && !kept.written) { take = { text: String(kept.text), secs: +kept.secs || 0 }; $(".sp-take", body).innerHTML = said(take.text, take.secs) + `<p class="muted small">Not happy with it? Record again: only the last take counts.</p>`; sub.enable(); }
  else if (keep && !kept) keepNow();
  // Written instead of spoken: the box takes the recorder's place; what's typed is the take. Switching back to speaking
  // brings back the last spoken take, if there was one.
  if (o.canWrite) {
    const box = $(".sp-write-box", body), area = $(".sp-write", body), offer = $(".sp-offer", body);
    let spoken = null;
    const setSub = (on) => sub.enable(on);
    const typed = () => {
      const text = box.value.trim();
      take = text ? { text, secs: 0, written: true } : null; fb = null; fix = undefined;
      $(".sp-wc", body).textContent = text ? `${words(text)} words` : "";
      $(".sp-take", body).innerHTML = "";
      setSub(!!take);
      keepNow();
    };
    const mode = (to) => {
      const w = to === "write";
      area.hidden = !w; offer.hidden = w; bar.hidden = w;
      if (w) {
        if (recState === "recording") rec.stop();
        if (take && !take.written) spoken = take;
        typed(); box.focus();
      } else {
        take = spoken; fb = null; fix = undefined;
        $(".sp-take", body).innerHTML = take ? said(take.text, take.secs) : "";
        setSub(!!take);
      }
    };
    box.oninput = typed;
    $$(".sp-mode", body).forEach((b) => (b.onclick = () => mode(b.dataset.to)));
    if (kept?.written && kept.text) { box.value = String(kept.text); mode("write"); }
  }

  if (o.prep) {
    const host = $(".sp-prep", body);
    host.innerHTML = `<span class="sp-prep-clock"></span><span class="muted small">Make a few notes, then start.</span><button type="button" class="btn small">Start now</button>`;
    const go = () => { prep.stop(); host.hidden = true; bar.hidden = false; $(".pg-rec-btn", bar)?.focus(); };
    prep = timer($(".sp-prep-clock", host), o.prep, { label: "Prepare", onEnd: go });
    $("button", host).onclick = go;
  }
  // Exam conditions: at zero a take still being recorded is finished and transcribed, then submitted.
  const exam = cardTimer($(".sp-exam", body), spec, ctx, () => {
    timeUp = true;
    if (recState === "recording") rec.stop();
    else if (recState !== "hearing") send().catch((e) => toast(e.message));
  }, "Time");
  return () => { rec.destroy(); target?.stop(); prep?.stop(); exam?.stop(); stopSpeaking(); };
}

function picture(body, spec, ctx) {
  const tasks = spec.tasks || [];
  return monologue(body, spec, ctx, {
    top: `${figure(spec.image, ctx, "sp-fig")}<ol class="sp-tasks">${tasks.map((t) => `<li class="de-text">${esc(t)}</li>`).join("")}</ol>`,
    label: "Describe it", silenceMs: 4000, maxSecs: Math.min(MAX_SECS, spec.seconds ? spec.seconds + 60 : 240), target: spec.seconds,
    note: `Describe the picture: tasks ${tasks.join(" / ")}`, kind: "Picture description", canWrite: true,
  });
}

function presentation(body, spec, ctx) {
  const st = spec.structure || [];
  return monologue(body, spec, ctx, {
    top: `<p class="sp-topic"><span class="eyebrow">Thema</span><b class="de-text">${esc(spec.topic)}</b>${sayBtn(spec.topic)}</p>
      <div class="eyebrow">Your talk should cover</div><ol class="sp-structure">${st.map((s) => `<li class="de-text">${esc(s)}</li>`).join("")}</ol>
      ${spec.seconds ? `<p class="muted small">Speak for about ${Math.round(spec.seconds / 60 * 2) / 2} minute${spec.seconds > 90 ? "s" : ""}.</p>` : ""}`,
    label: "Start talking", silenceMs: 6000, maxSecs: Math.min(MAX_SECS, (spec.seconds || 120) + 60), target: spec.seconds, prep: spec.prep_seconds,
    note: `A short talk${spec.seconds ? ` (aim: ${spec.seconds} s)` : ""} on "${spec.topic}", following this structure: ${st.join(", ")}`,
    kind: `Short talk on "${spec.topic}"`,
  });
}

/* ---------- question cards: a question aloud for each word ---------- */
function question_cards(body, spec, ctx) {
  const words = spec.words || [];
  const top = `<p class="sp-topic"><span class="eyebrow">Thema</span><b class="de-text">${esc(spec.topic)}</b></p>`;
  const cardHtml = (w, i, text, item, open) => `<div class="sp-qcard ${item ? (item.ok ? "is-ok" : "is-bad") : ""}" data-i="${i}">
      <div class="sp-qword de-text">${item ? (item.ok ? ICONS.check : ICONS.x) : ""}${esc(w)}</div>
      ${open ? `<div class="sp-qrec"></div>` : ""}<div class="sp-qsaid de-text small">${text ? esc(text) : open ? "" : `<span class="muted">No question</span>`}</div></div>`;
  if (ctx.done) {
    const a = ctx.result?.answers || {}, fb = ctx.result?.feedback;
    body.innerHTML = `${top}<div class="sp-qcards">${words.map((w, i) => cardHtml(w, i, a.said?.[i], fb?.items?.[i], false)).join("")}</div>`
      + feedback(fb, { answer: a.text || "" });
    return;
  }
  body.innerHTML = `${top}<p class="muted small">For each word, ask a question about the topic that uses it. Speak it aloud.</p>
    <div class="sp-qcards">${words.map((w, i) => cardHtml(w, i, "", null, true)).join("")}</div>
    <div class="sp-ctrl"><div class="sp-sub"></div><span class="sp-exam"></span></div><div class="sp-out"></div>`;
  // (Tandem: the questions asked before, kept with the card, come back: kit.js keepOf)
  const keep = keepOf(ctx), kept = keep?.get()?.got || [];
  const got = words.map((_, i) => String(kept[i] || "")), ctrl = $(".sp-ctrl", body), out = $(".sp-out", body);
  const keepNow = () => keep?.set({ got: [...got] }, answersSaid(words.length, got.map((g, i) => (g ? `(${words[i]}) "${clip(g, 100)}"` : "")), "asked"));
  let fb = null, going = null, timeUp = false;
  const states = words.map(() => "idle");
  const settled = () => !states.some((x) => x === "recording" || x === "hearing" || x === "opening");
  const recs = $$(".sp-qcard", body).map((card, i) => recorder($(".sp-qrec", card), { label: "Ask", plain: false, silenceMs: 1800, maxSecs: 20,
    onState: (s) => {
      states[i] = s;
      if (s === "recording") stopSpeaking();
      if (timeUp && settled()) setTimeout(() => send().catch((e) => toast(e.message))); // the last take is in
    },
    onText: (t) => {
      got[i] = t.text;
      fb = null;
      $(".sp-qsaid", card).textContent = t.text;
      const left = got.filter((g) => !g).length;
      sub.enable(!left);
      $(".sp-left", body).textContent = left ? `${left} to go` : "All asked";
      keepNow();
    } }));
  const text = () => words.map((w, i) => `${i + 1}. (${w}) ${got[i] || "(no question)"}`).join("\n");
  const send = () => (going ||= (async () => {
    ctrl.hidden = true;
    $$(".sp-qrec", body).forEach((x) => (x.hidden = true)); // the recorders go with the card (cleanup)
    if (got.every((g) => !g)) return ctx.submit({ score: 0, summary: "Question cards: time ran out before they asked anything.", answers: { said: got, text: "" } });
    fb ||= await assess(out, ctx, { spec, answer: text(), note: "For each word the learner asked a question; judge each (items)" });
    const items = fb.items || [], ok = items.filter((x) => x.ok).length;
    const bad = items.map((x, i) => (x.ok ? null : `${words[i]}: "${got[i] || "nothing"}"`)).filter(Boolean);
    await ctx.submit({ score: fb.score, band: fb.band, errors: fb.errors, feedback: fb, answers: { said: got, text: text() },
      summary: clip(`Question cards (${ok}/${words.length} good): ${fb.summary}${bad.length ? ` Weak: ${bad.join("; ")}.` : ""}`) });
  })().catch((e) => { going = null; ctrl.hidden = false; $$(".sp-qrec", body).forEach((x) => (x.hidden = false)); throw e; }));
  const sub = submitBar($(".sp-sub", body), { label: "Get feedback", disabled: true, onClick: send, extra: `<span class="muted small sp-left">${words.length} to go</span>` });
  if (got.some(Boolean)) {
    $$(".sp-qcard", body).forEach((card, i) => { if (got[i]) $(".sp-qsaid", card).textContent = got[i]; });
    const left = got.filter((g) => !g).length;
    sub.enable(!left);
    $(".sp-left", body).textContent = left ? `${left} to go` : "All asked";
  } else keepNow();
  // Time's up: a question being said or transcribed still counts.
  const exam = cardTimer($(".sp-exam", body), spec, ctx, () => {
    timeUp = true;
    recs.forEach((r) => r.stop());
    if (settled()) send().catch((e) => toast(e.message));
  }, "Time");
  return () => { recs.forEach((r) => r.destroy()); exam?.stop(); stopSpeaking(); };
}

/* ---------- shadowing: hear a sentence, say it straight after ---------- */
const tokens = (s) => s.toLowerCase().replace(/[^\p{L}\p{N}\s]/gu, " ").split(/\s+/).filter(Boolean);
/** How much of the sentence was heard, in order (0-1): Whisper's small slips shouldn't fail a good repeat. */
function heardShare(heard, right) {
  const a = tokens(heard), b = tokens(right);
  if (!b.length) return 0;
  let prev = new Array(b.length + 1).fill(0);
  for (const x of a) {
    const row = [0];
    for (let j = 0; j < b.length; j++) row.push(x === b[j] ? prev[j] + 1 : Math.max(prev[j + 1], row[j]));
    prev = row;
  }
  return prev[b.length] / b.length;
}
const matches = (heard, s) => check(heard, [s]).ok || heardShare(heard, s) >= 0.85;
const heardHtml = (r, s) => (r ? `${r.ok ? ICONS.check : ICONS.x}<span class="de-text">${diffWords(r.heard, s)}</span>` : `<span class="muted">Not recorded</span>`);

function shadowing(body, spec, ctx) {
  const ss = spec.sentences || [];
  if (ctx.done) {
    const res = ctx.result?.answers?.results || [];
    body.innerHTML = `<ol class="sp-sh-list">${ss.map((s, i) => `<li class="sp-sh ${res[i]?.ok ? "is-ok" : "is-bad"}">
        <div class="sp-sh-line">${sayBtn(s)}<span class="de-text">${esc(s)}</span></div>
        <div class="sp-sh-heard small">${heardHtml(res[i], s)}</div></li>`).join("")}</ol>
      ${scoreLine(res.filter((r) => r?.ok).length, ss.length)}`;
    return;
  }
  body.innerHTML = `<p class="muted small">Listen to each sentence, then say it straight after, copying the rhythm and the melody.</p>
    <ol class="sp-sh-list">${ss.map((s, i) => `<li class="sp-sh" data-i="${i}">
      <div class="sp-sh-line"><button type="button" class="icon-btn sp-play" title="Listen" aria-label="Listen to sentence ${i + 1}">${ICONS.play}</button><span class="de-text">${esc(s)}</span></div>
      <div class="sp-sh-rec"></div><div class="sp-sh-heard small"></div></li>`).join("")}</ol>
    <div class="sp-ctrl"><div class="sp-sub"></div><span class="sp-exam"></span></div>`;
  // (Tandem: the sentences said before, kept with the card, come back as they were heard: kit.js keepOf)
  const keep = keepOf(ctx), kept = keep?.get()?.res || [];
  const res = ss.map((_, i) => (kept[i]?.heard ? { heard: String(kept[i].heard), ok: !!kept[i].ok, tries: +kept[i].tries || 1 } : null));
  const keepNow = () => keep?.set({ res: [...res] }, answersSaid(ss.length, res.map((r) => (r ? `heard "${clip(r.heard, 100)}" (${r.ok ? "matched" : "didn't match"})` : "")), "said"));
  let sent = false, timeUp = false;
  const rows = $$(".sp-sh", body);
  const states = ss.map(() => "idle");
  const settled = () => !states.some((x) => x === "recording" || x === "hearing" || x === "opening");
  const recs = rows.map((li, i) => recorder($(".sp-sh-rec", li), { label: "Repeat", plain: true, context: ss[i], silenceMs: 1200, maxSecs: 15,
    onState: (s) => {
      states[i] = s;
      if (s === "recording") stopSpeaking();
      if (timeUp && settled()) setTimeout(() => finish()?.catch((e) => toast(e.message)));
    },
    onText: (t) => {
      res[i] = { heard: t.text, ok: matches(t.text, ss[i]), tries: (res[i]?.tries || 0) + 1 };
      li.classList.toggle("is-ok", res[i].ok);
      li.classList.toggle("is-bad", !res[i].ok);
      $(".sp-sh-heard", li).innerHTML = heardHtml(res[i], ss[i]) + (res[i].ok ? "" : ` <span class="muted">· try again?</span>`);
      const left = res.filter((r) => !r).length;
      sub.enable(!left);
      $(".sp-left", body).textContent = left ? `${left} to go` : "All done";
      keepNow();
      if (res[i].ok) $(".sp-play", rows[i + 1] || li)?.focus({ preventScroll: true });
    } }));
  rows.forEach((li, i) => ($(".sp-play", li).onclick = () => speak(ss[i])));
  const finish = () => {
    if (sent) return;
    sent = true;
    const ok = res.filter((r) => r?.ok).length;
    const miss = ss.map((s, i) => (res[i]?.ok ? null : `"${s}" → heard "${res[i]?.heard || "nothing"}"`)).filter(Boolean);
    return ctx.submit({ score: ok / ss.length, answers: { results: res },
      summary: clip(`Shadowing: ${ok}/${ss.length} sentences matched.${miss.length ? ` Didn't match: ${miss.join("; ")}` : ""}`) })
      .catch((e) => { sent = false; throw e; });
  };
  const sub = submitBar($(".sp-sub", body), { label: "Finish", disabled: true, onClick: finish, extra: `<span class="muted small sp-left">${ss.length} to go</span>` });
  if (res.some(Boolean)) {
    rows.forEach((li, i) => { if (!res[i]) return; li.classList.toggle("is-ok", res[i].ok); li.classList.toggle("is-bad", !res[i].ok); $(".sp-sh-heard", li).innerHTML = heardHtml(res[i], ss[i]) + (res[i].ok ? "" : ` <span class="muted">· try again?</span>`); });
    const left = res.filter((r) => !r).length;
    sub.enable(!left);
    $(".sp-left", body).textContent = left ? `${left} to go` : "All done";
  } else keepNow();
  const exam = cardTimer($(".sp-exam", body), spec, ctx, () => {
    timeUp = true;
    recs.forEach((r) => r.stop());
    if (settled()) finish()?.catch((e) => toast(e.message));
  }, "Time");
  return () => { recs.forEach((r) => r.destroy()); exam?.stop(); stopSpeaking(); };
}

/* ---------- role-play: a live conversation with Claude ---------- */
// The partner's reply carries tags: <say> what is said aloud, <en> its translation, <fix> a correction of the
// learner's last turn (when live corrections are on), <goals> the numbers of the goals reached so far.
function parse(text) {
  const tag = (t) => { const m = text.match(new RegExp(`<${t}>([\\s\\S]*?)(</${t}>|$)`)); return m ? m[1].trim() : ""; };
  let say = tag("say");
  if (!say && !/<say>/.test(text)) say = text.replace(/<[^>]+>[\s\S]*?(<\/[^>]+>|$)/g, "").trim(); // a reply without tags
  const goals = tag("goals");
  return { say: say.replace(/<\/?[a-z]*$/i, ""), fix: tag("fix"), en: tag("en"), goals: goals ? goals.split(/[,\s]+/).map(Number).filter(Boolean) : [] };
}
const FORMAT = { plan: " Plan it together with the learner: make suggestions, react to theirs, agree in the end.",
  debate: " Take the opposite side to the learner and argue it, politely but firmly.", exam: " Behave like an examiner's partner in an oral exam." };
const bubble = (who, text, en = "") => `<div class="sp-turn ${who}"><div class="sp-bubble"><span class="de-text sp-say">${esc(text)}</span>
    ${who === "partner" ? `<span class="sp-turn-tools">${sayBtn(text)}${en ? `<button type="button" class="sp-en-btn" title="Translation">EN</button>` : ""}</span>${en ? `<div class="sp-en muted small" hidden>${esc(en)}</div>` : ""}` : ""}</div></div>`;

function roleplay(body, spec, ctx) {
  const goals = spec.goals || [], useful = spec.useful || [];
  const head = (met) => `<div class="sp-rp-scene"><p class="small"><b>The situation:</b> ${esc(spec.setting)}</p>
      <p class="small muted"><b>Your partner:</b> ${esc(spec.role)}</p></div>
    ${met ? "" : `<div class="sp-rp-side">
      <div><div class="eyebrow">Goals</div><ol class="sp-goals">${goals.map((g, i) => `<li data-n="${i + 1}">${esc(g)}</li>`).join("")}</ol></div>
      ${useful.length ? `<div><div class="eyebrow">Useful</div><ul class="sp-useful">${useful.map((u) => `<li>${sayBtn(u)}<span class="de-text">${esc(u)}</span></li>`).join("")}</ul></div>` : ""}</div>`}`;
  body.addEventListener("click", (e) => { const b = e.target.closest(".sp-en-btn"); if (!b) return; const en = b.closest(".sp-bubble").querySelector(".sp-en"); en.hidden = !en.hidden; });

  if (ctx.done) {
    const a = ctx.result?.answers || {}, up = a.debrief?.upgrades || [];
    body.innerHTML = `${head(true)}<div class="sp-log done">${(a.turns || []).map((t) => bubble(t.who, t.text)).join("") || `<p class="muted small">No conversation.</p>`}</div>
      ${up.length ? `<div class="sp-upgrades"><div class="eyebrow">Sound more advanced</div>${up.map((u) => `<div class="sp-upgrade">${sayBtn(u.de)}<b class="de-text">${esc(u.de)}</b><span class="muted small">${esc(u.en)}${u.example ? ` · <span class="de-text">${esc(u.example)}</span>` : ""}</span></div>`).join("")}</div>` : ""}
      ${feedback(ctx.result?.feedback)}`;
    return;
  }
  const startFoot = `<button type="button" class="btn primary sp-rp-start">${ICONS.mic}<span>Start the conversation</span></button>
      <span class="muted small">Your partner speaks first. Press Speak to answer, or type.</span>`;
  body.innerHTML = `${head(false)}<div class="sp-log" hidden aria-live="polite"></div>
    <div class="sp-rp-foot">${startFoot}</div>
    <div class="sp-out"></div>`;
  const log = $(".sp-log", body), foot = $(".sp-rp-foot", body), out = $(".sp-out", body);
  const toEnd = followEnd(log); // (the newest turn in view, unless they scrolled the log back up to read)
  let sid = null, rec = null, off = null, exam = null, dead = false, ended = false, waiting = false, replyText = "", replyEl = null;
  const turns = [], speechSecs = [], met = new Set();
  // (Tandem: where the conversation stands, for the teacher: a live one can't be kept, it ends when its card goes)
  const keep = keepOf(ctx);
  const keepNow = () => keep?.set(null, !turns.length ? "Not started yet." : clip(`In conversation: ${turns.filter((t) => t.who === "you").length} turns of theirs, `
    + `goals reached ${met.size} of ${goals.length}. Their last turn: "${[...turns].reverse().find((t) => t.who === "you")?.text || ""}"`, 600));
  keepNow();

  const add = (who, text, en) => {
    log.insertAdjacentHTML("beforeend", bubble(who, text, en));
    toEnd();
    return log.lastElementChild;
  };
  const tick = (nums) => nums.forEach((n) => { if (n >= 1 && n <= goals.length) { met.add(n); $(`.sp-goals li[data-n="${n}"]`, body)?.classList.add("done"); } });
  const busy = (on) => {
    waiting = on;
    $$(".sp-type input, .sp-type button, .pg-rec-btn", foot).forEach((x) => (x.disabled = on));
  };
  // how: the turn said (with its seconds of speech) or typed, kept with the conversation's record (deutsch._how)
  const send = async (text, how) => {
    if (waiting || ended) return;
    turns.push({ who: "you", text, ...(how.mode === "typed" ? { typed: true } : {}) });
    add("you", text);
    replyText = "";
    replyEl = add("partner", "…");
    busy(true);
    try { await de("voice/say", { session: sid, text, how }); }
    catch (e) { replyEl.remove(); replyEl = null; busy(false); toast(e.message); }
  };
  const onEvent = (type, data) => {
    if (data.session !== sid || !replyEl) return;
    if (type === "voice.delta") {
      replyText += data.text;
      $(".sp-say", replyEl).textContent = parse(replyText).say || "…";
      toEnd();
    } else if (type === "voice.done") {
      const el = replyEl;
      replyEl = null;
      if (data.isError) { $(".sp-say", el).textContent = data.message || "Something went wrong."; el.classList.add("err"); return busy(false); }
      const p = parse(replyText);
      el.outerHTML = bubble("partner", p.say, p.en);
      if (p.fix) $$(".sp-turn.you", log).pop()?.insertAdjacentHTML("beforeend", `<div class="sp-fix small">${ICONS.pencil}<span class="de-text">${esc(p.fix)}</span></div>`);
      tick(p.goals);
      turns.push({ who: "partner", text: p.say });
      keepNow();
      toEnd();
      busy(false);
      if (!dead && !ended) speak(p.say);
    }
  };
  const onHide = () => { // the page is going away: still end the partner's process
    if (sid && !ended) fetch("/api/de/voice/drop", { method: "POST", keepalive: true,
      headers: { ...apiHeaders, "Content-Type": "application/json" }, body: JSON.stringify({ session: sid }) });
  };
  const close = () => { off?.(); off = null; rec?.destroy(); exam?.stop(); stopSpeaking(); window.removeEventListener("pagehide", onHide); talkEnded(body); };

  // The debrief scores it: the goals reached (live or as the debrief judged them) and the level the speaking showed.
  const end = async () => {
    if (ended) return;
    // Tandem's teacher's card (its src) with nothing said: no conversation to submit. The partner goes, and the card is
    // as it was, to start again (closing it isn't finishing it: the teacher hears it is still open with the learner's
    // next message). A Playground or saved card is submitted as before, its teacher told "0 turns".
    if (/^playground ag-/.test(ctx.src || "") && !turns.some((t) => t.who === "you")) {
      if (sid) de("voice/drop", { session: sid }).catch(() => {});
      close();
      sid = null;
      turns.length = 0; speechSecs.length = 0; met.clear();
      $$(".sp-goals li", body).forEach((li) => li.classList.remove("done"));
      log.replaceChildren(); log.hidden = true;
      foot.innerHTML = startFoot;
      $(".sp-rp-start", foot).onclick = start;
      return toast("Nothing was said, so nothing was submitted. Start again when you're ready.");
    }
    ended = true;
    close();
    foot.innerHTML = `<div class="pg-working"><span class="spark spin">${ICONS.spark}</span>Claude is writing your feedback…</div>`;
    let d = null, mins = 0;
    try { const rec = await job("voice/end", { session: sid, speech_secs: speechSecs }); d = rec.debrief; mins = rec.minutes || 0; } catch (e) { toast(e.message); }
    (d?.goals_met || []).forEach((n) => tick([n]));
    const frac = goals.length ? met.size / goals.length : 0;
    const fit = d?.band ? Math.min(1, d.band / (levelNum(spec.level) || 3)) : 0;
    const score = d ? 0.6 * frac + 0.4 * fit : frac;
    const errors = (d?.errors || []).map((e) => ({ wrong: e.you_said, right: e.better, why: e.why, topic: e.topic }));
    const fb = { score, band: d?.band, errors, strengths: d?.strengths || [], model: "",
      summary: d ? d.summary + (d.next_focus ? ` Next: ${d.next_focus}` : "") : "Too short for detailed feedback: speak a few more turns next time.",
      points: goals.map((g, i) => ({ point: g, met: met.has(i + 1) })) };
    foot.innerHTML = "";
    const missed = goals.filter((_, i) => !met.has(i + 1));
    const mine = turns.filter((t) => t.who === "you"), typed = mine.filter((t) => t.typed).length;
    const result = { score, band: d?.band, errors, feedback: fb, secs: Math.round(speechSecs.reduce((a, b) => a + b, 0)), answers: { turns, debrief: d, record: sid },
      active: Math.round(mins * 60), // (the conversation's own minutes: what the canvas's report says it took)
      summary: fitSummary(`Role-play: ${met.size}/${goals.length} goals${d?.band ? `, ~${bandName(d.band)}` : ""}${typed ? `, ${typed === mine.length ? "every turn" : `${typed} of ${mine.length} turns`} typed, not said` : ""}.${missed.length ? ` Not reached: ${missed.join("; ")}.` : ""} `,
        d ? d.summary : `Only ${turns.filter((t) => t.who === "you").length} turns: no debrief.`, "", 700) };
    // The conversation can't be ended twice: a failed submit offers to submit the same result again.
    const retry = async () => {
      try { await ctx.submit(result); } catch (e) {
        toast(e.message);
        foot.innerHTML = `<button type="button" class="btn primary">Submit it again</button>`;
        $("button", foot).onclick = retry;
      }
    };
    await retry();
  };

  const start = async (e) => {
    const b = e.currentTarget;
    b.disabled = true;
    b.innerHTML = `<span class="spark spin">${ICONS.spark}</span><span>Getting your partner ready…</span>`;
    // (live from the click: Tandem's panel doesn't put its canvas behind another card while it starts, nor until it ends)
    talkStarted(body);
    const again = () => { talkEnded(body); b.disabled = false; b.innerHTML = `${ICONS.mic}<span>Start the conversation</span>`; };
    let sess;
    try {
      sess = await de("voice/start", { mode: "roleplay", title: spec.title || "Role-play", setting: spec.setting, role: spec.role + (FORMAT[spec.format] || ""),
        goals, opener: spec.opener, useful, level: spec.level, plan: false, src: ctx.src }); // the card's goals are set: no planner before it
    } catch (err) { toast(err.message); again(); return; }
    if (!sess.session) { // (another start, in another window, overtook this one)
      toast("A conversation was started in another window. Try again here when it's over.");
      again(); return;
    }
    sid = sess.session;
    if (dead) { talkEnded(body); return de("voice/drop", { session: sid }).catch(() => {}); } // the card left while it started
    // (its canvas went behind another card all the same, as the teacher's reset or a closed panel can make it: a
    // conversation doesn't start where nobody hears it)
    if (isAsleep(body)) { de("voice/drop", { session: sid }).catch(() => {}); sid = null; again(); return; }
    off = onServer(onEvent);
    window.addEventListener("pagehide", onHide);
    foot.innerHTML = `<div class="sp-rp-talk"><div class="sp-rec"></div>
        <form class="sp-type"><input class="text-in de-text" aria-label="Type your answer instead" placeholder="…or type your answer" autocomplete="off">
          <button type="submit" class="btn small" aria-label="Send">${ICONS.enter}</button></form></div>
      <div class="sp-rp-end"><button type="button" class="btn sp-end">${ICONS.flag}<span>End &amp; get feedback</span></button><span class="sp-exam"></span></div>`;
    rec = recorder($(".sp-rec", foot), { label: "Speak", silenceMs: 1500, maxSecs: 60,
      onState: (s) => {
        if (s === "recording") stopSpeaking();
        if (s.startsWith("idle") && waiting) $(".pg-rec-btn", foot).disabled = true; // the partner is still answering
        $$(".sp-type input, .sp-type button", foot).forEach((x) => (x.disabled = waiting || s === "recording" || s === "hearing"));
      },
      onText: (t) => {
        if (waiting || ended) return toast("Wait for your partner to finish, then say it again");
        speechSecs.push(t.secs);
        send(t.text, { mode: "said", secs: Math.round((+t.secs || 0) * 10) / 10 });
      } });
    $(".sp-type", foot).onsubmit = (ev) => {
      ev.preventDefault();
      const inp = $("input", ev.currentTarget), text = inp.value.trim();
      if (!text || waiting) return;
      stopSpeaking();
      inp.value = "";
      send(text, { mode: "typed" });
    };
    $(".sp-end", foot).onclick = end;
    exam = cardTimer($(".sp-exam", foot), spec, ctx, end, "Time");
    log.hidden = false;
    const opener = parse(sess.opener || spec.opener).say;
    turns.push({ who: "partner", text: opener });
    add("partner", opener);
    speak(opener);
  };
  $(".sp-rp-start", foot).onclick = start;

  return () => {
    dead = true;
    if (sid && !ended) de("voice/drop", { session: sid }).catch(() => {}); // left without feedback: end its process
    close();
  };
}

/* ---------- a guided dialogue (docs/DIALOGUES.md): run on the Speak page, its review submitted here ---------- */
// The card leaves its dialogue in sessionStorage (speak.js GUIDED_CARD: {key, spec, back}) and opens the Speak page;
// when the dialogue ends, that page comes back here with the session's id in it ("done"), and the card submits its
// review. Done again from Saved, it works the same (its key is the drill's).
const GUIDED_CARD = "de.guided.card";
const GHELP = [["task", "Task only"], ["guide", "English guide"], ["model", "German shown"]];
function dialogue(body, spec, ctx) {
  const scene = `<div class="sp-rp-scene"><p class="small"><b>The situation:</b> ${esc(spec.setting_en)}</p>
      <p class="small muted"><b>Your partner:</b> ${esc(spec.role)}</p></div>`;
  if (ctx.done) {
    const a = ctx.result?.answers || {};
    body.innerHTML = `${scene}${a.record ? `<p><a class="btn" href="#/de/speak/${esc(a.record)}">${ICONS.arrowRight}Your turns, reviewed</a></p>` : ""}${feedback(ctx.result?.feedback)}`;
    return;
  }
  let stored = null;
  try { stored = JSON.parse(sessionStorage.getItem(GUIDED_CARD) || "null"); } catch {}
  if (stored?.key === ctx.key && stored.done) { // back from the dialogue: its review, submitted
    sessionStorage.removeItem(GUIDED_CARD);
    body.innerHTML = `${scene}<div class="pg-working"><span class="spark spin">${ICONS.spark}</span>Submitting your dialogue…</div>`;
    (async () => {
      const r = await de("session/" + stored.done).catch(() => null);
      const d = r?.debrief, turns = d?.turns || [];
      const right = turns.filter((x) => x.ok).length;
      const score = turns.length ? right / Math.max(turns.length, spec.beats.length) : null; // (beats never reached count as not done)
      const errors = (d?.errors || []).map((e) => ({ wrong: e.you_said, right: e.better, why: e.why, topic: e.topic }));
      const fb = { score, band: d?.band, errors, strengths: d?.strengths || [], model: "",
        summary: d ? d.summary : "Too short for a review: say a few more turns next time.",
        points: turns.map((x) => ({ point: x.better, met: x.ok })) };
      const help = { task: "the task only", guide: "the English guide", model: "the German shown" }[r?.help] || "help";
      // (which turns weren't right, and how much help was on screen turn by turn: each of their turns keeps its aid)
      const wrong = turns.filter((x) => !x.ok).slice(0, 3).map((x) => `turn ${x.n} (said "${clip(x.said || "", 60)}", better "${clip(x.better || "", 60)}")`);
      const aids = (r?.turns || []).filter((t) => t.who === "you" && t.aid).map((t) => t.aid.help);
      const shown = [["model", "the German"], ["guide", "the English"]].map(([k, l]) => (aids.filter((h) => h === k).length ? `${l} on ${aids.filter((h) => h === k).length}` : "")).filter(Boolean);
      // (active: the conversation's own minutes, which the canvas's report says; not the hours the card stood open)
      const result = { score, band: d?.band, errors, feedback: fb,
        answers: { record: stored.done, help: r?.help, turns: turns.map(({ n, said, better, ok }) => ({ n, said, better, ok })) },
        secs: Math.round((r?.minutes || 0) * 60), active: Math.round((r?.minutes || 0) * 60),
        summary: fitSummary(`Guided dialogue, started with ${help}: ${turns.length} of ${spec.beats.length} turns taken, ${right} right.`
          + (wrong.length ? ` Not right: ${wrong.join("; ")}.` : "") + (shown.length ? ` Help shown: ${shown.join(", ")} of ${aids.length} turns.` : "") + " ",
          d ? d.summary : "No review.", "", 700) };
      const hand = async () => {
        try { await ctx.submit(result); } catch (e) {
          toast(e.message);
          body.innerHTML = `${scene}<button type="button" class="btn primary">Submit it again</button>`;
          $("button", body).onclick = hand;
        }
      };
      await hand();
    })();
    return;
  }
  let help = GHELP.some(([k]) => k === spec.help) ? spec.help : "guide"; // (the teacher's choice on the card, else the English guide)
  body.innerHTML = `${scene}<p class="small">${spec.beats.length} turns. Claude plays your partner; on each of your turns you see what to do, as a task, in English or in German. Speak or type; at the end every turn is reviewed.</p>
    <div class="sp-rp-foot"><span class="seg small-seg" role="group" aria-label="Help">${GHELP.map(([k, l]) => `<button type="button" data-h="${k}" class="${k === help ? "on" : ""}">${l}</button>`).join("")}</span>
      <button type="button" class="btn primary sp-gd-start">${ICONS.mic}<span>Start the dialogue</span></button></div>`;
  $$("[data-h]", body).forEach((b) => (b.onclick = () => { help = b.dataset.h; $$("[data-h]", body).forEach((x) => x.classList.toggle("on", x === b)); }));
  keepOf(ctx)?.set(null, "Not started yet: the dialogue runs on the Speak page, from the card's Start.");
  $(".sp-gd-start", body).onclick = () => {
    sessionStorage.setItem(GUIDED_CARD, JSON.stringify({ key: ctx.key, back: location.hash, src: ctx.src,
      spec: { title: spec.title, level: spec.level, setting_en: spec.setting_en, role: spec.role, opener: spec.opener, beats: spec.beats } }));
    // (Tandem: the card's own dialogue, named in its address (card=<day>.<n>), so the panel runs it in the card's place,
    // the canvas's box, and draws the canvas again when it comes back, which submits the review: teacher-mode.js pageKey)
    const tm = /^#\/de\/tandem\/cards\/(\d{4}-\d{2}-\d{2})\/(\d+)$/.exec(location.hash);
    location.hash = `#/de/speak?mode=guided&help=${help}${tm ? `&card=${tm[1]}.${tm[2]}` : ""}`;
  };
}

export const renderers = { picture, roleplay, dialogue, presentation, question_cards, shadowing };
