// Deutsch · Practice tests: the mock exams the learner uploads as files (testbank.py; the format is docs/TESTS.md), one
// test's parts and attempts, and the runner for a choice part (Lesen, Sprachbausteine, Hören): timed, task by task,
// in the exam's own numbers, marked on the server once it's finished. Schreiben and Sprechen open the writing page
// and the voice exam with the test's tasks (write.js, speak.js).
import { $, $$, esc, icon, ICONS, kbd, renderMarkdown, pageContext, toast, refreshBadges, confirmDialog, go, mayFocus } from "/js/core.js";
import { de, studyKind, deThread, stopSpeaking, busyStudying, fmtDuration, fmtDate, fold, plain, hardBreaks, LEVELS } from "./common.js";
import { playLines } from "./exam.js";

const CHOICE = ["lesen", "sprachbausteine", "hoeren"];
const KIND = { lesen: ["Lesen", "book"], sprachbausteine: ["Sprachbausteine", "type"], hoeren: ["Hören", "headphones"], schreiben: ["Schreiben", "pencil"], sprechen: ["Sprechen", "mic"] };
const PASS = 0.6;
const PROBLEMS_SHOWN = 40;

const pct = (x) => `${Math.round(x * 100)}%`;
const scoreChip = (best) => (best == null ? "" : `<span class="chip ${best >= PASS ? "ok" : ""}">${best >= PASS ? ICONS.check : ""}${pct(best)}</span>`);
/** Where a part starts: the runner here, or the writing page and the voice exam with the test's tasks. */
export const partHref = (t, p) => (p.part === "schreiben" ? `#/de/write?test=${t.id}&part=${p.id}`
  : p.part === "sprechen" ? `#/de/speak?mode=exam&level=${t.level}&test=${t.id}&part=${p.id}` : `#/de/tests/${t.id}/${p.id}`);
// (a test's Markdown is from a file: it loads nothing, whatever got past the check)
const md = (s) => renderMarkdown(hardBreaks(s), { noMedia: true });
const inline = (s) => renderMarkdown(s, { wordsOnly: true });
// A gap in a Sprachbausteine text, written **(21)**: one button per gap, filled by gapHtml(n) (or left as it was). A gap
// is the question shown with its number (its n, or the running count: numbering), as testpacks checks.
const withGaps = (html, gapHtml) => html.replace(/<strong>\((\d{1,3})\)<\/strong>/g, (all, n) => gapHtml(+n) ?? all);

