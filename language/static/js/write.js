// Deutsch · Write: a writing task, Claude's feedback (corrections, Goethe criteria, a model text), then a rewrite.
import { $, $$, esc, icon, ICONS, pageContext, toast, refreshBadges, store, renderMarkdown, mayFocus } from "/js/core.js";
import { de, job, sayBtn, bandName, studyKind, activeSecs, diffWords, deThread, ownKey, hubTabs, fold, fmtDate, fmtDuration, hardBreaks, inTandem } from "./common.js";

const CRITERIA = { task: "Task", coherence: "Coherence", vocabulary: "Vocabulary", structures: "Structures" };
// The writing part of each level's Goethe exam, in its real format and word counts (content/exams/schreiben.json,
// deutsch.py writing_tasks: the teacher in Tandem looks the same tasks up): {minutes: the exam's whole writing part per
// level, tasks: per level}. Read once.
let examTasks = null;
const loadExamTasks = () => (examTasks ||= de("writing/tasks").catch((e) => { examTasks = null; throw e; }));
// Tandem: the Write page is drawn again whenever it comes back on stage (it doesn't sleep), so the text last marked on a
// task comes back with its feedback, ready for the rewrite, for this long. The manual course starts each task afresh.
const KEEP_MS = 12 * 3600 * 1000;

/** A writing task in host: the task, a text box, then Claude's feedback. Returns a cleanup function. */
/** What the assistant sees of the task open on this page: the task, the draft, and the feedback on it (or {} with none open). */
let writing = null; // {t, rec}: the task, and its latest feedback
export function writingContext() {
  const box = $(".write-box");
  if (!writing || !box) return {};
  const { t, rec } = writing, f = rec?.feedback;
  return { task: taskText(t), draft: box.value || "(nothing written yet)",
    ...(f ? { feedback: `${f.summary || ""}\n${(f.errors || []).map((e) => `${e.wrong} → ${e.right}${e.topic ? ` (${e.topic})` : ""}: ${e.why}`).join("\n")}${rec.text === box.value ? "" : "\n(This feedback is on an earlier version of the draft.)"}`,
      marked: markedLine(rec) } : {}) };
}

/** A marked text in one line for the teacher: its id, the level it showed, the four criteria, the next focus. */
const markedLine = (rec) => {
  const f = rec.feedback || {};
  return `write:${rec.id}, level shown ${bandName(f.band)}; ${Object.entries(CRITERIA).map(([k, l]) => `${l.toLowerCase()} ${f.scores?.[k] ?? "?"}/4`).join(", ")}`
    + `${f.next_focus ? `; next focus: ${f.next_focus}` : ""}${rec.rewrite_of ? `; a rewrite of write:${rec.rewrite_of}` : ""}`;
};

/** Tandem (teacher-mode.js openInPanel): the feedback on a text the learner just asked for is on the page, being read. */
// (fresh: asked for here; feedback drawn again with its text, for the rewrite, is no result just submitted)
export const writingReading = () => !!writing?.fresh && !!writing.host?.isConnected && !!$(".feedback", writing.host);

// The task as Claude marks it: the situation, the letter answered (a practice test's) and its closing instruction.
const taskText = (t) => `${[t.task_de, t.text, t.after].filter(Boolean).join("\n\n")}${t.task_en ? ` (${t.task_en})` : ""}`;

/** Where a task's draft (and in Tandem its last marked text) is kept. A Prüfung's task has its own, apart from the same
    task practised on the Write page, so a practice text drawn again never makes its first marking a rewrite (feedback
    only, firstMarking) that counted for nothing; the other kinds keep the names they always had. */
const draftName = (t) => `draft.${t.test ? `test.${t.test}` : t.unit || "free"}${t.testout ? ".testout" : ""}${t.kind === "pruefung" ? ".pruefung" : ""}.${(t.task_en || "").slice(0, 40)}`;
/** Whether the text last marked on this task is kept to come back with its feedback (Tandem, KEEP_MS). Not Test out's:
    a rewrite doesn't score the part, so a kept text would make every try at it feedback only for 12 hours. Each opening
    of it starts afresh, as in the manual course. */
const keepsMarked = (t) => inTandem() && !t.testout;

