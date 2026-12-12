// Deutsch · one Lesen or Hören set of a level's Prüfung: task by task, timed, in the exam's formats. Results and each
// question's reasoning come at the end; a Hören transcript only then.
import { $, $$, esc, ICONS, renderMarkdown, pageContext, toast, refreshBadges } from "/js/core.js";
import { de, studyKind, deThread, speak, stopSpeaking, prefetch, busyStudying, castVoices, fmtDuration } from "./common.js";

const PLAYS = 2; // (a task's own `plays` when the content gives one: 1 where the exam plays that Teil once, as tests.js)
const maxPlays = (t) => t.plays || PLAYS;
// A Hören speaker's voice: a woman's for "Frau …", the -in roles (Moderatorin, Kundin) and the -a/-e names of the sets
// (Anna, Lea, Sabine), a man's otherwise; castVoices gives each name its own voice within that.
const genderOf = (name) => (/^(Frau|Oma|Mutter)\b|in$|^\p{Lu}\p{Ll}*a(\s|$)|^(Sabine|Marie|Annika)\b/u.test(name) ? "f" : "m");

/** A Hören task's lines read aloud, line by line, while live() holds (also a practice test's, tests.js). Each speaker
    has a voice of their own, as in the exam: "Wer sagt das?" is asked about voices the learner can tell apart. */
export async function playLines(lines, live) {
  const cast = castVoices([...new Set(lines.map((l) => l.who).filter(Boolean))].map((name) => ({ name, gender: genderOf(name) })));
  const voiceOf = (l) => { const v = cast.get(l.who); return v ? { voice: v.voice, pitch: v.pitch } : {}; };
  for (let i = 0; i < lines.length && live(); i++) {
    if (lines[i + 1]) prefetch(lines[i + 1].de, voiceOf(lines[i + 1]));
    await speak(lines[i].de, voiceOf(lines[i])).catch((e) => toast(e.message));
    if (live()) await new Promise((r) => setTimeout(r, lines[i + 1]?.who !== lines[i].who ? 500 : 350));
  }
}

