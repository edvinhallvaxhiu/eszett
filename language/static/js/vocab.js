// Deutsch · Vocabulary: every word of the course, searchable, with its article, plural and how strong it is; and card
// exercises built from them. Grading and strength are the server's (app/vocab.py). This practice is apart from Review:
// it writes only vocab.json, never a card.
import { $, $$, esc, icon, ICONS, pageContext, store, ago, bar, toast, setupFade, refreshBadges } from "/js/core.js";
import { de, sayBtn, speak, stopSpeaking, foldText, studyKind, sittingDone, handInSpot, activeSecs, deThread, ownKey, LEVELS, fold as foldCard, fmtDate } from "./common.js";

const SLICE = 60; // rows added at a time as the list scrolls: 8,000 at once would stall every keystroke
const STRENGTHS = [["all", "All"], ["new", "New"], ["weak", "Weak"], ["shaky", "Shaky"], ["strong", "Strong"]];
const KINDS = [["all", "All kinds"], ["noun", "Nouns"], ["verb", "Verbs"], ["other", "Other"]];
const WHICH = [["mixed", "Mixed"], ["weak", "Weak ones"], ["shaky", "Shaky ones"], ["new", "Not practised yet"], ["review", "Already in Review"], ["all", "All"]];
const AMOUNTS = [10, 20, 30, 50, 100];
const POS = { adj: "adjective", adv: "adverb", prep: "preposition", conj: "conjunction", pron: "pronoun", num: "number", phrase: "phrase", verb: "verb", noun: "noun" };
const posName = (w) => POS[w.ps] || "";
const ST_CHIP = { weak: "bad", shaky: "warn", strong: "ok" }; // a word's strength as the shared chip (new: the plain one)
const WEAK_SESSION = 20; // "Practise my weak words" takes the weakest this many at a time

// The words only change when the content does, so they stay here between visits; the stats come fresh each time.
let cat = null, stats = {}, learnerLevel = "A1";
const SEARCHABLE = /ae|oe|ue/g;
/** For searching: case and accents don't matter, ß is ss, and ae/oe/ue are their vowels (fuenf finds fünf). */
const fold = (s) => foldText(s).replace(SEARCHABLE, (m) => m[0]);

async function load() {
  const d = await de(`vocab${cat ? `?since=${encodeURIComponent(cat.stamp)}` : ""}`);
  stats = d.stats;
  learnerLevel = d.level;
  if (d.words) {
    for (const w of d.words) {
      w.fh = fold(w.h); // the head, for ranking
      w.fb = fold(w.h.replace(/^(der|die|das) /, ""));
      w.fq = `${w.fh} ${fold(w.p)} ${fold(w.fo)} ${fold(w.en)} ${fold(w.al.join(" "))}`;
      w.fe = fold(w.en);
    }
    cat = { stamp: d.stamp, words: d.words, sources: d.sources, byKey: new Map(d.words.map((w) => [w.k, w])) };
  }
}
const statOf = (w) => stats[w.k] || { cls: "new", attempts: 0 };
const formsLine = (w) => `<span class="de-text">${esc(w.h)}</span>${w.p ? `<span class="muted small"> · ${esc(w.p)}</span>` : ""}`;
// What's said aloud: the forms, without notes in brackets or "+ Dat." (not to be read out as "plus Dat").
const saying = (w) => (w.sh === "pl" || w.sh === "sg" || !w.p ? w.h : `${w.h}, ${w.p}`).replace(/\s*\([^)]*\)/g, "").replace(/\s*\+\s*(Akk|Dat|Gen)\.?(\s*\/\s*(Akk|Dat|Gen)\.?)?/g, "");
const dateOf = (t) => fmtDate(t * 1000);

