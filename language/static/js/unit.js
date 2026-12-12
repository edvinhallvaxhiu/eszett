// Deutsch · a unit: its steps as tabs (Words, Grammar, Read & listen, Sounds, Speak, Write, Check).
import { $, $$, esc, ICONS, renderMarkdown, pageContext, toast, setupFade, refreshBadges, go, store, confirmDialog, mayFocus, inFront, apiHeaders } from "/js/core.js";
import { de, job, exercise, check, sayBtn, speak, prefetch, stopSpeaking, STEP, studyKind, pageSecs, diffWords, norm, wordLine, clickableWords, linesHtml, answersFor, deThread, bandName, foldText, levelBand, textSkill, castVoices, dialogueSpeakers, CORE_EXERCISES, fold, ownKey, exerciseContext, fmtDate, fmtDuration, podRow, podTick, podCatchUp, handInSpot, answerOf, pastResult, inTandem, wordRounds, evenGroups, wordGroupSize, WORD_RIGHT } from "./common.js";
import { exerciseRunner } from "./grammar-practice.js";
import { videoRow, wireVideo } from "./video.js";
import { Mic, hear } from "./mic.js";
import { writeTask, writingContext, writingReading } from "./write.js";
import { seeChips, wireSeeChips } from "./explainers.js";
import { mountSpeakDrills, drillsLine } from "./speak-drills.js";

// view -> its step's cleanup (a step drawn again in the same view cleans up the one before): per view, so a unit page asleep
// in another of Tandem's boxes keeps its own (two sections of a unit can sleep side by side, teacher-mode.js SEVERAL)
const cleanups = new WeakMap();

export async function render(view, id, step, g, tryAt, part, help) {
  cleanups.get(view)?.(); cleanups.delete(view);
  const d = await de("unit/" + id);
  const u = d.unit, st = d.status;
  const real = [...(u.real || []), ...(d.podcast?.lessons || [])]; // (the tab is there for either)
  const asked = step;
  if (!st.steps.includes(step) && !(step === "real" && real.length) && step !== "testout") step = st.steps.find((k) => !st.done.includes(k)) || "words";
  // Tandem: each section of a unit is a card of its own (teacher-mode.js pageKey): the unit's bare address goes on to the
  // step it shows, in its place in the history, so the card is that step's. (The manual course shows it where it is.)
  if (!asked && location.hash === `#/de/unit/${id}` && document.getElementById("app")?.classList.contains("teacher-mode")) {
    location.replace(`#/de/unit/${id}/${step}`);
    return null;
  }
  view.innerHTML = `<div class="week-page de-unit ${st.clear ? "mastered" : ""}">
    <div class="week-header"><div class="week-header-inner">
      <div class="week-bar">
        <a class="icon-btn" href="#/de/path" title="All units" aria-label="All units">${ICONS.arrowLeft}</a>
        <div class="unit-title"><span class="eyebrow">${u.level} · Unit ${d.meta.n}</span><h1 title="${esc(u.title_en)}">${esc(u.title)}</h1></div>
        <span class="unit-progress muted small" id="unit-pct">${progressText(st)}</span>
        <span class="week-steps">
          ${d.prev ? `<a class="icon-btn" href="#/de/unit/${d.prev}" title="Previous unit" aria-label="Previous unit">${ICONS.arrowLeft}</a>` : ""}
          ${d.next ? `<a class="icon-btn" href="#/de/unit/${d.next}" title="Next unit" aria-label="Next unit">${ICONS.arrowRight}</a>` : ""}
        </span>
      </div>
      <div class="clear-row" id="clear-row">${clearRow(id, st, step)}</div>
      <nav class="tabs">${st.steps.map((k) => `<a class="tab ${k === step ? "on" : ""}" href="#/de/unit/${id}/${k}">${STEP[k][0]}${k === "check" && store.get(CHECK_KEY(id)) ? `<span class="tab-dot" title="In progress"></span>` : st.done.includes(k) ? `<span class="tab-check">${ICONS.check}</span>` : ""}</a>`).join("")}
        ${real.length ? `<a class="tab tab-extra ${step === "real" ? "on" : ""}" href="#/de/unit/${id}/real" title="Real German for this unit: not part of the unit's progress">Real German</a>` : ""}</nav>
    </div></div>
    <div class="week-body ${step === "read" ? "fill" : "scroll fade-top"}"><div class="week-body-inner unit-body" id="step-body"></div></div>
  </div>`;
  setupFade(view);
  wireClear(view);
  const body = $("#step-body");
  // (part: the part of the step the address points at, ready to start: a step that has such parts opens it; help: the
  // guided dialogue's help that address picks)
  const ctx = { id, d, u, view, body, g, tryAt, part, help, markDone: (k, extra) => markDone(id, k, view, extra) };
  const steps = { words, grammar, read, sounds, speak: speakStep, write, check: checkStep, real: realStep, testout: testoutStep };
  studyKind(step === "write" ? "write" : step === "read" || step === "real" ? "input" : "study");
  body.classList.remove("wide");
  const done = (await steps[step](body, ctx)) || null;
  if (done) cleanups.set(view, done);
  // Teacher mode: the teacher marked a section of this unit done (assistant.js): its meters show it at once.
  const onTeacher = async (e) => {
    if (e.detail?.unit !== id) return; // (only mark_done changes a unit's teacher view, and it names the unit: the plan tools don't)
    try { const r = await de("unit/" + id); paintClear(view, id, r.status); const pct = $("#unit-pct", view); if (pct) pct.innerHTML = progressText(r.status); } catch {}
  };
  window.addEventListener("teacher-plan", onTeacher);
  return { unmount() { window.removeEventListener("teacher-plan", onTeacher); stopSpeaking(); cleanups.get(view)?.(); cleanups.delete(view); },
    // Tandem: behind another card, or with the panel closed, a step sleeps as it is (a batch of words under way, the
    // answers given, a text's questions answered, the sounds tried, a check under way); what it runs stops first (the
    // voice reading the text, the microphone: ctx.onPark). The Speak step's drills hold the microphone mid-drill, and
    // are drawn again.
    park: () => { if (step === "speak") return false; stopSpeaking(); ctx.onPark?.(); return true; },
    unpark: () => onTeacher({ detail: { unit: id } }), // (its meters, which a mark_done meanwhile may have changed)
    // (Tandem: the result of the Check just finished, or the feedback on the writing task, is being read: what the
    // teacher opens meanwhile waits, offered, teacher-mode.js openInPanel)
    reading: () => !!ctx.result || (step === "write" && writingReading()) };
}

/** Where the unit stands, in a few quiet words. */
// (every step done: the clear row says what's left, so no "7 of 7 steps" beside "Words still to do")
// (Teacher mode: a unit whose every section the teacher confirmed says so; only once Teacher mode was used)
// (and, before that, how many of its sections the teacher marked done, in words: the meters' mark is small, R29)
const progressText = (st) => (st.teacher?.done_at ? `<span title="${esc(`On ${shortDate(st.teacher.done_at)}`)}">Completed with your teacher</span>`
  : [st.clear || st.done.length >= st.steps.length ? "" : st.done.length ? `${st.done.length} of ${st.steps.length} steps` : "",
    teacherDone(st) ? `${teacherDone(st)} done with your teacher` : ""].filter(Boolean).join(" · "));
