// Deutsch · Grammar · Cheat sheets · one block's practice (#/de/grammar/sheets/<level or topic sheet>/<block>/practice): questions Claude
// writes for that block (deutsch.py → sheet_practice.py), kept for this learner and done in runs. Each answer is kept in
// its question's history; Reset starts a new run; the learner can write more (up to 100) and delete what they don't want.
import { $, $$, esc, icon, ICONS, pageContext, toast, confirmDialog, modal, store, plural, inFront } from "/js/core.js";
import { de, studyKind, deThread, ownKey, exerciseContext, waitJob, fold, plain, TYPE_LABEL, inTandem } from "./common.js";
import { exerciseRunner } from "./grammar-practice.js";

const TABS = [["practice", "Practice"], ["questions", "Questions"], ["history", "History"]];
const SORTS = [["order", "In order"], ["weak", "Weakest first"], ["new", "Not tried first"], ["random", "Random"]];
const SIZES = [10, 20, 30, 50]; // questions in a run (0: all of them)
const FIRST = 15, MORE = 10; // what "Generate" writes for an empty bank, and for one with questions (sheet_practice.py)
// What a question asks, in the lists: its prompt; an order question has none, and until it has been tried its words in
// a fixed order not theirs (its key would give the sentence away), then the sentence it makes.
const asked = (q) => q.ex.prompt || (q.ex.type === "order" && !q.tries ? [...(q.ex.words || [])].sort((a, b) => a.localeCompare(b, "de")).join(" / ")
  : (q.ex.answers || [])[0] || (q.ex.words || []).join(" "));