/** The word's card in Review, as HTML: set aside or waiting to start, with a link to where that's undone. */
function cardText(c) {
  if (!c) return "Not in Review";
  const lapses = c.lapses ? ` · ${c.lapses} lapse${c.lapses > 1 ? "s" : ""}` : "";
  const cardsLink = (label) => ` · <a href="#/de/review/cards">${label}</a>`;
  // (known for good: out of Review and still known; got wrong here, it comes back by itself: deutsch.py vocab_answer)
  if (c.suspended && c.retired) return "Known for good, out of Review" + cardsLink("bring it back");
  if (c.suspended && c.folded_into) return "Practised inside a phrase card" + cardsLink("bring it back");
  if (c.suspended) return (c.leech ? "Set aside in Review (forgotten often)" + cardsLink("bring it back") : "In Review, suspended") + lapses;
  if (c.state === "queued") return "Starts in Review on a later day" + cardsLink("start now");
  return (c.state === "learning" ? "In Review, still learning" : `In Review · next ${esc(dateOf(c.due))}`) + lapses;
}
function strengthText(s) {
  if (s.cls === "new") return "Not practised yet";
  const parts = Object.entries(s.parts || {}).map(([k, v]) => `${k} ${Math.round(v * 100)}%`).join(", ");
  const tried = s.attempts ? `${s.attempts} attempt${s.attempts > 1 ? "s" : ""}, last ${ago(s.last * 1000)}` : "from Review only";
  return `Strength ${Math.round((s.value || 0) * 100)}% (${parts}) · ${tried}`;
}
const sourceLink = (w) => {
  const o = cat.sources[w.so];
  return o.kind === "unit" ? `<a href="#/de/unit/${esc(o.id)}/words">Unit: ${esc(o.title)}</a>` : `<a href="#/de/words/${esc(o.level)}/${esc(o.id)}">Word bank: ${esc(o.title)}</a>`;
};

/** query: an exercise asked for by the address (Tandem's teacher, agentic.py _vocab_label): "weak" (the 20 weakest), or
    units=<id,…> | levels=<L,…> with which, amount and kind, started at once as its own buttons start it. */
export async function render(view, query = "") {
  studyKind("study");
  await load();
  let live = true;
  const q = Object.fromEntries(new URLSearchParams(query || ""));
  const page = () => browse(view, () => live, query ? q : null);
  page();
  // (the router calls unmount when the learner leaves. Tandem: behind another card, or with the panel closed, the list
  // and an exercise under way sleep as they are, the voice stopped)
  return { unmount() { live = false; stopSpeaking(); }, park() { stopSpeaking(); return true; } };
}

