// Deutsch · Write: a writing task, Claude's feedback (corrections, Goethe criteria, a model text), then a rewrite.
import { $, $$, esc, icon, ICONS, pageContext, toast, refreshBadges, store, renderMarkdown, mayFocus } from "/js/core.js";
import { de, job, sayBtn, bandName, studyKind, activeSecs, diffWords, deThread, ownKey, hubTabs, fold, fmtDate, fmtDuration, hardBreaks } from "./common.js";

const CRITERIA = { task: "Task", coherence: "Coherence", vocabulary: "Vocabulary", structures: "Structures" };
// The writing part of each level's Goethe exam, in its real format and word counts (from the official Modellsätze).
const FREE = {
  A1: [{ label: "Teil 1: ein Formular ausfüllen", task_en: "Goethe A1 Schreiben Teil 1: help a friend with a form. The situation gives you the five details missing from the form: write them one per line, e.g. Alter: …", task_de: "Ihr Freund Karim Haddad aus Damaskus ist 34 Jahre alt. Er wohnt in der Bahnhofstraße 12 in Bremen. Im Mai möchte er an der Volkshochschule einen Deutschkurs machen. Er hat keine Kreditkarte. Im Anmeldeformular fehlen fünf Informationen. Schreiben Sie die fünf Informationen.", points: ["Geburtsort", "Alter", "Straße, Hausnummer", "Kursbeginn (Monat)", "Zahlungsweise: bar oder Kreditkarte"], min_words: 5 },
       { label: "Teil 2: eine kurze Mitteilung", task_en: "Goethe A1 Schreiben Teil 2: you are ill and can't go to your German course tomorrow. Write to your teacher, Frau Bauer, about 30 words: one or two sentences for each point, with a greeting and a closing.", task_de: "Sie sind krank und können morgen nicht zum Deutschkurs kommen. Schreiben Sie an Ihre Lehrerin, Frau Bauer. Schreiben Sie zu jedem Punkt ein bis zwei Sätze (circa 30 Wörter). Schreiben Sie auch eine Anrede und einen Gruß.", points: ["Warum schreiben Sie?", "Bitten Sie: die Hausaufgaben per E-Mail.", "Fragen Sie: Wann ist der nächste Kurs?"], min_words: 30 }],
  A2: [{ label: "Teil 1: eine SMS", task_en: "Goethe A2 Schreiben Teil 1: you're on the bus and your friend Daniel is waiting for you in a café. Write him a text message of 20-30 words, on all three points.", task_de: "Sie sind im Bus. Ihr Freund Daniel wartet im Café auf Sie. Schreiben Sie Daniel eine SMS. Schreiben Sie 20–30 Wörter. Schreiben Sie zu allen drei Punkten.", points: ["Sagen Sie, dass Sie später kommen.", "Schreiben Sie, warum.", "Nennen Sie einen neuen Treffpunkt und eine neue Uhrzeit."], min_words: 20 },
       { label: "Teil 2: eine E-Mail", task_en: "Goethe A2 Schreiben Teil 2: your neighbour, Frau Schubert, is going on holiday for two weeks and has asked you to water her plants. Write her an e-mail of 30-40 words, on all three points.", task_de: "Ihre Nachbarin, Frau Schubert, fährt zwei Wochen in Urlaub. Sie hat Sie gefragt: Können Sie ihre Blumen gießen? Schreiben Sie Frau Schubert eine E-Mail. Schreiben Sie 30–40 Wörter. Schreiben Sie zu allen drei Punkten.", points: ["Sagen Sie, dass Sie gern helfen.", "Fragen Sie, wie oft Sie die Blumen gießen sollen.", "Schreiben Sie, wann Sie den Schlüssel abholen."], min_words: 30 }],
  B1: [{ label: "Aufgabe 1: eine persönliche E-Mail", task_en: "Goethe B1 Schreiben Aufgabe 1 (20 minutes): you moved a month ago, and a friend who was ill couldn't help. Write an e-mail of about 80 words on all three points, with a greeting, an opening, the points in order and a closing.", task_de: "Sie sind vor einem Monat umgezogen. Ein Freund konnte Ihnen nicht helfen, weil er krank war. Schreiben Sie eine E-Mail (circa 80 Wörter). Schreiben Sie etwas zu allen drei Punkten. Achten Sie auf den Textaufbau (Anrede, Einleitung, Reihenfolge der Inhaltspunkte, Schluss).", points: ["Beschreiben Sie: Wie war der Umzug?", "Begründen Sie: Was gefällt Ihnen an der neuen Wohnung besonders?", "Machen Sie einen Vorschlag für einen Besuch."], min_words: 80 },
       { label: "Aufgabe 2: ein Forumsbeitrag", task_en: "Goethe B1 Schreiben Aufgabe 2 (25 minutes): you saw a TV discussion on 'Children and smartphones'. In the programme's online guest book, Sven writes: 'Vor zwölf braucht kein Kind ein Smartphone. Die Kinder sollen draußen spielen!' Write your opinion, about 80 words.", task_de: "Sie haben im Fernsehen eine Diskussionssendung zum Thema „Kinder und Smartphones“ gesehen. Im Online-Gästebuch der Sendung finden Sie folgende Meinung: „Vor zwölf braucht kein Kind ein Smartphone. Die Kinder sollen draußen spielen!“ (Sven) Schreiben Sie nun Ihre Meinung zum Thema (circa 80 Wörter).", points: ["Ihre Meinung", "Gründe", "ein Beispiel"], min_words: 80 },
       { label: "Aufgabe 3: eine kurze höfliche E-Mail", task_en: "Goethe B1 Schreiben Aufgabe 3 (15 minutes): your landlord, Herr Vogel, has invited you to a meeting about the new heating, but you can't come. Write him a polite e-mail of about 40 words, with a greeting and a closing.", task_de: "Ihr Vermieter, Herr Vogel, hat Sie zu einem Gespräch über die neue Heizung eingeladen. Zu dem Termin können Sie aber nicht kommen. Schreiben Sie an Herrn Vogel. Entschuldigen Sie sich höflich und berichten Sie, warum Sie nicht kommen können. Schreiben Sie eine E-Mail (circa 40 Wörter). Vergessen Sie nicht die Anrede und den Gruß am Schluss.", points: ["Entschuldigung", "Grund", "Anrede und Gruß"], min_words: 40 }],
  B2: [{ label: "Teil 1: ein Forumsbeitrag", task_en: "Goethe B2 Schreiben Teil 1 (suggested 50 minutes): a forum post on working from home, about 150 words, on all four points, with an introduction and a conclusion.", task_de: "Sie schreiben einen Forumsbeitrag zum Thema Homeoffice. Denken Sie an eine Einleitung und einen Schluss. Schreiben Sie circa 150 Wörter.", points: ["Äußern Sie Ihre Meinung zum Homeoffice.", "Nennen Sie Gründe, warum so viele Menschen von zu Hause arbeiten möchten.", "Nennen Sie andere Möglichkeiten, Arbeit und Privatleben zu verbinden.", "Nennen Sie Vorteile dieser anderen Möglichkeiten."], min_words: 150 },
       { label: "Teil 2: eine Nachricht", task_en: "Goethe B2 Schreiben Teil 2 (suggested 25 minutes): your course leader, Frau Arnold, has asked you to help organise the summer party, but you have an exam that week. Write her a message of about 100 words on all four points, in a suitable order, with a greeting and a closing.", task_de: "Ihre Kursleiterin, Frau Arnold, hat Sie gebeten, bei der Organisation des Sommerfests zu helfen. In dieser Woche haben Sie aber eine wichtige Prüfung. Schreiben Sie eine Nachricht an Frau Arnold. Überlegen Sie sich eine passende Reihenfolge für die Inhaltspunkte. Vergessen Sie nicht Anrede und Gruß. Schreiben Sie circa 100 Wörter.", points: ["Beschreiben Sie Ihre Situation.", "Bitten Sie um Verständnis.", "Zeigen Sie Verständnis für die Lage von Frau Arnold.", "Machen Sie einen Vorschlag, wie Sie trotzdem helfen können."], min_words: 100 }],
  C1: [{ label: "Teil 1: ein Forumsbeitrag", task_en: "Goethe C1 Schreiben Teil 1 (suggested 50 minutes): for an internet forum on study and careers, write a contribution of about 230 words to the discussion on AI at university, on all four points.", task_de: "Für das Internetforum Studium & Beruf verfassen Sie einen Diskussionsbeitrag zum Thema „Künstliche Intelligenz im Studium: Hilfe oder Gefahr?“. Schreiben Sie circa 230 Wörter. Bei der Bewertung wird darauf geachtet, wie genau die Inhaltspunkte bearbeitet sind, wie korrekt der Text ist und wie gut die Sätze und Abschnitte sprachlich miteinander verknüpft sind.", points: ["Erklären Sie, warum immer mehr Studierende KI-Programme nutzen.", "Argumentieren Sie anhand eines Beispiels für oder gegen ihren Einsatz.", "Nennen Sie Gründe, die gegen eine Nutzung in Prüfungen sprechen.", "Erläutern Sie, wie Hochschulen damit umgehen könnten."], min_words: 230 },
       { label: "Teil 2: eine (halb-)formelle E-Mail", task_en: "Goethe C1 Schreiben Teil 2 (suggested 25 minutes): you attended a conference that was badly organised in places. Write an e-mail of about 120 words to the organiser, Frau Dr. Seidel, on all four points, in a suitably polite register.", task_de: "Sie haben an einer Fachtagung teilgenommen. Inhaltlich war sie anregend, die Organisation ließ aber zu wünschen übrig. Schreiben Sie eine E-Mail an die Organisatorin, Frau Dr. Seidel. Schreiben Sie circa 120 Wörter.", points: ["Eröffnen Sie Ihr Schreiben höflich, indem Sie das Gelungene würdigen.", "Nennen Sie Mängel und deren Folgen anhand von Beispielen.", "Beschreiben Sie, unter welchen Bedingungen Sie wieder teilnehmen würden.", "Machen Sie einen konkreten Verbesserungsvorschlag."], min_words: 120 }],
};
const FREE_MINUTES = { A1: 20, A2: 30, B1: 60, B2: 75, C1: 75 }; // the exam's whole writing part

