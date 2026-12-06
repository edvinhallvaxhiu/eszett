// Deutsch · Grammar · Cheat sheets: a level's grammar at a glance (content/sheets, deutsch.py sheet_payload), to look
// things up while studying or to print on one A4 page (two for B2 and C1). Opens at the learner's own level. Next to the
// levels, the topic sheets (content/sheets/topics: connectors, prepositions, an exam part's phrases), at their own id.
import { $, $$, esc, icon, ICONS, pageContext, popupMenu, inFront, mayFocus } from "/js/core.js";
import { de, studyKind, deThread, ownKey, plain, LEVEL_NAME } from "./common.js";
import { draft } from "/js/assistant.js";
import { tabs, wireTabs } from "./explainers.js";

/** The sheets' two markers on escaped text: **highlight** and ~~a wrong form~~ (README: nothing else). */
const mark = (s) => esc(s).replace(/\*\*(.+?)\*\*/g, '<b class="sh-hl">$1</b>').replace(/~~(.+?)~~/g, '<s class="sh-wrong">$1</s>');
const pointHref = (ref) => `#/de/grammar/${ref}`; // ("<unit>/<grammar id>")

/** A short cell ("dem / einem") keeps on one line; a long one wraps. */
const nw = (c) => (plain(c).length <= 16 ? ' class="nw"' : "");
const tableHtml = (head, rows, rowhead = true) => `<div class="sh-scroll"><table class="sh-table">
  <thead><tr>${head.map((h) => `<th scope="col">${mark(h)}</th>`).join("")}</tr></thead>
  <tbody>${rows.map((r) => `<tr>${r.map((c, i) => (i === 0 && rowhead ? `<th scope="row"${nw(c)}>${mark(c)}</th>` : `<td${nw(c)}>${mark(c)}</td>`)).join("")}</tr>`).join("")}</tbody></table></div>`;

