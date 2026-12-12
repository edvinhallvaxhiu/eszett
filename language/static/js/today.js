// Deutsch · Today: how far the day is, the next step, what's been done (deutsch.py done_today), then the outlook folded:
// the reviews ahead, the road to C1, what trips you up.
import { $, $$, esc, icon, ICONS, modal, pageContext, refreshBadges, store } from "/js/core.js";
import { de, studyKind, deThread, LEVELS, goalsLine, loadStrip, fmtDuration, fold, ownKey } from "./common.js";
import { tripRow, wireSeeChips } from "./explainers.js";

const KIND_ICON = { review: "layers", unit: "book", speak: "mic", input: "headphones", write: "pencil", words: "book", test: "target",
  playground: "wand", study: "book", refresh: "restart" };
// The day bar's kinds, in a fixed order (deutsch.py's time kinds): one colour, a gap between them; the line under the bar names them in the same order.
const KINDS = [["review", "Review"], ["study", "Lessons & practice"], ["input", "Listen & read"], ["write", "Write"], ["speak", "Speak"]];
const SHOWN = 5; // Done today's rows before "Show all"

export async function render(view) {
  studyKind("browse"); // (a dashboard: shown on Today, not counted as learning)
  const s = await de("state");
  const hour = new Date().getHours();
  const hello = hour < 11 ? "Guten Morgen" : hour < 18 ? "Guten Tag" : "Guten Abend";
  const name = s.learner && s.learner !== "Me" ? `, ${s.learner}` : "";
  const date = new Date().toLocaleDateString("de-DE", { weekday: "long", day: "numeric", month: "long" });
  const h = s.hours, cur = s.current, plan = s.plan;
  const fresh = !s.recent.length && !s.cards.total;
  // The current unit's place in the whole course (its n counts within its level: b1-07 is unit 31 of 64, not 7).
  const unitPos = cur ? s.levels.flatMap((L) => L.units || []).indexOf(cur.id) + 1 || cur.n : s.units_total;
  const mins = s.today_time?.minutes || h.week[s.today] || {};
  const total = Object.values(mins).reduce((a, b) => a + b, 0);
  const done = s.done || { rows: [], facts: {} };
  const goal = s.settings.daily_minutes;

  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner today-page">
    <header class="page-head today-top"><div>
      <h1 class="serif">${hello}${esc(name)}.</h1>
      <p class="sub">${esc(date)} · <b>${esc(s.level)}</b> · Unit ${unitPos} of ${s.units_total}${h.streak ? ` · ${h.streak}‑day streak` : ""}</p>
      ${s.exam ? examLine(s.exam) + examFit(s.exam, s.today) : ""}
    </div></header>

    ${fresh ? "" : dayCard(mins, total, goal, done.facts, s)}

    ${fresh ? `<section class="card welcome-card">
      <div class="card-head"><h3>Willkommen! From zero to C1</h3></div>
      <p>${s.units_total} units from your first “Hallo” to the C1 exam, about ${fmtDuration(h.target * 60)} in all. Each unit: words, grammar, reading and listening, speaking, writing, a Check.</p>
      <div class="row-gap"><a class="btn primary" href="#/de/unit/a1-01/words">${ICONS.arrowRight}Start Unit 1: Hallo!</a>${s.place_offer ? `<a class="btn" href="#/de/placement">I know some German: find my level</a>` : ""}<a class="btn" href="#/de/path">The whole course</a></div>
    </section>` : nextCard(plan)}
    ${!fresh && s.place_offer ? `<a class="card unclear-note" href="#/de/placement">${icon("target")}<span><b>Know some German already?</b> <span class="muted">Find my level: a short test that puts you at the right unit, so you don't work through A1 from Unit 1.</span></span><span class="dr-mark">${ICONS.chevron}</span></a>` : ""}

    ${s.current?.teacher ? `<p class="muted small today-teacher" hidden></p>` : ""}
    ${s.unclear ? unclearNote(s.unclear) : ""}

    ${done.rows.length ? doneCard(done.rows) : ""}

    ${s.cards.total && s.new_cards ? loadFold(s.new_cards, s.cards) : ""}
    ${fresh ? "" : roadFold(s, h)}
    ${s.mistakes.length ? fold("What trips you up", `${s.mistakes.slice(0, 3).map((m) => tripRow(m)).join("")}
      <a class="muted small fold-more" href="#/de/grammar">All grammar ›</a>`, { open: remembered("trips", false), meta: esc(`${s.mistakes[0].topic}, ${s.mistakes[0].n}×`), cls: "trips-card" }).replace("<details", `<details data-fold="trips"`) : ""}
    ${s.exam || fresh ? "" : examLine(null)}
  </div></div>`;

  wireSeeChips(view);
  $$("details[data-fold]", view).forEach((d) => d.addEventListener("toggle", () => store.set(ownKey(`today.${d.dataset.fold}`), d.open)));
  $(".done-all", view)?.addEventListener("click", (e) => {
    $$(".done-row.later", view).forEach((r) => r.classList.remove("later"));
    e.currentTarget.remove();
  });
  $(".how-counted", view)?.addEventListener("click", howCounted);
  teacherLine(view);
  refreshBadges(s);
  pageContext.set(() => ({
    label: "Deutsch · Today", thread: deThread(),
    context: { page: "Deutsch hub: Today (dashboard)", level: s.level_label,
      time_today: `${fmtDuration(total)} today (goal ${fmtDuration(goal)}${plan.goal_met ? ", reached" : ""}): ${KINDS.filter(([k]) => mins[k]).map(([k, l]) => `${l} ${fmtDuration(mins[k])}`).join(", ") || "nothing yet"}`,
      done_today: done.rows.map((r) => `${r.start != null ? clock(r.start) : "(no time)"} ${r.title}${r.detail ? ` · ${r.detail}` : ""}${r.minutes != null ? ` (${r.about ? "about " : ""}${fmtDuration(r.minutes)})` : ""}`).join("\n") || "nothing yet",
      plan: plan.blocks.map((b, k) => `${k + 1}. ${b.title} (${fmtDuration(b.minutes)})`).join("\n") + (plan.goal_met ? "\n(the day's goal is already reached: these are extra)" : ""),
      new_cards: s.new_cards ? `${s.new_cards.words} of today's ${s.new_cards.budget} new words learnt (up to ${s.new_cards.want} a day, fewer when the next days' reviews are full); reviews due over the next 14 days: ${s.new_cards.forecast.join(", ")} (limit ${s.new_cards.cap || "none"} a day)` : "",
      progress: `${s.units_clear}/${s.units_total} units clear (${s.units_mastered} with the Check passed)${s.unclear ? `, ${s.unclear.n} started and not clear: ${s.unclear.units.join(", ")}` : ""}, ${fmtDuration(h.total * 60, { hours: true })} studied, ${s.skills.words_known} words known (stable 3+ weeks), ${s.cards.due} cards due, streak ${h.streak}`,
      mistakes: s.mistakes.map((m) => `${m.topic}: ${m.n}×`).join(", ") || "none yet",
      exam: s.exam ? `${s.exam.exam} ${s.exam.level} on ${s.exam.date}${daysLeft(s.exam.days_left)}${s.exam.reach ? `; ${s.exam.level}'s hours by ${s.exam.reach} at this pace` : ""}` : "none set" },
    suggestions: ["What should I focus on today?", "Teach me 5 useful phrases for today.", "Wie sagt man „I'm learning German“?"],
  }));
}

const remembered = (key, dflt) => store.get(ownKey(`today.${key}`), dflt);
const clock = (ts) => new Date(ts * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;

/** How far the day is: the total against the goal, one bar split by kind (state.json's minutes), and the day's counts. */
function dayCard(mins, total, goal, f) {
  const scale = Math.max(goal, total) || 1;
  const kinds = KINDS.filter(([k]) => mins[k] >= 0.5);
  const met = total >= goal;
  const segs = kinds.map(([k, label]) => `<span class="day-seg" data-k="${k}" tabindex="0" style="width:${((mins[k] / scale) * 100).toFixed(2)}%">
      <span class="load-tip" role="tooltip"><b>${label}</b><span>${fmtDuration(mins[k])}${k === "review" && f.cards ? ` · ${plural(f.cards, "card")}` : ""}</span></span></span>`).join("");
  const rate = f.answers ? Math.round((f.right / f.answers) * 100) : null;
  const facts = [
    // (cards: every card answered today, new ones too; reviews: the daily limit's count of due cards, the rest new or learning)
    f.cards ? `<b>${f.cards}</b> card${f.cards === 1 ? "" : "s"} practised${f.reviews && f.reviews < f.cards ? ` (${f.reviews} review${f.reviews === 1 ? "" : "s"}, ${f.cards - f.reviews} new or learning)` : ""}${rate != null ? ` · <b>${rate}%</b> right${f.whole ? "" : ` in the last ${f.answers} answers`}` : ""}` : "",
    f.steps ? `<b>${f.steps}</b> unit step${f.steps === 1 ? "" : "s"}` : "",
    f.words ? `<b>${f.words}</b> new word${f.words === 1 ? "" : "s"}` : "",
    f.playground ? `<b>${f.playground}</b> Playground session${f.playground === 1 ? "" : "s"}` : "",
    f.sessions ? `<b>${f.sessions}</b> conversation${f.sessions === 1 ? "" : "s"}` : "",
    f.writing ? `<b>${f.writing}</b> text${f.writing === 1 ? "" : "s"}` : "",
    f.readers ? `<b>${f.readers}</b> reader${f.readers === 1 ? "" : "s"}` : "",
    f.fixed ? `<b>${f.fixed}</b> right on old mistakes` : "",
  ].filter(Boolean);
  return `<section class="card day-card${total ? "" : " empty"}">
    <div class="day-top">
      <div class="day-total">${total ? `<b>${fmtDuration(total).replace(/\u00a0/g, " ")}</b><span class="muted">today</span>` : `<b class="none">Nothing yet today</b>`}</div>
      <span class="day-goal muted small">Goal <a href="#/de/settings">${fmtDuration(goal)}</a> · ${met ? `<b class="reached">${ICONS.check}reached</b>` : `${fmtDuration(goal - total)} to go`}</span>
    </div>
    <div class="day-bar" role="img" aria-label="${esc(`${fmtDuration(total)} of a ${fmtDuration(goal)} goal: ${kinds.map(([k, l]) => `${l} ${fmtDuration(mins[k])}`).join(", ")}`)}">
      <div class="day-fill">${segs}</div>
      ${met ? `<span class="day-tick" style="left:${((goal / scale) * 100).toFixed(2)}%" title="Your goal: ${fmtDuration(goal)} a day"></span>` : ""}
    </div>
    ${kinds.length ? `<div class="day-legend small">${kinds.map(([k, label]) => `<span><i class="k-dot" data-k="${k}" aria-hidden="true"></i>${label} <b>${fmtDuration(mins[k])}</b></span>`).join(" · ")}</div>` : ""}
    ${facts.length ? `<p class="day-facts small muted">${facts.join(" · ")}</p>` : ""}
  </section>`;
}

/** The plan's first block, large; the rest as a plain list. Once the goal is reached, they're extra. */
function nextCard(plan) {
  const [b, ...rest] = plan.blocks;
  if (!b) return `<section class="card next-card"><p class="next-none">That's the plan done. More if you like:</p>
    <div class="row-gap"><a class="btn" href="#/de/review">${icon("layers")}Review</a><a class="btn" href="#/de/playground">${icon("wand")}Playground</a></div></section>`;
  const sub = b.short || b.sub; // (short: Today's one line for why this step is next; the reasons live in Reviews ahead)
  return `<section class="card next-card${plan.goal_met ? " extra" : ""}">
    <a class="next-main" href="${b.href}">
      ${icon(KIND_ICON[b.kind] || "arrowRight")}
      <span class="next-body"><span class="eyebrow">${plan.goal_met ? "Extra, if you like" : "Next"}</span>
        <b>${esc(b.title)}</b><span class="muted small">${sub ? `${esc(sub)} · ` : ""}<span class="next-dur">${fmtDuration(b.minutes)}</span></span></span>
      <span class="btn${plan.goal_met ? "" : " primary"} next-go">Start${ICONS.chevron}</span>
    </a>
    ${rest.length ? `<div class="then"><span class="eyebrow">Then</span>${rest.map((x) => `<a class="then-row" href="${x.href}">
      ${icon(KIND_ICON[x.kind] || "arrowRight")}<span class="then-title">${esc(x.title)}</span><span class="muted small">${fmtDuration(x.minutes)}</span></a>`).join("")}</div>` : ""}
  </section>`;
}

/** What was done today, newest first: a row per sitting (deutsch.py done_today), the items inside on demand; last, under
    their own heading, the day's logged minutes no sitting accounts for. The header is the rows' own sum, so it adds up to
    what's listed. A row that opens in place has a turning chevron; one that goes to its page, an arrow. */
function doneCard(rows) {
  const ABOUT = {
    rest: "Logged today but not tied to a sitting: time from before the study clock kept exact times",
    review: "Estimated from when you answered, from before the study clock kept exact times",
    other: "Estimated: the day's logged minutes of this kind that no other row accounts for",
  };
  const row = (r, i) => {
    const dur = r.minutes == null ? "" : `${r.about ? "~" : ""}${fmtDuration(r.minutes)}`;
    const why = r.about ? ABOUT[r.start == null ? "rest" : r.kind === "review" ? "review" : "other"] : "";
    const sub = [r.start != null ? clock(r.start) : "", r.detail || ""].filter(Boolean).join(" · ");
    const mark = r.items.length ? `<span class="dr-mark open-mark">${ICONS.chevron}</span>` : r.href ? `<span class="dr-mark">${ICONS.chevron}</span>` : "";
    const line = `${icon(KIND_ICON[r.kind] || "check", "dr-ic")}
      <span class="dr-what"><b>${esc(r.title)}</b>${sub ? `<span class="dr-detail muted">${esc(sub)}</span>` : ""}</span>${mark}
      <span class="dr-min muted small" ${why ? `title="${esc(why)}"` : ""}>${dur}</span>`;
    const cls = `done-row${i >= SHOWN ? " later" : ""}${r.start == null ? " rest" : ""}`;
    if (r.items.length) return `<details class="${cls}"><summary>${line}</summary>
      <div class="dr-items">${r.items.map((x) => `<span>${esc(x.title)}${x.detail ? `<span class="muted"> · ${esc(x.detail)}</span>` : ""}</span>`).join("")}
      ${r.href ? `<a class="small" href="${r.href}">Open ›</a>` : ""}</div></details>`;
    return r.href ? `<a class="${cls}" href="${r.href}">${line}</a>` : `<div class="${cls}">${line}</div>`;
  };
  const timed = rows.filter((r) => r.start != null), rest = rows.filter((r) => r.start == null);
  const sum = rows.reduce((a, r) => a + (r.minutes || 0), 0);
  return `<section class="card done-card">
    <div class="card-head"><h3>Done today</h3><span class="muted small">${sum ? fmtDuration(sum) : ""}</span></div>
    ${timed.length ? `<div class="done-list">${timed.map(row).join("")}</div>` : ""}
    ${timed.length > SHOWN ? `<button class="btn small ghost done-all">Show ${timed.length - SHOWN} more</button>` : ""}
    ${rest.length ? `<span class="eyebrow done-rest-head">${timed.length ? "Other time today" : "Time today"}</span>
      <div class="done-list">${rest.map((r) => row(r, 0)).join("")}</div>` : ""}
    <p class="muted small done-note">Counted while you're active in the app; it pauses when you're idle. <button class="linklike how-counted">How it's counted</button></p>
  </section>`;
}

function howCounted() {
  modal({ title: "How study time is counted", actions: [{ label: "OK", primary: true }], onMount: (node, close) => node.querySelector(".how-body a").addEventListener("click", () => close(null)), body: `<div class="how-body">
    <p>The clock runs while you're engaged on a Deutsch page: typing, clicking or scrolling, speaking or listening, waiting for Claude or for your spoken answer to be written down, and a short reading time after each reply.</p>
    <p>It stops after a few idle minutes (5 in Review and Write, 3 elsewhere) and 30 seconds after you switch to another app. Two windows never count the same minute twice. Today, Progress, Settings, the course map and the card and drill lists are kept apart and don't count as study, except time talking with the assistant; a lesson's or a skill's own pages count as that kind.</p>
    <p>Rows marked <b>~</b> are estimates: from when you answered cards, or the day's logged minutes shared out, from before the clock kept exact times. Time no sitting accounts for is listed last, so the rows add up to the day. Time you spend elsewhere (a film, a book) can be logged in <a href="#/de/input">Listen &amp; read</a>.</p></div>` });
}

