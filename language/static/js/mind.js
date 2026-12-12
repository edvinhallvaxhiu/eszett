// Deutsch · Memories: the Learner Mind (app/mind.py), the one memory every Claude role in the course reads.
// A line on the learner's exam goal (the form is in Settings); what Claude knows, by section, each item with its confidence, how far it's established and
// where it was seen, with Edit, Pin, Private and Forget (optional: nothing here waits for the learner), its evidence and
// its history with Undo; then what Claude's upkeep did (Activity), what was retired, what's blocked from being
// relearnt, and its queue. Exports and import at the foot. Once Tandem was used, a Tandem tab: the teacher's own working
// notes there (its notes, today's tasks, its reminders, the sections it marked done; GET ag/memory), each task and
// reminder removable by the learner (POST ag/memory/remove: the teacher sees that it was).
import { $, $$, esc, icon, ICONS, pageContext, toast, modal, confirmDialog, popupMenu, ago, bar, store, plural, refreshBadges } from "/js/core.js";
import { de, onServer, studyKind, profileId, ownKey, deThread, hubTabs, fold, fmtDate, fmtDuration } from "./common.js";

export const TYPE = {
  gap: ["Gap", "Keeps getting wrong", "alert"], strength: ["Strength", "Good at", "check"], works: ["Works", "What works", "spark"],
  doesnt: ["Doesn't work", "What doesn't", "x"], preference: ["Preference", "Likes to learn", "pencil"], goal: ["Goal", "Goal", "target"],
};
const SECTIONS = [
  ["strength", "Strengths", ["strength"], "What you reliably get right. Claude builds on it and doesn't drill it."],
  ["gap", "Gaps", ["gap"], "Errors that keep coming back, each with its rule. They fade once you get them right for a while."],
  ["works", "What works for me", ["works"], "Ways of practising that help you."],
  ["doesnt", "What doesn't", ["doesnt"], "Formats that fail or annoy you: Claude avoids them."],
  ["preference", "Preferences", ["preference"], "How you want to be taught."],
];
const SHORT_LIST = 5; // a section's items before "Show all"
const REASON = { resolved: "Fixed", duplicate: "Merged into another", contradicted: "Contradicted", stale: "Out of date", unsupported: "Not supported", rejected: "You said not true", irrelevant: "Not about learning German" };
const TABS = [["known", "Current"], ["activity", "Activity"], ["retired", "Recently retired"], ["blocked", "Blocked"], ["background", "Background"]];

/* ---------- small pieces, shared with the Playground's compact list ---------- */
const human = (x) => (x.verified || []).some((v) => String(v.by || "").startsWith("human:"));
export function trust(x) {
  if (human(x)) return String(x.generated?.by || "").startsWith("teacher:") // (mind.py TEACHER: you asked your teacher to remember it)
    ? ["confirmed", "From you, via your teacher", "ok", "You asked your teacher in Tandem to remember this"] : ["confirmed", "From you", "ok", "You told Claude this or edited it"];
  if ((x.verified || []).some((v) => String(v.by || "").startsWith("process:"))) return ["checked", "Checked by Claude", "accent", "Claude checked it against your records"];
  // Stable without your word: carried over from the old Playground memory, or backed by several of your records.
  if (x.status === "stable") return String(x.generated?.by || "").includes("migrate")
    ? ["carried", "Carried over", "", "From your earlier Playground sessions"]
    : ["established", "Established", "", "Seen in several of your records"];
  return ["tentative", "Tentative", "", "Claude's hypothesis: more evidence firms it up or retires it"];
}
export const confWord = (c) => (c > 0.75 ? "firm" : c < 0.45 ? "tentative" : "likely"); // (mind.py labels by the same bands)
const dayOf = (id) => { const m = String(id || "").match(/^(\d{4})(\d{2})(\d{2})/); return m ? new Date(+m[1], +m[2] - 1, +m[3]) : null; };
const shortDay = (d) => d ? fmtDate(d) : "";
const when = (iso) => { const t = Date.parse(iso || ""); return Number.isFinite(t) ? ago(t) : ""; };

