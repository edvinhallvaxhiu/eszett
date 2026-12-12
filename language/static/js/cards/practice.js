// Playground cards for grammar and words (a batch of exercises, a mini lesson, the session's new words) and the
// cards that steer a session (the plan, a choice of what comes next, the wrap-up with what the teacher remembers).
import { $, $$, esc, ICONS, renderMarkdown, toast } from "/js/core.js";
import { de, exercise, sayBtn, speak, check, answersFor, diffWords, addedText, wordRounds, evenGroups, wordGroupSize, pluralNote, WORD_RIGHT } from "../common.js";
import { itemError, scoreLine, submitBar, keepOf, answersSaid, isAsleep, clip } from "./kit.js";

const TYPE_LABEL = { gap: "Fill the gap", choice: "Choose", order: "Put in order", transform: "Transform", translate: "Translate" };
const rightAnswer = (it) => (it.type === "choice" ? it.options[it.answer] : (it.answers || [])[0] || "");

/** 3-12 short items on one point; each is checked as it's answered, the card is finished once all are. */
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

/** New words, learnt on the card as a unit's Words step teaches its own (common.js wordRounds). A group of them
    (their setting at most, wordGroupSize; a longer list goes group by group) is met one word at a time, with its English, an example and
    its sound; then each is typed from its English, in rounds, until every one has been right WORD_RIGHT times (a miss
    takes one back, and is typed once correctly before going on, as in a unit's Words step). Then they choose which go into their review cards. The practice can be stopped early, and gives no
    score: words typed minutes after they were read say little about knowing them. How it went (the words missed,
    whether it was finished) goes in the card's result and report. */
