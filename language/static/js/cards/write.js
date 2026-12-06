// Playground cards for writing: an email, a form to fill in, a forum post, an essay, a story told from pictures, a message
// rewritten in the other register (du ↔ Sie), and an English text to write in German. Free writing is assessed by
// Claude; the form is checked here.
// The free-writing cards share one writing pad: a textarea, a live word count, the points to cover
// (ticked by the learner as a reminder) and a draft kept in the browser, so a reload doesn't lose what they wrote.
import { $, $$, esc, ICONS, store } from "/js/core.js";
import { check, diffWords, ownKey } from "../common.js";
import { assess, feedback, figure, fixIt, fixLine, scoreLine, submitBar, timer, keepOf, clip, answersSaid, fitSummary } from "./kit.js";

const countWords = (s) => (s.trim().match(/\S+/g) || []).length;
const paras = (s) => esc(s || "").replace(/\n/g, "<br>");
// ctx.key names the card's place (a session's card, a drill), so two cards with the same title never share a draft.
const draftKey = (spec, ctx) => ownKey(`pg.draft.${ctx.key || `${ctx.mode || "session"}.${ctx.n ?? ""}.${spec.title || spec.type}`}`);
const dropDraft = (key) => { try { localStorage.removeItem(key); } catch {} };

const TIPS = {
  du: { open: "Liebe Anna, / Lieber Tom, / Hallo Tom,", close: "Viele Grüße / Liebe Grüße / Bis bald!", say: "du, dich, dir, dein" },
  Sie: { open: "Sehr geehrte Frau Weber, / Sehr geehrter Herr Kaya, / Sehr geehrte Damen und Herren,", close: "Mit freundlichen Grüßen", say: "Sie, Ihnen, Ihr (capitalised)" },
};
// letter: the greeting and closing too (an email, a message to rewrite); otherwise only the pronouns.
const registerTip = (r, letter = true) => TIPS[r] ? `<div class="wr-tip small"><span class="chip">${esc(r)}</span>
  <span>${letter ? `<b>Start:</b> <span class="de-text">${esc(TIPS[r].open)}</span> · <b>End:</b> <span class="de-text">${esc(TIPS[r].close)}</span> · ` : ""}<b>Use:</b> ${esc(TIPS[r].say)}</span></div>` : "";

/** A message the learner answers or rewrites, drawn as a mail or a forum post. */
const mail = (m, label = "From") => `<div class="wr-mail"><div class="wr-mail-head small"><span class="muted">${esc(label)}</span> <b>${esc(m.from || m.who || "")}</b></div>
  <div class="wr-mail-body de-text">${paras(m.body)}</div></div>`;

/** The writing pad, open. Returns {text(), lock(on), destroy()}; onTimeUp() when spec.timer runs out. */
function pad(host, spec, ctx, { onTimeUp } = {}) {
  const points = spec.points || [], key = draftKey(spec, ctx);
  const draft = store.get(key, null) || {};
  host.innerHTML = `<div class="wr-pad">
      ${points.length ? `<div class="wr-points"><div class="eyebrow">Cover these points</div>${points.map((p, i) =>
        `<label class="wr-point"><input type="checkbox" data-i="${i}" ${draft.ticks?.includes(i) ? "checked" : ""}><span class="de-text">${esc(p)}</span></label>`).join("")}</div>` : ""}
      <textarea class="free-in wr-text-in de-text" lang="de" spellcheck="false" autocomplete="off" rows="8" aria-label="Your text" placeholder="Schreiben Sie hier…">${esc(draft.text || "")}</textarea>
      <div class="wr-bar"><span class="wr-count small"></span>${spec.timer ? `<span class="wr-timer"></span>` : ""}</div>
    </div>`;
  const ta = $("textarea", host), count = $(".wr-count", host);
  const size = () => { ta.style.height = "auto"; ta.style.height = `${ta.scrollHeight + 2}px`; };
  // (the draft is the pad's own, as before; in Tandem the teacher reads where it stands too: kit.js keepOf)
  const said = () => { const t = ta.value.trim(), n = countWords(t); return n ? clip(`${n} words written so far${spec.words ? ` (at least ${spec.words} asked)` : ""}: "${t}"`, 700) : "Nothing written yet."; };
  const save = () => { store.set(key, { text: ta.value, ticks: $$(".wr-point input", host).filter((x) => x.checked).map((x) => +x.dataset.i) }); keepOf(ctx)?.set(null, said()); };
  const paint = () => {
    const n = countWords(ta.value);
    count.textContent = spec.words ? `${n} / ${spec.words} words` : `${n} ${n === 1 ? "word" : "words"}`;
    count.classList.toggle("ok", !!spec.words && n >= spec.words);
  };
  ta.addEventListener("input", () => { size(); paint(); save(); });
  host.addEventListener("change", (e) => { if (e.target.closest(".wr-point")) save(); });
  paint();
  keepOf(ctx)?.set(null, said());
  requestAnimationFrame(size);
  let over = false;
  // (at zero: checked as it stands; in Tandem its report waits for the learner's Submit, kit.js cardTimer)
  const clock = spec.timer ? timer($(".wr-timer", host), spec.timer, { onEnd: () => { over = true; ta.readOnly = true; ctx.timeUp?.(); onTimeUp?.(); } }) : null;
  return {
    text: () => ta.value.trim(),
    secs: () => clock?.elapsed(),
    lock(on) { ta.readOnly = on || over; },
    clear() { dropDraft(key); },
    destroy() { clock?.stop(); },
  };
}

