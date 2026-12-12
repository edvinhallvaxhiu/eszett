// Teacher mode (language/docs/AGENTIC.md): a layout, a thread and a server profile. While it is on, the chat is the page:
// the assistant panel fills the main area beside the sidebar, unboxed, in a centred reading column, and shows the
// teacher's one endless conversation ("ag:<profile>") whatever page is open. #view, the router's page area, is the
// panel beside the chat: on #/de/tandem it is closed (the chat alone); any other route opens it (`tm-open`).
// Everything the learner works on there is a card of a day: the teacher's own cards (a day's canvas, playground.js) and
// the course's pages it or the learner opens (page cards: one per page a day, kept in the day's container on the
// server, agentic.py page_card). One card is on stage; the day's cards are one list, the rail on the chat's right edge
// under the calendar, in both states of the panel. A page that isn't something to work on (the Plan, the Dictionary,
// Settings…) is a plain view in the panel, never a card: going back returns to the card. Like a chat app with artifacts.
// The mode belongs to the window (sessionStorage, so a reload keeps it): the sidebar's Tandem item turns it on (the
// route #/de/tandem), any other sidebar item or the chat's close button turns it off.
//
// While it is on, this module also tells the teacher what the learner submitted: a submission (a Check, a writing task's
// feedback, a conversation ended: "[App]" from GET ag/report, a moment after a de.activity event whose signal says so,
// agentic.py ACTIVITY), and a page card's work when the learner presses its Submit (POST ag/handin, the button in the
// card's foot and the page's own offer at its natural end). Practice itself (answers, a set or a batch finished, a
// section crossing its bar) and leaving a card send nothing: the learner decides when to submit it, and what they
// didn't goes with their next message, seen in passing.
import { $, api, apiHeaders, store, pageContext, go, isMac, ICONS, esc, toast, setHolder, sleepPage, dropPage, leavingNote, routing, onPark, frontPage } from "./core.js";
import { tell, updateContextChip, failedCards } from "./assistant.js";

const FLAG = "teacherMode";
const ses = {
  get: (k) => { try { return sessionStorage.getItem(k); } catch { return null; } },
  set: (k, v) => { try { v == null ? sessionStorage.removeItem(k) : sessionStorage.setItem(k, v); } catch {} },
};
const pid = () => document.documentElement.dataset.profile || "me";
/** Teacher mode's thread: "ag:<profile id>", for the original profile too. */
export const agThread = () => "ag:" + pid();
export const isTeacherMode = () => !!document.getElementById("app")?.classList.contains("teacher-mode");
const ag = (path, body) => api("/api/de/" + path, body);
const isoDay = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

/* ---------- on and off ---------- */
let justEntered = false;
/** Turn the mode on (the route #/de/tandem does). -> whether it was off: the page then tells the server (ag/enter). */
export function enterTeacherMode() {
  if (isTeacherMode()) return false;
  ses.set(FLAG, "1");
  ses.set(own("upto"), String(Date.now() / 1000)); // (what was done before is the teacher's since_last_time, not a report)
  setCardDay(null);
  apply(true);
  justEntered = true;
  loadRail();
  return true;
}
/** Whether the mode was turned on since the page last asked (each entry calls ag/enter once). */
export function takeEntered() { const was = justEntered; justEntered = false; return was; }