export async function render(view, L, id) {
  studyKind("input");
  const s = await de(`level/${L}/exam/${id}`);
  const answers = s.tasks.map((t) => new Array(t.questions.length).fill(null));
  const plays = s.tasks.map(() => 0);
  let at = 0, left = s.minutes * 60, playing = false, finished = false, run = 0, asleep = false, result = "";
  // (the time of day, not a count of ticks: a part asleep behind another of Tandem's cards keeps its exam's time)
  const end = Date.now() + s.minutes * 60000;
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow exam-page">
    <a class="back top" href="#/de/level/${L}">${ICONS.arrowLeft}Prüfung ${L}</a>
    <div class="page-head"><div><h1>${esc(s.title)}</h1><p class="sub"><span id="ex-pos"></span> · <span id="ex-clock"></span></p></div></div>
    <div id="ex-task"></div>
    <div class="row-gap"><button class="btn" id="ex-back" type="button">${ICONS.arrowLeft}Back</button><span class="spacer"></span><button class="btn primary" id="ex-go" type="button"></button></div>
  </div></div>`;
  const tick = setInterval(() => {
    if (finished || asleep) return;
    left = Math.max(0, Math.round((end - Date.now()) / 1000));
    $("#ex-clock", view).textContent = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")} left`;
    if (!left) finish(true);
  }, 1000);
  $("#ex-clock", view).textContent = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")} left`;
  const playsLeft = (t) => `${maxPlays(t) - plays[at]} of ${maxPlays(t)} left${maxPlays(t) === 1 ? " · played once, as in the exam" : ""}`;
  const playTask = async (t) => {
    if (playing || plays[at] >= maxPlays(t)) return;
    plays[at]++;
    playing = true;
    const me = ++run; // (a loop from a task left meanwhile stops, even if another task is playing by the time it wakes)
    busyStudying(true);
    paintPlay();
    await playLines(t.lines, () => playing && me === run);
    if (me !== run) return; // (the newer run owns the flag and the button now)
    playing = false;
    busyStudying(false);
    if (!finished) paintPlay();
  };
  // (Audio starting or ending changes only its button: the learner may be answering below.)
  const paintPlay = () => {
    const b = $("#ex-play", view);
    if (!b) return;
    b.disabled = playing || plays[at] >= maxPlays(s.tasks[at]);
    b.innerHTML = `${ICONS.play}${playing ? "Playing…" : plays[at] ? "Listen again" : "Listen"}`;
    $("#ex-left", view).textContent = playsLeft(s.tasks[at]);
  };
  const question = (q, k) => `<div class="ex exam-q" data-k="${k}"><div class="ex-prompt"><b>${k + 1}.</b><div>${renderMarkdown(q.prompt, { wordsOnly: true })}</div></div>
    <div class="options single">${q.options.map((o, i) => `<button class="option ${answers[at][k] === i ? "picked" : ""}" type="button" data-i="${i}"><span class="opt-text">${esc(o)}</span></button>`).join("")}</div></div>`;
  const paint = () => {
    const t = s.tasks[at], hoeren = s.part === "hoeren";
    $("#ex-pos", view).textContent = `Task ${at + 1} of ${s.tasks.length}`;
    $("#ex-task", view).innerHTML = `<section class="exam-task"><h3>${esc(t.title)}</h3><p class="small">${esc(t.instructions)}</p>
      ${hoeren ? `<div class="row-gap"><button class="btn" id="ex-play" type="button" ${playing || plays[at] >= maxPlays(t) ? "disabled" : ""}>${ICONS.play}${playing ? "Playing…" : plays[at] ? "Listen again" : "Listen"}</button><span class="muted small" id="ex-left">${playsLeft(t)}</span></div>` : `<div class="md-render exam-text de-text">${renderMarkdown(t.text)}</div>`}
      </section><div class="ex-list-de">${t.questions.map(question).join("")}</div>`;
    $("#ex-back", view).disabled = at === 0;
    $("#ex-go", view).innerHTML = at === s.tasks.length - 1 ? `Finish${ICONS.check}` : `Next task${ICONS.arrowRight}`;
    $("#ex-play", view)?.addEventListener("click", () => playTask(t));
    $$(".exam-q .option", view).forEach((b) => (b.onclick = () => {
      answers[at][+b.closest(".exam-q").dataset.k] = +b.dataset.i;
      $$(".option", b.parentElement).forEach((o) => o.classList.toggle("picked", o === b));
    }));
    view.querySelector(".page").scrollTop = 0;
  };
  const finish = async (timeUp = false) => {
    if (finished) return;
    finished = true;
    pageContext.changed();
    playing = false;
    stopSpeaking();
    clearInterval(tick);
    const qs = s.tasks.flatMap((t, ti) => t.questions.map((q, k) => ({ q, given: answers[ti][k] })));
    const right = qs.filter((x) => x.given === x.q.answer).length, score = right / qs.length;
    const secs = Math.max(0, s.minutes * 60 - left);
    // (which set, how it went and the answers picked: Tandem's teacher reads them back, get_result level:<L>/<set>@<when>)
    let parts = null;
    try { parts = (await de(`level/${L}/part`, { part: s.part, score, set: s.id, right, total: qs.length, secs, timeup: timeUp, answers })).parts; refreshBadges(); } catch (e) { toast(e.message); }
    // (what the teacher reads once it's over: the result, and each question missed with what was picked, the key and why)
    const missed = s.tasks.flatMap((t, ti) => t.questions.map((q, k) => (answers[ti][k] === q.answer ? null
      : `${t.title}, ${k + 1}. ${q.prompt}: ${answers[ti][k] === null ? "no answer" : `answered "${q.options[answers[ti][k]]}"`}, right "${q.options[q.answer]}". ${q.explain}`)).filter(Boolean));
    result = { result: `${right} of ${qs.length} right (${Math.round(score * 100)}%), ${score >= 0.6 ? "passed" : "not passed"} (60% passes), ${fmtDuration(Math.max(1, Math.round(secs / 60)))} of ${fmtDuration(s.minutes)}${timeUp ? ", time ran out" : ""}`,
      missed: missed.join("\n").slice(0, 3000) || "none missed" };
    pageContext.changed();
    $("#ex-back", view).hidden = true;
    $("#ex-go", view).hidden = true;
    $("#ex-pos", view).textContent = "Finished";
    $("#ex-clock", view).textContent = fmtDuration(Math.max(1, Math.round((s.minutes * 60 - left) / 60)));
    $("#ex-task", view).innerHTML = `<section class="card check-result ${score >= 0.6 ? "pass" : ""}"><div class="big-score">${Math.round(score * 100)}%</div>
      <h2>${score >= 0.6 ? "Bestanden!" : "Not yet: 60% to pass."}</h2><p>${right} of ${qs.length} right.${parts ? ` ${parts.done} of ${parts.total} parts of the Prüfung passed.` : ""}</p>
      <div class="row-gap"><a class="btn primary" href="#/de/level/${L}">Prüfung ${L}${ICONS.arrowRight}</a></div></section>
      ${s.tasks.map((t, ti) => `<details class="card fold"><summary><span class="fold-title">${esc(t.title)}</span><span class="muted small">${t.questions.filter((q, k) => answers[ti][k] === q.answer).length} of ${t.questions.length}</span><span class="fold-mark">${ICONS.chevron}</span></summary><div class="fold-body">
        ${t.questions.map((q, k) => `<div class="exam-review ${answers[ti][k] === q.answer ? "ok" : "bad"}"><span class="rv-mark" title="${answers[ti][k] === q.answer ? "Right" : "Wrong"}">${answers[ti][k] === q.answer ? ICONS.check : ICONS.x}</span><b>${k + 1}. ${renderMarkdown(q.prompt, { wordsOnly: true })}</b>
          <div class="small">${answers[ti][k] === null ? "No answer. " : answers[ti][k] === q.answer ? "" : `You: ${esc(q.options[answers[ti][k]])}. `}Right: <b>${esc(q.options[q.answer])}</b></div><div class="muted small">${renderMarkdown(q.explain, { wordsOnly: true })}</div></div>`).join("")}
        ${t.lines ? `<div class="exam-transcript"><div class="eyebrow">Transcript</div>${t.lines.map((l) => `<p class="de-text small">${l.who ? `<b>${esc(l.who)}:</b> ` : ""}${esc(l.de)}</p>`).join("")}</div>` : ""}</div></details>`).join("")}`;
    view.querySelector(".page").scrollTop = 0;
  };
  $("#ex-back", view).onclick = () => { playing = false; stopSpeaking(); at--; paint(); };
  $("#ex-go", view).onclick = () => { playing = false; stopSpeaking(); if (at === s.tasks.length - 1) finish(false); else { at++; paint(); } };
  paint();
  // During the set the tutor stays out of it: it knows it's an exam, and has no text or key to give.
  pageContext.set(() => ({ label: `Deutsch · Prüfung ${L}`, thread: deThread(), examMode: !finished,
    context: { page: `Deutsch hub: ${L} ${s.part === "hoeren" ? "Hören" : s.part === "lesen" ? "Lesen" : "Sprachbausteine"} exam set "${s.title}" [${s.id}] of the Prüfung ${L}${finished ? ", finished" : ", in progress: no help with the answers"}`, ...(finished && result ? result : {}) },
    suggestions: finished ? ["Why did I get the ones I missed wrong?", "How do I do better in this part?"] : [] }));
  return { unmount() { finished = true; clearInterval(tick); playing = false; stopSpeaking(); busyStudying(false); },
    // (Tandem: behind another card, or with the panel closed, the part sleeps with its answers; its audio stops, and
    // its clock goes on with the time of day, said again when it comes back)
    park() { asleep = true; playing = false; run++; stopSpeaking(); busyStudying(false); return true; },
    unpark() { asleep = false; if (!finished) paintPlay(); } };
}
