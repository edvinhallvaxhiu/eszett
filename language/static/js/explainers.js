// Deutsch · Grammar · Cards: the explainer cards, the course's and what Claude made for this learner, to browse and to
// go through one after another. Each has its 20 exercises in a second tab; their answers stay here, apart from the units and Review.
import { $, $$, esc, icon, ICONS, pageContext, store, toast, confirmDialog, modal, ago, inFront } from "/js/core.js";
import { de, studyKind, deThread, ownKey, LEVEL_NAME, LEVELS, foldText, stopSpeaking, exerciseContext, answerOf, inTandem } from "./common.js";
import { ask } from "/js/assistant.js";
import { mountCard } from "./explainer-frame.js";
import { exerciseRunner } from "./grammar-practice.js";

const SOURCES = [["all", "All sources"], ["course", "Course"], ["claude", "Made by Claude"]];
const href = (c) => `#/de/grammar/cards/${c.id}`;
export const tabs = (on) => `<span class="seg small-seg gr-tabs"><button type="button" data-tab="#/de/grammar" class="${on === "rules" ? "on" : ""}">Rules</button><button type="button" data-tab="#/de/grammar/cards" class="${on === "cards" ? "on" : ""}">Explainers</button><button type="button" data-tab="#/de/grammar/sheets" class="${on === "sheets" ? "on" : ""}">Cheat sheets</button></span>`;
export const wireTabs = (view) => $$("[data-tab]", view).forEach((b) => (b.onclick = () => { location.hash = b.dataset.tab; }));
export const cardRow = (c) => `<a class="dr-row gr-row card-row" href="${href(c)}"><span class="ic"${c.source === "claude" ? ` title="Made by Claude"` : ""}>${c.source === "claude" ? ICONS.spark : ""}</span>
  <span class="dr-main"><span class="dr-title">${esc(c.title)}</span><span class="muted small">${esc(c.summary)}</span></span>
  <span class="dr-meta">${c.done ? `<span class="muted small">${c.done}/${c.exercises}</span>` : ""}<span class="level-badge lv-${c.level}">${c.level}</span></span></a>`;

/** "See it explained": a chip for each explainer card about a point (deutsch.py explainer_index), where the learner is
    (a unit's Grammar step, a missed review card). A click plays the card over the page, so they don't lose their place.
    focusAfter: where focus goes when it closes (a review's grade button, so Enter goes on grading), else back where it was. */
export const seeChips = (list) => (list?.length ? `<div class="chips ex-see-row">${list.map((c) => `<a class="chip ex-see" href="${href(c)}" data-ex="${esc(c.id)}" title="${esc(c.summary || "")}">${icon("spark")}See it explained${list.length > 1 ? `: ${esc(c.title)}` : ""}</a>`).join("")}</div>` : "");
/** One line of "What trips you up" (deutsch.py top_mistakes), the same on Today, Progress and Grammar: the grammar point
    or kind of mistake, how often and how lately (the topics it was recorded as on hover), and where to go about it:
    "Practise this" (a point's Exercises, fresh ones on that point; Vocabulary for words), "See it explained" when a
    card is about it. ask: an "Ask Claude" button too (data-topic, for the page to wire). */
