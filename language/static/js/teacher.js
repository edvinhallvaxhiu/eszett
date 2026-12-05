// Deutsch · Tandem (#/de/tandem): Teacher mode's own route (language/docs/AGENTIC.md §4.2). Opening it turns the mode on
// (static/js/teacher-mode.js) and tells the server (ag/enter: it sets `used` and starts the day's plan). On #/de/tandem
// nothing is open: the chat is the page, #view stays empty, and the day's cards are a rail on the chat's right edge (the
// Playground canvas's rail, with a day filter). #/de/tandem/plan opens the overview in the panel beside the chat: quiet
// and read-only, from GET ag/state: the teacher's plan for today, where the course stands (the current unit's sections
// as open, ready or done), what's waiting on the timeline.
import { $, esc, ICONS, pageContext, go } from "/js/core.js";
import { de, studyKind, onServer, profileId, fmtDate } from "./common.js";
import { enterTeacherMode, takeEntered, isTeacherMode, setCardNav, showScreen, showPane } from "/js/teacher-mode.js";
import { railHtml, wireRail, daysMenu, dayLabel } from "./playground.js";

const SECTION = { words: "Words", grammar: "Grammar", read: "Reading", speak: "Speaking", write: "Writing", check: "The Check" };
const day = (iso) => (iso ? fmtDate(iso + "T12:00").replace(/ \d{4}$/, "") : "");

/* ---------- the chat page's rail: the day's cards ----------
   Today's by default; the day picked in its filter holds until Tandem is left (the next visit starts on today). */
const rail = { day: null, cd: null, cards: [], wired: false };
async function loadRail() {
  try {
    rail.cd = await de("ag/cards");
    const d = rail.cd.days.find((x) => x.day === (rail.day || rail.cd.today));
    rail.cards = d ? (await de(`pg/session/${d.sid}`)).cards || [] : [];
  } catch { rail.cards = []; }
  paintRail();
}
const railDay = () => rail.day || rail.cd?.today;
function paintRail() {
  const box = $("#tm-rail-box"), nav = $("#tm-rail"), btn = $("#tm-days");
  if (!box || !rail.cd) return;
  nav.innerHTML = railHtml(rail.cards, null);
  nav.hidden = !rail.cards.length;
  box.hidden = !rail.cards.length && !rail.cd.days.length; // (no cards at all: no rail; only other days': just the filter)
  btn.title = `Cards of: ${dayLabel(railDay(), rail.cd.today)}`;
  btn.classList.toggle("on", railDay() !== rail.cd.today);
  if (rail.wired) return;
  rail.wired = true;
  wireRail(nav, $("#tm-tip"), $("#assistant"), { cards: () => rail.cards, side: "left", keys: true,
    onPick: (n) => { go(`#/de/tandem/cards/${railDay()}/${n}`); showPane(true); } });
  btn.onclick = async () => {
    rail.cd = await de("ag/cards").catch(() => rail.cd);
    daysMenu(btn, rail.cd, railDay(), (d) => { rail.day = d; loadRail(); });
  };
}
/** From the chat (nothing open): Alt+↑ opens the day's last card, Alt+↓ its first. */
// (in a narrow window the card takes the whole area at once: the keys were asked to show it)
const railNav = { step: (d) => {
  if (!rail.cards.length) return;
  go(`#/de/tandem/cards/${railDay()}/${(d < 0 ? rail.cards[rail.cards.length - 1] : rail.cards[0]).n}`);
  showPane(true);
} };

