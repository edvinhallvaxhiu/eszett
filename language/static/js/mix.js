// Deutsch · a mixed review: twelve exercises from the four units up to this one, so what was learned earlier comes back.
import { $, esc, ICONS, pageContext, refreshBadges } from "/js/core.js";
import { de, studyKind, deThread, exerciseContext, handInSpot, answerOf, pastResult } from "./common.js";
import { exerciseRunner } from "./grammar-practice.js";

export async function render(view, uid, tryAt) {
  studyKind("study");
  const d = await de("mix/" + uid);
  // (Tandem's receipt of a mixed review opens its result, ?try=<when>, not a new review: that is one click away)
  const past = tryAt && (d.tries || []).find((t) => Math.floor(t.ts) === +tryAt);
  if (past) {
    view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow">
      <a class="back top" href="#/de/path">${ICONS.arrowLeft}Course</a>
      <div class="page-head"><div><h1>Mixed review</h1></div></div>
      ${pastResult({ score: past.score, ts: past.ts, missed: past.missed, head: { pass: past.score >= 0.8, text: "Mixed review done", what: "Taken" } })}
      <div class="row-gap"><a class="btn primary" href="#/de/mix/${esc(uid)}">${ICONS.restart}A new review</a></div></div></div>`;
    pageContext.set(() => ({ label: "Deutsch · Mixed review", thread: deThread(),
      context: { page: `Deutsch hub: the result of a mixed review of ${d.units.join(", ")} taken earlier: ${Math.round(past.score * 100)}%${past.missed?.length ? `; points it missed: ${past.missed.join(", ")}` : ""}` } }));
    return;
  }
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow">
    <a class="back top" href="#/de/path">${ICONS.arrowLeft}Course</a>
    <div class="page-head"><div><h1>Mixed review</h1><p class="sub" id="mix-count"></p></div></div>
    <div id="mix-run"></div></div></div>`;
  const results = {};
  let posted = false, ended = false; // (ended: its result is on the page, being read)
  exerciseRunner($("#mix-run", view), d.items, { answered: {}, count: (t) => { $("#mix-count", view).textContent = t; },
    onAnswer: (i, r) => {
      results[i] = r.ok;
      // (each answer, for Tandem: the review can be submitted midway, and its teacher sees how far they are)
      // (with the rule it was on, "<unit>/<id>": a miss then points to that rule's practice)
      de(`mix/${uid}/answer`, { ...answerOf(r), i, ok: r.ok, ...(d.items[i]?.point ? { point: d.items[i].point } : {}) }).catch(() => {});
    },
    end: async (el) => {
      const n = Object.keys(results).length;
      if (!n) { el.innerHTML = `<a class="btn next-step" href="#/de/path">The course</a>`; return; }
      const right = Object.values(results).filter(Boolean).length;
      const missed = [...new Set(Object.entries(results).filter(([, ok]) => !ok).map(([i]) => d.items[i].topic))];
      el.innerHTML = `${missed.length ? `<p class="muted small">To look at again: <b>${missed.map(esc).join(", ")}</b></p>` : ""}<a class="btn primary next-step" href="#/de/path">The course${ICONS.arrowRight}</a>${handInSpot()}`; // (in Tandem: submit it; the teacher decides what's next)
      if (posted) return; // (back and on to the end again: counted once)
      posted = true;
      ended = true;
      // (each answer, right or wrong, under its rule "<unit>/<id>": its "lately" counts the review's right answers too)
      const items = Object.entries(results).map(([i, ok]) => ({ i: +i, ok, topic: d.items[i].topic, ...(d.items[i].point ? { point: d.items[i].point } : {}) }));
      await de(`mix/${uid}`, { score: right / d.items.length, missed_topics: missed, items });
      refreshBadges();
    } });
  pageContext.set(() => ({ label: "Deutsch · Mixed review", thread: deThread(),
    context: { page: `Deutsch hub: a mixed review of ${d.units.join(", ")}`, ...(exerciseContext() || {}) },
    suggestions: ["Give me a hint, without the answer.", "Why is this one tricky?"] }));
  // (Tandem: behind another card, or with the panel closed, the review sleeps where it stands, its answers kept; its
  // result being read keeps the stage, teacher-mode.js openInPanel)
  return { park: () => true, reading: () => ended };
}