/** How many of the unit's sections the teacher marked done (Tandem, once used), while not all of them are. */
const teacherDone = (st) => { const ks = Object.keys(st.skills || {}), n = ks.filter((k) => st.teacher?.skills?.[k]?.state === "done").length; return n < ks.length ? n : 0; };
/** A server time as "5 Dec" (this year) or "5 Dec 2025". */
const shortDate = (ts) => { const d = new Date(ts * 1000); return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", ...(d.getFullYear() === new Date().getFullYear() ? {} : { year: "numeric" }) }); };

// Unit clear (deutsch.py unit_skills): each skill's meter against its bar, linking to its step.
const SKILL_NAME = { words: ["Words", "Words"], grammar: ["Grammar", "Grammar"], read: ["Read", "Reading"], speak: ["Speak", "Speaking"],
  write: ["Write", "Writing"], check: ["Check", "The Check"] };
/** What's still to do for the unit to be clear, in words: "Speaking still to do", "Words and Writing still to do". */
export function clearTodo(st) {
  const todo = Object.entries(st.skills || {}).filter(([, v]) => !v.ok).map(([k]) => SKILL_NAME[k][1]);
  if (!todo.length) return "";
  const list = todo.length > 2 ? `${todo.length} skills` : todo.map((x, i) => (i ? x.toLowerCase() : x)).join(" and ");
  return `${list} still to do`;
}
function clearRow(id, st, step) {
  const sk = Object.entries(st.skills || {});
  if (!sk.length) return "";
  const met = sk.filter(([, v]) => v.ok).length;
  const conf = teacherDone(st);
  const head = st.clear ? `<span class="clear-state ok" title="${st.clear_kept ? "Its Check was passed before units were measured as clear: it stays clear" : ""}">${ICONS.check}${st.tested_out ? "Tested out" : "Clear"}</span>`
    : `<span class="clear-state">${esc(clearTodo(st))}</span>`;
  // Each meter: met ones carry a check, the others a hollow track filling towards the bar (not only a colour), and
  // the state is in the link's name for a screen reader.
  // Teacher mode (only once used): a section the teacher confirmed carries a small mark, and its title says when.
  const taught = (k) => { const t = st.teacher?.skills?.[k]; return !t?.at ? "" : t.state === "done" ? `Confirmed by your teacher on ${shortDate(t.at)}.`
    : `Your teacher confirmed it on ${shortDate(t.at)}; it has slipped below its bar since.`; };
  const meters = sk.map(([k, v]) => `<a class="clear-m ${v.ok ? "ok" : ""} ${k === step ? "on" : ""}" href="#/de/unit/${id}/${v.step}" title="${esc(`${SKILL_NAME[k][0]}: ${v.hint}${taught(k) ? `. ${taught(k)}` : ""}`)}"
      aria-label="${esc(`${SKILL_NAME[k][0]}: ${v.ok ? "done" : "to do"}. ${v.hint}${taught(k) ? `. ${taught(k)}` : ""}`)}">
      <span>${SKILL_NAME[k][0]}</span>${st.teacher?.skills?.[k]?.state === "done" ? `<span class="clear-t" aria-hidden="true"></span>` : ""}${v.ok && !v.kept ? `<em class="clear-ok" aria-hidden="true">${ICONS.check}</em>` : `<i aria-hidden="true"><b style="width:${v.ok ? 100 : Math.round(Math.min(1, v.score / (v.bar || 1)) * 100)}%"></b></i>`}</a>`).join("");
  const test = st.clear ? "" : `<a class="clear-test ${step === "testout" ? "on" : ""}" href="#/de/unit/${id}/testout" title="Know this already? Pass the Check, a short talk and a short text">Test out</a>`;
  // (narrow screens: one short line, the meters open on tap)
  const todoN = sk.length - met;
  const sum = `<button class="clear-sum" type="button" aria-expanded="false">${esc(st.clear ? "Skills"
    : todoN > 2 ? `${met} of ${sk.length} skills at their bar` : `${met} of ${sk.length} · ${clearTodo(st).replace(" still to do", " to do")}`)}${conf ? ` · ${conf} with your teacher` : ""}${ICONS.chevron}</button>`;
  return `${head}${sum}${test}<span class="clear-meters">${meters}</span>`;
}
function wireClear(view) {
  $("#clear-row", view)?.addEventListener("click", (e) => {
    const b = e.target.closest(".clear-sum");
    if (!b) return;
    const row = b.closest(".clear-row");
    row.classList.toggle("open");
    b.setAttribute("aria-expanded", String(row.classList.contains("open")));
  });
}
function paintClear(view, id, st) {
  const row = $("#clear-row", view);
  if (row && st?.skills) row.innerHTML = clearRow(id, st, $(".clear-m.on, .clear-test.on", row)?.getAttribute("href")?.split("/").pop());
  row?.classList.remove("open");
  $(".de-unit", view)?.classList.toggle("mastered", !!st?.clear);
}

async function markDone(id, step, view, extra = {}) {
  const r = await de(`unit/${id}/step`, { step, ...extra });
  const tab = $(`.tab[href$="/${step}"]`, view);
  if (tab && !tab.querySelector(".tab-check")) tab.insertAdjacentHTML("beforeend", `<span class="tab-check">${ICONS.check}</span>`);
  if (r.status.done.includes(step)) $$(`.next-step[data-step="${step}"]`, view).forEach((b) => b.classList.add("primary")); // (the step is done: going on is now the main thing)
  const pct = $("#unit-pct", view);
  if (pct) pct.innerHTML = progressText(r.status);
  paintClear(view, id, r.status);
  return r.status;
}

function nextStepBtn(ctx, step) {
  const steps = ctx.d.status.steps, i = steps.indexOf(step);
  const nxt = steps[i + 1];
  // (secondary until this step is done, so it doesn't compete with the step's own main button)
  return nxt ? `<a class="btn next-step${ctx.d.status.done.includes(step) ? " primary" : ""}" data-step="${step}" href="#/de/unit/${ctx.id}/${nxt}">Next: ${STEP[nxt][0]}${ICONS.arrowRight}</a>` : "";
}

/* ======================= Words ======================= */
function words(body, ctx) {
  const { u, d } = ctx;
  const known = new Set(d.known);
  const unseen = u.words.filter((w) => !known.has(w.de));
  const today = newBatch(unseen, d.new_words);
  const paintList = () => `<div class="word-table">${u.words.map((w) => `<div class="word-row ${known.has(w.de) ? "known" : ""}" data-q="${esc(foldText([w.de, w.plural, w.en, w.ex, w.ex_en].join(" ")))}">
      ${sayBtn(w.de)}<span class="w-de">${wordLine(w)}</span><span class="w-en muted">${esc(w.en)}</span>
      <span class="w-ex small"><span class="de-text">${esc(w.ex)}</span> ${sayBtn(w.ex, "Listen to the example")}</span>
      <span class="w-ok">${known.has(w.de) ? ICONS.check : ""}</span></div>`).join("")}</div>`;
  body.innerHTML = `<section class="card words-intro">
      <div class="card-head"><h3>The words of this unit</h3><span class="muted small">${known.size}/${u.words.length} learned${d.status.skills?.words ? ` · ${d.status.skills.words.held} held` : ""}</span></div>
      <p class="muted small">Meet a few words, then type each until you get it right ${WORD_RIGHT} times. Saved as you go; then it comes back in <a href="#/de/review">Review</a>, and counts as held once you get it right there on a later day.</p>
      <div class="row-gap">${unseen.length ? learnBtns(today, today.batch.length === u.words.length) : `<span class="chip ok">${ICONS.check}All learned</span><span class="spacer"></span>${nextStepBtn(ctx, "words")}`}</div>${afterBatch(`unit:${ctx.id}`) ? handInSpot({ below: true }) : ""}
      ${today.note ? `<p class="muted small">${today.note}</p>` : ""}
    </section>
    <div id="learn-host"></div>
    ${fold(`All ${u.words.length} words`, `<div class="card-head"><div class="search">${ICONS.search}
        <input id="word-q" type="search" placeholder="Search the words (German or English)…" autocomplete="off" spellcheck="false"></div>
        <span class="muted small" id="word-n"></span></div>
      ${paintList()}<p class="muted small" id="word-none" hidden>No word matches.</p>`, { open: !unseen.length, cls: "word-list-card" })}`;
  let off = null, learning = ""; // (learning: where a batch under way stands, for the teacher and the tutor)
  $("#learn")?.addEventListener("click", (e) => { off = learnSession($("#learn-host"), {
    intro: $(".words-intro", body), key: `unit:${ctx.id}`, path: `unit/${ctx.id}/words`,
    onState: (line) => { learning = line; pageContext.changed(); },
    done: async (r) => {
      if (r.status?.done.includes("words")) await ctx.markDone("words", { end: true });
      batchEnded(`unit:${ctx.id}`);
      go(`#/de/unit/${ctx.id}/words`);
    } }, batchFor(e.currentTarget, today, unseen)); });
  $("#word-q").addEventListener("input", (e) => {
    const q = foldText(e.target.value.trim());
    let n = 0;
    $$(".word-row", body).forEach((r) => { const hit = !q || r.dataset.q.includes(q); r.hidden = !hit; n += hit; });
    $("#word-n").textContent = q ? `${n} of ${u.words.length}` : "";
    $("#word-none").hidden = n > 0;
  });
  setContext(ctx, "words", () => ({ words: u.words.map((w) => `${w.de} = ${w.en}`).join("; "),
    learned: `${known.size} of ${u.words.length} met${d.status.skills?.words ? `, ${d.status.skills.words.held} held` : ""}; ${unseen.length ? `the Learn button offers ${today.batch.length || `${ANYWAY} (past today's new words, their choice)`}` : "all met"}`,
    ...(today.note ? { new_words_today: today.note } : {}), ...(learning ? { learning } : {}) }));
  return () => off?.();
}

/** Today's share of the words still to learn: at most what's left of the day's new-word budget (deutsch.py new_budget,
    the GET's new_words), and what to say about the rest. The others wait, in order, for the next days. */
const ANYWAY = 5; // "Learn 5 anyway": the learner's own call past the budget, a few at a time
export function newBatch(unseen, nw) {
  if (!nw) return { batch: unseen, note: "" };
  const batch = unseen.slice(0, nw.left), later = unseen.length - batch.length;
  const fewer = nw.budget < nw.want;
  const note = !later ? "" : batch.length ? `${later} more on the next days: ${nw.budget} new words today${fewer ? `, fewer than usual as the next days are full of reviews${nw.earned ? " (these are for getting through today's)" : ""}` : ""}.`
    : !nw.want ? "New words are off: you've set 0 a day in Settings. These wait until you raise it."
    : nw.words && !nw.full ? `Today's ${nw.words} new word${nw.words === 1 ? " has" : "s have"} started: these go on tomorrow, so your reviews stay manageable.`
    : `${nw.words ? `Today's ${nw.words} new word${nw.words === 1 ? " has" : "s have"} started, and the` : "No new words today: the"} next days are already full of reviews (${nw.tomorrow} due by tomorrow, against ${nw.cap} a day). These wait until there's room${nw.after_reviews ? `, but finish today's reviews and ${nw.after_reviews} open up anyway` : ""}.`;
  return { batch, note };
}
/** The Learn button for today's batch, or, with none left today, a quieter one past the budget. */
export function learnBtns(today, all) {
  const n = today.batch.length;
  return n ? `<button class="btn primary" id="learn" data-learn="today">${ICONS.play}Learn ${all ? "all " : ""}${n} new word${n > 1 ? "s" : ""}</button>`
    : `<button class="btn ghost" id="learn" data-learn="more">${ICONS.play}Learn ${ANYWAY} anyway</button>`;
}
export const batchFor = (btn, today, unseen) => (btn.dataset.learn === "more" ? unseen.slice(0, ANYWAY) : today.batch);
// A batch of words that just ended (its page's key: unit:<id>, pack:<id>), so the page the router draws again after it
// offers Tandem's Submit under its buttons: there only, the batch's natural end, not on every visit to the page.
let justEnded = "";
export const batchEnded = (key) => { justEnded = key; };
export const afterBatch = (key) => { const was = justEnded === key; justEnded = ""; return was; };

/** Learn a batch of words. A group of them (their setting at most, wordGroupSize; a longer batch goes group by group) is met one word at a
    time (hear it, see it in use); then each is produced from its English, in rounds, until it has been right WORD_RIGHT
    times (common.js wordRounds: a miss takes one back, and is typed once correctly before going on). A word is learned,
    and saved, when it gets there; its first answer sets its first review: missed, Again; right, Good (never Easy: a
    word typed minutes after it was shown isn't yet a sign it will last, and Easy would put its first review 16 days out).
    how: {intro (hidden meanwhile), key (the page's: unit:<id>, pack:<id>), path (its save: unit/<id>/words,
    wordbank/<id>/words), done(the last answer)}. The last save says the batch ended (end, the batch's count, its active
    seconds), so Tandem's Submit can say the batch finished and how long it took (agentic.py ACTIVITY "words"); the
    teacher hears of it when the learner hands the page's work in. Its count is every word the batch learnt that day,
    those saved before a reload too (the page then leaves them out of the batch it gives, as the server knows them).
    Nothing learnt is lost on a reload or a closed tab: the batch's progress is kept in the browser under the page's key
    for this learner (keptRounds), and the words not saved yet go as the page closes. Started again the same day, the
    batch goes on: words tried, or whose group's practice had begun, are not met again (a word only shown before the
    reload is shown again), each word's counts and first answer stand, and so does its time. Its end drops it. */
export function learnSession(host, how, batch) {
  if (how.intro) how.intro.hidden = true;
  const key = ownKey(`learn.${how.key}`), today = new Date().toDateString();
  const kept = keptRounds(store.get(key, null), today);
  // (each by a word's German: counts, wordRounds' {right, missed, tries}; first, its first answer's grade; met, the
  // words whose group's practice began; saved, the words the server has taken)
  const counts = { right: kept.right, missed: kept.missed, tries: kept.tries };
  const first = new Map(Object.entries(kept.first)), met = new Set(kept.met), saved = new Set(kept.saved), flying = new Set();
  let ended = false; // (the batch's end saved: nothing kept after it)
  const keep = () => ended || store.set(key, { day: today, ...counts, first: Object.fromEntries(first), met: [...met], saved: [...saved], secs: secs() });
  const byDe = new Map(batch.map((w) => [w.de, w]));
  const learnt = (d) => (counts.right[d] || 0) >= WORD_RIGHT;
  // (missed: how often it was missed in its rounds, so a word right the first time that took long is told apart)
  const result = (d) => ({ de: d, grade: first.get(d) === 1 ? 1 : 3, ...(counts.missed[d] ? { missed: counts.missed[d] } : {}) });
  // (results: the batch's words learnt, those from before a reload first; outside: words learnt on this page before a
  // reload that are no longer in the batch and weren't saved, sent with the next save)
  const results = batch.filter((w) => learnt(w.de)).map((w) => result(w.de));
  const outside = Object.keys(counts.right).filter((d) => !byDe.has(d) && learnt(d) && !saved.has(d)).map(result);
  let groups = [batch], gone = false; // (groups: cut once their setting is read, below)
  let g = 0, meeting = [], rounds = null, phase = "meet";
  // (how.onState: the line the page's context carries while the batch runs, never the answer before it's typed)
  const state = (now) => { const miss = [...first].filter(([d, gr]) => gr === 1 && byDe.has(d)).map(([d]) => d);
    how.onState?.(now && `${now}. So far ${results.length} of ${batch.length} learned (each typed right ${WORD_RIGHT} times)` + (miss.length ? `, ${miss.length} missed the first time (${miss.join(", ")})` : "")); };
  const from = pageSecs(host); // (the batch's active time: from its start, as the study clock counts it, not in another of Tandem's cards)
  const secs = () => kept.secs + Math.round(pageSecs(host) - from); // (and what it had before a reload)
  // Saved every few words, so stopping halfway keeps what was learnt. A word whose save failed (the server restarting,
  // say) goes again with the next one, so no word is lost on the way. extra: the batch's end, which goes even with no
  // word left to save, and takes every word not heard back about (the server takes a word once: deutsch.py _words_met).
  const unsaved = (all) => [...outside, ...results].filter((r) => !saved.has(r.de) && (all || !flying.has(r.de)));
  const save = (extra) => {
    const part = unsaved(!!extra);
    if (!part.length && !extra) return null;
    part.forEach((r) => flying.add(r.de));
    return de(how.path, { results: part, ...extra }).then((r) => { part.forEach((x) => saved.add(x.de)); keep(); return r; })
      .finally(() => part.forEach((x) => flying.delete(x.de)));
  };
  // Closing the tab or reloading: a request that outlives the page carries the words not saved yet (kept here too,
  // so the batch started again sends them once more if this one didn't arrive).
  const onHide = () => {
    const part = unsaved(true);
    if (part.length) fetch(`/api/de/${how.path}`, { method: "POST", keepalive: true, headers: { ...apiHeaders, "Content-Type": "application/json" }, body: JSON.stringify({ results: part }) }).catch(() => {});
  };
  const total = batch.length * WORD_RIGHT;
  const got = () => batch.reduce((n, w) => n + Math.min(counts.right[w.de] || 0, WORD_RIGHT), 0); // (right answers so far)
  const dots = (w) => Array.from({ length: WORD_RIGHT }, (_, n) => `<i class="${n < (counts.right[w.de] || 0) ? "on" : ""}"></i>`).join("");

  /* --- the next group with a word to learn: its words not met yet, one at a time, then its rounds --- */
  const group = () => {
    while (g < groups.length && groups[g].every((w) => learnt(w.de))) g++;
    if (g >= groups.length) return finish();
    meeting = groups[g].filter((w) => !met.has(w.de) && !counts.tries[w.de]);
    return meeting.length ? meet(0) : practise();
  };
  // (met once the group's practice begins, not as a word is shown: a word on screen for a moment before a reload, or
  // hours before the batch goes on, would otherwise be asked from its English without being met again)
  const practise = () => { meeting.forEach((w) => met.add(w.de)); keep(); rounds = wordRounds(groups[g].map((w) => w.de), WORD_RIGHT, counts); recall(); };
  const meet = (k) => {
    phase = "meet";
    const w = meeting[k], n = batch.indexOf(w) + 1, lastOne = k === meeting.length - 1;
    keep(); // (its time so far)
    host.innerHTML = `<section class="card learn-card">
      <div class="learn-top"><span class="eyebrow">New word ${n} of ${batch.length}</span><span class="muted small">${esc(w.pos)}</span></div>
      <div class="learn-de">${sayBtn(w.de)}<span class="de-text">${esc(w.de)}</span></div>
      ${w.plural && w.plural !== "–" ? `<div class="muted">Plural: <span class="de-text">${esc(w.plural)}</span></div>` : ""}
      ${w.forms ? `<div class="muted small">${esc(w.forms)}</div>` : ""}
      <div class="learn-en">${esc(w.en)}</div>
      <div class="learn-ex">${sayBtn(w.ex)}<span><span class="de-text">${esc(w.ex)}</span><br><span class="muted small">${esc(w.ex_en)}</span></span></div>
      <div class="row-gap">${k ? `<button class="btn ghost" id="back" type="button">Back</button>` : ""}<button class="btn primary" id="go" title="Enter">${
        lastOne ? `Practise ${groups[g].length === 1 ? "it" : `these ${groups[g].length}`}` : "Got it"} ${ICONS.arrowRight}</button></div></section>`;
    speak(w.de);
    state(`word ${n} of ${batch.length}: meeting "${w.de} = ${w.en}"`);
    $("#go", host).onclick = () => (lastOne ? practise() : meet(k + 1));
    if (k) $("#back", host).onclick = () => meet(k - 1);
  };

  /* --- the group produced from the English, round after round --- */
  const recall = () => {
    phase = "recall";
    const ask = rounds.next();
    if (!ask) { g++; rounds = null; return group(); }
    const w = byDe.get(ask.id);
    let counted = false;
    host.innerHTML = `<section class="card learn-card">
      <div class="learn-top"><span class="eyebrow">Say it in German · ${got()} of ${total} right</span><span class="wr-dots" title="Right ${rounds.right(w.de)} of ${WORD_RIGHT} times">${dots(w)}</span></div>
      <div class="wr-bar"><i style="width:${Math.round((got() / total) * 100)}%"></i></div>
      <div class="learn-en big">${esc(w.en)}</div>
      ${w.pos === "noun" ? `<div class="muted small">with the article: der, die or das</div>` : ""}
      <div class="recall-row"><input class="free-in" id="ans" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="Auf Deutsch…"></div>
      <div id="fb"></div></section>`;
    const inp = $("#ans", host); inp.focus();
    state(`typing the German for "${w.en}" (the answer isn't yours to give)`);
    inp.onkeydown = (e) => {
      if (e.key !== "Enter") return;
      e.preventDefault();
      if (host.querySelector("#next")) return host.querySelector("#next").click();
      const r = check(inp.value, answersFor(w.de));
      const fb = $("#fb", host);
      if (!counted) { // (the first answer to this asking counts; after a miss, typing it correctly only moves on)
        counted = true;
        if (ask.counts && !first.has(w.de)) first.set(w.de, r.ok ? 3 : 1);
        const done = rounds.answer(w.de, r.ok, ask.counts);
        for (const k of ["right", "missed", "tries"]) counts[k][w.de] = rounds[k](w.de);
        if (done) { // right WORD_RIGHT times: learned
          results.push(result(w.de));
          if (unsaved().length >= 5) save()?.catch((err) => toast(err.message));
        }
        keep();
        $(".wr-dots", host).innerHTML = dots(w);
        $(".learn-top .eyebrow", host).textContent = `Say it in German · ${got()} of ${total} right`;
        $(".wr-bar i", host).style.width = `${Math.round((got() / total) * 100)}%`;
      }
      if (r.ok) {
        fb.innerHTML = `<div class="recall-fb"><span class="verdict ok-text">${ICONS.check}Richtig!</span>${r.note ? `<span class="muted small">${r.note}</span>` : ""}
          <span class="spacer"></span><button class="btn small primary" id="next">Next ${ICONS.arrowRight}</button></div>`;
        inp.disabled = true;
        speak(w.de);
        $("#next", host).onclick = recall;
        $("#next", host).focus();
      } else {
        state(`typing the German for "${w.en}": missed, they wrote "${inp.value.trim().slice(0, 60) || "nothing"}" and now type it once correctly`);
        fb.innerHTML = `<div class="recall-fb"><span class="verdict bad-text">Not quite:</span><b class="de-text">${esc(w.de)}</b>${sayBtn(w.de)}
          <span class="small">${diffWords(inp.value || "—", w.de)}</span></div>
          <p class="muted small">${r.note ? r.note + " " : ""}Type it once correctly to move on. It comes back in a later round.</p>`;
        inp.value = ""; inp.focus();
      }
    };
  };
  const finish = async () => {
    host.innerHTML = `<section class="card"><p>Saving…</p></section>`;
    state("");
    let r;
    // (the batch's words learnt that day, from the kept record: after a reload, a word saved before it is no longer in
    // the batch the page gives, though its time is in secs)
    const all = Object.keys(counts.right).filter(learnt).map(result);
    try { r = await save({ end: true, batch: all.length, secs: secs() }); }
    catch (e) { // nothing is lost: what wasn't saved goes again with the retry
      host.innerHTML = `<section class="card"><p>Couldn't save your words: ${esc(e.message)}</p><div class="row-gap"><button class="btn primary" id="save-again">Try again</button></div></section>`;
      $("#save-again", host).onclick = finish;
      return;
    }
    ended = true;
    try { localStorage.removeItem(key); } catch {} // (the batch ended: nothing to go on from)
    const right = all.filter((x) => x.grade > 1).length;
    toast(`${all.length} words learned · ${right} right first time`);
    refreshBadges();
    await how.done(r);
  };
  // (not Enter meant for something else: the assistant's message box, any field, or a key another handler took; a
  // focused link or button takes its own Enter, so Enter on Back goes back, as speak-drills.js does)
  // (nor while the page sleeps behind another of Tandem's cards: inert, its Enter is the card on stage's)
  const onKey = (e) => { if (e.key === "Enter" && phase === "meet" && $("#go", host) && !host.closest("[inert]") && !e.defaultPrevented && !e.target.closest?.("input, textarea, select, [contenteditable], a, button, summary")) { e.preventDefault(); $("#go", host).click(); } };
  document.addEventListener("keydown", onKey);
  window.addEventListener("pagehide", onHide);
  if (unsaved().length) save()?.catch(() => {}); // (learnt before a reload and not saved: sent now)
  wordGroupSize().then((n) => { if (gone) return; groups = evenGroups(batch, n); group(); });
  return () => { gone = true; document.removeEventListener("keydown", onKey); window.removeEventListener("pagehide", onHide); save()?.catch(() => {}); };
}
/** A batch under way as the browser kept it (learnSession; null when there is none): {day, right, missed, tries, first,
    met, saved}, each by a word's German, and secs, its active time so far. Kept on another day, only the words learnt
    and not saved yet count (they are sent): the rest is met and practised again. -> the record to go on from, for `today`. */
export function keptRounds(was, today) {
  const w = was && typeof was === "object" ? was : {}, obj = (o) => (o && typeof o === "object" && !Array.isArray(o) ? o : {});
  const right = obj(w.right), saved = Array.isArray(w.saved) ? w.saved : [], fresh = w.day === today;
  const owed = new Set(Object.keys(right).filter((d) => right[d] >= WORD_RIGHT && !saved.includes(d)));
  const pick = (o) => Object.fromEntries(Object.entries(obj(o)).filter(([d]) => fresh || owed.has(d)));
  return { right: pick(w.right), missed: pick(w.missed), tries: pick(w.tries), first: pick(w.first),
    met: (Array.isArray(w.met) ? w.met : []).filter((d) => fresh || owed.has(d)), saved: fresh ? saved : [],
    secs: fresh && w.secs > 0 && w.secs < 6 * 3600 ? Math.round(w.secs) : 0 };
}

/* ======================= Grammar ======================= */
function grammar(body, ctx) {
  const { u, d, id } = ctx;
  const answered = d.progress.ex || {};
  // The step is each point's first exercises and its production tasks; the rest wait under "More practice". Keys stay
  // by position (g:0…, g:p0…, g:x0… for the extra ones Claude writes), so what's been answered keeps its place.
  const items = (g) => [
    ...g.exercises.slice(0, CORE_EXERCISES).map((ex, i) => ({ ex, key: `${g.id}:${i}` })),
    ...(g.produce || []).map((ex, i) => ({ ex, key: `${g.id}:p${i}`, tag: "Use it" })),
  ];
  const stepKeys = new Set(u.grammar.flatMap((g) => items(g).map((x) => x.key)));
  const total = stepKeys.size;
  let count = Object.keys(answered).filter((k) => stepKeys.has(k)).length;
  const saved = u.grammar.find((g) => g.id === ctx.g)?.id || store.get(ownKey(`unit.point.${id}`), null);
  let point = u.grammar.find((g) => g.id === saved) || u.grammar[0];
  // (an address at a rule's Exercises or its More practice, ?g=<rule>&part=exercises|more: Tandem's teacher, tandem_know.py
  // GRAMMAR_PARTS; the page opens there, its fold open, ready to start)
  let tab = ctx.part === "exercises" || ctx.part === "more" ? "exercises" : "explain";
  let openMore = ctx.part === "more";
  body.innerHTML = `<section class="card gram-card">
      ${u.grammar.length > 1 ? `<div class="seg gram-points" role="tablist">${u.grammar.map((g) => `<button type="button" class="gram-point" data-g="${esc(g.id)}">${esc(g.title.split(":")[0])}</button>`).join("")}</div>` : ""}
      <div class="gram-top"><h3><span id="gram-title"></span></h3>
        <span class="seg small-seg" id="gram-tabs"><button type="button" data-t="explain">Explanation</button><button type="button" data-t="exercises">Exercises</button></span></div>
      <div id="gram-see"></div>
      <div id="gram-video"></div>
      <div class="md-render gram-explain" id="gram-explain"></div>
      <div id="gram-ex" hidden><div class="gp-top"><span class="muted small" id="gram-point-count"></span></div><div id="gram-run"></div><div id="gram-more"></div></div>
    </section>
    <div class="row-gap step-end"><span class="muted small" id="gram-count"></span><span class="spacer"></span>${nextStepBtn(ctx, "grammar")}</div>`;
  // (the elements a later answer paints, taken now: an answer judged after the page went to sleep behind another card
  // finds its ids put aside, core.js sleepPage)
  const countEl = $("#gram-count", body);
  const paintCount = () => { countEl.textContent = `${Math.min(count, total)} of ${total} exercises done`; };
  paintCount();
  // (Answered before the step shrank to its core exercises: already enough, with nothing left to trigger it.)
  if (count >= Math.ceil(total * 0.8) && !ctx.d.status.done.includes("grammar")) { ctx.d.status.done.push("grammar"); ctx.markDone("grammar"); }
  // (the 80% mark is a milestone, not the end: the learner usually goes on; Tandem's teacher hears of it with the
  // page's work when the learner submits it, or in passing with their next message)
  const answer = async (key, r, topic) => {
    const first = answered[key] === undefined;
    answered[key] = r.ok;
    await de(`unit/${id}/answer`, { ...answerOf(r), key, ok: r.ok, topic: r.topic || topic }); // (judged: Claude's word on it, one exercise still)
    if (first && stepKeys.has(key)) {
      count++; paintCount();
      if (count >= Math.ceil(total * 0.8) && !ctx.d.status.done.includes("grammar")) { ctx.d.status.done.push("grammar"); ctx.markDone("grammar"); toast("Grammar step done"); }
    }
  };
  const moreList = (g) => [
    ...g.exercises.slice(CORE_EXERCISES).map((ex, i) => ({ ex, key: `${g.id}:${CORE_EXERCISES + i}` })),
    ...(d.extra?.[g.id] || []).map((ex, i) => ({ ex, key: `${g.id}:x${i}` })),
  ];
  const paintMore = (g) => {
    const more = moreList(g), host = $("#gram-more", body);
    host.innerHTML = fold("More practice", `<div id="gram-more-run"></div><div class="row-gap"><button class="btn ghost" id="more-btn" type="button">${ICONS.spark}Write 10 more</button></div>`, { meta: more.length ? `${more.length} exercises` : "", cls: "gram-more", open: openMore });
    $(".gram-more", host).addEventListener("toggle", () => pageContext.changed()); // (the teacher reads whether it is open)
    if (more.length) exerciseRunner($("#gram-more-run", host), more, { topic: g.title, quiet: true,
      sitting: { title: `${g.title.split(":")[0]} · more practice`, where: `unit:${id}`, href: `#/de/unit/${id}/grammar` },
      answered: Object.fromEntries(more.flatMap((x, k) => (answered[x.key] === undefined ? [] : [[k, answered[x.key]]]))),
      onAnswer: (i, r, item) => answer(item.key, r, g.title), end: (el) => { el.textContent = "That's all of them."; } });
    $("#more-btn", host).onclick = async (e) => {
      const b = e.currentTarget;
      b.disabled = true;
      b.innerHTML = `<span class="spark spin">${ICONS.spark}</span>Claude is writing 10 more…`;
      try {
        const r = await job("practice", { unit: id, grammar: g.id });
        (d.extra ||= {})[g.id] = r.exercises;
        paintMore(g);
        $(".gram-more", body).open = true;
      } catch (err) { toast(err.message); b.disabled = false; b.innerHTML = `${ICONS.spark}Try again`; }
    };
  };
  const paint = () => {
    $$(".gram-point", body).forEach((b) => b.classList.toggle("on", b.dataset.g === point.id));
    $$("#gram-tabs button", body).forEach((b) => b.classList.toggle("on", b.dataset.t === tab));
    $("#gram-title", body).textContent = point.title;
    $("#gram-see", body).innerHTML = seeChips(d.explainers?.[point.id]);
    $("#gram-video", body).innerHTML = tab === "explain" ? videoRow(d.videos?.[point.id]) : "";
    wireVideo($("#gram-video", body));
    $("#gram-explain", body).hidden = tab !== "explain";
    $("#gram-ex", body).hidden = tab !== "exercises";
    if (tab === "explain") {
      $("#gram-explain", body).innerHTML = renderMarkdown(point.explain, { inWordBold: true });
      $$("#gram-explain :is(th, td)", body).forEach((c) => c.classList.toggle("nw", c.textContent.trim().length <= 16)); // (a short cell keeps on one line, as on the rule's own page)
    } else {
      const list = items(point);
      exerciseRunner($("#gram-run", body), list, { topic: point.title,
        sitting: { title: point.title.split(":")[0], where: `unit:${id}`, href: `#/de/unit/${id}/grammar` },
        answered: Object.fromEntries(list.flatMap((x, k) => (answered[x.key] === undefined ? [] : [[k, answered[x.key]]]))),
        count: (t) => { $("#gram-point-count", body).textContent = t; },
        onAnswer: (i, r, item) => answer(item.key, r, point.title),
        end: (el) => {
          const nextPoint = u.grammar[u.grammar.indexOf(point) + 1];
          el.innerHTML = nextPoint ? `<button class="btn primary" id="gram-next" type="button">Next: ${esc(nextPoint.title.split(":")[0])}${ICONS.arrowRight}</button>` : nextStepBtn(ctx, "grammar");
          $("#gram-next", el)?.addEventListener("click", () => { point = nextPoint; tab = "explain"; paint(); });
        } });
      paintMore(point);
    }
    body.closest(".week-body").scrollTop = 0;
    if (openMore) { // (once, as the page opens at More practice: brought into view only when out of view)
      openMore = false;
      const more = $(".gram-more", body), box = more?.closest(".scroll")?.getBoundingClientRect(), r = more?.getBoundingClientRect();
      if (box && (r.top < box.top || r.top > box.bottom - 120)) more.scrollIntoView({ block: "start" });
    }
    ctx.gramTab = tab;
    pageContext.changed();
  };
  // (Tandem: the learner's own switch moves the card's address with it, so the card opened again from the rail opens there)
  const follow = () => { if (inTandem() && inFront(body)) history.replaceState(null, "", `#/de/unit/${id}/grammar?g=${point.id}${tab === "exercises" ? "&part=exercises" : ""}`); };
  $$(".gram-point", body).forEach((b) => (b.onclick = () => { point = u.grammar.find((g) => g.id === b.dataset.g); store.set(ownKey(`unit.point.${id}`), point.id); paint(); follow(); }));
  $$("#gram-tabs button", body).forEach((b) => (b.onclick = () => { tab = b.dataset.t; paint(); follow(); }));
  wireSeeChips($(".gram-card", body));
  paint();
  // (what the teacher reads: which rule and which half is on screen, how far they are on it and on the step, its explainers;
  // the exercise only while the Exercises half shows, setContext)
  setContext(ctx, "grammar", () => {
    const list = items(point), more = moreList(point), see = d.explainers?.[point.id] || [];
    const got = (xs) => xs.filter((x) => answered[x.key] !== undefined);
    // (the other rules by count: their ids and parts are get_unit's, R45)
    return { rules: inTandem() ? `${u.grammar.length} on this step, one tab each (ids and parts: get_unit ${id} grammar)` : u.grammar.map((g) => g.title).join("; "), rule_on_screen: `${point.title} [${point.id}]`,
      showing: tab === "explain" ? "its Explanation" : `its Exercises${$(".gram-more", body)?.open ? ", More practice open below them" : ""}`,
      this_rule: `${got(list).length} of its ${list.length} step exercises answered, ${got(list).filter((x) => answered[x.key]).length} right; More practice ${got(more).length} of ${more.length} answered`,
      step: `${Math.min(count, total)} of the step's ${total} exercises answered (80% marks the step done)`,
      ...(see.length ? { explainers: see.map((c) => `${c.title} [${c.id}]`).join("; ") } : {}) };
  });
}

/* ======================= Read & listen ======================= */
function read(body, ctx) {
  const { u, id } = ctx;
  const t = u.text;
  // (?part=listen, Tandem's teacher: the step opens with Listen only on, the text hidden to hear it first)
  let showEn = false, hideText = ctx.part === "listen", playing = false;
  // (shown: the text seen before the last answer, so the answers are reading's; heard: played. textSkill picks the evidence)
  let shown = !hideText, heard = false;
  const looked = []; // (words looked up in the text this visit, for the teacher's view of the page)
  body.classList.add("wide");
  body.innerHTML = `<div class="read-layout fixed">
    <section class="reader fade-top">
      <div class="reader-bar"><h3>${esc(t.title)}</h3>
        <button class="btn primary" type="button" id="play">${ICONS.play}Play all</button>
        <span class="seg"><button type="button" id="t-en" aria-pressed="false">English</button></span><span class="seg"><button type="button" id="t-hide" class="${hideText ? "on" : ""}" aria-pressed="${hideText}">Listen only</button></span></div>
      <p class="muted small">Listen first, then read along. Click any line to hear it; click a word to look it up or add it to your cards.</p>
      ${linesHtml(t.lines)}
    </section>
    <aside class="card read-side"><div class="card-head"><h3>Did you understand?</h3></div>
      <div class="side-pane fade-top"><div id="qs"></div></div>
      <div class="row-gap side-foot"><span class="spacer"></span>${nextStepBtn(ctx, "read")}</div></aside>
    </div>`;
  const lines = $$(".line", body);
  const reader = $(".reader", body), play = $("#play", body); // (the loop ends after an await: maybe while the page sleeps)
  // (a dialogue: a voice for each speaker, as on Listen & read, so it can be followed with Listen only on)
  const speakers = dialogueSpeakers(t.lines);
  let cast = castVoices(speakers);
  const voiceOf = (ln) => { const v = cast.get(ln?.who) || {}; return { voice: v.voice, pitch: v.pitch }; };
  const playFrom = async (k) => {
    playing = true; heard = true; cast = castVoices(speakers); play.innerHTML = `${ICONS.stop}Stop`;
    for (let i = k; i < t.lines.length && playing; i++) {
      lines.forEach((x) => x.classList.toggle("on", +x.dataset.i === i));
      followLine(reader, lines[i], !hideText);
      if (t.lines[i + 1]) prefetch(t.lines[i + 1].de, voiceOf(t.lines[i + 1])); // ready by the time it's its turn
      await speak(t.lines[i].de, voiceOf(t.lines[i]));
      if (playing) await new Promise((r) => setTimeout(r, 250));
    }
    playing = false; lines.forEach((x) => x.classList.remove("on")); play.innerHTML = `${ICONS.play}Play all`;
  };
  play.onclick = () => { if (playing) { playing = false; stopSpeaking(); } else { reader.removeAttribute("data-followed"); playFrom(0); } };
  if (hideText) $(".lines", body).classList.add("blurred");
  $("#t-en").onclick = (e) => { showEn = !showEn; e.target.classList.toggle("on", showEn); e.target.setAttribute("aria-pressed", String(showEn)); $$(".line-en", body).forEach((x) => (x.hidden = !showEn)); pageContext.changed(); };
  $("#t-hide").onclick = (e) => {
    hideText = !hideText; if (!hideText && !reported) shown = true; e.target.classList.toggle("on", hideText); e.target.setAttribute("aria-pressed", String(hideText)); $(".lines", body).classList.toggle("blurred", hideText); pageContext.changed();
    // (Tandem: the card's address follows Listen only, so a return to it draws the text as they left it)
    if (inTandem() && inFront(body)) history.replaceState(null, "", `#/de/unit/${id}/read${hideText ? "?part=listen" : ""}`);
  };
  body.querySelector(".lines").addEventListener("click", (e) => {
    const w = e.target.closest(".w");
    const line = e.target.closest(".line");
    // (Listen only: a word can't be looked up, which would show it; the click plays its line)
    if (w && !hideText) return wordPopup(w, t.lines[+line.dataset.i].de, id, `read:${id}`).then((x) => { if (x) { looked.push(x); pageContext.changed(); } });
    if (line) { heard = true; playing = false; stopSpeaking(); lines.forEach((x) => x.classList.remove("on")); line.classList.add("on"); speak(t.lines[+line.dataset.i].de, voiceOf(t.lines[+line.dataset.i])).then(() => line.classList.remove("on")); }
  });
  const qs = $("#qs", body);
  const results = new Array(t.questions.length).fill(null); // per question: a recheck replaces its first answer
  let reported = false;
  t.questions.forEach((q, i) => {
    const host = document.createElement("div"); qs.appendChild(host);
    exercise(host, q, { n: i + 1, onResult: (r) => {
      results[i] = r.ok;
      // (each question, for Tandem: the text can be submitted midway, and its teacher sees how far they are)
      de(`unit/${id}/read/answer`, { ...answerOf(r), i, ok: r.ok }).catch(() => {});
      const answered = results.filter((x) => x !== null).length, right = results.filter(Boolean).length;
      // (a re-check, "I think mine is right too", changed an answer after the end: the step's score follows, no second mark)
      if (reported && answered === t.questions.length) de(`unit/${id}/step`, { step: "read", right, n: answered, recount: true }).catch(() => {});
      if (answered === t.questions.length && !reported) {
        reported = true;
        ctx.markDone("read", { right, n: answered, end: true });
        $(".side-foot", body)?.insertAdjacentHTML("beforeend", handInSpot()); // (in Tandem: the text's end, offered here)
        const skill = textSkill({ shown, heard });
        if (skill) de("evidence", { skill, band: levelBand(u.level) * (right / answered >= 0.75 ? 1 : 0.85), src: `unit ${id} text` });
        toast(`${right} of ${answered} right`);
      }
    } });
  });
  // (the teacher reads whether the text is hidden, so it doesn't quote it, and the words looked up here)
  setContext(ctx, "read", () => ({ text: t.lines.map((l) => (l.who ? l.who + ": " : "") + l.de).join("\n"),
    ...(hideText ? { mode: "Listen only is on: the text is hidden from them; don't quote it" } : showEn ? { mode: "English is on: each line's translation shows" } : {}),
    ...(looked.length ? { looked_up: looked.map((x) => `${x.de}${x.added ? " (added to their cards)" : ""}`).join(", ") } : {}) }));
  ctx.onPark = () => { playing = false; stopSpeaking(); };
  return () => { playing = false; stopSpeaking(); };
}
/** The line being read aloud, kept in view within the text's own scroller, never by moving anything else: where the
    text and its questions share one scroller (a narrow page, Tandem's panel), the learner may be reading the
    questions, and the page doesn't move under them (R43). Not while the text is hidden (Listen only), nor once the
    learner has scrolled the text away from the line it last followed. */
export function followLine(scroller, line, visible = true) {
  if (!visible || !scroller || !line) return;
  const style = getComputedStyle(scroller);
  if (!/(auto|scroll)/.test(style.overflowY) || scroller.scrollHeight <= scroller.clientHeight + 1) return; // (the page's scroller, not the text's own)
  const was = +(scroller.dataset.followed ?? -1);
  if (was >= 0 && Math.abs(scroller.scrollTop - was) > 4) return; // (the learner scrolled it since: theirs)
  const r = line.getBoundingClientRect(), b = scroller.getBoundingClientRect();
  let to = scroller.scrollTop;
  if (r.top < b.top) to += r.top - b.top - 8;
  else if (r.bottom > b.bottom) to += r.bottom - b.bottom + 8;
  if (to !== scroller.scrollTop) scroller.scrollTo({ top: to, behavior: "smooth" });
  scroller.dataset.followed = String(Math.max(0, Math.min(to, scroller.scrollHeight - scroller.clientHeight)));
}
const wordsHtml = clickableWords;

/** A word clicked in a text: what it means here (Claude), with Add to cards. where (read:<unit>, input:<id>): the text it
    was looked up in, which the server keeps with the lookup and the card (Tandem's teacher hears it with that text). ->
    {de, added} once looked up (added turns true when they add it), or null. */
export async function wordPopup(el, sentence, unit, where = "") {
  document.querySelector(".word-pop")?.remove();
  const pop = document.createElement("div");
  pop.className = "word-pop";
  pop.innerHTML = `<div class="muted small"><span class="spark spin">${ICONS.spark}</span> Looking up <b>${esc(el.textContent)}</b>…</div>`;
  document.body.appendChild(pop);
  const r = el.getBoundingClientRect();
  pop.style.left = Math.min(window.innerWidth - 320, Math.max(8, r.left)) + "px";
  pop.style.top = r.bottom + 6 + "px";
  const close = (e) => { if (!pop.contains(e.target) && e.target !== el) { pop.remove(); document.removeEventListener("mousedown", close); } };
  setTimeout(() => document.addEventListener("mousedown", close));
  try {
    const w = await job("explain-word", { word: el.textContent, sentence, ...(where ? { where } : {}) });
    const got = { de: w.de || el.textContent, added: false };
    pop.innerHTML = `<div class="pop-de">${sayBtn(w.de)}<b class="de-text">${esc(w.de)}</b>${w.plural ? `<span class="muted small"> · ${esc(w.plural)}</span>` : ""}</div>
      <div>${esc(w.en)}</div>${w.forms ? `<div class="muted small">${esc(w.forms)}</div>` : ""}${w.note ? `<div class="muted small">${esc(w.note)}</div>` : ""}
      ${w.back ? `<div class="muted small">It had left Review as known for good; since you looked it up, it's back in your reviews.</div>` : ""}
      <div class="row-gap"><button class="btn small primary" id="add-card">${ICONS.plus}Add to my cards</button></div>`;
    pop.querySelector("#add-card").onclick = async () => {
      const res = await de("cards/add", { cards: [{ kind: "word", de: w.de, en: w.en, pos: w.pos, plural: w.plural, forms: w.forms, ex: sentence, ex_en: w.ex_en, unit }], ...(where ? { where } : {}) });
      toast(res.added ? (res.queued ? "Added to your cards: it starts on the next days (today's new cards are used up)" : "Added to your cards") : res.back ? "Back in your reviews" : "Already in your cards");
      pop.remove(); refreshBadges();
      if (res.added) { got.added = true; pageContext.changed(); }
    };
    return got;
  } catch (e) { pop.innerHTML = `<div class="bad-text small">${esc(e.message)}</div>`; return null; }
}

/* ======================= Sounds ======================= */
function sounds(body, ctx) {
  const { u } = ctx;
  const s = u.sounds;
  // (tried: the items said at least once; said: each item's last take, for the teacher's view of the page)
  let mic = null;
  const tried = new Set(), said = new Map();
  body.innerHTML = `<section class="card gram-card"><div class="gram-top"><h3>${esc(s.focus)}</h3></div>
      <div class="md-render gram-explain">${renderMarkdown(s.explain)}</div></section>
    <section class="card"><div class="card-head"><h3>Hear it, say it</h3></div>
      <p class="muted small">Listen, then press the mic and say it. Whisper writes down what it heard.</p>
      <div class="sound-list">${s.items.map((it, i) => `<div class="sound-row" data-i="${i}">${sayBtn(it.de)}<button class="say-btn slow" data-slow="${esc(it.de)}" title="Slowly (or Alt-click any speaker)">½</button>
        <span class="sound-text"><span class="de-text">${esc(it.de)}</span><span class="muted small">${esc(it.en)}</span></span>
        <span class="heard small"></span><button class="btn rec" type="button" data-i="${i}">${ICONS.mic}Say it</button></div>`).join("")}</div>
    </section>
    <div class="row-gap step-end"><span class="spacer"></span><button class="btn" id="sounds-done">Mark as done</button>${nextStepBtn(ctx, "sounds")}</div>`;
  $$(".say-btn.slow", body).forEach((b) => b.addEventListener("click", () => { stopSpeaking(); speak(b.dataset.slow, { rate: 0.65 }); }));
  $("#sounds-done").onclick = () => {
    ctx.markDone("sounds", { end: true }); // (the learner's own "done": half tried is only a mark)
    if (!$(".tm-handin-inline", body)) $(".step-end", body).insertAdjacentHTML("beforeend", handInSpot()); // (in Tandem: offered here)
  };
  let active = null; // the row recording now: {b, row}
  const idle = (btn, label) => { btn.classList.remove("live"); btn.disabled = false; btn.innerHTML = `${ICONS.mic}${label}`; };
  const letters = (t) => norm(t).toLowerCase().replace(/[–-]/g, " ").replace(/[^\p{L}\s]/gu, "").replace(/\s+/g, " ").trim();
  body.addEventListener("click", async (e) => {
    const b = e.target.closest(".rec");
    if (!b) return;
    if (active?.b === b) return mic.stopRecording(); // a second click: done talking
    if (active) { mic.cancelRecording(); idle(active.b, "Say it"); active = null; } // another row: drop that one
    const it = s.items[+b.dataset.i], row = b.closest(".sound-row"), heard = $(".heard", row);
    try {
      if (!mic) { mic = new Mic({ onLevel: (v) => active && active.b.style.setProperty("--lvl", v.toFixed(2)) }); await mic.open(); }
    } catch (err) { return toast("Microphone: " + err.message); }
    stopSpeaking();
    active = { b, row };
    b.classList.add("live"); b.innerHTML = `<span class="rec-dot"></span>Stop`;
    heard.innerHTML = `<span class="muted">Speak now…</span>`;
    const got = await mic.record({ silenceMs: it.de.length > 20 ? 1200 : 800, maxSecs: it.de.length > 20 ? 10 : 5 });
    if (active?.b !== b) return; // cancelled by another row
    active = null;
    if (!got) { idle(b, "Try again"); heard.innerHTML = `<span class="muted">Didn't hear you: speak a little louder or closer</span>`; return; }
    b.classList.remove("live"); b.disabled = true; b.innerHTML = "…";
    heard.innerHTML = `<span class="muted">Listening back…</span>`;
    try {
      const { text } = await hear(got.pcm, "de", { plain: true, context: s.items.map((x) => x.de).join(", ") });
      const ok = letters(text) === letters(it.de);
      heard.innerHTML = !text.trim() ? `<span class="muted">Didn't catch a word</span>`
        : ok ? `<span class="ok-text">${ICONS.check}${esc(text)}</span>` : `<span title="What Whisper heard, against the target">${diffWords(text, it.de)}</span>`;
      row.classList.toggle("ok", ok);
      const i = +b.dataset.i;
      tried.add(i); said.set(i, { ok, heard: text.trim() });
      // (each take, for Tandem: Submit sends what was said, and its teacher sees which sounds didn't come out)
      de(`unit/${ctx.id}/sounds/answer`, { i, ok, answer: text.trim() }).catch(() => {});
      pageContext.changed();
      if (tried.size >= Math.ceil(s.items.length / 2) && !ctx.d.status.done.includes("sounds")) { ctx.d.status.done.push("sounds"); ctx.markDone("sounds"); }
    } catch (err) { heard.innerHTML = `<span class="bad-text">${esc(err.message)}</span>`; if (/set up/.test(err.message)) heard.innerHTML += ` <a href="#/de/speak">Set up voice</a>`; }
    idle(b, "Again");
  });
  setContext(ctx, "sounds", () => ({ sounds: `${s.focus}. Items: ${s.items.map((x) => x.de).join(", ")}`,
    ...(said.size ? { said: `${said.size} of ${s.items.length} said, ${[...said.values()].filter((x) => x.ok).length} heard as written`
      + [...said].filter(([, x]) => !x.ok).slice(0, 6).map(([i, x]) => `; "${s.items[i].de}" heard as "${x.heard || "nothing"}"`).join("") } : {}) }));
  // (asleep: a take under way is dropped and the microphone let go; it opens again on the next "Say it")
  ctx.onPark = () => { if (active) { mic?.cancelRecording(); idle(active.b, "Say it"); active = null; } mic?.close(); mic = null; };
  return () => mic?.close();
}

