// Deutsch · Playground: a blank canvas where the Playground teacher (the assistant panel, in its own conversation per
// session) builds exercises on the fly, one card at a time, from what it knows and remembers about the learner.
// The teacher writes a ```card block; the assistant panel hands it to applyCards, the server checks it, and the card
// appears here. When the learner submits it, the teacher is told how it went and adds the next one.
import { $, $$, esc, icon, ICONS, pageContext, toast, confirmDialog, modal, go, store, ago, apiHeaders, isoDate, inFront } from "/js/core.js";
import { enterTeacherMode, takeEntered, setCardDay, cardOnStage, openInPanel, isTeacherMode, leaveTeacherMode } from "/js/teacher-mode.js";
import { de, job, onServer, studyKind, pageSecs, profileId, ownKey, hubTabs, fmtDate, fmtDuration } from "./common.js";
import { renderCard, TYPES, META, scoreBadge } from "./cards/index.js";
import { pauseCards, resumeCards, talkingIn } from "./cards/kit.js";

const IDEAS = ["Speaking and listening", "My weak spots", "Exam practice", "Something about my work", "Grammar I keep getting wrong"];
export const KIND_OF = { lesen: "input", hoeren: "input", sprechen: "speak", schreiben: "write" };

let live = null; // the session on screen: {sid, refresh()}

/* ---------- the teacher's card blocks (assistant.js) ---------- */
export function cardBlocks(text) {
  return [...(text || "").matchAll(/```card[ \t]*\n([\s\S]*?)\n```[ \t]*(?=\n|$)/g)].map((m) => m[1]);
}

/** Put the teacher's cards on the canvas of session `key` ("pg:<profile>:<session>"). One at a time: the first block
    is tried, any others are dropped. {summary, href, errors, fixable}. */
