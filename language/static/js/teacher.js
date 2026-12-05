// Deutsch · Tandem (#/de/tandem): Teacher mode's own route (language/docs/AGENTIC.md §4.2). Opening it turns the mode on
// (static/js/teacher-mode.js) and tells the server (ag/enter: it sets `used` and starts the day's plan). On #/de/tandem
// nothing is open: the chat is the page, #view stays empty, and the day's cards are a rail on the chat's right edge (the
// Playground canvas's rail, with a day filter). #/de/tandem/plan opens the overview in the panel beside the chat: quiet
// and read-only, from GET ag/state: the teacher's plan for today, where the course stands (the current unit's sections
// as open, ready or done), what's waiting on the timeline.
import { $, esc, ICONS, pageContext, store, setupFade } from "/js/core.js";
import { de, studyKind, onServer, profileId, fmtDate, ownKey } from "./common.js";
import { enterTeacherMode, takeEntered, isTeacherMode, setCardNav, showScreen, showPane, openInPanel, getCardDay, setCardDay } from "/js/teacher-mode.js";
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
    onPick: (n) => { if (openInPanel(`#/de/tandem/cards/${railDay()}/${n}`)) showPane(true); } }); // (in the cards' tab)
}
/** From the chat (nothing open): Alt+↑ opens the day's last card, Alt+↓ its first. */
// (in a narrow window the card takes the whole area at once: the keys were asked to show it)
const railNav = { step: (d) => {
  if (!rail.cards.length) return;
  if (openInPanel(`#/de/tandem/cards/${railDay()}/${(d < 0 ? rail.cards[rail.cards.length - 1] : rail.cards[0]).n}`)) showPane(true);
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

  const paint = (was = null) => {
    if (sub !== "plan") { view.innerHTML = `<div class="tm-blank"></div>`; return; }
    // (drawn again whole: where the learner had scrolled to stays, and what the teacher has just closed crosses itself
    // off, justDone, while the tasks around it slide to their places, glide)
    const scroller = view.querySelector(".page.scroll"), top = scroller?.scrollTop || 0, before = taskTops(view);
    const fresh = was ? justDone(was, s) : null;
    view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow tm-page">
      ${[tasks(s, fresh), course(s, fresh), coming(s)].join("")}
    </div></div>`;
    if (top) view.querySelector(".page.scroll").scrollTop = top;
    // (a new scroller: the router wired only the first one. Its top fades again, from where it was put back to)
    setupFade(view);
    if (fresh) glide(view, before);
  };
  const refresh = async () => {
    if (dead || !isTeacherMode()) return;
    // (one change of the teacher's comes as two signals, the server's event and teacher-plan: the second answer is the
    // same, and drawing it again would cut the first one's crossing off short)
    try { const next = await de("ag/state"); if (!dead && JSON.stringify(next) !== JSON.stringify(s)) { const was = s; s = next; paint(was); } } catch {}
  };
  // The day's plan landed (the background planner), or the teacher's tools changed the plan or a section; a card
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
  // (the plan's link to the Memories page opens its Tandem part; #view outlives the page, so unmount takes this off)
  const onMindLink = (e) => { if (e.target.closest("[data-mind-tandem]")) store.set(ownKey("mind.tab"), "tandem"); };
  view.addEventListener("click", onMindLink);
  pageContext.set(() => (sub === "plan" ? {
    label: "Plan",
    context: { page: "Eszett Tandem: the overview in the panel beside the chat (the plan for today, where the course stands, what's waiting), opened by the learner" },
  } : {
    label: "Nothing open",
    context: { page: "Eszett Tandem: the chat alone, nothing is open beside it" }, // (the tabs kept, and what was closed: assistant.js, tandemContext)
  }));
  return {
    unmount() {
      dead = true;
      off();
      setCardNav(null);
      window.removeEventListener("teacher-plan", onPlan);
      window.removeEventListener("tandem-day", loadRail);
      view.removeEventListener("click", onMindLink);
    },
  };
}

/* ---------- the overview: what the teacher closed is crossed off ----------
   A task done today stays in the plan, crossed out after the open ones; a section marked done is crossed out in its
   place. Done is said by a check (an image named "Done") as well as the line through it. When the teacher closes one
   while the overview is open, it is drawn crossed off with a short fade (.just-done), and the tasks slide to their new
   places rather than jump (glide). */
const doneMark = `<span class="tm-check" role="img" aria-label="Done">${ICONS.check}</span>`;
/** What became done between two answers of ag/state: {tasks: Set of ids, secs: Set of section keys}. */
function justDone(was, now) {
  const open = new Set((was.tasks || []).map((t) => t.id));
  const tasks = new Set((now.done_today || []).filter((t) => open.has(t.id)).map((t) => t.id));
  const secs = new Set();
  if (was.course && now.course && was.course.unit === now.course.unit)
    for (const [k, v] of Object.entries(now.course.sections || {})) if (v.state === "done" && was.course.sections?.[k]?.state !== "done") secs.add(k);
  return { tasks, secs };
}
/** Where each task is drawn now, by id, before the overview is drawn again. */
const taskTops = (view) => new Map([...view.querySelectorAll(".tm-task[data-id]")].map((li) => [li.dataset.id, li.getBoundingClientRect().top]));
function glide(view, before) {
  if (!before.size || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  for (const li of view.querySelectorAll(".tm-task[data-id]")) {
    const was = before.get(li.dataset.id), dy = was == null ? 0 : was - li.getBoundingClientRect().top;
    if (Math.abs(dy) > 1) li.animate([{ transform: `translateY(${dy}px)` }, { transform: "none" }], { duration: 360, easing: "cubic-bezier(.2, .8, .2, 1)" });
  }
}

function tasks(s, fresh) {
  // The tasks are the planner's notes to the teacher (so they say "they"); its reasons stay with the teacher.
  const done = s.done_today || [];
  const row = (t, isDone) => `<li class="tm-task${isDone ? " done" : ""}${isDone && fresh?.tasks.has(t.id) ? " just-done" : ""}" data-id="${esc(t.id)}">${isDone ? doneMark : `<span class="tm-check" aria-hidden="true"></span>`}<span class="tm-task-text">${esc(t.text)}</span></li>`;
  const body = s.tasks.length || done.length ? `<ul class="tm-tasks">${s.tasks.map((t) => row(t, false)).join("")}${done.map((t) => row(t, true)).join("")}</ul>`
    : `<p class="muted small">${s.planning ? "Your teacher is preparing today's plan." : "Nothing planned for today yet: your teacher decides as you go."}</p>`;
  return `<section class="card"><div class="card-head"><h3>Your teacher's plan for today</h3><span class="muted small">Its own notes</span></div>${body}</section>`;
}

function course(s, fresh) {
  const c = s.course;
  if (!c) return "";
  const rows = Object.entries(c.sections || {}).map(([k, v]) => {
    const name = SECTION[k] || esc(k), href = `#/de/unit/${esc(c.unit)}/${esc(v.step || k)}`;
    if (v.state === "done")
      return `<a class="tm-sec done${fresh?.secs.has(k) ? " just-done" : ""}" href="${href}" aria-label="${name}: done"><span class="tm-sec-name">${doneMark}<span class="tm-task-text">${name}</span></span></a>`;
    const state = v.state === "ready" ? `<span class="chip">Ready</span>`
      : `<span class="muted small">${v.slipped ? "Slipped · " : ""}${esc(v.hint || "Open")}</span>`;
    return `<a class="tm-sec" href="${href}"><span>${name}</span>${state}</a>`;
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