/** Today's new cards against their budget, and the next 14 days' reviews against the daily limit (new_budget), folded. */
function loadFold(nb, cs) {
  const peak = Math.max(...[1, 2, 3].map((d) => (nb.forecast[d] || 0) + (nb.waiting?.[d] || 0))); // (due by then, asked or waiting)
  const f = nb.forecast || [], w = nb.waiting || [];
  const back = nb.cap ? f.findIndex((n, i) => i > 0 && !w[i] && n < nb.cap) : -1; // (the first day with room again)
  const when = back < 0 ? "when there's room" : back === 1 ? "tomorrow" : `around ${new Date(Date.now() + back * 864e5).toLocaleDateString("en-GB", { weekday: "long" })}`;
  const why = !nb.want ? `New words are off: you've set 0 a day in <a href="#/de/settings">Settings</a>.`
    : nb.budget < nb.want ? `${nb.budget ? `Only ${nb.budget} new words today` : "No new words today"}: reviews are at your limit of ${nb.cap} a day for the next few days (up to ${peak} due). ${nb.after_reviews ? `Finish today's reviews and ${nb.after_reviews} open up anyway. ` : ""}${nb.earned ? `These are for getting through today's reviews; the usual ${nb.want}` : "New words"} come back ${when}.`
    : nb.words >= nb.budget ? `Today's new words have started: more ${nb.full ? "when the next days have room" : "tomorrow"}.` : "";
  // (budget: what the forecast allows; words started past it, by Start now or "Learn 5 anyway", are the learner's call)
  const paused = !nb.budget && !nb.words;
  const count = paused ? "<b>paused</b>" : nb.words > nb.budget ? `<b>${nb.words}</b> (${nb.budget} in the budget)` : `<b>${nb.words}</b> of ${nb.budget}`;
  const waiting = [nb.queued ? `<a href="#/de/review/cards">${nb.queued} new card${nb.queued === 1 ? "" : "s"}</a> wait${nb.queued === 1 ? "s" : ""} to start` : "",
    cs.set_aside ? `<a href="#/de/review/cards">${cs.set_aside} set aside</a> (forgotten too often)` : "",
    cs.retired ? `<a href="#/de/review/cards">${cs.retired} known for good</a>` : ""].filter(Boolean).join(" · "); // (out of Review, still known)
  const full = nb.cap ? f.slice(1, 8).filter((n, i) => n >= nb.cap || w[i + 1]).length : 0;
  const meta = [paused ? "new words paused" : `new words ${nb.words} of ${nb.budget}`, full ? `${plural(full, "day")} at your limit this week` : f[0] ? `${f[0]} today` : ""].filter(Boolean).join(" · ");
  const body = `<p class="muted small load-line">New words today: ${count}${nb.mistakes ? ` · mistake cards ${nb.mistakes}` : ""} · <a href="#/de/settings">${nb.cap ? `limit ${nb.cap}/day` : "no review limit"}</a></p>
    ${loadStrip(nb)}
    ${why || waiting ? `<p class="muted small load-note">${[why, waiting].filter(Boolean).join(" ")}</p>` : ""}`;
  return fold("Reviews ahead", body, { open: remembered("load", true), meta, cls: "load-card" }).replace("<details", `<details data-fold="load"`);
}