/** Where a piece of evidence came from: a label and, when there's a page for it, a link. titles: Playground sid → title. */
export function source(src, titles = {}) {
  const s = String(src || ""), i = s.indexOf(":"), kind = i < 0 ? s : s.slice(0, i), id = i < 0 ? "" : s.slice(i + 1);
  const day = shortDay(dayOf(id));
  const at = (label) => (day ? `${label}, ${day}` : label);
  switch (kind) {
    case "pg": // ("pg:drill": a drill attempt, which has no session of its own)
      if (id === "drill") return { label: "Saved card", href: "#/de/drills" };
      { // (Tandem's cards of a day, ag-YYYYMMDD: no Playground session the learner made, and no title)
        const m = id.match(/^ag-(\d{4})(\d{2})(\d{2})$/);
        if (m) { const d = shortDay(new Date(+m[1], +m[2] - 1, +m[3])); return { label: "Tandem cards, " + d, href: `#/de/tandem/cards/${m[1]}-${m[2]}-${m[3]}`, day: d }; }
      }
      return { label: titles[id] ? `Playground “${titles[id]}”` : at("Playground session"), href: id ? `#/de/playground/${id}` : "", day };
    case "talk": return { label: at("Speaking"), href: id ? `#/de/speak/${id}` : "#/de/speak" };
    case "write": return { label: at("Writing"), href: id ? `#/de/write/${id}` : "#/de/write" };
    case "unit": { const [uid, step] = id.split(":"); return { label: `Unit ${uid.toUpperCase().replace(/-0*/, " ")}${step === "check" ? " Check" : ""}`, href: uid ? `#/de/unit/${uid}${step && step !== "check" ? "/" + step : ""}` : "" }; }
    case "level": return { label: `Prüfung ${id}`, href: id ? `#/de/level/${id}` : "" };
    case "review": return { label: `Review${/^\d{4}-\d\d-\d\d$/.test(id) ? ", " + shortDay(new Date(id + "T12:00")) : ""}`, href: "#/de/review" };
    case "reader": return { label: "Listen & read", href: id ? `#/de/input/${id}` : "#/de/input" };
    case "chat": return id.startsWith("ag:") ? { label: "Tandem", href: "#/de/tandem" } : { label: "Tutor chat", href: "" }; // (ag:<profile>: Tandem's thread)
    case "human": return { label: "You", href: "" };
    case "import": return { label: "Imported", href: "" };
    case "settings": return { label: "Settings", href: "#/de/settings" };
    case "": return { label: "", href: "" };
    default: return { label: kind[0].toUpperCase() + kind.slice(1), href: "" };
  }
}
function sourceChip(src, titles) {
  const s = source(src, titles);
  if (!s.label) return "";
  return s.href ? `<a class="chip mk-src" href="${esc(s.href)}">${esc(s.label)}</a>` : `<span class="chip mk-src">${esc(s.label)}</span>`;
}
export const sourcesOf = (x) => [...new Set((x.evidence || []).slice().reverse().map((e) => e.src).filter(Boolean))];
const who = (by) => {
  const b = String(by || "");
  if (b.startsWith("human:")) return "You";
  if (b.startsWith("teacher:")) return "Your teacher in Tandem"; // (mind.py TEACHER: at your word, so Undo is yours)
  return { "process:ingest": "Claude, learning", "process:mind-lint": "Claude, tidying", "process:decay": "Daily recompute",
    "process:migrate-memory-json": "Carried over", "process:import": "Import" }[b] || (b.startsWith("process:") ? "Claude" : b || "—");
};

/** A history line in words: what that change did to the item. */
function change(h) {
  const b = h.before, a = h.after;
  if (!b && a) return h.op === "undo" ? "Brought back" : h.op === "migrate" ? "Carried over" : "Learnt";
  if (b && !a) return "Removed";
  const out = [];
  if (b.status !== a.status) out.push(a.status === "deprecated" ? `Retired (${(REASON[a.reason] || a.reason || "").toLowerCase()})`
    : b.status === "deprecated" ? "Brought back" : a.status === "stable" ? (String(h.by || "").startsWith("human:") ? "Confirmed" : "Firmed up") : `Now ${a.status}`);
  if (b.title !== a.title || b.text !== a.text) out.push("Reworded");
  if (b.pinned !== a.pinned) out.push(a.pinned ? "Pinned" : "Unpinned");
  if (b.private !== a.private) out.push(a.private ? "Made private" : "Not private");
  if (b.type !== a.type) out.push(`Now ${(TYPE[a.type]?.[0] || a.type).toLowerCase()}`);
  if ((a.verified || []).length > (b.verified || []).length && !out.includes("Confirmed")) out.push("Confirmed");
  if ((a.evidence_count || 0) !== (b.evidence_count || 0)) out.push((a.evidence_count || 0) > (b.evidence_count || 0) ? "Seen again" : "Evidence changed");
  if (JSON.stringify(a.tags) !== JSON.stringify(b.tags)) out.push("Tags changed");
  if (a.stale_after !== b.stale_after || a.target_date !== b.target_date) out.push("Dated");
  if (!out.length && Math.abs((a.confidence || 0) - (b.confidence || 0)) >= 0.01) out.push(`Confidence ${Math.round(b.confidence * 100)} → ${Math.round(a.confidence * 100)}%`);
  return out.join(", ") || "Updated";
}

