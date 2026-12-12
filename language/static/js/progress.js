// Deutsch · Progress: the road from A1 to C1, each skill's estimate and its evidence, hours, words, mistakes.
import { esc, pageContext, ago } from "/js/core.js";
import { de, bandName, LEVEL_NAME, LEVELS, studyKind, deThread, hubTabs, fold, goalsLine, fmtDuration } from "./common.js";
import { tripRow, wireSeeChips } from "./explainers.js";

const SKILL = { hoeren: ["Listening", "Hören", "headphones"], lesen: ["Reading", "Lesen", "book"], schreiben: ["Writing", "Schreiben", "pencil"],
  sprechen: ["Speaking", "Sprechen", "mic"], wortschatz: ["Vocabulary", "Wortschatz", "layers"], grammatik: ["Grammar", "Grammatik", "type"] };

/** Where a piece of evidence came from, in words. */
function source(src) {
  const s = String(src);
  let m;
  if ((m = s.match(/^unit ([a-z]\d)-(\d+) (check|text)/))) return `Unit ${+m[2]} of ${m[1].toUpperCase()}, ${m[3] === "check" ? "Check" : "reading"}`;
  if (s.startsWith("playground ag-")) return "Tandem"; // (Tandem's cards of a day: playground ag-YYYYMMDD #n)
  if (s.startsWith("playground")) return "Playground";
  if (s.startsWith("speaking")) return "A conversation";
  if (s.startsWith("writing")) return "A text you wrote";
  if (s.startsWith("reader")) return "A story";
  return s.replace(/\s*\d{8}-\S+.*$/, "");
}

export async function render(view) {
  studyKind("browse");
  const p = await de("progress");
  const h = p.hours;
  const week = Object.entries(h.week);
  const maxDay = Math.max(30, ...week.map(([, d]) => Object.values(d).reduce((a, b) => a + b, 0)));
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner">
    <div class="page-head"><div><h1>Progress</h1><p class="sub">You're at <b>${esc(p.level_label)}</b>.</p></div>${hubTabs("Progress")}</div>

    <section class="card"><div class="card-head"><h3>Skills</h3><span class="muted small">A1 → C1</span></div>
      <div class="skill-list">${Object.entries(SKILL).map(([k, [en, deName]]) => { const v = p.skills[k] || 0;
        return `<div class="skill-row"><span><b>${en}</b> <span class="muted small">${deName}</span></span>
          <div class="skill-track"><i style="width:${Math.min(100, Math.max(0, (v - 1) / LEVELS.length) * 100)}%"></i></div>
          <b class="skill-band">${bandName(v)}</b></div>`; }).join("")}</div>
      <p class="muted small">${p.skills.words_known || !p.skills.words_in_review ? `${p.skills.words_known} words known (stable 3+ weeks${p.skills.words_retired ? `; ${p.skills.words_retired} have left Review as known for good` : ""}).`
        : `${p.skills.words_in_review} word${p.skills.words_in_review === 1 ? "" : "s"} in review, none stable 3+ weeks yet: that's when a word counts as known, and Vocabulary gets an estimate.`} Vocabulary targets: ${LEVELS.map((L) => `${L} ~${(p.words_targets[L] || 0).toLocaleString("en")}`).join(" · ")}.</p></section>

      <section class="card"><div class="card-head"><h3>Hours</h3><span class="muted small">${fmtDuration(h.total * 60, { hours: true })} of ~${fmtDuration(h.target * 60, { hours: true })}</span></div>
        <div class="hours-bar">${LEVELS.map((L) => `<span style="left:${(p.hours_targets[L] / h.target) * 100}%">${L}</span>`).join("")}<i style="width:${Math.min(100, ((h.road ?? h.total) / h.target) * 100)}%"></i></div>
        <p class="small">${!h.pace_days ? "Today" : h.pace_days < 28 ? `The ${h.pace_days} full day${h.pace_days === 1 ? "" : "s"} since you started` : "Last 4 weeks"}: <b>${fmtDuration(h.last28 * 60, { hours: true })}</b> (about ${fmtDuration(h.per_day, { approx: true })} a day).${goalsLine(h) ? ` At this pace: ${goalsLine(h)}.` : h.total >= h.target ? "" : " Study a few days to get a projection."}${h.road > h.total ? ` The bar starts at ${fmtDuration(h.road * 60, { hours: true })}, the hours to the level your units put you at.` : ""}</p>
        <div class="week-bars">${week.map(([day, d]) => { const t = Object.values(d).reduce((a, b) => a + b, 0);
          return `<div class="wb" title="${new Date(day + "T12:00").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" })}: ${fmtDuration(t)}"><i style="height:${(t / maxDay) * 100}%"></i><span>${new Date(day + "T12:00").toLocaleDateString("en-GB", { weekday: "narrow" })}</span></div>`; }).join("")}</div>
      </section>
      <section class="card trips-card"><div class="card-head"><h3>What trips you up</h3><a class="muted small" href="#/de/grammar">Grammar</a></div>
        ${p.mistakes.length ? p.mistakes.slice(0, 6).map((m) => tripRow(m)).join("")
          : `<p class="muted small">None yet.</p>`}
      </section>

    ${p.levels.map((L) => `<section class="card"><div class="card-head"><h3><span class="level-badge lv-${L.id}">${L.id}</span>${LEVEL_NAME[L.id]}</h3><span class="muted small">${L.clear}/${L.units.length} units clear${L.passed?.passed ? " · Prüfung passed" : ""}</span></div>
      <div class="unit-dots">${L.units.map((u) => `<a href="#/de/unit/${u.id}" class="ud ${u.clear ? "m" : u.started ? "s" : ""} ${u.available ? "" : "na"}" title="Unit ${u.n}: ${esc(u.title)}${u.clear ? (u.tested_out ? " · tested out" : " · clear") : u.started ? " · started, not clear yet" : ""}">${u.n}</a>`).join("")}</div></section>`).join("")}

    ${fold("Where the estimates come from", p.evidence.length ? p.evidence.map((e) => `<div class="activity"><span class="act-dot"></span><span><b>${SKILL[e.skill]?.[0] || e.skill}</b> ${bandName(e.band)} <span class="muted">${esc(source(e.src))}</span></span><span class="muted small">${ago(e.ts * 1000)}</span></div>`).join("")
      : `<p class="muted small">Checks, conversations, texts and stories add to this.</p>`)}
  </div></div>`;
  wireSeeChips(view);
  pageContext.set(() => ({ label: "Deutsch · Progress", thread: deThread(),
    context: { page: "Deutsch hub: Progress", level: p.level_label, skills: Object.entries(SKILL).map(([k, [en]]) => `${en} ${bandName(p.skills[k])}`).join(", "),
      hours: `${fmtDuration(h.total * 60)} total, about ${fmtDuration(h.per_day, { approx: true })} a day lately${h.goals?.some((g) => g.eta) ? `; at this pace ${h.goals.filter((g) => g.eta).map((g) => `${g.level} hours by ${g.eta}`).join(", ")}` : ""}`, mistakes: p.mistakes.map((m) => `${m.topic} ${m.n}×`).join(", ") },
    suggestions: ["What's my weakest skill and how do I fix it?", "Am I on track for C1?", "What should I do next week?"] }));
}