/** t: the task ({task_de, task_en, points, min_words, unit?, level, kind?, label?, title?, testout?, minutes?, onDone?});
    t.rec: a past text of it to write again (its text in the box, its feedback under it: ?rewrite=1). */
export function writeTask(host, t) {
  writing = { t, rec: null };
  const draftKey = ownKey(draftName(t));
  const keptKey = `${draftKey}.fb`; // (Tandem: the text last marked on this task, {id, at, text})
  const started = Date.now();
  let from = activeSecs(); // (the time at it since it opened, or since the last feedback: what Tandem's report says)
  const about = [t.testout ? "Test out" : "", t.min_words ? `at least ${t.min_words} words` : "", t.minutes ? `<span class="wt-clock"></span>` : ""].filter(Boolean).join(" · ");
  host.innerHTML = `<section class="card write-task">
      <div class="card-head"><h3>${t.test ? esc(t.label) : "Writing task"}</h3>${host.closest(".de-unit") ? "" : `<span class="chip">${esc(t.level || "")}</span>`}<span class="muted small">${about}</span></div>
      <p class="de-text"><b>${esc(t.task_de)}</b></p>
      ${t.text ? `<div class="md-render exam-text de-text write-letter">${renderMarkdown(hardBreaks(t.text))}</div>` : ""}
      ${t.task_en ? `<p class="muted">${esc(t.task_en)}</p>` : ""}
      ${t.points?.length ? `<div class="chips">${t.points.map((p) => `<span class="chip">${esc(p)}</span>`).join("")}</div>` : ""}
      ${t.after ? `<p class="de-text small">${esc(t.after)}</p>` : ""}
      <textarea class="write-box de-text" rows="10" spellcheck="false" placeholder="Schreib hier… (spellcheck is off on purpose)"></textarea>
      <div class="row-gap"><span class="muted small wc">0 words</span><span class="spacer"></span><button class="btn primary" id="fb-btn" disabled>${ICONS.spark}Get feedback</button></div>
    </section><div class="fb-host"></div>`;
  const box = $(".write-box", host), btn = $("#fb-btn", host), wc = $(".wc", host);
  box.value = store.get(draftKey, "");
  const count = () => { const n = (box.value.trim().match(/\S+/g) || []).length; wc.textContent = `${n} word${n === 1 ? "" : "s"}`; btn.disabled = n < Math.min(10, t.min_words || 10); store.set(draftKey, box.value); return n; };
  box.oninput = count;
  // The text marked last, back with its feedback: a past text to write again, or (Tandem) this task's latest. A kept one
  // past its time, or outside Tandem, goes, and with it the draft when it is still that text (the manual course's box
  // starts empty after feedback, as it always has).
  const marked = (rec) => {
    if (writing?.t !== t || !host.isConnected || !rec?.feedback) return;
    showFeedback($(".fb-host", host), rec, box);
    writing = { t, rec, host };
    btn.innerHTML = `${ICONS.spark}Check again`;
    pageContext.changed();
  };
  const kept = store.get(keptKey, null);
  if (t.rec) {
    if (!(kept?.id === t.rec.id && box.value)) box.value = t.rec.text || "";
    marked(t.rec);
  } else if (kept?.id && keepsMarked(t) && Date.now() - (kept.at || 0) < KEEP_MS) {
    de("writing/" + kept.id).then(marked).catch(() => {});
  } else if (kept) {
    store.set(keptKey, null);
    if (box.value === kept.text) box.value = "";
  }
  count();
  if (t.minutes) { // the exam's time, counted down; nothing is taken away at the end
    const clock = $(".wt-clock", host), end = started + t.minutes * 60000;
    const tick = () => {
      if (!clock.isConnected) return clearInterval(timer); // (another task was opened in its place)
      const s = Math.max(0, Math.round((end - Date.now()) / 1000));
      clock.textContent = s ? `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")} left` : "time's up";
    };
    const timer = setInterval(tick, 1000);
    tick();
  }
  btn.onclick = async () => {
    btn.disabled = true;
    btn.innerHTML = `<span class="spark spin">${ICONS.spark}</span>Claude is reading…`;
    try {
      // (what it was written for, kept with the text: the kind of task and the task itself; and the marked text of this
      // task it rewrites, when one was in the box: Check again after feedback, or a past text opened to write again)
      const before = writing?.t === t ? writing.rec?.id : null;
      const rec = await job("write", { unit: t.unit, level: t.level, task: taskText(t), points: t.points, text: box.value, minutes: Math.round((Date.now() - started) / 60000), active: Math.round(activeSecs() - from),
        kind: t.kind, label: t.label, task_de: t.task_de, task_en: t.task_en, min_words: t.min_words, ...(before ? { rewrite_of: before } : {}),
        ...(t.testout ? { testout: true } : {}), ...(t.title ? { title: t.title } : {}) });
      from = activeSecs();
      showFeedback($(".fb-host", host), rec, box);
      writing = { t, rec, host, fresh: true };
      if (keepsMarked(t)) store.set(keptKey, { id: rec.id, at: Date.now(), text: box.value });
      else store.set(draftKey, "");
      t.onDone?.(rec);
      refreshBadges();
    } catch (e) { toast(e.message); }
    btn.disabled = false;
    btn.innerHTML = `${ICONS.spark}Check again`;
  };
  pageContext.changed();
  return () => {};
}