/* ======================= the inventory: #/de/tests ======================= */
export async function renderInventory(view) {
  studyKind("browse");
  let d = await de("tests");
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow tp-page">
    <a class="back top" href="#/de/path">${ICONS.arrowLeft}Course</a>
    <div class="page-head"><div><h1>Practice tests</h1>
      <p class="sub">Mock exams you upload as files, such as a telc or Goethe Übungstest. Each part runs timed and is marked like the exam; it counts for its level's Prüfung too.</p></div></div>
    <section class="card"><div class="card-head"><h3>Upload</h3></div>
      <p class="muted small">A test is one <code>.json</code> file in the format below. A file with problems isn't added: each problem is listed so you can fix it. Uploading a test whose id you already have replaces it.</p>
      <div class="row-gap"><label class="btn ${d.tests.length ? "" : "primary"}">${ICONS.plus}Choose files<input type="file" id="tp-file" accept=".json,application/json" multiple hidden></label></div>
      <div class="tp-results" id="tp-results"></div>
      <p class="muted small">Kept on this Mac in <code>${esc(d.dir)}</code>, shared by every profile; your attempts are your own.</p></section>
    <div id="tp-list" class="tp-list"></div>
    ${fold("How to make a test file",`<div class="row-gap"><button class="btn small" id="tp-example" type="button">${ICONS.file}Download the example</button>
        <span class="muted small">Check a file before uploading it: <code>${esc(d.check)}</code></span></div>
      <div class="md-render tp-doc" id="tp-doc"><p class="muted small">Loading…</p></div>`, { cls: "tp-doc-fold" })}
  </div></div>`;

  const paint = () => {
    const groups = LEVELS.map((L) => [L, d.tests.filter((t) => t.level === L)]).filter(([, ts]) => ts.length);
    $("#tp-list", view).innerHTML = (groups.length ? groups.map(([L, ts]) => `<div class="tp-level">
        <div class="tp-level-head"><a href="#/de/level/${L}">Prüfung ${L}</a></div>
        ${ts.map(testCard).join("")}</div>`).join("")
      : `<section class="card"><p class="muted">No tests yet. Choose a file above, or start from the example in “How to make a test file”.</p></section>`) +
      (d.broken.length ? `<section class="card"><div class="card-head"><h3>${icon("alert")}Files that can't be used</h3></div>
        <p class="muted small">These files in the tests folder don't pass the check (edited by hand, perhaps). Fix them there, or upload a fixed copy.</p>
        ${d.broken.map((b) => resultHtml({ name: b.file, problems: b.problems, more: b.more })).join("")}</section>` : "");
    $$("[data-del]", view).forEach((b) => (b.onclick = () => remove(d.tests.find((t) => t.id === b.dataset.del))));
  };
  const testCard = (t) => `<section class="card tp-test"><div class="card-head"><h3><a href="#/de/tests/${t.id}">${esc(t.title)}</a></h3>
      <span class="muted small">${esc(t.exam)}</span><button class="icon-btn" type="button" data-del="${t.id}" title="Delete this test">${ICONS.trash}</button></div>
    <div class="task-list">${t.parts.map((p) => `<a class="task-row" href="#/de/tests/${t.id}"><span class="ic" title="${KIND[p.part][0]}">${ICONS[KIND[p.part][1]]}</span><span>${esc(p.title)}</span>
      <span class="muted small">${fmtDuration(p.minutes)}${p.tries ? ` · ${p.tries} ${p.tries === 1 ? "try" : "tries"}` : ""}</span>${scoreChip(p.best)}</a>`).join("")}</div></section>`;
  const remove = async (t) => {
    if (!t || !await confirmDialog({ title: "Delete this test?", ok: "Delete", danger: true,
      body: `“${t.title}” leaves your practice tests (its file goes to the .trash folder beside them). Your attempts are kept, and come back if you upload it again.` })) return;
    try { await de(`tests/${t.id}/delete`, {}); d = await de("tests"); paint(); toast("Deleted."); } catch (e) { toast(e.message); }
  };
  const resultHtml = (r) => `<div class="tp-result ${r.problems ? "bad" : ""}"><div class="row-gap"><b>${esc(r.name)}</b>
      ${r.problems ? `<span class="bad-text small">${r.problems.length + (r.more || 0)} problem${r.problems.length + (r.more || 0) === 1 ? "" : "s"}${r.error && !r.problems.length ? `: ${esc(r.error)}` : ""}</span>`
        : `<span class="chip ok">${ICONS.check}${r.replaced ? "Replaced" : "Added"}</span><span class="muted small">${esc(r.title)} · ${esc(r.level)}${r.replaced ? " · the test with this id was replaced" : ""}</span><a class="small" href="#/de/tests/${r.id}">Open</a>`}</div>
    ${r.problems?.length ? `<ul class="tp-problems small">${r.problems.slice(0, PROBLEMS_SHOWN).map((x) => `<li><code>${esc(x)}</code></li>`).join("")}</ul>
      ${r.problems.length + (r.more || 0) > PROBLEMS_SHOWN ? `<p class="muted small">…and ${r.problems.length + (r.more || 0) - PROBLEMS_SHOWN} more.</p>` : ""}` : ""}</div>`;

  $("#tp-file", view).onchange = async (e) => {
    const files = [...e.target.files];
    e.target.value = ""; // (the same file can be chosen again once it's fixed)
    if (!files.length) return;
    const host = $("#tp-results", view);
    host.innerHTML = `<p class="muted small">Checking ${files.length === 1 ? "the file" : `${files.length} files`}…</p>`;
    const out = [];
    for (const f of files) { // one at a time: two files with the same id replace each other in the order chosen
      try { out.push(await de("tests/upload", { name: f.name, text: await f.text() })); }
      catch (err) { out.push({ name: f.name, error: err.message, problems: err.data?.problems || [err.message] }); }
    }
    host.innerHTML = out.map(resultHtml).join("");
    try { d = await de("tests"); paint(); } catch (err) { toast(err.message); }
    pageContext.changed();
  };
  $("#tp-example", view).onclick = async () => {
    try {
      const r = await de("tests/example.json");
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([r.text], { type: "application/json" }));
      a.download = r.name;
      a.click();
      setTimeout(() => URL.revokeObjectURL(a.href), 10_000);
    } catch (e) { toast(e.message); }
  };
  $(".tp-doc-fold", view).addEventListener("toggle", async (e) => {
    const host = $("#tp-doc", view);
    if (!e.target.open || host.dataset.loaded) return;
    try {
      const r = await de("tests/format.md");
      host.innerHTML = renderMarkdown(r.text);
      host.dataset.loaded = "1";
    } catch (err) { host.innerHTML = `<p class="bad-text small">${esc(err.message)}</p>`; }
  });
  paint();
  pageContext.set(() => ({ label: "Deutsch · Practice tests", thread: deThread(),
    // (the format's gist: its full text is the page's own fold, not a file the teacher may read)
    context: { page: "Deutsch hub: Practice tests, the mock exams the learner uploaded",
      format: "a test is one .json file: id, title, exam, level, parts [{id, part: lesen|sprachbausteine|hoeren|schreiben|sprechen, title, minutes, tasks}]; the page's fold \"How to make a test file\" has the full format and an example to download",
      tests: d.tests.map((t) => `${t.title} [${t.id}], ${t.exam}, ${t.level}: ${t.parts.map((p) => `${p.title} ${p.best == null ? "not tried" : pct(p.best)}`).join(", ")}`).join("\n") || "none yet",
      ...(d.broken.length ? { files_with_problems: d.broken.map((b) => `${b.file}: ${b.problems.slice(0, 5).join("; ")}`).join("\n") } : {}) },
    suggestions: ["How do I turn a telc Übungstest into a test file?", "Which part should I practise first?"] }));
}

/* ======================= one test: #/de/tests/<id> ======================= */
export async function renderTest(view, id, pointAt) {
  studyKind("browse");
  const d = await de(`tests/${id}`);
  const t = d.test;
  const attemptRow = (p) => (a) => {
    const href = CHOICE.includes(a.kind) ? `#/de/tests/${t.id}/${a.part}?attempt=${a.i}` : a.record ? `#/de/${a.kind === "schreiben" ? "write" : "speak"}/${a.record}` : "";
    // (one task of a Schreiben part of several: its own score, and the part's as it then stood, which is what passes)
    const ofTask = a.part_score != null && p.tasks[a.task] ? `${esc(p.tasks[a.task].title)} · ` : "";
    const body = `<span>${fmtDate(a.ts * 1000)}</span><span class="muted small">${ofTask}${a.total ? `${a.right} of ${a.total} · ` : ""}${pct(a.score)}${a.part_score != null ? ` · the part ${pct(a.part_score)}` : ""}${(a.part_score ?? a.score) >= PASS ? " · passed" : ""}</span>`;
    return href ? `<a class="hist-row" href="${href}">${body}</a>` : `<div class="hist-row">${body}</div>`;
  };
  const mine = d.attempts.map((a, i) => ({ ...a, i }));
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow tp-page">
    <a class="back top" href="#/de/tests">${ICONS.arrowLeft}Practice tests</a>
    <div class="page-head"><div><h1>${esc(t.title)}</h1>
      <p class="sub">${esc(t.exam)} · <a href="#/de/level/${t.level}">Prüfung ${t.level}</a>${t.source ? ` · ${esc(t.source)}` : ""}</p></div></div>
    ${t.note ? `<p class="muted small">${esc(t.note)}</p>` : ""}
    ${t.parts.map((p) => {
      const tries = mine.filter((a) => a.part === p.id).reverse();
      const n = CHOICE.includes(p.part) ? p.tasks.reduce((k, x) => k + x.questions.length, 0) : p.tasks.length;
      const each = d.tasks?.[p.id]; // (a Schreiben part of several tasks: each task's best; the part's is their mean)
      return `<section class="card"><div class="card-head"><h3>${esc(p.title)}</h3>${scoreChip(d.best[p.id])}</div>
        <p class="muted small">${KIND[p.part][0]} · ${p.prep_minutes ? `${fmtDuration(p.prep_minutes)} preparation · ` : ""}${fmtDuration(p.minutes)} · ${n} ${CHOICE.includes(p.part) ? (n === 1 ? "question" : "questions") : p.part === "sprechen" ? (n === 1 ? "Teil" : "Teile") : (n === 1 ? "task" : "tasks")}
          ${p.part === "schreiben" ? " · marked by Claude on the exam's criteria" : p.part === "sprechen" ? " · with Claude as the examiner and your partner" : ""}</p>
        ${p.part === "schreiben" && p.tasks.length > 1 ? `<p class="muted small">The part's score is the mean of its ${p.tasks.length} tasks, a task not written yet counting 0: ${p.tasks.map((x, i) => `${esc(x.title)} ${each?.[i] == null ? "not written" : pct(each[i])}`).join(", ")}.</p>` : ""}
        <div class="row-gap"><a class="btn ${tries.length ? "" : "primary"}" data-part="${esc(p.id)}" href="${partHref(t, p)}">${tries.length ? "Again" : "Start"}</a></div>
        ${tries.length ? `<div class="tp-attempts">${tries.slice(0, 8).map(attemptRow(p)).join("")}
          ${tries.length > 8 ? `<p class="muted small">${tries.length - 8} earlier.</p>` : ""}</div>` : ""}</section>`;
    }).join("")}
  </div></div>`;
  pageContext.set(() => ({ label: `Deutsch · ${t.title}`, thread: deThread(),
    context: { page: `Deutsch hub: the practice test "${t.title}" [${t.id}] (${t.exam}, ${t.level}), uploaded by the learner`,
      parts: t.parts.map((p) => `${p.title} [${p.id}], ${KIND[p.part][0]}, ${p.prep_minutes ? `${p.prep_minutes} min preparation, ` : ""}${p.minutes} min: ${d.best[p.id] == null ? "not tried" : `best ${pct(d.best[p.id])}`}`).join("\n") },
    suggestions: ["How is this exam scored?", "Which part should I do first?"] }));
  // (?part=: the teacher pointed the test at one of its parts: its Start in view and ready for the learner's own press,
  // which starts its clock; nothing starts by itself)
  const el = pointAt && [...$$(".tp-page a[data-part]", view)].find((a) => a.dataset.part === pointAt);
  if (el) {
    const box = el.closest(".scroll")?.getBoundingClientRect(), r = el.getBoundingClientRect();
    if (box && (r.top < box.top || r.top > box.bottom - 120)) el.closest(".card")?.scrollIntoView({ block: "start" }); // (once, as it opens)
    if (mayFocus()) el.focus({ preventScroll: true });
  }
}

/* ======================= a choice part: #/de/tests/<id>/<part>[?attempt=n] ======================= */
export async function renderPart(view, id, pid, q) {
  const d = await de(`tests/${id}`);
  const t = d.test, p = t.parts.find((x) => x.id === pid);
  if (!p) throw new Error("This test has no such part.");
  if (!CHOICE.includes(p.part)) return location.replace(partHref(t, p)); // (Schreiben and Sprechen have pages of their own)
  const attempt = new URLSearchParams(q || "").get("attempt");
  if (attempt !== null) return renderAttempt(view, t, p, +attempt);
  studyKind("input");
  const nums = numbering(p);
  const answers = p.tasks.map((x) => x.questions.map(() => null));
  const plays = p.tasks.map(() => 0);
  let at = 0, left = p.minutes * 60, playing = false, finished = false, run = 0, active = 0, result = null;
  // The clock is the time of day, not a count of ticks: a hidden window's timers are slowed, and a sleeping Mac's stop.
  const end = Date.now() + p.minutes * 60000;
  const timeLeft = () => Math.max(0, Math.round((end - Date.now()) / 1000));
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow exam-page tp-page">
    <a class="back top" href="#/de/tests/${t.id}">${ICONS.arrowLeft}${esc(t.title)}</a>
    <div class="page-head"><div><h1>${esc(p.title)}</h1><p class="sub"><span id="ex-pos"></span> · <span id="ex-clock"></span> · <span id="tp-count"></span></p></div></div>
    <div id="ex-task"></div>
    <div class="row-gap" id="tp-nav"><button class="btn" id="ex-back" type="button">${ICONS.arrowLeft}Back</button><span class="spacer"></span><button class="btn primary" id="ex-go" type="button"></button></div>
    <p class="muted small tp-keys-hint" id="tp-hint">${kbd("a")}–${kbd("z")} picks an answer, ${kbd("↑")} ${kbd("↓")} move between questions.</p>
  </div></div>`;
  const page = view.querySelector(".page");
  $("#ex-clock", view).textContent = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")} left`;
  let asleep = false; // (behind another of Tandem's cards: its ids are put aside, its keys are the card on stage's)
  const tick = setInterval(() => {
    if (finished || asleep) return;
    left = timeLeft();
    $("#ex-clock", view).textContent = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")} left`;
    if (!left) finish(true);
  }, 1000);
  const counted = () => { const all = answers.flat(); $("#tp-count", view).textContent = `${all.filter((x) => x !== null).length} of ${all.length} answered`; };

  /* --- Hören --- */
  const maxPlays = (x) => x.plays || 2;
  const playTask = async (x) => {
    if (playing || plays[at] >= maxPlays(x)) return;
    plays[at]++;
    playing = true;
    const me = ++run; // (a loop from a task left meanwhile stops, even if another task is playing by the time it wakes)
    busyStudying(true);
    paintPlay();
    await playLines(x.lines, () => playing && me === run);
    if (me !== run) return;
    playing = false;
    busyStudying(false);
    if (!finished) paintPlay();
  };
  const playLabel = () => `${ICONS.play}${playing ? "Playing…" : plays[at] ? "Listen again" : "Listen"}`;
  const paintPlay = () => {
    const b = $("#ex-play", view);
    if (!b) return;
    const x = p.tasks[at];
    b.disabled = playing || plays[at] >= maxPlays(x);
    b.innerHTML = playLabel();
    $("#ex-left", view).textContent = `${maxPlays(x) - plays[at]} of ${maxPlays(x)} left`;
  };

  /* --- a task --- */
  const optsOf = (x, qq) => qq.options || x.pool || [];
  const keyText = (x, qi, key) => optsOf(x, x.questions[qi]).find((o) => o.key === key)?.text;
  // With pool_once each option fits one question: the pool shows which are taken (an "x", no match, may repeat).
  const takenBy = (x, key) => x.questions.map((qq, qi) => (answers[at][qi] === key ? nums[at][qi] : null)).filter((n) => n !== null);
  const poolHtml = (x) => {
    if (!x.pool) return "";
    const cards = x.pool.some((o) => o.text.length > 70 || o.text.includes("\n"));
    return `<div class="tp-pool ${cards ? "cards" : ""}">${x.pool.map((o) => {
      const by = takenBy(x, o.key), used = x.pool_once && o.key !== "x" && by.length > 0;
      return `<div class="tp-pool-item ${used ? "used" : ""}" data-key="${o.key}"><span class="opt-key">${o.key}</span><div class="opt-text de-text">${cards ? md(o.text) : inline(o.text)}</div>
        <span class="tp-used muted small">${by.length ? `→ ${by.join(", ")}` : ""}</span></div>`;
    }).join("")}</div>`;
  };
  const gapFill = (x) => (n) => {
    const qi = nums[at].indexOf(n);
    if (qi < 0) return null;
    const g = answers[at][qi];
    return `<button class="tp-gap ${g ? "filled" : ""}" type="button" data-q="${qi}" title="Question ${n}"><b>${n}</b><span>${g ? esc(plain(keyText(x, qi, g))) : "…"}</span></button>`;
  };
  const question = (x, qq, qi) => {
    const own = !!qq.options, g = answers[at][qi];
    return `<div class="ex exam-q tp-q ${qi === active ? "tp-active" : ""}" data-q="${qi}">
      <div class="ex-prompt"><b>${nums[at][qi]}.</b><div>${inline(qq.prompt)}</div></div>
      ${qq.text ? `<div class="md-render exam-text de-text tp-qtext">${md(qq.text)}</div>` : ""}
      <div class="options single ${own ? "" : "tp-keys"}">${optsOf(x, qq).map((o) => {
        const elsewhere = !own && x.pool_once && o.key !== "x" && g !== o.key && answers[at].includes(o.key);
        return `<button class="option ${g === o.key ? "picked" : ""} ${elsewhere ? "dim" : ""}" type="button" data-key="${o.key}" ${own ? "" : `title="${esc(plain(o.text))}"`}>
          <span class="opt-key">${o.key}</span>${own ? `<span class="opt-text de-text">${inline(o.text)}</span>` : ""}</button>`;
      }).join("")}</div></div>`;
  };
  const paint = () => {
    const x = p.tasks[at], hoeren = p.part === "hoeren";
    $("#ex-pos", view).textContent = `Task ${at + 1} of ${p.tasks.length}`;
    $("#ex-task", view).innerHTML = `<section class="exam-task"><h3>${esc(x.title)}</h3><p class="small de-text">${esc(x.instructions)}</p>
      ${hoeren ? `<div class="row-gap"><button class="btn" id="ex-play" type="button">${playLabel()}</button><span class="muted small" id="ex-left"></span></div>` : ""}
      ${x.text ? `<div class="md-render exam-text de-text tp-text">${withGaps(md(x.text), gapFill(x))}</div>` : ""}
      ${poolHtml(x)}</section>
      <div class="ex-list-de">${x.questions.map((qq, qi) => question(x, qq, qi)).join("")}</div>`;
    $("#ex-back", view).disabled = at === 0;
    $("#ex-go", view).innerHTML = at === p.tasks.length - 1 ? `Finish${ICONS.check}` : `Next task${ICONS.arrowRight}`;
    if (hoeren) { $("#ex-play", view).onclick = () => playTask(x); paintPlay(); }
    counted();
  };
  // A pick repaints only what it changes (the question, the gap, the pool): the learner keeps their place on the page.
  const pick = (qi, key) => {
    const x = p.tasks[at];
    answers[at][qi] = answers[at][qi] === key ? null : key; // (picking it again takes it back)
    for (const qq of $$(".tp-q", view)) { // (each question's options: picked, and dimmed where a pool's option is taken)
      const k = +qq.dataset.q;
      $$(".option", qq).forEach((b) => {
        b.classList.toggle("picked", answers[at][k] === b.dataset.key);
        b.classList.toggle("dim", !x.questions[k].options && !!x.pool_once && b.dataset.key !== "x" && answers[at][k] !== b.dataset.key && answers[at].includes(b.dataset.key));
      });
    }
    const gap = $(`.tp-gap[data-q="${qi}"]`, view);
    if (gap) gap.outerHTML = gapFill(x)(nums[at][qi]);
    const pool = $(".tp-pool", view);
    if (pool) pool.outerHTML = poolHtml(x);
    setActive(qi, false);
    counted();
  };
  const setActive = (qi, focus) => {
    active = Math.max(0, Math.min(p.tasks[at].questions.length - 1, qi));
    $$(".tp-q", view).forEach((c) => c.classList.toggle("tp-active", +c.dataset.q === active));
    if (focus) { const c = $(`.tp-q[data-q="${active}"]`, view); ($(".option.picked", c) || $(".option", c))?.focus(); }
  };
  $("#ex-task", view).addEventListener("click", (e) => {
    if (finished) return;
    const opt = e.target.closest(".tp-q .option");
    if (opt) return pick(+opt.closest(".tp-q").dataset.q, opt.dataset.key);
    const gap = e.target.closest(".tp-gap[data-q]");
    if (gap) setActive(+gap.dataset.q, true); // (a gap goes to its question)
  });
  $("#ex-task", view).addEventListener("focusin", (e) => { const c = e.target.closest(".tp-q"); if (c && !finished) setActive(+c.dataset.q, false); });
  const onKey = (e) => {
    if (finished || e.metaKey || e.ctrlKey || e.altKey || document.querySelector("#modal-root > *")) return;
    if (e.target.closest?.("input, textarea, select, [contenteditable]")) return; // (typing to the tutor)
    const x = p.tasks[at];
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); return setActive(active + (e.key === "ArrowDown" ? 1 : -1), true); }
    if (!/^[a-z]$/i.test(e.key)) return;
    const key = e.key.toLowerCase();
    if (!optsOf(x, x.questions[active]).some((o) => o.key === key)) return;
    e.preventDefault();
    pick(active, key);
    if (answers[at][active] && active < x.questions.length - 1) setActive(active + 1, true);
  };
  window.addEventListener("keydown", onKey);

  const leaveTask = () => { playing = false; stopSpeaking(); active = 0; };
  $("#ex-back", view).onclick = () => { leaveTask(); at--; paint(); page.scrollTop = 0; };
  $("#ex-go", view).onclick = () => { if (at === p.tasks.length - 1) return finish(false); leaveTask(); at++; paint(); page.scrollTop = 0; };

  const finish = async (timeUp) => {
    if (finished) return;
    const empty = answers.flat().filter((x) => x === null).length;
    if (!timeUp && empty && !await confirmDialog({ title: "Finish this part?", ok: "Finish",
      body: `${empty} question${empty === 1 ? " has" : "s have"} no answer yet. Unanswered questions count as wrong.` })) return;
    if (finished) return; // (the time ran out while they were deciding)
    finished = true;
    left = timeLeft(); // (the time taken is up to now, not to the last tick)
    clearInterval(tick);
    leaveTask();
    busyStudying(false);
    $("#tp-nav", view).hidden = true;
    $("#tp-hint", view).hidden = true;
    $("#ex-pos", view).textContent = timeUp ? "Time's up" : "Finished";
    $("#ex-clock", view).textContent = fmtDuration(Math.max(1, Math.round((p.minutes * 60 - left) / 60)));
    const send = async () => {
      $("#ex-task", view).innerHTML = `<section class="card"><p class="muted"><span class="spark spin">${ICONS.spark}</span> Marking…</p></section>`;
      try {
        result = await de(`tests/${t.id}/${p.id}/result`, { answers, secs: p.minutes * 60 - left });
        refreshBadges();
        $("#ex-task", view).innerHTML = reviewHtml(t, p, nums, result, { parts: result.parts });
        wireAgain(view, t, p);
      } catch (e) {
        $("#ex-task", view).innerHTML = `<section class="card"><p class="bad-text">Your answers couldn't be marked: ${esc(e.message)}</p>
          <div class="row-gap"><button class="btn primary" id="tp-retry" type="button">Try again</button></div></section>`;
        $("#tp-retry", view).onclick = send;
      }
      pageContext.changed();
      page.scrollTop = 0;
    };
    await send();
  };
  paint();
  // While the part runs the tutor stays out of it: it knows it's an exam, and has no text or key to give.
  pageContext.set(() => ({ label: `Deutsch · ${t.title}`, thread: deThread(), examMode: !finished,
    context: { page: `Deutsch hub: practice test "${t.title}" (${t.exam}, ${t.level}), part "${p.title}" (${KIND[p.part][0]})${finished ? ", finished" : ", in progress: no help with the answers"}`,
      ...(finished && result ? { result: `${result.right} of ${result.total} right (${pct(result.score)})`, missed: missedText(p, nums, result) } : {}) },
    suggestions: finished ? ["Why did I get the ones I missed wrong?", "How do I do better in this part?"] : [] }));
  return { unmount() { finished = true; clearInterval(tick); playing = false; stopSpeaking(); busyStudying(false); window.removeEventListener("keydown", onKey); },
    // (Tandem: behind another card, or with the panel closed, the part sleeps with its answers; its audio stops, its
    // keys are let go, and its clock, the time of day, is said again when it comes back)
    park() { asleep = true; playing = false; run++; stopSpeaking(); busyStudying(false); window.removeEventListener("keydown", onKey); return true; },
    unpark() { asleep = false; window.addEventListener("keydown", onKey); if (!finished) paintPlay(); } };
}

