// Deutsch · Word bank: a level's words beyond its units, in themed packs, learnt like a unit's words and then in Review.
import { $, $$, esc, ICONS, pageContext, ring, refreshBadges, go, inFront } from "/js/core.js";
import { de, sayBtn, wordLine, foldText, studyKind, deThread, LEVEL_NAME, stopSpeaking, handInSpot, inTandem } from "./common.js";
import { learnSession, newBatch, learnBtns, batchFor, batchEnded, afterBatch } from "./unit.js";

const row = (w, known, pack) => `<div class="word-row ${known.has(w.de) ? "known" : ""}" data-q="${esc(foldText([w.de, w.plural, w.en, w.ex, w.ex_en].join(" ")))}">
    ${sayBtn(w.de)}<span class="w-de">${wordLine(w)}</span><span class="w-en muted">${esc(w.en)}${pack ? ` <a class="small" href="#/de/words/${esc(pack.level)}/${esc(pack.id)}">${esc(pack.title)}</a>` : ""}</span>
    <span class="w-ex small"><span class="de-text">${esc(w.ex)}</span> ${sayBtn(w.ex, "Listen to the example")}</span>
    <span class="w-ok">${known.has(w.de) ? ICONS.check : ""}</span></div>`;

/** A pack's own list, filtered in place as the learner types. */
function search(view) {
  $("#bank-q", view).addEventListener("input", (e) => {
    const q = foldText(e.target.value.trim());
    $$(".word-row", view).forEach((r) => { r.hidden = !!q && !r.dataset.q.includes(q); });
  });
}

export async function render(view, L, packId) {
  studyKind("study");
  const d = await de(`wordbank/${L}`);
  const known = new Set(d.known);
  const pack = packId && d.packs.find((p) => p.id === packId);
  if (packId && !pack) { view.innerHTML = `<div class="page"><div class="page-inner"><p>No such pack.</p></div></div>`; return; }
  const seen = (p) => p.words.filter((w) => known.has(w.de)).length;
  if (pack) return renderPack(view, L, pack, known, d.new_words);
  const all = d.packs.reduce((n, p) => n + p.words.length, 0);
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner">
    <a class="back top" href="#/de/path">${ICONS.arrowLeft}Course</a>
    <div class="page-head"><div><h1>Word bank ${L}</h1>
      <p class="sub">${all.toLocaleString("en")} more ${LEVEL_NAME[L].toLowerCase()} words in themed packs · ${d.known.length} learned</p></div></div>
    <div class="filter-bar"><div class="search">${ICONS.search}
      <input id="bank-q" type="search" placeholder="Search all ${L} words (German or English)…" autocomplete="off" spellcheck="false"></div><span class="muted small" id="bank-n" hidden></span></div>
    <section class="card" id="bank-hits-card" hidden><div class="word-table" id="bank-hits"></div></section>
    <div class="unit-grid" id="bank-packs">${d.packs.map((p) => { const k = seen(p);
      return `<a class="unit-card ${k >= p.words.length ? "mastered" : ""}" href="#/de/words/${L}/${esc(p.id)}"><div class="week-top"><span class="week-n">${p.words.length} words</span>${k >= p.words.length ? `<span class="chip ok">${ICONS.check}learned</span>` : k ? ring(k / p.words.length, 22, 3) : ""}</div>
        <span class="week-title">${esc(p.title)}</span><span class="muted small">${esc(p.title_en)}</span></a>`; }).join("")}</div>
  </div></div>`;
  // The hits are made from the words when a search is typed (thousands of hidden rows on every visit, C1 has 3,300, would
  // be built and then walked on each keystroke).
  const words = d.packs.flatMap((p) => p.words.map((w) => ({ w, pack: { ...p, level: L }, q: foldText([w.de, w.plural, w.en, w.ex, w.ex_en].join(" ")) })));
  $("#bank-q", view).addEventListener("input", (e) => {
    const q = foldText(e.target.value.trim());
    const hits = q ? words.filter((x) => x.q.includes(q)) : [];
    $("#bank-hits", view).innerHTML = hits.map((x) => row(x.w, known, x.pack)).join("");
    $("#bank-hits-card", view).hidden = !hits.length;
    $("#bank-packs", view).hidden = !!q;
    $("#bank-n", view).textContent = q ? `${hits.length} found` : "";
    $("#bank-n", view).hidden = !q;
  });
  // (Tandem's teacher: a count and the lookup that lists the packs with their ids, R45; the tutor outside it: their titles)
  pageContext.set(() => ({ label: `Deutsch · Word bank ${L}`, thread: deThread(), context: { page: `The ${L} word bank: its themed packs`,
      packs: inTandem() ? `${d.packs.length} packs, ${d.packs.filter((p) => seen(p)).length} started; ${d.packs.reduce((n, p) => n + seen(p), 0)} of `
        + `${d.packs.reduce((n, p) => n + p.words.length, 0)} words learned (ids and each pack's progress: look_up word_bank level ${L})`
        : d.packs.map((p) => p.title).join(", ") },
    suggestions: ["Which pack should I start with?", "How many words do I need for this level?"] }));
}

