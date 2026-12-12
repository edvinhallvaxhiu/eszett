// App start: layout, theme, routes, the event stream and the assistant.
import { $, store, route, render, hydrateIcons, refreshBadges, setupFade, setupDropdowns, ICONS, APP, modKey, isMac } from "./core.js";
import { initAssistant, onAssistantEvent, resyncAssistant } from "./assistant.js";
import { connectEvents } from "./events.js";
import { initTeacherMode, loadTeacherWindow, isTeacherMode, applyWidth, TEACHER_MIN, PANE_MIN } from "./teacher-mode.js";

route(/^\/de$/, (v) => import("/language/js/today.js").then((m) => m.render(v)));
route(/^\/de\/path$/, (v) => import("/language/js/path.js").then((m) => m.render(v)));
// (Find my level: the placement test, offered on the course map and, early on, on Today)
route(/^\/de\/placement$/, (v) => import("/language/js/placement.js").then((m) => m.render(v)));
// (?try=<when>: a result taken then, which Tandem's receipt opens; ?part=<written|sprechen|schreiben|a set's id>: the
// page pointed at that part, its start ready for the learner's press: Tandem's teacher, tandem_know.py pruefung)
route(/^\/de\/level\/([A-Z]\d)(?:\?(?:try=(\d+)|part=([a-z0-9-]+)))?$/, // (any level: the page and the server know which exist)
   (v, L, at, part) => import("/language/js/path.js").then((m) => m.renderLevelTest(v, L, at, part)));
// (?part=: a step pointed at one of its parts, which the page opens ready to start: Tandem's teacher, tandem_know.py POINTABLE;
// the guided dialogue's with the help it shows, &help=; a grammar rule's Exercises or More practice, ?g=<rule>&part=)
route(/^\/de\/unit\/([a-z0-9-]+)(?:\/(\w+))?(?:\?(?:g=([a-z0-9-]+)(?:&part=(exercises|more))?|try=(\d+)|part=([\w-]+)(?:&help=(task|guide|model))?))?$/,
  (v, id, step, g, gpart, at, part, help) => import("/language/js/unit.js").then((m) => m.render(v, id, step, g, at, part || gpart, help)));
