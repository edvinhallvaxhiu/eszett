// Deutsch · Tandem (#/de/tandem): Teacher mode's own route (language/docs/AGENTIC.md §4.2). Opening it turns the mode on
// (static/js/teacher-mode.js) and tells the server (ag/enter: it sets `used` and starts the day's plan). On #/de/tandem
// nothing is open: the chat is the page, #view stays empty, and the day's cards are a rail on the chat's right edge (the
// Playground canvas's rail, with a day filter). #/de/tandem/plan opens the overview in the panel beside the chat: quiet
// and read-only, from GET ag/state: the teacher's plan for today, where the course stands (the current unit's sections
// as open, ready or done), what's waiting on the timeline.
import { $, esc, ICONS, pageContext, go, store } from "/js/core.js";
import { de, studyKind, onServer, profileId, fmtDate, ownKey } from "./common.js";
import { enterTeacherMode, takeEntered, isTeacherMode, setCardNav, showScreen, showPane, leftNote, getCardDay, setCardDay } from "/js/teacher-mode.js";
import { railHtml, wireRail } from "./playground.js";

const SECTION = { words: "Words", grammar: "Grammar", read: "Reading", speak: "Speaking", write: "Writing", check: "The Check" };
const day = (iso) => (iso ? fmtDate(iso + "T12:00").replace(/ \d{4}$/, "") : "");

/* ---------- the chat page's rail: the day's cards ----------
   Today's by default; the day picked in the top bar's calendar (teacher-mode.js) holds until Tandem is left. */
const rail = { cd: null, cards: [], wired: false };
async function loadRail() {
  try {
    rail.cd = await de("ag/cards");
    const d = rail.cd.days.find((x) => x.day === railDay());
    rail.cards = d ? (await de(`pg/session/${d.sid}`)).cards || [] : [];
  } catch { rail.cards = []; }
  paintRail();
}
const railDay = () => getCardDay() || rail.cd?.today;
function paintRail() {
  const box = $("#tm-rail-box"), nav = $("#tm-rail");
  if (!box || !rail.cd) return;
  nav.innerHTML = railHtml(rail.cards, null);
  box.hidden = nav.hidden = !rail.cards.length; // (a day without cards: no rail)
  setCardDay(railDay(), rail.cd.today);
  if (rail.wired) return;
  rail.wired = true;
  wireRail(nav, $("#tm-tip"), $("#assistant"), { cards: () => rail.cards, side: "left", keys: true,
    onPick: (n) => { go(`#/de/tandem/cards/${railDay()}/${n}`); showPane(true); } });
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
  window.addEventListener("tandem-day", loadRail);
  setCardNav(railNav);

  paint();
  loadRail();
  // (the plan's link to the Memories page opens its Tandem part)
  view.addEventListener("click", (e) => { if (e.target.closest("[data-mind-tandem]")) store.set(ownKey("mind.tab"), "tandem"); });
  pageContext.set(() => (sub === "plan" ? {
    label: "Plan",
    context: { page: "Eszett Tandem: the overview in the panel beside the chat (the plan for today, where the course stands, what's waiting), opened by the learner" },
  } : {
    label: "Nothing open",
    context: { page: "Eszett Tandem: the chat alone, nothing is open beside it", closed: leftNote() },
  }));
  return {
    unmount() {
      dead = true;
      off();
      setCardNav(null);
      window.removeEventListener("teacher-plan", onPlan);
      window.removeEventListener("tandem-day", loadRail);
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
  // (the due reminders by their words, the rest counted: the whole of it is on the Memories page, which the learner reads)
  const due = s.timeline || [], bits = [];
  if (s.waiting) bits.push(`${s.waiting} waiting${s.next_due ? `, the next on ${day(s.next_due)}` : ""}`);
  if (s.reviews_due) bits.push(`<a href="#/de/review">${s.reviews_due} review card${s.reviews_due === 1 ? "" : "s"} due</a>`);
  return `<section class="card"><div class="card-head"><h3>Coming up</h3><a class="muted small" href="#/de/mind" data-mind-tandem>All of it in Memories</a></div>
    ${due.length ? `<ul class="tm-tasks">${due.map((x) => `<li><span>${esc(x.text)}</span><span class="muted small">${x.late_days ? `${x.late_days} day${x.late_days === 1 ? "" : "s"} late` : "due today"}</span></li>`).join("")}</ul>` : ""}
    <p class="muted small">${bits.length ? bits.join(" · ") : due.length ? "" : "Nothing waiting."}</p></section>`;
}