export async function applyCards(blocks, key) {
  const [, pid, sid] = key.split(":");
  if (pid !== profileId()) return { errors: ["This session belongs to another profile."], fixable: false };
  const href = `#/de/playground/${sid}`;
  try {
    const { card } = await de(`pg/session/${sid}/card`, { spec: blocks[0] });
    live?.sid === sid && live.refresh();
    const extra = blocks.length > 1 ? ` (${blocks.length - 1} more card${blocks.length > 2 ? "s" : ""} in the same reply dropped: one at a time)` : "";
    return { summary: `Card ${card.n} on the canvas: ${card.spec.title || TYPES[card.spec.type]?.[0] || card.spec.type}${extra}`, href, errors: [] };
  } catch (e) {
    return { href, errors: [e.message], fixable: !/belongs to another|doesn't exist|still open/.test(e.message) };
  }
}

export const imageUrl = (file) => `/api/de/pg/image?p=${encodeURIComponent(profileId())}&f=${encodeURIComponent(file)}`;
const assessFn = (p) => job("pg/assess", p);
/** A session's card types as icons: one per glyph (several types share one), in the types' own order. */
const typeIcons = (types) => {
  const order = Object.keys(TYPES), by = new Map();
  for (const t of types.filter((t) => !META.has(t)).sort((a, b) => order.indexOf(a) - order.indexOf(b))) {
    const [label, ic] = TYPES[t] || [t, "spark"];
    by.set(ic, [...(by.get(ic) || []), label]);
  }
  return [...by].slice(0, 6).map(([ic, labels]) => `<span title="${esc(labels.join(", "))}">${icon(ic)}</span>`).join("");
};
const sameDay = (a, b) => new Date(a).toDateString() === new Date(b).toDateString();
/** When a session was last worked on: "3 days ago", and past a month its date as everywhere else ("3 Nov 2026"). */
const when = (ts) => (Date.now() - ts < 30 * 86400e3 ? ago(ts) : fmtDate(ts));

export async function render(view, sid) {
  studyKind("study");
  // (a Playground session opened from Tandem's panel: its own teacher is the Playground's conversation, which Tandem's
  // chat doesn't show, so its cards would talk to nobody. It opens in the Playground.)
  if (sid && isTeacherMode()) {
    view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner"><div class="empty-state"><h2>A Playground session</h2>
      <p class="muted">Its own teacher works with you in the Playground, not here in Tandem.</p>
      <button type="button" class="btn primary" id="pg-leave">${ICONS.flask}Open it in the Playground</button></div></div></div>`;
    $("#pg-leave", view).onclick = () => { leaveTeacherMode(); go(`#/de/playground/${sid}`); };
    pageContext.set(() => ({ label: "Playground session", context: { page: "Eszett Tandem: a Playground session the learner followed a link to; it opens in the Playground, outside Tandem" } }));
    return;
  }
  return sid ? canvas(view, sid) : home(view);
}

/* ---------- the rail: a line per card (a canvas's, and Tandem's: the day's cards and page cards) ---------- */
/** A page card's state on Tandem's rail (agentic.py day_cards' status), most pressing first: something to submit, the
    section it counts for marked done by the teacher, that section ready, submitted; "" for none of them. */
export const pageState = (p) => { const s = p.status || {}; return s.pending > 0 ? "pending" : s.section?.state === "done" ? "done" : s.section?.state === "ready" ? "ready" : s.handed > 0 ? "handed" : ""; };
/** What a page card's state says, in words (its tip, its name for a screen reader). */
function pageStateText(p) {
  const s = p.status || {}, out = [];
  if (s.pending > 0) out.push(`${s.label || "work"} to submit`);
  if (s.handed > 0) out.push(s.handed === 1 ? "submitted" : `submitted ${s.handed} times`);
  const sec = { words: "Words", grammar: "Grammar", read: "Reading", speak: "Speaking", write: "Writing", check: "The Check" }[s.section?.key];
  if (sec && s.section.state === "done") out.push(`${sec} done with your teacher`);
  else if (sec && s.section.state === "ready") out.push(`${sec} ready`);
  return out.join(", ");
}
/** The rail's ticks: done ones quiet, the open one marked, the one on stage (viewing) in the accent colour. Tandem's rail
    lists page cards too (theirs a small icon of their kind, with their state: opts.kind(kind) -> [icon, name]), marks one
    the teacher opened that the learner hasn't seen (opts.fresh: its number), and shows first a card of the teacher's an
    earlier day left open (its liveDay: still theirs to finish; opts.stage, "day/n", says whether it is on stage). */
export function railHtml(cards, viewing, opts = {}) {
  return cards.map((c) => {
    if (c.liveDay) {
      const on = opts.stage === `${c.liveDay}/${c.n}`, when = dayLabel(c.liveDay, isoDate());
      return `<button type="button" class="pg-tick open${on ? " on" : ""}" data-n="${c.n}" data-day="${esc(c.liveDay)}"
        aria-label="Card ${c.n} of ${esc(when)}: ${esc(TYPES[c.spec.type]?.[0] || c.spec.type)}${c.spec.title ? `, ${esc(c.spec.title)}` : ""}, left open"><i></i></button>`;
    }
    if (c.scope) { // (a page card: a line like any card's; its kind and state are said in the tip and the label, not drawn)
      const [, name] = opts.kind?.(c.kind) || ["file", "Page"], st = pageState(c), said = pageStateText(c);
      return `<button type="button" class="pg-tick page${st === "done" || st === "handed" ? " done" : ""}${c.n === viewing ? " on" : ""}${c.n === opts.fresh ? " fresh" : ""}" data-n="${c.n}"
        aria-label="Card ${c.n}: ${esc(name)}${c.title && c.title !== name ? `, ${esc(c.title)}` : ""}${said ? `, ${esc(said)}` : ""}${c.n === opts.fresh ? ", new" : ""}"><i></i></button>`;
    }
    const score = c.state === "done" && typeof c.result?.score === "number" ? c.result.score : null;
    return `<button type="button" class="pg-tick ${c.state} ${META.has(c.spec.type) ? "meta" : ""} ${c.n === viewing ? "on" : ""}${c.n === opts.fresh ? " fresh" : ""}" data-n="${c.n}"
      aria-label="Card ${c.n}: ${esc(TYPES[c.spec.type]?.[0] || c.spec.type)}${c.spec.title ? `, ${esc(c.spec.title)}` : ""}${score != null ? `, ${Math.round(score * 100)}%` : ""}${c.n === opts.fresh ? ", new" : ""}"><i></i></button>`;
  }).join("");
}
/** Hover a tick for what its card is (beside the rail: right of it, or left for a rail on the right edge); click to
    pick it. cards: () => the cards on the rail; host: the positioned box the tip is placed in; keys: Tandem's one-line
    tip; kind: a page card's kind -> [icon, name]. */
export function wireRail(rail, tip, host, { cards, onPick, side = "right", keys = false, kind = null }) {
  // (a tick names its card by its number, and by its day when it is an earlier day's: data-day)
  const cardOf = (b) => cards().find((x) => x.n === +b.dataset.n && (x.liveDay || "") === (b.dataset.day || ""));
  rail.addEventListener("click", (e) => { const b = e.target.closest(".pg-tick"); if (b) { tip.hidden = true; onPick(+b.dataset.n, b.dataset.day || null); } });
  rail.addEventListener("mouseover", (e) => {
    const b = e.target.closest(".pg-tick");
    if (!b) return;
    const c = cardOf(b);
    if (!c) return;
    if (c.scope) { // (a page card: its kind, number and name, and its state in words)
      const [ic, name] = kind?.(c.kind) || ["file", "Page"], said = pageStateText(c);
      tip.classList.add("compact");
      tip.innerHTML = `<div class="pg-tip-row"><span class="pg-tip-ic">${ICONS[ic] || ICONS.file}</span><span class="pg-tip-n">${c.n}</span><span class="pg-tip-title">${esc(c.title || name)}</span>${said ? `<span class="pg-tip-said">${esc(said)}</span>` : ""}</div>`;
      const r = b.getBoundingClientRect(), h = host.getBoundingClientRect();
      tip.style.top = `${r.top + r.height / 2 - h.top}px`;
      tip.hidden = false;
      tip.style.left = side === "left" ? `${r.left - h.left - 4 - tip.offsetWidth}px` : `${r.right - h.left + 4}px`;
      return;
    }
    const [label, ic] = TYPES[c.spec.type] || [c.spec.type, "spark"];
    const score = c.state === "done" && typeof c.result?.score === "number" ? c.result.score : null;
    const state = c.state === "left" ? `<span class="pg-tip-said">Set aside</span>` : c.state !== "done" ? `<span class="pg-live-dot" title="In progress"></span>`
      : score != null ? scoreBadge(score) : `<span class="pg-tip-check" title="Done">${ICONS.check}</span>`;
    tip.classList.toggle("compact", keys);
    // Tandem's rail (keys): one short line beside the tick: its state, number, title and level. The Playground's
    // canvas keeps the fuller tip.
    tip.innerHTML = keys ? `<div class="pg-tip-row">${state}<span class="pg-tip-n">${c.n}</span><span class="pg-tip-title de-text">${esc(c.spec.title && !META.has(c.spec.type) ? c.spec.title : label)}</span>${c.liveDay ? `<span class="pg-tip-said">Left open ${esc(dayLabel(c.liveDay, isoDate()))}</span>` : ""}<span class="level-badge lv-${esc(c.spec.level)}">${esc(c.spec.level)}</span></div>`
      : `<div class="pg-tip-kind">${icon(ic)}<span>${c.n} · ${esc(label)}</span><span class="level-badge lv-${esc(c.spec.level)}">${esc(c.spec.level)}</span></div>
      ${c.spec.title && !META.has(c.spec.type) ? `<div class="pg-tip-title de-text">${esc(c.spec.title)}</div>` : ""}
      <div class="pg-tip-state">${c.state === "left" ? "Set aside unfinished" : c.state !== "done" ? `<span class="pg-live-dot"></span>In progress` : score != null ? `${scoreBadge(score)}${esc((c.result?.summary || "").slice(0, 90))}` : `${ICONS.check}Done`}</div>`;
    const r = b.getBoundingClientRect(), h = host.getBoundingClientRect();
    tip.style.top = `${r.top + r.height / 2 - h.top}px`;
    tip.style.left = side === "left" ? `${r.left - h.left - 4 - tip.offsetWidth}px` : `${r.right - h.left + 4}px`;
    tip.hidden = false;
    if (side === "left") tip.style.left = `${r.left - h.left - 4 - tip.offsetWidth}px`; // (its width once shown)
  });
  rail.addEventListener("mouseleave", () => { tip.hidden = true; });
}

/* ---------- Tandem's cards: one day's canvas, in the panel beside the chat ----------
   #/de/tandem/cards[/<YYYY-MM-DD>[/<n>]]: today's by default. The teacher's cards live in a hidden Playground session per
   day (ag-YYYYMMDD, language/app/agentic.py); a past day's are for looking back (finished ones with their feedback), and
   any of them can be done again on today's canvas. */
export const dayOfSid = (sid) => `${sid.slice(3, 7)}-${sid.slice(7, 9)}-${sid.slice(9, 11)}`;
/** A card still to be done: open, or waiting for its photo (not finished, nor set aside: "left", agentic.py _set_aside). */
const isOpen = (c) => c?.state === "open" || c?.state === "preparing";
/** The key of a guided dialogue that has ended and waits to be submitted by its card (cards/speak.js GUIDED_CARD). */
const guidedDone = () => { try { const g = JSON.parse(sessionStorage.getItem("de.guided.card") || "null"); return g?.done ? String(g.key || "") : ""; } catch { return ""; } };
/** A teacher's card submitted, as the learner's receipt in Tandem's chat (assistant.js draws it): what it was, and
    how it went in a few words (the score is a badge of its own). */
export function cardReceipt(card, result, active, href) {
  const s = card.spec, fb = result?.feedback || {}, pts = fb.points || [];
  const count = (xs, f) => xs.filter(f).length;
  let line = "";
  if (s.type === "dialogue") line = `${pts.length} of ${(s.beats || []).length || pts.length} turns · ${count(pts, (p) => p.met)} right`;
  else if (s.type === "roleplay") line = `${count(result?.answers?.turns || [], (t) => t.who === "you")} turns · ${count(pts, (p) => p.met)} of ${pts.length} goals`;
  else if (result?.errors?.length) line = `${result.errors.length} to look at`;
  else if (typeof result?.score !== "number") line = "Submitted";
  const what = s.type === "dialogue" ? "Guided dialogue" : TYPES[s.type]?.[0] || s.type;
  return { kind: "card", title: s.title || what, what, result: line, href,
    ...(typeof result?.score === "number" ? { score: Math.max(0, Math.min(1, result.score)) } : {}),
    ...(active >= 1 ? { secs: Math.round(active) } : {}) };
}
export const dayLabel = (day, today) => (day === today ? "Today" : new Date(day + "T12:00").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }));
export async function renderTandem(view, day, n) {
  studyKind("study");
  enterTeacherMode(); // (an address of Tandem's: in Tandem; the router may have turned it on as it drew this)
  if (takeEntered()) de("ag/enter", {}).catch(() => {});
  const cd = await de("ag/cards");
  day ||= cd.today;
  const has = cd.days.find((d) => d.day === day);
  setCardDay(day, cd.today); // (the top bar's calendar shows the day on screen)
  // (a card's address that names a page card of that day: its page, as that card)
  if (has && n) {
    const p = (await de(`ag/day?day=${encodeURIComponent(day)}`).catch(() => ({}))).pages?.find((x) => x.n === +n);
    if (p) {
      view.innerHTML = "";
      setTimeout(() => openInPanel(p.href, { card: { day, n: p.n, page: true, scope: p.scope, href: p.href, title: p.title || "", by: p.by } }), 0);
      return;
    }
  }
  if (!has) {
    view.innerHTML = `<div class="page scroll fade-top tm-cards-page"><div class="page-inner"><div class="empty-state">
      <h2>${day === cd.today ? "No cards yet today" : "No cards that day"}</h2>
      <p class="muted">Your teacher's cards appear here as you work together${cd.days.length ? ": earlier days are in the calendar above" : ""}.</p></div></div></div>`;
    pageContext.set(() => ({ label: `Your cards · ${dayLabel(day, cd.today)}`, context: { page: `Eszett Tandem: the cards of ${day}: none` } }));
    return;
  }
  return canvas(view, has.sid, { day, n: n ? +n : null, today: cd.today, live: cd.live });
}

