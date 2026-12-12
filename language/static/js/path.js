// Deutsch · Course: the five levels and their 64 units, in order, with where you are.
import { $, esc, ICONS, pageContext, ring, refreshBadges, store, renderMarkdown, mayFocus } from "/js/core.js";
import { de, STEP, LEVEL_NAME, studyKind, exercise, answersFor, deThread, ownKey, CORE_EXERCISES, fold, fmtDuration, pastResult, pageSecs } from "./common.js";

const CAN = {
  A1: "Introduce yourself, shop, order, ask the way, talk about your day and family in simple sentences.",
  A2: "Talk about your past, work, home and plans; handle errands, appointments and simple e-mails.",
  B1: "Travel and work in German, tell a story, give and justify an opinion, write a personal or semi-formal e-mail.",
  B2: "Discuss abstract topics fluently with native speakers, follow the news, write a clear argued text: the B2 exam.",
  C1: "Use German flexibly at work and university: follow lectures and complex texts, present and debate with nuance, write well-structured texts: the C1 exam.",
};

// Goethe's free official Modellsatz for each level (candidate sheets, answer keys, Hören transcripts).
const MODELLSATZ = {
  A1: "https://www.goethe.de/pro/relaunch/prf/materialien/A1_sd1/sd_1_modellsatz.pdf",
  A2: "https://www.goethe.de/pro/relaunch/prf/materialien/A2/A2_Modellsatz_Erwachsene.pdf",
  B1: "https://www.goethe.de/pro/relaunch/prf/materialien/B1/b1_modellsatz_erwachsene.pdf",
  B2: "https://www.goethe.de/pro/relaunch/prf/materialien/B2/b2_modellsatz_erwachsene.pdf",
  C1: "https://www.goethe.de/pro/relaunch/prf/materialien/C1_modular/c1-modular_modellsatz.pdf",
};