route(/^\/de\/words\/([A-Z]\d)(?:\/([a-z0-9-]+))?$/, (v, L, pack) => import("/language/js/wordbank.js").then((m) => m.render(v, L, pack)));
route(/^\/de\/review(?:\?(more|ahead|pick=[^#]*))?$/, (v, mode) => import("/language/js/review.js").then((m) => m.render(v, mode || "")));
route(/^\/de\/review\/cards$/, (v) => import("/language/js/review.js").then((m) => m.renderCards(v)));
// (?weak, ?units=…|levels=…&which=&amount=&kind=: an exercise started at once, as its buttons start it: Tandem's teacher)
route(/^\/de\/vocab(?:\?(.*))?$/, (v, q) => import("/language/js/vocab.js").then((m) => m.render(v, q || "")));
route(/^\/de\/dict(?:\/(.+))?$/, (v, word) => import("/language/js/dict.js").then((m) => m.render(v, word || "")));
// (raw: its query, a topic with "&" in it too, is read whole by the page's URLSearchParams)
route(/^\/de\/speak(?:\/([\w-]+))?(?:\?(.*))?$/, (v, sid, q) => import("/language/js/speak.js").then((m) => m.render(v, sid, q)), { raw: true });
route(/^\/de\/write(?:\/([\w-]+))?(?:\?(.*))?$/, (v, id, q) => import("/language/js/write.js").then((m) => m.render(v, id, q)));
// (?kind=&level=&topic=: a new text's form filled in; ?show=podcast&season=: the podcast first: Tandem's teacher, agentic.py page_label)
route(/^\/de\/input(?:\/([\w-]+))?(?:\?(.*))?$/, (v, id, q) => import("/language/js/input.js").then((m) => m.render(v, id, q || "")), { raw: true });
// (before the grammar point's route, which "sheets/a1" would match too; a sheet is a level, "a1", or a topic sheet's id)
// (a block's practice: ?n=&order= a run's size and order for that visit, ?show= its Questions or History tab; a sheet at a
// block, ?block=: Tandem's teacher, agentic.py page_label)
route(/^\/de\/grammar\/sheets\/([a-z0-9-]+)\/([a-z0-9-]+)\/practice(?:\?(.*))?$/, (v, sheet, block, q) => import("/language/js/sheet-practice.js").then((m) => m.render(v, sheet, block, q || "")));
route(/^\/de\/grammar\/sheets(?:\/([a-z0-9-]+))?(?:\?block=([a-z0-9-]+))?$/, (v, sheet, block) => import("/language/js/sheets.js").then((m) => m.render(v, sheet, block)));
route(/^\/de\/grammar\/cards(?:\/([a-z0-9-]+)(\/practice)?)?$/, (v, cid, practice) => import("/language/js/explainers.js").then((m) => m.render(v, cid, practice)));
route(/^\/de\/grammar(?:\/([a-z0-9-]+)\/([a-z0-9-]+)(?:\/(practice))?)?$/, (v, uid, gid, tab) => import("/language/js/grammar.js").then((m) => m.render(v, uid, gid, tab)));
route(/^\/de\/settings$/, (v) => import("/language/js/settings.js").then((m) => m.render(v)));
route(/^\/de\/level\/([A-Z]\d)\/exam\/([a-z0-9-]+)$/, (v, L, id) => import("/language/js/exam.js").then((m) => m.render(v, L, id)));
route(/^\/de\/tests$/, (v) => import("/language/js/tests.js").then((m) => m.renderInventory(v)));
// (?part=<part id>: the test pointed at that part, its Start ready for the learner's press: Tandem's teacher)
route(/^\/de\/tests\/([a-z0-9-]+)(?:\?part=([a-z0-9-]+))?$/, (v, id, part) => import("/language/js/tests.js").then((m) => m.renderTest(v, id, part)));
route(/^\/de\/tests\/([a-z0-9-]+)\/([a-z0-9-]+)(?:\?(.*))?$/, (v, id, part, q) => import("/language/js/tests.js").then((m) => m.renderPart(v, id, part, q)));
route(/^\/de\/mix\/([a-z0-9-]+)(?:\?try=(\d+))?$/, (v, id, at) => import("/language/js/mix.js").then((m) => m.render(v, id, at)));
// (today's questions on earlier grammar, each point back at spaced intervals: deutsch.py refresh_set)
route(/^\/de\/refresh$/, (v) => import("/language/js/refresh.js").then((m) => m.render(v)));
route(/^\/de\/progress$/, (v) => import("/language/js/progress.js").then((m) => m.render(v)));
route(/^\/de\/mind$/, (v) => import("/language/js/mind.js").then((m) => m.render(v)));
route(/^\/de\/mind\/wiki(?:\/(.+))?$/, (v, path) => import("/language/js/mindwiki.js").then((m) => m.render(v, path)));
// (Tandem's daily containers have their own address: the day's cards, in the panel beside the chat)
route(/^\/de\/playground\/ag-(\d{4})(\d{2})(\d{2})$/, (v, y, m, d) => { location.replace(`#/de/tandem/cards/${y}-${m}-${d}`); });
route(/^\/de\/playground(?:\/([\w-]+))?$/, (v, sid) => import("/language/js/playground.js").then((m) => m.render(v, sid)));
route(/^\/de\/drills(?:\/([\w-]+))?$/, (v, id) => import("/language/js/drills.js").then((m) => m.render(v, id)));
// Tandem (Teacher mode): the chat alone, or its plan in the panel; #/de/teacher is its old address.
route(/^\/de\/tandem(?:\/(plan))?$/, (v, sub) => import("/language/js/teacher.js").then((m) => m.render(v, sub)));
route(/^\/de\/tandem\/cards(?:\/(\d{4}-\d{2}-\d{2}))?(?:\/(\d+))?$/, (v, day, n) => import("/language/js/playground.js").then((m) => m.renderTandem(v, day, n)));
route(/^\/de\/teacher(?:\/(plan))?$/, (v, sub) => { location.replace("#/de/tandem" + (sub ? "/" + sub : "")); });

/* ---------- theme: system, light, dark ---------- */
const THEMES = ["system", "light", "dark"];
function applyTheme(t) {
  if (t === "system") delete document.documentElement.dataset.theme;
  else document.documentElement.dataset.theme = t;
  const b = $("#theme-toggle");
  b.innerHTML = ICONS[{ system: "monitor", light: "sun", dark: "moon" }[t]];
  b.title = `Theme: ${t} (click to change)`;
}

/* ---------- layout ---------- */
const WIDE_ENOUGH = 1280;
function setupLayout() {
  const app = $("#app");
  // Eszett: the page keeps its width. In a small window the assistant starts closed, and opening it hides the sidebar.
  const german = APP === "language";
  if (store.get("assistantOpen", german ? window.innerWidth >= WIDE_ENOUGH : true) === false) app.classList.remove("show-assistant");
  if (german) initTeacherMode(); // (this window's Teacher mode, as a reload left it: before the first page renders)
  if (store.get("navCollapsed", false)) app.classList.add("nav-collapsed");
  const w = store.get("assistantWidth", null);
  if (w && !german) app.style.setProperty("--as-w", w + "px");
  const fit = () => {
    if (!german) return;
    // A width they dragged to is kept while it fits; otherwise a share of the window.
    const dragged = store.get("assistantWidth", null);
    app.style.setProperty("--as-w", Math.round(dragged ? Math.min(dragged, Math.max(320, window.innerWidth * 0.45)) : Math.min(400, Math.max(320, window.innerWidth * 0.36))) + "px");
    // (Tandem with nothing open: the chat is the page, so the sidebar has room beside it)
    const beside = app.classList.contains("show-assistant") && !(app.classList.contains("teacher-mode") && !app.classList.contains("tm-open"));
    const tight = (!!window.desktopShell && window.innerWidth <= 900) || (window.innerWidth < 1200 && beside); // (900: app.css's narrow layout)
    if (tight !== app.classList.contains("nav-auto")) {
      app.classList.toggle("nav-auto", tight);
      app.classList.toggle("nav-collapsed", tight || store.get("navCollapsed", false));
    }
  };
  fit();
  window.addEventListener("resize", fit);
  new MutationObserver(fit).observe(app, { attributes: true, attributeFilter: ["class"] });
  $("#nav-collapse").onclick = () => { app.classList.toggle("nav-collapsed"); store.set("navCollapsed", app.classList.contains("nav-collapsed")); };
  if (window.desktopShell) setupTitleBar(app);
  document.addEventListener("click", (e) => {
    if (e.target.closest("[data-open-nav]")) { app.classList.remove("nav-collapsed"); store.set("navCollapsed", false); }
  });
  const resizer = $("#resizer");
  // (Teacher mode: the chat is on the left, so the resizer works mirrored, with a width of its own; a double click goes
  // back to the default share, about half the space beside the sidebar)
  if (german) resizer.addEventListener("dblclick", () => {
    if (isTeacherMode()) { store.set("teacherWidth", null); applyWidth(); return; }
    store.set("assistantWidth", 400); fit();
  });
  resizer.addEventListener("mousedown", (e) => {
    e.preventDefault();
    resizer.classList.add("dragging");
    const teacher = isTeacherMode(), left = $("#assistant").getBoundingClientRect().left;
    const move = (ev) => {
      if (teacher) {
        const width = Math.round(Math.max(TEACHER_MIN, Math.min(ev.clientX - left, window.innerWidth - left - 12 - PANE_MIN)));
        store.set("teacherWidth", width);
        return applyWidth();
      }
      const width = Math.min(Math.max(window.innerWidth - ev.clientX, 320), window.innerWidth * (german ? 0.45 : 0.6));
      app.style.setProperty("--as-w", width + "px");
      store.set("assistantWidth", Math.round(width));
    };
    const up = () => {
      resizer.classList.remove("dragging");
      window.removeEventListener("mousemove", move);
      window.removeEventListener("mouseup", up);
      window.dispatchEvent(new Event("resize"));
    };
    window.addEventListener("mousemove", move);
    window.addEventListener("mouseup", up);
  });
  let theme = store.get("theme", "system");
  applyTheme(theme);
  $("#theme-toggle").onclick = () => {
    theme = THEMES[(THEMES.indexOf(theme) + 1) % THEMES.length];
    store.set("theme", theme);
    applyTheme(theme);
  };
}

/* ---------- start ---------- */
hydrateIcons();
/* ---------- scrollbars: overlaid by the system, or in the layout (app.css) ----------
   Where the system draws scrollbars in the layout, the app draws its own thin ones; where it overlays them, it keeps
   its own. A probe that asks for the standard thin bar tells which: an overlaid one takes no width. Again when the
   window comes back, as plugging in a mouse can change it. */
function probeScrollbars() {
  const d = document.createElement("div");
  d.style.cssText = "position:absolute;top:-200px;left:-200px;width:100px;height:100px;overflow:scroll;scrollbar-width:thin;visibility:hidden";
  document.body.appendChild(d);
  document.documentElement.classList.toggle("classic-scroll", d.offsetWidth - d.clientWidth > 0);
  d.remove();
}
probeScrollbars();
window.addEventListener("focus", probeScrollbars);
setupLayout();
setupFade(document);
setupDropdowns();
// Eszett: whose window this is, before any page or the assistant asks the server for their data. Without it
// nothing starts: a request without a profile would read and write the first learner's progress.
const profileReady = APP !== "language" || await import("/language/js/profiles.js").then((m) => m.initProfile()).then(() => true, (e) => {
  $("#view").innerHTML = `<div class="page"><div class="empty-state"><h2>Couldn't load your profiles</h2><p>${String(e.message || e)}</p>
    <button class="btn primary" onclick="location.reload()">Try again</button></div></div>`;
  return false;
});
if (profileReady) {
  if (APP === "language") loadTeacherWindow(); // (Tandem's window state is the learner's: their keys, now they're known)
  connectEvents(onAssistantEvent, resyncAssistant);
  initAssistant();
  window.addEventListener("hashchange", render);
  render();
  refreshBadges();
  // ⌘K / Ctrl+K: the dictionary's quick lookup, over any page (language/static/js/lookup.js).
  if (APP === "language") window.addEventListener("keydown", (e) => {
    if (!modKey(e) || e.altKey || e.shiftKey || (isMac && e.ctrlKey) || e.key.toLowerCase() !== "k") return;
    e.preventDefault();
    import("/language/js/lookup.js").then((m) => m.toggleLookup());
  });
  const kHint = APP === "language" && $("#nav-kbd-k"); // (the shortcut, shown on the Dictionary's nav item; a click opens it too)
  if (kHint) {
    if (!isMac) kHint.textContent = "Ctrl K";
    kHint.addEventListener("click", (e) => { e.preventDefault(); e.stopPropagation(); import("/language/js/lookup.js").then((m) => m.toggleLookup()); });
  }
}

/* ---------- desktop window title bar ----------
   In the Mac app (desktop/), the sidebar, back and forward buttons sit beside the traffic lights,
   in place of the brand row; app.css keeps them their size whatever the page zoom. */
function setupTitleBar(app) {
  document.documentElement.classList.add("desktop-shell");
  const bar = document.createElement("div");
  bar.id = "title-bar";
  bar.innerHTML = `<button class="icon-btn" data-act="nav" title="Toggle sidebar">${ICONS.panelLeft}</button>
    <button class="icon-btn" data-act="back" title="Back (⌘[)">${ICONS.arrowLeft}</button>
    <button class="icon-btn" data-act="forward" title="Forward (⌘])">${ICONS.arrowRight}</button>`;
  document.body.appendChild(bar);
  const [nav, back, forward] = bar.querySelectorAll("button");
  nav.onclick = () => { app.classList.toggle("nav-collapsed"); store.set("navCollapsed", app.classList.contains("nav-collapsed")); };
  back.onclick = () => history.back();
  forward.onclick = () => history.forward();
  const paint = () => {
    back.disabled = !(window.navigation?.canGoBack ?? true);
    forward.disabled = !(window.navigation?.canGoForward ?? true);
  };
  window.navigation?.addEventListener("currententrychange", paint);
  window.addEventListener("hashchange", paint);
  paint();
  window.addEventListener("keydown", (e) => {
    // An editor already took ⌘[ / ⌘] (dedent / indent; CodeMirror only prevents the default): don't also leave the page.
    if (e.defaultPrevented || !e.metaKey || e.altKey || e.ctrlKey) return;
    if (e.key === "[") { e.preventDefault(); history.back(); }
    if (e.key === "]") { e.preventDefault(); history.forward(); }
  });
}