/* ======================= Speak ======================= */
async function speakStep(body, ctx) {
  const { u, id } = ctx;
  const sp = u.speak;
  const all = (await de("sessions")).sessions.filter((x) => x.unit === id);
  const past = all.filter((x) => x.mode !== "guided"), tries = all.filter((x) => x.mode === "guided");
  // The guided dialogue (docs/DIALOGUES.md): the mission's scene with help, before it. The help level is the learner's
  // choice (kept per profile), and so is doing it again.
  const dl = ctx.d.dialogue, HELP = [["task", "Task only"], ["guide", "English guide"], ["model", "German shown"]];
  // (an address pointed at the guided dialogue may pick its help, Tandem's teacher: shown, not kept as their choice)
  let help = HELP.some(([k]) => k === ctx.help) ? ctx.help : HELP.some(([k]) => k === store.get(ownKey("guided.help"), "")) ? store.get(ownKey("guided.help"), "guide") : "guide";
  const goHref = () => `#/de/speak?mode=guided&unit=${id}&help=${help}`;
  const guided = !dl ? "" : `<section class="card guided-card">
      <div class="card-head"><h3>Guided dialogue</h3><span class="muted small">${dl.beats} turns</span></div>
      <p class="muted small">The same scene, with help. Claude plays the other person and, on each of your turns, shows what to do: as a task, in English to translate, or in German to say. Speak or type; at the end you get a review of every turn.</p>
      <div class="row-gap gd-go"><span class="seg small-seg" id="gd-help" role="group" aria-label="Help">${HELP.map(([k, label]) => `<button type="button" data-gd-help="${k}" class="${k === help ? "on" : ""}">${label}</button>`).join("")}</span>
        <a class="btn" id="gd-start" href="${goHref()}">${ICONS.mic}Start the dialogue</a></div>
      ${tries.length ? `<div class="gd-tries">${tries.map((x) => `<a class="hist-row" href="#/de/speak/${x.id}"><span class="hist-when">${new Date(x.ts * 1000).toLocaleString("en", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</span><span class="muted small">${[
        { task: "task only", guide: "English guide", model: "German shown" }[x.help] || "",
        x.errors != null ? `${x.errors} mistake${x.errors === 1 ? "" : "s"}` : "no review yet",
        x.minutes ? fmtDuration(Math.max(1, x.minutes)) : ""].filter(Boolean).join(" · ")}</span></a>`).join("")}</div>` : ""}
    </section>`;
  const mission = `<section class="card mission">
      <div class="card-head"><h3>${esc(sp.title)}</h3></div>
      <p>${esc(sp.setting_en)}</p>
      <div class="grid two">
        <div><div class="eyebrow">Your goals</div><ol class="goals">${sp.goals.map((g) => `<li>${esc(g)}</li>`).join("")}</ol></div>
        <div><div class="eyebrow">Useful phrases</div><ul class="useful">${sp.useful.map((p) => `<li>${sayBtn(p)}<span class="de-text">${esc(p)}</span></li>`).join("")}</ul></div>
      </div>
      <p class="muted small">Claude plays the other person and speaks first. Talk out loud; it hears you on this Mac (Whisper) and answers by voice. Reach the goals, then end the session for your feedback.</p>
      <div class="row-gap"><a class="btn primary" href="#/de/speak?mode=mission&unit=${id}">${ICONS.mic}Start speaking</a></div>
    </section>`;
  // #speak-top: the drills before the conversation, the mission, what comes after it; an open drill takes their place
  body.innerHTML = `<div class="sd-host" id="speak-top"></div>
    ${past.length ? `<section class="card"><div class="card-head"><h3>Your sessions</h3></div>${past.map((x) => `<a class="hist-row" href="#/de/speak/${x.id}"><span class="hist-when">${new Date(x.ts * 1000).toLocaleString("en", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}</span><span class="muted small">${[
        x.band ? bandName(x.band) : "no feedback yet",
        x.goals_met != null ? `${x.goals_met}/${x.goals_total ?? sp.goals.length} goals` : "", // (its own goals: the unit's may have changed since)
        x.errors != null ? `${x.errors} mistake${x.errors === 1 ? "" : "s"}` : "",
        x.minutes ? fmtDuration(Math.max(1, x.minutes)) : ""].filter(Boolean).join(" · ")}</span></a>`).join("")}</section>` : ""}
    <div class="row-gap step-end"><span class="spacer"></span>${nextStepBtn(ctx, "speak")}</div>`;
  // (the step's parts as they stand, in one line: what each is, how far they got and its address are get_unit's)
  const context = (drill) => setContext(ctx, "speak", { mission: `${sp.title}: ${sp.setting_en}\nGoals: ${sp.goals.join("; ")}`,
    step_parts: (({ before, after }) => `Before you talk: ${before || "none"} | ${dl ? `Guided dialogue (${dl.beats} turns, help chosen: ${HELP.find(([k]) => k === help)[1]}, ${tries.length} ${tries.length === 1 ? "try" : "tries"}) | ` : ""}`
      + `Mission (${past.filter((x) => x.mode === "mission").length} conversations) | After the conversation: ${after}`)(drillsLine(ctx, past)),
    ...(drill ? { drill: `open now: ${drill} (said aloud, checked by what Whisper heard)` } : {}) });
  // (the cards are painted again when a drill closes: so the help choice is read from a click on the body)
  // (Tandem: once the learner leaves the part an address pointed at, a drill closed or a help of their own picked, the card's
  // address is the step's again, as the grammar step's follows its switch: this step never sleeps, and a return to its card
  // draws it again at its address, which mustn't reopen that drill or put the teacher's help back)
  let mounted = false; // (the drills' list drawn as the step opens isn't the learner leaving a part)
  const settle = () => { if (mounted && ctx.part && inTandem() && inFront(body)) history.replaceState(null, "", `#/de/unit/${id}/speak`); };
  const onHelp = (e) => {
    const b = e.target.closest("[data-gd-help]");
    if (!b) return;
    help = b.dataset.gdHelp;
    settle();
    store.set(ownKey("guided.help"), help);
    $$("#gd-help [data-gd-help]", body).forEach((x) => x.classList.toggle("on", x === b));
    const go = $("#gd-start", body);
    if (go) go.href = goHref();
  };
  body.addEventListener("click", onHelp);
  // (the cards are painted again from the same HTML when a drill closes: the help chosen meanwhile is put back on them)
  const keepHelp = () => {
    $$("#gd-help [data-gd-help]", body).forEach((x) => x.classList.toggle("on", x.dataset.gdHelp === help));
    const go = $("#gd-start", body);
    if (go) go.href = goHref();
  };
  const unmount = mountSpeakDrills($("#speak-top", body), ctx, { mission: guided + mission, sessions: past, open: ctx.part,
    onChange: (drill) => { context(drill); if (!drill) { keepHelp(); settle(); } } });
  mounted = true;
  // An address pointed at the guided dialogue or the mission: its card in view, its start ready for the learner's own press
  // (nothing starts by itself; the keyboard is taken only when it may be, core.js mayFocus)
  const at = { guided: ".guided-card", mission: ".mission" }[ctx.part];
  const card = at && $(at, body);
  if (card) {
    const box = card.closest(".scroll")?.getBoundingClientRect(), r = card.getBoundingClientRect();
    if (box && (r.top < box.top || r.top > box.bottom - 120)) card.scrollIntoView({ block: "start" }); // (once, as it opens: only when out of view)
    if (mayFocus()) $("#gd-start, .btn.primary", card)?.focus({ preventScroll: true });
  }
  return () => { body.removeEventListener("click", onHelp); unmount?.(); };
}

