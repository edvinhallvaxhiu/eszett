// Deutsch · Tandem (#/de/tandem): Teacher mode's own route (language/docs/AGENTIC.md §4.2). Opening it turns the mode on
// (static/js/teacher-mode.js). On #/de/tandem nothing is open: the chat is the page, and #view stays empty (the chat's
// empty state carries the first-use intro and Start). #/de/tandem/plan opens the overview in the panel beside the chat:
// quiet and read-only, from GET ag/state: the teacher's plan for today, where the course stands (the current unit's
// sections as open, ready or done), what's waiting on the timeline.
import { esc, ICONS, pageContext } from "/js/core.js";
import { de, studyKind, onServer, profileId, fmtDate } from "./common.js";
import { enterTeacherMode, takeEntered, isTeacherMode, setFirstUse } from "/js/teacher-mode.js";

const SECTION = { words: "Words", grammar: "Grammar", read: "Reading", speak: "Speaking", write: "Writing", check: "The Check" };
const day = (iso) => (iso ? fmtDate(iso + "T12:00").replace(/ \d{4}$/, "") : "");

export async function render(view, sub) {
  studyKind("browse"); // (the chat alone, or an overview: looking, not learning; time talking with the teacher counts)
  enterTeacherMode();
  const entered = takeEntered();
  let s = await de("ag/state");
  if (s.used && entered) s = await de("ag/enter", {}); // (each entry says so; it resets nothing)
  setFirstUse(!s.used);
  let dead = false;

  const paint = () => {
    if (sub !== "plan") { view.innerHTML = `<div class="tm-blank"></div>`; return; }
    view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow tm-page">
      ${[tasks(s), course(s), coming(s)].join("")}
    </div></div>`;
  };
  const refresh = async () => {
    if (dead || !isTeacherMode()) return;
    try { const next = await de("ag/state"); if (!dead) { s = next; setFirstUse(!s.used); paint(); } } catch {}
  };
  // The day's plan landed (the background planner), or the teacher's own blocks changed the plan or a section.
  const off = onServer((type, data) => { if (type === "de.agentic" && data.profile === profileId()) refresh(); });
  const onPlan = () => refresh();
  window.addEventListener("teacher-plan", onPlan);

  paint();
  pageContext.set(() => (sub === "plan" ? {
    label: "Plan",
    context: { page: "Eszett Tandem: the overview in the panel beside the chat (the plan for today, where the course stands, what's waiting), opened by the learner" },
    suggestions: ["What are we doing today?", "Can we practise speaking?"],
  } : {
    label: "Nothing open",
    context: { page: s.used ? "Eszett Tandem: the chat alone, nothing is open beside it" : "Eszett Tandem, before its first start: the chat explains it, with a Start button" },
    suggestions: ["What are we doing today?", "I already know some German.", "Can we practise speaking?"],
  }));
  return {
    unmount() {
      dead = true;
      off();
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