export function showFeedback(host, rec, box) {
  const f = rec.feedback;
  // Mark each error's span in the learner's text: the first occurrence not already marked, then escape piece by piece.
  const raw = rec.text || "", marks = [];
  for (const e of f.errors || []) {
    if (!e.wrong) continue;
    let at = raw.indexOf(e.wrong);
    while (at >= 0 && marks.some((m) => at < m.end && at + e.wrong.length > m.start)) at = raw.indexOf(e.wrong, at + 1);
    if (at >= 0) marks.push({ start: at, end: at + e.wrong.length, e });
  }
  marks.sort((a, b) => a.start - b.start);
  let text = "", pos = 0;
  for (const m of marks) {
    text += esc(raw.slice(pos, m.start)) + `<mark class="err" title="${esc(m.e.right)} — ${esc(m.e.why)}">${esc(raw.slice(m.start, m.end))}</mark>`;
    pos = m.end;
  }
  text += esc(raw.slice(pos));
  host.innerHTML = `<section class="card feedback">
      <div class="card-head"><h3>Feedback</h3><span class="muted small">Level shown: ${bandName(f.band)}</span></div>
      <p>${esc(f.summary)}</p>
      <div class="crit-row">${Object.entries(CRITERIA).map(([k, l]) => `<div class="crit"><span class="eyebrow">${l}</span><span class="crit-dots">${[0, 1, 2, 3].map((i) => `<i class="${i < (f.scores?.[k] ?? 0) ? "on" : ""}"></i>`).join("")}</span></div>`).join("")}</div>
      <div class="eyebrow">Your text</div><div class="your-text de-text">${text.replace(/\n/g, "<br>")}</div>
      ${(f.errors || []).length ? `<div class="eyebrow">${f.errors.length} correction${f.errors.length > 1 ? "s" : ""}</div>
        <div class="err-list">${f.errors.map((e) => `<div class="err-row"><span class="de-text">${diffWords(e.wrong, e.right)}</span><span class="muted small">${esc(e.why)}</span><span class="chip">${esc(e.topic)}</span></div>`).join("")}</div>` : `<p class="ok-text">${ICONS.check} No errors found.</p>`}
      ${(f.upgrades || []).length ? `<div class="eyebrow">Sound more advanced</div><ul class="useful">${f.upgrades.map((u) => `<li>${sayBtn(u.de)}<span class="de-text">${esc(u.de)}</span> <span class="muted small">${esc(u.en)}</span></li>`).join("")}</ul>` : ""}
      <details class="in-fold"><summary>Corrected text</summary><div class="de-text model">${esc(f.corrected).replace(/\n/g, "<br>")}</div></details>
      <details class="in-fold"><summary>A model answer, one level up</summary><div class="de-text model">${esc(f.model_text).replace(/\n/g, "<br>")}</div></details>
      <p class="muted small"><b>Next focus:</b> ${esc(f.next_focus)}. ${f.errors?.length ? esc(cardsLine(rec.cards)) : ""}</p>
      ${box ? `<div class="row-gap"><button class="btn" id="rewrite">${ICONS.pencil}Rewrite it yourself</button></div>` : ""}
    </section>`;
  $("#rewrite", host)?.addEventListener("click", () => { box.focus(); box.scrollIntoView({ block: "center", behavior: "smooth" }); });
}