/* ======================= The list and the exercise builder ======================= */
function browse(view, alive, auto = null) {
  const words = cat.words;
  const pick = (k, ok, dflt) => { const v = store.get(ownKey("vocab." + k), dflt); return ok.includes(v) ? v : dflt; };
  const f = { q: "", level: pick("level", ["all", ...LEVELS], "all"), kind: pick("kind", KINDS.map((x) => x[0]), "all"), st: pick("st", STRENGTHS.map((x) => x[0]), "all") };
  // The builder starts on the levels up to where the learner is, until they pick their own.
  const here = LEVELS.slice(0, LEVELS.indexOf(learnerLevel) + 1);
  const savedLv = store.get(ownKey("vocab.levels"), null);
  const b = { levels: new Set(Array.isArray(savedLv) && savedLv.length ? savedLv.filter((l) => LEVELS.includes(l)) : here),
    amount: Math.max(1, Math.min(500, +store.get(ownKey("vocab.amount"), 20) || 20)),
    which: pick("which", WHICH.map((x) => x[0]), "mixed"), kind: pick("bkind", ["all", "noun"], "all"), from: pick("from", ["levels", "units"], "levels") };
  const units = cat.sources.filter((o) => o.kind === "unit");
  const savedUnits = store.get(ownKey("vocab.units"), null);
  b.units = new Set(Array.isArray(savedUnits) ? savedUnits.filter((id) => units.some((u) => u.id === id)) : []);
  const weakAll = words.filter((w) => statOf(w).cls === "weak");

  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner vo-page">
    <div class="page-head"><div><h1>Vocabulary</h1><p class="sub">${words.length.toLocaleString("en")} words from A1 to C1.</p></div></div>
    <div class="vo-weak-row"><button class="btn primary" id="vo-weak" ${weakAll.length ? "" : "disabled"}>${ICONS.play}Practise my weak words</button>
      <span class="muted small">${weakAll.length > WEAK_SESSION ? `The ${WEAK_SESSION} weakest of ${weakAll.length}` : `${weakAll.length} weak`}</span></div>
    ${foldCard("Choose your own", `<div class="vo-builder">
        <div class="vo-opts">
          <select id="vo-from" aria-label="From"><option value="levels">From levels</option><option value="units">From course units</option></select>
          <select id="vo-amount" aria-label="Amount">${[...new Set([...AMOUNTS, b.amount])].sort((x, y) => x - y).map((n) => `<option value="${n}">${n} words</option>`).join("")}</select>
          <select id="vo-which" aria-label="Which words">${WHICH.map(([k, n]) => `<option value="${k}">${n}</option>`).join("")}</select>
          <select id="vo-bkind" aria-label="Kind"><option value="all">All kinds</option><option value="noun">Nouns only</option></select>
        </div>
        <div class="chips" id="vo-levels" data-for="levels">${LEVELS.map((L) => `<button class="fchip" type="button" data-l="${L}">${L}</button>`).join("")}</div>
        <div class="vo-units" data-for="units">
          <div class="vo-units-top"><select id="vo-unit-add" aria-label="Add a unit"></select>
            <button class="btn ghost" id="vo-units-clear" type="button">Clear all</button></div>
          <div class="chips" id="vo-units"></div></div>
        <div class="vo-go"><span class="muted small vo-count" id="vo-count"></span><button class="btn primary" id="vo-start">${ICONS.play}Start</button></div>
      </div>`)}
    <section class="card word-list-card">
      <div class="filter-bar vo-list-head"><div class="search">${ICONS.search}
        <input id="vo-q" type="search" placeholder="German or English…" autocomplete="off" spellcheck="false"></div>
        <select id="vo-st" aria-label="Strength">${STRENGTHS.map(([k, n]) => `<option value="${k}">${n}</option>`).join("")}</select>
        <select id="vo-level" aria-label="Level"><option value="all">All levels</option>${LEVELS.map((L) => `<option value="${L}">${L}</option>`).join("")}</select>
        <select id="vo-kind" aria-label="Kind">${KINDS.map(([k, n]) => `<option value="${k}">${n}</option>`).join("")}</select>
        <span class="muted small" id="vo-n"></span></div>
      <div class="word-table" id="vo-list"></div>
      <div class="empty-state compact" id="vo-none" hidden>${icon("search")}<p class="muted">No word matches.</p><button class="btn small" id="vo-clear" type="button">Clear search and filters</button></div>
    </section>
  </div></div>`;
  const scroller = $(".page", view), list = $("#vo-list", view);

  /* ---------- the list: matches in memory, rows in slices ---------- */
  let matches = [], shown = 0;
  const row = (w) => { const s = statOf(w);
    return `<div class="vo-row" data-k="${esc(w.k)}" tabindex="0">${sayBtn(saying(w))}<span class="vo-de">${formsLine(w)}</span><span class="vo-en muted">${esc(w.en)}</span>
      <span class="vo-meta"><span class="chip ${ST_CHIP[s.cls] || ""}">${s.cls}</span><span class="level-badge lv-${w.lv}">${w.lv}</span></span></div>`; };
  const more = (w) => { const s = statOf(w);
    return `<div class="vo-more"><div class="vo-facts"><span>${esc(posName(w))}</span>${w.fo ? `<span class="de-text">${esc(w.fo)}</span>` : ""}${w.al.length ? `<span>Also: ${esc(w.al.join("; "))}</span>` : ""}</div>
      ${w.ex ? `<div class="learn-ex">${sayBtn(w.ex, "Listen to the example")}<span><span class="de-text">${esc(w.ex)}</span><br><span class="muted small">${esc(w.xe || "")}</span></span></div>` : ""}
      <div class="vo-facts"><span>${sourceLink(w)}</span><span>${cardText(s.card)}</span><span>${esc(strengthText(s))}</span></div>
      <div><button class="btn small" type="button" data-one="${esc(w.k)}">${ICONS.play}Practise this word</button></div></div>`; };
  const addSlice = () => {
    if (shown >= matches.length) return;
    list.insertAdjacentHTML("beforeend", matches.slice(shown, shown + SLICE).map(row).join(""));
    shown += SLICE;
  };
  const rank = (w, q) => (w.fb === q || w.fh === q ? 0 : w.fe === q || w.fe.startsWith(q + ",") || w.fe === "to " + q ? 1 : w.fb.startsWith(q) ? 2 : w.fq.includes(" " + q) ? 3 : w.fh.includes(q) ? 4 : 5);
  const paintList = () => {
    const q = fold(f.q.trim()), tokens = q.split(" ").filter(Boolean);
    const pool = words.filter((w) => (f.level === "all" || w.lv === f.level) && (f.kind === "all" || w.kd === f.kind)
      && (!tokens.length || tokens.every((t) => w.fq.includes(t))));
    const by = { all: pool.length };
    for (const w of pool) { const c = statOf(w).cls; by[c] = (by[c] || 0) + 1; }
    const strength = $("#vo-st", view);
    STRENGTHS.forEach(([k, n], i) => { strength.options[i].textContent = `${n} (${(by[k] || 0).toLocaleString("en")})`; });
    strength.value = f.st;
    matches = f.st === "all" ? pool : pool.filter((w) => statOf(w).cls === f.st);
    if (q) matches = matches.map((w, i) => [rank(w, q), i, w]).sort((a, c) => a[0] - c[0] || a[1] - c[1]).map((x) => x[2]);
    list.innerHTML = "";
    shown = 0;
    addSlice();
    $("#vo-n", view).textContent = `${matches.length.toLocaleString("en")} word${matches.length === 1 ? "" : "s"}`;
    $("#vo-none", view).hidden = matches.length > 0;
    list.hidden = !matches.length;
    fill();
    pageContext.changed();
  };
  const toTop = () => { if (scroller.scrollTop > list.parentElement.offsetTop) scroller.scrollTop = list.parentElement.offsetTop - 8; };
  // The next slice well before the end comes into view (and as many as it takes to fill a tall window). Not while the
  // page is hidden (the assistant covers it at narrow width): with no height, everything would look "in view".
  const fill = () => { while (scroller.clientHeight && shown < matches.length && scroller.scrollTop + scroller.clientHeight > scroller.scrollHeight - 800) addSlice(); };
  scroller.addEventListener("scroll", fill, { passive: true });

  $("#vo-q", view).addEventListener("input", (e) => { f.q = e.target.value; paintList(); toTop(); });
  const setList = (k, v) => { f[k] = v; store.set(ownKey("vocab." + k), v); paintList(); toTop(); };
  $("#vo-level", view).value = f.level;
  $("#vo-kind", view).value = f.kind;
  $("#vo-level", view).onchange = (e) => setList("level", e.target.value);
  $("#vo-kind", view).onchange = (e) => setList("kind", e.target.value);
  $("#vo-st", view).onchange = (e) => setList("st", e.target.value);
  $("#vo-clear", view).onclick = () => {
    f.q = ""; $("#vo-q", view).value = "";
    f.level = "all"; f.kind = "all"; f.st = "all";
    for (const k of ["level", "kind", "st"]) store.set(ownKey("vocab." + k), "all");
    $("#vo-level", view).value = "all"; $("#vo-kind", view).value = "all";
    paintList(); // (once: the selects' change events would store and paint it twice more)
    toTop();
  };
  list.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target.matches(".vo-row")) { e.preventDefault(); e.target.click(); } });
  list.addEventListener("click", (e) => {
    const one = e.target.closest("[data-one]");
    if (one) return start([one.dataset.one]);
    if (e.target.closest("[data-say], a, .vo-more")) return;
    const r = e.target.closest(".vo-row");
    if (!r) return;
    const open = $(".vo-more", r);
    if (open) { open.remove(); r.classList.remove("open"); return; }
    r.classList.add("open");
    r.insertAdjacentHTML("beforeend", more(cat.byKey.get(r.dataset.k)));
  });

  /* ---------- the builder ---------- */
  const inPool = (w) => {
    const from = b.from === "units" ? (w.un || []).some((id) => b.units.has(id)) : b.levels.has(w.lv);
    if (!from || (b.kind === "noun" && w.kd !== "noun")) return false;
    const s = statOf(w); // as vocab.py matching()
    return b.which === "weak" || b.which === "shaky" ? s.cls === b.which : b.which === "new" ? !s.attempts : b.which === "review" ? s.in_review : true;
  };
  const paintBuilder = () => {
    $("#vo-from", view).value = b.from;
    $$(".vo-builder [data-for]", view).forEach((x) => (x.hidden = x.dataset.for !== b.from));
    $$("#vo-levels [data-l]", view).forEach((x) => x.classList.toggle("on", b.levels.has(x.dataset.l)));
    // Chosen from the dropdown, by level; each one chosen shows as a tag, with an x on hover.
    $("#vo-unit-add", view).innerHTML = `<option value="">Add a unit…</option>${LEVELS.map((L) => `<optgroup label="${L}">${units.filter((u) => u.level === L && !b.units.has(u.id)).map((u) => `<option value="${esc(u.id)}">${esc(u.title)}</option>`).join("")}</optgroup>`).join("")}`;
    $("#vo-unit-add", view).value = "";
    $("#vo-units", view).innerHTML = units.filter((u) => b.units.has(u.id)).map((u) =>
      `<button class="vo-tag" type="button" data-u="${esc(u.id)}" title="Remove ${esc(u.title)}"><span class="level-badge lv-${u.level}">${u.level}</span>${esc(u.title)}<span class="vo-tag-x">${ICONS.x}</span></button>`).join("");
    $("#vo-units-clear", view).hidden = !b.units.size;
    $("#vo-amount", view).value = b.amount;
    $("#vo-bkind", view).value = b.kind;
    const n = words.reduce((a, w) => a + (inPool(w) ? 1 : 0), 0);
    const none = b.from === "units" ? !b.units.size : !b.levels.size;
    $("#vo-count", view).textContent = none ? `Pick at least one ${b.from === "units" ? "unit" : "level"}.`
      : !n ? "No word matches these choices."
      : n < b.amount ? `Only ${n.toLocaleString("en")} word${n === 1 ? "" : "s"} match${n === 1 ? "es" : ""}: you'll get all of them instead of ${b.amount}.`
      : `${n.toLocaleString("en")} words match. You'll get ${b.amount}.`;
    $("#vo-start", view).disabled = !n;
  };
  const saveBuilder = () => {
    store.set(ownKey("vocab.from"), b.from);
    store.set(ownKey("vocab.levels"), [...b.levels]);
    store.set(ownKey("vocab.units"), [...b.units]);
    store.set(ownKey("vocab.amount"), b.amount);
    store.set(ownKey("vocab.which"), b.which);
    store.set(ownKey("vocab.bkind"), b.kind);
    paintBuilder();
  };
  $("#vo-from", view).onchange = (e) => { b.from = e.target.value; saveBuilder(); };
  $("#vo-unit-add", view).onchange = (e) => { if (e.target.value) { b.units.add(e.target.value); saveBuilder(); } };
  $("#vo-units", view).onclick = (e) => {
    const x = e.target.closest("[data-u]");
    if (!x) return;
    b.units.has(x.dataset.u) ? b.units.delete(x.dataset.u) : b.units.add(x.dataset.u);
    saveBuilder();
  };
  $("#vo-units-clear", view).onclick = () => { b.units.clear(); saveBuilder(); };
  $("#vo-levels", view).onclick = (e) => {
    const x = e.target.closest("[data-l]");
    if (!x) return;
    b.levels.has(x.dataset.l) ? b.levels.delete(x.dataset.l) : b.levels.add(x.dataset.l);
    saveBuilder();
  };
  $("#vo-amount", view).onchange = (e) => { b.amount = +e.target.value; saveBuilder(); };
  $("#vo-which", view).value = b.which;
  $("#vo-which", view).onchange = (e) => { b.which = e.target.value; saveBuilder(); };
  $("#vo-bkind", view).onchange = (e) => { b.kind = e.target.value; saveBuilder(); };

  const again = () => load().then(() => { if (alive()) browse(view, alive); }, (e) => toast(e.message));
  const start = (keys, note, title) => run(view, keys, { note, back: again, alive, title });
  // What the exercise was, for Tandem's report: "weak words", "Hallo!, 20 words, nouns only".
  const titleOf = (q) => q.which === "weak" && q.amount == WEAK_SESSION && !q.units && q.levels === LEVELS.join(",") ? "weak words"
    : [q.units ? q.units.split(",").map((id) => units.find((u) => u.id === id)?.title || id).join(", ") : (q.levels || "").replace(/,/g, ", "),
      `${q.amount || 20} words`, q.which && q.which !== "mixed" ? WHICH.find(([k]) => k === q.which)?.[1].toLowerCase() : "", q.kind === "noun" ? "nouns only" : ""].filter(Boolean).join(", ");
  const ask = async (q, btn, say = true) => {
    btn.disabled = true;
    try {
      const d = await de(`vocab/exercise?${new URLSearchParams(q)}`);
      if (!alive()) return;
      if (!d.keys.length) { btn.disabled = false; return toast("No word matches these choices."); }
      start(d.keys, say && d.keys.length < d.asked ? `There were only ${d.keys.length} word${d.keys.length === 1 ? "" : "s"} for this, not ${d.asked}.` : "", titleOf(q));
    } catch (e) { btn.disabled = false; toast(e.message); }
  };
  $("#vo-start", view).onclick = (e) => ask({ ...(b.from === "units" ? { units: [...b.units].join(",") } : { levels: [...b.levels].join(",") }), amount: b.amount, which: b.which, kind: b.kind }, e.currentTarget);
  $("#vo-weak", view).onclick = (e) => ask({ levels: LEVELS.join(","), amount: WEAK_SESSION, which: "weak", kind: "all" }, e.currentTarget, false);

  paintBuilder();
  paintList();
  // An exercise the address asked for starts as the button would (one with nothing to match stays on the list, saying so).
  if (auto && "weak" in auto && !weakAll.length) toast("No weak words yet: practise some first.");
  else if (auto) ask("weak" in auto ? { levels: LEVELS.join(","), amount: WEAK_SESSION, which: "weak", kind: "all" }
    : { ...(auto.units ? { units: auto.units } : { levels: auto.levels || LEVELS.join(",") }), amount: auto.amount || 20, which: auto.which || "mixed", kind: auto.kind || "all" },
  $("weak" in auto ? "#vo-weak" : "#vo-start", view), !("weak" in auto));
  pageContext.set(() => ({ label: "Deutsch · Vocabulary", thread: deThread(),
    context: { page: "Deutsch hub: Vocabulary: all the course's words, how strong each is, and card exercises built from them (their own practice, apart from Review)",
      filters: `${f.level}, ${f.kind}, ${f.st}${f.q ? `, search "${f.q}"` : ""}: ${matches.length} words`,
      shown: matches.slice(0, 8).map((w) => `${w.h}${w.p ? ` (${w.p})` : ""} = ${w.en}`).join("; "),
      weakest: weakAll.sort((x, y) => (statOf(x).value || 0) - (statOf(y).value || 0)).slice(0, 10).map((w) => w.h).join(", ") || "none yet" },
    suggestions: ["Which of my weak words should I learn first?", "Give me a trick for remembering der, die, das.", "How do German plurals work?"] }));
}