const BODY = {
  table: (b) => tableHtml(b.head, b.rows, b.rowhead !== false),
  conjugation: (b) => `<div class="sh-scroll"><table class="sh-table sh-conj">
    <thead><tr><th></th>${b.verbs.map((v) => `<th scope="col"><span class="de-text">${mark(v.inf)}</span>${v.en ? `<span class="sh-en">${esc(v.en)}</span>` : ""}</th>`).join("")}</tr></thead>
    <tbody>${b.persons.map((p, i) => `<tr><th scope="row">${mark(p)}</th>${b.verbs.map((v) => `<td>${mark(v.forms[i])}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`,
  positions: (b) => tableHtml(["", ...b.head], b.rows.map((r) => [r.label, ...r.cells])).replace('class="sh-table"', 'class="sh-table sh-pos"'),
  patterns: (b) => `<ul class="sh-patterns">${b.rows.map((r) => `<li>
    ${r.label ? `<span class="sh-label">${mark(r.label)}</span>` : ""}<span class="sh-pattern">${mark(r.pattern)}</span>
    <span class="sh-ex de-text">${mark(r.example)}</span><span class="sh-en">${esc(r.en)}</span></li>`).join("")}</ul>`,
  scale: (b) => `<div class="sh-scale"><span class="sh-end">${mark(b.top)}</span><ol>${b.steps.map((s) => `<li>
    <span class="sh-word de-text">${mark(s.word)}</span><span class="sh-en">${esc(s.en)}</span>${s.example ? `<span class="sh-ex de-text">${mark(s.example)}</span>` : ""}</li>`).join("")}</ol>
    <span class="sh-end">${mark(b.bottom)}</span></div>`,
  contrast: (b) => `<div class="sh-contrast">${b.sides.map((s) => `<div class="sh-side">
    <span class="sh-side-label de-text">${mark(s.label)}</span><span class="sh-rule">${mark(s.rule)}</span>
    <ul>${s.examples.map((x) => `<li class="de-text">${mark(x)}</li>`).join("")}</ul></div>`).join("")}</div>`,
  timeline: (b) => `<ol class="sh-timeline">${b.steps.map((s) => `<li>
    <span class="sh-label">${mark(s.label)}</span><span class="sh-pattern">${mark(s.form)}</span>
    <span class="sh-ex de-text">${mark(s.example)}</span><span class="sh-en">${esc(s.en)}</span></li>`).join("")}</ol>`,
  rules: (b) => `<ul class="sh-rules">${b.items.map((x) => `<li>${mark(x)}</li>`).join("")}</ul>`,
  phrases: (b) => `<ul class="sh-phrases">${b.rows.map((r) => `<li><span class="sh-phrase de-text">${mark(r.de)}</span><span class="sh-en">${esc(r.en)}</span></li>`).join("")}</ul>`,
};

function block(b, titles) {
  const [first, ...rest] = b.points || []; // (a topic sheet's block of phrases or words may link no rule: a plain title)
  const more = rest.filter((r) => titles[r]);
  return `<section class="sh-block" id="sh-${esc(b.id)}" data-type="${esc(b.type)}">
    <header class="sh-head"><h2 class="sh-title de-text">${first ? `<a href="${pointHref(first)}" title="${esc(titles[first] || "Open the rule")}">${mark(b.title)}</a>` : mark(b.title)}</h2>
      <span class="sh-sub">${esc(b.subtitle)}</span></header>
    <span class="sh-kebab"><button type="button" class="icon-btn sh-more-btn" data-block="${esc(b.id)}" aria-haspopup="menu" aria-expanded="false"
      aria-label="More for ${esc(plain(b.title))}" title="Ask Claude or practise">${ICONS.more}</button></span>
    ${(BODY[b.type] || (() => ""))(b)}
    ${b.note ? `<p class="sh-note">${mark(b.note)}</p>` : ""}
    ${more.length ? `<p class="sh-more">Also: ${more.map((r) => `<a href="${pointHref(r)}">${esc(titles[r])}</a>`).join(" · ")}</p>` : ""}
  </section>`;
}

/** A block as plain lines for the assistant's context (its markers read as Markdown: bold, struck through). */
function blockText(b) {
  const rows = {
    table: () => [b.head.join(" | "), ...b.rows.map((r) => r.join(" | "))],
    conjugation: () => [["", ...b.verbs.map((v) => v.inf)].join(" | "), ...b.persons.map((p, i) => [p, ...b.verbs.map((v) => v.forms[i])].join(" | "))],
    positions: () => [b.head.join(" | "), ...b.rows.map((r) => `${r.label}: ${r.cells.join(" | ")}`)],
    patterns: () => b.rows.map((r) => `${r.label ? r.label + ": " : ""}${r.pattern} → ${r.example} (${r.en})`),
    scale: () => [`${b.top} → ${b.bottom}`, ...b.steps.map((s) => `${s.word} (${s.en})${s.example ? ": " + s.example : ""}`)],
    contrast: () => b.sides.map((s) => `${s.label}: ${s.rule}. ${s.examples.join(" ")}`),
    timeline: () => b.steps.map((s) => `${s.label}: ${s.form} → ${s.example} (${s.en})`),
    rules: () => b.items,
    phrases: () => b.rows.map((r) => `${r.de} (${r.en})`),
  }[b.type]?.() || [];
  return [`## ${b.title} (${b.subtitle})`, ...rows, ...(b.note ? [b.note] : [])].join("\n");
}

/** Before printing: the sheet's print look (deutsch.css .sh-print, at the printed width), with the largest type from
    8.2 down to 6 pt that fits its pages. The page box is A4 less 8 mm margins (194 × 281 mm); on two pages the two
    columns run on over the page break, so the sheet's height on screen may be up to `pages` page heights. */
const PAGE_MM = 281, MM = 96 / 25.4;
function fitPrint(sheet, pages) {
  sheet.classList.add("sh-print");
  const limit = pages * PAGE_MM * MM * (pages > 1 ? 0.95 : 0.99); // (a card never splits, so two pages lose a little)
  for (let tenths = 82; tenths >= 60; tenths -= 2) { // (in tenths of a point: no float drift)
    sheet.style.setProperty("--sh-pt", `${tenths / 10}pt`);
    if (sheet.offsetHeight <= limit) break;
  }
}
let focusLevel = false; // a level button was pressed: focus the new sheet's level button once it has rendered
const unfit = (sheet) => { sheet.classList.remove("sh-print"); sheet.style.removeProperty("--sh-pt"); };

/** at: a block to open the sheet at (?block=<id>: Tandem's teacher), brought into view as the page opens. */
export async function render(view, sid, at) {
  studyKind("study");
  let d;
  if (!sid) { // the learner's own level, and the address says which it is (Back goes where they came from)
    const { current } = await de("sheets");
    sid = current.toLowerCase();
    if (inFront(view)) history.replaceState(null, "", `#/de/grammar/sheets/${sid}`); // (not once another page is in front)
  }
  try { d = await de(`sheets/${sid}`); } catch { d = null; }
  const head = (sub) => `<div class="page-head"><div><h1>Grammar</h1><p class="sub">${sub}</p></div>${tabs("sheets")}</div>`;
  if (!d) {
    view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner dr-page gr-page">${head("Cheat sheets")}
      <div class="empty-state">${icon("search")}<h2>There's no such cheat sheet.</h2><a class="btn" href="#/de/grammar/sheets">Open my level's sheet</a></div></div></div>`;
    wireTabs(view);
    pageContext.set(() => ({ label: "Deutsch · Grammar · Cheat sheets", thread: deThread(), context: { page: "Deutsch hub: grammar cheat sheets" } }));
    return;
  }
  const L = d.level, topic = d.kind === "topic", id = d.id; // (id: the level, "a1", or the topic sheet's own)
  const topics = d.topics || [];
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner dr-page gr-page sh-page">
    ${head("Each level's grammar at a glance, and sheets on single topics. Print one, or keep it open while you practise.")}
    <div class="sh-tools">
      <span class="seg small-seg sh-levels" role="group" aria-label="Level">${d.levels.map((x) => {
        const on = !topic && x === L; // (on a topic sheet no level is the one shown)
        return `<button type="button" data-level="${x.toLowerCase()}" class="${on ? "on" : ""}" aria-pressed="${on}"${x === d.current ? ` title="Your level"` : ""}>${x}${x === d.current ? `<span class="sh-mine" aria-label="your level"></span>` : ""}</button>`;
      }).join("")}</span>
      <span class="spacer"></span>
      <button class="btn" id="sh-print">Print</button>
    </div>
    ${topics.length ? `<nav class="sh-topics" aria-label="Topic sheets"><span class="sh-topics-label">Topics</span>${topics.map((t) => `<a href="#/de/grammar/sheets/${esc(t.id)}"${t.id === id ? ` class="on" aria-current="page"` : ""}>${esc(t.title)}</a>`).join("")}</nav>` : ""}
    <article class="sh-sheet" aria-labelledby="sh-h">
      <header class="sh-top"><span class="level-badge lv-${L}">${L}</span>
        <div><h2 class="sh-h de-text" id="sh-h">${esc(d.title)}</h2><p class="sh-tagline">${esc(d.subtitle)} · ${LEVEL_NAME[L] || ""}</p></div></header>
      <div class="sh-grid">${d.blocks.map((b) => block(b, d.point_titles || {})).join("")}</div>
    </article>
  </div></div>`;
  wireTabs(view);
  $$("[data-level]", view).forEach((b) => (b.onclick = () => { focusLevel = true; location.hash = `#/de/grammar/sheets/${b.dataset.level}`; }));
  if (focusLevel) { focusLevel = false; $(".sh-levels .on", view)?.focus(); } // (a level was picked: keep focus on the levels)
  // A table wider than its card scrolls inside it; its cut edge fades while there is more to the right.
  const cut = () => $$(".sh-scroll", view).forEach((s) => s.classList.toggle("sh-cut", s.scrollLeft + s.clientWidth < s.scrollWidth - 2));
  $$(".sh-scroll", view).forEach((s) => s.addEventListener("scroll", cut, { passive: true }));
  cut();
  const ro = new ResizeObserver(cut); // (and again whenever the page changes width)
  ro.observe($(".sh-sheet", view));
  $("#sh-print", view).onclick = () => window.print();
  // ⌘P as well as the button: the sheet takes its print look for the print, and its screen look after.
  const sheet = $(".sh-sheet", view);
  let asleep = false; // (behind another of Tandem's cards: another page is the one printed)
  const before = () => { if (!asleep) fitPrint(sheet, d.pages || 1); }, after = () => unfit(sheet);
  window.addEventListener("beforeprint", before);
  window.addEventListener("afterprint", after);
  const text = d.blocks.map(blockText).join("\n\n");
  // Each block's ⋮ menu: ask the tutor about that block (its content goes with the question, which waits in the box to
  // be changed or sent), or practise it on its own page. (In the sheet, not the block: the columns would split it.)
  let asked = null; // the block last asked about: the tutor's context leads with it
  $$(".sh-more-btn", view).forEach((btn) => (btn.onclick = (e) => {
    const b = d.blocks.find((x) => x.id === btn.dataset.block);
    const menu = popupMenu(btn, [
      { icon: "spark", label: "Ask Claude", onClick: () => { asked = b; pageContext.changed(); draft(`Tell me more about ${plain(b.title)}.`); } },
      { icon: "play", label: "Practice", onClick: () => { location.hash = `#/de/grammar/sheets/${id}/${b.id}/practice`; } },
    ], { host: sheet });
    if (menu && !e.detail) $(".menu-item", menu)?.focus(); // (opened from the keyboard: on its first item)
  }));
  try { // back from a block's practice: that block, in view (or the block the address names)
    const back = sessionStorage.getItem(ownKey("sh.back"));
    sessionStorage.removeItem(ownKey("sh.back"));
    const el = (at && $(`#sh-${at}`, view)) || (back && document.getElementById(`sh-${back}`));
    if (el) { el.scrollIntoView({ block: "center" }); if (!at || mayFocus()) $(".sh-more-btn", el).focus({ preventScroll: true }); }
  } catch {}
  pageContext.set(() => ({ label: `Deutsch · Grammar · Cheat sheet ${topic ? `· ${d.title}` : L}${asked ? ` · ${plain(asked.title)}` : ""}`, thread: deThread(),
    context: { page: topic ? `Deutsch hub: a topic cheat sheet (one topic, for ${L}, on a printable page)` : "Deutsch hub: a grammar cheat sheet (a level's grammar on one printable page)",
      // (the sheet's id and each block's: the tutor's link to a block's practice needs them)
      sheet: `${L}: ${d.title}`, sheet_id: id,
      ...(asked ? { asking_about: `the block "${plain(asked.title)}" (sheet ${id}, block id ${asked.id})`, block: blockText(asked) } : {}),
      learner_level: d.current, blocks: d.blocks.map((b) => `${plain(b.title)} [${b.id}]`).join("; "), content: text.slice(0, 4000),
      topic_sheets: topics.map((t) => `${t.title} [${t.id}]`).join("; ") },
    suggestions: topic ? ["Which part of this sheet matters most for the exam?", "Quiz me on one block of this sheet."]
      : [`Which part of the ${L} sheet should I learn first?`, "Explain the word order block with new examples."] }));
  return { unmount() { ro.disconnect(); window.removeEventListener("beforeprint", before); window.removeEventListener("afterprint", after); },
    park() { asleep = true; }, unpark() { asleep = false; cut(); } }; // (Tandem: a sheet stays open on its card, where it was read)
}