/** What became of a text's corrections as review cards (deutsch.py _do_write's `cards`, _mistake_cards' tally): "" for a
    text marked before that was kept, or when none became anything. */
export function cardsLine(n) {
  if (!n) return "";
  if (n.off) return "Corrections don't become review cards (Settings: mistakes only in the debrief).";
  const one = (k, a, b) => n[k] ? `${n[k]} ${n[k] === 1 ? a : b}` : "";
  const parts = [one("new", "became a review card", "became review cards"), one("back", "came back into Review, made again after its card had left it as known", "came back into Review, made again after their cards had left it as known"),
    one("had", "already has a card", "already have a card"), one("later", "waits for a later level", "wait for a later level"),
    one("dropped", "was dropped by the card editor before as no real mistake", "were dropped by the card editor before as no real mistakes"),
    one("old", "was in the text this one rewrites: no new card", "were in the text this one rewrites: no new cards"),
    one("caps", "is a capital letter only: no card, as Review doesn't mark capitals wrong", "are capital letters only: no cards, as Review doesn't mark capitals wrong"),
    one("punct", "is punctuation only (or punctuation and capitals): no card, as Review doesn't mark either wrong", "are punctuation only (or punctuation and capitals): no cards, as Review doesn't mark either wrong"),
    n.over ? `the last ${n.over} made no card${n.over === 1 ? "" : "s"} (a text makes ${n.max || 12} at most)` : ""].filter(Boolean);
  return parts.length ? `Of your corrections, ${parts.join("; ")}.` : "";
}