/* ======================= Write ======================= */
function write(body, ctx) {
  const { u, id } = ctx;
  const host = document.createElement("div");
  body.appendChild(host);
  const off = writeTask(host, { unit: id, level: u.level, task_en: u.write.task_en, task_de: u.write.task_de, points: u.write.points, min_words: u.write.min_words,
    onDone: () => { ctx.markDone("write", { end: true }); } });
  body.insertAdjacentHTML("beforeend", `<div class="row-gap step-end"><span class="spacer"></span>${nextStepBtn(ctx, "write")}</div>`);
  setContext(ctx, "write", { task: u.write.task_en });
  return off;
}

/* ======================= Real German ======================= */
// The unit's real media (a lesson, an episode, a video, an article), each with what to do; marking one done logs its
// minutes as listening/reading time. Then the podcast lessons that go with the unit, to tick off (the whole podcast is
// on Listen & read). Not part of the unit's progress: it's practice outside the app.
function realStep(body, ctx) {
  const { d, id } = ctx;
  const u = { ...ctx.u, real: ctx.u.real || [] }, pod = d.podcast || { lessons: [], listened: {} };
  const done = (d.progress.real ||= {});
  let catchUp = false, busy = false; // (busy: one tick at a time, so answers can't cross)
  // (in Tandem, once something here was marked done or ticked in this visit: the offer to submit it, at the step's end)
  let marked = false;
  const spot = () => { const h = marked ? handInSpot() : ""; return h && `<span class="spacer"></span>${h}`; };
  const offer = () => {
    marked = true;
    const h = $(".tm-handin-inline", body) ? "" : spot();
    if (!h) return;
    const end = $(".step-end", body);
    if (end) end.insertAdjacentHTML("beforeend", h);
    else body.insertAdjacentHTML("beforeend", `<div class="row-gap step-end">${h}</div>`);
  };
  const podHtml = () => `<div class="card-head"><h3>${esc(pod.title)}</h3><a class="muted small" href="#/de/input">All lessons</a></div>
    <p class="muted small pod-intro">The podcast lessons that go with this unit. Tick one when you've heard it: its time counts as listening.${
      pod.lessons.some((x) => x.show) ? ` Season 3 is its own show in podcast apps: “${esc(pod.lessons.find((x) => x.show).show)}”.` : ""}</p>
    ${podCatchUp(catchUp)}
    <div class="pod-list">${pod.lessons.map((x) => podRow(x, pod.listened[x.id])).join("")}</div>`;
  const paint = () => {
    const n = u.real.filter((x) => done[x.url]).length;
    body.innerHTML = `${u.real.length ? `<p class="muted real-intro">Real German that fits this unit: watch or listen, do what it says, then mark it done. The time counts toward your listening and reading hours.</p>` : ""}
      <div class="real-list">${u.real.map((x, i) => {
        const r = done[x.url];
        return `<section class="card real-item ${r ? "is-done" : ""}" data-i="${i}">
          <div class="real-top"><span class="chip">${esc(x.source)}</span><span class="muted small">${esc(x.kind)} · about ${fmtDuration(x.minutes)}</span>
            ${r ? `<span class="real-done">${ICONS.check}Done ${fmtDate(r.ts * 1000)} · ${fmtDuration(r.minutes)}</span>` : ""}</div>
          <a class="real-title de-text" href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title)}${ICONS.external}</a>
          <p class="real-task">${esc(x.task)}</p>
          ${r?.note ? `<p class="muted small real-note">Your note: ${esc(r.note)}</p>` : ""}
          <div class="row-gap real-actions">
            <a class="btn small ${r ? "ghost" : ""}" href="${esc(x.url)}" target="_blank" rel="noopener">${ICONS.external}Open</a>
            ${r ? `<button class="btn small ghost" data-act="edit">${ICONS.pencil}Change</button><button class="btn small ghost" data-act="undo">Undo</button>`
              : `<button class="btn small primary" data-act="log">${ICONS.check}Mark done</button>`}</div>
          <form class="real-log" hidden><label class="muted small">Minutes <input class="text-in" type="number" min="1" max="240" name="m" value="${Math.round(r?.minutes || x.minutes)}"></label>
            <input class="text-in" name="note" maxlength="500" placeholder="A note: new words, what you understood (optional)" value="${esc(r?.note || "")}">
            <button class="btn small primary">${ICONS.check}Log it</button><button type="button" class="btn small ghost" data-act="cancel">Cancel</button></form>
        </section>`;
      }).join("")}
      ${pod.lessons.length ? `<section class="card pod-card">${podHtml()}</section>` : ""}</div>
      ${u.real.length ? `<div class="row-gap step-end"><span class="muted small">${n} of ${u.real.length} done</span>${spot()}</div>` : ""}`;
    const tab = $(".tab-extra .tab-count", ctx.view);
    if (tab) tab.textContent = `${n}/${u.real.length}`;
  };
  const send = async (x, body) => {
    const r = await de(`unit/${id}/real`, { url: x.url, ...body });
    for (const k of Object.keys(done)) delete done[k];
    Object.assign(done, r.real);
    paint();
    setCtx(); // (the teacher's view: what is done now, with the minutes and their note)
  };
  body.onchange = (e) => { if (e.target.matches(".pod-catch-in")) catchUp = e.target.checked; };
  body.onclick = async (e) => {
    const tick = e.target.closest(".pod-tick");
    if (tick) {
      if (busy) return;
      const x = pod.lessons.find((l) => l.id === tick.closest("[data-pod]").dataset.pod);
      busy = true;
      try {
        const was = pod.listened[x.id];
        const all = await podTick(x, was, catchUp, id); // (the unit's: in Tandem, this page's to submit)
        pod.listened = Object.fromEntries(pod.lessons.filter((l) => all[l.id]).map((l) => [l.id, all[l.id]]));
        $(".pod-card", body).innerHTML = podHtml(); // (its card alone: a form open on an item above keeps what's typed)
        $(`[data-pod="${x.id}"] .pod-tick`, body)?.focus({ preventScroll: true });
        setCtx();
        if (!was && !catchUp) offer(); // (heard before this app: nothing done today, nothing to submit)
      } catch (err) { toast(err.message); }
      busy = false;
      return;
    }
    const b = e.target.closest("[data-act]"), card = e.target.closest(".real-item");
    if (!b || !card) return;
    const x = u.real[+card.dataset.i], form = $(".real-log", card);
    if (b.dataset.act === "log" || b.dataset.act === "edit") { form.hidden = false; $(".real-actions", card).hidden = true; $("input[name=m]", form).select(); return; }
    if (b.dataset.act === "cancel") { form.hidden = true; $(".real-actions", card).hidden = false; return; }
    if (b.dataset.act === "undo") { try { await send(x, { undo: true }); toast("Taken back"); } catch (err) { toast(err.message); } }
  };
  body.onsubmit = async (e) => {
    e.preventDefault();
    const card = e.target.closest(".real-item"), x = u.real[+card.dataset.i], f = e.target;
    $$("button", f).forEach((b) => (b.disabled = true));
    try { await send(x, { minutes: +f.m.value || x.minutes, note: f.note.value.trim() }); toast(`${fmtDuration(+f.m.value || x.minutes)} logged`); offer(); }
    catch (err) { toast(err.message); $$("button", f).forEach((b) => (b.disabled = false)); }
  };
  paint();
  const setCtx = () => setContext(ctx, "real", { real_german: [...u.real.map((x) => `${done[x.url] ? `[done, ${Math.round(done[x.url].minutes)} min${done[x.url].note ? `; their note: ${done[x.url].note}` : ""}] ` : ""}${x.source}: ${x.title} (${x.url}). Task: ${x.task}`),
    ...pod.lessons.map((x) => `${pod.listened[x.id] ? "[heard] " : ""}${pod.title} ${x.season}.${x.n}: ${x.title}${x.topic ? ` [${x.topic}]` : ""} (${x.url})`)].join("\n") });
  setCtx();
}