export const tripRow = (m, { ask = false } = {}) => {
  const lately = m.lately?.of >= 3 ? ` · lately ${m.lately.wrong} of ${m.lately.of} wrong` : "";
  return `<div class="mistake-row trip-row">
    <span class="trip-main">${m.href ? `<a class="de-text trip-name" href="${m.href}">${esc(m.topic)}</a>` : `<span class="trip-name">${esc(m.topic)}</span>`}
      <span class="muted small" title="${esc((m.labels || []).join(", "))}">${m.n}×${m.last ? ` · ${ago(m.last * 1000)}` : ""}${lately}</span></span>
    <span class="trip-actions">${m.practise ? `<a class="btn small ghost" href="${m.practise}">Practise this</a>` : ""}${m.explainers?.length ? m.explainers.slice(0, 1).map((c) => `<a class="btn small ghost ex-see" href="${href(c)}" data-ex="${esc(c.id)}" title="${esc(c.summary || "")}">See it explained</a>`).join("") : ""}${ask ? `<button class="btn small ghost ask-topic" data-topic="${esc(m.topic)}">${ICONS.spark}Ask Claude</button>` : ""}</span></div>`;
};
export function wireSeeChips(root, focusAfter) {
  root.addEventListener("click", (e) => {
    const a = e.target.closest(".ex-see");
    if (!a || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return; // (a modified click opens the page itself)
    e.preventDefault();
    const was = document.activeElement;
    openCard(a.dataset.ex, () => focusAfter?.() || (was && was !== document.body ? was : a));
  });
}
let cardOpen = false; // one card at a time: Enter on the chip behind the dialog mustn't stack a second one
async function openCard(cid, back) {
  if (cardOpen) return;
  cardOpen = true;
  try {
    let c;
    try { c = await de(`explainers/${cid}`); } catch (e) { return toast(e.message); }
    // Focus goes into the dialog (Enter closes it, as in confirmDialog), and back to the page after (back()). While it is
    // open the teacher reads it with the page underneath (a question about "this picture" is about it).
    pageContext.over({ explainer_open: `"${c.title}" [${c.id}], shown over the page (See it explained): ${String(c.words || "").slice(0, 800)}` });
    await modal({ title: c.title, wide: true, body: `<section class="ex-card ex-modal" id="ex-modal-host"></section>`,
      actions: [{ label: "Open in Grammar", value: () => { location.hash = href(c); return true; } }, { label: "Close", primary: true, value: () => null }],
      onMount: (node) => { node.querySelector(".modal").classList.add("ex-modal-box"); node.querySelector(".modal-foot .btn.primary").focus(); mountCard($("#ex-modal-host", node), c.html, { title: c.title, ownScripts: c.source === "course" }).catch((e) => toast(e.message)); } });
    pageContext.over(null);
    stopSpeaking();
    const to = back();
    if (to?.isConnected) to.focus({ preventScroll: true });
  } finally { cardOpen = false; }
}

export async function render(view, cid, practice) {
  studyKind("study");
  stopSpeaking();
  return cid ? one(view, cid, practice) : list(view);
}

async function list(view) {
  const [{ cards }, { themes }] = await Promise.all([de("explainers"), de("grammar")]);
  const pick = (k, ok, dflt) => { const v = store.get(ownKey("cards." + k), dflt); return ok.includes(v) ? v : dflt; };
  const f = { level: pick("level", ["all", ...LEVELS], "all"), src: pick("src", SOURCES.map((x) => x[0]), "all"), q: "" };
  const mine = cards.filter((c) => c.source === "claude").length;
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner dr-page gr-page">
    <div class="page-head"><div><h1>Grammar</h1>
      <p class="sub">${cards.length} explainers${mine ? `, ${mine} made by Claude` : ""}.${inTandem() ? "" : " Ask Claude for one on anything you're stuck on."}</p></div>${tabs("cards")}</div>
    <div class="filter-bar">
      <input class="text-in" id="exq" type="search" placeholder="Find an explainer: Dativ, Verbposition, Passiv…" autocomplete="off" spellcheck="false">
      <select data-k="level" aria-label="Level">${["all", ...LEVELS].map((l) => `<option value="${l}">${l === "all" ? "All levels" : l}</option>`).join("")}</select>
      ${mine ? `<select data-k="src" aria-label="Source">${SOURCES.map(([k, n]) => `<option value="${k}">${n}</option>`).join("")}</select>` : ""}
    </div>
    <div id="exlist" class="gr-groups"></div>
  </div></div>`;
  wireTabs(view);
  const shownCards = () => cards.filter((c) => (f.level === "all" || c.level === f.level) && (f.src === "all" || !mine || c.source === f.src)
    && (!f.q || foldText(`${c.title} ${c.summary} ${c.words}`).includes(foldText(f.q))));
  const paint = () => {
    const shown = shownCards();
    $("#exlist", view).innerHTML = themes.map((t) => ({ t, items: shown.filter((c) => c.theme === t.key) })).filter((g) => g.items.length).map(({ t, items }) => `<details class="gr-group" ${f.q || f.level !== "all" || f.src !== "all" ? "open" : ""}><summary class="gr-group-head"><h2 class="gr-group-title"><span class="fold-mark">${ICONS.chevron}</span>${esc(t.name)}</h2><span class="muted small">${items.length}</span></summary>
        <div class="dr-list">${items.map(cardRow).join("")}</div></details>`).join("")
      || `<div class="empty-state compact">${icon("search")}<p class="muted">No card matches.</p></div>`;
    try { sessionStorage.setItem(ownKey("ex.deck"), JSON.stringify(themes.flatMap((t) => shown.filter((c) => c.theme === t.key)).map((c) => c.id))); } catch {}
    pageContext.changed();
  };
  $$("select[data-k]", view).forEach((sel) => { const k = sel.dataset.k; sel.value = f[k]; sel.onchange = () => { f[k] = sel.value; store.set(ownKey("cards." + k), f[k]); paint(); }; });
  $("#exq", view).oninput = (e) => { f.q = e.target.value.trim(); paint(); };
  paint();
  pageContext.set(() => ({ label: "Deutsch · Grammar · Cards", thread: deThread(),
    // (Tandem's teacher: how many show and the filter, the list with ids being look_up explainers', R45; the tutor: titles)
    context: { page: "Deutsch hub: explainer cards (visual explanations of grammar concepts, not graded)",
      shown: inTandem() ? `${shownCards().length} of ${cards.length} shown${f.q ? `, searched "${f.q}"` : ""}${Object.entries(f).filter(([k, v]) => k !== "q" && v && v !== "all").map(([k, v]) => `, ${k} ${v}`).join("")} (ids: look_up explainers)`
        : shownCards().slice(0, 12).map((c) => `${c.title} (${c.level})`).join("; ") },
    suggestions: ["Make me an explainer on what I keep getting wrong.", "Which explainer should I look at first?"] }));
}

async function one(view, cid, tab) {
  const crumb = `<a class="back top" href="#/de/grammar/cards">${ICONS.arrowLeft}Explainers</a>`;
  let c;
  let idx = null, all = []; // (the course's rules and the other cards: for the titles of the links and of the neighbours)
  try { [c, idx, { cards: all = [] }] = await Promise.all([de(`explainers/${cid}`), de("grammar").catch(() => null), de("explainers").catch(() => ({}))]); } catch {
    view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow">${crumb}<div class="empty-state">${icon("search")}<h2>This explainer doesn't exist any more.</h2><a class="btn" href="#/de/grammar/cards">Back to Cards</a></div></div></div>`;
    pageContext.set(() => ({ label: "Deutsch · Grammar · Cards", thread: deThread(), context: { page: "Deutsch hub: explainer cards" } }));
    return;
  }
  let deck = [];
  try { deck = JSON.parse(sessionStorage.getItem(ownKey("ex.deck"))) || []; } catch {}
  const i = deck.indexOf(cid), prev = i > 0 ? deck[i - 1] : null, next = i >= 0 ? deck[i + 1] : null;
  const pointTitle = (ref) => idx?.points?.find((x) => `${x.unit}/${x.id}` === ref)?.title || ref.split("/")[1].replace(/-/g, " ");
  const nav = (id, dir) => `<a class="dr-row ${dir}" href="#/de/grammar/cards/${esc(id)}" id="ex-${dir}">${dir === "prev" ? icon("arrowLeft") : ""}
      <span class="dr-main"><span class="muted small">${dir === "prev" ? "Previous" : "Next"}</span><span class="dr-title">${esc(all.find((x) => x.id === id)?.title || "")}</span></span>${dir === "next" ? icon("arrowRight") : ""}</a>`;
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow gr-one ex-one">
    ${crumb}
    <div class="page-head"><div><h1>${esc(c.title)}</h1>
      <p class="sub gr-sub"><span class="level-badge lv-${c.level} gr-lv">${c.level}</span>${esc(LEVEL_NAME[c.level] || "")}${i >= 0 ? ` · ${i + 1} of ${deck.length}` : ""}${c.source === "claude" ? " · Made by Claude" : ""}</p></div>
      <div class="row-gap gr-actions">${c.exercises.length ? `<span class="seg small-seg gr-tabs" id="ex-tabs"><button type="button" data-tab="card">Explanation</button><button type="button" data-tab="exercises">Exercises</button></span>` : ""}
        <span class="spacer"></span><button class="btn" id="ex-ask">${ICONS.spark}Ask Claude</button>${c.source === "claude" ? `<button class="icon-btn" id="ex-del" title="Delete">${ICONS.trash}</button>` : ""}</div></div>
    <div class="gr-panel" data-panel="exercises" hidden><div class="gp-top"><span class="muted small" id="gp-count"></span><button class="btn" id="gp-restart" type="button">${ICONS.restart}Reset</button></div><div id="gp-list"></div></div>
    <div class="gr-panel" data-panel="card">
    <section class="ex-card" id="ex-host"></section>
    ${c.points.length ? `<p class="muted small ex-links">In the course: ${c.points.map((p) => `<a href="#/de/grammar/${esc(p)}">${esc(pointTitle(p))}</a>`).join(", ")}</p>` : ""}
    ${prev || next ? `<nav class="gr-nav ${prev && next ? "" : "one"}">${prev ? nav(prev, "prev") : ""}${next ? nav(next, "next") : ""}</nav>` : ""}
    </div>
  </div></div>`;
  await mountCard($("#ex-host", view), c.html, { title: c.title, ownScripts: c.source === "course" });
  let on = null;
  const showList = (answered) => exerciseRunner($("#gp-list", view), c.exercises, { answered, topic: c.title, count: (t) => { $("#gp-count", view).textContent = t; },
    // (in Tandem the card's exercises are its page card's to submit: each answer, and the set's end, sittingDone)
    sitting: { title: c.title, where: `explainer:${cid}`, href: `#/de/grammar/cards/${cid}/practice` },
    onAnswer: (i, r) => de(`explainers/${cid}/answer`, { ...answerOf(r), i, ok: r.ok }) });
  showList({ ...c.answered });
  $("#gp-restart", view).onclick = async () => {
    try { await de(`explainers/${cid}/restart`, {}); showList({}); $(".page", view).scrollTop = 0; } catch (e) { toast(e.message); }
  };
  const openTab = (t) => {
    on = t;
    $$("#ex-tabs [data-tab]", view).forEach((b) => b.classList.toggle("on", b.dataset.tab === t));
    $$(".gr-panel", view).forEach((x) => (x.hidden = x.dataset.panel !== t));
    history.replaceState(null, "", `#/de/grammar/cards/${cid}${t === "exercises" ? "/practice" : ""}`);
    $(".page", view).scrollTop = 0;
    pageContext.changed();
  };
  $$("#ex-tabs [data-tab]", view).forEach((b) => (b.onclick = () => openTab(b.dataset.tab)));
  $("#ex-ask", view).onclick = () => ask(`About the card "${c.title}": explain the part that matters most for me, with one new example.`);
  const del = $("#ex-del", view);
  if (del) del.onclick = async () => {
    if (!(await confirmDialog({ title: "Delete this explainer?", body: c.title, ok: "Delete", danger: true }))) return;
    try { await de(`explainers/${cid}/delete`, {}); location.hash = "#/de/grammar/cards"; } catch (e) { toast(e.message); }
  };
  const onKey = (e) => {
    if (on === "exercises" || e.metaKey || e.altKey || e.ctrlKey || e.target.closest?.("input, textarea") || !inFront(view.firstElementChild)) return; // (not while asleep behind another card)
    if (e.key === "ArrowRight" && next) location.hash = `#/de/grammar/cards/${next}`;
    if (e.key === "ArrowLeft" && prev) location.hash = `#/de/grammar/cards/${prev}`;
  };
  document.addEventListener("keydown", onKey);
  pageContext.set(() => ({ label: `Deutsch · Card · ${c.title}`, thread: deThread(),
    context: { page: on === "exercises" ? "Deutsch hub: an explainer card's exercises (don't give an answer before they've tried)" : "Deutsch hub: one explainer card", card: c.title, level: c.level, source: c.source, id: c.id,
      rules: c.points.join(", ") || "none", ...(c.exercises.length ? { exercises: $("#gp-count", view)?.textContent || `0 of ${c.exercises.length} done` } : {}),
      says: c.words.slice(0, 1500), ...(on === "exercises" ? exerciseContext() || {} : {}) },
    suggestions: ["Give me 3 quick sentences to try.", ...(c.source === "claude" ? ["Make this card simpler."] : []), "What's the most common mistake here?"] }));
  openTab(tab && c.exercises.length ? "exercises" : "card");
  return { unmount() { document.removeEventListener("keydown", onKey); stopSpeaking(); },
    // Tandem: behind another card, or with the panel closed, the card and its exercises sleep as they are (what was typed
    // in an answer stays); asked for again at its other half, it switches there without being drawn again.
    park() { stopSpeaking(); return true; },
    reroute(hash) {
      const m = /^#\/de\/grammar\/cards\/([a-z0-9-]+)(\/practice)?$/.exec(hash);
      if (!m || m[1] !== cid || (m[2] && !c.exercises.length)) return false;
      const t = m[2] ? "exercises" : "card";
      if (t !== on) openTab(t);
      return true;
    } };
}