export async function render(view, id, q) {
  studyKind("write");
  const params = new URLSearchParams(q || "");
  if (id) return renderOne(view, id, params.get("rewrite") === "1");
  if (params.get("test")) return renderTest(view, params.get("test"), params.get("part"), +params.get("task") || 0);
  const [s, hist, syl, ex] = await Promise.all([de("state"), de("writing"), de("syllabus"), loadExamTasks()]);
  const FREE = ex.tasks, FREE_MINUTES = ex.minutes;
  // #/de/write?level=B2 (from a level test): that level's exam tasks, whatever level the learner is on.
  const exam = FREE[params.get("level")] ? params.get("level") : null;
  const lvl = exam || s.level;
  const unitTasks = exam ? [] : syl.units.filter((u) => u.available && (u.done.length || u.id === s.current?.id)).slice(-6).reverse();
  const unitRow = (u) => `<button class="task-row" data-unit="${u.id}"><span class="chip">${u.level}</span><span>Unit ${u.n}: ${esc(u.title)}</span></button>`;
  const todo = unitTasks.filter((u) => !u.done.includes("write")), done = unitTasks.filter((u) => u.done.includes("write"));
  const examRows = (FREE[lvl] || FREE.A1).map((t, i) => `<button class="task-row" data-free="${i}"><span class="chip">${lvl}</span><span>${esc(t.label)}</span></button>`).join("");
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow">
    ${exam ? `<a class="back top" href="#/de/level/${exam}">${ICONS.arrowLeft}Prüfung ${exam}</a>` : ""}
    <div class="page-head"><div><h1>${exam ? `Prüfung ${exam}: Schreiben` : "Write"}</h1>${exam ? `<p class="sub">${FREE[exam].length} tasks, ${FREE_MINUTES[exam]} minutes in the real exam, no dictionary.</p>` : ""}</div>${exam ? "" : hubTabs("Write")}</div>
    <div id="task-host"></div>
    <section class="lb-start">
      <div class="lb-composer lb-pick">
        <div class="lb-ask">${exam ? "Pick a task" : "What do you want to write?"}</div>
        <div class="task-list">
          ${todo.map(unitRow).join("")}
          ${exam ? examRows : `<button class="task-row" data-own="1"><span class="chip">any</span><span>Free writing: anything you want to say</span></button>`}
        </div></div>
      ${exam ? "" : `<div class="lb-suggest"><span class="lb-label">Exam-style, ${lvl}</span>${(FREE[lvl] || FREE.A1).map((t, i) => `<button class="fchip" data-free="${i}">${esc(t.label)}</button>`).join("")}</div>`}
    </section>
    ${done.length ? `<section class="lb-recent"><div class="lb-head"><h3>Done</h3><span class="muted small">${done.length}</span></div><div class="task-list">${done.map(unitRow).join("")}</div></section>` : ""}
    ${hist.items.length ? `<section class="lb-recent"><div class="lb-head"><h3>Your texts</h3><span class="muted small">${hist.items.length}</span></div><div class="lb-rows">${hist.items.map((h) => `<a class="hist-row" href="#/de/write/${h.id}"><span>${esc(h.title || "Text")}</span><span class="muted small">${h.words || 0} words · ${bandName(h.band)} · ${fmtDate(h.ts * 1000)}</span></a>`).join("")}</div></section>` : ""}
  </div></div>`;
  const host = $("#task-host");
  // (the task comes into view with its box ready, unless the page was opened for the learner while they were in the
  // chat, ?unit= from Tandem's teacher: then it stays where it is and leaves the keyboard where it was, R13, R43)
  const open = async (t) => { writeTask(host, t); if (mayFocus()) { host.scrollIntoView({ block: "start" }); $(".write-box", host).focus(); } };
  // (kind: what the text is written for, kept with it, deutsch.py WRITE_KINDS; a unit's task is its unit's)
  const openUnit = async (uid) => { const d = await de("unit/" + uid); return open({ unit: d.unit.id, level: d.unit.level, ...d.unit.write, onDone: () => de(`unit/${d.unit.id}/step`, { step: "write", end: true }) }); };
  const openExam = (i) => { const once = firstMarking(); return open({ level: lvl, kind: exam ? "pruefung" : "exam", ...(FREE[lvl] || FREE.A1)[i], onDone: exam ? (rec) => reportPart(host, exam, rec, once) : undefined }); };
  const openFree = () => open({ level: lvl, kind: "free", task_en: "Write about anything: your day, an opinion, a story.", task_de: "Freies Schreiben", points: [], min_words: 20 });
  $$(".task-row, .lb-suggest [data-free]", view).forEach((b) => b.onclick = async () => {
    if (b.dataset.unit) return openUnit(b.dataset.unit);
    if (b.dataset.free) return openExam(+b.dataset.free);
    openFree();
  });
  // An address that names a task opens it, whether or not the page lists it (Tandem's teacher, agentic.py page_label):
  // ?unit=<id> a unit's task (also one not started, or not among the last six), ?free=1 free writing, ?exam=<n> the n-th
  // exam-style task at their level, ?level=<L>&task=<n> the n-th task of that Prüfung.
  const nth = +(exam ? params.get("task") : params.get("exam")) - 1;
  if (params.get("unit")) openUnit(params.get("unit")).catch((e) => toast(e.message));
  else if (params.get("free") === "1" && !exam) openFree();
  else if (nth >= 0 && (FREE[lvl] || FREE.A1)[nth]) openExam(nth);
  // A Prüfung's Schreiben: each opening's first marking counts for that level's Schreiben part (the best kept), so until
  // Claude has marked it, the tutor treats it as the exam it is.
  pageContext.set(() => ({ label: "Deutsch · Write", thread: deThread(), ...(exam ? { examMode: !!$(".write-box") && !writing?.rec } : {}),
    context: { page: exam ? `Deutsch hub: Write, the Schreiben of the ${exam} Prüfung (a task's first marking counts for that level's Schreiben part, the best kept; 60% passes it; Check again is feedback only)` : "Deutsch hub: Write",
      draft: "(no task open)", ...writingContext() },
    suggestions: exam ? [] : ["How do I structure a forum post?", "Give me useful phrases for giving my opinion.", "Check my sentence before I submit."] }));
}

/** One opening of a Prüfung's or a practice test's task (openExam, renderTest): only its first marking counts, as in the
    exam. Check again after it (a rewrite, with the corrections and the model answer to hand) and a text drawn again with
    its feedback (Tandem: the rewrite goes on, rewrite_of) are feedback only. first(rec): whether this marking counts;
    missed(): it wasn't recorded after all, so the next one counts instead (a rewrite of the one missed: every marking
    after the first in an opening is). */
function firstMarking() {
  let counted = false, retry = false;
  return { first: (rec) => !counted && (retry || !rec?.rewrite_of) && (counted = true), missed: () => { counted = false; retry = true; } };
}

/** A task opened from a Prüfung: its first marking counts for the level's Schreiben part (criteria 0-4 each, the best
    of its openings kept: level_part), and a way back. */
function reportPart(host, L, rec, once) {
  const marks = Object.values(rec.feedback?.scores || {}), fb = $(".fb-host", host);
  if (!once.first(rec)) fb.insertAdjacentHTML("beforeend", `<p class="muted small">Feedback only: the first marking of this task is the one that counted for the Prüfung.</p>`);
  else if (!marks.length) once.missed();
  else de(`level/${L}/part`, { part: "schreiben", score: marks.reduce((a, b) => a + b, 0) / (marks.length * 4) }).catch((e) => { once.missed(); toast(e.message); });
  fb.insertAdjacentHTML("beforeend", `<div class="row-gap"><a class="btn primary" href="#/de/level/${L}">${ICONS.arrowLeft}Prüfung ${L}</a></div>`);
}

/** #/de/write?test=<id>&part=<part>[&task=<n>]: a practice test's Schreiben (tests.js), its tasks timed and marked like
    the exam's (&task=: the n-th task opened). The score (as reportPart counts it) goes to the test, which counts it for the
    level's Prüfung too. Only a task's first marking counts, as in the exam (firstMarking). A part of several tasks is
    scored on all of them (testbank.py). */
async function renderTest(view, tid, pid, nth) {
  const t = (await de(`tests/${tid}`)).test;
  const p = t.parts.find((x) => x.id === pid && x.part === "schreiben");
  if (!p) throw new Error("This test has no such writing part.");
  const each = Math.max(1, Math.round(p.minutes / p.tasks.length)); // (the format gives the part's time, not each task's)
  const task = (i) => {
    const x = p.tasks[i];
    const once = firstMarking(); // (this opening of the task: its first marking is the attempt)
    return { level: t.level, test: t.id, kind: "test", label: x.title, title: `${t.title}: ${x.title}`, task_de: x.instructions, text: x.text, after: x.after,
      task_en: x.task_en, points: x.points, min_words: x.min_words, minutes: each,
      onDone: (rec) => {
        const fb = $(".fb-host", host);
        if (!once.first(rec)) fb.insertAdjacentHTML("beforeend", `<p class="muted small">Feedback only: the first marking of this task is the one that counted for the test.</p>`);
        else reportTest(host, t, p, i, rec, once.missed); // (one that wasn't recorded: the next check counts instead)
        fb.insertAdjacentHTML("beforeend", `<div class="row-gap"><a class="btn primary" href="#/de/tests/${t.id}">${ICONS.arrowLeft}${esc(t.title)}</a></div>`);
      } };
  };
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow">
    <a class="back top" href="#/de/tests/${t.id}">${ICONS.arrowLeft}${esc(t.title)}</a>
    <div class="page-head"><div><h1>${esc(p.title)}</h1><p class="sub">${esc(t.exam)} · ${p.tasks.length === 1 ? "one task" : `${p.tasks.length} tasks`}, ${fmtDuration(p.minutes)} in the exam, no dictionary.</p></div></div>
    <div id="task-host"></div>
    ${p.tasks.length > 1 ? `<section class="card"><div class="card-head"><h3>Pick a task</h3></div><div class="task-list">
      ${p.tasks.map((x, i) => `<button class="task-row" data-i="${i}"><span class="chip">${t.level}</span><span>${esc(x.title)}</span></button>`).join("")}</div></section>` : ""}
  </div></div>`;
  const host = $("#task-host");
  if (p.tasks.length === 1) writeTask(host, task(0));
  else if (nth >= 1 && nth <= p.tasks.length) writeTask(host, task(nth - 1)); // (named by its address: it waits for the learner's own start)
  $$(".task-row", view).forEach((b) => (b.onclick = () => { writeTask(host, task(+b.dataset.i)); host.scrollIntoView({ block: "start" }); $(".write-box", host).focus(); }));
  // Until Claude has marked it, the tutor treats it as the exam it is.
  pageContext.set(() => ({ label: `Deutsch · ${t.title}`, thread: deThread(), examMode: !!$(".write-box") && !writing?.rec,
    context: { page: `Deutsch hub: Write, the Schreiben of the practice test "${t.title}" (${t.exam})${writing?.rec ? ", marked" : ""}`, draft: "(no task open)", ...writingContext() },
    suggestions: [] }));
}

