// Deutsch · Grammar: every grammar point of the course, by theme or by level, with how you're doing on each and the
// mistakes you keep making; a point opens on its own page to read, practise (in its unit) or ask about.
import { $, $$, esc, icon, ICONS, renderMarkdown, pageContext, bar, store, ago, toast } from "/js/core.js";
import { de, studyKind, deThread, ownKey, LEVEL_NAME, LEVELS, fold as foldCard, exerciseContext, inTandem } from "./common.js";
import { ask } from "/js/assistant.js";
import { tabs, wireTabs, cardRow, tripRow, wireSeeChips } from "./explainers.js";
import { freshExercises } from "./grammar-practice.js";
import { videoRow, wireVideo } from "./video.js";

const STATES = [["all", "All", "layers"], ["work", "Needs work", "alert"], ["started", "Started", "play"], ["new", "Not started", "spark"], ["solid", "Solid", "check"]];
const SCROLL = "gr.scroll";

/** A point's state: new, work (slips or a low score), solid, or started. Slips are counted for good, so solid is
    tested first: well practised with a couple of old slips is solid, not "needs work" for ever. */
function state(p) {
  const acc = p.done ? p.right / p.done : 0;
  if (!p.done && !p.slips) return "new";
  if (p.done >= 0.6 * p.total && acc >= 0.8 && p.slips < 3) return "solid";
  if (p.slips >= 2 || (p.done >= 4 && acc < 0.7)) return "work";
  return "started";
}
const fold = (s) => String(s).toLowerCase().normalize("NFD").replace(/\p{M}/gu, "").replace(/ß/g, "ss");
const foldQ = (s) => fold(s).replace(/ae/g, "a").replace(/oe/g, "o").replace(/ue/g, "u");
const pct = (p) => (p.done ? p.right / p.done : 0);
const progressLine = (p) => (p.done ? `${p.done}/${p.total} · ${Math.round(pct(p) * 100)}% right` : "not started") + (p.last ? ` · ${ago(p.last * 1000)}` : "");
const href = (p) => `#/de/grammar/${p.unit}/${p.id}`;
// (in Tandem the teacher gives exercises as cards, never in the chat: the question asks only for the explanation)
const askTopic = (topic) => ask(`I keep making mistakes with "${topic}". Explain it simply with examples${inTandem() ? "." : ", then give me 3 quick sentences to try."}`);
/** The course order within the themes: the list's default order, and the point page's prev/next. */
const ordered = (d) => d.themes.flatMap((t) => d.points.filter((p) => p.theme === t.key));

export async function render(view, uid, gid, tab) {
  studyKind("study");
  // (nothing here runs by itself: behind another of Tandem's cards the page sleeps as it is, its place and answers kept)
  return { park() {}, ...(gid ? await point(view, uid, gid, tab) : await list(view)) };
}

