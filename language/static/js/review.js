// Deutsch · Review: the spaced-repetition queue (FSRS): words, phrases and your own mistakes, answered by typing or
// out loud (Whisper on this Mac writes down what was said, and it's checked like a typed answer).
import { $, $$, esc, icon, ICONS, pageContext, toast, refreshBadges, confirmDialog, store, mayFocus } from "/js/core.js";
import { de, job, onServer, profileId, check, diffWords, sayBtn, speak, stopSpeaking, studyKind, sittingDone, handInSpot, activeSecs, answersFor, deThread, fold, fmtDate, spellingOnly, answerWords, ownKey, GROW, grow } from "./common.js";
import { Mic, hear } from "./mic.js";
import { seeChips, wireSeeChips } from "./explainers.js";

const GRADES = [[1, "Again"], [2, "Hard"], [3, "Good"], [4, "Easy"]];
const STATE_WORD = { new: "not started", pending: "being prepared", learning: "still learning", queued: "starts on a later day" }; // (the list's words for a card's state)
const stateWord = (c) => (c.state === "parked" ? `waits for ${c.parked_for || c.level}` : STATE_WORD[c.state] || "new");
const LEVEL_ORDER = ["A1", "A2", "B1", "B2", "C1"];
let cardKeys = null; // the shown card's 1-4 shortcut, removed when the card is graded or the page left
const dropKeys = () => { if (cardKeys) document.removeEventListener("keydown", cardKeys); cardKeys = null; };

const SESSION = 60; // the most cards a session asks (review?limit=): a daily limit above it, or none, leaves more due after one
// Today's limit reached: the rest wait for the next days, unless they choose to go on.
const moreBtn = (n, cls = "") => `<button class="btn ${cls}" id="rv-more" type="button">Review ${n} more</button>`;
// Nothing due and nothing held by the limit: a batch of the cards due soon, closest to being forgotten first.
const aheadOffer = (st) => (!st.waiting && !st.due && st.ahead ? Math.min(st.ahead, st.ahead_batch || 10) : 0);
const aheadBtn = (n, cls = "") => `<button class="btn ${cls}" id="rv-ahead" type="button">Review ${n} ahead</button>`;
// A session's end: what is still due today comes first, then what the limit holds back, then a batch ahead; and it says
// all is done only when nothing is due.
const restBtn = (n, cls = "") => `<button class="btn ${cls}" id="rv-rest" type="button">Review the next ${Math.min(n, SESSION)}</button>`;
const endOffer = (st) => (st.due ? restBtn(st.due) : st.waiting ? moreBtn(st.waiting) : aheadOffer(st) ? aheadBtn(aheadOffer(st)) : "");
const endTitle = (st) => (st.due ? `Fertig! ${st.due} more ${st.due === 1 ? "is" : "are"} due.` : "Fertig! Reviews done.");
const AHEAD_NOTE = `<p class="muted small">Cards due in the next few days, closest to being forgotten first. Going early gives each a smaller boost.</p>`;
const goTo = (hash) => { if (location.hash === hash) dispatchEvent(new HashChangeEvent("hashchange")); else location.hash = hash; };
function wireMore(host) {
  const b = $("#rv-more", host);
  if (b) b.onclick = () => goTo("#/de/review?more");
  const a = $("#rv-ahead", host);
  if (a) a.onclick = () => goTo("#/de/review?ahead");
  const n = $("#rv-rest", host);
  if (n) n.onclick = () => goTo("#/de/review");
}

/** mode: "more" (past today's limit), "ahead" (cards not due yet, when nothing is), or "pick=<set>[&topic=][&n=]" (a
    chosen set, due or not: the weakest, the most forgotten, or one kind, deutsch.py PICKS; Tandem's teacher opens it). */