const when = (ts) => new Date(ts * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const day = (ts) => new Date(ts * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
const record = (q) => (q.tries ? `${q.right} of ${q.tries} right` : "Not tried yet");
const histBtn = (q) => (q.tries ? `<button class="sp-hist-btn" type="button" data-q="${esc(q.id)}">History</button>` : "");
const mark = (ok) => `<span class="sp-mark ${ok ? "ok" : "bad"}" role="img" aria-label="${ok ? "right" : "wrong"}">${ok ? ICONS.check : ICONS.x}</span>`;

/** The order the questions are done in. Weakest first: by how often they've gone wrong (smoothed, so one miss in one
    try isn't worse than five in eight), a wrong last answer counting extra; ones not tried sit in the middle, ones always
    right at the end. Random: shuffled. (Worked out once for a run, and again when the order or size is changed:
    paintPractice keeps it while they answer.) */
function sorted(qs, how) {
  const weak = (q) => (q.tries - q.right + 1) / (q.tries + 2) + (q.last_ok === false ? 0.5 : 0);
  if (how === "weak") return [...qs].sort((a, b) => weak(b) - weak(a) || (b.tries - b.right) - (a.tries - a.right));
  if (how === "new") return [...qs].sort((a, b) => (a.tries > 0) - (b.tries > 0));
  if (how === "random") {
    const xs = [...qs];
    for (let i = xs.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [xs[i], xs[j]] = [xs[j], xs[i]]; }
    return xs;
  }
  return [...qs];
}

/** q: the address's query (Tandem's teacher): n=10|20|30|50|all and order=order|weak|new|random set this visit's run (not
    kept as the learner's own choice), show=questions|history opens that tab. */
export async function render(view, sheet, bid, q = "") {
  studyKind("study");
  const asks = new URLSearchParams(q);
  // sheet: a level ("a1") or a topic sheet's id; the crumb names it (a topic sheet by its title, once that's known)
  const base = `#/de/grammar/sheets/${sheet}`, api = `sheets/${sheet}/${bid}/practice`;
  const crumbTo = (name) => `<a class="back top" href="${base}">${ICONS.arrowLeft}${esc(name)}</a>`;
  let crumb = crumbTo(/^[a-z]\d$/.test(sheet) ? `Cheat sheet ${sheet.toUpperCase()}` : "Cheat sheet");
  // Back on the sheet (by its link or the browser's back), it opens at this block again: kept only for that (unmount).
  try { sessionStorage.setItem(ownKey("sh.back"), bid); } catch {}
  const forget = () => { try { if (location.hash !== base) sessionStorage.removeItem(ownKey("sh.back")); } catch {} };
  let d;
  try { d = await de(api); } catch (e) {
    // (no such block, or a practice file that can't be read, or the server not answering: each says what it is)
    const gone = e.status === 404;
    view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow">${crumb}
      <div class="empty-state">${icon(gone ? "search" : "alert")}<h2>${gone ? "There's no such block on this cheat sheet." : "This practice can't be opened."}</h2>
        ${gone ? "" : `<p class="muted">${esc(e.message)}</p>`}<a class="btn" href="${base}">Open the cheat sheet</a></div></div></div>`;
    pageContext.set(() => ({ label: "Deutsch · Grammar · Cheat sheets", thread: deThread(), context: { page: "Deutsch hub: grammar cheat sheets" } }));
    return { unmount: forget };
  }
  const L = d.level, title = plain(d.block.title), topic = d.kind === "topic";
  if (topic) crumb = crumbTo(d.sheet);
  const ctl = new AbortController(); // (leaving the page stops the waiting; Claude goes on writing)
  let tab = TABS.some(([k]) => k === asks.get("show")) ? asks.get("show") : "practice", sort = asks.get("order") || store.get(ownKey("sp.sort"), "order");
  if (sort === "missed") sort = "weak"; // (its old name)
  if (!SORTS.some(([k]) => k === sort)) sort = "order";
  let size = asks.get("n") === "all" ? 0 : Number(asks.get("n") || store.get(ownKey("sp.size"), 0)) || 0;
  if (size && !SIZES.includes(size)) size = 0;
  let runner = null, order = [], ids = null, failed = "", stale = false, current = null, picked = new Set();

  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow sp-page">
    ${crumb}
    <div class="page-head"><div><h1 class="de-text">${topic ? "" : `${esc(L)} · `}${esc(title)}</h1>
      <p class="sub sp-sub">${[esc(d.block.subtitle || ""), ...d.points.map((p) => `<a href="#/de/grammar/${esc(p.ref)}">${esc(p.title)}</a>`)].filter(Boolean)
        .join(`&nbsp;<span aria-hidden="true">·</span> `) /* (a line can end on a dot, never start on one) */}</p></div>
      <span class="seg small-seg" id="sp-tabs" role="group" aria-label="View">${TABS.map(([k, n]) => `<button type="button" data-tab="${k}">${n}</button>`).join("")}</span></div>
    <div id="sp-body"></div>
  </div></div>`;
  const body = $("#sp-body", view), page = $(".page", view);

  const reload = async () => { d = await de(api); };
  const follow = (id) => waitJob(id, { signal: ctl.signal }).then(async () => {
    const before = d.questions.length;
    try { await reload(); } catch (e) { d.job = null; paintFoot(); return toast(e.message); } // (Generate more works again)
    const added = d.questions.length - before;
    // An answer being typed, or one given with its key and explanation (Claude perhaps still judging it), stays on screen:
    // the new questions wait for "Show them". Ticked questions stay ticked; History shows nothing new.
    if (tab === "practice" && runner && busy()) { stale = true; paintFoot(); } else if (tab !== "history") paint(true);
    if (before && added > 0) toast(`${plural(added, "new question")} added`);
  }, (e) => {
    if (e.name === "AbortError") return;
    failed = e.message;
    d.job = null;
    paint(true);
  });
  const generate = async () => {
    failed = "";
    try { d.job = (await de(`${api}/generate`, {})).job; } catch (e) { if (!ctl.signal.aborted) { failed = e.message; paint(true); } return; }
    if (ctl.signal.aborted) return; // (left the page meanwhile: Claude goes on writing; nothing here to wait for)
    // What's on screen stays as it is (an answer being typed, ticked questions): only the button says Claude is writing.
    if (d.questions.length) paintFoot(); else paint(true);
    follow(d.job);
  };
  const typing = () => $$("#sp-run .xr-stage > :not([hidden]) :is(input, textarea)", view).some((x) => !x.disabled && x.value.trim())
    || $$("#sp-run .xr-stage > :not([hidden]) .order-built .tok", view).some((t) => !t.disabled);
  const busy = () => typing() || (runner.at < order.length && !!d.run.answers[order[runner.at].id]);

  /* -- the questions, one at a time ------------------------------------------------------------------------------ */
  const wait = (first) => `<div class="sp-wait" role="status"><span class="spark spin">${ICONS.spark}</span>
    <h2>${first ? "Writing your questions…" : "Writing more questions…"}</h2>
    <p class="muted small">Claude is writing questions on this block. You can leave this page: they'll be here when you come back.</p></div>`;
  const foot = () => {
    const n = d.questions.length, room = d.cap - n, ask = Math.min(n ? MORE : FIRST, room);
    const btn = d.job ? `<button class="btn" type="button" disabled><span class="spark spin">${ICONS.spark}</span>Writing more questions…</button>`
      : `<button class="btn" type="button" id="sp-more" ${room <= 0 ? "disabled" : ""}>${ICONS.spark}${room <= 0 ? "Generate more" : n ? `Generate ${ask} more` : `Generate ${ask} questions`}</button>`;
    const note = failed ? esc(failed) : room <= 0 ? `${n} of ${d.cap} questions. Delete some to make room.` : `${n} of ${d.cap} questions`;
    return `${stale ? `<span class="muted small">New questions are ready.</span><button class="btn small" type="button" id="sp-show">Show them</button>` : ""}
      <span class="muted small" id="sp-room">${note}</span>${room <= 0 && tab !== "questions" ? `<button class="btn small ghost" type="button" data-go="questions">Manage questions</button>` : ""}${btn}`;
  };
  const paintFoot = () => {
    const f = $("#sp-foot", body);
    if (!f) return;
    f.innerHTML = foot();
    $("#sp-more", f)?.addEventListener("click", generate);
    $("#sp-show", f)?.addEventListener("click", () => { stale = false; paint(true); });
  };
  const reset = async () => {
    if (!(await confirmDialog({ title: "Start these questions again?", body: "Your answers in this run are cleared and a new run starts, with the order and number of questions chosen. The questions and their history stay.", ok: "Reset" }))) return;
    try { await de(`${api}/reset`, {}); await reload(); } catch (e) { return toast(e.message); }
    paint(false, false);
    page.scrollTop = 0;
  };
  const pointTitle = (q) => d.points.find((p) => p.ref === q.point)?.title || title;
  function paintPractice(quiet) {
    if (!d.questions.length) {
      runner = null;
      if (d.job) body.innerHTML = wait(true);
      else if (failed || d.error) {
        body.innerHTML = `<div class="sp-wait"><h2>Claude couldn't write the questions.</h2><p class="muted small">${esc(failed || d.error)}</p>
          <button class="btn primary" type="button" id="sp-retry">Try again</button></div>`;
        $("#sp-retry", body).onclick = generate;
      } else { body.innerHTML = wait(true); generate(); }
      return;
    }
    body.innerHTML = `<div class="sp-panel">
      <div class="sp-bar"><span class="muted small" id="sp-count"></span><span class="spacer"></span>
        <span class="sp-tools"><select id="sp-size" aria-label="Questions in a run">${[...SIZES.filter((n) => n < d.questions.length), 0]
          .map((n) => `<option value="${n}">${n ? `${n} questions` : `All ${d.questions.length}`}</option>`).join("")}</select>
        <select id="sp-sort" aria-label="Order">${SORTS.map(([k, n]) => `<option value="${k}">${n}</option>`).join("")}</select>
        <button class="btn" id="sp-reset" type="button">${ICONS.restart}Reset</button></span></div>
      <div id="sp-run"></div>
      <div class="sp-foot" id="sp-foot"></div></div>`;
    const sel = $("#sp-sort", body);
    sel.value = sort;
    sel.onchange = () => { sort = sel.value; store.set(ownKey("sp.sort"), sort); settle(); paint(false, false); };
    const szel = $("#sp-size", body);
    szel.value = String(size && size < d.questions.length ? size : 0);
    szel.onchange = () => { size = Number(szel.value); store.set(ownKey("sp.size"), size); settle(); paint(false, false); };
    $("#sp-reset", body).onclick = reset;
    // The run's questions: the ones already answered in it first (so a reload or a new order or size keeps them), then
    // the rest in the order chosen, up to the size; deleted ones drop out. With no limit, questions added since go at the end.
    const byId = new Map(d.questions.map((q) => [q.id, q]));
    const done = Object.entries(d.run.answers).filter(([id]) => byId.has(id)).sort((a, b) => (a[1].ts || 0) - (b[1].ts || 0)).map(([id]) => id);
    const kept = ids ? ids.filter((id) => byId.has(id)) : done, known = new Set(kept);
    ids = [...kept, ...sorted(d.questions.filter((q) => !known.has(q.id)), sort).map((q) => q.id)];
    if (size) ids = ids.slice(0, Math.max(size, kept.length));
    order = ids.map((id) => byId.get(id));
    const answered = {};
    order.forEach((q, k) => { if (d.run.answers[q.id]) answered[k] = d.run.answers[q.id].ok; });
    const at = current ? order.findIndex((q) => q.id === current) : -1;
    runner = exerciseRunner($("#sp-run", body), order.map((q) => ({ ex: q.ex, topic: pointTitle(q), tag: TYPE_LABEL[q.ex.type] })), {
      answered, quiet, start: at >= 0 ? at : undefined,
      sitting: { title: `${topic ? d.sheet : `${L} cheat sheet`} · ${title}`, where: `sheet:${sheet}/${bid}`, href: location.hash },
      count: (t) => { $("#sp-count", body).textContent = t; },
      meta: (k) => `<span>${esc(pointTitle(order[k]))}</span><span aria-hidden="true">·</span><span>${record(order[k])}</span>${histBtn(order[k])}`,
      onAnswer: async (i, r) => {
        const q = order[i];
        const out = await de(`${api}/answer`, { q: q.id, ok: r.ok, answer: r.answer, judged: !!r.judged, run: d.run.id, item: r.item, expected: r.expected, topic: r.topic });
        Object.assign(q, out.question);
        // (a bank reloaded meanwhile has its own copy, which History and "Show them" read)
        const now = d.questions.find((x) => x.id === q.id);
        if (now) Object.assign(now, out.question);
        d.run.answers[q.id] = { ok: r.ok, answer: r.answer };
      },
      end: (el) => {
        el.innerHTML = `<button class="btn primary" type="button" id="sp-again">${ICONS.restart}Do them again</button>`;
        $("#sp-again", el).onclick = reset;
      },
    });
    paintFoot();
  }

  /* -- the questions as a list: what each has gone like, and deleting ------------------------------------------------- */
  function paintQuestions() {
    body.innerHTML = `<div class="sp-panel">
      ${d.questions.length ? `<div class="sp-bar"><label class="sp-check-all"><input type="checkbox" id="sp-all">Select all</label>
        <span class="muted small" id="sp-picked"></span><span class="spacer"></span>
        <button class="btn small danger" id="sp-del" type="button" disabled>${ICONS.trash}Delete</button></div>
      <div class="sp-list">${d.questions.map((q) => `<label class="sp-q"><input type="checkbox" data-id="${esc(q.id)}"${picked.has(q.id) ? " checked" : ""} aria-label="Select: ${esc(asked(q))}">
        <span class="sp-q-main"><span class="eyebrow">${esc(TYPE_LABEL[q.ex.type] || q.ex.type)}</span><span class="sp-q-text de-text">${esc(asked(q))}</span></span>
        <span class="sp-q-stat"><span class="muted small">${record(q)}</span>${histBtn(q)}</span></label>`).join("")}</div>`
        : d.job ? wait(true) : `<p class="muted sp-empty">No questions yet.</p>`}
      <div class="sp-foot" id="sp-foot"></div></div>`;
    paintFoot();
    if (!d.questions.length) return;
    const boxes = $$(".sp-list input", body), all = $("#sp-all", body), del = $("#sp-del", body);
    const sync = () => { // (what's ticked is kept for the next paint: new questions arriving don't clear it)
      picked = new Set(boxes.filter((b) => b.checked).map((b) => b.dataset.id));
      const n = picked.size;
      all.checked = n === boxes.length;
      all.indeterminate = n > 0 && n < boxes.length;
      del.disabled = !n;
      del.innerHTML = `${ICONS.trash}Delete${n ? ` ${n}` : ""}`;
      $("#sp-picked", body).textContent = n ? `${n} selected` : plural(d.questions.length, "question");
    };
    boxes.forEach((b) => (b.onchange = sync));
    all.onchange = () => { boxes.forEach((b) => (b.checked = all.checked)); sync(); };
    del.onclick = async () => {
      const gone = [...picked];
      if (!gone.length) return;
      const one = gone.length === 1;
      if (!(await confirmDialog({ title: `Delete ${one ? "this question" : `${gone.length} questions`}?`,
        body: `${one ? "Its" : "Their"} answers and history go with ${one ? "it" : "them"}. This can't be undone.`, ok: "Delete", danger: true }))) return;
      try { await de(`${api}/delete`, { ids: gone }); await reload(); } catch (e) { return toast(e.message); }
      toast(`${plural(gone.length, "question")} deleted`);
      paint();
    };
    sync();
  }

  /* -- every answer, by run, newest first ------------------------------------------------------------------------- */
  // (the question on a line of its own above; the mark, the answer and its time on the line below, on its baseline)
  const attempt = (x, q) => `<li>${q ? `<span class="sp-a-q muted small de-text">${esc(asked(q))}</span>` : ""}${mark(x.ok)}<span class="sp-a-main">
    <span class="de-text">${esc(x.answer || "—")}</span>${x.judged ? `<span class="muted small">Checked by Claude</span>` : ""}</span><time>${when(x.ts)}</time></li>`;
  function paintHistory() {
    const runs = d.runs.filter((r) => r.done || !r.ended), byRun = new Map(); // run id -> [[answer, question]]
    for (const q of d.questions) for (const x of q.history || []) { if (!byRun.has(x.run)) byRun.set(x.run, []); byRun.get(x.run).push([x, q]); }
    const html = runs.map((r, i) => {
      const xs = (byRun.get(r.id) || []).sort((a, b) => b[0].ts - a[0].ts);
      // (counted as the practice bar counts: questions, each by its last answer in the run)
      const meta = `${r.done ? `${r.done} done · ${r.right} right · ` : ""}${day(r.started)}`;
      return fold(r.ended ? `Run ${r.id}` : `Run ${r.id} · this one`, xs.length ? `<ul class="sp-attempts">${xs.map(([x, q]) => attempt(x, q)).join("")}</ul>`
        : `<p class="muted small">No answers in this run yet.</p>`, { open: i === 0, meta });
    }).join("");
    body.innerHTML = `<div class="sp-panel"><p class="muted small">Every answer you've given here, newest first. Reset starts a new run; the history stays. Deleting a question deletes its answers too.</p>
      <div class="sp-runs">${html}</div></div>`;
  }
  const questionHistory = (qid) => {
    const q = d.questions.find((x) => x.id === qid);
    if (!q) return;
    modal({ title: "History", body: `<p class="de-text">${esc(asked(q))}</p><p class="muted small">${record(q)}</p>
      <ul class="sp-attempts">${(q.history || []).slice().reverse().map((x) => attempt(x)).join("")}</ul>`,
      actions: [{ label: "Close", primary: true, value: () => null }] });
  };

  /** keep: stay on the question they're on (not after Reset, or a new order: those start at the first one open). */
  function paint(quiet = false, keep = true) {
    if (!keep) { current = null; ids = null; }
    else if (runner && tab === "practice") current = order[runner.at]?.id || null;
    $$("#sp-tabs [data-tab]", view).forEach((b) => { b.classList.toggle("on", b.dataset.tab === tab); b.setAttribute("aria-pressed", String(b.dataset.tab === tab)); });
    stale = false;
    if (tab !== "practice") runner = null;
    ({ practice: paintPractice, questions: paintQuestions, history: paintHistory })[tab](quiet);
    pageContext.changed();
  }
  // (Tandem: once the learner picks their own tab or run, the card's address drops the teacher's ?show=, ?n=, ?order=,
  // so a return to it, which draws the page again at its address, opens as they left it)
  function settle() { if (q && inTandem() && inFront(view)) history.replaceState(null, "", `#/de/grammar/sheets/${sheet}/${bid}/practice`); }
  $$("#sp-tabs [data-tab]", view).forEach((b) => (b.onclick = () => { if (runner) current = order[runner.at]?.id || null; tab = b.dataset.tab; settle(); paint(true); }));
  body.addEventListener("click", (e) => {
    const h = e.target.closest(".sp-hist-btn");
    if (h) { e.preventDefault(); return questionHistory(h.dataset.q); } // (in a row's label: not its checkbox)
    const go = e.target.closest("[data-go]");
    if (go) { tab = go.dataset.go; settle(); paint(true); }
  });
  paint();
  if (d.job) follow(d.job); // (Claude was already writing: started on an earlier visit)

  pageContext.set(() => {
    const done = Object.keys(d.run.answers).length, right = Object.values(d.run.answers).filter((a) => a.ok).length;
    return { label: `Deutsch · Cheat sheet ${topic ? `· ${d.sheet}` : L} · ${title} · Practice`, thread: deThread(),
      context: { page: `Deutsch hub: practising one block of a ${topic ? "topic" : "grammar"} cheat sheet (don't give an answer before they've tried)`,
        sheet: `${L}: ${d.sheet}`, sheet_id: d.sheet_id, block_id: bid, block: d.text.slice(0, 2500), ...(tab === "practice" ? exerciseContext() || {} : {}),
        record: `${d.questions.length} questions; this run: ${done} answered, ${right} right`,
        showing: `its ${tab === "practice" ? "Practice" : tab === "questions" ? "Questions (the list, to delete some)" : "History (every answer by run)"} tab`,
        run: `${size ? `${size} questions` : "all of them"}, ${SORTS.find(([k]) => k === sort)?.[1].toLowerCase() || sort}` },
      suggestions: ["Give me a hint for this one.", "Explain this block again with new examples.", "What do I keep getting wrong here?"] };
  });
  return { unmount() { ctl.abort(); forget(); } };
}