/* ======================= The cards ======================= */
const BOXES = { both: [["sg", "Singular, with article", "der, die or das …"], ["pl", "Plural, with article", "die …"]],
  sg: [["sg", "Singular, with article", "der, die or das …"]], pl: [["pl", "Plural, with article", "die …"]], word: [["sg", "In German", "Auf Deutsch…"]] };

const MAX_MISSES = 3;

function run(view, keys, { note, back, alive, title = "" }) {
  const cards = keys.map((k) => cat.byKey.get(k)).filter(Boolean);
  const done = []; // {w, r (the server's answer), first (their first try at it, what the score counts)}
  // A word they get wrong goes to the end of the deck, up to MAX_MISSES times, so a hard one can't trap them in a loop.
  const base = cards.length, misses = new Map();
  const from = activeSecs(); // (the exercise's active time, for Tandem's report)
  const kept = new Map(); // key → {box: what they typed}: the boxes right last time, filled in when the card comes back
  let i = 0, here = null; // here: what the assistant may know about the current card
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner unit-body vo-page">
    <button class="back top vo-leave" id="vo-leave" type="button">${ICONS.arrowLeft}End this exercise</button>
    <div id="vo-host"></div>
    ${note ? `<p class="muted small">${esc(note)}</p>` : ""}
  </div></div>`;
  const host = $("#vo-host", view);
  $("#vo-leave", view).onclick = () => { stopSpeaking(); done.length ? finish() : back(); };

  const show = () => {
    const w = cards[i];
    if (!w) return finish();
    stopSpeaking();
    const boxes = BOXES[w.sh] || BOXES.word;
    host.innerHTML = `<section class="card learn-card vo-card">
      <div class="learn-top"><span class="eyebrow">${i < base ? `${i + 1} of ${base}` : "Once more"}${cards.length > Math.max(base, i + 1) ? ` · ${cards.length - Math.max(base, i + 1)} to repeat` : ""}</span>${bar(i / cards.length)}<span class="level-badge lv-${w.lv}">${w.lv}</span></div>
      <div class="learn-en big">${esc(w.pr || w.en)}</div>
      <div class="muted small">${esc(w.kd === "noun" ? (w.sh === "pl" ? "noun, plural only" : w.sh === "sg" ? "noun, no plural in use" : "noun") : posName(w))}</div>
      <div class="vo-boxes">${boxes.map(([k, label, hint]) => `<div class="vo-box"><label for="vo-${k}">${label}</label>
        <input class="free-in" id="vo-${k}" data-box="${k}" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="${hint}"></div>`).join("")}</div>
      <div class="vo-actions"><button class="btn small primary" id="vo-check" type="button">Check</button></div>
      <div class="vo-fb" id="vo-fb"></div></section>`;
    let t0 = Date.now();
    const inputs = $$("[data-box]", host);
    let phase = "answer", busy = false;
    // Back after a miss: what was right stands there, read only; only the rest is asked again.
    const given = Object.keys(kept.get(w.k) || {}).filter((k) => inputs.some((x) => x.dataset.box === k));
    for (const inp of inputs) {
      if (!given.includes(inp.dataset.box)) continue;
      inp.value = kept.get(w.k)[inp.dataset.box];
      inp.readOnly = true; inp.tabIndex = -1;
      inp.classList.add("right", "given");
    }
    const first = inputs.find((x) => !x.readOnly) || inputs[0];
    first.focus();
    here = { w, checked: false };
    pageContext.changed();

    const nextBtn = () => {
      phase = "done";
      $(".vo-actions", host)?.remove();
      const last = i + 1 >= cards.length;
      $("#vo-fb", host).insertAdjacentHTML("beforeend", `<div class="row-gap"><button class="btn primary" id="vo-next" type="button">${last ? "See how it went" : "Next"} ${ICONS.arrowRight}</button></div>`);
      $("#vo-next", host).onclick = () => { i++; show(); };
      $("#vo-next", host).focus();
    };
    const grade = async () => {
      if (busy) return;
      busy = true;
      const val = (k) => $(`[data-box="${k}"]`, host)?.value || "";
      let r;
      try {
        r = await de("vocab/answer", { key: w.k, singular: val("sg"), plural: val("pl"), seconds: (Date.now() - t0) / 1000, given });
      } catch (e) { busy = false; return toast(e.message); }
      if (!alive() || !$("#vo-fb", host)) return; // (gone, or the exercise was ended while this was being checked)
      if (r.also) { // right German for this English, just not the word this card is about: nothing counted, ask again
        $("#vo-fb", host).innerHTML = `<p class="muted small"><span class="de-text">${esc(r.also)}</span> means this too, but this card is after another word${r.starts ? `, starting with <b class="de-text">${esc(r.starts)}</b>` : ""}. Try again, or leave it empty to see it.</p>`;
        busy = false;
        t0 = Date.now(); // (the retry's time is its own: the first try's doesn't make it count as slow)
        return first.select();
      }
      done.push({ w, r, first: !misses.has(w.k) });
      if (r.back) { toast(`${w.h}: back in your reviews (it had left Review: known for good, or practised inside a phrase card)`); refreshBadges(); } // (the sidebar's Review count: one more due)
      if (!r.ok) {
        misses.set(w.k, (misses.get(w.k) || 0) + 1);
        if (misses.get(w.k) < MAX_MISSES) cards.push(w);
      }
      const again = !r.ok && misses.get(w.k) < MAX_MISSES;
      const rightBoxes = boxes.map(([k]) => k).filter((k) => !r.wrong.includes(k) && val(k).trim());
      if (again && rightBoxes.length) kept.set(w.k, Object.fromEntries(rightBoxes.map((k) => [k, val(k)]))); else kept.delete(w.k);
      here = { w, checked: true, typed: boxes.map(([k]) => val(k)).join(" / "), r };
      pageContext.changed();
      const typed = boxes.map(([k]) => val(k)).filter(Boolean).join(" · ");
      for (const inp of inputs) {
        const bad = r.wrong.includes(inp.dataset.box);
        inp.classList.toggle("wrong", bad);
        inp.classList.toggle("right", !bad);
        inp.readOnly = true;
      }
      $("#vo-fb", host).innerHTML = `<div class="recall-fb"><span class="verdict ${r.ok ? "ok-text" : "bad-text"}">${r.ok ? `${ICONS.check}Richtig!` : "Not quite"}</span>${!r.ok && typed ? `<span class="muted small">You wrote: ${esc(typed)}</span>` : ""}</div>
        ${r.messages.length ? `<ul class="vo-msgs bad-text">${r.messages.map((m) => `<li>${esc(m)}</li>`).join("")}</ul>` : ""}
        ${r.notes.length ? `<div class="muted small">${r.notes.map(esc).join(" ")}</div>` : ""}
        <div class="vo-right">${sayBtn(saying(w))}<span class="de-text">${esc(w.h)}</span>${w.p ? `<span class="muted small"> · ${esc(w.p)}</span>` : ""}</div>
        ${w.fo ? `<div class="muted small de-text">${esc(w.fo)}</div>` : ""}
        ${w.ex ? `<div class="learn-ex">${sayBtn(w.ex, "Listen to the example")}<span><span class="de-text">${esc(w.ex)}</span><br><span class="muted small">${esc(w.xe || "")}</span></span></div>` : ""}
        ${again ? `<p class="muted small">This one comes back at the end.</p>` : ""}`;
      speak(saying(w));
      nextBtn();
    };
    host.querySelector(".vo-card").onkeydown = (e) => {
      if (e.key !== "Enter") return;
      if (e.repeat) return e.preventDefault(); // Enter held down mustn't run past the feedback
      if (!e.target.matches("[data-box]")) return;
      e.preventDefault();
      if (phase === "done") return $("#vo-next", host).click();
      // Enter moves to the next open box, then checks.
      const open = inputs.filter((x) => !x.readOnly), k = open.indexOf(e.target);
      if (k >= 0 && k < open.length - 1) return open[k + 1].focus();
      if (phase === "answer") grade();
    };
    $("#vo-check", host).onclick = () => (phase === "answer" ? grade() : null);
  };

  const finish = () => {
    stopSpeaking();
    // The top link becomes the way back: a breadcrumb to the word list, not "End this exercise".
    const leave = $("#vo-leave", view);
    if (leave) { leave.innerHTML = `${ICONS.arrowLeft}Vocabulary`; leave.onclick = back; }
    const firsts = done.filter((d) => d.first); // the score and the parts: first tries (a repeat follows seeing the answer)
    const right = firsts.filter((d) => d.r.ok).length;
    // (Tandem: the exercise reached its end, which the learner's Submit tells the teacher, offered under its buttons)
    sittingDone({ what: "vocab", n: firsts.length, wrong: firsts.length - right, secs: activeSecs() - from, href: "#/de/vocab", ...(title ? { title } : {}) });
    const part = (p) => ({ wrong: firsts.filter((d) => d.r.parts[p] === false).length, asked: firsts.filter((d) => d.r.parts[p] !== null).length });
    const tile = (label, p) => { const x = part(p); return `<div class="stat-tile"><div class="stat-label"><span>${label}</span></div><b>${x.asked ? x.wrong : "–"}</b><span class="muted small">${x.asked ? `wrong of ${x.asked}` : "not asked"}</span></div>`; };
    const seen = new Set();
    const weak = done.filter((d) => (!d.r.ok || d.r.cls === "weak") && !seen.has(d.w.k) && seen.add(d.w.k));
    here = null;
    // One card that fits the window: the score and buttons stay put, only the weak words scroll.
    $(".page", view)?.classList.add("read-fixed", "vo-fit");
    host.innerHTML = `<section class="card learn-card vo-card vo-fin">
        <span class="eyebrow">Exercise done${firsts.length < base ? ` · ${firsts.length} of ${base} cards` : ""}</span>
        <p class="vo-score">${right} of ${firsts.length} right the first time</p>
        <div class="vo-end-parts">${tile("Articles", "article")}${tile("Plurals", "plural")}${tile("Words", "word")}</div>
        <div class="row-gap">${weak.length ? `<button class="btn primary" id="vo-again-all">${ICONS.restart}Practise these again</button>` : ""}<button class="btn" id="vo-new">New exercise</button></div>${handInSpot({ below: true })}
        ${weak.length ? `<div class="vo-weak"><div class="card-head"><h3>Weak words</h3><span class="muted small">${weak.length}</span></div>
          <div class="word-table fade-top">${weak.map(({ w, r }) => `<div class="vo-row">${sayBtn(saying(w))}<span class="vo-de">${formsLine(w)}</span><span class="vo-en muted">${esc(w.en)}</span><span class="vo-meta"><span class="chip ${ST_CHIP[r.cls] || ""}">${r.cls}</span></span></div>`).join("")}</div></div>` : ""}
      </section>`;
    setupFade(host);
    $("#vo-again-all", host)?.addEventListener("click", () => run(view, weak.map((d) => d.w.k), { back, alive, title: "the words just missed, again" }));
    $("#vo-new", host).onclick = back;
    pageContext.changed();
  };

  // What the tutor sees: never the answer before it's been checked.
  pageContext.set(() => {
    const context = { page: "Deutsch hub: Vocabulary, a card exercise (their own practice, apart from Review)", progress: `card ${Math.min(i + 1, cards.length)} of ${cards.length}, ${done.filter((d) => d.r.ok).length} right so far` };
    if (here) {
      const prompt = `English prompt "${here.w.pr || here.w.en}"`;
      context.card = here.checked
        ? `${prompt}. They typed: ${here.typed || "nothing"}. Correct: ${here.w.h}${here.w.p ? ` · ${here.w.p}` : ""}. ${here.r.ok ? "Right." : "Wrong: " + here.r.messages.join("; ")}`
        : `${prompt}, ${here.w.kd === "noun" ? "asking for the singular and plural with their articles" : "asking for the German"} (the answer isn't shown to you until they've checked; don't give it away)`;
    }
    return { label: "Deutsch · Vocabulary", thread: deThread(), context,
      suggestions: here?.checked ? ["Why is this word der, die or das?", "Give me a trick to remember this plural.", "Use this word in three sentences."] : ["Give me a hint, without the answer.", "Is there a rule for this kind of word?"] };
  });
  show();
}