function words(body, spec, ctx) {
  // (a noun the teacher wrote with its plural, "die Untersuchung, -en": the noun is the word, its plural shown beside it)
  const list = spec.words.map((w) => { const p = pluralNote(w.de); return p ? { ...w, de: p.de, plural: w.plural || p.plural } : w; });
  const res = ctx.result?.answers || {};
  const mark = (ok) => `<span class="pg-word-mark ${ok ? "" : "is-wrong"}">${ok ? ICONS.check : ICONS.x}</span>`;
  const row = (w, lead) => `<label class="pg-word">${lead}${sayBtn(w.de)}<span class="de-text"><b>${esc(w.de)}</b>${w.plural ? `<span class="muted small"> · ${esc(w.plural)}</span>` : ""}</span><span class="muted">${esc(w.en)}</span>
      ${w.ex ? `<span class="pg-word-ex de-text small">${esc(w.ex)}</span>` : ""}</label>`;
  if (ctx.done) {
    const tried = Array.isArray(res.practice) ? res.practice : [], learnt = tried.filter((t) => t.right >= WORD_RIGHT).length;
    body.innerHTML = `<div class="pg-words">${list.map((w, i) => row(w, `<span class="pg-word-mark">${res.added?.includes(i) ? ICONS.check : ""}</span>`)).join("")}</div>
      <p class="muted small">${tried.length ? `Practised: ${learnt === list.length ? "every word" : `${learnt} of ${list.length} words`} typed right ${WORD_RIGHT} times. ` : ""}${res.added?.length ? `${res.added.length} added to your review cards.` : "None added."}</p>`;
    return;
  }
  let groups = [], rounds = []; // (cut once their setting is read: start)
  const of = (i) => rounds[groups.findIndex((g) => g.includes(i))];
  const right = (i) => of(i).right(i), missed = (i) => of(i).missed(i);
  const all = list.map((_, i) => i);
  const answers = () => all.reduce((n, i) => n + of(i).tries(i), 0);
  const learnt = () => all.filter((i) => right(i) >= WORD_RIGHT).length;
  const said = () => all.filter((i) => of(i).tries(i)).map((i) => ({ de: list[i].de, right: right(i), missed: missed(i) }));
  const practised = () => {
    if (!answers()) return "Practice skipped. ";
    const slips = all.filter(missed).map((i) => `${list[i].de}${missed(i) > 1 ? ` (${missed(i)}×)` : ""}`);
    return `${learnt() === list.length ? `Practised until each was typed right ${WORD_RIGHT} times from its English` : `Practice stopped early: ${learnt()} of ${list.length} words typed right ${WORD_RIGHT} times`} (${answers()} answers)${
      slips.length ? `; missed: ${slips.join(", ")}` : "; none missed"}. `;
  };
  const quiet = () => isAsleep(body); // (drawn behind another card: nothing is said aloud)
  // Tandem: where they are on the card, as its teacher reads it with their next message (kit.js keepOf), and the counts,
  // so a practice goes on where it was when the card is drawn again. Never the answer to the word being asked.
  const keep = keepOf(ctx);
  let lastAnswer = "";
  const tell = (now) => {
    const slips = all.filter(missed).map((i) => `${list[i].de}${missed(i) > 1 ? ` (${missed(i)}×)` : ""}`);
    keep?.set({ right: all.map((i) => right(i)), missed: all.map((i) => missed(i)), tries: all.map((i) => of(i).tries(i)) },
      // (their last answer before the list of misses: the page's line is cut at 600 characters, agentic.py PAGE_CAP)
      clip(`${now} ${answers() ? `${lastAnswer ? `Their last answer: ${lastAnswer}. ` : ""}So far ${learnt()} of ${list.length} words typed right ${WORD_RIGHT} times, in ${answers()} answers${
        slips.length ? `; missed: ${slips.join(", ")}` : "; none missed"}.` : "Nothing typed yet."}`, 600));
  };

  /* --- a group's words, one at a time --- */
  const meet = (g, k = 0) => {
    const i = groups[g][k], w = list[i], lastOne = k === groups[g].length - 1;
    body.innerHTML = `<div class="pg-wp"><div class="pg-wp-top"><span class="eyebrow">New word · ${i + 1} of ${list.length}</span>
        <button type="button" class="linklike small pg-wp-skip">Skip the practice</button></div>
      <p class="pg-wm-de de-text">${sayBtn(w.de)}<b>${esc(w.de)}</b></p>
      ${w.plural ? `<p class="pg-wm-pl muted small">${/^[-–¨"]|^(kein|ohne|nur)\s|^die\s/.test(w.plural) ? "Plural: " : ""}<span class="de-text">${esc(w.plural)}</span></p>` : ""}
      <p class="pg-wm-en">${esc(w.en)}</p>
      ${w.ex ? `<p class="pg-wm-ex de-text">${esc(w.ex)}</p>` : ""}
      <div class="pg-actions">${k ? `<button type="button" class="btn ghost pg-wm-back">Back</button>` : ""}<button type="button" class="btn primary pg-wm-next">${lastOne ? `Practise ${groups[g].length === 1 ? "it" : `these ${groups[g].length}`}` : "Next"}</button></div></div>`;
    $(".pg-wp-skip", body).onclick = choose;
    if (k) $(".pg-wm-back", body).onclick = () => meet(g, k - 1);
    $(".pg-wm-next", body).onclick = () => (lastOne ? practise(g) : meet(g, k + 1));
    if (!quiet()) { speak(w.de); $(".pg-wm-next", body).focus({ preventScroll: true }); }
    tell(`Meeting the words one at a time: word ${i + 1} of ${list.length} is on screen ("${w.de}"), with its English and an example.`);
  };

  /* --- the group typed from the English, round after round, until each has been right WORD_RIGHT times --- */
  const practise = (g) => {
    const total = list.length * WORD_RIGHT, got = () => all.reduce((n, i) => n + Math.min(right(i), WORD_RIGHT), 0);
    const show = () => {
      const ask = rounds[g].next();
      if (!ask) return g + 1 < groups.length ? meet(g + 1) : choose();
      const i = ask.id, w = list[i];
      body.innerHTML = `<div class="pg-wp"><div class="pg-wp-top"><span class="eyebrow">In German · ${got()} of ${total} right</span>
          <button type="button" class="linklike small pg-wp-skip">Stop here</button></div>
        <div class="wr-bar"><i style="width:${Math.round((got() / total) * 100)}%"></i></div>
        <p class="pg-wp-en">${esc(w.en)}<span class="wr-dots" title="Right ${right(i)} of ${WORD_RIGHT} times">${Array.from({ length: WORD_RIGHT }, (_, n) => `<i class="${n < right(i) ? "on" : ""}"></i>`).join("")}</span></p>
        <form class="pg-wp-form"><input class="text-in de-text" aria-label="${esc(w.en)} in German" autocomplete="off" autocapitalize="off" spellcheck="false"
            placeholder="${/^(der|die|das)\s/i.test(w.de) ? "With der, die or das" : "In German"}"><button type="submit" class="btn primary">Check</button></form>
        <div class="pg-wp-out" aria-live="polite"></div></div>`;
      const form = $(".pg-wp-form", body), inp = $("input", form), out = $(".pg-wp-out", body);
      const how = `Practising: each word typed from its English until right ${WORD_RIGHT} times (a miss takes one back and is typed once correctly; a noun needs its article).`;
      tell(`${how} Asked now: "${w.en}" (the answer isn't yours to give).`);
      let answered = false, counted = false;
      $(".pg-wp-skip", body).onclick = choose;
      form.onsubmit = (e) => {
        e.preventDefault();
        if (answered) return show();
        const r = check(inp.value.trim(), answersFor(w.de));
        if (!counted) { // (the first answer to this asking counts; after a miss, typing it correctly only moves on: unit.js learnSession)
          counted = true;
          rounds[g].answer(i, r.ok, ask.counts);
          lastAnswer = `for "${w.en}" they typed "${inp.value.trim().slice(0, 80) || "nothing"}", which the card marked ${r.ok ? "right" : `wrong (its answer: ${w.de})`}`;
          $$(".wr-dots i", body).forEach((d, n) => d.classList.toggle("on", n < right(i)));
          $(".eyebrow", body).textContent = `In German · ${got()} of ${total} right`; // (the count and the bar with this answer in them)
          $(".wr-bar i", body).style.width = `${Math.round((got() / total) * 100)}%`;
        }
        out.innerHTML = `<div class="pg-wp-right ${r.ok ? "ok-text" : "bad-text"}">${r.ok ? ICONS.check : ICONS.x}${sayBtn(w.de)}<b class="de-text">${esc(w.de)}</b></div>
          ${r.ok ? (r.note ? `<div class="muted small">${r.note}</div>` : "") : `<div class="muted small">${r.note ? r.note + " " : ""}Type it once correctly to move on. It comes back in a later round.</div>`}${
          w.ex ? `<div class="de-text small pg-wp-ex">${esc(w.ex)}</div>` : ""}`;
        if (!quiet()) speak(w.de);
        if (!r.ok) { // (its answer on screen, typed again before going on)
          tell(`${how} Missed "${w.en}": its answer is on screen, and they type it once correctly to move on.`);
          inp.value = "";
          if (!quiet()) inp.focus({ preventScroll: true });
          return;
        }
        answered = true;
        tell(`${how} The answer to "${w.en}" is on screen now.`);
        inp.readOnly = true;
        $("button", form).textContent = rounds[g].open().length ? "Next" : g + 1 < groups.length ? "Next words" : "Done";
        $("button", form).focus({ preventScroll: true });
      };
      if (!quiet()) inp.focus({ preventScroll: true });
    };
    show();
  };

  /* --- which of them go into their review cards --- */
  const choose = () => {
    tell(`${practised()}Now choosing which words go into their review cards.`);
    body.innerHTML = `${answers() ? `<p class="muted small pg-wp-note">${learnt() === list.length ? `Every word typed right ${WORD_RIGHT} times.` : `${learnt()} of ${list.length} words typed right ${WORD_RIGHT} times.`} A cross: missed at least once.</p>` : ""}
      <div class="pg-words">${list.map((w, i) => row(w, `<input type="checkbox" data-i="${i}" checked>${of(i).tries(i) ? mark(!missed(i)) : ""}`)).join("")}</div><div class="pg-sub"></div>`;
    submitBar($(".pg-sub", body), {
      label: "Add to my review cards",
      extra: `<button type="button" class="btn ghost pg-skip">Skip</button>`,
      onClick: async () => {
        const pick = $$("input[data-i]", body).filter((x) => x.checked).map((x) => +x.dataset.i);
        const res = await de("cards/add", { cards: pick.map((i) => ({ kind: "word", de: list[i].de, en: list[i].en, ex: list[i].ex, ...(list[i].plural ? { plural: list[i].plural } : {}), level: spec.level })) });
        toast(addedText(res, "added to your cards"));
        const left = list.filter((_, i) => !pick.includes(i)).map((w) => w.de);
        await ctx.submit({ score: null, answers: { added: pick, practice: said() },
          summary: `${practised()}Added ${pick.length} of ${list.length} words to their review cards${pick.length ? `: ${pick.map((i) => list[i].de).join(", ")}` : ""}.${left.length ? ` Left out: ${left.join(", ")}.` : ""}` });
      },
    });
    $(".pg-skip", body).onclick = async () => {
      const btns = $$(".pg-sub button", body);
      btns.forEach((b) => (b.disabled = true));
      try { await ctx.submit({ score: null, summary: `${practised()}Skipped adding the words.`, answers: { added: [], practice: said() } }); }
      catch (err) { toast(err.message); btns.forEach((b) => (b.disabled = false)); }
    };
  };
  const start = (n) => {
    const was = keep?.get(); // (a practice under way when the card was last drawn: on from there, the words tried not met again)
    groups = evenGroups(all, n);
    rounds = groups.map((g) => wordRounds(g, WORD_RIGHT, was));
    if (!answers()) return meet(0);
    const g = groups.findIndex((grp, k) => rounds[k].open().length);
    return g < 0 ? choose() : groups[g].some((i) => rounds[g].tries(i)) ? practise(g) : meet(g);
  };
  body.innerHTML = `<div class="pg-wp" data-wait></div>`; // (their words at a time, then the first word)
  wordGroupSize().then((n) => { if ($("[data-wait]", body)) start(n); });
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