/* ---------- home: the sessions, and a new one ---------- */
async function home(view) {
  const { sessions } = await de("pg/sessions");
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner pg-home">
    <div class="page-head"><div><h1>Playground</h1></div>${hubTabs("Playground")}</div>
    <div class="row-gap"><button class="btn primary" id="pg-new">${ICONS.plus}New session</button></div>
    ${sessions.length ? `<div class="pg-list">${sessions.slice(0, 60).map((x) => { const last = (x.updated || x.created) * 1000; return `<a class="pg-row" href="#/de/playground/${x.id}">
        <span class="pg-row-main"><span class="pg-row-title de-text">${esc(x.title || x.focus || "Untitled session")}</span>
          <span class="muted small">${x.status === "open" ? `<span class="pg-live">In progress</span> · ` : ""}${sameDay(last, x.created * 1000) ? "" : `Started ${fmtDate(x.created * 1000)} · `}${x.cards} card${x.cards === 1 ? "" : "s"}</span></span>
        <span class="pg-row-types">${typeIcons(x.types)}</span>
        <span class="pg-row-end"><span class="pg-row-score">${x.score != null ? `${Math.round(x.score * 100)}%` : ""}</span><span class="pg-row-when muted small" title="${fmtDate(last)}">${when(last)}</span></span></a>`; }).join("")}</div>`
      : `<div class="empty-state"><h2>Your first session</h2>
          <p class="muted">Your teacher looks at your course, your mistakes and what you've done lately, and plans it from there.</p>
          <button class="btn primary" id="pg-new-2">${ICONS.plus}New session</button></div>`}
  </div></div>`;
  [$("#pg-new"), $("#pg-new-2")].forEach((b) => b && (b.onclick = newSession));
  pageContext.set(() => ({ label: "Deutsch · Playground", context: { page: "Eszett: Playground home (past sessions; start a new one)"
      + (isTeacherMode() ? ". Its sessions run here, outside Tandem, with the Playground teacher (look_up playground lists them)" : "") },
    suggestions: ["What should my next Playground session focus on?", "How does the Playground work?"] }));
}

/** The New session dialog, in steps: how to shape it (auto, or a focus), the focus, the length; then the canvas. */
async function newSession() {
  const st = { mode: "auto", focus: "", minutes: store.get(ownKey("pg.minutes"), 30), step: 0 };
  const steps = () => (st.mode === "auto" ? ["shape", "length"] : ["shape", "focus", "length"]);
  const sid = await modal({
    title: "New session", actions: [],
    body: `<div class="pg-steps"><div class="pg-dots"></div><div class="pg-step-body"></div>
      <div class="pg-step-foot"><button class="btn ghost" data-back>Back</button><span class="spacer"></span><button class="btn primary" data-next></button></div></div>`,
    onMount: (node, close) => {
      node.querySelector(".modal").classList.add("pg-modal");
      const bodyEl = $(".pg-step-body", node), back = $("[data-back]", node), next = $("[data-next]", node);
      const paint = () => {
        const list = steps(), name = list[st.step], last = st.step === list.length - 1;
        $(".pg-dots", node).innerHTML = list.map((_, i) => `<i class="${i === st.step ? "on" : i < st.step ? "done" : ""}"></i>`).join("");
        if (name === "shape") bodyEl.innerHTML = `<p class="pg-step-q">How should we shape it?</p><div class="pg-modes">
            <button class="pg-mode ${st.mode === "auto" ? "on" : ""}" data-mode="auto">${ICONS.spark}<b>Auto</b><span class="muted small">Your teacher decides from your history: your course, the mistakes you repeat, what you've done lately and what you've skipped.</span><span class="chip">Recommended</span></button>
            <button class="pg-mode ${st.mode === "focus" ? "on" : ""}" data-mode="focus">${ICONS.target}<b>Choose a focus</b><span class="muted small">Say what you want to work on: a skill, a topic, an exam part.</span></button></div>`;
        if (name === "focus") bodyEl.innerHTML = `<p class="pg-step-q">What would you like to work on?</p>
            <div class="chips">${IDEAS.map((t) => `<button class="fchip ${st.focus === t ? "on" : ""}" data-idea="${esc(t)}">${esc(t)}</button>`).join("")}</div>
            <textarea class="text-in pg-focus-in" rows="3" placeholder="…or in your own words: “a job interview”, “Perfekt with sein”, “Goethe B1 Lesen”">${esc(st.focus)}</textarea>`;
        if (name === "length") bodyEl.innerHTML = `<p class="pg-step-q">How long?</p><div class="pg-mins">${[20, 30, 45, 60].map((m) =>
            `<button class="pg-min ${m === st.minutes ? "on" : ""}" data-m="${m}"><b>${m}</b><span class="muted small">min</span></button>`).join("")}</div>
            <p class="muted small">${st.mode === "auto" ? "Your teacher plans the session from your history." : `Focus: ${esc(st.focus)}`} You can end it any time.</p>`;
        back.style.visibility = st.step ? "visible" : "hidden";
        next.innerHTML = last ? `${ICONS.play}Start` : "Next";
        next.disabled = name === "focus" && !st.focus.trim();
        $(".pg-focus-in", node)?.addEventListener("input", (e) => { st.focus = e.target.value; next.disabled = !st.focus.trim(); $$("[data-idea]", node).forEach((b) => b.classList.toggle("on", b.dataset.idea === st.focus)); });
        $(".pg-focus-in", node)?.focus();
      };
      node.addEventListener("click", (e) => {
        const mode = e.target.closest("[data-mode]"), idea = e.target.closest("[data-idea]"), m = e.target.closest("[data-m]");
        if (mode) { st.mode = mode.dataset.mode; st.step = 1; return paint(); }
        if (idea) { st.focus = idea.dataset.idea; return paint(); }
        if (m) { st.minutes = +m.dataset.m; store.set(ownKey("pg.minutes"), st.minutes); return paint(); }
      });
      back.onclick = () => { st.step = Math.max(0, st.step - 1); paint(); };
      next.onclick = async () => {
        if (st.step < steps().length - 1) { st.step++; return paint(); }
        next.disabled = true;
        try {
          const sess = await de("pg/new", { focus: st.mode === "auto" ? "" : st.focus.trim(), minutes: st.minutes });
          close(sess.id);
        } catch (err) { toast(err.message); next.disabled = false; }
      };
      paint();
    },
  });
  if (sid) go(`#/de/playground/${sid}`);
}

