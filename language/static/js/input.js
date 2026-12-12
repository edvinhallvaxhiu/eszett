// Deutsch · Listen & read: graded stories and dialogues Claude writes at your level (read aloud, words clickable),
// the podcast course followed beside this one (its lessons ticked off, each with the units it goes with), and a
// curated path through real German media, with logged time (input is most of the hours to C1).
import { $, $$, esc, icon, ICONS, pageContext, toast, store, modal } from "/js/core.js";
import { de, job, exercise, speak, prefetch, stopSpeaking, studyKind, linesHtml, sayBtn, deThread, LEVELS, ownKey, levelBand, hubTabs, fold, fmtDate, exerciseContext, addedText, fmtDuration, podRow, podTick, podCatchUp, answerOf, sittingDone, handInSpot, pageSecs, textSkill, castVoices, dialogueSpeakers } from "./common.js";
import { wordPopup, followLine } from "./unit.js";

const IDEAS = {
  A1: ["Ein Tag in Berlin", "Im Supermarkt", "Meine neue Wohnung", "Ein Picknick im Park"],
  A2: ["Eine Reise nach Wien", "Der erste Arbeitstag", "Ein verlorener Schlüssel", "Ein Wochenende auf dem Land"],
  B1: ["Ein Umzug mit Hindernissen", "Warum Deutsche so gern wandern", "Ein Missverständnis im Büro", "Leben ohne Auto"],
  B2: ["Die Vier-Tage-Woche", "Wie KI den Journalismus verändert", "Wohnungsnot in München", "Der Wert von Dialekten"],
  C1: ["Die Zukunft der Demokratie", "Was Bäume miteinander sprechen", "Das Paradox der Wahlfreiheit", "Warum wir Verschwörungstheorien glauben"],
};

// A listening text's line under its title: before, and once its text was shown before the last answer (textSkill).
const PEEK = ["Listen first: the text is hidden until you've answered the questions (shown before that, it counts as reading, not listening).",
  "The text was shown before the questions were done: this one counts as reading, not listening."];

/** q (Tandem's teacher, agentic.py page_label): kind=read|listen&level=&topic= fills a new text's form in, its button
    marked (the learner presses it: Claude writes only then); show=podcast&season= puts the podcast first, at that season. */
