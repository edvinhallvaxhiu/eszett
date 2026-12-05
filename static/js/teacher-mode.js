// Teacher mode (language/docs/AGENTIC.md): a layout, a thread and a server profile. While it is on, the chat is the page:
// the assistant panel fills the main area beside the sidebar, unboxed, in a centred reading column, and shows the
// teacher's one endless conversation ("ag:<profile>") whatever page is open. #view, the router's page area, is the
// content: on #/de/tandem nothing is open and it is hidden; any other route (a unit step the teacher showed, its card
// canvas, the plan at #/de/tandem/plan) opens it as a floating panel beside the chat (`tm-open`), with a slim header
// whose close goes back to #/de/tandem. Like a chat app with artifacts.
// The mode belongs to the window (sessionStorage, so a reload keeps it): the sidebar's Teacher item turns it on (the
// route #/de/tandem), any other sidebar item or the chat's close button turns it off.
//
// While it is on, this module also tells the teacher what the learner finished ("[App] …" from GET ag/report, a
// moment after the server's de.activity events) and when they left something the teacher opened without finishing it.
import { $, api, store, pageContext, go, isMac } from "./core.js";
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
/** The panel's close: back to the chat alone (leaving what was open, which may be reported as unfinished). */
export function closePane() { go("#/de/tandem"); }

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
    // (not inside a card's own text box, where the keys move the caret; the composer keeps them for the cards)
    if (e.target.closest?.("#main") && (e.target.tagName === "TEXTAREA" || e.target.isContentEditable)) return;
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
  const app = $("#app");
  app.classList.toggle("tm-pane", !!on);
  if (on) $("#tm-show")?.classList.remove("fresh");
}
/** The teacher opened something: in a narrow window the chat stays, and its "Show exercise" says there's something new. */
function markFresh() { if (!$("#app").classList.contains("tm-pane")) $("#tm-show")?.classList.add("fresh"); }

/* ---------- what the teacher opened, and leaving it unfinished ---------- */
const own = (k) => `ag.${pid()}.${k}`;
let opened = null; // {href, label, at, reported}: the page or card the teacher's last show or card block opened
function loadOpened() { try { opened = JSON.parse(ses.get(own("opened")) || "null"); } catch { opened = null; } }
function saveOpened() { ses.set(own("opened"), opened ? JSON.stringify(opened) : null); }
/** assistant.js: a show or card block opened href (label: what the chat line called it). */
export function noteOpened(href, label) {
  opened = { href, label, at: Date.now() };
  saveOpened();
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
export function noteReported() { if (opened) { opened = null; saveOpened(); } }

const pathOf = (h) => String(h || "").replace(/^#/, "").split("?")[0].replace(/\/+$/, "");
/** Leaving: the new route is neither what was opened nor a page inside it (a unit's step tabs are the unit's). */
// (moving between the teacher's cards, any day's, in the panel isn't leaving them: closing the panel is)
const leaves = (from, to) => {
  const a = pathOf(from), b = pathOf(to), cards = "/de/tandem/cards";
  if ((a === cards || a.startsWith(cards + "/")) && (b === cards || b.startsWith(cards + "/"))) return false;
  if (b === "/de/tandem/plan") return false; // (a glance at the plan: what was open is left when the panel closes)
  return !(b === a || b.startsWith(a + "/"));
};

/** The page's own context as the teacher would have seen it, in a few lines (its answer key left out). */
function contextSummary(ctx) {
  if (!ctx) return "";
  const lines = Object.entries(ctx.context || {})
    .filter(([k, v]) => v !== "" && v != null && !["key", "learner_mind", "unit_file"].includes(k))
    .map(([k, v]) => `${k.replace(/_/g, " ")}: ${(typeof v === "string" ? v : JSON.stringify(v)).replace(/\s+/g, " ").slice(0, 240)}`);
  const text = lines.join("\n");
  return text.length > 1500 ? text.slice(0, 1500) + "…" : text;
}

function onRouteChange() {
  syncOpen();
  if (!isTeacherMode() || !opened) return;
  if (!leaves(opened.href, location.hash)) return;
  const was = opened, ctx = pageContext.get(); // (still the page being left: main.js renders the next one after this)
  opened = null;
  saveOpened();
  // (the teacher's card canvas is "your teacher's card"; a course page by its own label)
  const label = (/\/playground\/ag-/.test(was.href) ? was.label : ctx?.label || was.label || "the page").replace(/^Deutsch · /, "");
  const summary = contextSummary(ctx);
  // A step just finished reports itself a moment later (the 1.5 s below): only once that's settled is it "unfinished".
  afterReports(() => {
    if (!isTeacherMode() || lastReportAt > was.at) return;
    tell(`[App] The learner left ${label} without finishing.` + (summary ? `\nWhat the page showed when they left:\n${summary}` : ""), agThread(), "app");
  });
}

/* ---------- reports: what the learner finished ---------- */
let timer = null, armed = false, inflight = 0, chain = Promise.resolve(), lastReportAt = 0;
function onActivity(data) {
  if (!isTeacherMode() || data.profile !== pid()) return;
  // (a step's lines arrive together: wait until they've stopped for 1.5 s)
  clearTimeout(timer);
  armed = true;
  timer = setTimeout(() => { armed = false; report(); }, 1500);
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
        tell(r.text, agThread(), "app");
      }
    } catch (e) { console.warn("Teacher mode: no report", e); }
  }).finally(() => { inflight--; flushWaiting(); });
}
// What waits for the reports to settle: a step finished just before the route changed is still on its way (its POST,
// then the event, then the 1.5 s), so the check is made 1.7 s on, and after any report still being asked for.
const waiting = [];
function afterReports(fn) { waiting.push(fn); setTimeout(() => { waiting.includes(fn) && (fn.due = true); flushWaiting(); }, 1700); }
function flushWaiting() {
  if (armed || inflight > 0) return;
  for (const fn of waiting.filter((f) => f.due)) { waiting.splice(waiting.indexOf(fn), 1); fn(); }
}

/* ---------- start ---------- */
/** main.js, before the assistant and the first page: the mode as this window left it. */
export function initTeacherMode() {
  loadOpened();
  if (ses.get(FLAG) === "1") {
    const app = $("#app");
    app.classList.add("teacher-mode", "show-assistant");
    app.classList.toggle("tm-open", isOpenRoute());
    applyWidth();
  }
  window.addEventListener("keydown", onKey);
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
  // The narrow layout's switch, and a chat line that opened something takes you to it there.
  document.addEventListener("click", (e) => {
    if (e.target.closest("#tm-show")) return showPane(true);
    if (e.target.closest("#tm-back")) return showPane(false);
    if (e.target.closest("#tm-close")) return closePane();
    if (e.target.closest("#tm-plan")) return go(location.hash === "#/de/tandem/plan" ? "#/de/tandem" : "#/de/tandem/plan");
    if (e.target.closest(".tm-line[href]") && isTeacherMode()) showPane(true);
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