export async function render(view, mode = "") {
  studyKind("review");
  const picking = mode.startsWith("pick=");
  const r = await de(`review?limit=${SESSION}${mode === "more" ? "&more=1" : mode === "ahead" ? "&ahead=1" : picking ? `&${mode}` : ""}`);
  const st = r.stats;
  if (!r.cards.length && r.picked) { // (a chosen set with nothing in it: say so, with the way to the day's own reviews)
    studyKind("browse");
    view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow">
      <div class="page-head"><div><h1>Review</h1></div></div>
      <section class="card"><div class="empty-state compact">${icon("check")}<h2>No cards in this set</h2>
        <p class="muted">The set: ${esc(r.picked.label)}. A card answered today waits a day before it is asked early.</p>
        <div class="row-gap"><a class="btn primary" href="#/de/review">Today's reviews</a></div></div></section></div></div>`;
    context(null, st);
    return {};
  }
  if (!r.cards.length) {
    studyKind("browse"); // (nothing to answer: looking at the stats isn't reviewing)
    const ahead = aheadOffer(st);
    view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow">
      <div class="page-head"><div><h1>Review</h1></div></div>
      <section class="card"><div class="empty-state compact">${icon("check")}<h2>${st.waiting ? "Done for today" : "Nothing due right now"}</h2>
        <p class="muted">${st.total ? `${st.tomorrow} card${st.tomorrow === 1 ? "" : "s"} for the next 24 hours.` : "Words you learn come back here."}</p>
        <div class="row-gap">${st.total ? `<a class="btn primary" href="#/de">Back to today</a>` : `<a class="btn primary" href="#/de/unit/a1-01/words">Learn your first words</a>`}${st.waiting ? moreBtn(st.waiting) : ahead ? aheadBtn(ahead) : ""}</div>
        ${ahead ? AHEAD_NOTE : ""}</div></section>
      <div id="editor-box"></div>
      <div id="stats-box">${statsCard(st)}</div>
      <div id="browse"></div>
    </div></div>`;
    // New cards ready (the editor, the tidy-up, or a Bring back or Undo below): the signal with Review now, as fresh as
    // the queue is.
    const refresh = async () => {
      const fresh = await de(`review?limit=${SESSION}`).catch(() => null);
      if (!fresh) return;
      editorBox($("#editor-box"), fresh.editor);
      $("#ready")?.remove();
      if (fresh.cards.length)
        $("#editor-box").insertAdjacentHTML("afterbegin", `<div class="editor-signal ready" id="ready">${ICONS.check}${fresh.cards.length} card${fresh.cards.length > 1 ? "s" : ""} ready
          <button class="btn small primary" onclick="location.hash='#/de/review'; dispatchEvent(new HashChangeEvent('hashchange'))">Review now</button></div>`);
    };
    browse($("#browse"), null, false, refresh);
    wireMore(view);
    editorBox($("#editor-box"), r.editor);
    const off = onServer(async (type, data) => {
      if (type !== "de.cards" || data.profile !== profileId()) return;
      refresh();
    });
    context(null, st);
    return { unmount: off };
  }
  const queue = [...r.cards];
  const capped = r.picked ? `${r.picked.label[0].toUpperCase()}${r.picked.label.slice(1)}${r.picked.of > r.cards.length ? ` (${r.cards.length} of ${r.picked.of})` : ""} · `
    : r.ahead ? "Ahead · " : r.cards.length < st.due ? `${r.cards.length} of ${st.due} today · ` : ""; // a session takes at most 60
  let i = 0, done = 0, right = 0, latest = st;
  const from = activeSecs(); // (the sitting's active time, for Tandem's report)
  const wasDue = new Map(r.cards.map((c) => [c.id, c.due])), nowDue = new Map(); // (ahead: which cards went later)
  const voice = await answerVoice();
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow">
    <div class="page-head"><div><h1>Review</h1><p class="sub" id="rv-count"></p></div>
      <div class="row-gap"><a class="btn" href="#/de/review/cards" title="All your cards, the ones set aside and the ones waiting to start">Cards</a><a class="btn" href="#/de">Stop</a></div></div>
    <div id="editor-box"></div>
    <div id="card-host"></div>
  </div></div>`;
  const host = $("#card-host");
  wireSeeChips(host, () => $("[data-g].primary", host)); // after a card, Enter grades as before
  const paintCount = () => {
    $("#rv-count").textContent = `${capped}${done} done · ${queue.length - i} to go`;
  };
  const next = () => {
    paintCount();
    const c = queue[i];
    if (!c) return finish();
    showCard(host, c, voice, r.explainers?.[c.id], async (grade, how) => {
      let res;
      try { res = await de("review", { id: c.id, grade, ...how }); } // (how: the answer's time and typed or spoken, for the log)
      catch (err) { // parked while this page was open (a later level's card), or out of Review by a background change: not graded, out of this session
        if (err.status !== 409) throw err;
        for (let k = queue.length - 1; k > i; k--) if (queue[k].id === c.id) queue.splice(k, 1);
        spellSet(c.id, null);
        i++;
        toast(err.data?.parked ? "That card waits for a later level now: it's out of your reviews" : "That card has left your reviews since this page opened: Cards shows what changed");
        return next();
      }
      // A word that just left Review as known for good: the answer said so when it could (retire_on), else a toast
      if (res.retired && !c.retire_on?.includes(grade)) toast("Known for good: it leaves Review and still counts as known");
      latest = res.stats;
      nowDue.set(c.id, res.card.due);
      done++; if (grade > 1) right++;
      i++;
      if (res.set_aside) { // forgotten once too often: out of the queue, and where to look instead
        for (let k = queue.length - 1; k >= i; k--) if (queue[k].id === c.id) queue.splice(k, 1);
        return asideCard(host, res.card, { ...res.set_aside, explainers: res.set_aside.explainers?.length ? res.set_aside.explainers : r.explainers?.[c.id] }, (back) => {
          if (back) { queue.push({ ...res.card, suspended: false }); toast("Back in your reviews"); }
          next();
        });
      }
      if (res.card.state === "learning" && res.card.due - Date.now() / 1000 < 15 * 60) queue.push(res.card); // again this session
      next();
    }, async () => {
      await de("cards/delete", { id: c.id });
      for (let k = queue.length - 1; k > i; k--) if (queue[k].id === c.id) queue.splice(k, 1); // (a repeat of it later on)
      i++;
      toast("Card discarded");
      next();
    });
    context(c, latest); // (the counts as they are now, not as the page opened)
  };
  const finish = () => {
    // (Tandem: the sitting reached its end, which the learner's Submit tells the teacher, offered under its buttons)
    sittingDone({ what: "review", n: done, wrong: done - right, secs: activeSecs() - from, href: picking ? `#/de/review?${mode}` : "#/de/review" });
    studyKind("browse"); // (the summary: the reviewing is over)
    refreshBadges();
    context(null, latest);
    const ahead = aheadOffer(latest);
    const later = [...nowDue].filter(([id, due]) => due > (wasDue.get(id) || 0)).length; // (the 24-hour count is capped: it may not move)
    const outlook = r.ahead || r.picked ? `${later} card${later === 1 ? "" : "s"} moved later.` : `Next 24 hours: ${latest.tomorrow}.`;
    host.innerHTML = `<section class="card check-result"><div class="big-score">${done}</div><h2>${endTitle(latest)}</h2>
      <p>${right} of ${done} right. ${outlook}</p><div class="row-gap"><a class="btn primary" href="#/de">Back to today</a>${endOffer(latest)}</div>${handInSpot({ below: true })}
      ${ahead ? AHEAD_NOTE : ""}</section>`;
    wireMore(host);
  };
  next();
  editorBox($("#editor-box"), r.editor);
  const off = onServer(async (type, data) => { // keep the signal current while you review
    if (type !== "de.cards" || data.profile !== profileId()) return;
    const ed = await de("editor").catch(() => null);
    if (ed) editorBox($("#editor-box"), ed);
  });
  return { unmount() { stopSpeaking(); dropKeys(); off(); voice.close(); } };
}

/** Answering out loud: offered once speech recognition is set up on this Mac (Speak page), as "Say it" (or Space, while the answer box is empty) on
    every card. One microphone for the session, opened on the first take.
    typing: the learner chose "Type instead" on a mistake from a conversation; failed: the microphone or Whisper can't
    be used right now. Either way those cards open with the answer box, as the others do. */
async function answerVoice() {
  const vs = await de("voice/status").catch(() => null);
  const can = !!vs && !["missing", "installing"].includes(vs.stt?.state);
  if (can) de("voice/warm", {}).catch(() => {}); // Whisper loads while the first card is read
  // A microphone already refused is known before the first card (where the browser says), not only once it's pressed.
  let refused = false;
  try { refused = can && (await navigator.permissions.query({ name: "microphone" })).state === "denied"; } catch {}
  let mic = null, opening = null;
  return {
    can, typing: false, failed: refused,
    async open() {
      if (mic?.ctx) return mic;
      opening ||= (async () => { const m = new Mic({}); await m.open(); mic = m; return m; })().finally(() => (opening = null));
      return opening;
    },
    cancel() { mic?.cancelRecording(); },
    stop() { mic?.stopRecording(); },
    close() { mic?.cancelRecording(); mic?.close(); mic = null; },
  };
}

/** How Whisper should hear an answer. A sentence (a mistake, a phrase): its learner-German prompt, which keeps a wrong
    ending or article as it was said. One word or a gap's few words: plain, which doesn't turn them into a sentence;
    a word card's noun or verb is given as context so a rare word is spelled right, but never its article, which is
    what's being asked. */
function hearOpts(c, ex, answer, ask) {
  if (ex?.task === "gap") return { plain: true };
  if (ask) return { plain: true, context: ask.a }; // (a word inside a sentence: the word in the form the sentence needs)
  if (c.kind === "word") return { plain: true, context: answer.replace(/^(der|die|das)\s+/i, "") };
  return {};
}

// A card last answered wrong in the spelling of some words alone: {a: the answer, idx: which of its words}. The next
// time it comes, only those words are asked. Kept on this Mac, so it holds when the card returns in a later session.
const spellFor = (id) => store.get(ownKey("spell"), {})[id] || null;
const spellSet = (id, s) => { const all = store.get(ownKey("spell"), {}); if (s) all[id] = { a: s.answer, idx: s.idx }; else delete all[id]; store.set(ownKey("spell"), all); };
/** The words among ws that are German as they stand: not misspellings then. Only the dictionary can say, so without it
    (null) nothing counts as a spelling mistake: a real word in the wrong form must not pass for one. */
const realWords = (ws) => Promise.race([de("dict/known?w=" + encodeURIComponent(ws.join(","))).then((d) => d.known ?? null),
  new Promise((done) => setTimeout(() => done(null), 3000))]).catch(() => null); // null: no dictionary, or no answer from it

// Why a word that had left Review is back in it (deutsch.py _return: returned.where, else returned.why), on its face; a
// mistake card known for good is back when it was made again (_mistake_again: where it was).
const RETURNED_WHERE = { check: "missed in a unit Check", level: "missed in a level test", vocab: "missed in Vocabulary", words: "missed in a Words session",
  lookup: "you looked it up in a text", added: "you added it again", writing: "your writing feedback named it", speaking: "a conversation's feedback named it",
  host: "the phrase card that practised it was missed", gone: "the phrase card that practised it left Review", without: "the phrase card that practised it was answered without it",
  cards: "you brought it back", undo: "you brought it back" };
const RETURNED_WHY = { missed: "you missed it outside Review", check: "worth asking again", asked: "you brought it back", host: "the phrase card that practised it left Review" };
const returnedText = (r, c) => c?.kind === "mistake" ? `you made it again${{ writing: " in your writing", speaking: " in a conversation" }[r?.where] || ""}`
  : RETURNED_WHERE[r?.where] || RETURNED_WHY[r?.why] || "";

/** A word asked inside a sentence, answered with what isn't the gap's form: the word with its article ("der Tisch" where
    the gap wants "Tisch", as the word's own card trained), or the right word in another form. Both are right: the word was
    recalled. The article is a slip (only a note); another form says what the sentence needs and is Good, not Hard
    (critic, problem 4: a form the course teaches later must not grade the word lower than asking it alone). -> a check()
    result, or null when it is another word. */
function sentenceForm(given, ask, c) {
  const g = given.trim(), bare = g.replace(/^(der|die|das|den|dem|des)\s+(?=\S+$)/i, "");
  // What check() found is kept: a word written with ae/oe/ue/ss is Hard wherever it is (its note, not a slip), so the
  // right form spelled that way is never graded below another form spelled that way.
  const spelled = (r) => (r.note && !r.slip ? `${r.note} · ` : "");
  if (bare !== g) { const r = check(bare, [ask.a]); if (r.ok) return { ...r, note: `${spelled(r)}Only the word goes in the gap, without its article.`, slip: !spelled(r) }; }
  const other = check(bare, [...(ask.forms || []), ...answersFor(c.de)]);
  return other.ok ? { ok: true, form: true, slip: !spelled(other), note: `${spelled(other)}Right word. Here it needs: <b class="de-text">${esc(ask.a)}</b>` } : null;
}

/** A word asked inside a sentence, answered with another course word for the same English ("lebe" where wohnen is
    asked: both are "to live"): -> {h: that word, same: true when what was typed is that word as it is written} when
    what was typed is one of its forms (the server's ask.others, sentences.others_for), else null. Not a mistake: the
    page asks again, as Vocabulary does. Case, an article in front and ae/oe/ue/ss aside. */
function otherWord(given, ask) {
  const fold = (x) => x.toLowerCase().replace(/ä/g, "ae").replace(/ö/g, "oe").replace(/ü/g, "ue").replace(/ß/g, "ss");
  const noArt = (x) => x.trim().replace(/^(der|die|das|den|dem|des)\s+(?=\S+$)/i, "");
  const t = fold(noArt(given));
  if (!t || /\s/.test(t)) return null;
  const o = (ask.others || []).find((x) => (x.f || []).some((f) => fold(f) === t));
  return o ? { h: o.h, ...(fold(noArt(o.h)) === t ? { same: true } : {}) } : null;
}

/** The grade an answer suggests: wrong is Again; a spelling note (ae/oe/ue/ss, not a slip of capitals or punctuation) or
    a slow answer is Hard; quick, whole and the very form asked is Easy; else Good. */
function suggestGrade(r, { ms, slow, quick, blanks }) {
  return !r.ok ? 1 : (r.note && !r.slip) || ms > slow ? 2 : ms < quick && !blanks && !r.form ? 4 : 3;
}

let onCard = null; // the card on screen: typed() (what's in its box), aloud() (it asks to be said, the box folded away), checked (once they've answered)
const TASK = { translate: "Say it in German", gap: "Fill the gap", fix: "Correct this sentence" };
const fromWhere = (src) => (/^speaking/.test(src || "") ? "from a conversation" : /^writing/.test(src || "") ? "from your writing" : /^sheet /.test(src || "") ? "from cheat-sheet practice" : "");

function showCard(host, c, voice, explain, onGrade, onDiscard) {
  const t0 = Date.now();
  const kind = c.kind;
  // A mistake the card editor has rewritten: a situation, a task, and every accepted answer (checked like an exercise).
  const ex = (kind === "mistake" || kind === "phrase") && c.curated && c.prompt && c.answers?.length ? c : null;
  const fill = (a) => ex.prompt.replace(/_{3,}/, a);
  const accepted = ex ? (ex.task === "gap" ? [...ex.answers, ...ex.answers.map(fill)] : ex.answers) : null;
  let answer = ex ? (ex.task === "gap" ? fill(ex.answers[0]) : ex.answers[0]) : kind === "word" ? c.de : c.back || c.de;
  const whole = ex ? (ex.task === "gap" ? ex.answers.map(fill) : ex.answers) : kind === "word" ? answersFor(answer) : [answer]; // every answer, written out
  // Only the spelling was off last time: the answer stands there, with the misspelled words to fill in.
  const saved = c.reps || c.lapses || c.state === "learning" ? spellFor(c.id) : null; // (never one left by a deleted card of this id)
  const words = saved && whole.includes(saved.a) ? answerWords(saved.a) : null;
  const blanks = words && saved.idx.length && saved.idx.every((i) => words[i]?.word) ? saved.idx : null;
  if (blanks) answer = saved.a; // the sentence on screen is the one checked, shown and spoken
  // A word known (stable 3+ weeks), of a level behind the learner's, asked inside a sentence of a later level this time (deutsch.py
  // _served, sentences.py): the gap takes the word in the form the sentence needs. Same card, same grades. The
    // spelling-only retry wins: it is about the word's own spelling. The English is the server's (ask.we, sentences.prompt_en):
  // a note in brackets that names the very form asked goes ("to work (du arbeitest, er arbeitet)"), the others stay ("to
  // live (reside)": they tell the word from another with the same English).
  const ask = kind === "word" && c.ask?.de && c.ask?.a && !blanks ? c.ask : null;
  const fillS = (a) => ask.de.replace(/_{3,}/, a);
  if (ask) answer = fillS(ask.a); // (what's shown, spoken and diffed after the answer: the whole sentence)
  // A mistake made in a conversation is answered as it was made: aloud. The answer box is folded behind "Type instead"
  // (chosen once, it stays for the session) and is there at once when the microphone can't be used. The blanks stay
  // typed: they're about spelling.
  const sayFirst = kind === "mistake" && /^speaking/.test(c.src || "") && voice.can && !voice.typing && !voice.failed && !blanks;
  const SAY_TITLE = "Say the answer: press Space while the box is empty";
  const prompt = ex ? `${ex.situation ? `<div class="mk-situation">${icon("users")}<span>${esc(ex.situation)}</span></div>` : ""}
      <div class="eyebrow">${TASK[ex.task] || TASK.fix}</div>
      ${ex.task === "translate" ? `<div class="learn-en big">${esc(ex.prompt)}</div>`
        : ex.task === "gap" ? blanks ? "" : `<div class="mk-gap de-text">${esc(ex.prompt).replace(/_{3,}/, '<span class="mk-blank">?</span>')}</div>`
        : `<div class="mistake-front de-text">${esc(ex.prompt)}</div>`}`
    : ask ? `<div class="learn-en big">${esc(ask.we || c.en)}</div><div class="muted small">in this sentence, in the form it needs</div>
      <div class="mk-gap de-text" id="sent-gap">${esc(ask.de).replace(/_{3,}/, '<span class="mk-blank">?</span>')}</div>${ask.en ? `<div class="muted small rv-sent-en">${esc(ask.en)}</div>` : ""}`
    : kind === "word" ? `<div class="learn-en big">${esc(c.en)}</div>${c.pos === "noun" ? `<div class="muted small">noun: with der, die or das</div>` : c.pos ? `<div class="muted small">${esc(c.pos)}</div>` : ""}`
    : kind === "mistake" ? `<div class="eyebrow">You said this. Say it correctly:</div><div class="mistake-front de-text">${esc(c.front)}</div>${c.topic ? `<span class="chip">${esc(c.topic)}</span>` : ""}`
    : `<div class="learn-en big">${esc(c.front || c.en)}</div><div class="muted small">a phrase, in German</div>`;
  host.innerHTML = `<section class="card learn-card rv-card">
    <div class="learn-top"><span class="eyebrow">${{ word: "Word", mistake: "Your mistake", phrase: "Phrase" }[kind] || "Card"}${ask ? " · in a sentence" : ""}${ex && fromWhere(c.src) ? ` · ${fromWhere(c.src)}` : ""}</span>${ex?.topic ? `<span class="chip">${esc(ex.topic)}</span>` : ""}${c.level ? `<span class="level-badge lv-${esc(c.level)}">${esc(c.level)}</span>` : ""}${c.state === "learning" ? `<span class="chip">learning</span>` : ""}<button class="icon-btn rv-discard" id="discard" type="button" title="Discard this card" aria-label="Discard this card">${ICONS.trash}</button></div>
    ${prompt}
    ${c.returned && returnedText(c.returned, c) ? `<div class="small rv-returned">Back in Review: ${esc(returnedText(c.returned, c))}.${c.retire_on?.length ? " Your answer here decides whether it leaves again." : ""}</div>` : ""}
    ${blanks ? `<div class="muted small">Only the spelling was off last time: fill in ${blanks.length > 1 ? "those words" : "that word"}.</div>
    <div class="rv-fill de-text">${words.map((w, i) => (blanks.includes(i) ? `<span class="rv-fill-w">${esc(w.pre)}<input class="free-in rv-fill-in" autocomplete="off" autocapitalize="off" spellcheck="false" aria-label="The missing word" style="width:${Math.max(6, w.word.length + 3)}ch">${esc(w.post)}</span>` : esc(w.pre + w.word + w.post))).join(" ")}</div>` : ""}
    <div class="recall-row${sayFirst ? " rv-say-first" : ""}"${blanks ? " hidden" : ""}>${blanks ? "" : `<textarea ${GROW()} id="ans" placeholder="${ex?.task === "gap" ? "The missing word(s)…" : ask ? "The missing word…" : "Auf Deutsch…"}"${sayFirst ? " hidden" : ""}></textarea>`}
      ${voice.can && !blanks ? `<button class="btn rec${sayFirst ? " primary" : ""}" id="say" type="button" title="${sayFirst ? "Say the answer: Space starts and stops the microphone" : SAY_TITLE}">${ICONS.mic}Say it<span class="kbd">Space</span></button>` : ""}
      ${sayFirst && ex?.task === "gap" ? `<span class="muted small" id="say-hint">Say the whole sentence, or only the missing words.</span>` : ""}</div>
    <div class="rv-heard muted small" id="heard"></div>
    <div class="row-gap"><button class="btn primary" id="show"${sayFirst ? " hidden" : ""}>Check</button><button class="btn" id="dunno">I don't know</button>${sayFirst ? `<button class="btn ghost" id="type-instead" type="button">Type instead</button>` : ""}</div>
    <div id="back"></div></section>`;
  const ins = blanks ? $$(".rv-fill-in", host) : [$("#ans", host)], inp = ins[0];
  // What's typed: the answer box, or the sentence with the filled-in words in their places ("" while none is filled).
  const typed = () => (!blanks ? inp.value : !ins.some((x) => x.value.trim()) ? ""
    : words.map((w, i) => { const k = blanks.indexOf(i); return k < 0 ? w.pre + w.word + w.post : ins[k].value.trim() && w.pre + ins[k].value.trim() + w.post; }).filter(Boolean).join(" "));
  let revealed = false, how = {}, spell = null; // spell: this wrong answer read as spelling only (a promise), for next time
  // Saying it: one take, written down by Whisper, then checked as if typed. Typing meanwhile cancels the take.
  const sayB = $("#say", host), heard = $("#heard", host);
  let rec = false, hearMs = 0; // (time spent transcribing isn't the learner's: it's left out of the answer time)
  let folded = sayFirst, dropTake = false; // folded: the answer box is out of sight; dropTake: a take still being written down when they chose to type
  const toAnswer = () => (folded ? sayB : inp).focus(); // (on the microphone button, Space and Enter start the take by themselves)
  // The answer box back in view, the card as any other: they asked for it, or the microphone can't be used.
  const unfold = () => {
    if (!folded || revealed || graded) return;
    folded = false;
    $("#type-instead", host).remove(); $("#say-hint", host)?.remove();
    $(".recall-row", host).classList.remove("rv-say-first");
    sayB.classList.remove("primary"); sayB.title = SAY_TITLE;
    inp.hidden = false; $("#show", host).hidden = false;
    inp.focus();
    pageContext.changed();
  };
  const idleSay = (label = "Say it") => { rec = false; if (!sayB) return; sayB.classList.remove("live"); sayB.disabled = false; sayB.innerHTML = `${ICONS.mic}${label}<span class="kbd">Space</span>`; };
  const cancelSay = () => { if (!rec) return; rec = false; voice.cancel(); idleSay(); heard.textContent = ""; };
  const listen = async () => {
    if (!sayB || revealed || graded) return;
    if (rec) return voice.stop();
    stopSpeaking();
    rec = true;
    let m;
    try { m = await voice.open(); } catch (e) {
      idleSay();
      voice.failed = true; // (the next mistakes from a conversation open with the box)
      if (!folded) return toast("The microphone isn't available: " + e.message);
      unfold(); // no wall: the box is there to type in
      heard.textContent = "The microphone isn't available. Type it instead.";
      return;
    }
    if (!rec || revealed || graded) return;
    m.opts.onLevel = (v) => rec && sayB.style.setProperty("--lvl", v.toFixed(2));
    sayB.classList.add("live"); sayB.innerHTML = `<span class="rec-dot"></span>Stop<span class="kbd">Space</span>`;
    // A sentence is put together while it's said: a pause to think of the next word mustn't end it (2 s does; a word
    // alone is done sooner). Stop ends it at once. The time allowed grows with the sentence, with room to think first.
    const nWords = answer.trim().split(/\s+/).length;
    heard.textContent = nWords > 1 ? "Listening… take your time: a 2-second pause ends it, or press Stop" : "Listening… say the answer";
    const got = await m.record({ silenceMs: nWords > 1 ? 2000 : 1200, maxSecs: Math.min(45, Math.max(15, 10 + 2 * nWords)) });
    if (!rec) return; // cancelled: typed, switched to Type, or the card went
    rec = false;
    if (!got) { idleSay("Try again"); heard.textContent = "Didn't hear you: speak a little louder or closer."; return; }
    sayB.classList.remove("live"); sayB.disabled = true; sayB.innerHTML = `<span class="spark spin">${ICONS.spark}</span>Listening back…`;
    heard.textContent = "";
    const t = Date.now();
    dropTake = false;
    try {
      const { text } = await hear(got.pcm, "de", hearOpts(c, ex, answer, ask));
      hearMs += Date.now() - t;
      voice.failed = false; // (a take went through: the microphone and Whisper work, or work again)
      if (revealed || graded) return;
      if (dropTake) return idleSay(); // they're typing now: what was heard mustn't land on it
      if (!text.trim()) { idleSay("Try again"); heard.textContent = "Didn't catch a word. Try again?"; return; }
      inp.value = text.trim(); grow(inp);
      reveal(text.trim(), true);
    } catch (e) {
      idleSay();
      heard.innerHTML = `${esc(e.message)}${/set up/i.test(e.message) ? ` <a href="#/de/speak">Set up voice</a>` : ""}`;
      if (/set up/i.test(e.message)) voice.failed = true; // (Whisper is gone: as with the microphone)
      unfold(); // (it couldn't be heard: the box is there to type in)
    }
  };
  onCard = { typed: blanks ? () => ins.map((x) => x.value.trim()).filter(Boolean).join(", ") : typed, checked: null, aloud: () => folded, ask,
    shown: blanks ? words.map((w, i) => w.pre + (blanks.includes(i) ? "___" : w.word) + w.post).join(" ") : "" };
  const reveal = (given, spoken = false) => {
    if (revealed) return;
    // Another course word for the same English typed into a sentence's gap ("lebe" where wohnen is asked): right German,
    // just not this card's word. Nothing is graded: it asks again, saying which word it is after (as Vocabulary does).
    const other = ask && given && !check(given, [ask.a, answer]).ok && !sentenceForm(given, ask, c) ? otherWord(given, ask) : null;
    if (other) {
      if (spoken) idleSay();
      // (one element: #heard is a flex row, made for the microphone's icon, and would set each piece in its own column)
      heard.innerHTML = `<span>${other.same ? `<span class="de-text">${esc(other.h)}</span> means this too` : `<span class="de-text">${esc(given.trim())}</span> is <span class="de-text">${esc(other.h)}</span>, which means this too`}, but this sentence is after another word, starting with <b class="de-text">${esc(ask.a.slice(0, 1))}</b>. Try again, or press I don't know to see it.</span>`;
      inp.focus({ preventScroll: true }); inp.select();
      pageContext.changed();
      return;
    }
    revealed = true;
    cancelSay();
    sayB?.remove();
    if (folded) { // answered aloud (or not at all): the box comes back only to show what was heard, as on any card
      folded = false;
      $("#type-instead", host).remove(); $("#say-hint", host)?.remove();
      if (given) inp.hidden = false; else $(".recall-row", host).hidden = true;
    }
    ins.forEach((x) => (x.disabled = true));
    $("#show", host).remove(); $("#dunno", host).remove();
    const ms = Date.now() - t0 - hearMs;
    how = { ms, mode: spoken ? "voice" : "type", ...(given ? { given: given.slice(0, 120) } : {}), // (given: what Tandem's teacher looks up for a card answered Again)
      ...(ask ? { as: "sentence", sent: ask.k } : {}) }; // (which sentence: reviews.jsonl, and never the answer that retires a word)
    let r = given ? check(given, ex ? accepted : ask ? [ask.a, answer] : kind === "word" ? answersFor(answer) : [answer]) : { ok: false };
    if (ask && given && !r.ok) r = sentenceForm(given, ask, c) || r;
    if (blanks) { // each filled word against its own
      const rs = ins.map((x, k) => check(x.value, [words[blanks[k]].word]));
      ins.forEach((x, k) => x.classList.add(rs[k].ok ? "right" : "wrong"));
      const noted = rs.filter((x) => x.ok && x.note);
      r = { ok: rs.every((x) => x.ok), note: noted[0]?.note || "", slip: noted.length > 0 && noted.every((x) => x.slip) };
    } else if (!r.ok && given && !spoken && !ask) { // (a spoken answer's spelling is Whisper's; a sentence's form is not the word's spelling)
      const s = spellingOnly(ex?.task === "gap" ? [given, fill(given.trim())] : [given], whole);
      if (s) spell = realWords(s.given).then((real) => (real && !real.length ? s : null)); // a real word instead is another mistake
    }
    if (spoken && r.ok) { r.note = ""; r.slip = false; } // capitals, punctuation and ae/oe/ue are Whisper's writing, not the learner's
    // A gap answered right with another of its accepted answers (one a merge brought, "angeschaut" for "gesehen"): the
    // sentence shown is the one they wrote, not a different word under "Richtig!".
    if (ex?.task === "gap" && !blanks && r.ok && r.closest) answer = ex.answers.includes(r.closest) ? fill(r.closest) : r.closest;
    heard.innerHTML = spoken ? `${ICONS.mic} You said it${r.ok ? "" : ": what was heard, against the answer"}` : "";
    // Words and curated mistakes are graded by the result; other sentences are compared and you grade yourself.
    const auto = kind === "word" || !!ex;
    onCard.checked = { given, spoken, ok: r.ok, answer, also: ex && ex.task !== "gap" ? ex.answers.filter((a) => a !== answer).slice(0, 3) : [], why: c.why,
      ...(r.form ? { form: `the right word in another form (it needed ${ask.a}): counted right` } : {}) };
    pageContext.changed();
    // Slow is Hard, and a learning card graded Hard comes round again: so a long sentence gets the time it takes to type.
    // (said aloud: quicker per letter, plus the pause that ended the take)
    const slow = 25000 + (blanks ? 0 : spoken ? 2000 + 300 * Math.max(0, answer.length - 15) : 1000 * Math.max(0, answer.length - 15));
    // Easy: fast. Inside a sentence the sentence is read first: 5 s and 0.15 s a character of it, a learner's reading
    // speed (critic, problem 4: 0.05 s would grade the same knowledge lower than the word asked alone).
    const quick = ask ? 5000 + 150 * answer.length : 5000;
    const suggested = suggestGrade(r, { ms, slow, quick, blanks }); // (capitals/punctuation only warn)
    // This answer makes the word known for good (the server's retire_on: the grades that would): said here, with the
    // choice to keep it in Review (how.keep, POST review). No answer count is named: the rule is the next gap.
    const retiring = kind === "word" && (c.retire_on || []).includes(suggested);
    $("#back", host).innerHTML = `<div class="rv-back">
      ${r.ok ? `<div class="rv-ok"><span class="ok-text">${ICONS.check} Richtig!</span>${r.note ? `<span class="small ${r.slip ? "slip-note" : "muted"}">${r.slip ? ICONS.alert : ""}${r.note}</span>` : ""}</div>` : given ? `<div class="small">${diffWords(ex?.task === "gap" && !/\s/.test(given.trim()) ? fill(given.trim()) : ask && !/\s/.test(given.trim()) ? fillS(given.trim()) : given, answer)}</div>` : ""}
      ${retiring ? `<div class="rv-retire small" id="retire-note"><span>${c.returned // (back after a miss elsewhere, which isn't a lapse: "never forgotten" would read oddly to them)
        ? "Right. Its next review would be 100 days or more away again, so it leaves Review once more as known for good."
        : "Right again. You have never forgotten this word and its next review would be 100 days or more away, so it leaves Review as known for good."}</span></div>` : ""}
      ${ask ? "" : `<div class="learn-de">${sayBtn(answer)}<span class="de-text">${esc(answer)}</span></div>`}
      ${ask ? `<div class="learn-de rv-word">${sayBtn(c.de)}<span class="de-text">${esc(c.de)}</span></div>` : ""}
      ${c.plural && c.plural !== "–" ? `<div class="muted">Plural: <span class="de-text">${esc(c.plural)}</span></div>` : ""}
      ${c.forms ? `<div class="muted small">${esc(c.forms)}</div>` : ""}
      ${ex && ex.answers.length > 1 && ex.task !== "gap" ? `<div class="muted small">Also right: ${ex.answers.filter((a) => a !== answer).slice(0, 3).map((a) => `<span class="de-text">${esc(a)}</span>`).join(" · ")}</div>` : ""}
      ${c.why ? `<div class="mk-why small">${esc(c.why)}</div>` : ""}
      <div class="muted small" id="spell-note" hidden></div>
      ${r.ok ? "" : seeChips(explain)}
      ${ex && !r.ok && given && !blanks ? `<button class="btn small ghost" id="judge">${ICONS.spark}I think mine is right too</button>` : ""}
      ${c.ex && !ask ? `<div class="learn-ex">${sayBtn(c.ex)}<span><span class="de-text">${esc(c.ex)}</span>${c.ex_en ? `<br><span class="muted small">${esc(c.ex_en)}</span>` : ""}</span></div>` : ""}
      ${ask ? `<div class="rv-sent-act">${ask.gen ? `<span class="muted small">Sentence written by Claude</span>` : ""}<span class="muted small" id="sent-note"></span><button class="btn small ghost" id="bad-sent" type="button" title="It won't be used for this word again; your answer counts as it is">Not a good sentence</button></div>` : ""}
      </div>
      <div class="grade-row">${auto ? `<button class="btn primary" data-g="${suggested}">${suggested === 1 ? "Again" : "Next"} ${ICONS.arrowRight}</button>${retiring ? `<button class="btn ghost" id="keep-it" type="button" title="It stays in your reviews, and won't leave by this rule again">Keep it in my reviews</button>` : ""}${!r.ok && given ? `<button class="btn ghost" data-g="3" data-override="1">${spoken ? "It misheard me" : "I was right (typo)"}</button>` : ""}`
        : GRADES.map(([g, l]) => `<button class="btn ${g === suggested ? "primary" : ""}" data-g="${g}">${l}<span class="kbd">${g}</span></button>`).join("")}</div>`;
    // (override: the learner overruled an answer the page marked wrong; graded Good, but it can't make a word known for good)
    $$("[data-g]", host).forEach((b) => b.onclick = () => { if (b.dataset.override) how.override = true; grade(+b.dataset.g); });
    // A sentence card: the gap of the sentence on screen filled with the form it needed, with its Say button (no second
    // copy of the sentence below, nor the word's own example: the answer stays short beside the Tandem chat)
    if (ask) $("#sent-gap", host).innerHTML = `${sayBtn(answer)}${esc(ask.de).replace(/_{3,}/, `<b class="mk-fill">${esc(ask.a)}</b>`)}`;
    // (Keep sits right after Next in the grade row: one Tab from where the focus lands)
    $("#keep-it", host)?.addEventListener("click", (e) => {
      how.keep = true;
      $("#retire-note", host).innerHTML = `<span>It stays in your reviews, and won't leave by this rule again.</span>`;
      e.currentTarget.remove();
      host.querySelector("[data-g].primary")?.focus({ preventScroll: true });
    });
    // "Not a good sentence", and "Use it again" while the card is up (a misclick is never for good). The grade stays.
    $("#bad-sent", host)?.addEventListener("click", async (e) => {
      const b = e.currentTarget, off = b.dataset.off !== "1";
      b.disabled = true;
      try { await de("cards/sentence", { id: c.id, k: ask.k, off }); } catch (err) { b.disabled = false; return toast(err.message); }
      b.disabled = false;
      b.focus({ preventScroll: true }); // (disabled during the request, the button lost the focus: Enter goes on from here)
      b.dataset.off = off ? "1" : "";
      b.textContent = off ? "Use it again" : "Not a good sentence";
      b.title = off ? "This sentence won't be used for this word again: use it after all" : "It won't be used for this word again; your answer counts as it is";
      const note = $("#sent-note", host);
      if (note) note.textContent = off ? "That sentence won't be used again." : "";
      toast(off ? "That sentence won't be used again" : "That sentence is back in this word's turns");
    });
    $("#judge", host)?.addEventListener("click", async (e) => {
      const b = e.currentTarget;
      b.disabled = true; b.innerHTML = `<span class="spark spin">${ICONS.spark}</span>Asking Claude…`;
      try {
        const j = await job("judge", { type: ex.task === "fix" ? "transform" : ex.task, prompt: ex.prompt, answers: accepted, answer: given });
        b.outerHTML = `<div class="judge ${j.correct ? "ok" : ""}">${j.correct ? `${ICONS.check} <b>Claude: that's right too.</b>` : "<b>Claude:</b>"} ${esc(j.explain)}</div>`;
        if (j.correct) { const p = host.querySelector("[data-g].primary"); p.dataset.g = "3"; p.innerHTML = `Next ${ICONS.arrowRight}`; p.focus({ preventScroll: true }); }
      } catch (err) { b.disabled = false; b.textContent = "Try asking again"; toast(err.message); }
    });
    // (no scroll: an answer taller than its panel, beside the tutor or Tandem, mustn't move the page by itself)
    host.querySelector("[data-g].primary")?.focus({ preventScroll: true });
    spell?.then((s) => {
      const note = $("#spell-note", host);
      if (!s || graded || !note) return;
      const ws = answerWords(s.answer);
      note.innerHTML = `Only the spelling was off: next time you fill in just ${s.idx.map((i) => `<b class="de-text">${esc(ws[i].word)}</b>`).join(", ")}.`;
      note.hidden = false;
    });
  };
  let graded = false; // one grade per card: a double click or a repeated Enter must not grade it twice
  const grade = async (g) => {
    if (graded) return;
    graded = true; $$("[data-g]", host).forEach((b) => (b.disabled = true)); dropKeys(); stopSpeaking();
    spellSet(c.id, g !== 1 ? null : blanks ? { answer: saved.a, idx: blanks } : await spell); // Again: the same words, or the ones just misspelled
    try { await onGrade(g, how); } catch (e) { spellSet(c.id, saved && { answer: saved.a, idx: saved.idx }); throw e; } // not graded: as it was
  };
  const keys = (e) => {
    if (!revealed) { // Space: start or end a take, from anywhere but a box with text in it (the empty answer box too: no answer starts with a space)
      const free = e.target === inp ? !inp.value : !e.target.closest("input, textarea, button, [contenteditable], .CodeMirror");
      if (e.key === " " && sayB && !e.repeat && !e.metaKey && !e.ctrlKey && !e.altKey && free && !$(".modal-back")) { e.preventDefault(); listen(); }
      return;
    }
    if ($(".modal-back")) return; // (not while an explainer is open over the card)
    if (/^[1-4]$/.test(e.key) && kind !== "word" && !ex && !e.target.closest("input, textarea, [contenteditable], .CodeMirror")) { e.preventDefault(); grade(+e.key); }
  };
  dropKeys();
  cardKeys = keys;
  document.addEventListener("keydown", keys);
  ins.forEach((x) => (x.onkeydown = (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    if (e.repeat) return;
    const empty = ins.find((y) => !y.value.trim()); // (several words: Enter goes on to the first one still empty)
    if (empty) empty.focus(); else reveal(typed());
  }));
  inp.addEventListener("input", cancelSay);
  sayB?.addEventListener("click", listen);
  // Type instead: for this card and the session's later ones. A take under way is dropped, like one typed over.
  $("#type-instead", host)?.addEventListener("click", () => { cancelSay(); dropTake = true; voice.typing = true; unfold(); });
  if (sayFirst) sayB.onkeydown = (e) => { if (e.repeat) e.preventDefault(); }; // Enter held from the last card's Next mustn't start a take
  $("#discard", host).onclick = async () => {
    cancelSay();
    if (graded || !await confirmDialog({ title: "Discard this card?", body: "It's removed from your reviews for good. A word only comes back if you learn it again.", ok: "Discard", danger: true })) return inp.disabled || toAnswer();
    graded = true;
    dropKeys(); stopSpeaking();
    try { await onDiscard(); spellSet(c.id, null); } catch (e) { graded = false; document.addEventListener("keydown", keys); cardKeys = keys; toast(e.message); }
  };
  $("#show", host).onclick = () => typed().trim() ? reveal(typed()) : inp.focus();
  $("#dunno", host).onclick = () => reveal("");
  if (mayFocus()) toAnswer(); // (not from the chat while the learner types to the teacher: R13)
}

/** Where a set-aside card's learner can look instead (deutsch.py leech_help): its explainers, its grammar points, the unit
    or pack a word came from. */
const helpLinks = (h) => [seeChips(h?.explainers), ...(h?.points || []).map((p) => `<a class="chip trip-go" href="${esc(p.href)}">${icon("book")}${esc(p.title)}</a>`),
  h?.word ? `<a class="chip trip-go" href="${esc(h.word.href)}">${icon("layers")}See it again in ${esc(h.word.label)}</a>` : ""].join("");

/** A card just set aside (forgotten again after three lapses): it leaves the queue, the learner sees why and where to look
    instead, and can keep it in their reviews after all. go(back): on to the next card, back if they kept it. */
function asideCard(host, c, help, go) {
  host.innerHTML = `<section class="card learn-card rv-card">
    <div class="learn-top"><span class="eyebrow">Set aside</span><span class="chip warn">forgotten ${c.lapses} times</span></div>
    <div class="${c.kind === "word" || c.task === "translate" || (c.kind === "phrase" && !c.prompt) ? "learn-en big" : "mistake-front de-text"}">${esc(c.kind === "word" ? c.en : c.prompt || c.front || c.en || "")}</div>
    <p class="muted">This one keeps slipping away, and going round again rarely fixes that, so it's out of your reviews for now.
      ${help.points?.length || help.explainers?.length ? "Look at the rule behind it first." : c.kind === "word" ? "Meet it again where you learnt it, with its example." : ""}
      You can bring it back from <a href="#/de/review/cards">your cards</a> whenever you like.</p>
    ${helpLinks(help) ? `<div class="aside-help">${helpLinks(help)}</div>` : ""}
    <div class="row-gap"><button class="btn primary" id="aside-next">Next ${ICONS.arrowRight}</button><button class="btn ghost" id="aside-keep">Keep it in my reviews</button></div></section>`;
  const next = $("#aside-next", host);
  next.focus();
  next.onclick = () => go(false);
  $("#aside-keep", host).onclick = async (e) => {
    e.currentTarget.disabled = true;
    try { await de("cards/suspend", { id: c.id, suspended: false }); go(true); } catch (err) { e.currentTarget.disabled = false; toast(err.message); }
  };
}

/** The card editor: Claude turns new mistakes into clear cards in the background; this says what it's doing and
    what it changed, each with Undo. */
function editorBox(host, editor) {
  if (!host) return;
  const e = editor || {};
  host.innerHTML = e.pending && e.running ? `<div class="editor-signal"><span class="spark spin">${ICONS.spark}</span>Claude is polishing ${e.pending} new card${e.pending > 1 ? "s" : ""}…</div>`
    : e.error && e.pending ? `<div class="editor-signal warn" title="${esc(e.error)}">${e.pending} new card${e.pending > 1 ? "s" : ""} couldn't be polished yet: shown as they are</div>` : "";
}

function statsCard(st, onCards = false) {
  // (known for good: words that left Review and still count as known. Nothing here promises a lighter day: FSRS
  // already asks such words rarely, so their leaving saves few reviews; the new words a day set the load.)
  // (and words practised inside a phrase card: they left the "Words in review" tile too, and say why)
  const out = [st.retired ? `${st.retired} word${st.retired === 1 ? " has" : "s have"} left Review as known for good.` : "",
    st.folded ? `${st.folded} word${st.folded === 1 ? " is" : "s are"} practised inside a phrase card: answering that card is answering ${st.folded === 1 ? "it" : "them"}.` : ""].filter(Boolean);
  const gone = out.length ? `<p class="muted small rv-gone-line">${out.join(" ")} They still count as known.${onCards ? "" : ` <a href="#/de/review/cards">See them in Cards</a>`}</p>` : "";
  return `<div class="stat-strip rv-stats">
      <div class="stat-tile"><div class="stat-label"><span>All cards</span></div><b>${st.total}</b></div>
      <div class="stat-tile" title="Word cards past their first steps, still asked in Review"><div class="stat-label"><span>Words in review</span></div><b>${st.in_review ?? st.known}</b></div>
      <div class="stat-tile" title="Word cards you'd still recall after 3 weeks, in Review or known for good: what counts as known"><div class="stat-label"><span>Known (3+ weeks)</span></div><b>${st.known}</b></div>
      <div class="stat-tile"><div class="stat-label"><span>Your mistakes</span></div><b>${st.mistakes}</b></div>
    </div>${gone}`;
}

/** Your cards, whatever is due: the ones set aside (Bring back), the ones waiting to start (Start now), all of them. */
export async function renderCards(view) {
  studyKind("browse"); // (looking through your cards isn't reviewing them)
  const data = await de("cards");
  view.innerHTML = `<div class="page scroll fade-top"><div class="page-inner narrow">
    <a class="back top" href="#/de/review">${ICONS.arrowLeft}Review</a>
    <div class="page-head"><div><h1>Cards</h1></div></div>
    <div id="stats-box" data-cards="1">${statsCard(data.stats, true)}</div>
    <div id="browse"></div>
  </div></div>`;
  browse($("#browse"), data, true);
  // (the card list, not a sitting: what's set aside, parked and waiting here is what the learner is looking at)
  // (read as the list stands: browse changes data.cards in place as they bring cards back, start or delete them)
  pageContext.set(() => {
    const aside = data.cards.filter((c) => c.leech && c.suspended), parked = {};
    data.cards.filter((c) => c.state === "parked" && !c.suspended).forEach((c) => { const L = c.parked_for || c.level || "?"; parked[L] = (parked[L] || 0) + 1; });
    const queued = data.cards.filter((c) => c.state === "queued").length;
    return { label: "Deutsch · Review · Cards", thread: deThread(),
      context: { page: "Deutsch hub: Review's card list (all their cards; not a sitting)", cards: `${data.cards.length} in all, ${data.stats.due} due now`,
        ...(aside.length ? { set_aside: aside.slice(0, 10).map((c) => `${c.de || c.back || c.front} (forgotten ${c.lapses} times)`).join("; ") + (aside.length > 10 ? ` +${aside.length - 10}` : "") } : {}),
        ...(Object.keys(parked).length ? { parked: Object.entries(parked).map(([L, n]) => `${L}: ${n}`).join(", ") } : {}),
        ...(queued ? { waiting_to_start: String(queued) } : {}),
        ...(data.stats.retired ? { known_for_good: `${data.stats.retired} words out of Review as known for good (never forgotten, next review 100 days or more away); still known and held` } : {}),
        ...(data.stats.folded ? { inside_phrase_cards: `${data.stats.folded} words out of Review because a phrase card practises them; still known and held` } : {}) },
      suggestions: chipsFor(null) };
  });
}

// What a change made without the learner did (editor.jsonl's action, deutsch.py editor_status), for "Changed in the background".
const CHANGE = { drop: () => "Dropped", merge: () => "Merged", keep: () => "Rewritten", fold: () => "Practised inside a phrase card",
  retired: (kind) => (kind === "word" ? "Known for good" : "Retired: right three times") };
const INTO = { fold: "in" }; // (the word between a change's card and the one it went into: "into" for a merge)
// The daily tidy-up's last day (deutsch.py upkeep_status, upkeep.py): what it did, or why it didn't finish.
const UPKEEP_DID = [["retired", "known for good"], ["folded", "practised inside a phrase card"], ["merged", "merged"], ["unfolded", "back from a phrase card that left Review"],
  ["sentences", "sentences written by Claude for words asked in sentences"]];
function upkeepLine(u) {
  if (!u) return "";
  const did = UPKEEP_DID.filter(([k]) => u[k]).map(([k, w]) => `${u[k]} ${w}`).join(", ") || "nothing to change";
  const more = u.error ? ` It couldn't ask Claude (${esc(u.error.slice(0, 120))}); it tries again tomorrow.`
    : !u.ts && u.stopped ? " It stopped when you came back and goes on the next time you're away." : "";
  return `<p class="muted small">Daily tidy-up, ${esc(fmtDate(new Date(u.day + "T12:00:00").getTime()))}: ${did}.${more}</p>`;
}

/** onChange: called after a Bring back or an Undo here (Review's empty page: its "ready" signal). */
async function browse(host, data, open = false, onChange = null) {
  let { cards, set_aside: help = {}, level: myLevel, editor, upkeep } = data || await de("cards");
  if (!cards.length) return;
  // Known for good: words that left Review and still count (deutsch.py kept_out), newest first; the first 100 here,
  // the rest found by searching All cards.
  const isGone = (c) => c.kind === "word" && c.suspended && !!c.retired;
  const goneFold = () => {
    const all = cards.filter(isGone).sort((a, b) => (b.retired || 0) - (a.retired || 0));
    if (!all.length) return "";
    const rows = all.slice(0, 100).map((c) => `<div class="word-row aside-row">
      ${sayBtn(c.de || "")}<span class="w-de de-text">${esc(c.de || "")}</span><span class="w-en muted">${esc(c.en || "")}</span>
      <span class="aside-act"><span class="muted small">since ${esc(fmtDate(c.retired * 1000))}</span>${backBtn(c)}</span></div>`).join("");
    return fold("Known for good", `<p class="muted small">Words you never forgot, whose next review was 100 days or more away. They have left Review and still count as known and as held in their units. One comes back by itself when you miss it in a Check, a level test or Vocabulary, or look it up in a text. Bring back puts it in today's reviews and keeps it there.</p>
      <div class="card-list">${rows}</div>${all.length > 100 ? `<p class="muted small">${all.length - 100} more: search for them under All cards.</p>` : ""}`, { meta: String(all.length) });
  };
  // Changed in the background: what the card editor, the retiring rule and the daily tidy-up changed, newest first, each
  // with Undo (cards/undo). The editor's rewrites of new cards are many and expected: shown on request.
  let rewrites = false;
  const changeRows = () => (editor?.recent || []).filter((e) => rewrites || e.action !== "keep").map((e) => `<div class="word-row change-row">
      <span class="w-de">${esc((CHANGE[e.action] || (() => e.action))(e.kind))}: <span class="de-text">${esc(e.label || e.id)}</span>${e.into_label ? ` <span class="muted">${INTO[e.action] || "into"}</span> <span class="de-text">${esc(e.into_label)}</span>` : ""}</span>
      <span class="w-en muted small">${esc(e.reason || "")}</span>
      <span class="change-act"><span class="muted small">${esc(fmtDate(e.ts * 1000))}</span>${e.back === "again" ? `<span class="muted small">left Review again since</span>` : e.back ? `<span class="muted small">back in your reviews</span>` : `<button class="btn small ghost" data-undo="${esc(e.change)}" title="${e.kind === "word" ? "Put it back as it was: its own next review, not due today" : "Put the card back as it was"}">Undo</button>`}</span></div>`).join("");
  const changesFold = () => {
    const all = editor?.recent || [], shown = all.filter((e) => e.action !== "keep").length, kept = all.length - shown;
    if (!all.length && !upkeep) return "";
    return fold("Changed in the background", `<p class="muted small">Changes made to your cards without you: words that left Review as known for good, what the card editor dropped, merged or retired, and what the daily tidy-up did while you were away (a word a phrase card already practises is asked inside it; two cards that are one exercise, answered by the same German sentence, become one). Undo puts a card back as it was, with what you've answered since: a word gets its own next review back, and isn't due today. Bring back, under Known for good or on the word's row in All cards, is different: the word is due today and stays in your reviews for good.</p>
      ${upkeepLine(upkeep)}<div class="card-list" id="change-list">${changeRows()}</div>${kept ? `<button class="btn small ghost" id="show-rewrites" type="button">${rewrites ? "Hide the rewrites" : `Show the editor's rewrites of new cards too (${kept})`}</button>` : ""}`, { meta: String(rewrites ? all.length : shown) });
  };
  // Parked: a later level's mistakes and phrases (deutsch.py GATED), one fold per level: Bring in now, or Discard.
  const isParked = (c) => c.state === "parked" && !c.suspended;
  const parkedFor = (L) => cards.filter((c) => isParked(c) && (c.parked_for || c.level) === L);
  const parkRows = (L) => parkedFor(L).map((c) => `<div class="word-row park-row">
      <span class="w-de de-text">${esc(c.de || c.back || (c.answers || [])[0] || "")}</span><span class="w-en muted">${esc(c.en || c.prompt || c.front || "")}</span>
      <span class="park-act">${c.topic ? `<span class="chip">${esc(c.topic)}</span>` : ""}<button class="btn small ghost" data-unpark="${esc(c.id)}" title="Into your reviews today">Bring in now</button>
        <button class="icon-btn" data-del="${esc(c.id)}" title="Discard this card" aria-label="Discard this card">${ICONS.trash}</button></span></div>`).join("");
  const parkFolds = () => LEVEL_ORDER.filter((L) => parkedFor(L).length).map((L) =>
    fold(`Parked for ${L}`, `<p class="muted small">Your mistakes and phrases about ${L} German. You're working at ${esc(myLevel || "A1")}, so they wait. They come into Review by themselves when you reach ${L}.</p><div class="card-list">${parkRows(L)}</div>`,
      { meta: String(parkedFor(L).length) })).join("");
  const repaintParked = () => { // (the folds the learner opened stay open)
    const open = [...$$("#park-box details")].filter((d) => d.open).map((d) => d.querySelector(".fold-title").textContent);
    $("#park-box").innerHTML = parkFolds();
    $$("#park-box details").forEach((d) => { if (open.includes(d.querySelector(".fold-title").textContent)) d.open = true; });
  };
  const isAside = (c) => c.leech && c.suspended;
  const backBtn = (c) => `<button class="btn small ghost" data-back="${esc(c.id)}" title="${c.kind === "word" && c.suspended && (c.retired || c.folded_into) ? "Into today's reviews, and kept there for good" : "Into your reviews again"}">Bring back</button>`;
  const asideRows = () => cards.filter(isAside).map((c) => `<div class="word-row aside-row">
      ${sayBtn(c.de || c.back || "")}<span class="w-de de-text">${esc(c.de || c.back || "")}</span><span class="w-en muted">${esc(c.en || c.prompt || c.front || "")}</span>
      <span class="aside-act"><span class="muted small">forgotten ${c.lapses} times</span>${backBtn(c)}</span>
      ${helpLinks(help[c.id]) ? `<div class="aside-help">${helpLinks(help[c.id])}</div>` : ""}</div>`).join("");
  const asideFold = () => { const n = cards.filter(isAside).length;
    return n ? fold("Set aside", `<p class="muted small">Cards you forgot again after three lapses: out of your reviews so they stop looping. Look at what's behind each, then bring it back.</p><div class="card-list" id="alist">${asideRows()}</div>`, { meta: String(n), open: true }) : ""; };
  host.innerHTML = `<div id="aside-box">${asideFold()}</div><div id="gone-box">${goneFold()}</div><div id="park-box">${parkFolds()}</div><div id="changes-box">${changesFold()}</div>` + fold("All cards", `<div class="search">${ICONS.search}<input id="cq" type="search" placeholder="Search…"></div><div class="card-list" id="clist"></div>`, { meta: String(cards.length), open });
  // Where a card stands, as its row says it: a suspended card has no next date (it isn't asked), only why it is out.
  const rowState = (c) => isAside(c) ? `set aside ${backBtn(c)}`
    : isGone(c) ? `known for good ${backBtn(c)}`
    : c.suspended && c.folded_into ? `practised inside a phrase card ${backBtn(c)}`
    : c.suspended && c.merged_into ? `merged into another card <button class="btn small ghost" data-undo-card="${esc(c.id)}" title="Undo the merge: this card back in your reviews as it was, the other as it was without it">Undo</button>`
    : c.suspended && c.dropped ? "dropped by the editor"
    : c.suspended && c.retired ? "retired: right three times"
    : c.suspended ? "suspended"
    : c.state === "review" ? `next ${fmtDate(c.due * 1000)}` : stateWord(c);
  const paint = (q = "") => {
    const ql = q.toLowerCase();
    $("#clist").innerHTML = cards.filter((c) => !ql || `${c.de} ${c.en} ${c.front} ${c.back}`.toLowerCase().includes(ql)).slice(0, 300).map((c) => `<div class="word-row ${c.suspended ? "dim" : ""}">
      ${sayBtn(c.de || c.back || "")}<span class="w-de de-text">${esc(c.de || c.back || "")}</span><span class="w-en muted">${esc(c.en || c.front || "")}</span>
      <span class="muted small">${rowState(c)}${c.state === "queued" ? ` <button class="btn small ghost" data-start="${esc(c.id)}" title="Into your reviews today, past today's new cards">Start now</button>` : ""}</span>
      <button class="icon-btn" data-del="${esc(c.id)}" title="Delete this card">${ICONS.trash}</button></div>`).join("");
  };
  // (the folds the learner opened stay open when they're painted again)
  const keepOpen = (sel, html) => { const box = $(sel); const was = box.querySelector("details")?.open; box.innerHTML = html; if (was) box.querySelector("details")?.setAttribute("open", ""); };
  const repaintMine = () => { keepOpen("#aside-box", asideFold()); keepOpen("#gone-box", goneFold()); keepOpen("#changes-box", changesFold()); };
  paint();
  $("#cq").oninput = (e) => paint(e.target.value);
  // (the counts at the top of the Cards page, after a change here: words in review, known for good)
  // (on Review's own page too, where nothing is due: its tiles and line are the same, with the link to Cards)
  // After a list is painted again, the focus where the acted-on row was: the row that took its place, else its fold's
  // title, else the search box (Enter on Undo or Bring back mustn't leave the focus on the page itself)
  const refocus = (box, sel, i) => { const all = $$(sel.split(",").map((x) => `${box} ${x.trim()}`).join(", ")); (all[Math.min(i, all.length - 1)] || $(`${box} summary`) || $("#cq"))?.focus({ preventScroll: true }); };
  const placeOf = (b, sel) => { const box = b.closest("#aside-box, #gone-box, #changes-box, #clist"); return { box: box ? `#${box.id}` : "#clist", i: box ? [...$$(sel, box)].indexOf(b) : 0 }; };
  const restat = (stats) => { const box = $("#stats-box"); if (box && stats) box.innerHTML = statsCard(stats, box.dataset.cards === "1"); };
  host.addEventListener("click", async (e) => { // Undo a change made in the background; the cards and the list as they are now
    if (e.target.closest("#show-rewrites")) { rewrites = !rewrites; keepOpen("#changes-box", changesFold()); return; }
    const b = e.target.closest("[data-undo], [data-undo-card]");
    if (!b) return;
    const at = placeOf(b, "[data-undo], [data-undo-card]");
    b.disabled = true;
    try { await de("cards/undo", b.dataset.undo ? { change: b.dataset.undo } : { id: b.dataset.undoCard }); } catch (err) { b.disabled = false; return toast(err.message); }
    const fresh = await de("cards").catch(() => null);
    if (fresh) { cards.splice(0, cards.length, ...fresh.cards); editor = fresh.editor; upkeep = fresh.upkeep; restat(fresh.stats); }
    repaintMine(); repaintParked();
    paint($("#cq").value);
    refreshBadges();
    onChange?.();
    refocus(at.box, "[data-undo], [data-undo-card]", at.i);
    toast("Undone: the card is back as it was");
  });
  host.addEventListener("click", async (e) => { // Start now: a queued card, the learner's call past the budget
    const b = e.target.closest("[data-start]");
    if (!b) return;
    b.disabled = true;
    let r;
    try { r = await de("cards/start", { id: b.dataset.start }); } catch (err) { b.disabled = false; return toast(err.message); }
    const i = cards.findIndex((x) => x.id === b.dataset.start);
    if (i >= 0) cards[i] = r.card;
    paint($("#cq").value);
    refreshBadges();
    toast("Started: it's in today's reviews");
  });
  host.addEventListener("click", async (e) => { // Bring back: in either list
    const b = e.target.closest("[data-back]");
    if (!b) return;
    const at = placeOf(b, "[data-back]");
    b.disabled = true;
    let r;
    try { r = await de("cards/suspend", { id: b.dataset.back, suspended: false }); } catch (err) { b.disabled = false; return toast(err.message); }
    const i = cards.findIndex((x) => x.id === b.dataset.back);
    if (i >= 0 && r.card) cards[i] = r.card; // (a word known for good: as the server put it back, due now and kept)
    else if (i >= 0) { cards[i].suspended = false; delete cards[i].leech; }
    // (its change in the list: back in your reviews now; and the counts above: one fewer known for good, or set aside)
    const fresh = await de("cards").catch(() => null);
    if (fresh) { editor = fresh.editor; restat(fresh.stats); }
    repaintMine();
    paint($("#cq").value);
    refreshBadges();
    onChange?.();
    refocus(at.box, "[data-back]", at.i);
    toast("Back in your reviews");
  });
  host.addEventListener("click", async (e) => { // Bring in now: a later level's card, the learner's call
    const b = e.target.closest("[data-unpark]");
    if (!b) return;
    b.disabled = true;
    let r;
    try { r = await de("cards/unpark", { id: b.dataset.unpark }); } catch (err) { b.disabled = false; return toast(err.message); }
    const i = cards.findIndex((x) => x.id === b.dataset.unpark);
    if (i >= 0) cards[i] = r.card;
    repaintParked();
    paint($("#cq").value);
    refreshBadges();
    toast("Brought in: it's in today's reviews");
  });
  host.addEventListener("click", async (e) => { // Delete (Discard, on a parked card): in either list
    const b = e.target.closest("[data-del]");
    if (!b) return;
    b.disabled = true;
    try { await de("cards/delete", { id: b.dataset.del }); } catch (err) { b.disabled = false; return toast(err.message); }
    spellSet(b.dataset.del, null);
    const i = cards.findIndex((c) => c.id === b.dataset.del);
    if (i >= 0) cards.splice(i, 1);
    repaintParked();
    paint($("#cq").value);
    toast("Card deleted");
  });
}

/** What the tutor sees of the card: the prompt, how it's answered (a mistake from a conversation: aloud) and what
    they've typed; once checked, the result and the answer too. */
function cardContext(c) {
  if (!c) return { card: "none" };
  const prompt = `${c.kind}${c.kind === "mistake" && /^speaking/.test(c.src || "") ? " (one they made in a spoken conversation)" : ""}: prompt "${c.curated && c.prompt ? c.prompt : c.en || c.front}"`
    + (onCard?.ask ? `, asked inside the sentence "${onCard.ask.de}" (${onCard.ask.en}): they type the word in the form the gap needs` : "");
  const typed = onCard?.typed().trim();
  if (!onCard?.checked) return { card: `${prompt} (answer not shown to you until they've answered; don't give it away)`,
    ...(c.returned && returnedText(c.returned, c) ? { back_in_review: `a ${c.kind === "mistake" ? "mistake card" : "word"} that had left Review as known for good, back because ${returnedText(c.returned, c)}` } : {}),
    ...(onCard?.aloud?.() ? { answering: `aloud: the card asks them to say the answer into the microphone ("Say it", or Space), and what Whisper hears is checked like a typed answer; the typing box is behind "Type instead"` } : {}),
    ...(onCard?.shown ? { on_screen: `only their spelling was off last time, so they see the answer with the misspelled words blanked: "${onCard.shown}"` } : {}),
    ...(typed ? { typing_so_far: typed } : {}) };
  const { given, spoken, ok, answer, also, why, form } = onCard.checked;
  return { card: prompt, their_answer: given || "(they said they don't know)", ...(spoken ? { answered: "aloud: that is what Whisper heard, so its spelling, capitals and punctuation aren't theirs" } : {}),
    result: form || (ok ? "right" : "wrong"), correct_answer: answer + (onCard.ask ? ` (the word: ${c.de})` : ""),
    ...(also.length ? { also_right: also.join(" | ") } : {}), ...(why ? { why } : {}) };
}

/** What's worth asking depends on the card: der/die/das only for a noun, nothing about "this word" with no card up. */
function chipsFor(c) {
  if (!c) return ["How does this review schedule work?", "How many cards a day is sensible?"];
  if (c.kind === "mistake") return ["Explain the rule behind this mistake.", "Give me a similar sentence to practise."];
  if (c.kind !== "word") return ["When would I use this phrase?", "Give me a similar phrase."];
  const noun = c.pos === "noun" || /^(der|die|das) /i.test(c.de || "");
  return ["Give me a trick to remember this word.", ...(noun ? ["Why is it der/die/das?"] : []), "Use this word in three sentences."];
}

function context(c, st) {
  pageContext.set(() => ({ label: "Deutsch · Review", thread: deThread(),
    context: { page: "Deutsch hub: Review (spaced repetition)", cards: `${st.due} due now, ${st.known} words known (stable 3+ weeks; a unit's "held" is 3+ days and an answer on a later day)${st.retired ? `, ${st.retired} of them out of Review as known for good` : ""}`, ...cardContext(c) },
    suggestions: chipsFor(c) }));
}