/** The road to C1: the levels as a track, hours against the course's, the projections; units and words in a line. */
function roadFold(s, h) {
  const levelPos = Math.min(LEVELS.length, LEVELS.indexOf(s.level) + s.level_frac);
  const last = LEVELS[LEVELS.length - 1];
  const end = (h.goals || []).find((g) => g.level === last && g.eta);
  const meta = `${fmtDuration(h.total * 60, { hours: true })} of ~${fmtDuration(h.target * 60, { hours: true })}${end ? ` · ${last} by ${new Date(end.eta + "T12:00").toLocaleDateString("en-GB", { month: "short", year: "numeric" })}` : ""}`;
  const body = `<div class="road-track" style="grid-template-columns: repeat(${LEVELS.length}, 1fr)">${LEVELS.map((L, i) => `<div class="road-seg ${i < Math.floor(levelPos) ? "full" : ""}">
      <i style="width:${Math.round(Math.max(0, Math.min(1, levelPos - i)) * 100)}%"></i><span>${L}</span></div>`).join("")}</div>
    ${goalsLine(h) ? `<p class="muted small road-goals">At about ${fmtDuration(h.per_day, { approx: true })} a day: ${goalsLine(h)}</p>` : ""}
    <p class="muted small road-goals"><b>${s.units_clear}</b> of ${s.units_total} units clear · <b>${s.skills.words_known}</b> words known (3+ weeks) · <a href="#/de/progress">All progress ›</a></p>`;
  return fold("Road to C1", body, { open: remembered("road", false), meta: esc(meta), cls: "road" }).replace("<details", `<details data-fold="road"`);
}