/** A free-writing card: the task on top, the pad, then Claude's assessment. o: {top, label, note}. */
function writing(body, spec, ctx, { top, label, note = "" }) {
  if (ctx.done) {
    const r = ctx.result || {}, text = r.answers?.text || "";
    body.innerHTML = `${top}<div class="wr-done">
        <div class="eyebrow">What you wrote · ${countWords(text)} words</div>
        ${text ? `<div class="wr-written de-text">${paras(text)}</div>` : `<p class="muted small">Nothing written.</p>`}
      </div>${feedback(r.feedback, { answer: text })}`;
    return;
  }
  body.innerHTML = `${top}<div class="wr-host"></div><div class="wr-fb"></div><div class="wr-fix"></div><div class="wr-sub"></div>`;
  // The timer can end the card: it presses Submit, so a timed-out card goes through the same single path.
  let timeUp = false, bar = null, done = null;
  const p = pad($(".wr-host", body), spec, ctx, { onTimeUp: () => { timeUp = true; bar?.button.click(); } });
  bar = submitBar($(".wr-sub", body), {
    label: "Submit for feedback",
    extra: `<span class="muted small">Claude reads it and marks every error.</span>`,
    onClick: async () => {
      const text = p.text(), n = countWords(text);
      if (!text && !timeUp) throw new Error("Write something first.");
      p.lock(true);
      // Assessed once: if only the submit fails, pressing again doesn't ask Claude a second time.
      if (done?.text !== text) {
        try { done = { text, fb: text ? await assess($(".wr-fb", body), ctx, { spec, answer: text, secs: p.secs(), note }, { hold: !spec.timer }) : null }; }
        catch (e) { p.lock(false); throw e; }
      }
      const fb = done.fb;
      // Not under exam conditions: they fix their own mistakes, then see the corrections and the model.
      if (fb && !spec.timer && !("fix" in done)) {
        $(".wr-sub", body).hidden = true;
        done.fix = await fixIt($(".wr-fix", body), fb.errors);
        $(".wr-sub", body).hidden = false;
        $(".wr-fb", body).innerHTML = feedback(fb);
      }
      p.destroy();
      const unmet = (fb?.points || []).filter((x) => !x.met).map((x) => x.point);
      const short = spec.words && n < spec.words ? ` Under the ${spec.words}-word minimum.` : "";
      try {
        await ctx.submit(fb ? {
          score: fb.score, band: fb.band, errors: fb.errors, feedback: fb, answers: { text },
          missed_topics: [...new Set((fb.errors || []).map((e) => e.topic).filter(Boolean))].slice(0, 3),
          summary: fitSummary(`${label}, ${n} words${timeUp ? " (time ran out)" : ""}: `, fb.summary || "", `${short}${unmet.length ? ` Points not covered: ${unmet.join("; ")}.` : ""}${fixLine(done.fix)}`, 700),
          fix: done.fix || undefined,
        } : { score: 0, answers: { text: "" }, summary: `${label}: time ran out before they wrote anything.` });
      } catch (e) { p.lock(false); throw e; }
      p.clear();
    },
  });
  return () => p.destroy();
}

