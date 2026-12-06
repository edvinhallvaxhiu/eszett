// Deutsch · Dictionary: the offline German dictionary (app/dictionary.py, Wiktionary's data). Search by a German word
// or any of its forms, by English meaning, or by a guess at the spelling; an entry shows its meanings with examples,
// its forms (conjugation, cases, declension) and its related words. Reading only: it writes nothing.
// The same search over any page: lookup.js (⌘K).
import { $, esc, icon, ICONS, bar, toast, kbd, pageContext } from "/js/core.js";
import { de, sayBtn, stopSpeaking, studyKind, deThread } from "./common.js";

const EXAMPLES = ["gehen", "ging", "Häuser", "train station", "Schmeterling", "besser"];
const VIA = { form: (r) => `form: ${esc(r.matched)}`, alike: () => "similar", part: (r) => (r.matched ? `from: ${esc(r.matched)}` : "in your phrase") };
const link = (w) => `<a class="dict-link de-text" href="#/de/dict/${encodeURIComponent(w)}" data-w="${esc(w)}">${esc(w)}</a>`;
const links = (ws) => ws.map(link).join(", ");
const FIRST = 4; // (meanings shown before "more": the forms stay within reach)
let lastQuery = ""; // (what was typed, kept between visits to the page)

/* ---------- an entry and a result row: this page's, and the quick lookup's (lookup.js) ---------- */
/** The rows of a search's results, the one at `at` highlighted. */
export const resultRows = (rows, at) => `<div class="dict-rows">${rows.map((r, i) =>
  `<a class="dict-row${i === at ? " on" : ""}" href="#/de/dict/${encodeURIComponent(r.word)}" data-w="${esc(r.word)}">
    <span class="dict-w de-text">${r.article ? `<span class="muted">${esc(r.article)}</span> ` : ""}${esc(r.word)}</span>
    <span class="dict-g muted">${esc(r.gloss)}</span>
    <span class="dict-k">${VIA[r.via] ? `<span class="chip">${VIA[r.via](r)}</span>` : ""}<span class="muted small">${esc(r.kind)}</span></span></a>`).join("")}</div>`;
const table = (t) => `<div class="dict-table-wrap"><table class="dict-table">${t.head.some(Boolean) ? `<thead><tr>${t.head.map((h) => `<th>${esc(h)}</th>`).join("")}</tr></thead>` : ""}
  <tbody>${t.rows.map((r) => `<tr>${r.map((c, i) => (i ? `<td class="de-text">${esc(c) || "–"}</td>` : `<th>${esc(c)}</th>`)).join("")}</tr>`).join("")}</tbody></table></div>`;
const sense = (s) => `<li><div class="dict-gloss">${s.labels.length ? `<span class="dict-labels">${s.labels.map((l) => esc(l.replace(/-/g, " "))).join(", ")}</span> ` : ""}${esc(s.gloss)}</div>
  ${s.examples.map(([d, en]) => `<div class="learn-ex">${sayBtn(d, "Listen to the example")}<span><span class="de-text">${esc(d)}</span><br><span class="muted small">${esc(en)}</span></span></div>`).join("")}
  ${s.synonyms.length ? `<div class="dict-rel small"><span class="muted">Same:</span> ${links(s.synonyms)}</div>` : ""}
  ${s.antonyms.length ? `<div class="dict-rel small"><span class="muted">Opposite:</span> ${links(s.antonyms)}</div>` : ""}</li>`;
export const entryCard = (e) => {
  const head = (e.article ? e.article.split(" / ")[0] + " " : "") + e.word;
  const [first, ...rest] = e.tables;
  const more = rest.length ? `<details class="dict-more"><summary>${e.pos === "verb" ? "More tenses and moods" : "More forms"}</summary>${rest.map((t) => `<h4>${esc(t.title)}</h4>${table(t)}`).join("")}</details>` : "";
  const rel = [["Same meaning", e.synonyms], ["Opposite", e.antonyms], ["Built from it", e.derived], ["Related", e.related]].filter(([, ws]) => ws.length);
  return `<section class="card dict-card">
    <div class="dict-head"><h2 class="de-text">${e.article ? `<span class="dict-art">${esc(e.article)}</span> ` : ""}${esc(e.word)}</h2>${sayBtn(head)}
      <span class="chip">${esc(e.kind)}</span>${e.ipa ? `<span class="muted dict-ipa">${esc(e.ipa)}</span>` : ""}</div>
    ${Object.keys(e.main).length ? `<div class="dict-main">${Object.entries(e.main).map(([k, v]) => `<span><span class="muted small">${esc(k)}</span> <span class="de-text">${esc(v)}</span></span>`).join("")}</div>` : ""}
    <ol class="dict-senses">${e.senses.slice(0, FIRST).map(sense).join("")}</ol>
    ${e.senses.length > FIRST ? `<details class="dict-more"><summary>${e.senses.length - FIRST} more meaning${e.senses.length - FIRST === 1 ? "" : "s"}</summary><ol class="dict-senses" start="${FIRST + 1}">${e.senses.slice(FIRST).map(sense).join("")}</ol></details>` : ""}
    ${first ? `<h3>${esc(e.pos === "verb" ? "Conjugation" : first.title)}</h3>${table(first)}${more}` : ""}
    ${rel.map(([name, ws]) => `<div class="dict-rel"><span class="muted small">${name}</span><div>${links(ws)}</div></div>`).join("")}
    ${e.origin ? `<p class="dict-origin muted small"><b>Origin.</b> ${esc(e.origin)}</p>` : ""}
  </section>`;
};

