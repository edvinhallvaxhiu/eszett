// Deutsch · Find my level: a short placement test for someone who knows some German, from the units' own items and no
// Claude call (deutsch.py placement_items). Level by level from A1, 12 questions a level, nothing marked until the end;
// a level passes at 75% and the first one not passed ends it. The result proposes a unit (placement_result) and moves
// the course there only on their yes (placement/accept): nothing is learnt, seeded or passed by it (DESIGN §3).
import { $, $$, esc, ICONS, pageContext, refreshBadges, toast } from "/js/core.js";
import { de, studyKind, deThread, exercise, answersFor, LEVEL_NAME, pageSecs, fmtDate, fold } from "./common.js";

const pc = (x) => `${Math.round((x || 0) * 100)}%`;
const unitName = (m) => `${m.level}, Unit ${m.n}: ${esc(m.title)}`;

export async function render(view) {
  studyKind("study");
  const d = await de("placement");
  const answers = {}, done = []; // (each level taken: [[unit, ok], …] for the server; {L, right, n, wrong} for the page)
  let live = null; // (the level under way: {L, items, results})
  let ended = false, note = "";
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow">
    <a class="back top" href="#/de/path">${ICONS.arrowLeft}Course</a>
    <div class="page-head"><div><h1>Find my level</h1>
      <p class="sub">Know some German already? A short test puts you at the right unit, so you don't start at A1, Unit 1.</p></div></div>
    <section class="card" id="pl-intro">
      <p>${d.items} questions a level, from A1 up: the units' own grammar exercises and words, typed in German. A level passes at ${pc(d.pass)}; the test goes on to the next one and stops at the first level you don't pass. Then it proposes a unit to start at, and asks you before anything changes.</p>
      <p class="muted small">No answers are shown until the end. A question you don't know: leave it blank, it counts as not known. Nothing is marked as learnt and no Check is passed: the units before stay open, and Test out is there for any you know.</p>
      ${d.last ? `<p class="muted small">Last taken on ${fmtDate(d.last.ts * 1000)}: ${d.last.level ? `${d.last.level} reached` : "A1 not passed"}, start proposed at ${unitName(d.last.meta)}${d.placed?.unit === d.last.unit && d.placed.ts >= d.last.ts ? " (you started there)" : d.last.open ? "; your course hasn't moved there" : ""}.</p>` : ""}
      <div class="row-gap" id="pl-last-ask"><button class="btn primary" id="pl-start">${d.last ? "Take it again" : "Start with A1"}</button>${d.last?.open ? `<button class="btn" id="pl-last-yes">Start there now</button>` : ""}</div></section>
    <p class="muted small" id="pl-so-far" hidden></p>
    <div id="pl-host"></div>
  </div></div>`;
  const host = $("#pl-host", view);
  let from = 0; // (its active time, from Start to the result: the teacher's report says it)
  const top = () => { const p = view.querySelector(".page"); if (p) p.scrollTop = 0; };
  // (their yes: the course's current unit moves to the unit proposed, the server's own check of it; -> whether it moved)
  const accept = async (btn, uid) => {
    btn.disabled = true;
    try { await de("placement/accept", { unit: uid }); } catch (err) { btn.disabled = false; toast(err.message); return false; }
    refreshBadges();
    return true;
  };

  const runLevel = async (L) => {
    const { items } = await de("placement/" + L);
    const its = items.map((it) => (it.word ? { ...it, ex: { type: "translate", prompt: `${it.word.en}${it.word.pos === "noun" ? " (with article)" : ""}`, answers: answersFor(it.word.de) } } : it));
    const results = new Array(its.length).fill(null);
    live = { L, items: its, results };
    host.innerHTML = `<div class="card-head"><h3><span class="level-badge lv-${L}">${L}</span> ${LEVEL_NAME[L]}</h3><span class="muted small">Level ${d.levels.indexOf(L) + 1} of ${d.levels.length}</span></div>
      <div class="check-list"></div>
      <div class="row-gap step-end"><span class="muted small" id="pl-count"></span><span class="spacer"></span><button class="btn primary" id="pl-next">Done with ${L}</button></div>`;
    const count = () => {
      const n = results.filter(Boolean).length;
      $("#pl-count", host).textContent = `${n} of ${its.length} answered${n < its.length ? "; one left blank counts as not known" : ""}`;
    };
    const boxes = its.map((it, i) => {
      const h = document.createElement("div"); $(".check-list", host).appendChild(h);
      return { h, ex: exercise(h, it.ex, { n: i + 1, seed: i + 5, topic: it.topic, blind: true, onResult: (r) => { results[i] = r; count(); pageContext.changed(); } }) };
    });
    count();
    top();
    pageContext.changed();
    $("#pl-next", host).onclick = (e) => {
      const btn = e.currentTarget;
      btn.disabled = true;
      // (an answer typed but never checked is marked now, as given: only one left empty counts as not known)
      boxes.forEach(({ h, ex }, i) => { if (!results[i] && ($$(".gap-in, .free-in", h).some((x) => x.value.trim()) || $(".order-built .tok", h))) ex.check(); });
      const right = results.filter((r) => r?.ok).length;
      answers[L] = its.map((it, i) => [it.unit, !!results[i]?.ok]);
      done.push({ L, right, n: its.length, wrong: its.map((it, i) => (results[i]?.ok ? null : { asked: it.ex.prompt || (it.ex.words || []).join(" / "), answer: results[i]?.answer ?? "", key: it.ex.type === "choice" ? it.ex.options[it.ex.answer] : (it.ex.answers || [])[0] ?? "" })).filter(Boolean) });
      const so = $("#pl-so-far", view);
      so.hidden = false;
      so.innerHTML = done.map((x) => `${x.L}: ${x.right} of ${x.n}${x.right / x.n >= d.pass ? ` ${ICONS.check}` : ""}`).join(" · ");
      const next = d.levels[d.levels.indexOf(L) + 1];
      live = null;
      if (right / its.length >= d.pass && next) return runLevel(next).catch((err) => { // (this level stays, to press again)
        done.pop(); delete answers[L]; live = { L, items: its, results }; btn.disabled = false; toast(err.message);
      });
      finish();
    };
  };

  const finish = async () => {
    host.innerHTML = `<p class="muted small">Working out where to start…</p>`;
    let r;
    try {
      r = await de("placement", { answers, secs: Math.round(pageSecs(host) - from) });
    } catch (e) {
      host.innerHTML = `<p class="muted small">Couldn't save the result: ${esc(e.message)}</p><div class="row-gap"><button class="btn primary" id="pl-retry">Try again</button></div>`;
      $("#pl-retry", host).onclick = finish;
      return;
    }
    ended = true;
    $("#pl-so-far", view).hidden = true;
    const m = r.meta, lines = done.map((x) => `${x.L} ${x.right} of ${x.n}`).join(", ");
    const said = !r.level ? `A1 wasn't passed (${lines}; ${pc(d.pass)} passes a level).`
      : !r.stop ? `You passed every level the test has (${lines}).`
      : `You passed ${done.filter((x) => x.L !== r.stop).map((x) => x.L).join(", ").replace(/, ([^,]+)$/, " and $1")}, not ${r.stop} (${lines}; ${pc(d.pass)} passes a level).`;
    const why = r.stop && (answers[r.stop] || []).some(([u, ok]) => u === r.unit && !ok) ? ` It's the first ${r.stop} unit whose questions you missed.` : "";
    const here = r.current === r.unit;
    host.innerHTML = `<section class="card check-result pass">
        <div class="big-score">${r.level || "pre-A1"}</div>
        <h2>${r.level ? `Your level: ${r.level} · ${LEVEL_NAME[r.level]}` : "Your level: not A1 yet"}</h2>
        <p>${said} Start at <b>${unitName(m)}</b>.${why}</p>
        <p class="muted small">Nothing is marked as learnt: the units before it stay open to visit, and Test out is there for any you know.</p>
        <div class="row-gap" id="pl-ask">${here ? `<span class="muted small">That's where you are already.</span><a class="btn primary" href="#/de/unit/${r.unit}">Go to the unit ${ICONS.arrowRight}</a>`
          : `<button class="btn primary" id="pl-yes">Yes, start there</button><button class="btn ghost" id="pl-no">No, keep my place</button>`}</div>
      </section>
      ${done.some((x) => x.wrong.length) ? fold("The questions you missed", done.filter((x) => x.wrong.length).map((x) => `<h4>${x.L}</h4>${x.wrong.map((w) =>
        `<p class="small">${esc(w.asked)}<br><span class="muted">You: ${esc(w.answer || "(blank)")} · </span><b class="de-text">${esc(w.key)}</b></p>`).join("")}`).join("")) : ""}`;
    note = `The learner finished Find my level: ${lines}; ${r.level ? `${r.level} reached` : "A1 not passed"}; it proposes ${m.id} (${m.title}) and asks them whether to start there.`;
    top();
    $("#pl-yes", host)?.addEventListener("click", async (e) => {
      if (!(await accept(e.currentTarget, r.unit))) return;
      $("#pl-ask", host).innerHTML = `<span class="muted small">Done: the course starts at ${unitName(m)}.</span><a class="btn primary" href="#/de/unit/${r.unit}">Go to the unit ${ICONS.arrowRight}</a>`;
      note = `The learner finished Find my level (${lines}) and said yes: the course's current unit is now ${m.id} (${m.title}).`;
      pageContext.changed();
    });
    $("#pl-no", host)?.addEventListener("click", () => {
      $("#pl-ask", host).innerHTML = `<span class="muted small">Your course stays where it was.</span><a class="btn" href="#/de/path">The course</a>`;
      note = `The learner finished Find my level (${lines}) and said no to its proposal (${m.id}): the course stays where it was.`;
      pageContext.changed();
    });
    pageContext.changed();
  };

  // (the last result's proposal, still unanswered: its result page was left before the yes)
  $("#pl-last-yes", view)?.addEventListener("click", async (e) => {
    if (!(await accept(e.currentTarget, d.last.unit))) return;
    d.last.open = false;
    $("#pl-last-ask", view).innerHTML = `<span class="muted small">Done: the course starts at ${unitName(d.last.meta)}.</span><a class="btn primary" href="#/de/unit/${d.last.unit}">Go to the unit ${ICONS.arrowRight}</a><button class="btn ghost" id="pl-start">Take it again</button>`;
    $("#pl-start", view).onclick = start;
    note = `The learner said yes to Find my level's last proposal: the course's current unit is now ${d.last.unit} (${d.last.meta.title}).`;
    pageContext.changed();
  });
  const start = () => {
    $("#pl-intro", view).hidden = true;
    from = pageSecs(host);
    runLevel(d.levels[0]).catch((err) => { $("#pl-intro", view).hidden = false; toast(err.message); });
  };
  $("#pl-start", view).onclick = start;
  // What the teacher reads: while a level runs, how far (never its answers: exam mode); after, the result.
  pageContext.set(() => ({ label: "Deutsch · Find my level", thread: deThread(), examMode: !!live,
    context: { page: "Deutsch hub: Find my level, the placement test (12 questions a level from A1, 75% passes a level, it stops at the first not passed; it proposes a unit and moves the course only on their yes)",
      note: live ? `Taking Find my level, ${live.L}: ${live.results.filter(Boolean).length} of ${live.items.length} answered. No answers or hints on its questions.`
        : note || `On its start screen, not started.${d.last?.open ? ` Its last result proposes ${d.last.unit} (${d.last.meta.title}); no yes to it yet, so the course hasn't moved there.` : ""}` } }));
  // (as a level test's page; but Tandem shows this one as a plain view, never kept behind a card, so the start page
  // offers the last proposal again until the course is there: last.open)
  return { park: () => true, reading: () => ended };
}
