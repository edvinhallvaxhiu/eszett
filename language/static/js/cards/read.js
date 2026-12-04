// Playground cards for reading: a text with questions, headings to paragraphs, ads to situations, opinions to
// people, and a gap text with a dropdown in each gap. Every word of a German text can be clicked to hear it.
import { $, $$, esc, ICONS, toast } from "/js/core.js";
import { speak, prefetch, stopSpeaking, clickableWords } from "../common.js";
import { questionSet, matchSelect, cardTimer, scoreLine, submitBar, clip, itemError } from "./kit.js";

const letter = (k) => String.fromCharCode(97 + k);
const short = (s, n = 60) => clip(String(s), n);
// A text block: blank lines make paragraphs, single newlines line breaks; words clickable.
const prose = (s) => String(s).split(/\n{2,}/).map((p) => `<p>${clickableWords(p).replace(/\n/g, "<br>")}</p>`).join("");

/** Click a word to hear it. Also stops a read-aloud in progress, so the word isn't drowned out. */
function hearWords(host, aloud) {
  host.addEventListener("click", (e) => {
    const w = e.target.closest(".w");
    if (!w || !host.contains(w)) return;
    aloud?.stop();
    stopSpeaking();
    w.classList.add("on");
    speak(w.textContent).then(() => w.classList.remove("on"));
  });
}

/** A play button that reads the parts aloud one after the other; pressed again, it stops. */
function readAloud(btn, parts) {
  let run = 0;
  const paint = (on) => { btn.innerHTML = `${on ? ICONS.stop : ICONS.play}<span>${on ? "Stop" : "Read aloud"}</span>`; btn.classList.toggle("on", on); };
  const stop = () => { if (!btn.classList.contains("on")) return; run++; stopSpeaking(); paint(false); };
  btn.onclick = async () => {
    if (btn.classList.contains("on")) return stop();
    const me = ++run;
    paint(true);
    for (let i = 0; i < parts.length; i++) {
      if (me !== run) return;
      if (parts[i + 1]) prefetch(parts[i + 1]); // ready by the time it's its turn
      await speak(parts[i]);
    }
    if (me === run) paint(false);
  };
  paint(false);
  return { stop };
}

/* ---------- reading ---------- */
const PAPER = new Set(["notice", "menu", "timetable", "ad"]);
const MAIL = new Set(["email", "letter"]);

/** The text as its kind looks: an email with its header, a notice or menu as a printed sheet, a story as prose. */
function textHtml(t) {
  const f = t.format || "article", body = t.body || [];
  // A line with " | " or tabs in a menu or timetable is a row of cells.
  const line = (s) => /\t| \| /.test(s) ? `<div class="rd-cells">${s.split(/\t+| \| /).map((c) => `<span>${clickableWords(c.trim())}</span>`).join("")}</div>`
    : `<p>${clickableWords(s).replace(/\n/g, "<br>")}</p>`;
  let inner;
  if (MAIL.has(f)) {
    inner = `${f === "email" ? `<div class="rd-mail-head"><div><span class="muted">Betreff</span> <b class="de-text">${clickableWords(t.title || "")}</b></div></div>` : t.title ? `<div class="rd-doc-title">${clickableWords(t.title)}</div>` : ""}
      <div class="rd-mail-body">${body.map(line).join("")}</div>`;
  } else if (f === "message") {
    inner = `${t.title ? `<div class="rd-msg-from small">${clickableWords(t.title)}</div>` : ""}<div class="rd-bubbles">${body.map((p) => `<div class="rd-bubble">${clickableWords(p).replace(/\n/g, "<br>")}</div>`).join("")}</div>`;
  } else if (PAPER.has(f)) {
    inner = `${t.title ? `<div class="rd-doc-title">${clickableWords(t.title)}</div>` : ""}<div class="rd-doc-lines">${body.map(line).join("")}</div>`;
  } else {
    inner = `${t.title ? `<h4 class="rd-prose-title">${clickableWords(t.title)}</h4>` : ""}${body.map(line).join("")}`;
  }
  return `<div class="rd-text de-text f-${esc(f)} ${MAIL.has(f) ? "rd-mail" : PAPER.has(f) ? "rd-doc" : f === "message" ? "rd-msg" : "rd-prose"}">${inner}</div>`;
}