export async function render(view, id, q = "") {
  studyKind("input");
  if (id) return reader(view, id);
  const ask = Object.fromEntries(new URLSearchParams(q || ""));
  const [s, res, list] = await Promise.all([de("state"), de("resources"), de("readers")]);
  const pod = await de("podcast").catch(() => ({ seasons: [] })); // (the page stands without it)
  // The level to write at: theirs, or the one they picked (until their own level moves on).
  const saved = store.get(ownKey("input.level"), null);
  let lvl = LEVELS.includes(ask.level) ? ask.level : saved?.at === s.level && LEVELS.includes(saved.pick) ? saved.pick : s.level;
  const prepared = ask.kind === "read" || ask.kind === "listen" ? ask.kind : "";
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner">
    <div class="page-head"><div><h1>Listen &amp; read</h1></div>${hubTabs("Listen & read")}</div>
    <section class="card topic-card"><div class="card-head"><h3>A new story or dialogue for you</h3><select id="gen-level" aria-label="Level" title="Level">${LEVELS.map((L) => `<option value="${L}" ${L === lvl ? "selected" : ""}>${L}</option>`).join("")}</select></div>
      <div class="chips" id="gen-ideas"></div>
      <div class="topic-own gen-own"><input id="topic" placeholder="Any topic you like" autocomplete="off" value="${esc((ask.topic || "").slice(0, 80))}">
        <span class="gen-btns"><button class="btn small ${prepared !== "listen" ? "primary" : ""}" data-kind="read">${ICONS.book}Story to read</button>
        <button class="btn small ${prepared === "listen" ? "primary" : ""}" data-kind="listen">${ICONS.headphones}Dialogue to listen to</button></span></div>
      <p class="muted small" id="gen-status"></p></section>
    ${list.items.length ? fold("Your stories", list.items.map((r, i) =>
      `<a class="hist-row" href="#/de/input/${r.id}" ${i >= 20 ? "hidden" : ""}><span class="de-text">${esc(r.title || "Story")}</span><span class="muted small">${r.level} · ${r.kind === "listen" ? "listening" : "reading"} · ${fmtDate(r.ts * 1000)}</span></a>`).join("")
      + (list.items.length > 20 ? `<button class="btn small ghost" id="all-texts">Show all ${list.items.length}</button>` : ""), { open: list.items.length < 4, meta: String(list.items.length) }) : ""}
    ${pod.seasons.length ? `<section class="card pod-card" id="pod"></section>` : ""}
    <section class="card"><div class="card-head"><h3>Real German, by level</h3><span class="muted small">Log the time you spend there</span></div>
      <div class="res-list" id="logged"></div>
      ${LEVELS.map((L) => `<details class="in-fold" ${L === s.level ? "open" : ""}><summary><b>${L}</b></summary>
        <div class="res-list">${(res.levels[L] || []).map((r) => `<div class="res-row"><a href="${esc(r.url)}" target="_blank" rel="noopener"><b>${esc(r.title)}</b> ${ICONS.external}</a><span class="chip">${esc(r.kind)}</span>
          <span class="muted small">${esc(r.note)}</span><button class="btn small ghost log-btn" data-what="${esc(r.title)}">${ICONS.clock}Log time</button></div>`).join("")}</div></details>`).join("")}
    </section>
  </div></div>`;
  let topic = (ask.topic || "").slice(0, 80);
  const paintIdeas = () => {
    $("#gen-ideas", view).innerHTML = IDEAS[lvl].map((t) => `<button class="fchip" data-topic="${esc(t)}">${esc(t)}</button>`).join("");
    $$("[data-topic]", view).forEach((b) => b.onclick = () => { topic = b.dataset.topic; $("#topic").value = topic; });
  };
  paintIdeas();
  $("#gen-level", view).onchange = (e) => {
    lvl = e.target.value;
    store.set(ownKey("input.level"), { pick: lvl, at: s.level });
    paintIdeas();
  };
  $$("[data-kind]", view).forEach((b) => b.onclick = async () => {
    $$("[data-kind]", view).forEach((x) => (x.disabled = true));
    // (two calls: the text, then a second reader's check of its German, questions and words)
    $("#gen-status", view).innerHTML = `<span class="spark spin">${ICONS.spark}</span> Claude is writing it with the words you know, then a second reader checks it: a minute or two…`;
    try {
      const r = await job("reader", { kind: b.dataset.kind, topic: $("#topic", view).value.trim() || topic, level: lvl });
      location.hash = "#/de/input/" + r.id;
    } catch (e) { toast(e.message); $("#gen-status", view).textContent = ""; $$("[data-kind]", view).forEach((x) => (x.disabled = false)); }
  });
  // Time logged lately, newest first, each with Undo (its minutes off the day it was logged on).
  const paintLogged = (xs) => {
    $("#logged", view).hidden = !xs?.length; // (none: no empty gap above the levels)
    $("#logged", view).innerHTML = (xs || []).map((x) => `<div class="res-row"><span><b>${esc(x.what)}</b></span><span class="muted small">${fmtDuration(x.minutes)} logged · ${fmtDate(x.ts * 1000)}</span>
      <button class="btn small ghost" data-undo="${esc(x.id)}" title="Take this time back">Undo</button></div>`).join("");
  };
  paintLogged(res.logged);
  $("#logged", view).onclick = async (e) => {
    const b = e.target.closest("[data-undo]");
    if (!b || b.disabled) return;
    b.disabled = true;
    try { paintLogged((await de("time", { undo: b.dataset.undo })).logged); toast("Taken back"); }
    catch (err) { toast(err.message); b.disabled = false; }
  };
  $$(".log-btn", view).forEach((b) => b.onclick = () => logTime(b.dataset.what, paintLogged));
  $("#all-texts", view)?.addEventListener("click", (e) => { $$(".hist-row[hidden]", view).forEach((x) => (x.hidden = false)); e.currentTarget.hidden = true; });
  if (pod.seasons.length) podcast($("#pod", view), pod, ask.show === "podcast" ? +ask.season || 0 : 0);
  // (?show=podcast: the podcast drawn first, in place, so nothing scrolls under them)
  if (ask.show === "podcast" && $("#pod", view)) $(".page-head", view).after($("#pod", view));
  if (prepared) $(`[data-kind="${prepared}"]`, view).focus({ preventScroll: true });
  pageContext.set(() => ({ label: "Deutsch · Listen & read", thread: deThread(), context: { page: "Deutsch hub: Listen & read (graded readers, the podcast lessons ticked off, real media)", level: s.level_label,
      your_texts: list.items.length ? `${list.items.length}; the newest: ${list.items.slice(0, 3).map((r) => `"${r.title}" (${r.id}, ${r.level}, ${r.kind === "listen" ? "listening" : "reading"})`).join(", ")} (look_up readers: all, with how far they got)` : "none yet",
      ...(prepared ? { prepared: `the form is filled in for ${prepared === "listen" ? "a dialogue to listen to" : "a story to read"} at ${lvl}${topic ? ` on "${topic}"` : ""}: they press its button` } : {}),
      ...(pod.seasons.length ? { podcast: `${pod.title}: ${Object.keys(pod.listened).length} of ${pod.seasons.reduce((n, x) => n + x.lessons.length, 0)} lessons heard (podcast.json; "podcast" in state.json)` } : {}) },
    suggestions: ["What should I watch at my level?", "How do I listen effectively?", "Recommend a German series for me."] }));
}

/** The podcast course: each season's lessons to tick off, with the units a lesson goes with. Open on the season
    they're in (the first with a lesson not heard). */
function podcast(host, pod, season = 0) {
  let heard = pod.listened, catchUp = false, busy = false; // (busy: one tick at a time, so answers can't cross)
  const count = (s) => s.lessons.filter((x) => heard[x.id]).length;
  const at = pod.seasons.find((s) => s.n === season) || pod.seasons.find((s) => count(s) < s.lessons.length) || pod.seasons[0];
  const open = new Set([at.n]);
  const chips = (x) => `<span class="pod-units">${x.units.filter((u) => pod.units[u]).slice(0, 2).map((u) =>
    `<a class="chip" href="#/de/unit/${u}" title="${esc(pod.units[u].title)}">${pod.units[u].level} · ${pod.units[u].n}</a>`).join("")}</span>`;
  const paint = () => {
    const all = pod.seasons.reduce((n, s) => n + s.lessons.length, 0), done = pod.seasons.reduce((n, s) => n + count(s), 0);
    host.innerHTML = `<div class="card-head"><h3>${esc(pod.title)}</h3><span class="muted small">${done} of ${all} lessons heard</span></div>
      <p class="muted small pod-intro">Tick a lesson when you've heard it: its time counts as listening. The chips are the course units it goes with.
        <a href="${esc(pod.url)}" target="_blank" rel="noopener">The podcast${ICONS.external}</a></p>
      ${podCatchUp(catchUp)}
      ${pod.seasons.map((s) => `<details data-season="${s.n}" ${open.has(s.n) ? "open" : ""}><summary><b>Season ${s.n}</b> <span class="muted small">mostly ${esc(s.level)} · ${count(s)} of ${s.lessons.length}${s.show ? ` · in podcast apps: “${esc(s.show)}”` : ""}</span>
        <span class="bar pod-bar"><span style="width:${(100 * count(s)) / s.lessons.length}%"></span></span></summary>
        <div class="pod-list">${s.lessons.map((x) => podRow(x, heard[x.id], chips(x))).join("")}</div></details>`).join("")}`;
    $$("details", host).forEach((d) => (d.ontoggle = () => (d.open ? open.add(+d.dataset.season) : open.delete(+d.dataset.season))));
  };
  host.onchange = (e) => { if (e.target.matches(".pod-catch-in")) catchUp = e.target.checked; };
  host.onclick = async (e) => {
    const b = e.target.closest(".pod-tick");
    if (!b || busy) return;
    const id = b.closest("[data-pod]").dataset.pod, x = pod.seasons.flatMap((s) => s.lessons).find((l) => l.id === id);
    busy = true;
    try {
      heard = pod.listened = await podTick(x, heard[id], catchUp);
      paint();
      $(`[data-pod="${id}"] .pod-tick`, host)?.focus({ preventScroll: true }); // (the keyboard stays on the row)
    } catch (err) { toast(err.message); }
    busy = false;
  };
  paint();
}

/** Time spent on an outside item, logged by hand (at most 4 h, as the server keeps). One at a time; the same item logged
    again the same day is refused by the server (409) until they say to add more. done: the time logged lately. */
let logging = false;
async function logTime(what, done) {
  if (logging) return;
  const m = await modal({ title: "Log your time", body: `<p class="confirm-text">Minutes spent on ${esc(what)}?</p><input class="text-in" id="log-min" type="number" min="1" max="240" value="15">`,
    actions: [{ label: "Cancel", value: () => null }, { label: "Log", primary: true, value: () => $("#log-min").value }],
    onMount: () => $("#log-min").select() });
  if (!m || !(+m > 0)) return;
  logging = true;
  const send = (again) => de("time", { kind: "input", minutes: Math.min(240, +m), what, ...(again ? { again: true } : {}) });
  try {
    let r;
    try { r = await send(false); } catch (e) {
      if (e.status !== 409) throw e;
      const more = await modal({ title: "Logged already", body: `<p class="confirm-text">${esc(e.message)} Add ${fmtDuration(Math.min(240, +m))} more?</p>`,
        actions: [{ label: "Cancel", value: () => null }, { label: "Add it", primary: true, value: () => true }] });
      if (!more) return;
      r = await send(true);
    }
    toast(r.saved ? `${fmtDuration(r.saved.minutes)} on ${r.saved.what} logged` : "Nothing logged");
    if (r.logged) done(r.logged);
  } catch (e) { toast(e.message); }
  finally { logging = false; }
}

async function reader(view, id) {
  const r = await de("reader/" + id);
  const listen = r.kind === "listen";
  // (peeked: a listening text shown before its last answer, so its answers are reading's, not listening's; kept with the
  // text, so a reload doesn't make it unseen; heard: played)
  let playing = false, showEn = false, revealed = !listen, peeked = listen && !!r.peeked, heard = false;
  // (checked: false, the second reader couldn't check it: said under the title, and its words aren't added all at once)
  const gloss = r.glossary || [], unchecked = r.checked === false;
  // The text on the left; questions and words in a panel beside it that stays in view, so answering never means
  // scrolling back up to find the line (stacked on a narrow window).
  view.innerHTML = `<div class="page read-fixed"><div class="page-inner read-page">
    <a class="back top" href="#/de/input">${ICONS.arrowLeft}Listen &amp; read</a>
    <div class="page-head"><div><h1 class="de-text">${esc(r.title)}</h1>
      <p class="sub" id="read-sub">${r.level} · ${listen ? PEEK[peeked ? 1 : 0] : "Read it, listen to it, click any word you don't know."}</p>
      ${unchecked ? `<p class="muted small">Not checked: the second reading failed, so a mistake may have stayed in. Add its words one by one, by clicking them.</p>` : ""}</div></div>
    <div class="read-layout fixed">
      <section class="reader fade-top">
        <div class="reader-bar"><button class="btn" type="button" id="play">${ICONS.play}Play</button>
          <span class="seg"><button type="button" id="t-en" aria-pressed="false">English</button></span>${listen ? `<span class="seg"><button type="button" id="t-show" aria-pressed="false" title="Shown before the questions are done, it counts as reading">Show text</button></span>` : ""}</div>
        ${linesHtml(r.lines)}
      </section>
      <aside class="card read-side">
        <div class="side-tabs seg small-seg" role="tablist"><button data-tab="qs" class="on">Questions <span class="muted" id="qs-count">0/${r.questions.length}</span></button>
          ${gloss.length ? `<button data-tab="words">Words <span class="muted">${gloss.length}</span></button>` : ""}</div>
        <div class="side-pane fade-top" data-pane="qs"><div id="qs"></div><div id="qs-done"></div></div>
        ${gloss.length ? `<div class="side-pane fade-top" data-pane="words" hidden>
          <div class="gloss-list">${gloss.map((g) => `<div class="gloss-row">${sayBtn(g.de)}<span class="de-text">${esc(g.de)}</span><span class="muted">${esc(g.en)}</span></div>`).join("")}</div>
          ${unchecked ? "" : `<button class="btn small" id="add-all">${ICONS.plus}Add all ${gloss.length} to my review cards</button>`}</div>` : ""}
      </aside>
    </div>
  </div></div>`;
  $$(".side-tabs button", view).forEach((b) => b.onclick = () => {
    $$(".side-tabs button", view).forEach((x) => x.classList.toggle("on", x === b));
    $$(".side-pane", view).forEach((p) => (p.hidden = p.dataset.pane !== b.dataset.tab));
  });
  if (listen) $(".lines", view).classList.add("blurred");
  // (The clock counts reading by its input, wheel and keys included, and the text's audio while it plays, not the reader
  // being open: one left open in a window counted forever.)
  const lines = $$(".line", view);
  const reader = $(".reader", view), play = $("#play", view); // (the loop ends after an await: maybe while the page sleeps)
  // A dialogue: a voice for each speaker, so it can be followed with the text hidden (cast again at each Play: Azure's
  // status may have come since); a text with one speaker or none, the learner's own voice.
  const speakers = dialogueSpeakers(r.lines, r.speakers);
  let cast = castVoices(speakers);
  const voiceOf = (ln) => { const v = cast.get(ln?.who) || {}; return { voice: v.voice, pitch: v.pitch }; };
  const playFrom = async (k) => {
    playing = true; heard = true; cast = castVoices(speakers); play.innerHTML = `${ICONS.stop}Stop`;
    for (let i = k; i < r.lines.length && playing; i++) {
      lines.forEach((x) => x.classList.toggle("on", +x.dataset.i === i));
      followLine(reader, lines[i], revealed); // (within the text's own scroller only: the questions may share the page's)
      if (r.lines[i + 1]) prefetch(r.lines[i + 1].de, voiceOf(r.lines[i + 1])); // ready by the time it's its turn
      await speak(r.lines[i].de, voiceOf(r.lines[i]));
      if (playing) await new Promise((res) => setTimeout(res, 300));
    }
    playing = false; lines.forEach((x) => x.classList.remove("on")); play.innerHTML = `${ICONS.play}Play`;
  };
  play.onclick = () => { if (playing) { playing = false; stopSpeaking(); } else { reader.removeAttribute("data-followed"); playFrom(0); } };
  $("#t-en").onclick = (e) => { showEn = !showEn; e.target.classList.toggle("on", showEn); e.target.setAttribute("aria-pressed", String(showEn)); $$(".line-en", view).forEach((x) => (x.hidden = !showEn)); };
  const setRevealed = (on) => {
    revealed = on;
    if (on && listen && !peeked && n < r.questions.length) {
      peeked = true; $("#read-sub", view).textContent = `${r.level} · ${PEEK[1]}`;
      de(`reader/${r.id}/peek`, {}).catch(() => {});
    }
    $(".lines", view).classList.toggle("blurred", !on);
    const b = $("#t-show");
    if (b) { b.textContent = on ? "Hide text" : "Show text"; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); }
    pageContext.changed();
  };
  const reveal = () => setRevealed(true);
  $("#t-show")?.addEventListener("click", () => setRevealed(!revealed));
  $(".lines", view).addEventListener("click", (e) => {
    if (!revealed) return;
    const w = e.target.closest(".w"), line = e.target.closest(".line");
    if (w) return wordPopup(w, r.lines[+line.dataset.i].de, null, `input:${r.id}`);
    if (line) { playing = false; stopSpeaking(); speak(r.lines[+line.dataset.i].de, voiceOf(r.lines[+line.dataset.i])); }
  });
  $("#add-all")?.addEventListener("click", async (e) => {
    const b = e.currentTarget;
    const res = await de("cards/add", { cards: gloss.map((g) => ({ kind: "word", de: g.de, en: g.en, level: r.level })), where: `input:${r.id}` });
    toast(addedText(res)); b.disabled = true; b.innerHTML = `${ICONS.check}In your review cards`;
  });
  // (each question's result: one disputed and judged again ("I think mine is right too") takes its own place, never a
  // second answer; the end is counted once)
  const results = r.questions.map(() => null);
  let right = 0, n = 0, from = null, finished = false;
  r.questions.forEach((q, i) => {
    const h = document.createElement("div"); $("#qs").appendChild(h);
    exercise(h, { type: "choice", ...q }, { n: i + 1, onResult: (res) => {
      results[i] = !!res.ok;
      n = results.filter((x) => x !== null).length; right = results.filter(Boolean).length;
      if (from == null) from = pageSecs(view);
      // (each question, for Tandem: the text can be submitted midway, and its teacher sees how far they are)
      de(`reader/${r.id}/answer`, { ...answerOf(res), i, ok: res.ok }).catch(() => {});
      $("#qs-count", view).textContent = `${n}/${r.questions.length}`;
      if (n === r.questions.length && !finished) {
        finished = true; reveal();
        $("#qs-done", view).innerHTML = `<div class="qs-done ${right / n >= 0.75 ? "good" : ""}"><b>${right} of ${n} right</b><span class="muted small">${right / n >= 0.75 ? "Gut gemacht! The text is now open: click words you didn't know." : "Read it again with English on, then try the words."}</span></div>${handInSpot({ below: true })}`; // (in Tandem: the text's end, offered here)
        sittingDone({ what: "exercises", n, wrong: n - right, secs: pageSecs(view) - from, title: r.title, where: `input:${r.id}`, href: `#/de/input/${r.id}` });
        const band = levelBand(r.level) * (right / n >= 0.75 ? 1 : 0.85), skill = textSkill({ shown: !listen || peeked, heard });
        if (skill) de("evidence", { skill, band, src: `reader ${r.id}` });
        toast(`${right} of ${n} right`);
      }
    } });
  });
  pageContext.set(() => ({ label: `Deutsch · ${r.title}`, thread: deThread(),
    context: { page: `Deutsch hub: a graded ${listen ? "listening dialogue" : "reading text"} (${r.level})`, text: r.lines.map((l) => (l.who ? l.who + ": " : "") + l.de).join("\n"),
      note: listen && !revealed ? "Listening task: the learner hasn't seen the text; don't quote it or answer the questions for them." : peeked ? "They showed the text before the questions were done: counted as reading, not listening." : "", ...(exerciseContext() || {}) },
    suggestions: ["Explain the grammar in the second sentence.", "What does this text say, in simple German?", "Ask me three questions about it."] }));
  // (Tandem: behind another card, or with the panel closed, the text sleeps with its answered questions; its voice stops)
  return { unmount() { playing = false; stopSpeaking(); }, park() { playing = false; stopSpeaking(); return true; } };
}