function reportTest(host, t, p, i, rec, failed) {
  const marks = Object.values(rec.feedback?.scores || {});
  if (!marks.length) return failed();
  de(`tests/${t.id}/${p.id}/result`, { score: marks.reduce((a, b) => a + b, 0) / (marks.length * 4), record: rec.id, task: i })
    .then((r) => {
      refreshBadges();
      if (r.part_score != null) $(".fb-host", host).insertAdjacentHTML("afterbegin", `<p class="muted small">The part so far: ${Math.round(r.part_score * 100)}%, the mean of its ${p.tasks.length} tasks (a task not written yet counts 0).</p>`);
    })
    .catch((e) => { failed(); toast(e.message); });
}

/** #/de/write/<id>: a past text with its feedback, to read. With ?rewrite=1 (Tandem's teacher, after the feedback): its
    task again, that text in the box and its feedback under it, to write it better and check again: a new text, which says
    it rewrites this one. Feedback only for a Prüfung's or a practice test's text, whose first marking was the one that
    counted; a unit's counts for its unit as its task always does. */
async function renderOne(view, id, rewrite) {
  const rec = await de("writing/" + id);
  if (rewrite && rec.text) return rewriteOne(view, rec);
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow">
    <a class="back top" href="#/de/write">${ICONS.arrowLeft}Write</a>
    <div class="page-head"><div><h1>${esc(rec.title || "Text")}</h1><p class="sub">${fmtDate(rec.ts * 1000)}</p></div></div>
    <div id="fb"></div></div></div>`;
  showFeedback($("#fb"), rec, null);
  const f = rec.feedback || {};
  pageContext.set(() => ({ label: "Deutsch · a past text", thread: deThread(), context: { page: "Deutsch hub: feedback on a past text (to read: no box here)",
    title: rec.title || "", written: fmtDate(rec.ts * 1000), marked: markedLine(rec), summary: f.summary || "", text: rec.text,
    corrections: (f.errors || []).map((e) => `${e.wrong} → ${e.right}${e.topic ? ` (${e.topic})` : ""}: ${e.why}`).join("\n") } }));
}

async function rewriteOne(view, rec) {
  // (the task as it was set: kept with the text; an older text of a unit's task, from its unit)
  const u = rec.unit && !rec.task_de ? (await de("unit/" + rec.unit).catch(() => null))?.unit?.write : null;
  const test = rec.kind === "test";
  const t = { unit: rec.unit || undefined, level: rec.level, kind: rec.kind === "testout" ? "unit" : rec.kind, label: rec.label, title: rec.title,
    task_de: test ? rec.task : rec.task_de || u?.task_de || rec.title, task_en: test ? "" : rec.task_en || u?.task_en || "", points: rec.points || u?.points || [],
    min_words: rec.min_words || u?.min_words, rec,
    onDone: rec.unit ? () => de(`unit/${rec.unit}/step`, { step: "write", end: true }) : undefined };
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow">
    <a class="back top" href="#/de/write">${ICONS.arrowLeft}Write</a>
    <div class="page-head"><div><h1>${esc(rec.label || (rec.kind === "free" ? "Free writing" : rec.title) || "Text")}</h1><p class="sub">Your text of ${fmtDate(rec.ts * 1000)}: write it again, better</p></div></div>
    <div id="task-host"></div></div></div>`;
  writeTask($("#task-host"), t);
  pageContext.set(() => ({ label: "Deutsch · Write", thread: deThread(),
    context: { page: `Deutsch hub: Write, writing a past text again (write:${rec.id})`, draft: "(no task open)", ...writingContext() },
    suggestions: [] }));
}
