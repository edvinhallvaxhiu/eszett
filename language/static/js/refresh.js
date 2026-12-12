// Deutsch · Grammar refresh: today's few questions on the grammar of units already passed, one per point due, each point
// back at spaced intervals (deutsch.py refresh_set: made without Claude, kept all day). Practice: marked one by one with
// the key shown, every answer recorded under its point like the unit's own exercises.
import { $, esc, ICONS, pageContext } from "/js/core.js";
import { de, studyKind, deThread, exerciseContext, answerOf } from "./common.js";
import { exerciseRunner } from "./grammar-practice.js";

export async function render(view) {
  studyKind("study");
  const d = await de("refresh", {}); // (POST: made the first time it is opened today)
  const plural = (n, one) => `${n} ${one}${n === 1 ? "" : "s"}`;
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow">
    <a class="back top" href="#/de">${ICONS.arrowLeft}Today</a>
    <div class="page-head"><div><h1>Grammar refresh</h1><p class="sub" id="rf-count">${d.items.length ? "" : "Nothing due today"}</p></div></div>
    <p class="muted small">Grammar from the units you've passed comes back here: a point you get right returns after a longer
      gap each time (1, 3, 7, 16, 35, then 90 days), one you miss comes back tomorrow. The points you slip on most come first.</p>
    <div id="rf-run"></div></div></div>`;
  if (!d.items.length) {
    $("#rf-run", view).innerHTML = `<p>No grammar point is due today.</p><a class="btn" href="#/de">${ICONS.arrowLeft}Today</a>`;
  } else {
    exerciseRunner($("#rf-run", view), d.items.map((x) => ({ ex: x.ex, topic: x.topic, tag: x.topic })), { answered: { ...d.answered },
      count: (t) => { $("#rf-count", view).textContent = t; },
      meta: (k) => `${esc(d.items[k].topic)} · ${esc(d.items[k].unit_title)}`, // (which point, from which unit: the item's own line)
      onAnswer: (i, r) => de("refresh/answer", { ...answerOf(r), i, ok: r.ok }), // (a failure is the runner's toast)
      // (in Tandem: the set's end is noted for the card's Submit, which the end offers beside the button: common.js sittingDone)
      sitting: { title: "Grammar refresh", where: "refresh", href: "#/de/refresh" },
      end: (el) => { el.innerHTML = `${d.due ? `<p class="muted small">${plural(d.due, "more point")} due: they come in the next days' refreshes.</p>` : ""}<a class="btn primary next-step" href="#/de">Today${ICONS.arrowRight}</a>`; } });
  }
  pageContext.set(() => ({ label: "Deutsch · Grammar refresh", thread: deThread(),
    context: { page: d.items.length ? `Deutsch hub: the Grammar refresh, today's ${plural(d.items.length, "question")} on earlier grammar (${[...new Set(d.items.map((x) => x.unit_title))].join(", ")}): ${d.items.map((x) => x.topic).join("; ")}`
      : "Deutsch hub: the Grammar refresh, with no grammar point due today", ...(exerciseContext() || {}) },
    suggestions: ["Give me a hint, without the answer.", "Remind me how this rule works."] }));
  // (Tandem: behind another card the set sleeps where it stands, its answers kept)
  return { park: () => true };
}