function reading(body, spec, ctx) {
  const t = spec.text || {}, qs = spec.questions, gl = t.glossary || [];
  body.innerHTML = `<div class="rd-wrap"><div class="rd-split">
      <div class="rd-left">
        <div class="rd-bar"><button type="button" class="btn small rd-play"></button><span class="rd-timer"></span></div>
        <div class="rd-scroll">${textHtml(t)}</div>
        ${gl.length ? `<details class="rd-gloss"><summary>Words</summary><dl>${gl.map((g) => `<div><dt class="de-text">${clickableWords(g.de)}</dt><dd class="muted">${esc(g.en)}</dd></div>`).join("")}</dl></details>` : ""}
      </div>
      <div class="rd-right"><div class="rd-qs"></div><div class="rd-sub"></div></div>
    </div></div>`;
  const aloud = readAloud($(".rd-play", body), [t.title, ...(t.body || [])].filter(Boolean));
  hearWords(body, aloud);
  const sub = $(".rd-sub", body);
  if (ctx.done) {
    const prior = ctx.result?.answers || qs.map(() => null);
    questionSet($(".rd-qs", body), qs, { prior });
    sub.innerHTML = scoreLine(qs.filter((q, i) => prior[i] === q.answer).length, qs.length);
    return () => aloud.stop();
  }
  let sent = false, clock = null;
  const send = async ({ right, total, answers, missed }) => {
    const miss = missed.map((i) => `Q${i + 1} "${short(qs[i].prompt)}": picked ${answers[i] === null ? "nothing" : `"${short(qs[i].options[answers[i]], 40)}"`}, right "${short(qs[i].options[qs[i].answer], 40)}"`);
    await ctx.submit({
      score: right / total, answers, secs: clock?.elapsed(),
      summary: clip(`Reading (${t.format || "text"}): ${right}/${total} right.` + (miss.length ? ` Missed: ${miss.join("; ")}` : "")),
    });
  };
  const onCheck = (r) => {
    if (sent) return;
    sent = true;
    clock?.stop();
    sub.innerHTML = scoreLine(r.right, r.total);
    send(r).catch((e) => {
      // The questions are already marked; let them send again.
      toast(e.message);
      const s = document.createElement("div");
      sub.append(s);
      submitBar(s, { label: "Send again", onClick: async () => { await send(r); s.remove(); } });
    });
  };
  const set = questionSet($(".rd-qs", body), qs, { onCheck });
  clock = cardTimer($(".rd-timer", body), spec, ctx, () => set.check());
  return () => { aloud.stop(); clock?.stop(); };
}

/* ---------- matching: headings, ads, opinions ---------- */
/** Rows to match to choices with a dropdown each, checked together. o: {lead (HTML above the rows), rows (HTML per
    row), choices (labels), answer, none ("None of them" = -1 allowed), what (for the summary), rowName(i)}. */
function matchCard(body, spec, ctx, o) {
  const n = o.rows.length, done = ctx.done;
  const picks = done ? (ctx.result?.answers || []).slice(0, n) : o.rows.map(() => null);
  while (picks.length < n) picks.push(null);
  const label = (k) => (k === -1 ? "None of them" : k === null || k === undefined ? "nothing" : o.choices[k]);
  const doneMark = (i) => {
    const ok = picks[i] === o.answer[i];
    return `<div class="rd-pick ${ok ? "is-right" : "is-wrong"}">${ok ? ICONS.check : ICONS.x}
      ${ok ? `<span>${esc(label(picks[i]))}</span>` : `<del>${esc(label(picks[i]))}</del><span class="muted">right:</span><b>${esc(label(o.answer[i]))}</b>`}</div>`;
  };
  body.innerHTML = `<div class="rd-match">
      ${o.lead || ""}
      <div class="rd-top"><span class="rd-timer"></span></div>
      <ol class="rd-rows">${o.rows.map((r, i) => `<li class="rd-row ${done ? (picks[i] === o.answer[i] ? "is-right" : "is-wrong") : ""}" data-i="${i}">
          <div class="rd-row-text">${r}</div>
          <label class="rd-row-pick"><span class="rd-sr">Your match for ${esc(o.rowName(i))}</span>${done ? doneMark(i) : matchSelect(o.choices, null, { none: o.none })}</label></li>`).join("")}</ol>
      <div class="rd-sub"></div></div>`;
  hearWords(body);
  const sub = $(".rd-sub", body);
  if (done) { sub.innerHTML = scoreLine(picks.filter((p, i) => p === o.answer[i]).length, n); return; }
  const selects = $$(".pg-select", body);
  let sent = false, clock = null;
  const finish = async () => {
    if (sent) return;
    sent = true;
    clock?.stop();
    selects.forEach((s) => (s.disabled = true));
    const right = picks.filter((p, i) => p === o.answer[i]).length;
    const miss = picks.map((p, i) => (p === o.answer[i] ? null : `${o.rowName(i)}: chose "${short(label(p), 50)}", right "${short(label(o.answer[i]), 50)}"`)).filter(Boolean);
    try {
      await ctx.submit({ score: right / n, answers: [...picks], secs: clock?.elapsed(),
        summary: clip(`${o.what}: ${right}/${n} right.` + (miss.length ? ` Missed: ${miss.join("; ")}` : "")) });
    } catch (e) { sent = false; selects.forEach((s) => (s.disabled = false)); throw e; }
  };
  const bar = submitBar(sub, { label: "Check", onClick: finish, disabled: true, extra: `<span class="muted small rd-left">${n} to match</span>` });
  body.addEventListener("change", (e) => {
    const s = e.target.closest(".pg-select");
    if (!s) return;
    picks[+s.closest(".rd-row").dataset.i] = s.value === "" ? null : +s.value;
    const left = picks.filter((p) => p === null).length;
    bar.enable(!left);
    $(".rd-left", body).textContent = left ? `${left} to match` : "All matched";
  });
  clock = cardTimer($(".rd-timer", body), spec, ctx, () => finish().catch((e) => toast(e.message)));
  return () => clock?.stop();
}

