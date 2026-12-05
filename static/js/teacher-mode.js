// Teacher mode (language/docs/AGENTIC.md): a layout, a thread and a server profile. While it is on, the chat is the page:
// the assistant panel fills the main area beside the sidebar, unboxed, in a centred reading column, and shows the
// teacher's one endless conversation ("ag:<profile>") whatever page is open. #view, the router's page area, is the
// content: on #/de/tandem nothing is open and it is hidden; any other route (a unit step the teacher showed, its card
// canvas, the plan at #/de/tandem/plan) opens it as a floating panel beside the chat (`tm-open`), with a slim header
// whose close goes back to #/de/tandem. Like a chat app with artifacts.
// The mode belongs to the window (sessionStorage, so a reload keeps it): the sidebar's Teacher item turns it on (the
// route #/de/tandem), any other sidebar item or the chat's close button turns it off.
//
// While it is on, this module also tells the teacher what the learner completed ("[App] …" from GET ag/report, a moment
// after a de.activity event whose signal says so: agentic.py ACTIVITY). Progress on the way (words saved midway, an
// answer) and closing what the teacher opened send nothing: they go with the learner's next message.
import { $, api, store, pageContext, go, isMac, ICONS } from "./core.js";
import { tell, updateContextChip } from "./assistant.js";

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
  return true;
}
/** Whether the mode was turned on since the page last asked (each entry calls ag/enter once). */
export function takeEntered() { const was = justEntered; justEntered = false; return was; }