/* ======================= Check ======================= */
function checkStep(body, ctx) {
  const { u, id, d } = ctx;
  const best = d.status.best;
  body.innerHTML = `<section class="card check-intro">
      <div class="card-head"><h3>Unit check</h3>${d.status.mastered ? `<span class="chip ok">${ICONS.check}Passed · best ${Math.round(best * 100)}%</span>` : best ? `<span class="chip">best so far ${Math.round(best * 100)}%</span>` : ""}</div>
      <p class="muted small">20 questions from this unit: its grammar and its words (type them in German, nouns with their article). It's a test: no hints, and a wrong answer is only marked wrong; the keys and explanations come with your result. 80% passes it and moves you on. You can take it as often as you like, or straight away if you already know this; a retake after a fail asks first what the last try didn't.</p>
      <div class="row-gap"><button class="btn primary" type="button" id="start">Start the check</button></div></section>
    <div id="check-host"></div>`;
  // (an earlier try's result and its keys both go: none of its keys stay on the page while the new Check runs)
  $("#start").onclick = () => { $$(".past-result, .check-keys-fold", body).forEach((x) => x.remove()); runCheck($("#check-host"), ctx); pageContext.changed(); };
  // (before Start, the teacher reads where the Check stands; while it runs, runCheck says how far: checkNote)
  const tries = (d.progress?.check?.tries || []).length;
  setContext(ctx, "check", { note: `On the Check's start screen, not started. ${best ? `Best so far ${Math.round(best * 100)}%, ${d.status.mastered ? "passed" : "not passed (80% passes)"}` : "Not taken yet (80% passes)"}${tries ? `; ${tries} ${tries === 1 ? "try" : "tries"}` : ""}.` });
  if (store.get(CHECK_KEY(id))) return runCheck($("#check-host"), ctx, false, true); // one under way: straight back to it
  // (Tandem's receipt of a check opens its result, ?try=<when>: shown above the start, as the check's end showed it)
  const past = ctx.tryAt && (d.progress?.check?.tries || []).find((t) => Math.floor(t.ts) === +ctx.tryAt);
  if (past) {
    const ok = past.score >= 0.8, pc = Math.round(past.score * 100);
    body.insertAdjacentHTML("afterbegin", pastResult({ score: past.score, ts: past.ts, missed: past.missed,
      head: { pass: ok, text: ok ? "Check passed" : "Not passed: 80% passes", what: "Unit check" } }) + keysFold(past.wrong || []));
    setContext(ctx, "check", { note: `The learner is looking at the result of a check they took earlier: ${pc}%, ${ok ? "passed" : "not passed"}${past.missed?.length ? `; points it missed: ${past.missed.join(", ")}` : ""}.` });
  }
}