export async function render(view) {
  studyKind("browse"); // (the course map: looking, not learning)
  const [s, bank] = await Promise.all([de("syllabus"), de("wordbank").catch(() => ({ levels: [] }))]);
  const byLevel = Object.groupBy ? Object.groupBy(s.units, (u) => u.level) : s.units.reduce((a, u) => ((a[u.level] ||= []).push(u), a), {});
  // One level at a time: the current unit's, or the one they picked (until the current unit moves to another level).
  const here = s.units.find((u) => u.id === s.current)?.level || s.levels[0].id;
  const saved = store.get(ownKey("course.level"), null);
  let shown = saved?.at === here && s.levels.some((L) => L.id === saved.pick) ? saved.pick : here;
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner">
    <div class="page-head"><div><h1>Course</h1>
      <p class="sub">${s.units.length} units. A unit is clear when each of its skills reaches its bar; know one already? Test out of it.
        Know some German already? <a href="#/de/placement">Find my level</a>: a short test that puts you at the right unit.</p></div>
      <span class="level-pick"><select id="level-pick" title="Level" aria-label="Level">${s.levels.map((L) =>
        `<option value="${L.id}">${L.id} · ${LEVEL_NAME[L.id]}</option>`).join("")}</select></span></div>
    <div id="level-view"></div>
  </div></div>`;
  const paint = () => {
    $("#level-pick", view).value = shown;
    $("#level-view", view).innerHTML = s.levels.filter((L) => L.id === shown).map((L) => {
      const units = byLevel[L.id] || [];
      const done = units.filter((u) => u.clear).length;
      return `<section class="level-block">
        <div class="level-title"><span class="level-badge lv-${L.id}">${L.id}</span>
          <div><h2>${LEVEL_NAME[L.id]}</h2><p class="muted small">${CAN[L.id]}</p></div>
          <span class="level-meta muted small">${done}/${units.length} units clear · ~${fmtDuration(L.hours * 60)} · ~${L.words_target.toLocaleString("en")} words</span></div>
        <div class="unit-grid">${units.map((u) => card(u, s.current) + (s.mix_after.includes(u.id) ? mixCard(u, s.mixes[u.id]) : "")).join("")}
          <a class="unit-card level-test ${s.levels_passed[L.id]?.complete ? "mastered" : ""}" href="#/de/level/${L.id}">
            <div class="week-top"><span class="week-n">End of ${L.id}</span>${s.levels_passed[L.id]?.complete ? `<span class="chip ok">${ICONS.check}passed</span>` : s.levels_passed[L.id]?.done ? `<span class="chip">${s.levels_passed[L.id].done} of ${s.levels_passed[L.id].total}</span>` : ""}</div>
            <span class="week-title">Prüfung ${L.id}</span><span class="muted small">Written, Lesen, Hören, Sprechen, Schreiben.</span></a>
          ${((b) => b ? `<a class="unit-card" href="#/de/words/${L.id}">
            <div class="week-top"><span class="week-n">More words</span>${b.known >= b.n ? `<span class="chip ok">${ICONS.check}learned</span>` : b.known ? ring(b.known / b.n, 22, 3) : ""}</div>
            <span class="week-title">Word bank ${L.id}</span><span class="muted small">${b.n.toLocaleString("en")} more words in ${b.packs.length} themed packs. ${b.known} learned.</span></a>` : "")(bank.levels.find((x) => x.id === L.id))}</div>
      </section>`;
    }).join("");
  };
  paint();
  $("#level-pick", view).onchange = (e) => {
    shown = e.target.value;
    store.set(ownKey("course.level"), { pick: shown, at: here });
    paint();
    view.querySelector(".page.scroll")?.scrollTo({ top: 0 });
  };
  view.querySelector(".unit-card.current")?.scrollIntoView({ block: "center" });
  pageContext.set(() => ({ label: "Deutsch · Course", thread: deThread(),
    context: { page: "Deutsch hub: the course map (all units)", current: s.current,
      clear: s.units.filter((u) => u.clear).map((u) => u.id).join(", ") || "none yet",
      started_not_clear: s.units.filter((u) => u.started && !u.clear).map((u) => `${u.id} (${Object.entries(u.skills || {}).filter(([, v]) => !v.ok).map(([k]) => k).join(", ")} to do)`).join("; ") || "none" },
    suggestions: ["How long will it take me to reach C1?", "What's in A2 that isn't in A1?", "How should I use this course each day?"] }));
}

function mixCard(u, rec) {
  return `<a class="unit-card ${rec?.best >= 0.8 ? "mastered" : ""}" href="#/de/mix/${u.id}">
    <div class="week-top"><span class="week-n">Mixed review</span>${rec?.best ? `<span class="chip ${rec.best >= 0.8 ? "ok" : ""}">${Math.round(rec.best * 100)}%</span>` : ""}</div>
    <span class="week-title">Up to Unit ${u.n}</span><span class="muted small">12 from the last four units.</span></a>`;
}

const SKILL_WORD = { words: "words", grammar: "grammar", read: "reading", speak: "speaking", write: "writing", check: "the Check" };

function card(u, current) {
  if (!u.available) return `<div class="unit-card soon"><div class="week-top"><span class="week-n">Unit ${u.n}</span></div>
    <span class="week-title">${esc(u.title)}</span><span class="muted small">${esc(u.title_en)} · being written</span></div>`;
  const sk = Object.values(u.skills || {}), ok = sk.filter((x) => x.ok).length;
  const todo = Object.entries(u.skills || {}).filter(([, v]) => !v.ok).map(([k]) => SKILL_WORD[k]);
  const mark = u.clear ? `<span class="chip ok" title="${u.tested_out ? "Tested out" : u.clear_kept ? "Its Check was passed before units were measured as clear: it stays clear" : "Every skill at its bar"}">${ICONS.check}${u.tested_out ? "Tested out" : "Clear"}</span>`
    : u.started ? `<span class="unit-started">${u.mastered ? `<span class="unit-checked small" title="Check passed${u.best ? `, best ${Math.round(u.best * 100)}%` : ""}">${ICONS.check}Check</span>` : ""}<span title="${esc(`Started: ${ok} of ${sk.length} skills at their bar${todo.length ? `; still to do: ${todo.join(", ")}` : ""}`)}">${ring(sk.length ? ok / sk.length : u.progress, 22, 3)}</span></span>` : "";
  // (Teacher mode, only once used: a unit done with the teacher is marked quietly beside its state)
  const taught = u.teacher?.done_at ? `<span class="unit-taught" title="${esc(`Completed with your teacher on ${new Date(u.teacher.done_at * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}`)}">${ICONS.users}</span>` : "";
  return `<a class="unit-card ${u.id === current ? "current" : ""} ${u.clear ? "mastered" : ""}" href="#/de/unit/${u.id}">
    <div class="week-top"><span class="week-n">Unit ${u.n}</span>${taught ? `<span class="unit-started">${taught}${mark}</span>` : mark}</div>
    <span class="week-title">${esc(u.title)}</span>
    <span class="muted small">${esc(u.title_en)}</span>
    <span class="unit-gram small">${u.grammar.map((g) => esc(g.split(":")[0])).join(" · ")}</span>
    ${u.started && !u.clear && todo.length ? `<span class="unit-todo small">${esc(todo.length > 2 ? `${todo.length} skills to do` : `${todo.join(" and ")} to do`).replace(/^./, (c) => c.toUpperCase())}</span>` : ""}
    <span class="week-parts">${u.steps.map((k) => `<span class="${u.done.includes(k) ? "full" : ""}" title="${STEP[k][0]}">${STEP[k][0]}</span>`).join("")}</span>
  </a>`;
}

/* ----- the level test: 40 written items across the level, then the exam simulations ----- */
export async function renderLevelTest(view, L, tryAt, pointAt) {
  studyKind("study");
  const d = await de("level/" + L);
  const parts = d.parts;
  let note = ""; // (what the teacher reads once a test is over: its result, not "may be taking the test")
  const part = (k) => (parts.scores[k] ? `<span class="chip ${parts.ok[k] || (k === "sprachbausteine" && parts.scores[k] >= 0.6) ? "ok" : ""}">${parts.ok[k] ? ICONS.check : ""}${Math.round(parts.scores[k] * 100)}%</span>` : "");
  // A topic cheat sheet for this level's part (its phrases, to prepare with), linked after the part's line.
  const sheetFor = (k) => { const sh = (d.sheets || []).find((x) => x.part === k); return sh ? ` Phrases to prepare: <a href="#/de/grammar/sheets/${esc(sh.id)}">${esc(sh.title)}</a>.` : ""; };
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow">
    <a class="back top" href="#/de/path">${ICONS.arrowLeft}Course</a>
    <div class="page-head"><div><h1>Prüfung ${L}</h1>
      <p class="sub">${d.clear} of ${d.units.length} units clear · ${parts.complete ? "<b>Passed</b>" : `${parts.done} of ${parts.total} parts passed`}</p></div></div>
    ${d.guide ? fold("How this exam works",`<div class="md-render">${renderMarkdown(d.guide)}</div>`) : ""}
    ${(() => { // (Tandem's receipt of the written test opens its result, ?try=<when>: shown above its start)
      const t = tryAt && (d.result?.tries || []).find((x) => Math.floor(x.ts) === +tryAt);
      if (t) note = `The learner is looking at the result of a written test they took earlier: ${Math.round(t.score * 100)}%${t.missed?.length ? `; points it missed: ${t.missed.join(", ")}` : ""}.`;
      return t ? pastResult({ score: t.score, ts: t.ts, missed: t.missed, head: { pass: t.score >= 0.75, text: t.score >= 0.75 ? `${L} bestanden!` : "Not yet: 75% to pass.", what: `Written test ${L}` } }) : "";
    })()}
    <section class="card" id="lt-intro"><div class="card-head"><h3>Written</h3>${part("written")}</div>
      <p class="muted small">40 questions from the whole level, typed in German. 75% passes.</p>
      <div class="row-gap"><button class="btn primary" id="lt-start">Start</button></div></section>
    <div id="lt-host"></div>
    ${["lesen", "hoeren"].map((k) => `<section class="card"><div class="card-head"><h3>${k === "lesen" ? "Lesen" : "Hören"}</h3>${part(k)}</div>
      <p class="muted small">In the exam's formats, timed. 60% passes.</p>
      <div class="row-gap">${d.exams.filter((x) => x.part === k).map((x) => `<a class="btn" href="#/de/level/${L}/exam/${x.id}">${esc(x.title)} · ${fmtDuration(x.minutes)}</a>`).join("") || `<span class="muted small">Coming soon.</span>`}</div></section>`).join("")}
    ${d.exams.some((x) => x.part === "sprachbausteine") ? `<section class="card"><div class="card-head"><h3>Sprachbausteine</h3>${part("sprachbausteine")}</div>
      <p class="muted small">Extra practice for telc only: grammar and words in a text.</p>
      <div class="row-gap">${d.exams.filter((x) => x.part === "sprachbausteine").map((x) => `<a class="btn" href="#/de/level/${L}/exam/${x.id}">${esc(x.title)} · ${fmtDuration(x.minutes)}</a>`).join("")}</div></section>` : ""}
    <section class="card"><div class="card-head"><h3>Sprechen</h3>${part("sprechen")}</div>
      <p class="muted small">With Claude as the examiner and your partner.${sheetFor("sprechen")}</p>
      <a class="btn" id="lt-sprechen" href="#/de/speak?mode=exam&level=${L}">Start the speaking exam</a></section>
    <section class="card"><div class="card-head"><h3>Schreiben</h3>${part("schreiben")}</div>
      <p class="muted small">The exam's writing tasks, scored on its criteria.${sheetFor("schreiben")}</p>
      <a class="btn" id="lt-schreiben" href="#/de/write?level=${L}">Choose an exam task</a></section>
    <section class="card"><div class="card-head"><h3>Practice tests</h3>${d.tests?.length ? `<a class="muted small" href="#/de/tests">All tests</a>` : ""}</div>
      ${d.tests?.length ? `<div class="task-list">${d.tests.map((t) => {
        const passed = t.parts.filter((p) => p.best >= 0.6).length;
        return `<a class="task-row" href="#/de/tests/${t.id}"><span class="chip">${esc(t.exam)}</span><span>${esc(t.title)}</span>
          <span class="muted small">${passed ? `${passed} of ${t.parts.length} parts passed` : `${t.parts.length} part${t.parts.length === 1 ? "" : "s"}`}</span></a>`;
      }).join("")}</div>` : `<p class="muted small">Mock exams you upload as files, such as a telc Deutsch ${L} Übungstest: each part timed and marked like the exam, and counted here.</p>`}
      <div class="row-gap"><a class="btn" href="#/de/tests">${ICONS.plus}Upload a test</a></div></section>
    <p class="muted small">Practice in the exam's style, not official papers. <a href="${MODELLSATZ[L]}" target="_blank" rel="noopener">Goethe's own model paper ${ICONS.external}</a></p>
  </div></div>`;
  let ended = false; // (the test's result is on the page, being read)
  let live = null; // (the written test under way: its answers so far)
  $("#lt-start").onclick = () => {
    $("#lt-intro").hidden = true;
    $(".past-result", view)?.remove();
    const pick = (arr, n) => [...arr].sort(() => Math.random() - 0.5).slice(0, n);
    // Held out where it can be: exercises past each point's step, then the rest. Words from the units and the word bank.
    const fromUnits = (rest) => d.units.flatMap((u) => u.grammar.flatMap((g) => (rest ? g.exercises.slice(CORE_EXERCISES) : g.exercises.slice(0, CORE_EXERCISES)).map((ex) => ({ ex, topic: g.title }))));
    const held = pick(fromUnits(true), 28);
    const gram = [...held, ...pick(fromUnits(false), 28 - held.length)];
    const words = [...pick(d.units.flatMap((u) => u.words.filter((w) => w.pos !== "num")), 7), ...pick(d.bank.filter((w) => w.pos !== "num"), d.bank.length ? 5 : 0)].map((w) => ({ ex: { type: "translate", prompt: w.en + (w.pos === "noun" ? " (with article)" : ""), answers: answersFor(w.de) }, topic: "Wortschatz" }));
    const items = [...gram, ...words].sort(() => Math.random() - 0.5);
    const results = new Array(items.length).fill(null);
    live = results;
    const host = $("#lt-host");
    const from = pageSecs(host); // (its active time, from Start to Finish: the report says it)
    host.innerHTML = `<div class="check-list"></div><div class="row-gap step-end"><span class="muted small" id="lt-count">0 / ${items.length}</span><span class="spacer"></span><button class="btn primary" id="lt-finish" disabled>Finish</button></div>`;
    items.forEach((it, i) => {
      const h = document.createElement("div"); $(".check-list", host).appendChild(h);
      exercise(h, { ...it.ex, explain: undefined }, { n: i + 1, seed: i + 9, topic: it.topic, onResult: (res) => {
        if (results[i] && !res.judged) return;
        results[i] = res;
        const n = results.filter(Boolean).length;
        $("#lt-count", view).textContent = `${n} / ${items.length}`;
        $("#lt-finish", view).disabled = n < items.length;
        pageContext.changed();
      } });
    });
    pageContext.changed();
    $("#lt-finish").onclick = async () => {
      const right = results.filter((x) => x?.ok).length, score = right / items.length;
      const missed = [...new Set(results.map((x, i) => (!x?.ok ? items[i].topic : null)).filter(Boolean))];
      // (each answer it got wrong, what was asked, what they wrote and the key, for Tandem's teacher: get_result level:)
      const wrong = results.map((x, i) => (x?.ok ? null : { item: x?.item || items[i].ex.prompt || (items[i].ex.words || []).join(" / "), answer: x?.answer ?? "", expected: x?.expected ?? (items[i].ex.answers || [])[0] ?? "", topic: items[i].topic })).filter(Boolean);
      const res = await de(`level/${L}/test`, { score, missed_topics: missed, right, n: items.length, wrong, secs: Math.round(pageSecs(host) - from) });
      ended = true;
      view.querySelector(".page").scrollTop = 0;
      host.innerHTML = `<section class="card check-result ${res.passed ? "pass" : ""}"><div class="big-score">${Math.round(score * 100)}%</div>
        <h2>${res.passed ? `${L} bestanden!` : "Not yet: 75% to pass."}</h2><p>${right} of ${items.length} right.${missed.length ? ` To revise: <b>${missed.slice(0, 8).map(esc).join(", ")}</b>.` : ""}</p>
        ${res.back?.length ? `<p class="muted small">Back in your reviews, as you missed them here after they had left Review as known for good: <span class="de-text">${res.back.map(esc).join(", ")}</span>.</p>` : ""}</section>`;
      note = `The learner finished the written test: ${Math.round(score * 100)}%, ${right} of ${items.length} right, ${res.passed ? "passed" : "not passed"}${missed.length ? `; points it missed: ${missed.slice(0, 8).join(", ")}` : ""}.`;
      refreshBadges();
      pageContext.changed();
    };
  };
  // What the teacher reads: where the Prüfung stands, part by part, and the part the page was pointed at; the written test
  // only while it runs (how far, never its answers) or once it is over (its result). Its sets and the practice tests, with
  // their ids, are look_up pruefung's (R45: no catalog with every message).
  const pc = (x) => `${Math.round((x || 0) * 100)}%`;
  const partState = (k) => (parts.scores[k] == null ? "not tried" : `best ${pc(parts.scores[k])}${parts.ok[k] ? ", passed" : ""}`);
  const nSets = (k) => d.exams.filter((x) => x.part === k).length;
  const sets = (k) => `${nSets(k)} set${nSets(k) === 1 ? "" : "s"}`;
  const pointed = pointAt && (["written", "sprechen", "schreiben"].includes(pointAt) ? pointAt : d.exams.find((x) => x.id === pointAt)?.title);
  const pruefung = `${d.clear} of ${d.units.length} units clear; ${parts.done} of ${parts.total} parts passed (written 75%, the others 60%): `
    + `written ${partState("written")}; Lesen ${partState("lesen")} (${sets("lesen")}); Hören ${partState("hoeren")} (${sets("hoeren")}); `
    + `${nSets("sprachbausteine") ? `Sprachbausteine, extra ${partState("sprachbausteine")} (${sets("sprachbausteine")}); ` : ""}`
    + `Sprechen ${partState("sprechen")}; Schreiben ${partState("schreiben")}; ${d.tests?.length || 0} practice tests at ${L}`
    + `${pointed ? `; the page is at ${pointed}` : ""} (sets and tests with their ids: look_up pruefung)`;
  const taking = () => `The learner is taking the written test: ${live ? live.filter(Boolean).length : 0} of ${live?.length || 40} answered. No answers or hints on its questions.`;
  pageContext.set(() => ({ label: `Deutsch · Prüfung ${L}`, thread: deThread(), examMode: !!$("#lt-host .check-list"), context: { page: `Deutsch hub: the ${L} Prüfung`,
    ...($("#lt-host .check-list") ? { note: taking() } : { pruefung, ...(note ? { note } : {}) }) } }));
  // (?part=: the teacher pointed the page at one of its parts, tandem_know's pruefung: that part's start in view and ready
  // for the learner's own press; nothing starts by itself)
  const at = pointAt === "written" ? "#lt-start" : pointAt === "sprechen" ? "#lt-sprechen" : pointAt === "schreiben" ? "#lt-schreiben"
    : pointAt && d.exams.some((x) => x.id === pointAt) ? `a[href="#/de/level/${L}/exam/${pointAt}"]` : null;
  const el = at && $(at, view);
  if (el) {
    const box = el.closest(".scroll")?.getBoundingClientRect(), r = el.getBoundingClientRect();
    if (box && (r.top < box.top || r.top > box.bottom - 120)) el.closest(".card")?.scrollIntoView({ block: "start" }); // (once, as it opens)
    if (mayFocus()) el.focus({ preventScroll: true });
  }
  // (Tandem: behind another card, or with the panel closed, a test under way sleeps with its answers: nothing of it runs;
  // its result being read keeps the stage, teacher-mode.js openInPanel)
  return { park: () => true, reading: () => ended };
}