/** Turn it off. closePanel: the panel's close button (the panel closes too); else it is as the learner left it. */
export function leaveTeacherMode({ closePanel = false } = {}) {
  if (!isTeacherMode()) return;
  ses.set(FLAG, null);
  ses.set(own("opened"), null);
  opened = null;
  clearTimeout(timer); // (a report waiting to be asked for isn't: Tandem is off, nobody would hear it)
  armed = false;
  apply(false, closePanel);
  if (closePanel && /^#\/de\/(tandem|teacher)(\/|$)/.test(location.hash)) go("#/de");
}

function apply(on, closePanel = false) {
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
  updateContextChip();
  window.dispatchEvent(new Event("resize")); // (main.js fit(): the sidebar folds away beside a wide chat in a small window)
}

/* ---------- something open: the content panel beside the chat ---------- */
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
  paintPaneTitle();
}
/** The panel's header: the label of the page in it. */
function paintPaneTitle() {
  const t = $("#tm-pane-title");
  if (!t) return;
  t.textContent = isTeacherMode() && isOpenRoute() ? (pageContext.get()?.label || "").replace(/^Deutsch · /, "") : "";
  const alt = isMac ? "⌥" : "Alt+";
  t.title = /^#\/de\/tandem\/cards/.test(location.hash) ? `${alt}↑ ${alt}↓ previous and next card · Esc closes` : "Esc closes";
}
/** The top bar's Plan says whether the plan is what the panel shows. */
function paintPlan() { $("#tm-plan")?.setAttribute("aria-pressed", String(isTeacherMode() && /^#\/de\/tandem\/plan\/?$/.test(location.hash))); }
/** The panel's close: back to the chat alone (leaving what was open, which may be reported as unfinished). The panel
    hides now, so the focus, which was in it, goes to the composer. */
export function closePane() { go("#/de/tandem"); syncOpen(); setTimeout(() => $("#prompt")?.focus(), 0); }

/* ---------- the day's cards: Alt+↑ / Alt+↓, and Esc ----------
   Whoever shows the day's cards says how to move between them (setCardNav): the chat page's rail (teacher.js) opens one
   in the panel; the canvas in the panel (playground.js) brings the previous or next onto its stage. Esc closes the panel
   when nothing in it needs the key. */
let cardNav = null;
export function setCardNav(nav) { cardNav = nav; }
const editing = (el) => !!el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));
function onKey(e) {
  if (!isTeacherMode() || e.defaultPrevented) return;
  if (e.altKey && !e.metaKey && !e.ctrlKey && !e.shiftKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) {
    // (not inside a card's own field, where the keys move the caret or open a select; the composer keeps them for the cards)
    if (e.target.closest?.("#main") && editing(e.target)) return;
    if (!cardNav) return;
    e.preventDefault();
    cardNav.step(e.key === "ArrowUp" ? -1 : 1);
    return;
  }
  if (e.key === "Escape" && $("#app").classList.contains("tm-open") && !e.altKey && !e.metaKey && !e.ctrlKey) {
    if ($("#modal-root")?.children.length || document.querySelector(".pop-menu, .dd-menu, .word-pop, .lookup")) return;
    if (editing(document.activeElement) && document.activeElement.closest("#main")) return; // (its input needs the key)
    if (document.activeElement === $("#prompt") && $("#prompt").value) return;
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

/* ---------- narrow windows: one column, the chat or the pane ---------- */
export function showPane(on) {
  const app = $("#app"), a = document.activeElement;
  syncOpen(); // (a route go() just set opens the panel now, so its Back to chat can take the focus)
  app.classList.toggle("tm-pane", !!on);
  if (on) $("#tm-show")?.classList.remove("fresh");
  // (the switch hid the focus, the button pressed or the half it was in: it goes to the other half's switch)
  if (!a || a === document.body || !a.offsetParent) (on ? $("#tm-back") : $("#tm-show")?.offsetParent ? $("#tm-show") : $("#prompt"))?.focus();
}
/** The teacher opened something: in a narrow window the chat stays, and its "Show exercise" says there's something new. */
function markFresh() { if (!$("#app").classList.contains("tm-pane")) $("#tm-show")?.classList.add("fresh"); }

/* ---------- the day whose cards show: the calendar in the chat's top bar ----------
   Today's by default. Picking another day shows that day's cards: on the rail while nothing is open, in the panel
   while something is. The choice holds until Tandem is left (the next visit starts on today). */
let cardDay = null; // "YYYY-MM-DD", or null for today
export const getCardDay = () => cardDay;
const dayName = (day) => new Date(day + "T12:00").toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
/** The day on show (a card's page says which, too): the button's title and its mark. Tells the rail when it changed. */
export function setCardDay(day, today) {
  const next = day && day !== today ? day : null, changed = next !== cardDay;
  cardDay = next;
  const b = $("#tm-days");
  if (b) { b.title = `Cards of: ${cardDay ? dayName(cardDay) : "Today"}`; b.classList.toggle("on", !!cardDay); }
  if (changed) window.dispatchEvent(new CustomEvent("tandem-day"));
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
  el.addEventListener("click", (e) => {
    const step = e.target.closest("[data-step]"), day = e.target.closest("[data-day]");
    if (step && !step.disabled) {
      const s = step.dataset.step;
      month = new Date(month.getFullYear(), month.getMonth() + +s, 1, 12);
      paint(); // (the arrow is drawn anew: the focus goes to the new one, or to a day when that end is reached)
      return (el.querySelector(`[data-step="${s}"]:not([disabled])`) || el.querySelector(".date-day:not([disabled])"))?.focus();
    }
    if (!day || day.disabled) return;
    // (a narrow window has no rail: the day's cards open in the panel, which takes the window and the focus)
    const narrow = matchMedia("(max-width: 900px)").matches;
    close();
    anchor.focus(); // (narrow: the panel hides it, and showPane moves the focus on)
    setCardDay(day.dataset.day, cd.today);
    // (something open: that day's cards take the panel; nothing open: the rail shows them)
    if (isOpenRoute() || narrow) {
      go(day.dataset.day === cd.today ? "#/de/tandem/cards" : `#/de/tandem/cards/${day.dataset.day}`);
      if (narrow) showPane(true);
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

/* ---------- what the teacher opened, and leaving it unfinished ---------- */
const own = (k) => `ag.${pid()}.${k}`;
let opened = null; // {href, label, at, reported}: the page or card the teacher last opened (de.agentic do: open)
/** main.js, once the window's learner is known (their keys): what the teacher opened, and left, as a reload found it. */
export function loadTeacherWindow() { try { opened = JSON.parse(ses.get(own("opened")) || "null"); } catch { opened = null; } left = ses.get(own("left")) || null; }
function saveOpened() { ses.set(own("opened"), opened ? JSON.stringify(opened) : null); }
/** The page or card the teacher last opened (de.agentic do: open): href, and label, what the server called it. */
function noteOpened(href, label) {
  opened = { href, label, at: Date.now() };
  saveOpened();
  setLeft(null);
  markFresh();
}
/** The teacher opened a page or a card (its tools, on the server: de.agentic {do: "open"}, or ag/state's screen for a
    window opened later): this window shows it, once, and keeps it as what the teacher opened. A screen from hours ago
    isn't brought back. */
const SCREEN_FRESH = 6 * 3600;
export function showScreen(screen) {
  if (!screen?.href || !isTeacherMode()) return;
  const seen = +(ses.get(own("screen")) || 0);
  if (!(screen.at > seen) || Date.now() / 1000 - screen.at > SCREEN_FRESH) return;
  ses.set(own("screen"), String(screen.at));
  noteOpened(screen.href, screen.label || "");
  if (location.hash !== screen.href) go(screen.href);
}
/** A report about the learner's work reached the teacher: what it opened isn't left unfinished. */
export function noteReported() { if (opened) { opened = null; saveOpened(); } setLeft(null); }
/* Closing what the teacher opened sends nothing: the learner may close a page or a card whenever they like. What was
   left goes with their next message instead, as a line of the chat page's context (teacher.js), until something else
   is opened or reported. */
let left = null; // the label of what the teacher opened and the learner closed without a result
function setLeft(label) { left = label || null; ses.set(own("left"), left); }
/** Tandem was reset (Settings): what this window kept about it goes (what was reported, opened, shown, left; the day of
    cards on screen). */
export function forgetTandemWindow() {
  for (const k of ["upto", "opened", "screen", "left"]) ses.set(own(k), null);
  opened = null;
  left = null;
  cardDay = null;
}
export const leftNote = () => (left ? `The learner closed "${left}", which you opened, without finishing it. No need to mention it unless it matters for what's next.` : "");

const pathOf = (h) => String(h || "").replace(/^#/, "").split("?")[0].replace(/\/+$/, "");
/** Leaving: the new route is neither what was opened nor a page inside it (a unit's step tabs are the unit's). */
// (moving between the teacher's cards, any day's, in the panel isn't leaving them: closing the panel is)
const leaves = (from, to) => {
  const a = pathOf(from), b = pathOf(to), cards = "/de/tandem/cards";
  if ((a === cards || a.startsWith(cards + "/")) && (b === cards || b.startsWith(cards + "/"))) return false;
  if (b === "/de/tandem/plan") return false; // (a glance at the plan: what was open is left when the panel closes)
  if (a === "/de") return b !== a; // (Today is one page: every route is inside "/de")
  return !(b === a || b.startsWith(a + "/"));
};

function onRouteChange() {
  syncOpen();
  paintPlan();
  // (a report waiting for a step's lines to settle goes now: the learner left the page, or moved on)
  if (isTeacherMode() && armed) { clearTimeout(timer); armed = false; report(); }
  if (!isTeacherMode() || !opened) return;
  if (!leaves(opened.href, location.hash)) return;
  const was = opened, ctx = pageContext.get(); // (still the page being left: main.js renders the next one after this)
  opened = null;
  saveOpened();
  // (a card by the title the server gave it, not the canvas's "Your cards · …"; a course page by its own label)
  const isCard = /^#?\/de\/tandem\/cards\//.test(was.href);
  const label = ((isCard ? was.label || ctx?.label : ctx?.label || was.label) || "the page").replace(/^Deutsch · /, "");
  // A step just finished reports itself a moment later (SETTLE below): only once that's settled is it "unfinished".
  afterReports(() => { if (isTeacherMode() && !(lastReportAt > was.at) && !opened) { setLeft(label); pageContext.changed(); } });
}

/* ---------- reports: what the learner completed ----------
   Each de.activity carries its signal, the line's class in the server's one table (agentic.py ACTIVITY): "done" (the
   learner completed something: asked for once the lines of that piece of work have come, a moment later), "progress"
   (a few words saved, an answer: asked for too, later, only so that a section of the current unit crossing its bar is
   heard of; for progress alone the server answers nothing, and it goes with the learner's next message), "card" (one of
   the teacher's cards: the canvas reports it) and "none" (housekeeping). The server decides; this only asks. */
let timer = null, armed = false, armedWait = 0, armedAt = 0, inflight = 0, chain = Promise.resolve(), lastReportAt = 0;
// ms: a quiet this long after a completion's last line (the lines of one piece of work can come in two requests: a
// writing task's feedback, then its step; a conversation's end, then its exam part), and after an answer (they come one
// after another). Never longer than SETTLE_MAX after the first line: a stream of them still gets its report.
const SETTLE = { done: 1500, progress: 2500 }, SETTLE_MAX = 6000;
function onActivity(data) {
  if (!isTeacherMode() || data.profile !== pid()) return;
  const wait = SETTLE[data.signal];
  if (!wait) return;
  // (progress after a completion doesn't put the completion's report off; a completion after progress goes sooner)
  if (armed && armedWait < wait) return;
  const now = Date.now();
  if (!armed) armedAt = now;
  clearTimeout(timer);
  armed = true;
  armedWait = wait;
  timer = setTimeout(() => { armed = false; report(); }, Math.max(0, Math.min(wait, armedAt + SETTLE_MAX - now)));
}
function report() {
  inflight++;
  chain = chain.then(async () => {
    try {
      const after = +(ses.get(own("upto")) || Date.now() / 1000);
      const r = await ag(`ag/report?after=${encodeURIComponent(after)}`);
      if (r.upto != null) ses.set(own("upto"), String(r.upto));
      if (r.text && isTeacherMode()) {
        lastReportAt = Date.now();
        noteReported();
        // (the server counts it told once it reaches the teacher; its receipts are what the chat shows on the learner's side)
        tell(r.text, agThread(), "app", { reported_upto: r.upto, receipts: r.receipts || [] });
      }
    } catch (e) { console.warn("Teacher mode: no report", e); }
  }).finally(() => { inflight--; flushWaiting(); });
}
// What waits for the reports to settle: a step finished just before the route changed is still on its way (its POST,
// then the event, then SETTLE), so the check is made 1.7 s on, once no report waits to be asked for (armed) or is
// being asked for.
const waiting = [];
function afterReports(fn) { waiting.push(fn); setTimeout(() => { waiting.includes(fn) && (fn.due = true); flushWaiting(); }, 1700); }
function flushWaiting() {
  if (armed || inflight > 0) return;
  for (const fn of waiting.filter((f) => f.due)) { waiting.splice(waiting.indexOf(fn), 1); fn(); }
}

/* ---------- start ---------- */
/** main.js, before the assistant and the first page: the mode as this window left it. */
export function initTeacherMode() {
  if (ses.get(FLAG) === "1") {
    const app = $("#app");
    app.classList.add("teacher-mode", "show-assistant");
    app.classList.toggle("tm-open", isOpenRoute());
    applyWidth();
    paintPlan();
  }
  window.addEventListener("keydown", onKey);
  $("#tm-days")?.addEventListener("click", (e) => openPicker(e.currentTarget));
  document.addEventListener("context-change", paintPaneTitle);
  // (before main.js's own hashchange listener renders the next page, so the page being left can still be read)
  window.addEventListener("hashchange", onRouteChange);
  // Any other sidebar item (or the brand) leaves Teacher mode, before the route changes.
  document.addEventListener("click", (e) => {
    const a = e.target.closest("#nav .nav-item, #nav .brand");
    if (!a || !isTeacherMode()) return;
    if (a.getAttribute("href") === "#/de/tandem") return;
    leaveTeacherMode();
  }, true);
  // The narrow layout's switch, and a pill in the chat (a card, a page the teacher opened) takes you to it there.
  document.addEventListener("click", (e) => {
    if (e.target.closest("#tm-show")) return showPane(true);
    if (e.target.closest("#tm-back")) return showPane(false);
    if (e.target.closest("#tm-close")) return closePane();
    if (e.target.closest("#tm-plan")) return go(location.hash === "#/de/tandem/plan" ? "#/de/tandem" : "#/de/tandem/plan");
    if (e.target.closest(".tm-pill[href], .receipt[href]") && isTeacherMode()) showPane(true);
  });
  document.addEventListener("server-event", (e) => {
    const { type, data } = e.detail;
    if (type === "de.activity") onActivity(data);
    if (type === "de.agentic" && data.profile === pid()) {
      if (data.do === "open") showScreen(data);
      else if (data.do === "refresh") window.dispatchEvent(new CustomEvent("teacher-plan", { detail: { unit: data.unit } }));
    }
  });
  // A message from the app to the teacher (a report, the canvas's card): what was opened has been reported.
  window.addEventListener("teacher-report", () => { lastReportAt = Date.now(); noteReported(); });
}