// A check under way, kept in this browser per unit (its questions and the answers so far), so leaving the tab or the
// app doesn't lose it: {q: [[g, e] a grammar exercise | [-1, w] a word], r: [results]}. Gone once finished or reset.
// (Test out's Check has its own: neither one reopens as the other, and the Check tab's dot is the regular one's)
const CHECK_KEY = (id, testout = false) => `de-check:${id}${testout ? ":testout" : ""}`;
// The questions of the last try that failed (or was started over), per unit, either Check: the next try draws first from
// the others, so a retake isn't the questions whose keys its result just showed (where the unit has enough of them).
// (this learner's own: another profile in this browser has its own tries)
const CHECK_SEEN = (id) => ownKey(`check-seen:${id}`);
/** A Check's wrong answers with their keys, as its result shows them (it is a test: none while it runs). rows: [{topic,
    item, answer, expected, explain?, judge?}] (judge: Claude's word on a disputed one). */
function keysFold(rows) {
  if (!rows.length) return "";
  const row = (x) => `<li class="check-key"><div class="muted small">${esc(x.topic || "")}</div><div class="de-text">${esc(x.item || "")}</div>
    <div class="small">You: <span class="de-text">${esc(x.answer || "—")}</span></div>
    <div class="ex-answer">Answer: <b class="de-text">${esc(x.expected || "")}</b> ${x.expected ? sayBtn(String(x.expected).replace(/ \| /g, " … ")) : ""}</div>
    ${x.explain ? `<div class="ex-explain">${renderMarkdown(x.explain, { wordsOnly: true })}</div>` : ""}${x.judge ? `<div class="judge bad"><b>Claude:</b> ${esc(x.judge)}</div>` : ""}</li>`;
  return fold(`${rows.length === 1 ? "The one" : `The ${rows.length}`} you missed, with the keys`, `<ol class="check-keys">${rows.map(row).join("")}</ol>`, { open: true, cls: "check-keys-fold" });
}

