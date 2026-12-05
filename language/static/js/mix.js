// Deutsch · a mixed review: twelve exercises from the four units up to this one, so what was learned earlier comes back.
import { $, esc, ICONS, pageContext, refreshBadges } from "/js/core.js";
import { de, studyKind, deThread, exerciseContext, handInSpot } from "./common.js";
import { exerciseRunner } from "./grammar-practice.js";

export async function render(view, uid) {
  studyKind("study");
  const d = await de("mix/" + uid);
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow">
    <a class="back top" href="#/de/path">${ICONS.arrowLeft}Course</a>
    <div class="page-head"><div><h1>Mixed review</h1><p class="sub" id="mix-count"></p></div></div>
    <div id="mix-run"></div></div></div>`;
  const results = {};
  let posted = false;
  exerciseRunner($("#mix-run", view), d.items, { answered: {}, count: (t) => { $("#mix-count", view).textContent = t; },
    onAnswer: (i, r) => { results[i] = r.ok; },
    end: async (el) => {
      const n = Object.keys(results).length;
      if (!n) { el.innerHTML = `<a class="btn" href="#/de/path">The course</a>`; return; }
      const right = Object.values(results).filter(Boolean).length;
      const missed = [...new Set(Object.entries(results).filter(([, ok]) => !ok).map(([i]) => d.items[i].topic))];
      el.innerHTML = `${missed.length ? `<p class="muted small">To look at again: <b>${missed.map(esc).join(", ")}</b></p>` : ""}<a class="btn primary" href="#/de/path">The course${ICONS.arrowRight}</a>${handInSpot()}`; // (in Tandem: hand it in)
      if (posted) return; // (back and on to the end again: counted once)
      posted = true;
      await de(`mix/${uid}`, { score: right / d.items.length, missed_topics: missed });
      refreshBadges();
    } });
  pageContext.set(() => ({ label: "Deutsch · Mixed review", thread: deThread(),
    context: { page: `Deutsch hub: a mixed review of ${d.units.join(", ")}`, ...(exerciseContext() || {}) },
    suggestions: ["Give me a hint, without the answer.", "Why is this one tricky?"] }));
}