function headings(body, spec, ctx) {
  return matchCard(body, spec, ctx, {
    lead: `<div class="rd-heads"><div class="eyebrow">Headings</div><ol type="a">${spec.headings.map((h) => `<li class="de-text">${clickableWords(h)}</li>`).join("")}</ol></div>`,
    rows: spec.paragraphs.map((p, i) => `<div class="rd-para de-text"><span class="rd-num">${i + 1}</span>${prose(p)}</div>`),
    choices: spec.headings.map((h, k) => `${letter(k)}) ${h}`), answer: spec.answer,
    what: "Headings", rowName: (i) => `paragraph ${i + 1}`,
  });
}

function ads(body, spec, ctx) {
  return matchCard(body, spec, ctx, {
    lead: `<div class="rd-ads">${spec.ads.map((a, k) => `<article class="rd-ad"><span class="rd-ad-key">${letter(k)}</span>
        <h5 class="de-text">${clickableWords(a.title)}</h5><div class="de-text small">${prose(a.body)}</div></article>`).join("")}</div>`,
    rows: spec.situations.map((s) => `<div class="de-text">${clickableWords(s)}</div>`),
    choices: spec.ads.map((a, k) => `${letter(k)}) ${short(a.title, 50)}`), answer: spec.answer, none: true,
    what: "Ads to situations", rowName: (i) => `situation ${i + 1} "${short(spec.situations[i], 50)}"`,
  });
}

function opinions(body, spec, ctx) {
  const name = (who) => String(who).split(",")[0].trim();
  return matchCard(body, spec, ctx, {
    lead: `<div class="rd-topic"><span class="eyebrow">Topic</span> <b class="de-text">${clickableWords(spec.topic)}</b></div>
      <div class="rd-posts">${spec.posts.map((p) => `<article class="rd-post"><div class="rd-post-who"><span class="rd-avatar">${esc(name(p.who).charAt(0))}</span><b>${esc(p.who)}</b></div>
        <div class="de-text">${prose(p.body)}</div></article>`).join("")}</div>`,
    rows: spec.statements.map((s) => `<div class="de-text">${clickableWords(s)}</div>`),
    choices: spec.posts.map((p) => name(p.who)), answer: spec.answer,
    what: `Opinions on "${short(spec.topic, 60)}"`, rowName: (i) => `statement ${i + 1} "${short(spec.statements[i], 50)}"`,
  });
}