async function list(view) {
  const data = await de("grammar");
  const pts = data.points, themes = Object.fromEntries(data.themes.map((t) => [t.key, t]));
  const pick = (k, ok, dflt) => { const v = store.get(ownKey("grammar." + k), dflt); return ok.includes(v) ? v : dflt; };
  const f = { st: pick("st", STATES.map((s) => s[0]), "all"), group: pick("group", ["theme", "level"], "theme"), level: pick("level", ["all", ...LEVELS], "all"), q: "" };
  const nowId = [...pts].sort((a, b) => (b.last || 0) - (a.last || 0))[0]?.id; // the group they last practised in stays open
  const started = pts.filter((p) => p.done).length, work = pts.filter((p) => state(p) === "work").length;
  const trips = data.trips.slice(0, 5); // (ranked as on Today and Progress: by point, recent mistakes weigh more)
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner dr-page gr-page">
    <div class="page-head"><div><h1>Grammar</h1>
      <p class="sub">${pts.length} points from A1 to C1 · ${started ? `${started} started` : "none started yet"}${work ? ` · ${work} need${work === 1 ? "s" : ""} work` : ""}.</p></div>${tabs("rules")}</div>
    ${trips.length ? foldCard("What trips you up", trips.map((m) => tripRow(m, { ask: true })).join(""),
      { meta: `${esc(trips[0].topic.split(":")[0])} ${trips[0].n}×`, cls: "gr-trips" }) : ""}
    <div class="filter-bar">
      <input class="text-in" id="gq" type="search" placeholder="Find a rule: Akkusativ, Perfekt, dessen…" autocomplete="off" spellcheck="false">
      <select data-k="level" aria-label="Level">${["all", ...LEVELS].map((l) => `<option value="${l}">${l === "all" ? "All levels" : l}</option>`).join("")}</select>
      <select data-k="st" aria-label="Status">${STATES.map(([k, n]) => `<option value="${k}">${k === "all" ? "Any status" : n} (${k === "all" ? pts.length : pts.filter((p) => state(p) === k).length})</option>`).join("")}</select>
      <select data-k="group" aria-label="Group"><option value="theme">By theme</option><option value="level">By level</option></select>
    </div>
    <div id="glist" class="gr-groups"></div>
  </div></div>`;
  wireTabs(view);

  const matches = (p) => {
    if (f.level !== "all" && p.level !== f.level) return false;
    if (!f.q) return true;
    return foldQ(`${p.title} ${p.id} ${p.unit_title} ${themes[p.theme]?.name || ""}`).includes(foldQ(f.q));
  };
  // Matched on the raw title and escaped piece by piece, so a query never lands inside an entity (&amp;, &#39;).
  const hl = (title) => {
    if (!f.q) return esc(title);
    const q = f.q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    return String(title).split(new RegExp(`(${q})`, "gi")).map((part, i) => (i % 2 ? `<mark class="gr-hit">${esc(part)}</mark>` : esc(part))).join("");
  };
  const row = (p) => {
    const s = state(p);
    return `<a class="dr-row gr-row" href="${href(p)}"><span class="gr-dot ${s}" title="${STATES.find((x) => x[0] === s)[1]}"></span>
      <span class="dr-main"><span class="de-text dr-title">${hl(p.title)}</span>
        <span class="muted small">Unit ${p.n} · ${esc(p.unit_title)} · ${progressLine(p)}</span></span>
      <span class="dr-meta gr-meta">${p.slips ? `<span class="gr-slip" title="${esc(p.slip_topics.join(", "))}">${p.slips} slip${p.slips === 1 ? "" : "s"}</span>` : ""}
        ${f.group === "theme" ? `<span class="level-badge lv-${p.level} gr-lv">${p.level}</span>` : ""}${bar(pct(p))}</span></a>`;
  };
  const paint = () => {
    const pool = pts.filter(matches);
    const shown = pool.filter((p) => f.st === "all" || state(p) === f.st);
    const groups = f.group === "theme"
      ? data.themes.map((t) => ({ head: esc(t.name), all: pts.filter((p) => p.theme === t.key), items: shown.filter((p) => p.theme === t.key) }))
      : LEVELS.map((L) => ({ head: `<span class="level-badge lv-${L}">${L}</span>${LEVEL_NAME[L]}`, all: pts.filter((p) => p.level === L), items: shown.filter((p) => p.level === L) }));
    // A long list: each group opens on demand, except where they were last and what they're searching for.
    const filtered = f.q || f.st !== "all" || f.level !== "all";
    const html = groups.filter((g) => g.items.length).map((g) => `<details class="gr-group" ${filtered || g.items.some((p) => p.id === nowId) ? "open" : ""}>
        <summary class="gr-group-head"><h2 class="gr-group-title"><span class="fold-mark">${ICONS.chevron}</span>${g.head}</h2><span class="muted small">${g.all.filter((p) => p.done).length} of ${g.all.length} started</span></summary>
        <div class="dr-list">${g.items.map(row).join("")}</div></details>`).join("");
    $("#glist", view).innerHTML = html || (f.st === "work" && !f.q && f.level === "all"
      ? `<div class="empty-state compact"><p class="muted">Nothing needs work yet. Points show up here after a few slips or a low score.</p></div>`
      : `<div class="empty-state compact">${icon("search")}<p class="muted">No grammar point matches.</p><button class="btn small" id="gr-clear">Clear filters</button></div>`);
    pageContext.changed();
  };
  const set = (k, v) => { f[k] = v; store.set(ownKey("grammar." + k), v); paint(); };
  $$("select[data-k]", view).forEach((sel) => { sel.value = f[sel.dataset.k]; sel.onchange = () => set(sel.dataset.k, sel.value); });
  $("#gq", view).oninput = (e) => { f.q = e.target.value.trim(); paint(); };
  $("#glist", view).addEventListener("click", (e) => {
    if (e.target.closest("#gr-clear")) { $("#gq", view).value = ""; f.q = ""; f.level = f.st = "all"; $$("select[data-k]", view).forEach((sel) => { sel.value = f[sel.dataset.k]; }); set("st", "all"); store.set(ownKey("grammar.level"), "all"); return; }
    if (e.target.closest(".gr-row")) try { sessionStorage.setItem(SCROLL, $(".page", view).scrollTop); } catch {}
  });
  $$(".ask-topic", view).forEach((b) => (b.onclick = () => askTopic(b.dataset.topic)));
  wireSeeChips(view);
  paint();
  try { // back from a point: where the list was
    const y = sessionStorage.getItem(SCROLL);
    if (y) { $(".page", view).scrollTop = +y; sessionStorage.removeItem(SCROLL); }
  } catch {}
  pageContext.set(() => ({ label: "Deutsch · Grammar", thread: deThread(),
    context: { page: "Deutsch hub: grammar reference (all points by theme or level)", filters: `${f.st}, ${f.level}, by ${f.group}${f.q ? ", search " + f.q : ""}`,
      needs_work: pts.filter((p) => state(p) === "work").map((p) => `${p.title} [${p.unit}/${p.id}]`).slice(0, 8).join("; ") || "none",
      trips_you_up: trips.map((m) => `${m.topic}${m.unit ? ` [${m.unit}/${m.point}]` : ""} ${m.n}×`).join("; ") || "none" },
    suggestions: ["Explain the four cases simply.", "When do I use Perfekt vs Präteritum?", "Give me a table of adjective endings."] }));
}

async function point(view, uid, gid, tab) {
  const crumb = `<a class="back top" href="#/de/grammar">${ICONS.arrowLeft}Grammar</a>`;
  let d, idx;
  let cards = [];
  try { [d, idx, { cards }] = await Promise.all([de(`grammar/${uid}/${gid}`), de("grammar"), de("explainers").catch(() => ({ cards: [] }))]); } catch { d = null; }
  const related = cards.filter((c) => c.points.includes(`${uid}/${gid}`));
  const p = d && idx.points.find((x) => x.unit === uid && x.id === gid);
  if (!p) {
    view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow">${crumb}
      <div class="empty-state">${icon("search")}<h2>This grammar point isn't in the course.</h2><a class="btn" href="#/de/grammar">Back to Grammar</a></div></div></div>`;
    pageContext.set(() => ({ label: "Deutsch · Grammar", thread: deThread(), context: { page: "Deutsch hub: grammar reference" } }));
    return {};
  }
  const theme = idx.themes.find((t) => t.key === p.theme);
  const seq = ordered(idx), i = seq.indexOf(p), prev = seq[i - 1], next = seq[i + 1];
  const nav = (x, dir) => `<a class="dr-row ${dir}" href="${href(x)}">${dir === "prev" ? icon("arrowLeft") : ""}
      <span class="dr-main"><span class="muted small">${dir === "prev" ? "Previous" : "Next"}</span><span class="de-text dr-title">${esc(x.title)}</span></span>${dir === "next" ? icon("arrowRight") : ""}</a>`;
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow gr-one">
    ${crumb}
    <div class="page-head"><div>
        <h1 class="de-text">${esc(p.title)}</h1>
        <p class="sub gr-sub"><span class="level-badge lv-${p.level} gr-lv">${p.level}</span><span><a href="#/de/unit/${uid}/grammar?g=${gid}">Unit ${p.n} · ${esc(p.unit_title)}</a>${theme ? ` · ${esc(theme.name)}` : ""}</span></p></div>
      <div class="row-gap gr-actions"><span class="seg small-seg gr-tabs" id="gr-tabs"><button type="button" data-tab="explain">Explanation</button><button type="button" data-tab="exercises">Exercises</button></span>
        <span class="spacer"></span><button class="btn" id="gr-ask">${ICONS.spark}Ask Claude</button></div></div>
    <div class="gr-panel" data-panel="explain">
      <div class="dr-list gr-extras">${p.slips ? foldCard(`You've slipped on this ${p.slips}×`, `
        ${p.slip_topics.map((t) => `<div class="mistake-row"><span class="de-text">${esc(t)}</span><button class="btn small ghost ask-topic" data-topic="${esc(t)}">${ICONS.spark}Ask Claude</button></div>`).join("")}`, { meta: p.slip_last ? `last ${ago(p.slip_last * 1000)}` : "", cls: "gr-slips" }) : ""}
      ${videoRow(d.video)}
      ${related.length ? `<div class="dr-list ex-related">${related.map(cardRow).join("")}</div>` : ""}</div>
      <div class="md-render gram-explain">${renderMarkdown(d.explain, { inWordBold: true })}</div>
      ${prev || next ? `<nav class="gr-nav ${prev && next ? "" : "one"}">${prev ? nav(prev, "prev") : ""}${next ? nav(next, "next") : ""}</nav>` : ""}
    </div>
    <div class="gr-panel" data-panel="exercises" hidden></div>
  </div></div>`;
  $$(".gram-explain :is(th, td)", view).forEach((c) => c.classList.toggle("nw", c.textContent.trim().length <= 16)); // (a short cell keeps on one line, as on the cheat sheets)
  let on = null, started = false;
  const openTab = (t) => {
    on = t;
    $$("#gr-tabs [data-tab]", view).forEach((b) => b.classList.toggle("on", b.dataset.tab === t));
    $$(".gr-panel", view).forEach((x) => (x.hidden = x.dataset.panel !== t));
    if (t === "exercises" && !started) { // written the first time it's opened, and kept while they switch back and forth
      started = true;
      freshExercises($('[data-panel="exercises"]', view), uid, gid, p.title).catch((e) => toast(e.message));
    }
    history.replaceState(null, "", `${href(p)}${t === "exercises" ? "/practice" : ""}`);
    $(".page", view).scrollTop = 0;
    pageContext.changed();
  };
  $$("#gr-tabs [data-tab]", view).forEach((b) => (b.onclick = () => openTab(b.dataset.tab)));
  $("#gr-ask", view).onclick = () => ask(`Explain "${p.title}" (${p.level}) again more simply, with 3 new examples.`);
  $$(".ask-topic", view).forEach((b) => (b.onclick = () => askTopic(b.dataset.topic)));
  wireVideo(view);
  // (what the teacher reads beside the rule: its explainers by id, the video, and its practice set as it stands)
  const set = () => { const host = $('[data-panel="exercises"]', view); return started ? $("#gp-count", host)?.textContent || "being written by Claude" : "not opened yet"; };
  pageContext.set(() => ({ label: "Deutsch · Grammar · " + p.title, thread: deThread(),
    context: { page: on === "exercises" ? "Deutsch hub: one grammar point, doing its exercises (don't give an answer before they've tried)" : "Deutsch hub: one grammar point", ...(on === "exercises" ? exerciseContext() || {} : {}), unit: uid, level: p.level, rule: `${p.title} [${gid}]`,
      progress: `${p.done}/${p.total}, ${p.right} right`, slips: p.slip_topics.join(", ") || "none", practice_set: set(),
      ...(related.length ? { explainers: related.map((c) => `${c.title} [${c.id}]`).join("; ") } : {}), ...(d.video ? { video: "yes, on its Explanation" } : {}),
      explain: d.explain.slice(0, 1500) },
    suggestions: ["Give me 5 quick sentences to test this.", "What's the most common mistake here?", "Compare this with English."] }));
  openTab(tab === "practice" ? "exercises" : "explain");
  // (Tandem: the rule asked for again, or its practice, in the tab it's open in: the other half, as it was left)
  return { reroute: (hash) => {
    const m = /^#\/de\/grammar\/([a-z0-9-]+)\/([a-z0-9-]+)(\/practice)?$/.exec(hash);
    if (!m || m[1] !== uid || m[2] !== gid) return false;
    const t = m[3] ? "exercises" : "explain";
    if (t !== on) openTab(t);
    return true;
  } };
}
