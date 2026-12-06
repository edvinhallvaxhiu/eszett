// Deutsch · Saved: cards saved to do again (a Playground session's, or Tandem's teacher's), filtered by skill and level.
// A drill opens on its own page, fresh each time; every attempt is kept (and counts as evidence, like the card did in its
// session). In Tandem the teacher looks them up (look_up saved, get_result saved:<id>): the page says only what is live.
import { $, $$, esc, icon, ICONS, pageContext, toast, confirmDialog, go, store, ago } from "/js/core.js";
import { de, job, deThread, ownKey, studyKind, LEVELS, hubTabs, inTandem } from "./common.js";
import { renderCard, TYPES, CATEGORIES, scoreBadge } from "./cards/index.js";
import { imageUrl, KIND_OF } from "./playground.js";

const last = (d) => d.attempts[d.attempts.length - 1];
const scoreChip = (x) => (typeof x === "number" ? scoreBadge(x) : "");

export async function render(view, id) {
  studyKind(id ? "study" : "browse"); // (a drill sets its own kind once loaded; the list is browsing)
  return id ? drill(view, id) : list(view);
}

async function list(view) {
  const { drills } = await de("pg/drills");
  const f = { cat: store.get(ownKey("drills.cat"), "all"), level: store.get(ownKey("drills.level"), "all"), q: "" };
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner dr-page">
    <div class="page-head"><div><h1>Saved</h1></div>${hubTabs("Saved")}</div>
    <div class="filter-bar" ${drills.length ? "" : "hidden"}>
      <div class="search">${ICONS.search}<input class="dr-q" type="search" placeholder="Search titles and topics…"></div>
      <select id="dr-cat" aria-label="Kind">${[["all", "All kinds"], ...Object.entries(CATEGORIES).map(([k, [n]]) => [k, n])].map(([k, n]) => `<option value="${k}">${esc(n)} (${k === "all" ? drills.length : drills.filter((d) => d.category === k).length})</option>`).join("")}</select>
      <select id="dr-level" aria-label="Level">${["all", ...LEVELS].map((l) => `<option value="${l}">${l === "all" ? "All levels" : l}</option>`).join("")}</select>
    </div>
    <div class="dr-list dr-saved"></div>
  </div></div>`;
  const paint = () => {
    const q = f.q.toLowerCase();
    const items = drills.filter((d) => (f.cat === "all" || d.category === f.cat) && (f.level === "all" || d.level === f.level)
      && (!q || `${d.title} ${(d.focus || []).join(" ")} ${TYPES[d.type]?.[0] || ""}`.toLowerCase().includes(q)));
    $(".dr-list", view).innerHTML = items.length ? items.map((d) => {
      const [label, ic] = TYPES[d.type] || [d.type, "spark"];
      const l = last(d);
      return `<a class="dr-row" href="#/de/drills/${d.id}">${icon(ic)}
        <span class="dr-main"><span class="de-text dr-title">${esc(d.title || label)}</span>
          <span class="muted small">${esc(label)}${(d.focus || []).length ? " · " + d.focus.map(esc).join(", ") : ""}</span></span>
        <span class="dr-meta"><span class="muted small">${d.attempts.length ? `${d.attempts.length}× · ${ago(l.ts * 1000)}` : "not done yet"}</span>${scoreChip(l?.score)}
          <span class="level-badge lv-${esc(d.level)}">${esc(d.level)}</span></span></a>`;
    }).join("") : `<div class="empty-state compact">${drills.length ? `<p class="muted">Nothing matches these filters.</p>` : `<p class="muted">Nothing saved yet. Save a card with the bookmark in its corner.</p><a class="btn" href="#/de/playground">Go to Playground</a>`}</div>`;
  };
  const cat = $("#dr-cat", view), lvl = $("#dr-level", view);
  cat.value = f.cat; lvl.value = f.level;
  cat.onchange = () => { f.cat = cat.value; store.set(ownKey("drills.cat"), f.cat); paint(); };
  lvl.onchange = () => { f.level = lvl.value; store.set(ownKey("drills.level"), f.level); paint(); };
  $(".dr-q", view).oninput = (e) => { f.q = e.target.value.trim(); paint(); };
  paint();
  pageContext.set(() => ({ label: "Deutsch · Saved", thread: deThread(), context: { page: "Eszett: Saved (cards kept to do again: the Playground's and the teacher's)",
    shown: `${drills.length} saved` + (f.cat !== "all" || f.level !== "all" || f.q ? `; filtered to ${[f.cat !== "all" ? CATEGORIES[f.cat]?.[0] : "", f.level !== "all" ? f.level : "", f.q ? `"${f.q}"` : ""].filter(Boolean).join(", ")}` : "")
      + (inTandem() ? " (look_up saved lists them with ids)" : "") } }));
}

async function drill(view, id) {
  const d = await de("pg/drill/" + id);
  studyKind(KIND_OF[d.skill] || "study");
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner pg-canvas dr-one">
    <a class="back top" href="#/de/drills">${ICONS.arrowLeft}Saved</a>
    <div class="page-head"><div>
      <h1 class="de-text">${esc(d.title || TYPES[d.type]?.[0] || "Saved card")}</h1>
      <p class="sub">${esc(TYPES[d.type]?.[0] || d.type)} · ${d.attempts.length ? `done ${d.attempts.length}×` + (typeof last(d).score === "number" ? `, last ${Math.round(last(d).score * 100)}%` : "") : "not done yet"}</p></div>
      <div class="pg-head-actions"><button class="icon-btn" id="dr-del" title="Remove from Saved">${ICONS.trash}</button></div></div>
    ${d.attempts.length > 1 ? `<div class="dr-history" title="Your attempts">${d.attempts.slice(-12).map((a) => typeof a.score === "number" ? `<span style="--h:${Math.round(a.score * 100)}%" title="${Math.round(a.score * 100)}%"></span>` : `<span class="ungraded" title="Not graded"></span>`).join("")}</div>` : ""}
    <article class="dr-host"></article><div class="pg-tail"></div>
  </div></div>`;
  let handle = null, attempt = null; // attempt: how the go on screen went, once submitted
  const host = $(".dr-host", view);
  const show = async (card) => {
    handle?.destroy();
    handle = await renderCard(host, card, {
      mode: "drill", key: `drill.${id}`, imageUrl, src: `drill ${id}`, assess: (p) => job("pg/assess", { ...p, drill: id }),
      submit: async (result) => {
        const r = await de("pg/drills/attempt", { id, result });
        Object.assign(d, r.drill);
        attempt = r.drill.last;
        await show({ spec: d.spec, state: "done", result: r.drill.last });
        $(".pg-tail", view).innerHTML = `<div class="pg-wait"><span class="muted">Saved: attempt ${d.attempts.length}.</span><button class="btn small primary" id="dr-again">${ICONS.restart}Again</button></div>`;
        $("#dr-again").onclick = () => { attempt = null; $(".pg-tail", view).innerHTML = ""; show({ spec: d.spec, state: "open" }); };
      },
    });
  };
  await show({ spec: d.spec, state: "open" });
  $("#dr-del").onclick = async () => {
    if (!(await confirmDialog({ title: "Remove from Saved?", body: "Its attempts go too. The session it came from keeps the card.", ok: "Remove", danger: true }))) return;
    await de("pg/drills/delete", { id });
    toast("Removed from Saved");
    go("#/de/drills");
  };
  // (an attempt as the teacher reads it: the score and summary, then each mistake, then what they wrote or said; the
  // tries before it. In Tandem the card itself is a lookup away, get_result saved:<id>, so the message carries only its line)
  const pc = (x) => (typeof x === "number" ? `${Math.round(x * 100)}%` : "done");
  const attemptText = (a) => `${pc(a.score)}. ${a.summary || ""}`
    + ((a.errors || []).length ? `\nErrors:\n${a.errors.slice(0, 6).map((e) => `- ${e.wrong} → ${e.right}${e.topic ? ` (${e.topic})` : ""}`).join("\n")}` : "")
    + (a.answers?.text || a.answers?.transcript ? `\nTheir answer: ${String(a.answers.text || a.answers.transcript).slice(0, 400)}` : "");
  pageContext.set(() => ({ label: `Saved · ${d.title || d.type}`, thread: deThread(),
    context: { page: `Eszett: a saved card (${d.type}, ${d.level}) the learner is doing again`,
      drill: inTandem() ? `${d.id} · ${d.type} · ${d.level} · "${d.title || ""}"${d.spec.intro ? `: ${d.spec.intro}` : ""} (the whole card: get_result saved:${d.id})` : JSON.stringify(d.spec).slice(0, 4000),
      attempts: d.attempts.length ? `${d.attempts.length}: ${d.attempts.slice(-6).map((a) => pc(a.score)).join(", ")}` : "none yet",
      ...(attempt ? { attempt: attemptText(attempt).slice(0, 1500), note: "They've submitted this drill: explain fully." }
        : { note: "A graded drill: don't give its answers away before they submit; nudge, then hint." }) } }));
  return { unmount() { handle?.destroy(); } };
}