/** Turn it off. closePanel: the panel's close button (the panel closes too); else it is as the learner left it. */
export function leaveTeacherMode({ closePanel = false } = {}) {
  if (!isTeacherMode()) return;
  ses.set(FLAG, null);
  clearTimeout(timer); // (a report waiting to be asked for isn't: Tandem is off, nobody would hear it)
  armed = false;
  clearTimeout(handTimer);
  hand = { key: null, n: 0, label: "" };
  putCardsAway();
  apply(false, closePanel);
  if (closePanel && /^#\/de\/(tandem|teacher)(\/|$)/.test(location.hash)) go("#/de");
}

// Every request says whether this window is in Tandem (deutsch.py window): the learner's work says where it was done, so a
// Tandem window reports only what was submitted in Tandem; work done in a window of the manual course is told with the
// next message, in silence (R11).
const sayMode = (on) => { apiHeaders["X-Tandem"] = on ? "1" : "0"; };
function apply(on, closePanel = false) {
  sayMode(on);
  const app = $("#app");
  keepScroll(() => {
    app.classList.toggle("teacher-mode", on);
    app.classList.remove("tm-pane");
    if (on) app.classList.add("show-assistant");
    else app.classList.toggle("show-assistant", !closePanel && store.get("assistantOpen", true) !== false);
    if (!on) app.classList.remove("tm-open");
    syncOpen();
    applyWidth();
  });
  paintPlan();
  paintPane();
  paintHandIn();
  paintRail();
  updateContextChip();
  window.dispatchEvent(new Event("resize")); // (main.js fit(): the sidebar folds away beside a wide chat in a small window)
}

/* ---------- the panel beside the chat ---------- */
// (#/de/teacher, the old address, redirects to #/de/tandem: main.js)
const isOpenRoute = (hash = location.hash) => !/^#\/de\/(?:tandem|teacher)\/?$/.test(hash);
/** The chat's column narrows or widens: what the learner was reading stays where it was (the end stays the end). */
function keepScroll(change) {
  const box = $("#chat");
  if (!box) return change();
  const atEnd = box.scrollHeight - box.scrollTop - box.clientHeight < 8;
  const top = box.getBoundingClientRect().top;
  const anchor = [...box.querySelectorAll(":scope > .msg, #chat-earlier > .msg")].find((m) => m.getBoundingClientRect().bottom > top + 1);
  const offset = anchor ? anchor.getBoundingClientRect().top - top : 0;
  change();
  window.dispatchEvent(new Event("resize")); // (main.js fit(): the sidebar folds or comes back now, not after the restore)
  if (atEnd) box.scrollTop = box.scrollHeight;
  else if (anchor?.isConnected) box.scrollTop += anchor.getBoundingClientRect().top - box.getBoundingClientRect().top - offset;
}
function syncOpen() {
  const app = $("#app"), open = isTeacherMode() && isOpenRoute();
  if (app.classList.contains("tm-open") === open) return;
  keepScroll(() => {
    app.classList.toggle("tm-open", open);
    if (!open) app.classList.remove("tm-pane");
  });
}
/** Whether the plan is what the learner sees: the panel's view, and in a narrow window the panel the column showing. */
const planShowing = () => isTeacherMode() && isOpenRoute() && shown?.key === "plan" && (!narrow() || $("#app").classList.contains("tm-pane"));
/** The top bar's Plan says whether the plan is what the panel shows. */
function paintPlan() { $("#tm-plan")?.setAttribute("aria-pressed", String(planShowing())); }
/** The panel's close: back to the chat alone. The card on stage stays, asleep or to be drawn again, for when it opens
    again; leaving it sends nothing. The panel hides now, so the focus, which was in it, goes to the composer. A page
    that runs something live (a speaking session) isn't left behind: the learner hears why (force: it goes). */
export function closePane({ force = false } = {}) {
  const note = force ? "" : leavingNote();
  if (note) { toast(note); return false; }
  go("#/de/tandem");
  syncOpen();
  setTimeout(() => $("#prompt")?.focus(), 0);
  return true;
}

/* ---------- what a page is: its key, and whether it is a card ----------
   One function says when two addresses are the same page (a page card is one page of one day): each section of a unit
   is its own (unit:<id>/<step>, R20: grammar doesn't go when Read & listen opens; the unit's bare address, which shows
   its first open step, becomes that step's as it is drawn); a grammar rule one with its practice; a cheat sheet one with its blocks' practice; a word bank level one
   across its packs; Review one; the Speak page's lobby one, and each speaking session its own (its address says which:
   what it was started with); the Write page one across its tasks (free writing, an exam task, a Prüfung's), and each
   text of theirs, mixed review, level test, level exam and practice test its own.
   The teacher's cards are "cards" (any day, any card: the canvas). null: the chat alone. agentic.py page_key says the
   same, for the server's page cards and submissions. A guided dialogue started from one of the teacher's cards
   (#/de/speak?mode=guided…&card=<day>.<n>) is that card's: it runs where the canvas was, and coming back draws the
   canvas again, which submits its review (cards/speak.js). */
const CARD_TALK = /(?:^|&)card=\d{4}-\d{2}-\d{2}\.\d+(?:&|$)/;
const START_TALK = /(?:^|&)mode=/; // (what starts a conversation: speak.js render)
export function pageKey(hash) {
  const [path, query = ""] = String(hash || "").replace(/^#/, "").split("?");
  const [a = "", b = "", c = "", d = ""] = path.replace(/\/+$/, "").split("/").slice(2);
  switch (a) {
    case "": return "today";
    case "tandem": case "teacher": return b === "cards" ? "cards" : b === "plan" ? "plan" : null;
    case "playground": return /^ag-\d{8}$/.test(b) ? "cards" : b ? `playground:${b}` : "playground"; // (a day's container goes to its cards)
    case "grammar": return b === "sheets" ? `sheet:${c}` : b === "cards" ? `explainer:${c}` : b ? `grammar:${b}/${c}` : "grammar";
    // (a card's guided dialogue, card=<day>.<n>: that card's, so it runs in the canvas's place, cards/speak.js)
    // (the lobby set to one kind of conversation, ?show=, is the lobby: only ?mode= starts one)
    case "speak": return b ? `speak:${b}` : CARD_TALK.test(query) ? "cards" : START_TALK.test(query) ? `speak?${query}` : "speak";
    case "level": return c === "exam" ? `level:${b}/exam/${d}` : `level:${b}`;
    case "review": case "dict": case "drills": case "mind": return a;
    case "unit": return c ? `unit:${b}/${c}` : b ? `unit:${b}` : a; // (a section of a unit: its step)
    default: return b ? `${a}:${b}` : a; // (words:<level>, write:<id>, input:<id>, mix:<id>, tests:<id>…)
  }
}
/** The kind of page a key is: its icon, its name until the page says its own, and the pages of one module (SEVERAL says
    which may sleep side by side). speak?mode=… is a speak page. */
export const kindOf = (key) => String(key).split(/[:?]/)[0];
/** An address that starts something rather than shows a page: a speaking session (#/de/speak?mode=…, not a card's guided
    dialogue). It is no card of its own: it runs in the box of the card the learner pressed Start on, whose address stays
    its own, so that card opened again from the rail, a key or the calendar never starts another conversation; the session's
    end goes on to its review, #/de/speak/<id>, which is a card. */
const starts = (hash) => /^#\/de\/speak\?/.test(hash) && START_TALK.test(String(hash).split("?")[1] || "") && !CARD_TALK.test(String(hash).split("?")[1] || "");
/** A unit's bare address (#/de/unit/<id>): unit.js shows its first open step at that step's own address, the card. */
const bareUnit = (key) => /^unit:[^/]+$/.test(key || "");
// Something to work on, and so a card of the day (agentic.py CARD_PAGES); any other page is a plain view in the panel.
const CARD_KINDS = new Set(["today", "unit", "grammar", "sheet", "explainer", "words", "review", "vocab", "mix", "refresh", "input", "speak", "write", "level", "tests"]);
export const KIND = { // [icon (the sidebar's, where the page has one), name]
  cards: ["spark", "Card"], plan: ["target", "Plan"], today: ["home", "Today"], path: ["map", "Course"], unit: ["map", "Unit"],
  level: ["flag", "Level test"], mix: ["shuffle", "Mixed review"], refresh: ["restart", "Grammar refresh"], tests: ["flag", "Practice test"], words: ["book", "Word bank"],
  review: ["layers", "Review"], vocab: ["book", "Vocabulary"], dict: ["library", "Dictionary"], grammar: ["type", "Grammar"],
  sheet: ["type", "Cheat sheet"], explainer: ["type", "Grammar card"], speak: ["mic", "Speak"], input: ["headphones", "Listen & read"],
  write: ["pencil", "Write"], playground: ["flask", "Playground"], drills: ["bookmark", "Saved"], progress: ["chart", "Progress"],
  mind: ["brain", "Memories"], settings: ["chart", "Settings"],
};
/** Whether two keys are one page: the same, or the cheat sheets' bare address (the learner's level's sheet), which
    becomes that sheet's once the page says which it is. */
const samePage = (key, next) => !!next && (next === key || (key === "sheet:" && next.startsWith("sheet:")));
const cardAddr = /^#\/de\/tandem\/cards(?:\/(\d{4}-\d{2}-\d{2}))?(?:\/(\d+))?$/;

/* ---------- the day's cards: what the rail lists, and the card on stage ----------
   days: what GET ag/day said of each day asked for ({today, live, day, cards, pages}); today's page cards are how an
   address finds its card. stage: the card on stage ({day, n, page, scope, href, title}; n null while a page card the
   learner just went to is being made), kept while the panel is closed: it is the card the panel opens on again. */
const days = new Map();
let stage = null;
let fresh = null; // "day/n": a card the teacher opened while the learner couldn't see the panel (a narrow window): its tick says so
const today = () => days.get("today")?.today || isoDay();
const ref = (c) => (c ? `${c.day}/${c.n}` : "");
/** The page card of `day` for page `key` (today's by default), as the server last said. */
function pageCardOf(key, day = today()) {
  const p = (days.get(day)?.pages || []).find((x) => samePage(x.scope, key) || samePage(key, x.scope));
  return p ? { day, n: p.n, page: true, scope: p.scope, href: p.href, title: p.title || "", by: p.by } : null;
}
let railSeq = 0;
/** The rail's day, and today's (whose page cards addresses go to), from the server. */
export async function loadRail() {
  if (!isTeacherMode()) return;
  const seq = ++railSeq, want = cardDay;
  try {
    const t = await ag("ag/day");
    if (seq !== railSeq) return;
    days.set("today", t);
    days.set(t.today, t);
    if (want && want !== t.today) days.set(want, await ag(`ag/day?day=${encodeURIComponent(want)}`));
    // (a card of the teacher's an earlier day left open: today's rail shows it first, still theirs to finish)
    if (t.live && t.live !== t.today && t.live !== want) days.set(t.live, await ag(`ag/day?day=${encodeURIComponent(t.live)}`));
    if (seq !== railSeq) return;
  } catch { return; }
  // (a picture card that never showed while no window heard it: its pill, saved here or drawn from the log, goes)
  for (const d of days.values()) if (d?.failed?.length) failedCards(d.day, d.failed);
  // (the card on stage learns its number and name, once the server has them: a page card the learner just went to)
  if (stage?.page) {
    const c = pageCardOf(stage.scope, stage.day);
    if (c) Object.assign(stage, { n: c.n, title: stage.title || c.title, by: c.by });
  }
  saveStage();
  paintRail();
  paintPane();
}
let railTimer = null;
const loadRailSoon = (ms = 600) => { clearTimeout(railTimer); railTimer = setTimeout(loadRail, ms); };
/** The rail's day's cards, the teacher's and the pages, in their order (their numbers are one count). Today's starts with
    a card of the teacher's an earlier day left open (liveDay: its own day), which is still the card in play until it is
    finished or the teacher's next card sets it aside (R22: today's cards, and what is still open). */
function railItems() {
  const d = days.get(cardDay || today());
  if (!d) return [];
  const t = days.get("today"), lv = !cardDay && t?.live && t.live !== t.today ? days.get(t.live) : null;
  const left = (lv?.cards || []).filter((c) => c.state === "open" || c.state === "preparing").slice(-1).map((c) => ({ ...c, liveDay: t.live }));
  const pages = (d.pages || []).filter((p) => !String(p.scope).startsWith("speak?")); // (a session's start: no card, starts())
  return [...left, ...[...(d.cards || []), ...pages].sort((a, b) => a.n - b.n)];
}
/** The rail's item for the card named n (of day: an earlier day's open card names its day). */
const railItem = (n, day = null) => railItems().find((x) => x.n === n && (x.liveDay || null) === (day || null));
let railMod = null;
const railLib = () => (railMod ||= import("/language/js/playground.js"));
let railWired = false;
async function paintRail() {
  const box = $("#tm-rail-box"), nav = $("#tm-rail");
  if (!box || !nav) return;
  const items = isTeacherMode() ? railItems() : [];
  if (!items.length) { box.hidden = nav.hidden = true; nav.innerHTML = ""; return; }
  const { railHtml, wireRail } = await railLib();
  const day = cardDay || today(), on = stage && stage.day === day ? stage.n : null;
  nav.innerHTML = railHtml(items, on, { kind: (k) => KIND[k] || ["file", "Page"], fresh: fresh && fresh.startsWith(day + "/") ? +fresh.split("/")[1] : null, stage: ref(stage) });
  box.hidden = nav.hidden = false;
  if (railWired) return;
  railWired = true;
  wireRail(nav, $("#tm-tip"), $("#assistant"), { cards: railItems, side: "left", keys: true, kind: (k) => KIND[k] || ["file", "Page"],
    onPick: (n, d) => { const it = railItem(n, d); if (it) openItem(it, it.liveDay || cardDay || today()); } });
}
/** A card of the rail opened: the teacher's on its day's canvas, a page card at its page: where the page itself last was
    when this window knows (asleep, or the card on stage: a rule's Exercises half switched with replaceState), else the
    server's address for it. */
function openItem(it, day, { by = "learner" } = {}) {
  const card = it.scope ? { day, n: it.n, page: true, scope: it.scope, href: it.href, title: it.title || "", by: it.by } : { day, n: it.n };
  const own = it.scope ? asleep.get(boxKey(card))?.href || (stage?.page && ref(stage) === ref(card) ? stage.href : null) : null;
  if (own && samePage(it.scope, pageKey(own))) card.href = own;
  if (openInPanel(it.scope ? card.href : `#/de/tandem/cards/${day}/${it.n}`, { by, card })) showPane(true);
}

/* ---------- the panel's boxes ----------
   The router draws each card's page in a box of its own inside #view (core.js setHolder): the teacher's cards share
   one (the canvas, any day: it takes another card where it is), each page card has its own (its day and page), and a
   plain view (the Plan, the Dictionary…) one more, never kept. The page on stage before goes behind, asleep when it
   can (the canvas, a unit's steps, a rule, a cheat sheet, a text, a test under way…), so what was typed, picked and
   scrolled is there when it comes back; any other is drawn again at its address, scrolled back to where it was. A
   page card's box carries its Submit in its foot. */
const boxes = new Map(); // key -> the router's box (a page card's sits in its wrapper, with the card's foot)
const asleep = new Map(); // key -> the page asleep in its box (core.js sleepPage, with the address it slept at), oldest first
// The kinds of page whose module keeps each page's state in the page (its closures), so several may sleep at once: two
// sections of a unit, two rules. The others (Vocabulary, Review, Speak, Write…) keep it in module variables: one at a time.
const SEVERAL = new Set(["unit", "grammar", "sheet", "explainer", "words", "input", "mix", "level", "tests"]);
const ASLEEP_MAX = 8;
const scrolls = new Map(); // key -> {href, at}: where its page was scrolled to, as it went behind
const hrefs = new Map(); // key -> the address its page is at
let shown = null; // what the panel shows now: {key, kind: "page" | "canvas" | "view", card?, label}, null while closed
let intent = null; // {href, card}: the next route is this card (it came from the rail, a pill, a receipt, the teacher)
let traversing = null; // the address Back or Forward is going to (the history's: the Navigation API says so)
let baseBox = null; // the box of Tandem's own page while the panel is closed (teacher.js: the chat alone)
const boxKey = (card) => (card?.page ? `p:${card.day}|${card.scope}` : "canvas");
const keyOfBox = (box) => [...boxes].find(([, b]) => b === box)?.[0] || null;
const wrapOf = (box) => (box?.parentElement?.classList.contains("tm-card") ? box.parentElement : box);
function boxFor(key) {
  let b = boxes.get(key);
  if (!b?.isConnected) {
    // (a box a page outside the panel painted over: the page asleep in it is gone with it)
    if (b) { const rec = asleep.get(key); if (rec) { dropPage(rec.page); asleep.delete(key); } }
    b = document.createElement("div");
    b.className = "tm-box";
    b.dataset.key = key;
    if (key.startsWith("p:")) { // (a page card: its page, then its foot with the card's Submit)
      const wrap = document.createElement("div");
      wrap.className = "tm-box tm-card";
      wrap.innerHTML = `<div class="tm-card-foot" hidden><button class="btn small primary tm-handin" type="button">Submit</button></div>`;
      b.className = "tm-card-body";
      wrap.prepend(b);
      $("#view").appendChild(wrap);
    } else $("#view").appendChild(b);
    boxes.set(key, b);
  }
  return b;
}
function base() {
  if (!baseBox?.isConnected) {
    baseBox = document.createElement("div");
    baseBox.className = "tm-box tm-base";
    $("#view").appendChild(baseBox);
  }
  return baseBox;
}
/** Only the box on stage shows; the others are hidden and inert (no focus, no clicks, no find-in-page). */
function showBox(box) {
  const on = wrapOf(box);
  for (const b of $("#view").querySelectorAll(":scope > .tm-box")) { const me = b === on; b.hidden = !me; b.inert = !me; }
}
function dropBox(key) {
  const rec = asleep.get(key);
  if (rec) { dropPage(rec.page); asleep.delete(key); }
  const b = boxes.get(key);
  boxes.delete(key);
  if (b && b !== shownBox()) wrapOf(b).remove();
}
const shownBox = () => (shown ? boxes.get(shown.key) : null);

/* Where each card's page was scrolled to, kept as it goes behind (a hidden box forgets its scroll) and put back when it
   comes forward: a page asleep has the same elements; one drawn again at the same address gets as close as its
   elements allow, again on the next frame and a moment later as its data fills it in, but only while the learner hasn't
   scrolled it meanwhile: what they scrolled to is theirs (R43). */
const pathTo = (box, el) => { const p = []; for (let n = el; n && n !== box; n = n.parentElement) p.unshift([...n.parentElement.children].indexOf(n)); return p; };
function saveScroll(key) {
  const box = boxes.get(key);
  if (!key || !box?.isConnected || wrapOf(box).hidden) return;
  const at = [...box.querySelectorAll("*")].filter((n) => n.scrollTop > 0 || n.scrollLeft > 0).slice(0, 12).map((n) => [pathTo(box, n), Math.round(n.scrollTop), Math.round(n.scrollLeft)]);
  scrolls.set(key, { href: hrefs.get(key), at });
}
function restoreScroll(box, at) {
  const set = new Map(); // element -> [top, left] as this put it: a later put leaves an element the learner moved since
  const put = (first) => {
    for (const [path, top, left] of at) {
      let n = box;
      for (const i of path) n = n?.children[i];
      if (!n) continue;
      const was = set.get(n);
      if (!first && was && (Math.abs(n.scrollTop - was[0]) > 1 || Math.abs(n.scrollLeft - was[1]) > 1)) continue;
      if (!first && !was && (n.scrollTop > 0 || n.scrollLeft > 0)) continue; // (scrolled already, by the learner or the page)
      n.scrollTop = top; n.scrollLeft = left;
      set.set(n, [n.scrollTop, n.scrollLeft]);
    }
  };
  put(true); requestAnimationFrame(() => put(false)); setTimeout(() => put(false), 300);
}

/** The router's holder in Tandem (core.js render): the route's card, its box, and the page asleep there. */
const holder = {
  place(hash) {
    // (Tandem's own addresses turn it on as they are drawn, so their first page goes where Tandem's pages go: its page
    // would do it a moment later, teacher.js or playground.js renderTandem, which then find it on. A window that enters
    // on an address of the panel has seen what the teacher opened before: it isn't brought back on the panel's close.)
    if (!isTeacherMode() && /^#\/de\/(?:tandem|teacher)(?:\/|$)/.test(hash)) {
      enterTeacherMode();
      if (isOpenRoute(hash)) ses.set(own("screen"), String(Date.now() / 1000));
    }
    if (!isTeacherMode()) return null;
    // (what the manual course left in #view: Tandem's pages live in boxes of their own)
    for (const c of [...$("#view").children]) if (!c.classList.contains("tm-box")) c.remove();
    if (shown) saveScroll(shown.key);
    // (Back or Forward to this address: the history's, not a link inside the page on stage)
    const back = !!traversing && traversing === new URL(hash, location.href).href;
    traversing = null;
    const key = pageKey(hash), it = intent?.href === hash ? intent : null;
    intent = null;
    // (who brought it on stage: a page the teacher opened doesn't take the keyboard until the learner acts in the panel,
    // core.js mayFocus)
    $("#app").dataset.tmBy = it?.by === "teacher" ? "teacher" : "learner";
    if (!key) { // the chat alone: the panel closes, the card on stage waits
      shown = null;
      showBox(base());
      paintAll();
      refreshHandIn(0);
      return { box: baseBox, sleeping: null };
    }
    let next;
    if (key === "cards") { // the teacher's cards: the canvas, on the card the address names (its last when it names none)
      // (or a card's guided dialogue, which names its card: card=<day>.<n>)
      const m = cardAddr.exec(hash) || /[?&]card=(\d{4}-\d{2}-\d{2})\.(\d+)/.exec(hash) || [];
      const day = m[1] || today();
      next = { key: "canvas", kind: "canvas", card: { day, n: m[2] ? +m[2] : it?.card?.n ?? null } };
    } else if (!CARD_KINDS.has(kindOf(key)) || bareUnit(key)) { // not something to work on: a plain view, over the card on stage
      // (a unit's bare address too, for the moment unit.js takes to put its step's address in its place)
      next = { key: key === "plan" ? "plan" : "view", kind: "view" };
    } else if (starts(hash)) { // a speaking session started: in the card it was started from, which keeps its own address
      const on = shown?.kind === "page" && shown.card?.page ? shown.card : null;
      const card = on ? { ...on } : { ...(pageCardOf("speak") || { day: today(), n: null, page: true, scope: "speak", href: "#/de/speak", title: "", by: "learner" }) };
      next = { key: boxKey(card), kind: "page", card, starts: true };
      if (card.n == null) pointCard(card, card.href);
    } else { // a page to work on: its card. One named from outside; the page card on stage when it is that page (a link
      // inside it, another step of the unit); else today's card for that page, made when there's none (a link to another
      // page to work on, Back or Forward, an address typed): never "closed", it is where the learner went on to.
      let card = it?.card?.page ? { ...it.card } : null;
      if (!card && stage?.page && samePage(stage.scope, key)) card = { ...stage };
      card ||= pageCardOf(key) || { day: today(), n: null, page: true, scope: key, href: hash, title: "", by: "learner" };
      // (a page card of another day, from the calendar, a receipt or the stage a reload kept: the page as it is now, so
      // today's card for it, as the teacher's open_card brings one; what is done on it, and submitted, is today's)
      if (card.day !== today()) card = { ...(pageCardOf(card.scope) || { day: today(), n: null, page: true, scope: card.scope, title: card.title || "", by: "learner" }) };
      card.href = hash;
      next = { key: boxKey(card), kind: "page", card };
      // (today's card: the server learns where it is now, or makes it; not for what it said itself, nor Back and Forward)
      if (card.day === today() && !back && !(card.n != null && pageCardOf(card.scope)?.href === hash)) pointCard(card, hash);
    }
    if (next.card) {
      // (the canvas names its card when it has drawn: a day without a number, its last)
      stage = next.kind === "canvas" && next.card.n == null && stage && !stage.page && stage.day === next.card.day ? stage : next.card;
      if (fresh === ref(stage)) fresh = null;
      if (stage.day !== (cardDay || today()) && (stage.day !== today() || cardDay)) setCardDay(stage.day, today());
    }
    shown = next;
    hrefs.set(next.key, hash);
    const box = boxFor(next.key);
    showBox(box);
    const sleeping = asleep.get(next.key) || null;
    asleep.delete(next.key);
    if (next.kind === "page") secsAt.set(next.key, secsAt.get(next.key) ?? pageSecsOf(box));
    saveStage();
    paintAll();
    refreshHandIn(0);
    return { box, sleeping };
  },
  /** The page that was on stage goes behind: asleep in its box when it can, else gone (drawn again when it's back). A
      plain view is never kept. */
  stow(box, page, provider) {
    const key = keyOfBox(box);
    if (key && key !== "view" && key !== "plan" && page && box.isConnected) {
      let exam = false; // (a test under way: said with each message while it sleeps, read now, while its ids are its own)
      try { exam = !!provider?.()?.examMode; } catch {}
      const rec = sleepPage(box, page, provider);
      if (rec) { rec.href = hrefs.get(key); rec.exam = exam; asleep.set(key, rec); return; }
    }
    dropPage(page);
    if (key || box === baseBox) box.replaceChildren();
    else if (box.classList.contains("tm-box")) box.remove();
  },
  /** A page is drawn afresh in a box: a page of the same module asleep in another box goes, unless the module keeps each
      page's state in the page itself (SEVERAL); and the oldest sleeper goes past ASLEEP_MAX. */
  fresh(box) {
    const key = keyOfBox(box);
    if (!key) return;
    const kind = key === "canvas" ? "cards" : kindOf(key.split("|")[1] || key);
    const drop = (k, rec) => { dropPage(rec.page); asleep.delete(k); boxes.get(k)?.replaceChildren(); };
    for (const [k, rec] of [...asleep]) {
      const kk = k === "canvas" ? "cards" : kindOf(k.split("|")[1] || k);
      if (k !== key && kk === kind && !SEVERAL.has(kind)) drop(k, rec);
    }
    while (asleep.size >= ASLEEP_MAX) { const [k, rec] = asleep.entries().next().value; drop(k, rec); }
  },
  /** A page drawn in box after the learner had gone on was dropped: what it drew goes (and the page asleep there, if it
      painted over one), so the box is drawn afresh when it comes forward. */
  spoilt(box) {
    const key = keyOfBox(box);
    if (!key) { if (box !== baseBox) box.remove(); else box.replaceChildren(); return; }
    const rec = asleep.get(key);
    if (rec) { dropPage(rec.page); asleep.delete(key); }
    box.replaceChildren();
  },
  /** The page on stage was drawn, or woke. A page card's name is the one its page gives now (the router has just put
      the front page's context in place: a page still loading elsewhere can't lend it its own). Its scroll comes back
      when it is at the address it was scrolled at (not when it woke at another: another card, the rule's other half,
      start at the top). */
  drawn(box) {
    const key = keyOfBox(box);
    if (key && shown?.key === key) {
      const l = pageContext.get()?.label?.replace(/^Deutsch · /, "");
      if (l) shown.label = l;
      // (a page card is named as its page names itself now: another step of the unit, the rule's practice)
      if (shown.kind === "page" && !shown.starts && l && stage === shown.card && stage.title !== l) { stage.title = l; if (stage.day === today()) pointCard(stage, stage.href, l); }
      saveStage();
      paintPane();
    }
    const s = key && scrolls.get(key);
    if (s && s.href === hrefs.get(key)) restoreScroll(box, s.at);
  },
};

/** Tell the server where a page card of today is now (a link inside it, another step), or make it (a page the learner
    went on to): today's card for that page. The card on stage learns its number when the answer comes. */
const pointing = new Map(); // key -> the address last told
function pointCard(card, href, title = "") {
  const k = boxKey(card);
  if (pointing.get(k) === href + "|" + title) return;
  pointing.set(k, href + "|" + title);
  ag("ag/page", { href, title }).then((r) => {
    const t = days.get("today");
    if (t && r?.page && r.day === t.today) {
      t.pages = [...(t.pages || []).filter((p) => p.scope !== r.page.scope), { ...r.page, kind: kindOf(r.page.scope), status: {} }];
      if (cardDay === null || cardDay === t.today) days.set(t.today, t);
    }
    if (stage?.page && stage.scope === r.page?.scope && stage.day === r.day) Object.assign(stage, { n: r.page.n, by: r.page.by, title: stage.title || r.page.title });
    saveStage();
    paintRail();
    paintPane();
    loadRailSoon(); // (its tick's state)
  }).catch(() => { pointing.delete(k); });
}

/** Open something in the panel from outside it (the teacher's tools, a pill, a receipt or a link in the chat, the
    rail, the calendar, the Plan): by: "teacher" or "learner"; card: the card it is ({day, n}, and for a page card its
    scope and page: true), when known. A card's address (#/de/tandem/cards/<day>/<n>) that names a page card goes to its
    page. While the page on stage runs something live (a speaking session), what the teacher opens waits on the rail,
    marked new, and the learner's own click is refused with why. A teacher's card given while the learner reads the
    feedback of the one before it waits too, offered by the canvas (its "Card 2 is ready"). */
export function openInPanel(href, { by = "learner", card = null, label = "" } = {}) {
  if (by !== "teacher") offered = null; // (the learner goes where they like: an offer of the teacher's goes, the rail keeps its mark)
  if (!isTeacherMode()) { go(href); return true; }
  const m = cardAddr.exec(href);
  if (m && m[2] && !card?.page) { // (a card's address: the teacher's on the canvas, or a page card at its page)
    const day = m[1] || today(), p = (days.get(day)?.pages || []).find((x) => x.n === +m[2]);
    if (p) return openInPanel(p.href, { by, label, card: { day, n: p.n, page: true, scope: p.scope, href: p.href, title: p.title || "", by: p.by } });
    if (!days.has(day) || !(days.get(day).cards || []).some((c) => c.n === +m[2])) {
      // (not known here yet: asked for, then opened)
      ag(`ag/day?day=${encodeURIComponent(day)}`).then((d) => { days.set(day, d); if (day === d.today) days.set("today", d); }).catch(() => {})
        .finally(() => { const q = (days.get(day)?.pages || []).find((x) => x.n === +m[2]); openInPanel(q ? q.href : href, { by, label, card: q ? { day, n: q.n, page: true, scope: q.scope, href: q.href, title: q.title || "", by: q.by } : { day, n: +m[2] } }); });
      return true;
    }
  }
  const key = pageKey(href);
  if (!key) { go(href); return true; }
  const onStage = !!card && !!stage && ref(card) === ref(stage) && card.n != null && isOpenRoute();
  const note = onStage ? "" : isOpenRoute() ? leavingNote() : "";
  if (note && by !== "teacher") { toast(note); return false; }
  if (by === "teacher") markFresh(card);
  if (note) { // (the teacher's, behind the conversation under way: on the rail, marked new)
    loadRailSoon(0);
    toast(`Your teacher opened ${label ? `"${label}"` : "something"}: it waits on the rail`);
    return false;
  }
  // (the teacher's next card while the learner reads the feedback of the one on stage: the canvas offers it, it doesn't jump)
  if (by === "teacher" && key === "cards" && shown?.kind === "canvas" && isOpenRoute()) {
    try { if (frontPage()?.offer?.(href)) { markFresh(card, true); loadRailSoon(0); return true; } } catch (e) { console.warn(e); }
  }
  // One rule for whatever the teacher opens (a page, a card, one set again) while the card on stage shows a result just
  // submitted (a card's feedback, a Check's result, a text's feedback, a conversation's debrief, a review's or a test's
  // result: the page's reading()): the stage stays, the learner reads on (R43). The new card is marked on the rail and
  // offered in the panel's head ("Card 3 is ready").
  if (by === "teacher" && isOpenRoute() && !onStage && shown && shown.kind !== "view") {
    let reading = false;
    try { reading = !!frontPage()?.reading?.(); } catch (e) { console.warn(e); }
    if (reading) {
      markFresh(card, true);
      offered = { href, card, label };
      loadRailSoon(0);
      paintPane();
      return true;
    }
  }
  if (location.hash === href && isOpenRoute() && (!card || onStage)) { paintAll(); return true; }
  intent = { href, card, by };
  go(href);
  return true;
}
/** A page card's own address in the chat or on the rail: #/de/tandem/cards/<day>/<n>. */
export const cardHref = (c) => (c?.n != null ? `#/de/tandem/cards/${c.day}/${c.n}` : "");
/** The canvas says which of the teacher's cards it put on stage (its own pick, the rail's, a new card it brought
    forward): the rail marks it, and the panel's head names it. Only the canvas on stage's. */
export function cardOnStage(day, n) {
  if (!isTeacherMode() || shown?.kind !== "canvas") return;
  if (stage && !stage.page && stage.day === day && stage.n === n) return;
  stage = { day, n };
  shown.card = stage;
  if (fresh === ref(stage)) fresh = null;
  saveStage();
  paintRail();
  paintPane();
}

/** Leaving Tandem: the pages behind go (the one on stage is unmounted by the next route); the card on stage is kept,
    for the next visit. */
function putCardsAway() {
  saveStage();
  for (const rec of asleep.values()) dropPage(rec.page);
  asleep.clear();
  // (the box on stage holds the router's page until the next route unmounts it and draws over #view, laid out as #view
  // itself meanwhile (app.css); a box nobody knows of any more, it goes as such when Tandem is entered again: core.js
  // render, holder.stow)
  const showing = shown ? wrapOf(boxes.get(shown.key)) : baseBox;
  for (const b of [...[...boxes.values()].map(wrapOf), baseBox]) if (b && b !== showing) b.remove();
  boxes.clear();
  baseBox = null;
  shown = null;
  intent = null;
}

/* The card on stage is this window's, for whichever learner the window is (a profile switch, a reload, finds
   another's and drops it). The tabs of before (ag.tabs) are let go. */
const STAGE = "ag.stage";
function saveStage() {
  const keep = stage ? { day: stage.day, n: stage.n, page: !!stage.page, scope: stage.scope, href: stage.href, title: stage.title || "", by: stage.by } : null;
  ses.set(STAGE, keep ? JSON.stringify({ pid: pid(), stage: keep, scrolls: [...scrolls].slice(-12) }) : null);
}
function loadStage() {
  ses.set("ag.tabs", null);
  let d = null;
  try { d = JSON.parse(ses.get(STAGE) || "null"); } catch {}
  const s = d?.pid === pid() ? d.stage : null;
  stage = s && /^\d{4}-\d{2}-\d{2}$/.test(s.day) && (!s.page || pageKey(s.href) === s.scope || samePage(s.scope, pageKey(s.href))) ? s : null;
  scrolls.clear();
  if (stage && Array.isArray(d.scrolls)) for (const [k, v] of d.scrolls) if (typeof k === "string" && Array.isArray(v?.at)) scrolls.set(k, v);
  if (!stage) ses.set(STAGE, null);
}

/* ---------- the panel's head: what is on stage, and the way back to the card from a plain view ---------- */
function paintAll() { paintPane(); paintRail(); paintPlan(); syncOpen(); }
/** The name of the card on stage: a page card's page, the teacher's card by its title. */
function stageName(c = stage) {
  if (!c) return "";
  if (c.page) return (c.title || KIND[kindOf(c.scope)]?.[1] || "Page").replace(/^Deutsch · /, "");
  const t = (days.get(c.day)?.cards || []).find((x) => x.n === c.n);
  return t?.spec?.title || "Your card";
}
/** The teacher's card offered in the head while a result is read on stage: "Card 3 is ready", which brings it on stage. */
function paintOffer() {
  const b = $("#tm-offer");
  if (!b) return;
  // (gone once that card is on stage, or the stage no longer shows the page it waited for)
  if (offered && (!shown || shown.kind === "view" || (offered.card && ref(offered.card) === ref(stage)))) offered = null;
  b.hidden = !offered;
  if (!offered) return;
  const n = offered.card?.n;
  b.innerHTML = `${n != null ? `Card ${n} is ready` : "Ready"}${ICONS.arrowRight}`;
  b.title = `Your teacher opened ${offered.label ? `"${offered.label}"` : "something"} for you: open it when you're ready`;
}
function paintPane() {
  const head = $("#tm-pane-title"), back = $("#tm-to-card");
  if (!head) return;
  if (!isTeacherMode() || !shown) { head.innerHTML = ""; if (back) back.hidden = true; paintOffer(); return; }
  const day = stage?.day === today() ? "today" : stage ? new Date(stage.day + "T12:00").toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : "";
  if (shown.kind === "view") {
    const k = shown.key === "plan" ? "plan" : kindOf(pageKey(hrefs.get("view")) || "");
    const [ic, name] = KIND[k] || ["file", "Page"];
    head.innerHTML = `<span class="tm-pane-ic" aria-hidden="true">${ICONS[ic] || ICONS.file}</span><span class="tm-pane-name">${esc(shown.key === "plan" ? "Plan" : shown.label || name)}</span>`;
    if (back) {
      back.hidden = !stage;
      back.querySelector(".tm-to-card-label").textContent = stage?.n != null ? `Card ${stage.n}` : "Back to the card";
      back.title = stage ? `Back to card ${stage.n ?? ""}: ${stageName()}` : "";
    }
    return;
  }
  if (back) back.hidden = true;
  paintOffer();
  const c = shown.card || stage;
  const [ic] = c?.page ? KIND[kindOf(c.scope)] || ["file"] : ["spark"];
  const name = c?.page ? (shown.label || stageName(c)) : stageName(c);
  // (a unit's section the teacher marked done says so here: the unit's own meters are hidden in the panel, R29)
  const sec = c?.page ? (days.get(c.day)?.pages || []).find((x) => samePage(x.scope, c.scope) || samePage(c.scope, x.scope))?.status?.section : null;
  const done = sec?.state === "done" ? `<span class="tm-pane-done">${ICONS.check}Done with your teacher</span>` : "";
  head.innerHTML = `<span class="tm-pane-ic" aria-hidden="true">${ICONS[ic] || ICONS.file}</span><span class="tm-pane-name">${esc(name)}</span>` +
    (c?.n != null ? `<span class="tm-pane-n">Card ${c.n}${day && day !== "today" ? ` · ${esc(day)}` : ""}</span>` : "") + done;
  head.title = name + (done ? " · done with your teacher" : "");
}

/** What the teacher is told with each message about the panel: the card on stage, what it is and who opened it (its
    page's own sections, and for a page card the server's line on the work since its last submission, say the rest). */
export function panelContext() {
  const which = (c) => `card ${c.n ?? "(new)"} of ${c.day === today() ? "today" : c.day}`;
  const what = (c) => (c.page ? `"${stageName(c).slice(0, 80)}", a page of the course (${c.href})${c.by === "teacher" ? ", which you opened" : ", which the learner opened"}`
    : `your card "${stageName(c).slice(0, 80)}"`);
  if (!stage && !shown) return "nothing open: the chat alone";
  if (!isOpenRoute() || !shown) return `closed: the chat alone.${stage ? ` When it opens again it shows ${which(stage)}: ${what(stage)}.` : ""}`;
  const view = shown.label || KIND[kindOf(pageKey(hrefs.get("view")) || "")]?.[1] || "a page";
  if (shown.kind === "view") return `the learner is looking at ${shown.key === "plan" ? "your plan (the overview)" : `"${view.slice(0, 60)}"`} in the panel, which isn't a card${stage ? `; ${which(stage)} is under it: ${what(stage)}` : ""}.`;
  return `${which(stage)} on stage: ${what(stage)}.`;
}
/** Tandem's lines with each message (assistant.js): the panel, and the page card on stage (the server adds its work). */
export function tandemContext() {
  // (a test under way on a card asleep behind the one on stage, or with the panel closed, is still under way: no help
  // with its items, as when it is on stage)
  const exam = [...asleep.values()].some((rec) => rec.exam);
  // (R12: the teacher's card the learner left for a moment, asleep behind the card on stage or the closed panel: what
  // they did on it so far, as the canvas keeps it; on stage, the canvas's own card_progress says it)
  let progress = "";
  try { progress = asleep.get("canvas")?.provider?.()?.context?.card_progress || ""; } catch {}
  return { panel: panelContext(), ...(stage?.page && handScope(stage.scope) ? { stage_scope: stage.scope } : {}),
    ...(progress ? { card_progress: `Your card that is open, not on stage now: ${progress}` } : {}),
    ...(exam ? { exam_mode: "on: a test is under way on a card the learner left for a moment (it waits as it was). No answers and no hints on its items, even when asked directly; don't read the unit or exam files of this level." } : {}) };
}

/* ---------- the day's cards: Alt+↑ / Alt+↓, and Esc ----------
   Alt+↑ and Alt+↓ go to the previous or next card of the rail's day (from the chat alone, its last or its first), the
   teacher's and the page cards alike: from the chat, the panel, or a card's one-line field (where they do nothing
   else; an answer box that grows is one: common.js grow); not from a textarea or a list, which use them. Esc closes the panel when nothing inside it needs the key. */
const editing = (el) => !!el && (el.isContentEditable || (el.tagName === "TEXTAREA" && !el.classList.contains("free-grow")) || el.tagName === "SELECT" || (el.tagName === "INPUT" && !/^(text|search|)$/.test(el.type || "")));
function stepCard(d) {
  const items = railItems(), day = cardDay || today();
  if (!items.length) return false;
  const i = stage ? items.findIndex((x) => (x.liveDay || day) === stage.day && x.n === stage.n) : -1;
  const to = !isOpenRoute() || i < 0 ? (d < 0 ? items[items.length - 1] : items[0]) : items[Math.max(0, Math.min(items.length - 1, i + d))];
  if (to && !(isOpenRoute() && i >= 0 && to === items[i])) openItem(to, to.liveDay || day);
  return true;
}
function onKey(e) {
  if (!isTeacherMode() || e.defaultPrevented) return;
  if (e.altKey && !e.metaKey && !e.ctrlKey && !e.shiftKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) {
    if (e.target.closest?.("#main") && editing(e.target)) return;
    if (e.target.closest?.("#composer") && $("#prompt").value.includes("\n")) return; // (a message of several lines: the caret's)
    if (stepCard(e.key === "ArrowUp" ? -1 : 1)) e.preventDefault();
    return;
  }
  if (e.key === "Escape" && $("#app").classList.contains("tm-open") && !e.altKey && !e.metaKey && !e.ctrlKey) {
    if ($("#modal-root")?.children.length || document.querySelector(".pop-menu, .dd-menu, .word-pop, .lookup")) return;
    const a = document.activeElement;
    if (a && a.closest("#main") && (a.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName))) return; // (its input needs the key)
    if (a === $("#prompt") && $("#prompt").value) return;
    e.preventDefault();
    closePane();
  }
}

/* ---------- the chat column's width beside an open panel: its own, dragged on the resizer (main.js) ---------- */
export const TEACHER_MIN = 380, PANE_MIN = 420;
export function applyWidth() {
  const w = store.get("teacherWidth", null), app = $("#app");
  if (w && isTeacherMode()) app.style.setProperty("--tm-w", w + "px");
  else app.style.removeProperty("--tm-w");
}

/* ---------- narrow windows: one column, the chat or the panel ----------
   The rail stays on the chat's edge here too: a tick (the card on stage's) shows the panel again; the panel's "Back to
   chat" goes back. The top bar keeps its three buttons. */
export function showPane(on) {
  const app = $("#app"), a = document.activeElement;
  syncOpen(); // (a route go() just set opens the panel now, so its Back to chat can take the focus)
  app.classList.toggle("tm-pane", !!on && isOpenRoute());
  if (on) { fresh = null; paintRail(); }
  paintPlan();
  // (the switch hid the focus, the button pressed or the half it was in: it goes to the other half's)
  if (!a || a === document.body || !a.offsetParent) (on ? $("#tm-back") : $("#prompt"))?.focus();
}
/** The teacher opened something: in a narrow window, where the chat stays, its tick on the rail says it's new; and
    always (force) when it waits while the learner reads a result on stage. */
function markFresh(card, force = false) {
  if (!card || (!force && ($("#app").classList.contains("tm-pane") || !narrow()))) return;
  fresh = card.n != null ? ref(card) : null;
}
const narrow = () => matchMedia("(max-width: 900px)").matches;
/** What the teacher opened while the learner read a result: offered in the panel's head until they take it or go on. */
let offered = null; // {href, card, label}

/* ---------- the day whose cards show: the calendar in the chat's top bar ----------
   Today's by default. Picking another day shows that day's cards on the rail; with the panel open (or in a narrow
   window) its last card opens too. The choice holds until Tandem is left (the next visit starts on today). */
let cardDay = null; // "YYYY-MM-DD", or null for today
export const getCardDay = () => cardDay;
const dayName = (day) => new Date(day + "T12:00").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
const ALT = isMac ? "⌥" : "Alt+";
/** The day on show (a card's page says which, too): the button's title and its mark. Loads its cards for the rail. */
export function setCardDay(day, todayIs, picked = false) {
  // (the day of a card an earlier day left open, brought on stage from today's rail: the rail stays today's, which lists
  // it; unless the learner picked that day in the calendar)
  const live = days.get("today")?.live;
  if (!picked && !cardDay && day && day === live && live !== (todayIs || today())) day = null;
  const next = day && day !== (todayIs || today()) ? day : null, changed = next !== cardDay;
  cardDay = next;
  const b = $("#tm-days");
  if (b) { b.title = `Cards of: ${cardDay ? dayName(cardDay) : "Today"} (${ALT}↑ ${ALT}↓ move between them)`; b.classList.toggle("on", !!cardDay); }
  if (changed) { loadRail(); window.dispatchEvent(new CustomEvent("tandem-day")); }
}
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
/** A month's calendar under the button: days with cards can be picked (a dot marks them), today always. */
let picker = null;
function closePicker() { picker?.close(); }
async function openPicker(anchor) {
  if (picker) return closePicker();
  const cd = await api("/api/de/ag/cards").catch(() => null);
  if (!cd || picker) return;
  const has = new Map(cd.days.map((d) => [d.day, d.cards]));
  const first = cd.days.length ? cd.days[cd.days.length - 1].day : cd.today;
  const sel = cardDay || cd.today;
  let month = new Date(sel.slice(0, 7) + "-01T12:00");
  const el = document.createElement("div");
  el.className = "pop-menu date-pop";
  el.setAttribute("role", "dialog");
  el.setAttribute("aria-label", "Pick a day to see its cards");
  const paint = () => {
    const y = month.getFullYear(), m = month.getMonth(), ym = iso(month).slice(0, 7);
    const lead = (new Date(y, m, 1).getDay() + 6) % 7, n = new Date(y, m + 1, 0).getDate(); // (weeks start on Monday)
    const cells = Array.from({ length: lead }, () => `<span></span>`).concat(Array.from({ length: n }, (_, i) => {
      const day = `${ym}-${String(i + 1).padStart(2, "0")}`, cards = has.get(day) || 0, ok = cards || day === cd.today;
      return `<button type="button" class="date-day${day === sel ? " on" : ""}${day === cd.today ? " today" : ""}${cards ? " has" : ""}" data-day="${day}" ${ok ? "" : "disabled"}
        aria-label="${dayName(day)}${cards ? `, ${cards} card${cards === 1 ? "" : "s"}` : day === cd.today ? ", today" : ", no cards"}"${day === sel ? ` aria-current="date"` : ""}>${i + 1}</button>`;
    }));
    el.innerHTML = `<div class="date-head"><button type="button" class="icon-btn" data-step="-1" aria-label="Earlier month" ${ym <= first.slice(0, 7) ? "disabled" : ""}>${ICONS.arrowLeft}</button>
        <span>${month.toLocaleDateString("en-GB", { month: "long", year: "numeric" })}</span>
        <button type="button" class="icon-btn" data-step="1" aria-label="Later month" ${ym >= cd.today.slice(0, 7) ? "disabled" : ""}>${ICONS.arrowRight}</button></div>
      <div class="date-grid">${["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"].map((d) => `<i>${d}</i>`).join("")}${cells.join("")}</div>
      <div class="date-foot"><span class="muted">${cd.days.length ? "Days with cards are marked" : "No cards yet"}</span><button type="button" class="linklike" data-day="${cd.today}">Today</button></div>`;
  };
  const away = (e) => { if (!el.contains(e.target) && !anchor.contains(e.target)) close(); };
  const key = (e) => { if (e.key === "Escape") { e.stopPropagation(); close(); anchor.focus(); } };
  function close() {
    el.remove(); picker = null;
    anchor.setAttribute("aria-expanded", "false");
    document.removeEventListener("pointerdown", away, true);
    document.removeEventListener("keydown", key, true);
  }
  el.addEventListener("click", async (e) => {
    const step = e.target.closest("[data-step]"), dayBtn = e.target.closest("[data-day]");
    if (step && !step.disabled) {
      const s = step.dataset.step;
      month = new Date(month.getFullYear(), month.getMonth() + +s, 1, 12);
      paint(); // (the arrow is drawn anew: the focus goes to the new one, or to a day when that end is reached)
      return (el.querySelector(`[data-step="${s}"]:not([disabled])`) || el.querySelector(".date-day:not([disabled])"))?.focus();
    }
    if (!dayBtn || dayBtn.disabled) return;
    const day = dayBtn.dataset.day, narrow = matchMedia("(max-width: 900px)").matches;
    close();
    anchor.focus();
    setCardDay(day, cd.today, true);
    // (the panel open, or a narrow window, which has no room for the panel beside the rail: that day's last card opens)
    if (isOpenRoute() || narrow) {
      await loadRail();
      // (on another day, its last card of the teacher's: a page card of that day opens as today's card for the page, which
      // would take the rail back to today)
      const items = railItems().filter((x) => day === cd.today || !x.scope);
      if (items.length) openItem(items[items.length - 1], day);
    }
  });
  paint();
  picker = { close };
  anchor.after(el);
  anchor.setAttribute("aria-expanded", "true");
  document.addEventListener("pointerdown", away, true);
  document.addEventListener("keydown", key, true);
  el.querySelector(".date-day.on, .date-day.today")?.focus();
}

/* ---------- what the teacher opened ---------- */
const own = (k) => `ag.${pid()}.${k}`;
/** main.js, once the window's learner is known (their keys): the card on stage, as a reload found it. */
export function loadTeacherWindow() {
  loadStage();
  for (const k of ["opened", "left"]) ses.set(own(k), null); // (what the tabs kept before: no card is "closed" any more)
  syncOpen();
  if (isTeacherMode()) loadRail();
}
/** The teacher opened a page or a card (its tools, on the server: de.agentic {do: "open"}, or ag/state's screen for a
    window opened later): this window brings it on stage, once. A screen from hours ago isn't brought back. */
const SCREEN_FRESH = 6 * 3600;
export function showScreen(screen) {
  if (!screen?.href || !isTeacherMode()) return;
  const seen = +(ses.get(own("screen")) || 0);
  if (!(screen.at > seen) || Date.now() / 1000 - screen.at > SCREEN_FRESH) return;
  ses.set(own("screen"), String(screen.at));
  const c = screen.card && /^\d{4}-\d{2}-\d{2}$/.test(screen.card.day) ? { ...screen.card, page: !!screen.card.page, href: screen.href, title: screen.label || "", by: "teacher" } : null;
  if (c?.page) Object.assign(c, { scope: c.scope || pageKey(screen.href) });
  loadRailSoon(0);
  openInPanel(screen.href, { by: "teacher", card: c, label: screen.label || "" });
}
/** Tandem was reset (Settings): what this window kept about it goes (what was reported, shown; the card on stage, the
    day of cards on screen). */
export function forgetTandemWindow() {
  for (const k of ["upto", "opened", "screen", "left"]) ses.set(own(k), null);
  cardDay = null;
  for (const rec of asleep.values()) dropPage(rec.page);
  asleep.clear();
  for (const k of [...boxes.keys()]) if (k !== shown?.key) dropBox(k);
  stage = null;
  fresh = null;
  days.clear();
  scrolls.clear();
  pointing.clear();
  ses.set(STAGE, null);
  if (isTeacherMode() && isOpenRoute()) closePane({ force: true });
  loadRail();
  paintAll();
}

function onRouteChange(e) {
  // (the address the page on stage had until now, its own replaceState included: its card goes back to it. Only when it
  // is that page: two addresses set before the first hashchange came give the second an old one that was never drawn)
  if (shown && isTeacherMode() && e?.oldURL && shown.kind === "page" && !shown.starts) {
    const old = new URL(e.oldURL).hash;
    if (samePage(shown.card.scope, pageKey(old))) {
      hrefs.set(shown.key, old);
      // (a page that changed its own address, a rule's Exercises half: the server's address for its card follows, so
      // the teacher's open_card and the rail open it where it was)
      if (shown.card.href !== old && shown.card.day === today() && shown.card.n != null) pointCard(shown.card, old);
      shown.card.href = old;
    }
  }
  syncOpen();
  paintPlan();
  // (a report waiting for a step's lines to settle goes now: the learner left the page, or moved on)
  if (isTeacherMode() && armed) { clearTimeout(timer); armed = false; report(); }
}

/* ---------- reports: what the learner submitted ----------
   Each de.activity carries its signal, the line's class in the server's one table (agentic.py ACTIVITY): "done" (a
   submission with a result, a Check, a writing task's feedback, a conversation ended: asked for once the lines of that
   piece of work have come, a moment later), "handin" and "progress" (practice: a set or a batch finished, an answer;
   nothing is asked for, the Submit's count and the rail's ticks are brought up to date), "card" (one of the teacher's
   cards: the canvas reports it) and "none" (housekeeping). The server decides; this only asks. */
let timer = null, armed = false, armedAt = 0, chain = Promise.resolve();
// ms: a quiet this long after a submission's last line (the lines of one piece of work can come in two requests: a
// writing task's feedback, then its step; a conversation's end, then its exam part). Never longer than SETTLE_MAX after
// the first line: a stream of them still gets its report.
const SETTLE = 1500, SETTLE_MAX = 6000;
function onActivity(data) {
  if (!isTeacherMode() || data.profile !== pid()) return;
  if (data.signal === "handin" || data.signal === "progress") { loadRailSoon(1500); return refreshHandIn(600); }
  if (data.signal !== "done") return;
  // (submitted in a window of the manual course: not reported now; it goes with the next message, in silence)
  if (data.tandem === false) return refreshHandIn(600);
  refreshHandIn(600); // (a mixed review's end, or a submission on a page with practice on it)
  const now = Date.now();
  if (!armed) armedAt = now;
  clearTimeout(timer);
  armed = true;
  timer = setTimeout(() => { armed = false; report(); }, Math.max(0, Math.min(SETTLE, armedAt + SETTLE_MAX - now)));
}
function report() {
  chain = chain.then(async () => {
    try {
      const after = +(ses.get(own("upto")) || Date.now() / 1000);
      const r = await ag(`ag/report?after=${encodeURIComponent(after)}`);
      if (r.upto != null) ses.set(own("upto"), String(r.upto));
      // (the server counts it told once it reaches the teacher; its receipts are what the chat shows on the learner's side)
      if (r.text && isTeacherMode()) tell(r.text, agThread(), "app", { reported_upto: r.upto, receipts: r.receipts || [] });
    } catch (e) { console.warn("Teacher mode: no report", e); }
  });
}

/* ---------- submitting: the learner decides when the teacher hears of their practice ----------
   A page card of a practice page (a unit's steps, a grammar rule's exercises, a cheat sheet's practice, the word bank,
   a grammar card's exercises, Review, Vocabulary, a mixed review, the Grammar refresh, Listen & read and its texts) sends nothing by itself. Its own Submit, in the card's foot, says
   what it would send ("Submit · 12 exercises", the server's count: GET ag/handin), shown only while there is something
   new; the page offers the same quietly where it reaches a natural end (common.js handInSpot). Pressing either sends
   that page's work since it was last submitted (POST ag/handin: the server claims it, so a second press finds nothing)
   as one "[App]" message with one receipt, which opens this card, and the teacher replies once. Only the card on
   stage's: never what waits on the other cards. */
const HANDIN_KINDS = new Set(["unit", "grammar", "sheet", "explainer", "words", "review", "vocab", "mix", "refresh", "input"]);
let hand = { key: null, n: 0, label: "" }; // what the card on stage has to submit, as the server last said
// A Submit going ("busy") or just gone ("done", for a moment), and whose card it is: another card on stage meanwhile
// shows its own, not this one's.
let handState = { key: null, s: "" };
const stateOf = (card) => (card && handState.key === boxKey(card) ? handState.s : "");
let handTimer = null, handSeq = 0;
const secsAt = new Map(); // box key -> the page's own active time (pageSecs) at its last submission, or as it came on stage
let common = null; // language/js/common.js, for a page's own active time (pageSecs: less the time it slept behind)
import("/language/js/common.js").then((m) => { common = m; }).catch(() => {});
const pageSecsOf = (box) => (common && box ? common.pageSecs(box) : null);
/** The card whose work Submit would send: the page card on stage, while the panel shows it, when it is a practice page. */
// (a list of a kind's pages, the grammar cards' or the cheat sheets' bare address, explainer: or sheet:, names no page
// with work of its own: no Submit, and nothing asked)
const handScope = (scope) => HANDIN_KINDS.has(kindOf(scope)) && /^[a-z]+(?::[\w./-]+)?$/.test(String(scope));
const handCard = () => { const c = isTeacherMode() && isOpenRoute() && shown?.kind === "page" ? shown.card : null; return c && handScope(c.scope) ? c : null; };
/** Ask the server what the card on stage has to submit, after `wait` ms (a burst of answers asks once). It is the
    page's, whichever window the work was done in: the server's count is the same in every window. */
function refreshHandIn(wait = 400) {
  clearTimeout(handTimer);
  paintHandIn(); // (another card on stage: its button goes at once, until the server says)
  handTimer = setTimeout(async () => {
    const card = handCard(), seq = ++handSeq;
    if (!card) { hand = { key: null, n: 0, label: "" }; return paintHandIn(); }
    const key = boxKey(card);
    let next = { key, n: 0, label: "" };
    try {
      const r = await ag(`ag/handin?scope=${encodeURIComponent(card.scope)}`);
      next = { key, n: +r.n || 0, label: String(r.label || "") };
    } catch {} // (nothing known: nothing offered)
    if (seq !== handSeq) return; // (a later ask is on its way: the card on stage changed, or more was done)
    hand = next;
    paintHandIn();
  }, wait);
}
/** The card's Submit (its foot) and the page's own offers, as the card on stage stands: shown only while it has
    something new to submit (or one is going, or has just gone). While it goes it is aria-disabled, not disabled, so a
    keyboard press keeps its focus (handIn ignores it meanwhile); when it then hides, the focus goes to the card's page. */
function paintHandIn() {
  const card = handCard(), key = card ? boxKey(card) : null, mine = !!card && hand.key === key, n = mine ? hand.n : 0, st = stateOf(card);
  const show = !!card && (n > 0 || !!st);
  const label = mine ? hand.label : "", what = label ? `: ${label}` : "";
  const tip = `Submit what you did on this page since you last submitted it${what}. Your teacher replies once.`;
  for (const [k, box] of boxes) {
    const b = wrapOf(box).querySelector?.(":scope > .tm-card-foot .tm-handin");
    if (!b) continue;
    const on = show && k === key, had = document.activeElement === b;
    b.parentElement.hidden = !on;
    b.setAttribute("aria-disabled", st && on ? "true" : "false");
    b.innerHTML = !on ? "Submit" : st === "done" ? `${ICONS.check}Submitted` : st === "busy" ? "Submitting…"
      : `Submit${label ? `<span class="tm-handin-n">· ${esc(label)}</span>` : ""}`; // (the button's gap spaces them)
    b.setAttribute("aria-label", st === "done" ? "Submitted to your teacher" : st === "busy" ? "Submitting to your teacher" : `Submit to your teacher${what}`);
    b.title = tip;
    if (had && !on) box.focus?.();
  }
  const box = key ? boxes.get(key) : null;
  for (const x of document.querySelectorAll(".tm-handin-inline")) {
    const had = document.activeElement === x, on = show && !!box?.contains(x);
    x.hidden = !on;
    x.setAttribute("aria-disabled", st ? "true" : "false");
    x.textContent = st === "done" ? "Submitted" : "Submit to your teacher";
    x.title = tip;
    if (had && !on) wrapOf(box)?.querySelector(".tm-handin")?.focus();
  }
}
/** Submit the card on stage's work: one "[App]" message with its receipt (which opens this card), the page's active
    time since it was last submitted going with it (what the rows can't tell: answers midway). Nothing new: nothing is
    sent. The server's claim stands once the message carries it (handed_in, with the span it took). One that never goes
    (the send failed, or the message was dropped from the queue it waited in: Tandem left meanwhile) is let go at once
    (ag/handin/release), and the button offers the work again with a word why; one lost with the window (a reload while
    it waited) is let go by the server after a while. */
async function handIn() {
  const card = handCard();
  if (!card || handState.s === "busy" || stateOf(card)) return;
  const key = boxKey(card);
  handState = { key, s: "busy" };
  paintHandIn();
  let r = null;
  const now = pageSecsOf(boxes.get(key)), at = secsAt.get(key);
  try {
    r = await ag("ag/handin", { scope: card.scope, href: cardHref(card) || card.href,
      secs: now != null && at != null ? Math.max(0, Math.round(now - at)) : 0 });
  } catch (e) { toast(`Couldn't submit it: ${e.message}`); }
  if (r?.text && isTeacherMode()) {
    secsAt.set(key, now);
    hand = { key, n: 0, label: "" };
    // (the server counts it submitted once it reaches the teacher; its receipt is what the chat shows on the learner's side)
    const went = tell(r.text, agThread(), "app", { handed_in: [{ scope: r.scope, from: r.from, upto: r.upto }], receipts: r.receipts || [] });
    Promise.resolve(went).then(async (ok) => {
      if (ok !== false) return;
      try { await ag("ag/handin/release", { scope: r.scope, upto: r.upto }); } catch {}
      secsAt.set(key, at); // (its time goes with the next try)
      toast("Your submission didn't reach your teacher. It's there to submit again.");
      refreshHandIn(0);
      loadRailSoon(300);
    });
    handState = { key, s: "done" };
    paintHandIn();
    loadRailSoon(300);
    if ($("#app").classList.contains("tm-pane")) toast("Submitted to your teacher"); // (the chat, and its receipt, are out of sight)
    setTimeout(() => { if (handState.key === key) handState = { key: null, s: "" }; refreshHandIn(0); }, 2000);
    return;
  }
  if (r && !r.text) toast("Nothing new to submit from this page");
  handState = { key: null, s: "" };
  refreshHandIn(0);
}

/* ---------- start ---------- */
/** main.js, before the assistant and the first page: the mode as this window left it. */
export function initTeacherMode() {
  setHolder(holder);
  sayMode(ses.get(FLAG) === "1");
  if (ses.get(FLAG) === "1") {
    const app = $("#app");
    app.classList.add("teacher-mode", "show-assistant");
    app.classList.toggle("tm-open", isOpenRoute());
    applyWidth();
    paintPlan();
  }
  window.addEventListener("keydown", onKey);
  for (const t of ["pointerdown", "keydown"]) document.addEventListener(t, (e) => { if (e.target.closest?.("#view")) delete $("#app").dataset.tmBy; }, true);
  $("#tm-days")?.addEventListener("click", (e) => openPicker(e.currentTarget));
  setCardDay(null);
  // The page on stage says what it is: its card's name in the panel's head (the router clears it while the next one is
  // drawn). Not while a page is loading: one the learner already went on from may set its own then (holder.drawn).
  document.addEventListener("context-change", () => {
    const l = shown && isTeacherMode() && !routing() ? pageContext.get()?.label : null;
    if (!l) return;
    const v = l.replace(/^Deutsch · /, "");
    if (v !== shown.label) { shown.label = v; paintPane(); }
  });
  // (before main.js's own hashchange listener renders the next page, so the page being left can still be read)
  window.addEventListener("hashchange", onRouteChange);
  window.addEventListener("pagehide", () => { if (isTeacherMode() && shown) { saveScroll(shown.key); saveStage(); } }); // (a reload finds it scrolled as it was)
  window.navigation?.addEventListener("navigate", (e) => { traversing = e.navigationType === "traverse" ? e.destination.url : null; });
  // Any other sidebar item (or the brand) leaves Teacher mode, before the route changes; not the Dictionary's ⌘K
  // badge, which opens the lookup over the page and goes nowhere.
  document.addEventListener("click", (e) => {
    const a = e.target.closest("#nav .nav-item, #nav .brand");
    if (!a || !isTeacherMode() || e.target.closest("#nav-kbd-k")) return;
    if (a.getAttribute("href") === "#/de/tandem") return;
    leaveTeacherMode();
  }, true);
  // The narrow layout's way back; the panel's close; the card's Submit; the Plan; a plain view's way back to the card.
  // A link in the chat (a card's or a page's pill, a receipt, a link in a reply) opens in the panel, and takes you to it
  // in a narrow window.
  document.addEventListener("click", (e) => {
    if (!isTeacherMode()) return;
    if (e.target.closest("#tm-back")) return showPane(false);
    if (e.target.closest(".tm-handin, .tm-handin-inline")) return handIn();
    if (e.target.closest("#tm-close")) return closePane();
    if (e.target.closest("#tm-to-card")) return backToCard();
    if (e.target.closest("#tm-plan")) {
      // (the Plan is a view, not a card: pressed again, it gives the panel back to the card on stage, or closes it; in a
      // narrow window, with the chat the column showing, it shows the plan the panel still has)
      if (planShowing()) return backToCard();
      if (shown?.key === "plan" && isOpenRoute()) return showPane(true);
      if (openInPanel("#/de/tandem/plan")) showPane(true);
      return;
    }
    if (e.target.closest("#tm-offer")) { // (the teacher's card that waited while a result was read)
      const o = offered;
      offered = null;
      if (o && openInPanel(o.href, { card: o.card, label: o.label })) showPane(true);
      return paintPane();
    }
    const a = e.target.closest("#assistant a[href^='#/de']");
    if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    if (openInPanel(a.getAttribute("href"))) showPane(true);
  });
  document.addEventListener("server-event", (e) => {
    const { type, data } = e.detail;
    if (type === "de.activity") onActivity(data);
    if (type === "de.pg" && data.profile === pid() && String(data.session || "").startsWith("ag-")) loadRailSoon(300);
    if (type === "de.agentic" && data.profile === pid()) {
      if (data.do === "open") showScreen(data);
      else if (data.do === "refresh") { loadRailSoon(300); window.dispatchEvent(new CustomEvent("teacher-plan", { detail: { unit: data.unit } })); }
      else if (data.do === "handed") { refreshHandIn(300); loadRailSoon(600); } // (a page's work submitted, or let go, in any window)
    }
  });
  // A page put its offer to submit where it reached its end (common.js handInSpot): shown when there's something new.
  window.addEventListener("tandem-handin-spot", () => refreshHandIn(300));
  // A message from the app to the teacher (a report, a submission, the canvas's card): the rail's ticks say it.
  window.addEventListener("teacher-report", () => loadRailSoon(600));
}
/** From a plain view (the Plan, the Dictionary…): back to the card on stage, or the chat alone when there is none. */
function backToCard() {
  if (!stage) return closePane();
  if (stage.page) openInPanel(stage.href, { card: stage });
  else openInPanel(`#/de/tandem/cards/${stage.day}${stage.n != null ? `/${stage.n}` : ""}`, { card: stage });
}