/* ---------- a session's canvas ---------- */
async function canvas(view, sid, opts = {}) {
  let sess = await de(`pg/session/${sid}`);
  const { openAssistant, tell, assistantBusy } = await import("/js/assistant.js");
  // Teacher mode's container (ag-YYYYMMDD, language/app/agentic.py): the teacher's own cards, in its one conversation.
  // No clock, no End, Continue or Delete, no kickoff and no "Next card" (the teacher decides), and its reports are "[App]".
  const box = sid.startsWith("ag-");
  // (a past day's cards are for looking back: an unfinished one isn't workable there; any can be done again today. Not
  // the day of a card left open past midnight (live): that card is still the one in play, finished where it is.)
  const past = box && !!opts.day && opts.day !== opts.today && opts.day !== opts.live;
  // The stage shows one card: the one you're on. The others wait behind it, on the rail at the left: a line per card,
  // the one on stage in the accent colour; hover for what it is, click to bring it forward.
  // (Tandem: the card on stage alone, as the course's pages show only the exercise: the panel's head names it and its
  // day, the chat's rail lists the day's cards, and the panel's close is the way back)
  view.innerHTML = `<div class="page pg-page${box ? " tm-cards-page" : ""}">
    ${box ? "" : `<nav class="pg-rail" aria-label="The cards of this session"></nav><div class="pg-tip" hidden></div>`}
    <div class="pg-scroll fade-top"><div class="page-inner pg-canvas">
      ${box ? "" : `<a class="back top" href="#/de/playground">${ICONS.arrowLeft}Playground</a>
      <div class="page-head"><div>
        <h1 class="pg-title" contenteditable="plaintext-only" spellcheck="false"></h1><p class="sub pg-sub-line"></p></div>
        <div class="pg-head-actions"><button class="btn small ghost" id="pg-end"></button>
          <button class="icon-btn" id="pg-del" title="Delete this session">${ICONS.trash}</button></div></div>`}
      <div class="pg-stage"></div>
      <div class="pg-tail"></div>
    </div></div>
    <button class="pg-new-pill" hidden></button></div>`;
  const stage = $(".pg-stage", view), tail = $(".pg-tail", view), rail = $(".pg-rail", view), tip = $(".pg-tip", view);
  const scroller = $(".pg-scroll", view), pill = $(".pg-new-pill", view);
  const shown = new Map(); // n → {slot, state, handle}: every card has a slot on the stage; only one is visible
  let dead = false, viewing = null, kickTimer = null;
  // Tandem: what the learner did on each open card, kept in the browser under the card's key (cards/kit.js keepOf): a
  // reload, another card or day on stage, or leaving Tandem loses nothing, and the teacher reads it (card_progress, R12).
  // A card's clock that ran out (timedOut) checked it; its report then waits for the learner's Submit (R14).
  const workKey = (card) => ownKey(`ag.work.${sid}.${card.n}.${card.rev || 0}`);
  const dropWork = (card) => { try { localStorage.removeItem(workKey(card)); } catch {} };
  const timedOut = new Set(); // "n.rev"
  const held = new Map(); // n -> {text, receipt}: a card checked when its time ran out, its report not submitted yet
  // Tandem: asleep behind another of the panel's cards, or with the panel closed (park below). Its cards stay as they are; what changes meanwhile
  // (the teacher's next card) is drawn, but the address and the study kind stay the card on stage's: they are
  // the canvas's only while it is the page in front (core.js inFront; not while asleep, nor once it loaded too late).
  let parked = false;

  // The session's clock: active time only. It counts while this canvas is open in a visible window and the session is
  // open (leaving the page, hiding the window or ending the session stops it); the server keeps the total (sess.active)
  // and the page sends what it counted since (unsent) every 15 seconds, and before telling the teacher the time.
  let unsent = 0, lastBeat = Date.now(), sinceSend = 0;
  const counting = () => !box && !dead && sess.status === "open" && document.visibilityState === "visible";
  const usedSecs = () => (sess.active || 0) + unsent;
  const sendTime = async () => {
    const secs = unsent;
    unsent = 0; sinceSend = 0;
    if (secs < 0.5) return;
    try { sess.active = (await de(`pg/session/${sid}/tick`, { secs })).active; }
    catch { unsent += secs; } // offline for a moment: sent with the next one
  };
  const beat = setInterval(() => {
    const now = Date.now(), d = Math.min((now - lastBeat) / 1000, 5); // (a sleeping laptop doesn't count)
    lastBeat = now;
    if (!counting()) return;
    const before = Math.floor(usedSecs() / 60);
    unsent += d; sinceSend += d;
    if (Math.floor(usedSecs() / 60) !== before) paintHead();
    if (sinceSend >= 15) sendTime();
  }, 1000);
  // Hiding the window, closing or reloading the tab: a request that outlives the page carries the last seconds (the
  // window is hidden first when a tab closes, so an ordinary request could be cut off).
  const onHide = () => {
    if (unsent < 0.5) return;
    const secs = unsent;
    unsent = 0; sinceSend = 0;
    sess.active = (sess.active || 0) + secs;
    fetch(`/api/de/pg/session/${sid}/tick`, { method: "POST", keepalive: true, headers: { ...apiHeaders, "Content-Type": "application/json" }, body: JSON.stringify({ secs }) }).catch(() => {});
  };
  const onVisible = () => { lastBeat = Date.now(); if (document.visibilityState === "hidden") onHide(); };
  document.addEventListener("visibilitychange", onVisible);
  window.addEventListener("pagehide", onHide);
  // The Learner Mind changes as the session goes (the background maintainer, a kept memory): the teacher's notes are
  // from the session's start, so the next message tells it to read the memory again.
  let mindSeen = null, mindChanged = false;
  const mindHead = () => de("mind/head").then((h) => {
    if (mindSeen != null && h.index_rev !== mindSeen) mindChanged = true;
    mindSeen ??= h.index_rev;
  }).catch(() => {});
  mindHead();
  const memoryNote = () => {
    if (!mindChanged || box) return ""; // (Teacher mode's teacher hears of the memory with every message)
    mindChanged = false;
    de("mind/head").then((h) => (mindSeen = h.index_rev)).catch(() => {});
    return "\nWhat the course knows about them changed since you last read it: Read mind/index.md again before the next card.";
  };
  /** The line every "[Playground]" message ends with (whole minutes used, as in the header). */
  const timeLine = () => {
    if (box) return "";
    const used = Math.floor(usedSecs() / 60), left = sess.minutes - used;
    return `\nTime: ${used} of ${sess.minutes} min used, ${left > 0 ? `${left} left.` : left === 0 ? "time is up: wrap up now." : `${-left} over: wrap up now.`}`;
  };
  // The time line is written when the message goes: one that waits for the teacher's answer to end says the time then.
  // (Sent synchronously, so the teacher is busy at once and the Start/Next buttons can't be pressed twice.)
  const tellTeacher = (text) => { sendTime(); tell(() => text + timeLine() + memoryNote(), sess.thread); };

  const paintHead = () => {
    if (box) return; // (Tandem's canvas has no head of its own)
    const t = $(".pg-title", view);
    if (document.activeElement !== t) t.textContent = sess.title || sess.focus || "New session";
    const n = sess.cards.filter((c) => c.state === "done" && !META.has(c.spec.type)).length, used = Math.floor(usedSecs() / 60);
    const time = sess.status === "open" ? `${fmtDuration(used)} of ${fmtDuration(sess.minutes)}` : sess.active != null ? `${fmtDuration(used)} worked` : `about ${fmtDuration(sess.minutes)}`; // (no clock before it had one)
    $(".pg-sub-line", view).textContent = `${fmtDate(sess.created * 1000)} · ${time} · ${n} card${n === 1 ? "" : "s"} done`;
    $(".pg-sub-line", view).classList.toggle("over", sess.status === "open" && used >= sess.minutes);
    $("#pg-end").innerHTML = sess.status === "open" ? `${ICONS.flag}End session` : `${ICONS.play}Continue`;
    $(".pg-page", view).classList.toggle("is-ended", sess.status === "ended");
  };
  $(".pg-title", view)?.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); e.target.blur(); } });
  $(".pg-title", view)?.addEventListener("blur", async (e) => {
    const title = e.target.textContent.trim();
    if (!title || title === (sess.title || sess.focus || "New session")) return;
    try { sess.title = (await de(`pg/session/${sid}/rename`, { title })).title; } catch (err) { toast(err.message); paintHead(); }
  });

  const ctxFor = (card) => ({
    mode: "session", key: `${sid}.${card.n}${card.rev ? `.${card.rev}` : ""}`, imageUrl,
    // (src: a conversation run for the card is the card's, and its line is reported with it)
    src: `playground ${sid} #${card.n}`, assess: (p) => assessFn({ ...p, sid }), tell: (text) => tell(text, sess.thread),
    submit: (result) => submit(card, result),
    ...(box ? {
      keep: { get: () => store.get(workKey(card), null)?.state ?? null,
        set: (state, said) => store.set(workKey(card), { state, said: String(said || "").slice(0, 1200), at: Date.now() }) },
      timeUp: () => timedOut.add(`${card.n}.${card.rev || 0}`),
    } : {}),
    onSaveDrill: async () => {
      const r = await de("pg/drills/save", { sid, n: card.n });
      card.drill = r.drill.id;
      toast(r.existing ? "Already in Saved" : "Added to Saved");
    },
  });

  const submit = async (card, result) => {
    if (card.state === "done") return; // (a second click while the first was on its way)
    // (the time the learner was at it: a conversation's own minutes, else the study clock since they first touched it)
    const at = touched.get(`${card.n}.${card.rev || 0}`);
    const active = Number.isFinite(result.active) ? result.active : at != null ? pageSecs(stage) - at : null;
    const late = box && timedOut.has(`${card.n}.${card.rev || 0}`);
    if (late) result = { ...result, time_up: true };
    await sendTime(); // first: a wrap card ends the session, and an ended session's clock takes no more
    // (with the version done: a card the teacher replaced meanwhile keeps its number, and the server refuses the mix-up)
    const { card: done } = await de(`pg/session/${sid}/submit`, { n: card.n, rev: card.rev || 0, result });
    if (card.state === "done") return;
    Object.assign(card, done);
    const i = sess.cards.findIndex((c) => c.n === card.n);
    if (i >= 0) sess.cards[i] = { ...sess.cards[i], ...done };
    const s = card.spec;
    if (s.type === "wrap") sess.status = "ended";
    if (box) dropWork(card);
    // (Tandem: a card its clock checked waits for the learner's Submit, under it; the next message tells it otherwise)
    if (late) held.set(card.n, reportOf(card, done.result || result, active));
    paint();
    if (s.type !== "wrap" && !late) {
      if (box) sendReport(card, reportOf(card, done.result || result, active));
      else tellTeacher(`[Playground] Card ${card.n} (${s.type} · ${s.title || ""}) done. ${whatOf(s, done.result || {}, result)}\nAdd the next card.`);
    }
  };
  /** The summary, and the exact errors (wrong → right), so the next card can aim at the very pattern they missed. */
  const whatOf = (s, r, given = {}) => {
    const errs = (r.errors || given.errors || []).filter((e) => e.wrong && e.right).slice(0, 6);
    return s.type === "choice" ? `They chose: "${given.choice}". Make that the next card.` : (r.summary || given.summary || "") +
      (errs.length ? `\nTheir errors:\n${errs.map((e) => `- ${e.wrong} → ${e.right}${e.topic ? ` (${e.topic})` : ""}`).join("\n")}` : "");
  };
  /** Tandem: a card's report to the teacher, "[App] Card n (type · title) done (active 4 min). …", and its receipt. A card
      done again says what it repeats; one its clock checked says so. */
  const reportOf = (card, r, active) => {
    const s = card.spec;
    // (a card of another day, one left open past midnight: today has a card of that number too)
    const which = dayOfSid(sid) !== isoDate() ? `Card ${card.n} of ${dayOfSid(sid)}` : `Card ${card.n}`;
    const took = active == null || active < 1 ? "" : active < 60 ? " (active under a minute)" : ` (active ${Math.round(active / 60)} min)`; // (as the receipt says it)
    const again = card.again ? `, a repeat of ${card.again}` : "";
    const late = r?.time_up ? " Its time ran out, so the app checked it as it stood; the learner submitted it afterwards." : "";
    return { text: `[App] ${which} (${s.type} · ${s.title || ""}${again}) done${took}.${late} ${whatOf(s, r || {})}`,
      receipt: cardReceipt(card, r, active, `#/de/tandem/cards/${dayOfSid(sid)}/${card.n}`) };
  };
  /** The card's one report, with its receipt; the server notes it reported (card_reported), so since_last_time doesn't
      tell it again, and tells it when this message never goes. */
  const sendReport = (card, rep) => {
    held.delete(card.n);
    card.reported = Date.now() / 1000;
    tell(() => rep.text, sess.thread, "canvas", { receipts: [rep.receipt], card_reported: [`${sid}#${card.n}`] });
  };

  const paintCard = async (card, slot) => {
    if ((past && card.state !== "done") || card.state === "left") { // (left unfinished, or set aside: what it was, and Do it again under it)
      // (a card set aside while it was drawn here stops what it ran: its countdown, a take being recorded, a conversation)
      const was = shown.get(card.n);
      if (was?.handle) { was.handle.destroy(); was.handle = null; }
      const [label, ic] = TYPES[card.spec.type] || [card.spec.type, "spark"];
      // (it can still be kept for later, as any card: its bookmark, as the card frame draws it)
      slot.innerHTML = `<article class="pg-card pg-past"><div class="pg-card-head"><div class="pg-card-kind">${icon(ic)}<span>${card.n} · ${esc(label)}</span></div>
          ${META.has(card.spec.type) ? "" : `<div class="pg-card-tools"><button type="button" class="icon-btn pg-save ${card.drill ? "on" : ""}" title="${card.drill ? "Saved" : "Save to do again later"}">${ICONS.bookmark}</button></div>`}</div>
        <h3 class="pg-card-title de-text">${esc(card.spec.title || "")}</h3><p class="muted small">${card.state === "left" ? "Set aside unfinished." : "Not finished that day."} Do it again to work on it today.</p></article>`;
      $(".pg-save", slot)?.addEventListener("click", async (e) => {
        const b = e.currentTarget;
        if (b.classList.contains("on")) return;
        try { await ctxFor(card).onSaveDrill(); b.classList.add("on"); b.title = "Saved"; } catch (err) { toast(err.message); }
      });
      return;
    }
    const host = document.createElement("article");
    slot.replaceChildren(host);
    const handle = await renderCard(host, card, ctxFor(card));
    if (dead || slot.firstChild !== host) return handle.destroy(); // left, or painted again meanwhile
    const cur = shown.get(card.n);
    if (cur) { cur.handle?.destroy(); cur.handle = handle; }
  };

  const latest = () => sess.cards[sess.cards.length - 1]?.n ?? null;

  /** Bring card n onto the stage: the one there goes behind (it shrinks back and fades), n comes forward. */
  const show = (n, { instant = false } = {}) => {
    const to = shown.get(n);
    if (!to) return;
    const from = viewing != null ? shown.get(viewing) : null;
    const forward = viewing == null || n > viewing;
    viewing = n;
    if (from && from !== to) {
      from.slot.classList.remove("enter-up", "enter-down");
      from.slot.classList.add(forward ? "behind" : "away");
      setTimeout(() => { if (viewing !== +from.slot.dataset.n) { from.slot.hidden = true; from.slot.classList.remove("behind", "away"); } }, 280);
    }
    to.slot.hidden = false;
    to.slot.classList.remove("behind", "away", "enter-up", "enter-down");
    if (!instant && from && from !== to) { void to.slot.offsetWidth; to.slot.classList.add(forward ? "enter-up" : "enter-down"); }
    // (another card on stage starts at its top: the learner picked it, or a new one came forward while they were on the
    // newest card with nothing to read; one checked with its feedback keeps the stage, and the new one waits: paint)
    scroller.scrollTo({ top: 0, behavior: instant || parked ? "auto" : "smooth" });
    // (Tandem: the address says which card is on stage, without painting the page again, and the rail marks it)
    if (box && opts.day && inFront(view)) {
      const h = `#/de/tandem/cards/${opts.day}/${n}`;
      if (location.hash !== h) history.replaceState(null, "", h);
      cardOnStage(opts.day, n);
    }
    paintPill();
    paintRail();
    paintTail();
    pageContext.changed();
  };
  pill.onclick = () => show(latest());
  /** A checked card with feedback to read (not a plan, a choice, a lesson or the words). */
  const hasFeedback = (n) => { const c = sess.cards.find((x) => x.n === n); return !!c && c.state === "done" && !META.has(c.spec.type) && !["lesson", "words"].includes(c.spec.type); };
  /** The newer card waiting while you read the feedback of the one before it. */
  const waiting = () => (viewing != null && latest() > viewing && hasFeedback(viewing) && isOpen(sess.cards.find((c) => c.n === latest())) ? latest() : null);
  const paintPill = () => {
    pill.hidden = past || viewing === latest() || latest() == null; // (a past day's cards wait for nothing)
    pill.innerHTML = waiting() ? `Card ${latest()} is ready${ICONS.arrowRight}` : `${ICONS.arrowRight}Back to card ${latest()}`;
  };

  // Tandem: when the learner first touched each card (the study clock's count then), so its report says how long they
  // were at it, not the hours it stood open nor the time spent on another card (pageSecs). A card touched before a reload
  // says no time: none is known.
  const touched = new Map(); // "n.rev" -> pageSecs(stage) at the first touch
  if (box) for (const t of ["pointerdown", "keydown", "input"]) stage.addEventListener(t, (e) => {
    const n = +e.target.closest?.(".pg-slot")?.dataset.n, c = sess.cards.find((x) => x.n === n);
    if (c && isOpen(c) && !touched.has(`${n}.${c.rev || 0}`)) touched.set(`${n}.${c.rev || 0}`, pageSecs(stage));
  }, true);

  const paint = () => {
    paintHead();
    const ns = new Set(sess.cards.map((c) => c.n));
    for (const [n, x] of shown) if (!ns.has(n)) { x.handle?.destroy(); x.slot.remove(); shown.delete(n); if (viewing === n) viewing = null; }
    const wasLatest = viewing == null || !sess.cards.some((c) => c.n > viewing && shown.has(c.n));
    let added = null;
    for (const card of sess.cards) {
      let x = shown.get(card.n);
      if (x && x.state === card.state && x.rev === (card.rev || 0)) continue;
      if (!x) {
        const slot = document.createElement("div");
        slot.className = "pg-slot";
        slot.dataset.n = card.n;
        slot.hidden = true;
        stage.appendChild(slot);
        x = { slot, state: card.state, handle: null };
        shown.set(card.n, x);
        added = card.n;
      }
      x.state = card.state;
      x.rev = card.rev || 0;
      paintCard(card, x.slot);
    }
    const open = sess.cards.find(isOpen);
    if (inFront(view)) studyKind(KIND_OF[open?.skill] || "study");
    // A new card comes forward when you were on the newest one, unless that one was just checked and shows its feedback:
    // then it waits (the pill and the line under the card offer it) so the corrections can be read. Looking back at an
    // older card, the pill offers it too.
    if (viewing == null && latest() != null) show(opts.n && shown.has(opts.n) ? opts.n : latest(), { instant: true });
    else if (added != null && wasLatest && !hasFeedback(viewing)) show(added);
    else { paintRail(); paintTail(); paintPill(); }
    pageContext.changed();
  };

  /* The rail: a line per card, done ones quiet, the open one marked, the one on stage in the accent colour. (Tandem's
     canvas has none: the chat's rail lists the day's cards, its page cards too, and the shortcuts move between them.) */
  const paintRail = () => {
    if (!rail) return;
    rail.innerHTML = railHtml(sess.cards, viewing);
    rail.hidden = sess.cards.length < 2;
  };
  if (rail) wireRail(rail, tip, $(".pg-page", view), { cards: () => sess.cards, onPick: (n) => show(n) });

  /** Tandem: a card done again, as a new card on top of today's canvas (agentic.again). Nothing is sent: pressing it
      isn't submitting anything (R14, R17). The teacher sees the new card in open_card with their next message ("set
      again by the learner"), and the card's own report says what it repeats. */
  const doAgain = async (card, btn) => {
    btn.disabled = true;
    try {
      const r = await de("ag/again", { ref: `${sid}#${card.n}` });
      go(`#/de/tandem/cards/${dayOfSid(r.sid)}/${r.card.n}`);
    } catch (e) { btn.disabled = false; toast(e.message); }
  };

  const paintTail = () => {
    const last = sess.cards[sess.cards.length - 1];
    if (box) { // (the teacher decides what's next, in the chat; a finished card, or any of a past day's, can be done again)
      const on = sess.cards.find((c) => c.n === viewing);
      const again = on && !META.has(on.spec.type) && (past || on.state === "done" || on.state === "left");
      const busy = !past && assistantBusy() && (!last || last.state === "done");
      const w = !past && waiting();
      // (a card its clock checked, its report not submitted: the learner submits it when they decide, R14)
      const late = on?.state === "done" && on.result?.time_up && !on.reported;
      tail.innerHTML = !on ? (last ? "" : `<div class="pg-wait"><span class="muted">Your teacher's cards appear here.</span></div>`)
        : `<div class="pg-wait">${busy && viewing === last?.n ? `<span class="spark spin">${ICONS.spark}</span><span>Your teacher is answering…</span>`
          : `<span class="muted">${late ? "Time ran out, so your card was checked as it stood." : past ? `From ${dayLabel(opts.day, isoDate())}.` : w ? "Your next card is ready when you are." : ""}</span>`}
          ${late ? `<button class="btn small primary" id="pg-hand">Submit</button>` : ""}
          ${again ? `<button class="btn small" id="pg-again">${ICONS.restart}Do it again</button>` : ""}
          ${w ? `<button class="btn small primary" id="pg-go">Card ${w}${ICONS.arrowRight}</button>` : ""}</div>`;
      $("#pg-hand", tail)?.addEventListener("click", () => {
        sendReport(on, held.get(on.n) || reportOf(on, on.result, null));
        paintTail();
      });
      $("#pg-again", tail)?.addEventListener("click", (e) => doAgain(on, e.currentTarget));
      $("#pg-go", tail)?.addEventListener("click", () => show(w));
      return;
    }
    if (last && viewing !== last.n) { // looking back: the next step waits on the newest card (offered here when it's ready)
      const w = waiting();
      tail.innerHTML = w ? `<div class="pg-wait"><span class="muted">Your next card is ready when you are.</span><button class="btn small primary" id="pg-go">Card ${w}${ICONS.arrowRight}</button></div>` : "";
      $("#pg-go", tail)?.addEventListener("click", () => show(w));
      return;
    }
    if (sess.status === "ended") {
      tail.innerHTML = `<div class="pg-end-note"><div><b>Session ended.</b> <span class="muted">Your teacher takes what it learnt about you into the next one.</span></div>
        <a class="btn small" href="#/de/playground">New session</a></div>`;
      return;
    }
    if (last && last.state !== "done") { tail.innerHTML = ""; return; }
    const busy = assistantBusy();
    tail.innerHTML = `<div class="pg-wait">${busy ? `<span class="spark spin">${ICONS.spark}</span><span>${last ? "Your teacher is preparing the next card…" : "Your teacher is planning the session…"}</span>`
      : `<span class="muted">${last ? "Ready for the next card." : "Your teacher is ready."}</span><button class="btn small primary" id="pg-next">${ICONS.spark}${last ? "Next card" : "Start"}</button>`}</div>`;
    $("#pg-next", tail)?.addEventListener("click", (e) => {
      e.currentTarget.disabled = true;
      tellTeacher(last ? "[Playground] Next card, please." : kickoff());
      setTimeout(paintTail, 150);
    });
  };

  const kickoff = () => `[Playground] A new session, about ${sess.minutes} minutes. ` +
    (sess.focus ? `The learner asked for: "${sess.focus}".` : "No request: plan it from what you know about them.") + " Start with the first card.";

  const refresh = async () => {
    if (dead) return;
    let next;
    try { next = await de(`pg/session/${sid}`); } catch (e) { return dead ? undefined : toast(e.message); }
    if (dead) return; // left meanwhile: painting now would set the next page's study kind
    sess = next;
    paint();
  };
  live = { sid, refresh };

  // Photo searches that failed in a row: after two, the teacher is asked for a card without a picture, so a search
  // that can't succeed (offline, Commons down) doesn't loop.
  let photoFails = 0;
  const offServer = onServer((type, data) => {
    if (type === "de.mind") return dead || data.profile !== profileId() ? undefined : mindHead();
    if (dead || data.session !== sid) return;
    if (type === "de.pg") {
      if (data.state === "failed") {
        photoFails++;
        toast("No photo fitted that card: asking your teacher for another");
        const text = `[${box ? "App" : "Playground"}] Card ${data.n} couldn't be shown: ${data.error}. ` + (photoFails >= 2
          ? "Photos aren't working right now: send a card of another type, without a picture."
          : "Send a different card (another picture, or another type).");
        // (Tandem: once, from the first window to claim it; with no window open, the next message's open_card says it)
        if (box) de("ag/failed", { sid, n: data.n }).then((r) => { if (r?.tell) tellTeacher(text); }).catch(() => {});
        else tellTeacher(text);
      } else if (data.state === "open") photoFails = 0;
      refresh();
    }
  });
  // The line under the last card follows the teacher: "preparing…" while it answers, a button once it's quiet.
  let wasBusy = assistantBusy();
  const busyWatch = setInterval(() => { const b = assistantBusy(); if (b !== wasBusy) { wasBusy = b; paintTail(); } }, 700);

  if (!box) $("#pg-end").onclick = async () => {
    try {
      if (sess.status === "open") {
        const open = sess.cards.find((c) => c.state !== "done");
        if (!(await confirmDialog({ title: "End this session?", body: open ? "The card on the canvas isn't finished. Your teacher will still note what it learnt about you." : "Your teacher notes what it learnt about you for next time.", ok: "End session" }))) return;
        await sendTime();
        sess = await de(`pg/session/${sid}/end`, {});
      } else {
        unsent = 0;
        sess = await de(`pg/session/${sid}/reopen`, {});
        tellTeacher(`[Playground] The learner continues this session: about ${sess.minutes} minutes more, the clock starts again. Add the next card.`);
      }
    } catch (e) { return toast(e.message); }
    paint();
  };
  if (!box) $("#pg-del").onclick = async () => {
    if (!(await confirmDialog({ title: "Delete this session?", body: "Its cards and conversation go. Cards you saved from it stay.", ok: "Delete", danger: true }))) return;
    try { await de(`pg/session/${sid}/delete`, {}); } catch (e) { return toast(e.message); }
    (await import("/js/assistant.js")).dropThread(sess.thread);
    go("#/de/playground");
  };

  pageContext.set(() => {
    const open = sess.cards.find(isOpen);
    const on = sess.cards.find((c) => c.n === viewing);
    return {
      label: box ? `Your cards · ${dayLabel(opts.day || opts.today, isoDate())}` : `Playground · ${sess.title || sess.focus || "new session"}`, thread: sess.thread,
      context: {
        page: box ? "Eszett Tandem: the canvas of your own cards, in the panel beside the chat" : "Eszett Playground: the session's canvas, where your cards appear",
        canvas: sess.cards.map((c) => `${c.n}. ${c.spec.type} · ${c.spec.title || ""} · ${c.state === "left" ? "set aside unfinished" : c.state}${c.state === "done" && c.result ? ` — ${c.result.summary || ""}` : ""}`).join("\n") || "(empty: no card yet)",
        card: open ? `Card ${open.n} (${open.spec.type}) is open: the learner is working on it. Don't give its answers away.` : "",
        // (Tandem, R12: what they did on it so far, as the card keeps it: their answers, which were checked right)
        card_progress: box && open ? (store.get(workKey(open), null)?.said || "") : "",
        // What its photo shows (the picker's description of the photo it chose), so the teacher talks about the real picture.
        photo: (() => {
          const c = open || on, pics = c ? (c.spec.type === "picture" ? [c.spec.image] : c.spec.type === "picture_story" ? c.spec.images || [] : []) : [];
          const d = pics.filter((x) => x?.description).map((x, i) => `${pics.length > 1 ? `Picture ${i + 1}: ` : ""}${x.description}`);
          return d.length ? `Card ${c.n}'s photo${d.length > 1 ? "s" : ""}, as the app's picker saw ${d.length > 1 ? "them" : "it"} (for you: don't describe it for the learner): ${d.join(" ")}` : "";
        })(),
        time: box ? "" : sess.status === "open" ? timeLine().trim() : "The session has ended.",
        looking_at: on && on !== open ? `The learner is looking back at card ${on.n} (${on.spec.type} · ${on.spec.title || ""}).` : "",
        past_day: past ? `These are the cards of ${opts.day}, a past day, to look back at: unfinished ones can't be done here; Do it again sets one on today's canvas.` : "",
      },
      suggestions: !box && sess.status === "open" && sess.cards.length ? ["Give me something to listen to next.", "Make it harder.", "Explain the grammar of the last card."] : [],
    };
  });
  if (box) { // (what was kept of cards no longer open goes: finished, set aside, or replaced by a newer version)
    const live = new Set(sess.cards.filter(isOpen).map((c) => workKey(c)));
    try {
      const pre = ownKey(`ag.work.${sid}.`);
      for (const k of Object.keys(localStorage)) if (k.startsWith(pre) && !live.has(k)) localStorage.removeItem(k);
    } catch {}
  }
  paint();
  openAssistant();
  if (!box && !sess.cards.length && !store.get(ownKey(`pg.kicked.${sid}`), false)) {
    store.set(ownKey(`pg.kicked.${sid}`), true);
    kickTimer = setTimeout(() => { tellTeacher(kickoff()); paintTail(); }, 250);
  }
  const page = {
    unmount() {
      sendTime(); // (before dead: what it counted up to leaving)
      dead = true;
      clearInterval(beat);
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("pagehide", onHide);
      if (live?.sid === sid) live = null;
      offServer();
      clearInterval(busyWatch);
      clearTimeout(kickTimer);
      for (const x of shown.values()) x.handle?.destroy();
    },
  };
  if (!box) return page;
  // Tandem's panel (teacher-mode.js): the canvas holds the teacher's cards of a day, and sleeps behind the page cards
  // with what was typed and picked.
  /** A guided dialogue of one of these cards ended while the canvas wasn't drawn (it ran elsewhere, or the canvas slept):
      that card is drawn again, which submits its review (cards/speak.js dialogue). Nothing waits for a reload. */
  const handGuided = () => {
    const k = guidedDone();
    if (!k.startsWith(`${sid}.`)) return;
    const c = sess.cards.find((x) => `${sid}.${x.n}${x.rev ? `.${x.rev}` : ""}` === k), x = c && shown.get(c.n);
    if (x && isOpen(c)) paintCard(c, x.slot);
  };
  /** A card's number that isn't one of the teacher's here: a page card of this day's, which opens at its page. */
  const toPage = (n) => de(`ag/day?day=${encodeURIComponent(opts.day)}`).then((d) => {
    const p = (d.pages || []).find((x) => x.n === n);
    if (p && !dead && inFront(view)) openInPanel(p.href, { card: { day: opts.day, n, page: true, scope: p.scope, href: p.href, title: p.title || "", by: p.by } });
  }).catch(() => {});
  return Object.assign(page, {
    park() {
      parked = true;
      pauseCards(stage);
    },
    unpark() {
      parked = false;
      setCardDay(opts.day || opts.today, isoDate());
      resumeCards(stage);
      handGuided();
      const open = sess.cards.find(isOpen);
      studyKind(KIND_OF[open?.skill] || "study");
      if (viewing != null) {
        const h = `#/de/tandem/cards/${opts.day}/${viewing}`;
        if (location.hash !== h) history.replaceState(null, "", h);
        cardOnStage(opts.day, viewing);
      }
      paintTail();
    },
    /** Another of this day's cards (the teacher's new one, a tick on the rail): onto the stage, the others as they are. */
    reroute(hash) {
      const m = /^#\/de\/tandem\/cards(?:\/(\d{4}-\d{2}-\d{2}))?(?:\/(\d+))?$/.exec(hash);
      // (no day in the address is today's, the real one: after midnight a canvas drawn yesterday isn't "Today" any more)
      if (!m || (m[1] || isoDate()) !== opts.day || dead) return false;
      handGuided();
      const n = m[2] ? +m[2] : null;
      if (n == null || n === viewing) { if (viewing != null && inFront(view)) cardOnStage(opts.day, viewing); return true; }
      if (shown.has(n)) show(n);
      else refresh().then(() => { if (shown.has(n)) { if (!parked) show(n); } else toPage(n); }); // (given a moment ago: not drawn yet)
      return true;
    },
    /** The teacher's next card of this day, while this canvas is on stage: it comes forward unless the card on stage
        was just checked and shows its feedback, which keeps the stage (the pill and the line under it offer the new
        one, "Card 2 is ready"): true when it waits so. The address stays the card on stage's. */
    offer(hash) {
      const m = /^#\/de\/tandem\/cards\/(\d{4}-\d{2}-\d{2})\/(\d+)$/.exec(hash);
      if (!m || m[1] !== opts.day || dead || viewing == null || !hasFeedback(viewing) || +m[2] <= viewing) return false;
      refresh();
      return true;
    },
    // (a conversation on a card ends when its page goes: the canvas isn't put behind another card while one runs)
    leaving: () => (talkingIn(stage) ? "A conversation ends when you leave it. End it first (End & get feedback)." : ""),
    /** The card on stage was checked and shows its feedback: what the teacher opens meanwhile (a page, a card of another
        day) waits, offered in the panel's head, as its next card waits here (teacher-mode.js openInPanel). */
    reading: () => !dead && viewing != null && hasFeedback(viewing),
  });
}
