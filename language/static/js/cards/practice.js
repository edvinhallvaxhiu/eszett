// Playground cards for grammar and words (a batch of exercises, a mini lesson, the session's new words) and the
// cards that steer a session (the plan, a choice of what comes next, the wrap-up with what the teacher remembers).
import { $, $$, esc, ICONS, renderMarkdown, toast } from "/js/core.js";
import { de, exercise, sayBtn, diffWords, addedText } from "../common.js";
import { itemError, scoreLine, submitBar, keepOf, answersSaid } from "./kit.js";

const TYPE_LABEL = { gap: "Fill the gap", choice: "Choose", order: "Put in order", transform: "Transform", translate: "Translate" };
const rightAnswer = (it) => (it.type === "choice" ? it.options[it.answer] : (it.answers || [])[0] || "");

/** 4-12 short items on one point; each is checked as it's answered, the card is finished once all are. */
function exercises(body, spec, ctx) {
  const items = spec.items;
  if (ctx.done) {
    const answers = ctx.result?.answers || [];
    const right = answers.filter((a) => a?.ok).length;
    body.innerHTML = `<ol class="pg-done-items">${items.map((it, i) => {
      const a = answers[i] || {};
      return `<li class="${a.ok ? "is-right" : "is-wrong"}"><div class="eyebrow">${TYPE_LABEL[it.type] || ""}</div>
        <div class="pg-q-prompt">${it.type === "order" ? esc(it.words.join(" / ")) : renderMarkdown(it.prompt)}</div>
        <div class="small">${a.ok ? ICONS.check : ICONS.x} <span class="de-text">${esc(a.answer ?? "—")}</span>
          ${!a.ok ? `<span class="muted"> · right:</span> <b class="de-text">${esc(rightAnswer(it).replace(/ \| /g, " … "))}</b>` : ""}</div>
        ${it.explain ? `<div class="muted small">${renderMarkdown(it.explain)}</div>` : ""}</li>`;
    }).join("")}</ol>${scoreLine(right, items.length)}`;
    return;
  }
  // (Tandem: the items checked before, kept with the card, come back checked: kit.js keepOf)
  const keep = keepOf(ctx), kept = keep?.get()?.results || [];
  const results = items.map((_, i) => (kept[i] && typeof kept[i].ok === "boolean" ? kept[i] : null));
  // (what the teacher reads with a message, R12: the checked answers, and what is typed in a gap but not checked yet)
  const typed = (i) => (hosts[i]?.querySelector("input:not([type=checkbox]):not([type=radio]), textarea")?.value || "").trim().slice(0, 80);
  const said = () => answersSaid(items.length, results.map((r, i) => (r ? `"${r.answer}" (${r.ok ? "right" : "wrong"})` : typed(i) ? `"${typed(i)}" (typed, not checked yet)` : "")));
  body.innerHTML = `<div class="pg-ex-list">${items.map(() => `<div class="pg-ex"></div>`).join("")}</div><div class="pg-ex-end"></div>`;
  $(".pg-ex-list", body).addEventListener("input", () => { if (!restoring) keep?.set({ results }, said()); });
  let restoring = true;
  const end = $(".pg-ex-end", body);
  const hosts = $$(".pg-ex", body);
  const finish = () => {
    const right = results.filter((r) => r.ok).length;
    const missed = items.map((it, i) => (results[i].ok ? null : `${i + 1}. ${it.prompt || it.words.join(" ")} → they wrote "${results[i].answer}", right: "${rightAnswer(it)}"`)).filter(Boolean);
    // Each item's own topic (else the card's first focus): what they missed counts as a mistake, what they got right
    // counts for topics they've missed before; each wrong item becomes a review card.
    const topicOf = (it, i) => results[i].topic || it.topic || (spec.focus || [])[0] || "";
    const errors = items.map((it, i) => results[i].ok ? null : itemError(it.type === "order" ? "" : it.prompt, results[i].answer, rightAnswer(it),
      { why: it.explain ? it.explain.replace(/[*_`]/g, "") : "", topic: topicOf(it, i) })).filter(Boolean);
    return ctx.submit({
      score: right / items.length,
      summary: `${right}/${items.length} right.` + (missed.length ? ` Missed: ${missed.join("; ")}` : ""),
      answers: results.map((r) => ({ ok: r.ok, answer: r.answer })),
      errors, missed_topics: [...new Set(items.map((it, i) => (results[i].ok ? "" : topicOf(it, i))).filter(Boolean))],
      right_topics: [...new Set(items.map((it, i) => (results[i].ok ? topicOf(it, i) : "")).filter(Boolean))],
    });
  };
  const update = () => {
    const n = results.filter(Boolean).length;
    if (n < items.length) { end.innerHTML = `<div class="muted small">${n} of ${items.length} done</div>`; return; }
    const right = results.filter((r) => r.ok).length;
    end.innerHTML = scoreLine(right, items.length) + `<div class="pg-sub"></div>`;
    submitBar($(".pg-sub", end), { label: "Finish", onClick: finish,
      extra: `<span class="muted small">Think one of yours is right too? Ask Claude on it first.</span>` });
  };
  // (the item's own topic first: a judged answer comes back with Claude's topic, else this one)
  items.forEach((it, i) => exercise(hosts[i], it, { n: i + 1, seed: i + 3, topic: it.topic || (spec.focus || [])[0] || "",
    restore: results[i] ? { answer: results[i].answer, ok: results[i].ok, judged: !!results[i].topic } : null, onResult: (r) => {
      results[i] = { ok: r.ok, answer: r.answer, topic: r.judged ? r.topic : "" };
      update();
      if (restoring) return; // (put back as it was: nothing moves, and nothing is kept again)
      keep?.set({ results }, said());
      hosts[i + 1]?.querySelector("input, textarea")?.focus({ preventScroll: true });
    } }));
  restoring = false;
  if (keep && !kept.length) keep.set({ results }, said());
  update();
}

/** Not graded: the rule, a few examples; the practice comes in the next card. */
function lesson(body, spec, ctx) {
  body.innerHTML = `<div class="pg-lesson md">${renderMarkdown(spec.body)}</div>
    ${(spec.examples || []).length ? `<div class="pg-examples">${spec.examples.map((x) => `<div class="pg-example">${sayBtn(x.de)}<span class="de-text">${esc(x.de)}</span><span class="muted small">${esc(x.en || "")}</span></div>`).join("")}</div>` : ""}
    <div class="pg-sub"></div>`;
  if (!ctx.done) submitBar($(".pg-sub", body), { label: "Got it", onClick: () => ctx.submit({ score: null, summary: "Read the lesson." }) });
}

/** The session's new words: the learner adds the ones they want to their review cards. */
function words(body, spec, ctx) {
  const added = ctx.result?.answers?.added;
  body.innerHTML = `<div class="pg-words">${spec.words.map((w, i) => `<label class="pg-word">
      ${ctx.done ? `<span class="pg-word-mark">${added?.includes(i) ? ICONS.check : ""}</span>` : `<input type="checkbox" data-i="${i}" checked>`}
      ${sayBtn(w.de)}<span class="de-text"><b>${esc(w.de)}</b></span><span class="muted">${esc(w.en)}</span>
      ${w.ex ? `<span class="pg-word-ex de-text small">${esc(w.ex)}</span>` : ""}</label>`).join("")}</div>
    ${ctx.done ? `<p class="muted small">${added?.length ? `${added.length} added to your review cards.` : "None added."}</p>` : `<div class="pg-sub"></div>`}`;
  if (ctx.done) return;
  submitBar($(".pg-sub", body), {
    label: "Add to my review cards",
    extra: `<button type="button" class="btn ghost pg-skip">Skip</button>`,
    onClick: async () => {
      const pick = $$("input[data-i]", body).filter((x) => x.checked).map((x) => +x.dataset.i);
      const res = await de("cards/add", { cards: pick.map((i) => ({ kind: "word", de: spec.words[i].de, en: spec.words[i].en, ex: spec.words[i].ex, level: spec.level })) });
      toast(addedText(res, "added to your cards"));
      const left = spec.words.filter((_, i) => !pick.includes(i)).map((w) => w.de);
      await ctx.submit({ score: null, answers: { added: pick },
        summary: `Added ${pick.length} of ${spec.words.length} words to their review cards${pick.length ? `: ${pick.map((i) => spec.words[i].de).join(", ")}` : ""}.${left.length ? ` Left out: ${left.join(", ")}.` : ""}` });
    },
  });
  $(".pg-skip", body).onclick = async (e) => {
    const all = $$(".pg-sub button", body);
    all.forEach((b) => (b.disabled = true));
    try { await ctx.submit({ score: null, summary: "Skipped adding the words.", answers: { added: [] } }); }
    catch (err) { toast(err.message); all.forEach((b) => (b.disabled = false)); }
  };
}

function plan(body, spec, ctx) {
  body.innerHTML = `<div class="pg-plan md">${renderMarkdown(spec.body)}</div><div class="pg-sub"></div>`;
  if (!ctx.done) submitBar($(".pg-sub", body), { label: "Los geht's", onClick: () => ctx.submit({ score: null, summary: "Ready: start." }) });
}

/** The learner picks what comes next; the teacher is told. */
function choice(body, spec, ctx) {
  const picked = ctx.result?.choice;
  body.innerHTML = `<p class="pg-choice-q"><b>${esc(spec.question)}</b></p><div class="pg-choices">${spec.options.map((o, i) =>
    `<button type="button" class="pg-choice ${picked === o.label ? "on" : ""}" data-i="${i}" ${ctx.done ? "disabled" : ""}><b>${esc(o.label)}</b>${o.detail ? `<span class="muted small">${esc(o.detail)}</span>` : ""}</button>`).join("")}</div>`;
  if (ctx.done) return;
  $$(".pg-choice", body).forEach((b) => (b.onclick = async () => {
    const o = spec.options[+b.dataset.i];
    $$(".pg-choice", body).forEach((x) => { x.disabled = true; x.classList.toggle("on", x === b); });
    try { await ctx.submit({ score: null, choice: o.label, summary: `They chose: ${o.label}.` }); }
    catch (e) { toast(e.message); $$(".pg-choice", body).forEach((x) => (x.disabled = false)); }
  }));
}

/** The end of a session: how it went. What the teacher learnt about them (spec.memories) goes to their memory in the
    background, weighed by its maintainer with the rest of the session: nothing to approve here. */
function wrap(body, spec, ctx) {
  body.innerHTML = `<div class="pg-wrap">
      <p>${esc(spec.summary)}</p>
      <div class="pg-wrap-cols">
        ${(spec.well || []).length ? `<div><div class="eyebrow">Went well</div><ul>${spec.well.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
        ${(spec.fix || []).length ? `<div><div class="eyebrow">To work on</div><ul>${spec.fix.map((x) => `<li>${esc(x)}</li>`).join("")}</ul></div>` : ""}
      </div>
    </div><div class="pg-sub"></div>`;
  if (ctx.done) return;
  submitBar($(".pg-sub", body), { label: "Finish the session", onClick: () => ctx.submit({ score: null, summary: "Session finished." }) });
}

export const renderers = { exercises, lesson, words, plan, choice, wrap };