export async function render(view, word) {
  studyKind("study");
  let live = true, seq = 0, timer = 0, poll = 0;
  const status = await de("dict");
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow dict-page">
    <div class="page-head"><div><h1>Dictionary</h1><p class="sub" id="dict-sub"></p></div></div>
    <div id="dict-body"></div>
  </div></div>`;
  const body = $("#dict-body", view), sub = $("#dict-sub", view);

  /* ---------- the one-time download ---------- */
  const setup = (st) => {
    sub.textContent = "German words with their meanings, forms and examples. Works offline once downloaded.";
    const busy = st.state === "downloading" || st.state === "building";
    body.innerHTML = `<section class="card dict-setup">
      <h3>${busy ? (st.state === "downloading" ? "Downloading…" : "Building the dictionary…") : st.outdated ? "The dictionary needs rebuilding" : "Download the dictionary"}</h3>
      ${busy ? `<div class="dict-progress">${bar(st.progress)}<span class="muted small">${Math.round(st.progress * 100)}%</span></div>`
        : `<p class="muted">About 100,000 German words from Wiktionary: meanings, examples, every verb's conjugation, every noun's cases. A ${st.size_mb} MB download, once; it takes about a minute and then works offline.</p>
          ${st.error ? `<p class="dict-error">${icon("alert")}It didn't finish: ${esc(st.error)}</p>` : ""}
          <div><button class="btn primary" id="dict-get">${ICONS.arrowDown}Download</button></div>`}
    </section>`;
    $("#dict-get", body)?.addEventListener("click", async () => {
      try { watch(await de("dict/setup", {})); } catch (e) { toast(e.message); }
    });
  };
  const watch = (st) => {
    clearTimeout(poll);
    if (!live) return;
    if (st.state === "ready") return ready(st);
    setup(st);
    if (st.state !== "missing") poll = setTimeout(async () => { try { watch(await de("dict")); } catch { watch({ state: "missing", error: "The app stopped answering.", size_mb: 100 }); } }, 800);
  };

  /* ---------- search and entries ---------- */
  function ready(st) {
    sub.innerHTML = `${st.entries.toLocaleString("en")} German words, offline. ${kbd("mod", "K")} looks a word up from any page.`;
    body.innerHTML = `<div class="search dict-search"><span class="ic">${ICONS.search}</span>
        <input id="dict-q" type="search" placeholder="A German word or any form of it, or English…" autocomplete="off" autocapitalize="off" spellcheck="false">
        <button class="icon-btn dict-clear" type="button" title="Clear" aria-label="Clear the search">${ICONS.x}</button></div>
      <div id="dict-results" hidden></div>
      <div id="dict-entry"></div>`;
    const input = $("#dict-q", body), results = $("#dict-results", body), entry = $("#dict-entry", body);
    let rows = [], at = -1, shown = null; // (shown: the query the rows on screen answer)

    const hint = () => { entry.innerHTML = `<div class="empty-state compact">${icon("library")}<p class="muted">Type a word. A form finds its word, English finds the German, and a misspelling finds what you meant.</p>
      <div class="chips">${EXAMPLES.map((w) => `<button class="fchip" type="button" data-try="${esc(w)}">${esc(w)}</button>`).join("")}</div></div>`; };
    const mark = () => results.querySelectorAll(".dict-row").forEach((el, i) => el.classList.toggle("on", i === at));
    const paintResults = (d) => {
      rows = d.results;
      shown = d.asked;
      at = rows.length ? 0 : -1;
      results.hidden = false;
      if (!rows.length) { results.innerHTML = `<p class="muted dict-none">Nothing found for “${esc(d.query)}”.</p>`; return; }
      const guess = rows.every((r) => r.via === "alike");
      results.innerHTML = `${guess ? `<p class="muted small dict-guess">No exact match. Did you mean:</p>` : ""}${resultRows(rows, at)}`;
    };
    const search = async (now = false) => {
      const q = input.value.trim(), mine = ++seq;
      lastQuery = q;
      clearTimeout(timer);
      if (!q) { results.hidden = true; results.innerHTML = ""; rows = []; shown = null; if (!entry.dataset.word) hint(); return false; }
      const run = async () => { // → whether these results are now the ones on screen
        try {
          const d = await de("dict/search?q=" + encodeURIComponent(q));
          if (live && mine === seq) { paintResults({ ...d, asked: q }); return true; }
        } catch (e) { if (live && mine === seq) toast(e.message); }
        return false;
      };
      if (now) return run();
      timer = setTimeout(run, 140);
      return false;
    };

    /** Show a word's entries. A word the dictionary doesn't have (a link to one, an old address) becomes a search. */
    const show = async (w, { push = true } = {}) => {
      const mine = ++seq;
      clearTimeout(timer);
      stopSpeaking();
      let d;
      try { d = await de("dict/word?w=" + encodeURIComponent(w)); } catch (e) { toast(e.message); return; }
      if (!live || mine !== seq) return;
      if (!d.entries.length) { // (the entry on screen stays, and so the address stays true)
        input.value = w;
        await search(true);
        if (live) $(".page", view).scrollTop = 0;
        return;
      }
      results.hidden = true;
      w = d.entries[0].word; // (as the dictionary spells it: haus → Haus)
      entry.dataset.word = w;
      const also = d.entries[0].also || [];
      entry.innerHTML = d.entries.map(entryCard).join("") + (also.length ? `<p class="muted small dict-also">Also: ${links(also)}</p>` : "")
        + `<p class="muted small dict-source">From <a href="https://en.wiktionary.org/wiki/${encodeURIComponent(w)}#German" target="_blank" rel="noopener">Wiktionary</a>, CC BY-SA.</p>`;
      // (the assistant's view, Tandem's teacher's too: the word on screen and its first meanings)
      const e0 = d.entries[0];
      pageContext.set(() => ({ label: `Deutsch · Dictionary · ${w}`, thread: deThread(), context: { page: "Deutsch hub: the Dictionary (offline, Wiktionary's data)",
        word: `${e0.article ? e0.article.split(" / ")[0] + " " : ""}${w} (${e0.kind}): ${e0.senses.slice(0, 3).map((x) => x.gloss).join("; ")}` } }));
      const hash = "#/de/dict/" + encodeURIComponent(w);
      if (location.hash !== hash) history[push ? "pushState" : "replaceState"](null, "", hash); // (Back returns to the word before)
      $(".page", view).scrollTop = 0;
    };

    input.addEventListener("input", () => search());
    input.addEventListener("focus", () => { if (rows.length && input.value.trim()) results.hidden = false; });
    input.addEventListener("keydown", (e) => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        if (!rows.length || results.hidden) return;
        e.preventDefault();
        at = (at + (e.key === "ArrowDown" ? 1 : -1) + rows.length) % rows.length;
        mark();
        results.querySelector(".dict-row.on")?.scrollIntoView({ block: "nearest" });
      } else if (e.key === "Enter") {
        e.preventDefault();
        const open = () => { if (live && rows[at]) show(rows[at].word); };
        if (shown === input.value.trim() && !results.hidden && rows.length) { clearTimeout(timer); open(); } // (the highlighted row)
        else search(true).then((ok) => { if (ok) open(); });
      } else if (e.key === "Escape" && !results.hidden) { e.preventDefault(); results.hidden = true; } // (a second Escape clears the field)
    });
    body.addEventListener("click", (e) => {
      if (e.target.closest(".dict-clear")) { input.value = ""; search(); input.focus(); return; }
      const t = e.target.closest("[data-try]");
      if (t) { input.value = t.dataset.try; input.focus(); search(true); return; }
      const a = e.target.closest("a[data-w]");
      if (!a || e.metaKey || e.ctrlKey) return;
      e.preventDefault();
      show(a.dataset.w);
    });

    if (word) { input.value = lastQuery; show(word, { push: false }); } else { hint(); if (lastQuery) { input.value = lastQuery; search(true); } }
    input.focus({ preventScroll: true });
  }

  watch(status);
  return { unmount() { live = false; clearTimeout(timer); clearTimeout(poll); stopSpeaking(); } };
}