/** Units started much faster than cleared (deutsch.py _unclear_line): a quiet note, with the oldest one's next step. */
const SKILL_DO = { words: "its words", grammar: "its grammar", read: "its reading", speak: "its speaking", write: "its writing", check: "its Check" };
function unclearNote(u) {
  const o = u.pick || u.oldest;
  const unit = `Unit ${o.n}, ${esc(o.title)}`;
  // (a unit missing only its words: they fill in through Review, so the note says so instead of opening a step that waits)
  const tail = u.review ? `Unit ${o.n}'s words settle through Review${o.words_left ? `: ${o.words_left} more to hold` : ""}.`
    : `Start with ${unit}: ${o.todo.filter((k) => k !== "words").slice(0, 2).map((k) => SKILL_DO[k]).join(" and ")}.`;
  return `<a class="card unclear-note" href="${u.review ? "#/de/review" : `#/de/unit/${o.id}/${o.step || ""}`}">
    ${icon("layers")}<span><b>${u.n} units started and not clear yet.</b> <span class="muted">New units go easier once the earlier ones hold.
      ${tail}</span></span><span class="dr-mark">${ICONS.chevron}</span></a>`;
}

/** Teacher mode, once used (the current unit's status says so): one quiet line when the teacher has tasks open or
    reminders due. No Claude call: ?peek=1 reads the plan as it stands and never starts the day's planner (opening
    Teacher mode does that). */
async function teacherLine(view) {
  const p = $(".today-teacher", view);
  if (!p) return;
  const a = await de("ag/state?peek=1").catch(() => null);
  const n = a?.used ? (a.tasks?.length || 0) + (a.timeline?.length || 0) : 0;
  if (!n || !p.isConnected) return;
  p.innerHTML = `<a href="#/de/tandem">Tandem: your teacher has ${n === 1 ? "1 thing" : `${n} things`} waiting</a>`;
  p.hidden = false;
}

/** As mind.py's briefs say it: " (12 days left)", " (today)", once past " (3 days ago)", never a negative "left". */
const daysLeft = (n) => n == null ? "" : n > 0 ? ` (${plural(n, "day")} left)` : n ? ` (${plural(-n, "day")} ago)` : " (today)";

/** The countdown to the learner's exam (their goal in Memories), or an invitation to set one. */
function examLine(ex) {
  if (!ex) return `<p class="today-exam muted small"><a href="#/de/settings">Taking an exam? Set it</a></p>`;
  const n = ex.days_left;
  const when = n == null ? "" : n > 1 ? `${n} days to` : n === 1 ? "1 day to" : n === 0 ? "Today:" : n === -1 ? "1 day since" : `${-n} days since`;
  return `<p class="sub today-exam${n != null && n >= 0 && n <= 30 ? " soon" : ""}"><a href="#/de/settings">${when} ${esc(ex.exam)} ${esc(ex.level)}</a>${ex.parts?.length ? ` · ${esc(ex.parts.join(" · "))}` : ""}</p>`;
}

/** Under the countdown, one line: whether the forecast (deutsch.py hours, by: the exam level's hours at their pace)
    reaches the exam's level before its date. Nothing once the date has passed. */
function examFit(ex, today) {
  if (ex.days_left == null || ex.days_left < 0 || !("reach" in ex)) return "";
  const L = esc(ex.level), r = ex.reach, when = r && new Date(r + "T12:00").toLocaleDateString("en-GB", { month: "short", year: "numeric" });
  const say = !r ? `No forecast for ${L} yet: it takes a few days of study.` : r <= today ? `Your hours have reached ${L}'s, ahead of the exam.`
    : r <= ex.date ? `At your pace you reach ${L}'s hours around ${when}, before the exam.`
    : `At your pace ${L}'s hours come around ${when}, after the exam: more time a day, or a later date.`;
  return `<p class="muted small today-exam-fit${r && r > ex.date ? " late" : ""}">${say}</p>`;
}