/** A Check item's result from exercise()'s onResult; was: the one kept. judge: Claude's word on a disputed one. A verdict
    restored on resume comes back without it, so the kept one stays: the result's keys still say why. */
function checkResult(r, was) {
  const judge = r.explain ? (!r.ok ? r.explain : null) : was?.judge;
  return { ok: r.ok, answer: r.answer, judged: !!r.judged, expected: r.expected, item: r.item, ...(judge ? { judge } : {}) };
}

function runCheck(host, ctx, testout = false, resumed = false) {
  const { u, id } = ctx;
  const from = pageSecs(host); // (its active time, from here to Finish: the report says it)
  const intro = host.closest(".unit-body").querySelector(".check-intro, .testout-intro");
  if (intro) intro.hidden = true;
  const item = ([g, k]) => {
    if (g >= 0) { const ex = u.grammar[g]?.exercises[k]; return ex && { ex, topic: u.grammar[g].title, point: u.grammar[g].id }; }
    const w = u.words[k];
    return w && { ex: { type: "translate", prompt: `${w.en}${w.pos === "noun" ? " (with article)" : ""}`, answers: answersFor(w.de) }, topic: "Wortschatz" };
  };
  const key = CHECK_KEY(id, testout);
  let saved = store.get(key);
  if (saved && !(saved.q?.length && saved.q.every((q) => item(q)))) saved = null; // (the unit changed under it: start afresh)
  const seen = new Set((store.get(CHECK_SEEN(id)) || []).map(String)); // ("g,k": the last failed try's questions)
  const pick = (arr, n, as = (x) => x) => { const xs = [...arr].sort(() => Math.random() - 0.5), old = (x) => seen.has(String(as(x))); return [...xs.filter((x) => !old(x)), ...xs.filter(old)].slice(0, n); };
  const q = saved?.q || [
    ...pick(u.grammar.flatMap((g, gi) => g.exercises.map((_, k) => [gi, k])), 12),
    ...pick(u.words.map((w, k) => [w, k]).filter(([w]) => w.pos !== "num"), 8, ([, k]) => [-1, k]).map(([, k]) => [-1, k]),
  ];
  const items = q.map(item);
  const results = q.map((_, i) => saved?.r?.[i] || null);
  const keep = () => store.set(key, { q, r: results });
  keep();
  // (while it runs, the teacher reads how far they are, never its questions' answers: exam mode)
  const checkNote = () => `Taking ${testout ? "Test out's Check" : "the Check"}${resumed ? " (resumed from an earlier visit)" : ""}: ${results.filter(Boolean).length} of ${items.length} answered. No answers or hints on its questions.`;
  if (testout) setContext(ctx, "testout", () => ({ note: checkNote() }));
  else setContext(ctx, "check", () => ({ note: checkNote() }));
  host.innerHTML = `<div class="check-list"></div><div class="row-gap step-end"><span class="muted small" id="check-count"></span><button class="btn small ghost" id="check-reset" type="button">${ICONS.restart}Start over</button><span class="spacer"></span><button class="btn primary" id="finish" disabled>Finish</button></div>`;
  const countEl = $("#check-count", host), finishEl = $("#finish", host); // (an answer judged later may come while the page sleeps)
  const count = () => {
    const n = results.filter(Boolean).length;
    countEl.textContent = `${n} / ${items.length}`;
    finishEl.disabled = n < items.length;
  };
  const list = $(".check-list", host);
  items.forEach((it, i) => {
    const h = document.createElement("div"); list.appendChild(h);
    exercise(h, { ...it.ex, explain: undefined }, { n: i + 1, seed: i + 5, topic: it.topic, restore: results[i], test: true, onResult: (r) => {
      if (results[i] && !r.judged) return;
      results[i] = checkResult(r, results[i]);
      keep();
      count();
      pageContext.changed();
    } });
  });
  count();
  $("#check-reset").onclick = async () => {
    if (results.some(Boolean) && !(await confirmDialog({ title: "Start the check over?", body: "Your answers so far are cleared and you get new questions.", ok: "Start over", danger: true }))) return;
    store.set(key, null);
    store.set(CHECK_SEEN(id), q);
    render(ctx.view, id, testout ? "testout" : "check");
  };
  $("#finish").onclick = async () => {
    const right = results.filter((r) => r?.ok).length, score = right / items.length;
    const missed = [...new Set(results.map((r, i) => (!r?.ok ? items[i].topic : null)).filter(Boolean))];
    // (each answer it got wrong, what was asked, what they wrote and the key, for Tandem's teacher: get_result check:)
    // (what was asked: a word-order exercise has no prompt, only its words, as common.js says it)
    const miss = (r, i) => ({ item: r?.item || items[i].ex.prompt || (items[i].ex.words || []).join(" / "), answer: r?.answer ?? "", expected: r?.expected ?? (items[i].ex.answers || [])[0] ?? "", topic: items[i].topic });
    const wrong = results.map((r, i) => (r?.ok ? null : miss(r, i))).filter(Boolean);
    // (and every answer, right or wrong, under its rule: a rule's "lately" counts the Check's right answers too)
    const each = results.map((r, i) => ({ i, ok: !!r?.ok, topic: items[i].topic, ...(items[i].point ? { point: items[i].point } : {}) }));
    const r = await de(`unit/${id}/check`, { score, missed_topics: missed, items: each, right, n: items.length, wrong, secs: Math.round(pageSecs(host) - from), ...(testout ? { testout: true } : {}) });
    store.set(key, null);
    store.set(CHECK_SEEN(id), r.passed ? null : q);
    paintClear(ctx.view, id, r.status);
    const keys = keysFold(results.map((r, i) => (r?.ok ? null : { ...miss(r, i), explain: items[i].ex.explain, judge: r?.judge })).filter(Boolean));
    if (testout) { // (its part's card, drawn again, shows them under it)
      await render(ctx.view, id, "testout");
      return $('.testout-part[data-part="check"]', ctx.view)?.insertAdjacentHTML("beforeend", keys);
    }
    ctx.result = true;
    window.scrollTo(0, 0);
    host.closest(".week-body").scrollTop = 0;
    host.innerHTML = `<section class="card check-result ${r.passed ? "pass" : ""}">
      <div class="big-score">${Math.round(score * 100)}%</div>
      <h2>${r.passed ? (r.status.clear ? "Bestanden! Unit clear." : "Bestanden! Check passed.") : "Not yet: 80% to pass."}</h2>
      <p>${right} of ${items.length} right.${missed.length ? ` To look at again: <b>${missed.map(esc).join(", ")}</b>.` : ""}${r.passed && !r.status.clear ? ` For the unit to be clear: ${esc(clearTodo(r.status).toLowerCase())}.` : ""}</p>
      ${r.back?.length ? `<p class="muted small">Back in your reviews, as you missed them here after they had left Review as known for good: <span class="de-text">${r.back.map(esc).join(", ")}</span>.</p>` : ""}
      <div class="row-gap">${r.passed
        ? `${r.level_done ? `<a class="btn primary next-step" href="#/de/level/${r.level_done}">Take the Prüfung ${r.level_done} ${ICONS.arrowRight}</a>` : ""}${r.next ? `<a class="btn next-step ${r.level_done ? "" : "primary"}" href="#/de/unit/${r.next}">Next unit ${ICONS.arrowRight}</a>` : `<a class="btn next-step" href="#/de/path">The course</a>`}`
        : `<button class="btn primary" id="again">Try again</button><a class="btn" href="#/de/unit/${id}/grammar">Back to the grammar</a>`}</div>
    </section>${keys}`;
    $("#again", host)?.addEventListener("click", () => render(ctx.view, id, "check"));
    // (the check is over: the teacher reads its result, not "taking the check", nor an exam to keep answers from)
    setContext(ctx, "check", { note: `The learner finished the check: ${Math.round(score * 100)}%, ${right} of ${items.length} right, ${r.passed ? "passed" : "not passed"}${missed.length ? `; points it missed: ${missed.join(", ")}` : ""}.` });
    refreshBadges();
    pageContext.changed();
  };
}