export async function render(view, sub) {
  studyKind("browse"); // (the chat alone, or an overview: looking, not learning; time talking with the teacher counts)
  enterTeacherMode();
  const entered = takeEntered();
  if (entered) rail.day = null; // (a new visit: today's cards)
  // (each entry says so: it sets `used` and starts the day's plan at once, so it's usually ready by the first message)
  let s = await de(entered ? "ag/enter" : "ag/state", entered ? {} : undefined);
  let dead = false;
  // (what the teacher opened while no Tandem window was showing it, a reply that went on after the tab was closed)
  if (sub !== "plan") setTimeout(() => showScreen(s.screen), 0);

  const paint = () => {
    if (sub !== "plan") { view.innerHTML = `<div class="tm-blank"></div>`; return; }
    view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow tm-page">
      ${[tasks(s), course(s), coming(s)].join("")}
    </div></div>`;
  };
  const refresh = async () => {
    if (dead || !isTeacherMode()) return;
    try { const next = await de("ag/state"); if (!dead) { s = next; paint(); } } catch {}
  };
  // The day's plan landed (the background planner), or the teacher's own blocks changed the plan or a section; a card
  // of the teacher's changed (the rail).
  const off = onServer((type, data) => {
    if (dead || data.profile !== profileId()) return;
    if (type === "de.agentic") refresh();
    if (type === "de.pg" && String(data.session || "").startsWith("ag-")) loadRail();
  });
  const onPlan = () => refresh();
  window.addEventListener("teacher-plan", onPlan);
  setCardNav(railNav);

  paint();
  loadRail();
  pageContext.set(() => (sub === "plan" ? {
    label: "Plan",
    context: { page: "Eszett Tandem: the overview in the panel beside the chat (the plan for today, where the course stands, what's waiting), opened by the learner" },
    suggestions: ["What are we doing today?", "Can we practise speaking?"],
  } : {
    label: "Nothing open",
    context: { page: "Eszett Tandem: the chat alone, nothing is open beside it" },
    suggestions: ["Hi!", "What are we doing today?", "I already know some German."],
  }));
  return {
    unmount() {
      dead = true;
      off();
      setCardNav(null);
      window.removeEventListener("teacher-plan", onPlan);
    },
  };
}

function tasks(s) {
  // The tasks are the planner's notes to the teacher (so they say "they"); its reasons stay with the teacher.
  const body = s.tasks.length ? `<ul class="tm-tasks">${s.tasks.map((t) => `<li><span>${esc(t.text)}</span></li>`).join("")}</ul>`
    : `<p class="muted small">${s.planning ? "Your teacher is preparing today's plan." : "Nothing planned for today yet: your teacher decides as you go."}</p>`;
  return `<section class="card"><div class="card-head"><h3>Your teacher's plan for today</h3><span class="muted small">Its own notes</span></div>${body}</section>`;
}

function course(s) {
  const c = s.course;
  if (!c) return "";
  const rows = Object.entries(c.sections || {}).map(([k, v]) => {
    const state = v.state === "done" ? `<span class="chip ok">${ICONS.check}Done</span>`
      : v.state === "ready" ? `<span class="chip">Ready</span>`
      : `<span class="muted small">${v.slipped ? "Slipped · " : ""}${esc(v.hint || "Open")}</span>`;
    return `<a class="tm-sec" href="#/de/unit/${esc(c.unit)}/${esc(v.step || k)}"><span>${SECTION[k] || esc(k)}</span>${state}</a>`;
  }).join("");
  return `<section class="card"><div class="card-head"><h3>Where you are</h3><span class="muted small">${esc(c.level)} · Unit ${c.n}</span></div>
    <p class="tm-unit"><a href="#/de/unit/${esc(c.unit)}"><b>${esc(c.title)}</b></a>${c.title_en ? ` <span class="muted">${esc(c.title_en)}</span>` : ""}${c.done_at ? ` <span class="chip ok">${ICONS.check}Done with your teacher</span>` : ""}</p>
    <div class="tm-secs">${rows}</div></section>`;
}

function coming(s) {
  const due = s.timeline?.length || 0, bits = [];
  if (due) bits.push(`${due} reminder${due === 1 ? "" : "s"} due`);
  if (s.waiting) bits.push(`${s.waiting} waiting${s.next_due ? `, the next on ${day(s.next_due)}` : ""}`);
  if (s.reviews_due) bits.push(`<a href="#/de/review">${s.reviews_due} review card${s.reviews_due === 1 ? "" : "s"} due</a>`);
  return `<section class="card"><div class="card-head"><h3>Coming up</h3></div>
    <p class="muted small">${bits.length ? bits.join(" · ") : "Nothing waiting. Your teacher keeps its own reminders of what to come back to."}</p></section>`;
}