function email(body, spec, ctx) {
  const top = `<div class="wr-task">
      <p class="wr-situation">${esc(spec.situation)}</p>
      ${spec.message?.body ? mail(spec.message) : ""}
      ${registerTip(spec.register)}
      ${spec.words ? `<p class="muted small">At least ${spec.words} words.</p>` : ""}
    </div>`;
  return writing(body, spec, ctx, { top, label: "Email", note: spec.register ? `The email should be written with "${spec.register}" throughout.` : "" });
}

function forum(body, spec, ctx) {
  const top = `<div class="wr-task">
      <div class="eyebrow">Forum · <span class="de-text">${esc(spec.topic)}</span></div>
      ${spec.post?.body ? mail(spec.post, "Post by") : ""}
      <p class="wr-situation">${esc(spec.prompt)}</p>
      ${spec.words ? `<p class="muted small">At least ${spec.words} words.</p>` : ""}
    </div>`;
  return writing(body, spec, ctx, { top, label: "Forum post" });
}

function picture_story(body, spec, ctx) {
  const top = `<div class="wr-task">
      <div class="wr-pics">${(spec.images || []).map((img, i) => `<div class="wr-pic"><span class="wr-num">${i + 1}</span>${figure(img, ctx)}</div>`).join("")}</div>
      <p class="wr-situation">${esc(spec.prompt)}</p>
      ${spec.words ? `<p class="muted small">At least ${spec.words} words.</p>` : ""}
    </div>`;
  return writing(body, spec, ctx, { top, label: "Picture story", note: "A story told from the pictures in order" });
}

function register(body, spec, ctx) {
  const from = spec.to === "Sie" ? "du" : "Sie";
  const top = `<div class="wr-task">
      ${mail({ from, body: spec.text }, "Written with")}
      <p class="wr-situation"><b>Rewrite it with ${esc(spec.to)}.</b> ${esc(spec.prompt || "")}</p>
      ${registerTip(spec.to)}
    </div>`;
  return writing(body, spec, ctx, { top, label: `Register change to ${spec.to}`,
    note: `Register change to ${spec.to}: check pronouns, verb forms, possessives, greeting and closing are consistently ${spec.to}` });
}

/** An English text written in German part by part: a box under each part, then Claude's verdict on each (any correct,
    natural German counts, not only the teacher's reference). */
/** An essay: free writing on a topic, sometimes from a German text, in one box. */
function essay(body, spec, ctx) {
  const top = `<div class="wr-task">
      <div class="eyebrow">Essay · <span class="de-text">${esc(spec.topic)}</span></div>
      ${spec.source ? `<div class="wr-mail"><div class="wr-mail-body de-text">${paras(spec.source)}</div></div>` : ""}
      <p class="wr-situation">${esc(spec.prompt)}</p>
      ${spec.words ? `<p class="muted small">At least ${spec.words} words.</p>` : ""}
    </div>`;
  return writing(body, spec, ctx, { top, label: "Essay" });
}