/* ======================= Test out ======================= */
// For a learner who knows the unit already: its Check, a short conversation on the mission's first goals, a short text on
// its writing task. All three passed: the unit is clear and its words go into Review as known (deutsch.py _testout_settle).
const PART = {
  check: ["target", "The Check", "20 questions on the unit's grammar and words, as a test: the keys come with your result. 80% passes.", "Go over the grammar and words, then try again."],
  speak: ["mic", "A short conversation", "5 to 8 turns on the unit's mission, reaching its first goals, with few mistakes on the unit's grammar.", "Try the unit's Speak step first, then again."],
  write: ["pencil", "A short text", "", "Look at the unit's grammar again, then write it once more."],
};
function testoutStep(body, ctx) {
  const { u, id, d } = ctx;
  const t = d.status.testout?.parts || {}, done = d.status.testout?.done;
  const wmin = d.write_min || 10;
  const pc = (x) => `${Math.round((x || 0) * 100)}%`;
  const state = (k) => {
    const r = t[k];
    if (!r) return "";
    return r.ok ? `<span class="chip ok">${ICONS.check}Passed · ${pc(r.score)}</span>` : `<span class="chip">${r.short ? "Too short" : r.typed ? "Too much typed" : `Not yet · ${pc(r.score)}`}</span>`;
  };
  if (d.status.clear && !done) { // (clear already: nothing to test out of)
    body.innerHTML = `<section class="card testout-intro"><div class="card-head"><h3>Test out of this unit</h3><span class="chip ok">${ICONS.check}Clear</span></div>
      <p>This unit is clear already${d.status.clear_kept ? ": its Check was passed before units were measured as clear, and that still counts" : ""}. There's nothing to test out of.</p>
      <div class="row-gap"><a class="btn primary" href="#/de/unit/${id}">${ICONS.arrowLeft}Back to the unit</a></div></section>`;
    setContext(ctx, "testout", { note: "This unit is clear already: the page says there is nothing to test out of." });
    return;
  }
  const action = (k) => k === "check" && t.check?.from === "check" ? "" // (the unit's Check, passed the usual way: it counts)
    : k === "check" ? `<button class="btn ${t.check?.ok ? "ghost" : "primary"}" id="to-check">${t.check ? "Take it again" : "Start the check"}</button>`
    : k === "speak" ? `<a class="btn ${t.speak?.ok ? "ghost" : "primary"}" href="#/de/speak?mode=mission&unit=${id}&testout=1">${t.speak ? "Talk again" : "Start speaking"}</a>`
    : `<button class="btn ${t.write?.ok ? "ghost" : "primary"}" id="to-write">${t.write ? "Write again" : "Write it"}</button>`;
  const left = ["check", "speak", "write"].filter((k) => !t[k]?.ok);
  body.innerHTML = `<section class="card testout-intro">
      <div class="card-head"><h3>Test out of this unit</h3>${done ? `<span class="chip ok">${ICONS.check}Tested out</span>` : ""}</div>
      ${done ? `<p>You tested out of this unit${done.ts ? ` on ${fmtDate(done.ts * 1000)}` : ""}. It's clear, and its words are in Review as words you know: they come back over the next weeks.</p>`
        : `<p>Know this unit already? Pass these three and it's clear. Its words go into Review as words you know, spread over the next weeks, and don't use up your new words.</p>
      ${left.length < 3 ? `<p class="muted small">${left.length ? `Still to pass: ${left.map((k) => PART[k][1].toLowerCase()).join(", ")}.` : ""}</p>` : ""}`}
    </section>
    <div class="testout-parts">${["check", "speak", "write"].map((k) => `<section class="card testout-part ${t[k]?.ok ? "is-done" : ""}" data-part="${k}">
      <div class="card-head"><h3>${PART[k][1]}</h3>${state(k)}</div>
      <p class="muted small">${k === "write" ? `${esc(u.write.task_en)} At least ${wmin} words, with few mistakes on the unit's grammar.` : PART[k][2]}</p>
      ${k === "check" && t.check?.from === "check" ? `<p class="small">You passed the unit's Check${t.check.ts ? ` on ${fmtDate(t.check.ts * 1000)}` : ""}: it counts here.</p>` : ""}
      ${t[k]?.short ? `<p class="small">That talk had ${t[k].turns || 0} turn${t[k].turns === 1 ? "" : "s"} from you: it needs at least ${t[k].min_turns || 5}. Talk a little longer next time.</p>`
        : t[k]?.typed ? `<p class="small">Most of that talk's turns were typed, so it doesn't count as speaking. Say your turns aloud next time.</p>`
        : t[k] && !t[k].ok ? `<p class="small">${PART[k][3]}${t[k].mistakes ? ` (${t[k].mistakes} mistake${t[k].mistakes === 1 ? "" : "s"} on the unit's grammar last time.)` : ""}</p>` : ""}
      ${done ? "" : `<div class="row-gap">${action(k)}</div>`}
    </section>`).join("")}</div>
    <div id="check-host"></div><div id="write-host"></div>`;
  const openCheck = (resumed = false) => { $(".testout-parts", body).hidden = true; runCheck($("#check-host", body), ctx, true, resumed); pageContext.changed(); };
  $("#to-check", body)?.addEventListener("click", () => openCheck());
  const note = "The learner is testing out of this unit: don't give answers to the Check's questions or write their text for them.";
  // (where each of its three parts stands, as the page shows it)
  const partLine = (k) => { const r = t[k]; return !r ? "not tried" : r.ok ? `passed ${pc(r.score)}${k === "check" && r.from === "check" ? " (the unit's own Check counts)" : ""}`
    : r.short ? `too short (${r.turns || 0} of ${r.min_turns || 5} turns)` : r.typed ? "more than a third typed, so not counted as speaking" : `not passed yet, ${pc(r.score)}${r.mistakes ? `, ${r.mistakes} mistake${r.mistakes === 1 ? "" : "s"} on the unit's grammar` : ""}`; };
  const testout = done ? "tested out: the unit is clear" : `the Check ${partLine("check")}; the conversation ${partLine("speak")}; the text ${partLine("write")}`;
  $("#to-write", body)?.addEventListener("click", () => {
    $(".testout-parts", body).hidden = true;
    $(".testout-intro", body).hidden = true;
    writeTask($("#write-host", body), { unit: id, level: u.level, task_en: u.write.task_en, task_de: u.write.task_de, points: u.write.points, min_words: wmin, testout: true,
      onDone: (rec) => {
        const c = rec.clear;
        // (the text is marked: the teacher reads how that part went, beside the text and its feedback, writingContext. A
        // rewrite, Check again with the corrections to hand, is feedback only: no score, the part stays as it was)
        if (!c) {
          setContext(ctx, "testout", { testout, note: "The learner checked a rewrite of Test out's short text: feedback only, it doesn't score the part, which stays as it was." });
          $(".fb-host", body)?.insertAdjacentHTML("beforeend", `<p class="muted small">Feedback only: a rewrite doesn't score Test out's text, as the corrections were to hand. The part stays as it was.</p>`);
        } else {
          setContext(ctx, "testout", { testout, note: `The learner finished Test out's short text: ${pc(c.score)} of its bar ${pc(c.bar)}, ${c.ok ? "passed" : "not passed yet"}`
            + `${c.mistakes ? ` (${c.mistakes} mistake${c.mistakes === 1 ? "" : "s"} on the unit's grammar)` : ""}${c.tested_out ? "; with it the unit is tested out" : ""}.` });
          toast(c.tested_out ? "Unit clear: tested out" : c.ok ? "Writing passed" : `Not yet: ${pc(c.score)}`);
        }
        const back = document.createElement("div");
        back.className = "row-gap step-end";
        back.innerHTML = `<span class="spacer"></span><a class="btn primary" href="#/de/unit/${id}/testout">${ICONS.arrowLeft}Back to Test out</a>`;
        $("#write-host", body).appendChild(back);
        de("unit/" + id).then((x) => paintClear(ctx.view, id, x.status)).catch(() => {});
      } });
  });
  setContext(ctx, "testout", { testout, note });
  if (!done && store.get(CHECK_KEY(id, true))) openCheck(true); // a Test out Check under way: straight back to it
  // (?part=write, tandem_know.POINTABLE: its short text open, the box ready; nothing is sent before they ask for feedback)
  else if (!done && ctx.part === "write") $("#to-write", body)?.click();
}

/* ======================= the assistant's view ======================= */
/** extra: the step's own lines, or a function giving them each time they're read (a batch of words under way). */
function setContext(ctx, step, extra = {}) {
  const { u } = ctx;
  pageContext.set(() => withExtra(typeof extra === "function" ? extra() : extra));
  function withExtra(extra) {
    const ex = step === "grammar" && ctx.gramTab !== "exercises" ? null : exerciseContext(); // (not an exercise left behind on the other half)
    return {
      label: `Deutsch · ${u.title} · ${STEP[step]?.[0] || "Test out"}`, thread: deThread(), examMode: (step === "check" || step === "testout") && !!$("#check-host .check-list"),
      context: { page: `Deutsch hub: unit ${u.id} (${u.level}) "${u.title}" — ${u.title_en}, step: ${STEP[step]?.[0] || "Test out"}`,
        unit_file: `units/${u.id}.json`, ...extra, ...(ex || {}), ...(step === "write" || step === "testout" ? writingContext() : {}) },
      suggestions: step === "grammar" ? ["Explain this grammar more simply.", "Give me 3 more examples.", "Why is it like this?"]
        : step === "words" ? ["Help me remember der/die/das for these.", "Make a short story with these words."]
        : step === "sounds" ? ["How do I make the ü sound?", "Which sounds do English speakers get wrong?", "Give me a tongue twister for this."]
        : step === "real" ? ["What should I listen for in this video?", "I watched it: quiz me on it.", "Explain words I might hear in it."]
        : step === "check" || step === "testout" ? ["What does this unit teach?", "What should I look at again?"]
        : ["What does this unit teach?", "Quiz me on this unit."],
    };
  }
}