/* ---------- gap text ---------- */
function gap_text(body, spec, ctx) {
  const gaps = spec.gaps, n = gaps.length, done = ctx.done;
  const picks = done ? (ctx.result?.answers || []).slice(0, n) : gaps.map(() => null);
  while (picks.length < n) picks.push(null);
  // The text and its markers alternate: text, "1", text, "2", …
  const parts = String(spec.text).split(/\[(\d+)\]/);
  const gapHtml = (i) => {
    const g = gaps[i];
    if (!g) return "";
    if (!done) return `<label class="rd-gap"><span class="rd-gap-n">${i + 1}</span><span class="rd-sr">Gap ${i + 1}</span>${matchSelect(g.options, null, { cls: "rd-gap-sel", attrs: `data-i="${i}"` })}</label>`;
    const ok = picks[i] === g.answer, mine = picks[i] === null ? "—" : g.options[picks[i]];
    return `<span class="rd-gap rd-gap-done ${ok ? "is-right" : "is-wrong"}"><span class="rd-gap-n">${i + 1}</span>${ok ? `<b>${esc(mine)}</b>` : `<del>${esc(mine)}</del> <b>${esc(g.options[g.answer])}</b>`}</span>`;
  };
  let html = "";
  // Newlines in the gap markup would become <br>s below, so flatten it.
  parts.forEach((p, k) => { html += k % 2 ? gapHtml(+p - 1).replace(/\s*\n\s*/g, " ") : clickableWords(p); });
  body.innerHTML = `<div class="rd-gaptext">
      <div class="rd-top"><span class="rd-timer"></span></div>
      <div class="rd-gap-body de-text">${html.split(/\n{2,}/).map((p) => `<p>${p.replace(/\n/g, "<br>")}</p>`).join("")}</div>
      <div class="rd-sub"></div></div>`;
  hearWords(body);
  const sub = $(".rd-sub", body);
  if (done) { sub.innerHTML = scoreLine(picks.filter((p, i) => p === gaps[i].answer).length, n); return; }
  const selects = $$(".rd-gap-sel", body);
  let sent = false, clock = null;
  const finish = async () => {
    if (sent) return;
    sent = true;
    clock?.stop();
    selects.forEach((s) => (s.disabled = true));
    const right = picks.filter((p, i) => p === gaps[i].answer).length;
    const miss = picks.map((p, i) => (p === gaps[i].answer ? null : `[${i + 1}] chose "${p === null ? "nothing" : gaps[i].options[p]}", right "${gaps[i].options[gaps[i].answer]}"`)).filter(Boolean);
    // A wrong gap becomes a review card: its sentence with their choice, and with the right one (the other gaps filled right).
    const sentenceOf = (k) => {
      const sents = String(spec.text).split(/(?<=[.!?])\s+/);
      const s = sents.find((x) => x.includes(`[${k + 1}]`)) || "";
      return (pick) => s.replace(/\[(\d+)\]/g, (_, d) => (+d - 1 === k ? pick : gaps[+d - 1]?.options[gaps[+d - 1].answer] ?? ""));
    };
    const topicOf = (g) => g.topic || (spec.focus || [])[0] || "";
    const errors = picks.map((p, i) => {
      if (p === gaps[i].answer || p === null) return null;
      const s = sentenceOf(i);
      return itemError("", s(gaps[i].options[p]), s(gaps[i].options[gaps[i].answer]), { topic: topicOf(gaps[i]) });
    }).filter(Boolean);
    try {
      await ctx.submit({ score: right / n, answers: [...picks], secs: clock?.elapsed(), errors,
        summary: clip(`Gap text: ${right}/${n} right.` + (miss.length ? ` Missed: ${miss.join("; ")}` : "")),
        missed_topics: [...new Set(gaps.map((g, i) => (picks[i] === g.answer ? "" : topicOf(g))).filter(Boolean))],
        right_topics: [...new Set(gaps.map((g, i) => (picks[i] === g.answer ? topicOf(g) : "")).filter(Boolean))] });
    } catch (e) { sent = false; selects.forEach((s) => (s.disabled = false)); throw e; }
  };
  const bar = submitBar(sub, { label: "Check", onClick: finish, disabled: true, extra: `<span class="muted small rd-left">${n} to fill</span>` });
  body.addEventListener("change", (e) => {
    const s = e.target.closest(".rd-gap-sel");
    if (!s) return;
    picks[+s.dataset.i] = s.value === "" ? null : +s.value;
    s.classList.toggle("set", s.value !== "");
    const left = picks.filter((p) => p === null).length;
    bar.enable(!left);
    $(".rd-left", body).textContent = left ? `${left} to fill` : "All filled";
  });
  clock = cardTimer($(".rd-timer", body), spec, ctx, () => finish().catch((e) => toast(e.message)));
  return () => clock?.stop();
}

export const renderers = { reading, headings, ads, opinions, gap_text };