function translation(body, spec, ctx) {
  const parts = spec.parts, gl = spec.glossary || [];
  const head = `<div class="wr-task">
      ${spec.setting ? `<p class="wr-situation">${esc(spec.setting)}</p>` : ""}
      ${registerTip(spec.register, false)}
      ${gl.length ? `<details class="tr-gloss"><summary class="small">Words you may need</summary><dl>${gl.map((g) =>
        `<div><dt>${esc(g.en)}</dt><dd class="de-text">${esc(g.de)}</dd></div>`).join("")}</dl></details>` : ""}
      ${spec.text ? `<div class="wr-mail"><div class="wr-mail-body">${paras(spec.text)}</div></div>` : ""}
    </div>`;
  if (spec.text) return writing(body, spec, ctx, { top: head, label: "Translation",
    note: "A translation from English of the whole text. Any correct, natural German that says what the English says counts, whatever its wording; mark what's wrong or missing." });
  if (ctx.done) {
    const r = ctx.result || {}, said = r.answers?.parts || [], items = r.feedback?.items || [];
    body.innerHTML = `${head}<ol class="tr-parts is-done">${parts.map((en, i) => {
      const it = items[i], mine = said[i] || "";
      const better = it && !it.ok ? it.better || spec.answers[i] : "";
      return `<li class="tr-part ${it ? (it.ok ? "is-right" : "is-wrong") : ""}"><div class="tr-en">${esc(en)}</div>
        <div class="tr-mine">${it ? (it.ok ? ICONS.check : ICONS.x) : ""}<span class="de-text">${mine ? (better ? diffWords(mine, better) : esc(mine)) : `<span class="muted">Nothing written.</span>`}</span></div>
        ${better ? `<div class="tr-better small"><span class="muted">Better:</span> <b class="de-text">${esc(better)}</b></div>` : ""}
        ${it?.note ? `<div class="tr-note muted small">${esc(it.note)}</div>` : ""}</li>`;
    }).join("")}</ol>${feedback(r.feedback && { ...r.feedback, items: [] })}`;
    return;
  }
  const key = draftKey(spec, ctx), draft = store.get(key, null) || [];
  body.innerHTML = `${head}<ol class="tr-parts">${parts.map((en, i) => `<li class="tr-part"><label>
      <div class="tr-en">${esc(en)}</div>
      <textarea class="free-in tr-in de-text" lang="de" rows="1" spellcheck="false" autocomplete="off" data-i="${i}" aria-label="Part ${i + 1} in German" placeholder="Auf Deutsch…">${esc(draft[i] || "")}</textarea>
    </label></li>`).join("")}</ol>
    <div class="wr-bar"><span class="wr-count small"></span>${spec.timer ? `<span class="wr-timer"></span>` : ""}</div>
    <div class="wr-fb"></div><div class="wr-fix"></div><div class="wr-sub"></div>`;
  const ins = $$(".tr-in", body), count = $(".wr-count", body);
  const size = (ta) => { ta.style.height = "auto"; ta.style.height = `${ta.scrollHeight + 2}px`; };
  const paint = () => { const n = ins.filter((x) => x.value.trim()).length; count.textContent = `${n} of ${parts.length} parts written`; count.classList.toggle("ok", n === parts.length); };
  const said = () => answersSaid(parts.length, ins.map((x) => (x.value.trim() ? `"${clip(x.value.trim(), 120)}"` : "")), "written");
  $(".tr-parts", body).addEventListener("input", (e) => { if (e.target.matches(".tr-in")) size(e.target); paint(); store.set(key, ins.map((x) => x.value)); keepOf(ctx)?.set(null, said()); });
  keepOf(ctx)?.set(null, said());
  // Enter goes on to the next part (Shift+Enter for a new line); on the last one it submits.
  ins.forEach((x, i) => x.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || e.shiftKey) return;
    e.preventDefault();
    ins[i + 1] ? ins[i + 1].focus() : bar.button.click();
  }));
  paint();
  requestAnimationFrame(() => ins.forEach(size));
  let timeUp = false, done = null, clock = null;
  const lock = (on) => ins.forEach((x) => (x.readOnly = on || timeUp));
  const bar = submitBar($(".wr-sub", body), {
    label: "Submit for feedback",
    extra: `<span class="muted small">Claude checks each part: any correct German counts.</span>`,
    onClick: async () => {
      const said = ins.map((x) => x.value.trim());
      if (!said.some(Boolean) && !timeUp) throw new Error("Write at least one part first.");
      lock(true);
      const answer = parts.map((en, i) => `${i + 1}. English: ${en}\n   Learner: ${said[i] || "(left empty)"}`).join("\n");
      if (done?.answer !== answer) {
        try {
          done = { answer, fb: said.some(Boolean) ? await assess($(".wr-fb", body), ctx, { spec, answer, secs: clock?.elapsed(),
            note: "A translation from English, part by part. Judge every part in items, in order: ok when the German is correct and says what the English says (any correct, natural wording counts, not only the reference answers; an empty part is not ok); note says what is wrong or what was good, in a few English words; better is a correct, natural version close to the learner's own words. corrected: their whole text, fixed. model: the parts as one natural German text." }, { hold: !spec.timer }) : null };
        } catch (e) { lock(false); throw e; }
      }
      clock?.stop();  // only once it's assessed: a failed try leaves the clock running, as on the other writing cards
      if (done.fb && !spec.timer && !("fix" in done)) {
        $(".wr-sub", body).hidden = true;
        done.fix = await fixIt($(".wr-fix", body), done.fb.errors);
        $(".wr-sub", body).hidden = false;
        $(".wr-fb", body).innerHTML = feedback({ ...done.fb, items: [] });
      }
      const fb = done.fb, items = fb?.items || [], right = items.filter((x) => x.ok).length;
      // Which parts went wrong first (part number and what they wrote), then Claude's summary: a long summary can't push them out.
      const missed = items.slice(0, parts.length).map((x, i) => (x.ok ? null : `${i + 1} "${said[i] || "nothing"}"`)).filter(Boolean);
      try {
        await ctx.submit(fb ? {
          score: fb.score, band: fb.band, errors: fb.errors, feedback: fb, answers: { parts: said },
          missed_topics: [...new Set((fb.errors || []).map((e) => e.topic).filter(Boolean))].slice(0, 3),
          summary: fitSummary(`Translation, ${right}/${parts.length} parts right${timeUp ? " (time ran out)" : ""}.${missed.length ? ` Wrong: ${missed.join("; ")}.` : ""} `, fb.summary || "", fixLine(done.fix), 800),
          fix: done.fix || undefined,
        } : { score: 0, answers: { parts: said }, summary: "Translation: time ran out before they wrote anything." });
      } catch (e) { lock(false); throw e; }
      dropDraft(key);
    },
  });
  clock = spec.timer ? timer($(".wr-timer", body), spec.timer, { onEnd: () => { timeUp = true; lock(true); ctx.timeUp?.(); bar.button.click(); } }) : null;
  return () => clock?.stop();
}

