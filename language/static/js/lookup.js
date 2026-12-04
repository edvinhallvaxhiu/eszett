// Deutsch · Quick lookup (⌘K / Ctrl+K): the dictionary in a panel over any page. Type a word (or select one on the
// page first), ↑↓ to choose, Enter to read the entry here, ⌘Enter for its full page. Esc closes; the × empties the box.
// What was opened while the panel is up (results, entries, the words linked from them) is a history: ⌘[ / ⌘] or the
// arrows go back and forward through it.
// The search and the entries are the Dictionary page's (dict.js, app/dictionary.py). Reading only.
import { $, el, esc, ICONS, isMac, modKey, kbd, go, toast } from "/js/core.js";
import { de, stopSpeaking } from "./common.js";
import { entryCard, resultRows } from "./dict.js";

const MOD = isMac ? "⌘" : "Ctrl+";
let panel = null; // (the one on screen)

export function toggleLookup() {
  if (panel) return panel.close();
  const own = $("#dict-q"); // (on the Dictionary page its own search box is the lookup)
  if (own) { own.focus(); own.select(); return; }
  if (/^#\/de\/dict(\/|$)/.test(location.hash)) return; // (that page, still setting up)
  panel = open();
}

/** What is selected on the page, when it could be a word or a short phrase to look up. */
function selected() {
  const a = document.activeElement;
  let s = "";
  try { if (a?.matches?.("input:not([type=password]), textarea") && a.selectionEnd > a.selectionStart) s = a.value.slice(a.selectionStart, a.selectionEnd); } catch { /* (an input without a selection) */ }
  s = (s || String(window.getSelection?.() || "")).trim();
  return s.length <= 60 && !/[\n\r]/.test(s) ? s : "";
}

function open() {
  const first = selected(), before = document.activeElement;
  const node = el(`<div class="modal-back lookup-back"><div class="lookup" role="dialog" aria-modal="true" aria-label="Look up a word">
    <div class="lookup-top"><div class="lookup-nav" hidden>
      <button class="icon-btn" type="button" data-hist="-1" title="Back (${MOD}[)" aria-label="Back">${ICONS.arrowLeft}</button>
      <button class="icon-btn" type="button" data-hist="1" title="Forward (${MOD}])" aria-label="Forward">${ICONS.arrowRight}</button></div>
    <div class="search lookup-search"><span class="ic">${ICONS.search}</span>
      <input id="lookup-q" type="search" role="combobox" aria-label="Look up a word" aria-autocomplete="list" aria-controls="lookup-body" aria-expanded="false" placeholder="Look up a German word, any form of it, or English…" autocomplete="off" autocapitalize="off" spellcheck="false">
      <button class="icon-btn dict-clear" type="button" title="Clear" aria-label="Clear the search">${ICONS.x}</button></div></div>
    <div class="lookup-body" id="lookup-body"></div>
    <div class="lookup-foot muted small" id="lookup-foot"></div>
  </div></div>`);
  const input = $("#lookup-q", node), body = $("#lookup-body", node), foot = $("#lookup-foot", node), nav = $(".lookup-nav", node);
  // The session's history: results views { q, at } and entries { q, w }, hist[pos] the one last opened. `off`: the
  // screen has moved on from it (the query was edited), so Back returns to it.
  const hist = [];
  let pos = -1, off = false, want = null; // (want: the place a step still loading is heading for, so a second press counts from there)
  let live = true, seq = 0, timer = 0, rows = [], at = -1, shown = null, word = "", edited = false, ready = false; // (edited: the query changed since the entry on screen was opened)

  const close = () => {
    if (!live) return;
    live = false;
    panel = null;
    clearTimeout(timer);
    document.removeEventListener("keydown", onKey, true);
    window.removeEventListener("hashchange", close);
    quiet();
    node.remove();
    if (before?.isConnected && before !== document.body) before.focus?.({ preventScroll: true });
  };
  const quiet = () => { if (node.querySelector("[data-say].on")) stopSpeaking(); }; // (only a clip started here: the page's own audio plays on)
  const canBack = () => (off ? pos >= 0 : pos > 0), canFwd = () => pos < hist.length - 1;
  const keys = (...ks) => {
    if (canBack() || canFwd()) ks.splice(-1, 0, [["mod", "["], "back"], [["mod", "]"], "forward"]);
    foot.innerHTML = ks.map(([k, what]) => `<span>${kbd(...k)} ${what}</span>`).join("");
    nav.hidden = !hist.length;
    const [b, f] = nav.children;
    b.disabled = !canBack(); f.disabled = !canFwd();
  };
  /** Keep where the view on screen was scrolled to (and which row was lit), for coming back to it. */
  const leave = () => { const v = !off && hist[pos]; if (v) { v.top = body.scrollTop; if (!v.w) v.at = at; } };
  /** A view opened by the reader: it follows the current one, and what was ahead of that is dropped. */
  const visit = (v) => {
    const cur = hist[pos];
    if (cur && !cur.w === !v.w && (v.w ? cur.w === v.w : cur.q === v.q)) { off = false; return; } // (the same one again)
    hist.length = pos + 1; hist.push(v); pos = hist.length - 1; off = false;
  };
  /** Back (-1) or forward (1) through what was opened. */
  const step = async (d) => {
    const from = want ?? pos, stay = want === null && off; // (stay: Back returns to the view the edited search left)
    const i = d < 0 && stay ? from : from + d, v = hist[i];
    if (!v) return;
    if (want === null) leave();
    want = i;
    if (v.w) return read(v.w, i);
    const mine = ++seq;
    clearTimeout(timer);
    let r;
    try { r = await de("dict/search?q=" + encodeURIComponent(v.q)); } catch (e) { if (live && mine === seq) { want = null; toast(e.message); } return; }
    if (!live || mine !== seq) return;
    want = null;
    quiet();
    pos = i; off = false; edited = false;
    input.value = v.q;
    rows = r.results; shown = v.q; at = rows.length ? Math.min(v.at || 0, rows.length - 1) : -1;
    paint();
    body.scrollTop = v.top || 0;
    mark();
  };
  const hint = () => {
    word = "";
    input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant");
    body.innerHTML = `<p class="muted lookup-hint">A form finds its word (<i>ging</i>), English finds the German (<i>train station</i>), and a misspelling finds what you meant.</p>`;
    keys([["esc"], "close"]);
  };
  const paint = () => { // (the results)
    word = "";
    if (!rows.length) { input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant"); body.innerHTML = `<p class="muted lookup-hint" role="status">Nothing found for “${esc(shown)}”.</p>`; keys([["esc"], "close"]); return; }
    body.innerHTML = `${rows.every((r) => r.via === "alike") ? `<p class="muted small dict-guess">No exact match. Did you mean:</p>` : ""}${resultRows(rows, at)}`;
    body.scrollTop = 0;
    mark();
    keys([["↑", "↓"], "choose"], [["enter"], "read"], [["mod", "enter"], "full page"], [["esc"], "close"]);
  };
  const search = async (now = false) => { // → whether these results are now the ones on screen
    const q = input.value.trim(), mine = ++seq;
    clearTimeout(timer);
    want = null;
    if (!ready) return false;
    if (!q) { rows = []; at = -1; shown = null; hint(); return false; }
    const run = async () => {
      try {
        const d = await de("dict/search?q=" + encodeURIComponent(q));
        if (!live || mine !== seq) return false;
        rows = d.results; at = rows.length ? 0 : -1; shown = q;
        paint();
        return true;
      } catch (e) { if (live && mine === seq) toast(e.message); }
      return false;
    };
    if (now) return run();
    return new Promise((done) => { timer = setTimeout(() => run().then(done), 120); });
  };
  /** Read a word's entries here. A word the dictionary doesn't have (a link to one) becomes a search. */
  const read = async (w, to = -1) => { // (to: the place in the history being returned to; none for a word newly opened)
    const mine = ++seq;
    clearTimeout(timer);
    let d;
    if (to < 0) want = null;
    try { d = await de("dict/word?w=" + encodeURIComponent(w)); } catch (e) { if (live && mine === seq) { want = null; toast(e.message); } return; }
    if (!live || mine !== seq) return;
    want = null;
    if (!d.entries.length) { if (to < 0) leave(); input.value = w; edited = true; off = hist.length > 0; search(true); return; }
    quiet();
    if (to >= 0) { pos = to; off = false; input.value = hist[to].q; }
    else {
      leave();
      if (!word && shown && rows.length) { visit({ q: shown, at }); hist[pos].at = at; hist[pos].top = body.scrollTop; } // (the results it was picked from)
      visit({ q: input.value.trim() || d.entries[0].word, w: d.entries[0].word });
    }
    word = d.entries[0].word;
    edited = false;
    input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant");
    const also = d.entries[0].also || [];
    body.innerHTML = `<div class="lookup-entry">${d.entries.map(entryCard).join("")}${also.length ? `<p class="muted small dict-also">Also: ${also.map((x) => `<a class="dict-link de-text" href="#/de/dict/${encodeURIComponent(x)}" data-w="${esc(x)}">${esc(x)}</a>`).join(", ")}</p>` : ""}
      <p class="muted small dict-source"><a href="#/de/dict/${encodeURIComponent(word)}" data-full>Open in the Dictionary</a> · From Wiktionary, CC BY-SA.</p></div>`;
    body.scrollTop = (to >= 0 && hist[to].top) || 0;
    keys([["mod", "enter"], "full page"], [["esc"], "close"]);
  };
  const full = (w) => { close(); go("#/de/dict/" + encodeURIComponent(w)); };
  /** Show which row Enter opens, to the eye and to a screen reader. */
  const mark = (scroll = true) => {
    body.querySelector(".dict-rows")?.setAttribute("role", "listbox");
    body.querySelectorAll(".dict-row").forEach((r, i) => {
      r.id = "lookup-opt-" + i;
      r.setAttribute("role", "option");
      r.setAttribute("aria-selected", String(i === at));
      r.classList.toggle("on", i === at);
    });
    input.setAttribute("aria-expanded", String(rows.length > 0));
    if (at >= 0) input.setAttribute("aria-activedescendant", "lookup-opt-" + at); else input.removeAttribute("aria-activedescendant");
    if (scroll) body.querySelector(".dict-row.on")?.scrollIntoView({ block: "nearest" });
  };
  const CONTROL = ".lookup button, .lookup a, .lookup summary";

  // Every key is the panel's while it is open: the page under it (a review card's shortcuts, a dialog's Esc) hears none.
  function onKey(e) {
    const hop = !e.shiftKey && (modKey(e) && (isMac || !e.altKey) ? { "[": -1, "]": 1 }[e.key] : !isMac && e.altKey && !e.ctrlKey ? { ArrowLeft: -1, ArrowRight: 1 }[e.key] : 0);
    if (hop) { e.preventDefault(); e.stopPropagation(); if (!e.repeat) step(hop); return; } // (the panel's own history, not the page's)
    if (modKey(e) && e.key !== "Enter") { // (⌘K closes it, ⌘C copies; the assistant's ⌘J / ⌘I waits until the panel is closed)
      if (/^[ji]$/i.test(e.key)) { e.preventDefault(); e.stopPropagation(); }
      return;
    }
    e.stopPropagation();
    if (e.isComposing) return;
    if (e.key === "Tab") { // (focus stays in the panel: the page under it is out of reach)
      const f = [...node.querySelectorAll("input:not(:disabled), a[href], button:not(:disabled), summary")].filter((x) => x.offsetParent !== null);
      const i = f.indexOf(document.activeElement);
      if (i < 0 || i === (e.shiftKey ? 0 : f.length - 1)) { e.preventDefault(); (f[e.shiftKey ? f.length - 1 : 0] || input).focus(); }
      return;
    }
    const typing = document.activeElement === input, onControl = !!document.activeElement?.closest?.(CONTROL);
    if (e.key === "Escape") {
      e.preventDefault();
      close();
    } else if (e.key === "Enter" && (modKey(e) || !onControl)) { // (on a link or a button, Enter is that control's)
      e.preventDefault();
      const fullPage = modKey(e);
      const entry = edited ? "" : word; // (an entry is the current one only until the query is edited)
      const pick = () => { const w = entry || document.activeElement?.closest?.(".lookup .dict-row")?.dataset.w || rows[at]?.word; if (live && w) (fullPage ? full : read)(w); };
      if (entry || (shown === input.value.trim() && rows.length)) { clearTimeout(timer); pick(); } // (the entry open, or the highlighted row)
      else if (ready) search(true).then((ok) => { if (ok) pick(); });
    } else if ((e.key === "ArrowDown" || e.key === "ArrowUp") && !word && rows.length) {
      e.preventDefault();
      at = (at + (e.key === "ArrowDown" ? 1 : -1) + rows.length) % rows.length;
      mark();
    } else if (!typing && e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey && !onControl) {
      input.focus(); // (typing anywhere in the panel goes on in the search box)
    }
  }

  input.addEventListener("input", () => { leave(); edited = true; off = hist.length > 0; search(); });
  body.addEventListener("mousemove", (e) => { // (the pointer moves the highlight too: one row looks chosen, and it is the one Enter opens)
    const r = !word && e.target.closest?.(".dict-row");
    const i = r ? [...body.querySelectorAll(".dict-row")].indexOf(r) : -1;
    if (i >= 0 && i !== at) { at = i; mark(false); }
  });
  node.addEventListener("mousedown", (e) => { if (e.target === node) close(); else if (e.target.closest(".lookup-nav")) e.preventDefault(); }); // (the arrows never take the caret from the box)
  node.addEventListener("click", (e) => {
    if (e.target.closest("[data-say]")) return; // (common.js plays it)
    const h = e.target.closest("[data-hist]");
    if (h) { step(+h.dataset.hist); input.focus(); return; }
    if (e.target.closest(".dict-clear")) { leave(); input.value = ""; edited = true; off = hist.length > 0; quiet(); search(); input.focus(); return; }
    const a = e.target.closest("a[href^='#/de/dict/'], [data-go]");
    if (!a) return;
    if (a.dataset.go) { e.preventDefault(); close(); go(a.dataset.go); return; }
    if (e.metaKey || e.ctrlKey || e.shiftKey) return; // (a modified click is the browser's)
    e.preventDefault();
    if (a.hasAttribute("data-full")) full(word); else read(a.dataset.w);
  });
  document.addEventListener("keydown", onKey, true);
  window.addEventListener("hashchange", close); // (the page changed under it)
  $("#modal-root").appendChild(node);
  input.value = first;
  input.focus();
  input.select();
  keys([["esc"], "close"]);

  de("dict").then((st) => {
    if (!live) return;
    if (st.state !== "ready") {
      input.disabled = true;
      body.innerHTML = `<div class="lookup-hint"><p class="muted">${st.state === "downloading" || st.state === "building" ? "The dictionary is still being set up." : "The dictionary isn't downloaded yet. It is a one-time download of about " + esc(st.size_mb) + " MB."}</p>
        <button class="btn primary" type="button" data-go="#/de/dict">Open the Dictionary</button></div>`;
      $("[data-go]", body).focus();
      return;
    }
    ready = true;
    if (input.value.trim()) search(true); else hint();
  }, (e) => { if (live) { toast(e.message); close(); } });

  return { close };
}