function renderPack(view, L, pack, known, nw) {
  const unseen = pack.words.filter((w) => !known.has(w.de));
  const today = newBatch(unseen, nw);
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner unit-body">
    <a class="back top" href="#/de/words/${L}">${ICONS.arrowLeft}Word bank ${L}</a>
    <section class="card words-intro"><div class="card-head"><h3>${esc(pack.title)}</h3><span class="muted small">${pack.words.length - unseen.length}/${pack.words.length} learned</span></div>
      <p class="muted small">${esc(pack.title_en)}. You'll hear each word, see it in a sentence, then type it from the English. Each is saved as you go, and then comes back in Review.</p>
      <div class="row-gap">${unseen.length ? learnBtns(today, false) : `<span class="chip ok">${ICONS.check}All learned</span>`}</div>${afterBatch(`pack:${pack.id}`) ? handInSpot({ below: true }) : ""}
      ${today.note ? `<p class="muted small">${today.note}</p>` : ""}</section>
    <div id="learn-host"></div>
    <section class="card word-list-card"><div class="card-head"><div class="search">${ICONS.search}
      <input id="bank-q" type="search" placeholder="Search this pack…" autocomplete="off" spellcheck="false"></div></div>
      <div class="word-table">${pack.words.map((w) => row(w, known)).join("")}</div></section>
  </div></div>`;
  search(view);
  let off = null, learning = ""; // (learning: where a batch under way stands, for the teacher and the tutor)
  const host = $("#learn-host", view);
  $("#learn", view)?.addEventListener("click", (e) => { off = learnSession(host, {
    intro: $(".words-intro", view),
    onState: (line) => { learning = line; pageContext.changed(); },
    post: (results, extra) => de(`wordbank/${pack.id}/words`, { results, ...extra }),
    // Painted again through the router, and only while this page is still the one on screen.
    done: () => { refreshBadges(); if (host.isConnected && inFront(host)) { batchEnded(`pack:${pack.id}`); go(location.hash); } } }, batchFor(e.currentTarget, today, unseen)); });
  pageContext.set(() => ({ label: `Deutsch · ${pack.title}`, thread: deThread(), context: { page: `Word bank pack ${pack.title} (${L})`, words: pack.words.map((w) => `${w.de} = ${w.en}`).join("; "),
      learned: `${pack.words.length - unseen.length} of ${pack.words.length}; ${unseen.length ? `the Learn button offers ${today.batch.length || "5 (past today's new words, their choice)"}` : "all learned"}`,
      ...(today.note ? { new_words_today: today.note } : {}), ...(learning ? { learning } : {}) },
    suggestions: ["Quiz me on these words.", "Make a short story with these words."] }));
  // (the router calls unmount: leaving mid-session saves what was learnt and drops the session's key handler. Tandem:
  // behind another card, or with the panel closed, a batch under way sleeps where it is, its voice stopped, as a unit's
  // words step does)
  return { unmount() { off?.(); stopSpeaking(); }, park() { stopSpeaking(); return true; } };
}