/** A form to fill in from a text about the person; each field is checked here, forgivingly. */
function form(body, spec, ctx) {
  const fields = spec.fields, info = `<div class="wr-doc de-text">${paras(spec.info)}</div>`;
  if (ctx.done) {
    const answers = ctx.result?.answers?.fields || [];
    const right = answers.filter((a) => a?.ok).length;
    body.innerHTML = `${info}<div class="wr-form is-done">${fields.map((f, i) => {
      const a = answers[i] || {};
      return `<div class="wr-field ${a.ok ? "is-right" : "is-wrong"}"><span class="wr-flabel de-text">${esc(f.label)}</span>
        <span class="wr-fval">${a.ok ? ICONS.check : ICONS.x}<span class="de-text">${esc(a.answer || "—")}</span>
        ${!a.ok ? `<span class="muted small">right:</span> <b class="de-text">${esc(f.answers[0])}</b>` : ""}</span></div>`;
    }).join("")}</div>${scoreLine(right, fields.length)}`;
    return;
  }
  const key = draftKey(spec, ctx), draft = store.get(key, null) || [];
  body.innerHTML = `${info}<div class="wr-form">${fields.map((f, i) => `<label class="wr-field"><span class="wr-flabel de-text">${esc(f.label)}</span>
      <input type="text" class="free-in wr-fin de-text" lang="de" spellcheck="false" autocomplete="off" data-i="${i}" value="${esc(draft[i] || "")}">
</label>`).join("")}
    ${spec.timer ? `<div class="wr-bar"><span class="wr-timer"></span></div>` : ""}</div><div class="wr-sub"></div>`;
  const inputs = $$(".wr-fin", body);
  let clock = null;
  const said = () => answersSaid(fields.length, inputs.map((x, i) => (x.value.trim() ? `${fields[i].label}: "${clip(x.value.trim(), 60)}"` : "")), "filled in");
  $(".wr-form", body).addEventListener("input", () => { store.set(key, inputs.map((x) => x.value)); keepOf(ctx)?.set(null, said()); });
  keepOf(ctx)?.set(null, said());
  const bar = submitBar($(".wr-sub", body), {
    label: "Check",
    onClick: async () => {
      clock?.stop();
      const res = fields.map((f, i) => ({ answer: inputs[i].value.trim(), ok: check(inputs[i].value, f.answers).ok }));
      inputs.forEach((x) => (x.readOnly = true));
      const right = res.filter((r) => r.ok).length;
      const wrong = fields.map((f, i) => (res[i].ok ? null : `${f.label}: "${res[i].answer || "(empty)"}", expected "${f.answers[0]}"`)).filter(Boolean);
      try {
        await ctx.submit({
          score: right / fields.length, answers: { fields: res },
          summary: `Form: ${right}/${fields.length} fields right.${wrong.length ? ` Wrong: ${wrong.join("; ")}` : ""}`.slice(0, 400),
        });
      } catch (e) { inputs.forEach((x) => (x.readOnly = false)); throw e; }
      dropDraft(key);
    },
  });
  // Enter moves to the next field; on the last one it checks.
  inputs.forEach((x, i) => x.addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    inputs[i + 1] ? inputs[i + 1].focus() : bar.button.click();
  }));
  clock = spec.timer ? timer($(".wr-timer", body), spec.timer, { onEnd: () => { ctx.timeUp?.(); bar.button.click(); } }) : null;
  return () => clock?.stop();
}

export const renderers = { email, form, forum, picture_story, register, translation, essay };