/** A writing task in host: the task, a text box, then Claude's feedback. Returns a cleanup function. */
/** What the assistant sees of the task open on this page: the task, the draft, and the feedback on it (or {} with none open). */
let writing = null; // {t, rec}: the task, and its latest feedback
export function writingContext() {
  const box = $(".write-box");
  if (!writing || !box) return {};
  const { t, rec } = writing, f = rec?.feedback;
  return { task: taskText(t), draft: box.value || "(nothing written yet)",
    ...(f ? { feedback: `${f.summary || ""}\n${(f.errors || []).map((e) => `${e.wrong} → ${e.right}: ${e.why}`).join("\n")}${rec.text === box.value ? "" : "\n(This feedback is on an earlier version of the draft.)"}` } : {}) };
}

/** Tandem (teacher-mode.js openInPanel): the feedback on a text the learner just asked for is on the page, being read. */
export const writingReading = () => !!writing?.rec && !!writing.host?.isConnected && !!$(".feedback", writing.host);

// The task as Claude marks it: the situation, the letter answered (a practice test's) and its closing instruction.
const taskText = (t) => `${[t.task_de, t.text, t.after].filter(Boolean).join("\n\n")} (${t.task_en})`;

export function writeTask(host, t) {
  writing = { t, rec: null };
  const draftKey = ownKey(`draft.${t.test ? `test.${t.test}` : t.unit || "free"}${t.testout ? ".testout" : ""}.${(t.task_en || "").slice(0, 40)}`);
  const started = Date.now();
  let from = activeSecs(); // (the time at it since it opened, or since the last feedback: what Tandem's report says)
  const about = [t.testout ? "Test out" : "", t.min_words ? `at least ${t.min_words} words` : "", t.minutes ? `<span class="wt-clock"></span>` : ""].filter(Boolean).join(" · ");
  host.innerHTML = `<section class="card write-task">
      <div class="card-head"><h3>${t.test ? esc(t.label) : "Writing task"}</h3>${host.closest(".de-unit") ? "" : `<span class="chip">${esc(t.level || "")}</span>`}<span class="muted small">${about}</span></div>
      <p class="de-text"><b>${esc(t.task_de)}</b></p>
      ${t.text ? `<div class="md-render exam-text de-text write-letter">${renderMarkdown(hardBreaks(t.text))}</div>` : ""}
      <p class="muted">${esc(t.task_en)}</p>
      ${t.points?.length ? `<div class="chips">${t.points.map((p) => `<span class="chip">${esc(p)}</span>`).join("")}</div>` : ""}
      ${t.after ? `<p class="de-text small">${esc(t.after)}</p>` : ""}
      <textarea class="write-box de-text" rows="10" spellcheck="false" placeholder="Schreib hier… (spellcheck is off on purpose)"></textarea>
      <div class="row-gap"><span class="muted small wc">0 words</span><span class="spacer"></span><button class="btn primary" id="fb-btn" disabled>${ICONS.spark}Get feedback</button></div>
    </section><div class="fb-host"></div>`;
  const box = $(".write-box", host), btn = $("#fb-btn", host), wc = $(".wc", host);
  box.value = store.get(draftKey, "");
  const count = () => { const n = (box.value.trim().match(/\S+/g) || []).length; wc.textContent = `${n} word${n === 1 ? "" : "s"}`; btn.disabled = n < Math.min(10, t.min_words || 10); store.set(draftKey, box.value); return n; };
  box.oninput = count; count();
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
      const rec = await job("write", { unit: t.unit, level: t.level, task: taskText(t), points: t.points, text: box.value, minutes: Math.round((Date.now() - started) / 60000), active: Math.round(activeSecs() - from),
        ...(t.testout ? { testout: true } : {}), ...(t.title ? { title: t.title } : {}) });
      from = activeSecs();
      showFeedback($(".fb-host", host), rec, box);
      writing = { t, rec, host };
      store.set(draftKey, "");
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
      <p class="muted small"><b>Next focus:</b> ${esc(f.next_focus)}. ${f.errors?.length ? "Your corrections are now review cards." : ""}</p>
      ${box ? `<div class="row-gap"><button class="btn" id="rewrite">${ICONS.pencil}Rewrite it yourself</button></div>` : ""}
    </section>`;
  $("#rewrite", host)?.addEventListener("click", () => { box.focus(); box.scrollIntoView({ block: "center", behavior: "smooth" }); });
}

export async function render(view, id, q) {
  studyKind("write");
  if (id) return renderOne(view, id);
  const params = new URLSearchParams(q || "");
  if (params.get("test")) return renderTest(view, params.get("test"), params.get("part"));
  const [s, hist, syl] = await Promise.all([de("state"), de("writing"), de("syllabus")]);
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
  $$(".task-row, .lb-suggest [data-free]", view).forEach((b) => b.onclick = async () => {
    if (b.dataset.unit) { const d = await de("unit/" + b.dataset.unit); return open({ unit: d.unit.id, level: d.unit.level, ...d.unit.write, onDone: () => de(`unit/${d.unit.id}/step`, { step: "write", end: true }) }); }
    if (b.dataset.free) return open({ level: lvl, ...(FREE[lvl] || FREE.A1)[+b.dataset.free], onDone: exam ? (rec) => reportPart(host, exam, rec) : undefined });
    open({ level: lvl, task_en: "Write about anything: your day, an opinion, a story.", task_de: "Freies Schreiben", points: [], min_words: 20 });
  });
  if (params.get("unit")) view.querySelector(`.task-row[data-unit="${CSS.escape(params.get("unit"))}"]`)?.click();
  pageContext.set(() => ({ label: "Deutsch · Write", thread: deThread(),
    context: { page: "Deutsch hub: Write", draft: "(no task open)", ...writingContext() },
    suggestions: ["How do I structure a forum post?", "Give me useful phrases for giving my opinion.", "Check my sentence before I submit."] }));
}

/** A task opened from a Prüfung: its score counts for the level's Schreiben part (criteria 0-4 each), and a way back. */
function reportPart(host, L, rec) {
  const marks = Object.values(rec.feedback?.scores || {});
  if (marks.length) de(`level/${L}/part`, { part: "schreiben", score: marks.reduce((a, b) => a + b, 0) / (marks.length * 4) }).catch((e) => toast(e.message));
  $(".fb-host", host).insertAdjacentHTML("beforeend", `<div class="row-gap"><a class="btn primary" href="#/de/level/${L}">${ICONS.arrowLeft}Prüfung ${L}</a></div>`);
}

/** #/de/write?test=<id>&part=<part>: a practice test's Schreiben (tests.js), its tasks timed and marked like the exam's.
    The score (as reportPart counts it) goes to the test, which counts it for the level's Prüfung too. Only a task's
    first marking counts, as in the exam: Check again after it (a rewrite with the corrections and the model answer to
    hand) is feedback only. A part of several tasks is scored on all of them (testbank.py). */
async function renderTest(view, tid, pid) {
  const t = (await de(`tests/${tid}`)).test;
  const p = t.parts.find((x) => x.id === pid && x.part === "schreiben");
  if (!p) throw new Error("This test has no such writing part.");
  const each = Math.max(1, Math.round(p.minutes / p.tasks.length)); // (the format gives the part's time, not each task's)
  const task = (i) => {
    const x = p.tasks[i];
    let counted = false; // (this opening of the task: its first marking is the attempt)
    return { level: t.level, test: t.id, label: x.title, title: `${t.title}: ${x.title}`, task_de: x.instructions, text: x.text, after: x.after,
      task_en: x.task_en, points: x.points, min_words: x.min_words, minutes: each,
      onDone: (rec) => {
        const fb = $(".fb-host", host);
        if (counted) fb.insertAdjacentHTML("beforeend", `<p class="muted small">Feedback only: the first marking of this task is the one that counted for the test.</p>`);
        else { counted = true; reportTest(host, t, p, i, rec, () => { counted = false; }); } // (one that wasn't recorded: the next check counts instead)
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

async function renderOne(view, id) {
  const rec = await de("writing/" + id);
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow">
    <a class="back top" href="#/de/write">${ICONS.arrowLeft}Write</a>
    <div class="page-head"><div><h1>${esc(rec.title || "Text")}</h1><p class="sub">${fmtDate(rec.ts * 1000)}</p></div></div>
    <div id="fb"></div></div></div>`;
  showFeedback($("#fb"), rec, null);
  pageContext.set(() => ({ label: "Deutsch · a past text", thread: deThread(), context: { page: "Deutsch hub: feedback on a text", text: rec.text, corrections: (rec.feedback?.errors || []).map((e) => `${e.wrong} → ${e.right}`).join("\n") } }));
}