/* ---------- the page ---------- */
export async function render(view) {
  studyKind("browse");
  const st = { d: null, titles: {}, tab: store.get(ownKey("mind.tab"), "known"), open: new Set(), details: {}, editing: null,
    stale: false, log: null, folds: { gap: true }, all: new Set() };
  const [d, pg, tm] = await Promise.all([de("mind"), de("pg/sessions").catch(() => ({ sessions: [] })), de("ag/memory").catch(() => null)]);
  st.d = d;
  st.tm = tm?.used ? tm : null; // (Tandem's part: only once it was used)
  if (st.tab === "tandem" && !st.tm) st.tab = "known";
  for (const s of pg.sessions || []) st.titles[s.id] = s.title || s.focus || "";

  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner mk-page">
    <div class="page-head"><div><h1>Memories</h1>
      <p class="sub">What Claude knows about you. It keeps itself up to date.</p></div>${hubTabs("Memories")}</div>
    <div class="row-gap"><a class="btn" href="#/de/mind/wiki">${icon("book")}Read as a wiki</a>
      <button class="btn" id="mk-add">${ICONS.plus}Tell Claude something</button></div>
    <div id="mk-body"></div>
  </div></div>`;
  const root = view.firstElementChild, body = $("#mk-body", view); // (listeners on the page, not #view: it outlives the page)

  const paint = () => {
    if (!root.isConnected) return; // left meanwhile (a request that ended after another page took #view): nothing to paint
    const d = st.d;
    if (d.error) {
      body.innerHTML = `<section class="card mk-error"><div class="card-head"><h3>${icon("alert")}Your memory can't be read</h3></div>
        <p>${esc(d.error)}</p><p class="muted small">Nothing is written to it until this is fixed, so nothing is lost. Yesterday's copy is kept beside it in your progress folder.</p></section>`;
      return;
    }
    const y = $(".page", view).scrollTop;
    const tabs = st.tm ? [TABS[0], ["tandem", "Tandem"], ...TABS.slice(1)] : TABS;
    body.innerHTML = goalLine(d) + `<div class="mk-tabs" role="tablist"><span class="seg">${tabs.map(([k, l]) =>
        `<button role="tab" data-tab="${k}" class="${st.tab === k ? "on" : ""}">${l}${tabCount(k)}</button>`).join("")}</span></div>
      <div id="mk-tab">${tabBody()}</div>` + footer();
    $(".page", view).scrollTop = y;
    for (const id of st.open) if (st.details[id]) fillDetail(id);
    refreshBadges();
  };
  const tabCount = (k) => {
    const d = st.d, n = k === "retired" ? d.items.filter((x) => x.status === "deprecated").length
      : k === "blocked" ? d.blocked.length : k === "background" ? d.jobs.length : 0;
    return n ? ` <span class="mk-count">${n}</span>` : "";
  };

  /* ----- Your goal: a line here, the form in Settings ----- */
  const goalLine = (d) => {
    const ex = d.exam, others = d.items.filter((x) => x.type === "goal" && x.status !== "deprecated" && x.id !== ex?.id); // (any goal but the exam's own)
    const left = ex?.days_left;
    return `<p class="mk-goal-line small"><span>${ex ? `${esc(ex.exam)} ${esc(ex.level)}${left == null ? "" : left < 0 ? ` · ${-left} days ago` : ` · ${left} day${left === 1 ? "" : "s"} left`}` : "No exam set"}</span><a href="#/de/settings">Settings</a></p>
      ${others.length ? `<ul class="mk-goals">${others.map((x) => `<li>${icon("flag")}<span>${esc(x.text)}</span>${x.target_date ? `<span class="muted small">${esc(x.target_date)}</span>` : ""}</li>`).join("")}</ul>` : ""}`;
  };

  /* ----- a row ----- */
  const row = (x) => {
    const [, tl, tc, tt] = trust(x), srcs = sourcesOf(x), places = srcs.filter((s) => s !== "human").length;
    const open = st.open.has(x.id), editing = st.editing === x.id;
    const main = editing ? `<div class="mk-edit"><input class="text-in" data-e="title" value="${esc(x.title)}" maxlength="60" placeholder="Title">
        <textarea class="text-in" data-e="text" rows="3" maxlength="240">${esc(x.text)}</textarea>
        <div class="row-gap"><button class="btn small primary" data-save>Save</button><button class="btn small ghost" data-cancel>Cancel</button></div></div>`
      : `<button class="mk-main" data-toggle aria-expanded="${open}"><span class="mk-title">${esc(x.title)}${x.pinned ? `<span class="mk-flag" title="Pinned: always given to Claude">${ICONS.bookmark}</span>` : ""}${x.private ? `<span class="mk-flag" title="Private: kept out of conversations and texts">${ICONS.lock}</span>` : ""}${x.parked_for ? `<span class="chip" title="About ${esc(x.parked_for)} grammar: not one to drill yet. Kept out of what Claude is told until you reach ${esc(x.parked_for)} (pin it to keep it in).">for ${esc(x.parked_for)}</span>` : ""}</span>
          ${x.text && x.text !== x.title ? `<span class="mk-text">${esc(x.text)}</span>` : ""}</button>`;
    return `<div class="mk-row ${open ? "open" : ""}" data-id="${esc(x.id)}">
      ${main}
      <div class="mk-meta">
        <span class="mk-conf" title="Confidence ${Math.round(x.confidence * 100)}%: ${confWord(x.confidence)}">${bar(x.confidence, x.confidence > 0.75 ? "good" : x.confidence < 0.45 ? "weak" : "")}<span class="muted small">${confWord(x.confidence)}</span></span>
        <span class="chip ${tc}" title="${esc(tt)}">${esc(tl)}</span>
        ${places > 1 ? `<span class="muted small">seen in ${places} places</span>` : ""}
        ${srcs.filter((s) => s !== "human").slice(0, 2).map((s) => sourceChip(s, st.titles)).join("")}
      </div>
      ${editing ? "" : `<div class="mk-acts"><span class="mk-more-wrap"><button class="icon-btn" data-edit title="Edit">${ICONS.pencil}</button>
          <button class="icon-btn ${x.pinned ? "on" : ""}" data-pin title="${x.pinned ? "Unpin" : "Pin: always give this to Claude"}">${ICONS.bookmark}</button>
          <button class="icon-btn ${x.private ? "on" : ""}" data-private title="${x.private ? "Not private any more" : "Private: keep it out of conversations and texts"}">${ICONS.lock}</button>
          <button class="icon-btn" data-forget-menu title="Forget…">${ICONS.trash}</button></span></div>`}
      <div class="mk-detail" ${open ? "" : "hidden"}>${open && st.details[x.id] ? "" : `<span class="muted small">Loading…</span>`}</div>
    </div>`;
  };
  const detailHtml = (x, history) => {
    const ev = (x.evidence || []).slice().reverse();
    const lines = history.filter((h) => h.op !== "undo" && !h.redacted && JSON.stringify(h.before) !== JSON.stringify(h.after));
    const undone = new Set(history.filter((h) => h.undoes).map((h) => h.undoes));
    return `${x.detail ? `<p class="mk-d">${esc(x.detail)}</p>` : ""}
      ${(x.tags || []).length ? `<div class="chips">${x.tags.map((t) => `<span class="chip co-chip">${esc(t)}</span>`).join("")}</div>` : ""}
      <div class="mk-cols"><div><h4>Evidence <span class="muted small">${plural(x.evidence_count || ev.length, "time")} in all${ev.length < (x.evidence_count || 0) ? ", newest shown" : ""}</span></h4>
        ${ev.length ? `<ul class="mk-ev">${ev.map((e) => `<li><span class="mk-sign ${e.sign < 0 ? "neg" : "pos"}" title="${e.sign < 0 ? "Against" : "For"}">${e.sign < 0 ? "−" : "+"}</span>
          <span>${sourceChip(e.src, st.titles) || `<span class="chip mk-src">${esc(e.role || "")}</span>`}${e.note ? ` <span class="small">${esc(e.note)}</span>` : ""}</span><span class="muted small">${when(e.ts)}</span></li>`).join("")}</ul>`
          : `<p class="muted small">No evidence yet.</p>`}</div>
      <div><h4>History</h4>${lines.length ? `<ul class="mk-hist">${lines.slice(0, 12).map((h) => `<li><span><b>${esc(change(h))}</b> <span class="muted small">${esc(who(h.by))} · ${when(h.ts)}</span></span>
          ${undone.has(h.hid) ? `<span class="muted small">undone</span>` : `<button class="btn small ghost" data-undo="${esc(h.hid)}">Undo</button>`}</li>`).join("")}</ul>`
          : `<p class="muted small">No changes recorded.</p>`}</div></div>`;
  };
  const fillDetail = (id) => {
    const node = $(`.mk-row[data-id="${CSS.escape(id)}"] .mk-detail`, view), info = st.details[id];
    if (node && info) node.innerHTML = detailHtml(info.item, info.history);
  };

  /* ----- Tandem: the teacher's working notes ----- */
  const STATUS = { open: "", done: "Done today", deferred: "Put off", dropped: "Dropped" };
  const tandemBody = () => {
    const m = st.tm, rem = m.reminders;
    const rm = (kind, id) => `<button class="icon-btn" data-tm-remove="${kind}" data-tm-id="${esc(id)}" title="Remove from your teacher's plan">${ICONS.trash}</button>`;
    const line = (bits) => bits.filter(Boolean).map(esc).join(" · ");
    const card = (title, inner) => `<section class="card"><div class="card-head"><h3>${title}</h3></div>${inner}</section>`;
    const tasks = m.tasks.map((t) => `<div class="mk-simple"><span><b>${esc(t.text)}</b><span class="muted small">${line([
        t.removed ? "Removed by you" : STATUS[t.status], t.why, t.target, t.by === "teacher" ? "added by your teacher" : ""])}</span></span>
      ${t.status === "open" ? rm("task", t.id) : ""}</div>`).join("");
    const due = rem.due.map((x) => `<div class="mk-simple"><span><b>${esc(x.text)}</b><span class="muted small">${line([
        x.late_days ? `${x.when}, ${x.late_days} day${x.late_days === 1 ? "" : "s"} late` : x.when, x.target])}</span></span>${rm("reminder", x.id)}</div>`).join("");
    const waiting = rem.waiting.map((x) => `<div class="mk-simple"><span><b>${esc(x.text)}</b><span class="muted small">${line([
        x.when, x.until ? `until ${x.until}` : "", x.target])}</span></span>${rm("reminder", x.id)}</div>`).join("");
    const closed = rem.closed.map((x) => `<div class="mk-simple tm-closed"><span><span>${esc(x.text)}</span><span class="muted small">${line([
        x.removed ? "Removed by you" : x.status === "done" ? "Done" : x.expired ? "Expired" : "Dropped", x.closed])}</span></span></div>`).join("");
    const units = m.units.map((u) => `<div class="mk-simple"><span><b>${esc(u.label)}</b><span class="muted small">${line([
        u.done_at ? `Completed with your teacher on ${u.done_at}` : "",
        ...u.sections.map((x) => `${SECTION_LABEL[x.section] || x.section} on ${x.at}${x.state === "open" ? " (slipped since)" : ""}`)])}</span></span></div>`).join("");
    return `<p class="muted small mk-hint">Your teacher's own working notes in Tandem: what it plans and wants to come back to. You can remove a task or a reminder you don't want; it sees that you did. To clear them all, reset Tandem in <a href="#/de/settings">Settings</a>.</p>
      ${m.notes ? card("Its notes", `<p class="tm-notes">${esc(m.notes)}</p>`) : ""}
      ${card("Today", tasks || `<p class="muted small">No tasks today yet.</p>`)}
      ${card("Reminders", (due ? `<span class="eyebrow">Due</span>${due}` : "") + (waiting ? `<span class="eyebrow">Coming up</span>${waiting}` : "")
        + (!due && !waiting ? `<p class="muted small">Nothing waiting.</p>` : "")
        + (closed ? `<div data-sec="tmclosed">${fold("Closed in the last two weeks", closed, { open: !!st.folds.tmclosed, meta: String(rem.closed.length) })}</div>` : ""))}
      ${units ? card("Done with your teacher", units) : ""}`;
  };
  const SECTION_LABEL = { words: "Words", grammar: "Grammar", read: "Reading", speak: "Speaking", write: "Writing", check: "The Check" };

  /* ----- tabs ----- */
  const tabBody = () => {
    const d = st.d;
    if (st.tab === "tandem" && st.tm) return tandemBody();
    if (st.tab === "known") {
      const live = d.items.filter((x) => x.status !== "deprecated");
      const full = SECTIONS.map(([k, title, types, hint]) => [k, title, hint, live.filter((x) => types.includes(x.type))
        .sort((a, b) => (b.pinned - a.pinned) || (b.confidence - a.confidence))]);
      const empty = full.filter(([, , , xs]) => !xs.length).map(([, t]) => t);
      if (!live.filter((x) => x.type !== "goal").length) return `<div class="empty-state compact">${icon("brain")}<h2>Nothing yet</h2>
        <p class="muted">Claude learns from your sessions, conversations, writing and reviews, in the background. You can also tell it something yourself.</p></div>`;
      return full.filter(([, , , xs]) => xs.length).map(([k, title, hint, xs]) => `<div data-sec="${k}">${fold(title,
          `<p class="muted small mk-hint">${hint}</p>${(st.all.has(k) ? xs : xs.slice(0, SHORT_LIST)).map((x) => row(x)).join("")}
          ${xs.length > SHORT_LIST && !st.all.has(k) ? `<button class="btn small ghost mk-all" data-show-all="${k}">Show all ${xs.length}</button>` : ""}`,
          { open: !!st.folds[k], meta: String(xs.length), cls: "mk-sec" })}</div>`).join("")
        + (empty.length ? `<p class="muted small mk-nothing">Nothing yet under ${empty.join(", ")}.</p>` : "");
    }
    if (st.tab === "activity") {
      if (!st.log) { loadLog(); return `<p class="muted small">Loading…</p>`; }
      return st.log.length ? `<section class="card"><ul class="mk-log">${st.log.slice(0, 120).map((e, i) => `<li>
          <span class="mk-op">${esc(e.op)}</span><span class="mk-log-main"><span>${esc(e.summary)}</span>
          ${e.lines?.length ? `<details><summary class="muted small">${plural(e.lines.length, "change")}</summary><ul>${e.lines.map((l) => `<li class="small">${esc(l)}</li>`).join("")}</ul></details>` : ""}</span>
          <span class="muted small" title="${esc(e.ts)}">${when(e.ts)}</span></li>`).join("")}</ul></section>`
        : `<div class="empty-state compact"><p class="muted">Nothing has happened yet.</p></div>`;
    }
    if (st.tab === "retired") {
      const xs = d.items.filter((x) => x.status === "deprecated").sort((a, b) => Date.parse(b.updated) - Date.parse(a.updated));
      return xs.length ? `<section class="card"><p class="muted small mk-hint">Kept for 90 days, then dropped. Bring one back if it was retired by mistake.</p>
          ${xs.map((x) => `<div class="mk-simple" data-id="${esc(x.id)}"><span><b>${esc(x.title)}</b><span class="muted small">${esc(TYPE[x.type]?.[0] || x.type)} · ${esc(REASON[x.reason] || x.reason || "retired")}${x.superseded_by ? ` (now “${esc(d.items.find((y) => y.id === x.superseded_by)?.title || "another")}”)` : ""} · ${when(x.updated)}</span></span>
            <button class="btn small" data-restore>Bring back</button></div>`).join("")}</section>`
        : `<div class="empty-state compact"><p class="muted">Nothing retired lately.</p></div>`;
    }
    if (st.tab === "blocked") {
      return d.blocked.length ? `<section class="card"><p class="muted small mk-hint">Things you said not to remember. Claude never learns them again unless you allow it.</p>
          ${d.blocked.slice().reverse().map((b) => `<div class="mk-simple"><span><b>${esc(b.label)}</b><span class="muted small">${TYPE[b.type] ? esc(TYPE[b.type][0]) + " · " : ""}${when(b.ts)}</span></span>
            <button class="btn small ghost" data-unblock="${esc(b.hash)}">Allow again</button></div>`).join("")}</section>`
        : `<div class="empty-state compact"><p class="muted">Nothing blocked. “Forget and never relearn” puts things here.</p></div>`;
    }
    // background
    const jobs = d.jobs.slice().sort((a, b) => (a.next_at || 0) - (b.next_at || 0));
    return `<section class="card mk-bg"><div class="card-head"><h3>How Claude keeps this up to date</h3>
        <button class="btn small" data-tidy>${ICONS.wand}Tidy now</button></div>
      <p class="muted small mk-hint">After each session, text or review, Claude updates this by itself. Now and then it tidies: merges duplicates and retires what's fixed.</p>
      <p class="small">${d.pending ? `<b>${plural(d.pending, "note")}</b> waiting to be learnt` : "Every note is learnt"}${d.last_lint ? ` · last tidied ${when(d.last_lint)}` : ""}.</p>
      ${jobs.length ? `<ul class="mk-jobs">${jobs.map((j) => `<li class="${esc(j.state)}"><span class="mk-dot"></span><span><b>${esc(jobLabel(j))}</b>
          <span class="muted small">${jobState(j)}</span>${j.last_error ? `<span class="muted small mk-err">Last try: ${esc(j.last_error)}</span>` : ""}</span></li>`).join("")}</ul>`
        : `<p class="muted small">Nothing queued.</p>`}</section>`;
  };
  const jobLabel = (j) => {
    if (j.kind === "lint") return "Tidy the memory";
    if (j.kind === "decay") return "Recompute confidence";
    if (j.kind === "cards") return "Tidy your review cards"; // (not the memory: it runs here for the queue, deutsch.py card_upkeep)
    const ref = String(j.ref || "");
    if (ref === "inbox") return "Learn from recent notes";
    return `Learn from ${source(ref, st.titles).label || ref}`;
  };
  const jobState = (j) => {
    if (j.state === "running") return "running now";
    const secs = (j.next_at || 0) - Date.now() / 1000;
    return (secs > 30 ? `in ${fmtDuration(secs / 60, { approx: true })}` : "soon") + (j.attempts ? ` · try ${j.attempts + 1}` : "");
  };

  /* ----- footer ----- */
  const footer = () => `<div data-sec="foot">${fold("Take it with you", `<p class="muted small">Your memories are plain files. Export them, or import notes or another assistant's memory (what helps teach you German is kept, tentative until the evidence backs it).</p>
    <div class="row-gap"><button class="btn small" data-export="okf">${ICONS.arrowDown}Export (.zip)</button><button class="btn small" data-export="claude">${ICONS.file}Export for Claude Code</button>
      <button class="btn small" data-import>${ICONS.arrowUp}Import</button></div>`, { open: !!st.folds.foot })}</div>`;

  /* ----- data ----- */
  const apply = (d) => { if (d && Array.isArray(d.items)) st.d = d; st.log = st.tab === "activity" ? null : st.log; paint(); };
  const reload = async () => {
    if (st.editing) { st.stale = true; return; }
    st.stale = false;
    try {
      st.d = await de("mind");
      st.log = null;
      for (const id of st.open) st.details[id] = await de(`mind/item?id=${encodeURIComponent(id)}`).catch(() => null);
      paint();
    } catch (e) { console.warn(e); }
  };
  const loadLog = async () => {
    try { st.log = (await de("mind/log")).log || []; } catch (e) { st.log = []; toast(e.message); }
    if (st.tab === "activity" && root.isConnected) $("#mk-tab", view).innerHTML = tabBody();
  };
  const act = async (path, req, btn) => {
    if (btn) btn.disabled = true;
    try {
      const d = await de(path, req);
      for (const id of [...st.open]) st.details[id] = await de(`mind/item?id=${encodeURIComponent(id)}`).catch(() => (st.open.delete(id), null));
      apply(d);
      return d;
    } catch (e) { toast(e.message); if (btn) btn.disabled = false; }
  };

  /* ----- what the learner does ----- */
  root.addEventListener("click", async (e) => {
    const t = e.target.closest("button, a");
    if (!t || !root.contains(t)) return;
    const rowEl = t.closest(".mk-row, .mk-simple"), id = rowEl?.dataset.id;
    if (t.dataset.tab) { st.tab = t.dataset.tab; store.set(ownKey("mind.tab"), st.tab); return paint(); }
    if (t.dataset.tmRemove) {
      const kind = t.dataset.tmRemove, tid = t.dataset.tmId;
      const x = kind === "task" ? st.tm.tasks.find((y) => y.id === tid) : [...st.tm.reminders.due, ...st.tm.reminders.waiting].find((y) => y.id === tid);
      const ok = await confirmDialog({ title: kind === "task" ? "Remove this task?" : "Remove this reminder?", ok: "Remove", danger: true,
        body: `“${x?.text || ""}” comes off your teacher's plan. It sees that you removed it, so it won't simply bring it back.` });
      if (!ok) return;
      t.disabled = true;
      try { st.tm = await de("ag/memory/remove", { kind, id: tid }); paint(); toast("Removed"); } catch (err) { toast(err.message); t.disabled = false; }
      return;
    }
    if (t.dataset.toggle !== undefined) {
      const open = !st.open.has(id);
      open ? st.open.add(id) : st.open.delete(id);
      rowEl.classList.toggle("open", open);
      t.setAttribute("aria-expanded", open);
      const det = $(".mk-detail", rowEl);
      det.hidden = !open;
      if (open) {
        st.details[id] = await de(`mind/item?id=${encodeURIComponent(id)}`).catch((err) => (toast(err.message), null));
        st.details[id] ? fillDetail(id) : (det.innerHTML = "");
      }
      return;
    }
    if (t.dataset.edit !== undefined) { st.editing = id; paint(); $(`.mk-row[data-id="${CSS.escape(id)}"] textarea`, view)?.focus(); return; }
    if (t.dataset.cancel !== undefined) { st.editing = null; paint(); if (st.stale) reload(); return; }
    if (t.dataset.save !== undefined) {
      const title = $("[data-e=title]", rowEl).value.trim(), text = $("[data-e=text]", rowEl).value.trim();
      if (!text) return toast("Say what Claude should know.");
      st.editing = null;
      await act("mind/edit", { id, title, text }, t);
      return st.stale && reload();
    }
    if (t.dataset.pin !== undefined) { const x = st.d.items.find((y) => y.id === id); return act("mind/pin", { id, on: !x.pinned }, t); }
    if (t.dataset.private !== undefined) { const x = st.d.items.find((y) => y.id === id); return act("mind/private", { id, on: !x.private }, t); }
    if (t.dataset.forgetMenu !== undefined) {
      return popupMenu(t, [
        { label: "Forget", hint: "Claude may learn it again", icon: "trash", onClick: () => forget(id, false) },
        { label: "Forget and never relearn", icon: "eyeOff", onClick: () => forget(id, true) },
      ]);
    }
    if (t.dataset.undo) {
      const d = await act("mind/undo", { hid: t.dataset.undo }, t);
      if (d) toast("Undone.");
      return;
    }
    if (t.dataset.tidy !== undefined) { const d = await act("mind/tidy", {}, t); if (d) toast("Claude will tidy in the background."); return; }
    if (t.dataset.restore !== undefined) return act("mind/restore", { id }, t);
    if (t.dataset.unblock) return act("mind/unblock", { hash: t.dataset.unblock }, t);
    if (t.dataset.showAll) { st.all.add(t.dataset.showAll); return paint(); }
    if (t.dataset.export) return exportAs(t.dataset.export, t);
    if (t.dataset.import !== undefined) return importDialog();
  });
  root.addEventListener("toggle", (e) => { const sec = e.target.closest(".fold")?.parentElement.dataset.sec; if (e.target.matches(".fold") && sec) st.folds[sec] = e.target.open; }, true); // (a repaint keeps what's open)
  root.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && st.editing) { st.editing = null; paint(); if (st.stale) reload(); } // (as Cancel)
  });
  $("#mk-add", view).onclick = addDialog;

  async function forget(id, block) {
    const x = st.d.items.find((y) => y.id === id);
    const ok = await confirmDialog({ title: block ? "Forget and never relearn?" : "Forget this?", ok: "Forget", danger: true,
      body: `“${x?.title || ""}” is deleted with its evidence and history: there's no undo.${block ? " Claude won't learn it again unless you allow it under Blocked." : " Claude may learn it again if it keeps seeing it."}` });
    if (!ok) return;
    st.open.delete(id);
    await act("mind/forget", { id, block });
  }
  async function exportAs(fmt, btn) {
    btn.disabled = true;
    try {
      const r = await de(`mind/export?fmt=${fmt}`);
      if (fmt === "okf") {
        const bytes = Uint8Array.from(atob(r.zip_b64), (c) => c.charCodeAt(0));
        const a = document.createElement("a");
        a.href = URL.createObjectURL(new Blob([bytes], { type: "application/zip" }));
        a.download = "memories.zip";
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 10_000);
      } else {
        await modal({ title: "Exported for Claude Code", actions: [{ label: "Copy the path", value: () => { navigator.clipboard?.writeText(r.path); toast("Copied."); return true; } }, { label: "Done", primary: true }],
          body: `<p>${plural(r.files, "file")} in Claude Code's memory format. Copy the folder's path, then point another project's memory setting at it.</p>
            <p class="muted small">Nothing is written to your own Claude Code memory.</p>` });
      }
    } catch (e) { toast(e.message); }
    btn.disabled = false;
  }
  async function importDialog() {
    let zip = null;
    await modal({
      title: "Import into your memory", actions: [],
      body: `<p class="muted small">Paste another assistant's memory of you, your own notes, or Markdown memory files; or choose a memories zip or a zip of Claude Code memories. Claude keeps what helps teach you German, tentative until the evidence backs it; personal facts are left out.</p>
        <textarea class="text-in mk-import-text" rows="8" placeholder="e.g. “Prefers corrections at the end. Keeps mixing up Dativ and Akkusativ…”"></textarea>
        <div class="row-gap mk-import-foot"><label class="btn small">${ICONS.file}Choose a file<input type="file" accept=".zip,.md,.txt" hidden></label><span class="muted small mk-import-file"></span>
          <span class="spacer"></span><button class="btn primary" data-go>Import</button></div>`,
      onMount: (node, close) => {
        const ta = $(".mk-import-text", node), go = $("[data-go]", node);
        $("input[type=file]", node).onchange = async (e) => {
          const f = e.target.files[0];
          if (!f) return;
          $(".mk-import-file", node).textContent = f.name;
          if (/\.zip$/i.test(f.name)) {
            const buf = new Uint8Array(await f.arrayBuffer());
            let bin = "";
            for (let i = 0; i < buf.length; i += 0x8000) bin += String.fromCharCode(...buf.subarray(i, i + 0x8000));
            zip = btoa(bin);
            ta.value = ""; ta.disabled = true;
          } else { zip = null; ta.disabled = false; ta.value = await f.text(); }
        };
        go.onclick = async () => {
          if (!zip && !ta.value.trim()) return ta.focus();
          go.disabled = true; go.textContent = zip || /^---/m.test(ta.value) ? "Importing…" : "Claude is reading it…";
          try {
            const d = await de("mind/import", zip ? { zip_b64: zip } : { text: ta.value });
            close(true);
            apply(d);
            toast(d.imported ? `Claude took in ${plural(d.imported, "thing")}.` : "Nothing new to remember from that.");
          } catch (err) { toast(err.message); go.disabled = false; go.textContent = "Import"; }
        };
      },
    });
  }
  async function addDialog() {
    let type = "preference";
    await modal({
      title: "Tell Claude something", actions: [],
      body: `<p class="muted small">How you want to be taught, what works for you or what you keep getting wrong. Every Claude in the course will know it.</p>
        <div class="chips mk-add-types">${["preference", "works", "doesnt", "gap", "strength"].map((t) => `<button class="fchip ${t === type ? "on" : ""}" data-t="${t}">${esc(TYPE[t][1])}</button>`).join("")}</div>
        <textarea class="text-in mk-add-text" rows="3" maxlength="240" placeholder="e.g. “Correct me only at the end of a conversation.”"></textarea>
        <div class="row-gap mk-import-foot"><span class="spacer"></span><button class="btn primary" data-go>Remember</button></div>`,
      onMount: (node, close) => {
        node.addEventListener("click", (e) => { const b = e.target.closest("[data-t]"); if (!b) return; type = b.dataset.t; $$("[data-t]", node).forEach((x) => x.classList.toggle("on", x === b)); });
        $("[data-go]", node).onclick = async (e) => {
          const text = $(".mk-add-text", node).value.trim();
          if (!text) return $(".mk-add-text", node).focus();
          e.target.disabled = true;
          try { apply(await de("mind/add", { type, text })); close(true); toast("Claude will remember."); }
          catch (err) { toast(err.message); e.target.disabled = false; }
        };
      },
    });
  }

  paint();
  let timer;
  let tmTimer;
  const off = onServer((type, data) => {
    if (data?.profile && data.profile !== profileId()) return;
    if (type === "de.agentic" && data.do !== "open") { // (the teacher changed its plan: the Tandem tab follows)
      clearTimeout(tmTimer);
      tmTimer = setTimeout(async () => {
        const tm = await de("ag/memory").catch(() => null);
        if (!tm) return;
        const had = !!st.tm;
        st.tm = tm.used ? tm : null;
        if (st.tab === "tandem" && !st.tm) st.tab = "known";
        if (!st.editing && (had || st.tm)) paint();
      }, 400);
      return;
    }
    if (type !== "de.mind") return;
    clearTimeout(timer);
    timer = setTimeout(reload, 400); // a burst of writes (an ingest, then its render) repaints once
  });
  pageContext.set(() => ({ label: "Deutsch · Memories", thread: deThread(),
    context: { page: "Eszett: Memories (the learner's memory: goal, gaps, strengths, what works, preferences)",
      exam: st.d.exam ? `${st.d.exam.exam} ${st.d.exam.level} on ${st.d.exam.date}` : "none set",
      mind_rev: st.d.index_rev },
    suggestions: ["Is anything here wrong or out of date?", "What should I work on first, given all this?", "Explain my biggest gap with examples."] }));
  return { unmount() { off(); clearTimeout(timer); clearTimeout(tmTimer); } };
}