/** The exam's own numbers (n), and a running count for questions without one. */
function numbering(p) {
  let k = 0;
  return p.tasks.map((x) => x.questions.map((qq) => (++k, qq.n ?? k)));
}

/** What the tutor sees of a marked part: each question missed, with the answer given, the key and why. */
function missedText(p, nums, r) {
  return r.review.flatMap((rt, ti) => rt.questions.map((x, qi) => (x.ok ? null
    : `${nums[ti][qi]}. ${plain(p.tasks[ti].questions[qi].prompt)}: ${x.given ? `answered ${x.given} (${plain(x.given_text)})` : "no answer"}, right ${x.answer} (${plain(x.answer_text)}). ${x.explain}`))
    .filter(Boolean)).join("\n").slice(0, 3000) || "none missed";
}

/** A marked part: the score, then each task with every question's answer, the right one and why. */
function reviewHtml(t, p, nums, r, { parts } = {}) {
  const passed = r.score >= PASS;
  return `<section class="card check-result ${passed ? "pass" : ""}"><div class="big-score">${pct(r.score)}</div>
      <h2>${passed ? "Bestanden!" : "Not yet: 60% to pass."}</h2>
      <p>${r.right} of ${r.total} right.${parts ? ` ${parts.done} of ${parts.total} parts of the Prüfung ${t.level} passed.` : ""}</p>
      <div class="row-gap"><a class="btn primary" href="#/de/tests/${t.id}">${ICONS.arrowLeft}Back to the test</a><button class="btn" type="button" id="tp-again">${ICONS.restart}Try again</button></div></section>
    ${r.review.map((rt, ti) => {
      const x = p.tasks[ti], text = x.text ? md(x.text) : "";
      const gap = (n) => {
        const qi = nums[ti].indexOf(n), row = rt.questions[qi];
        return row ? `<span class="tp-gap ${row.ok ? "ok" : "bad"}" title="${row.ok ? "Right" : `You: ${esc(row.given ? plain(row.given_text) : "no answer")}`}"><b>${n}</b><span>${esc(plain(row.answer_text))}</span></span>` : null;
      };
      return `<details class="card fold"><summary><span class="fold-title">${esc(rt.title)}</span><span class="muted small">${rt.right} of ${rt.questions.length}</span><span class="fold-mark">${ICONS.chevron || ""}</span></summary><div class="fold-body">
        ${/<strong>\(\d/.test(text) ? `<div class="md-render exam-text de-text tp-text">${withGaps(text, gap)}</div>` : ""}
        ${rt.questions.map((row, qi) => `<div class="exam-review ${row.ok ? "ok" : "bad"}"><span class="rv-mark" title="${row.ok ? "Right" : "Wrong"}">${row.ok ? ICONS.check : ICONS.x}</span><b>${nums[ti][qi]}. ${inline(x.questions[qi].prompt)}</b>
          <div class="small">${row.given === null ? "No answer. " : row.ok ? "" : `You: <b>${row.given}</b> ${esc(plain(row.given_text))}. `}Right: <b>${row.answer}</b> ${esc(plain(row.answer_text))}</div>
          <div class="muted small">${inline(row.explain)}</div>
          ${row.key_source === "solved" ? `<div class="muted small">This key was worked out from the text, not the publisher's.</div>` : ""}</div>`).join("")}
        ${x.lines ? `<div class="exam-transcript"><div class="eyebrow">Transcript</div>${x.lines.map((l) => `<p class="de-text small">${l.who ? `<b>${esc(l.who)}:</b> ` : ""}${esc(l.de)}</p>`).join("")}</div>` : ""}
      </div></details>`;
    }).join("")}`;
}

// (Try again is the same address as the part: the router renders it again only through go.)
const wireAgain = (view, t, p) => { const b = $("#tp-again", view); if (b) b.onclick = () => go(`#/de/tests/${t.id}/${p.id}`); };

/** A past attempt, marked again against the test as it is now. */
async function renderAttempt(view, t, p, n) {
  studyKind("browse");
  const r = await de(`tests/${t.id}/${p.id}/attempts/${n}`);
  const nums = numbering(p);
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow exam-page tp-page">
    <a class="back top" href="#/de/tests/${t.id}">${ICONS.arrowLeft}${esc(t.title)}</a>
    <div class="page-head"><div><h1>${esc(p.title)}</h1><p class="sub">${fmtDate(r.attempt.ts * 1000)}${r.attempt.secs ? ` · ${fmtDuration(Math.max(1, Math.round(r.attempt.secs / 60)))}` : ""}</p></div></div>
    <div id="ex-task">${reviewHtml(t, p, nums, r)}</div></div></div>`;
  wireAgain(view, t, p);
  pageContext.set(() => ({ label: `Deutsch · ${t.title}`, thread: deThread(),
    context: { page: `Deutsch hub: a past attempt at the practice test "${t.title}", part "${p.title}"`, result: `${r.right} of ${r.total} right (${pct(r.score)})`, missed: missedText(p, nums, r) },
    suggestions: ["Why did I get the ones I missed wrong?", "How do I do better in this part?"] }));
}
