// Teacher mode (language/docs/AGENTIC.md): a layout, a thread and a server profile. While it is on, the chat is the page:
// the assistant panel fills the main area beside the sidebar, unboxed, in a centred reading column, and shows the
// teacher's one endless conversation ("ag:<profile>") whatever page is open. #view, the router's page area, is the
// content: on #/de/tandem nothing is open and it is hidden; any other route (a unit step the teacher showed, its card
// canvas, the plan at #/de/tandem/plan) opens it as a panel beside the chat (`tm-open`), with a slim header of tabs, one
// for each thing open there, and a close that goes back to #/de/tandem and keeps the tabs. Like a chat app with artifacts.
// The mode belongs to the window (sessionStorage, so a reload keeps it): the sidebar's Teacher item turns it on (the
// route #/de/tandem), any other sidebar item or the chat's close button turns it off.
//
// While it is on, this module also tells the teacher what the learner handed in: a submission (a Check, a writing task's
// feedback, a conversation ended: "[App]" from GET ag/report, a moment after a de.activity event whose signal says so,
// agentic.py ACTIVITY), and a practice page's work when the learner presses Hand in (POST ag/handin, the panel header's
// button and the page's own offer at its natural end). Practice itself (answers, a set or a batch finished, a section
// crossing its bar) and closing what the teacher opened send nothing: the learner decides when to hand it in, and what
// they didn't goes with their next message, seen in passing.
import { $, api, store, pageContext, go, isMac, ICONS, esc, toast, setHolder, sleepPage, dropPage, leavingNote, routing, onPark } from "./core.js";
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
  clearTimeout(timer); // (a report waiting to be asked for isn't: Tandem is off, nobody would hear it)
  armed = false;
  clearTimeout(handTimer);
  hand = { key: null, n: 0, label: "" };
  putTabsAway();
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
    if (!on) app.classList.remove("tm-open", "tm-kept");
    syncOpen();
    applyWidth();
  });
  // (the panel's content is the tab in front's: #view is its tabpanel in Tandem, and the plain page area elsewhere)
  const view = $("#view");
  if (on) view.setAttribute("role", "tabpanel");
  else { view.removeAttribute("role"); view.removeAttribute("aria-labelledby"); }
  paintPlan();
  paintStrip();
  paintHandIn();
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
  // (tm-kept: the panel is closed with tabs in it, which "Show exercise" opens again)
  app.classList.toggle("tm-kept", isTeacherMode() && !open && tabs.length > 0);
  if (app.classList.contains("tm-open") === open) return;
  keepScroll(() => {
    app.classList.toggle("tm-open", open);
    if (!open) app.classList.remove("tm-pane");
  });
}
/** The top bar's Plan says whether the plan is what the panel shows. */
function paintPlan() { $("#tm-plan")?.setAttribute("aria-pressed", String(isTeacherMode() && isOpenRoute() && shownTab?.key === "plan")); }
/** The panel's close: back to the chat alone. Its tabs stay, asleep or to be drawn again, for when it opens again; what
    the teacher opened isn't left by it. The panel hides now, so the focus, which was in it, goes to the composer. A
    page that runs something live (a speaking session) isn't left behind: the learner hears why (force: it goes). */
export function closePane({ force = false } = {}) {
  const note = force ? "" : leavingNote();
  if (note) { toast(note); return false; }
  go("#/de/tandem");
  syncOpen();
  setTimeout(() => $("#prompt")?.focus(), 0);
  return true;
}

/* ---------- the panel's tabs ----------
   Each thing open in the panel is a tab in its header: a course page, the teacher's cards (one tab for the canvas, any
   day, any card), the Plan. At most four; a fifth pushes out the one used least recently (never the one in front).
   The router draws each tab's page in a box of its own inside #view (core.js setHolder): the page in front before goes
   behind, asleep when it can (the canvas, a grammar rule, a cheat sheet, a unit's words and grammar), so what was typed,
   picked and scrolled is there when it comes forward; any other is drawn again at its address, scrolled back to where it
   was. Opening something already in a tab brings that tab forward (at the new address, when it has one); what the
   teacher opens, a pill or a receipt in the chat, the Plan and the card rail open in a tab of their own; a link inside a
   page stays in its tab (another step of the same unit) or replaces its content (the learner went on), unless what it
   leads to already has a tab. The tabs and the one in front survive a reload (this window's, this learner's) and go when
   Tandem is reset or the learner changes. */
const MAX_TABS = 4;
let tabs = []; // [{id, key, href, label, used, teacher, opened, fresh, scroll}], in the strip's order
let frontId = null; // the tab the panel shows, and shows again when it is opened again
let shownTab = null; // the tab whose page the router last drew while the panel was open (null: the panel is closed)
let intent = null; // {href, id}: the next route opens that tab (it came from outside the panel)
let focusTo = null; // the tab whose button takes the focus when the strip is drawn again (it was picked, or the one in front closed)
let traversing = null; // the address Back or Forward is going to (the history's: the Navigation API says so)
const boxes = new Map(); // tab id -> its box in #view
const asleep = new Map(); // tab id -> the page asleep in its box (core.js sleepPage, with the address it slept at)
let baseBox = null; // the box of Tandem's own page while the panel is closed (teacher.js: the chat alone)

/** What a tab holds: the one place that says when two addresses are the same thing, which then share a tab. The
    teacher's cards are one thing (any day, any card); a unit is one across its steps; a grammar rule is one with its
    practice, a cheat sheet one with its blocks' practice; a word bank level one across its packs; Review one; the Speak
    page's lobby one, and each speaking session its own (its address says which: what it was started with); each Write
    task, text, mixed review, level test, level exam and practice test its own. null: not a tab (the chat alone). */
export function tabKey(hash) {
  const [path, query = ""] = String(hash || "").replace(/^#/, "").split("?");
  const [a = "", b = "", c = "", d = ""] = path.replace(/\/+$/, "").split("/").slice(2);
  switch (a) {
    case "": return "today";
    case "tandem": case "teacher": return b === "cards" ? "cards" : b === "plan" ? "plan" : null;
    case "playground": return /^ag-\d{8}$/.test(b) ? "cards" : `playground:${b}`; // (a day's container goes to its cards)
    case "grammar": return b === "sheets" ? `sheet:${c}` : b === "cards" ? `explainer:${c}` : b ? `grammar:${b}/${c}` : "grammar";
    case "speak": return b ? `speak:${b}` : query ? `speak?${query}` : "speak";
    case "level": return c === "exam" ? `level:${b}/exam/${d}` : `level:${b}`;
    case "review": case "dict": case "drills": case "mind": return a;
    default: return b ? `${a}:${b}` : a; // (unit:<id>, words:<level>, write:<id>, input:<id>, mix:<id>, tests:<id>…)
  }
}
/** Whether a page that changed its own address (replaceState: the card on stage, a rule's half) is still the thing its
    tab holds: the same key, or the cheat sheets' bare address (the learner's level's sheet) once it says which it is. */
const samePlace = (key, next) => !!next && (next === key || (key === "sheet:" && next.startsWith("sheet:")));
/** The tab in front takes the address its page has now, when the page changed it itself (and it is still that thing). */
function syncFront() {
  if (!shownTab || !isTeacherMode()) return;
  const k = tabKey(location.hash);
  if (samePlace(shownTab.key, k) && !tabs.some((t) => t !== shownTab && t.key === k)) Object.assign(shownTab, { href: location.hash, key: k });
}
/** The kind of page a tab holds: its icon, the name it has until its page says its own, and the pages of one module,
    of which only one sleeps at a time (a module keeps its page's state in its own variables). */
const kindOf = (key) => String(key).split(":")[0];
const KIND = { // [icon (the sidebar's, where the page has one), name]
  cards: ["spark", "Your cards"], plan: ["target", "Plan"], today: ["home", "Today"], path: ["map", "Course"], unit: ["map", "Unit"],
  level: ["flag", "Level test"], mix: ["shuffle", "Mixed review"], tests: ["flag", "Practice test"], words: ["book", "Word bank"],
  review: ["layers", "Review"], vocab: ["book", "Vocabulary"], dict: ["library", "Dictionary"], grammar: ["type", "Grammar"],
  sheet: ["type", "Cheat sheet"], explainer: ["type", "Grammar card"], speak: ["mic", "Speak"], input: ["headphones", "Listen & read"],
  write: ["pencil", "Write"], playground: ["flask", "Playground"], drills: ["bookmark", "Saved"], progress: ["chart", "Progress"],
  mind: ["brain", "Memories"], settings: ["chart", "Settings"],
};
const tabLabel = (t) => (t.label || KIND[kindOf(t.key)]?.[1] || "Page").replace(/^Deutsch · /, "");
const byId = (id) => tabs.find((t) => t.id === id) || null;
const tabOfBox = (box) => tabs.find((t) => boxes.get(t.id) === box) || null;

/* The tabs are this window's, for whichever learner the window is: a profile switch (a reload) finds another's and drops
   them. */
const TABS = "ag.tabs";
function saveTabs() {
  syncFront();
  const keep = ({ id, key, href, label, used, teacher, opened, fresh, scroll }) => ({ id, key, href, label, used, teacher, opened, fresh, scroll });
  ses.set(TABS, tabs.length ? JSON.stringify({ pid: pid(), front: frontId, tabs: tabs.map(keep) }) : null);
}
function loadTabs() {
  let d = null;
  try { d = JSON.parse(ses.get(TABS) || "null"); } catch {}
  tabs = d?.pid === pid() && Array.isArray(d.tabs) ? d.tabs.filter((t) => t?.id && tabKey(t.href)).slice(0, MAX_TABS).map((t) => ({ ...t, key: tabKey(t.href) })) : [];
  frontId = byId(d?.front)?.id ?? tabs[0]?.id ?? null;
  if (!tabs.length) ses.set(TABS, null);
}

/** A box of its own in #view for a tab's page; the chat alone's page has one too (baseBox). */
function boxOf(tab) {
  let b = boxes.get(tab.id);
  if (!b?.isConnected) {
    // (a box a page outside the panel painted over: the page asleep in it is gone with it)
    if (b) { const rec = asleep.get(tab.id); if (rec) { dropPage(rec.page); asleep.delete(tab.id); } }
    b = document.createElement("div");
    b.className = "tm-box";
    b.dataset.tab = tab.id;
    $("#view").appendChild(b);
    boxes.set(tab.id, b);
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
/** Only the box in front shows; the others are hidden and inert (no focus, no clicks, no find-in-page), the box of a tab
    closed while its page was in front too, until the router lets it go (holder.stow). */
function showBox(box) {
  for (const b of $("#view").querySelectorAll(":scope > .tm-box")) { const on = b === box; b.hidden = !on; b.inert = !on; }
  const front = byId(frontId);
  if (front && box !== baseBox) $("#view").setAttribute("aria-labelledby", `tm-tab-${front.id}`);
}

/* Where each tab was scrolled to, kept as it goes behind (a hidden box forgets its scroll) and put back when it comes
   forward: a page asleep has the same elements; one drawn again at the same address gets as close as its elements allow. */
const pathTo = (box, el) => { const p = []; for (let n = el; n && n !== box; n = n.parentElement) p.unshift([...n.parentElement.children].indexOf(n)); return p; };
function saveScroll(tab) {
  const box = boxes.get(tab?.id);
  if (!box?.isConnected || box.hidden) return;
  const at = [...box.querySelectorAll("*")].filter((n) => n.scrollTop > 0 || n.scrollLeft > 0).slice(0, 12).map((n) => [pathTo(box, n), Math.round(n.scrollTop), Math.round(n.scrollLeft)]);
  tab.scroll = { href: tab.href, at };
}
function restoreScroll(box, at) {
  const put = () => {
    for (const [path, top, left] of at) {
      let n = box;
      for (const i of path) n = n?.children[i];
      if (n) { n.scrollTop = top; n.scrollLeft = left; }
    }
  };
  // (a page that fills in a moment later, as its data comes, is put back again then)
  put(); requestAnimationFrame(put); setTimeout(put, 300);
}

/** The router's holder in Tandem (core.js render): the route's tab, its box, and the page asleep there. */
const holder = {
  place(hash) {
    // (Tandem's own addresses turn it on as they are drawn, so their first page goes where Tandem's pages go: its page
    // would do it a moment later, teacher.js or playground.js renderTandem, which then find it on)
    if (!isTeacherMode() && /^#\/de\/(?:tandem|teacher)(?:\/|$)/.test(hash)) enterTeacherMode();
    if (!isTeacherMode()) return null;
    // (what the manual course left in #view: Tandem's pages live in boxes of their own)
    for (const c of [...$("#view").children]) if (!c.classList.contains("tm-box")) c.remove();
    const prev = shownTab;
    if (prev) { saveScroll(prev); prev.used = Date.now(); }
    // (Back or Forward to this address: the history's, not a link inside the page in front)
    const back = !!traversing && traversing === new URL(hash, location.href).href;
    traversing = null;
    const key = tabKey(hash);
    if (!key) { // the chat alone: the panel closes, its tabs wait
      shownTab = null;
      intent = null;
      showBox(base());
      paintStrip();
      refreshHandIn(0);
      return { box: baseBox, sleeping: null };
    }
    let tab = intent?.href === hash ? byId(intent.id) : null;
    intent = null;
    tab ||= tabs.find((t) => t.key === key) || null;
    // A link inside the page in front, to something not open: its new content. Not the cards' tab, whose canvas holds
    // what the learner is doing on the teacher's cards: what a card links to (a conversation's review) opens beside it.
    if (!tab && prev && tabs.includes(prev) && !back && prev.key !== "cards") {
      tab = prev;
      leftBehind(tab);
      Object.assign(tab, { label: "", teacher: false, scroll: null });
    }
    tab ||= addTab(hash);
    if (tab.key !== key) tab.secsAt = null; // (another page in this tab: its active time starts now)
    Object.assign(tab, { href: hash, key, used: Date.now(), fresh: false });
    frontId = tab.id;
    shownTab = tab;
    const box = boxOf(tab);
    showBox(box);
    tab.secsAt ??= pageSecsOf(box);
    refreshHandIn(0);
    const sleeping = asleep.get(tab.id) || null;
    asleep.delete(tab.id);
    saveTabs();
    paintStrip();
    paintPlan();
    return { box, sleeping };
  },
  /** The page that was in front goes behind: asleep in its box when it can, else gone (drawn again when it's back). */
  stow(box, page, provider) {
    const tab = tabOfBox(box);
    if (tab && page && box.isConnected) {
      const rec = sleepPage(box, page, provider);
      if (rec) { rec.href = tab.href; asleep.set(tab.id, rec); return; }
    }
    dropPage(page);
    if (tab || box === baseBox) box.replaceChildren();
    else if (box.classList.contains("tm-box")) box.remove(); // (a tab closed while it was in front)
  },
  /** A page is drawn afresh in a tab's box: a page of the same module asleep in another tab goes (one at a time). */
  fresh(box) {
    const tab = tabOfBox(box);
    if (!tab) return;
    for (const [id, rec] of [...asleep]) {
      const t = byId(id);
      if (t && t !== tab && kindOf(t.key) === kindOf(tab.key)) { dropPage(rec.page); asleep.delete(id); boxes.get(id)?.replaceChildren(); }
    }
  },
  /** A page drawn in box after the learner had gone on was dropped: what it drew goes (and the page asleep there, if it
      painted over one), so the box's tab is drawn afresh when it comes forward. */
  spoilt(box) {
    const tab = tabOfBox(box);
    if (!tab) { if (box !== baseBox) box.remove(); else box.replaceChildren(); return; }
    const rec = asleep.get(tab.id);
    if (rec) { dropPage(rec.page); asleep.delete(tab.id); }
    box.replaceChildren();
  },
  /** The page in front was drawn, or woke. Its label is the one its context gives now (the router has just put the
      front page's in place: a page still loading elsewhere can't lend it its own). Its scroll comes back when it is at
      the address it was scrolled at (not when it woke at another: another card, the rule's other half, start at the top). */
  drawn(box) {
    const tab = tabOfBox(box);
    if (tab && tab === shownTab) {
      syncFront(); // (a page that said where it is as it loaded: the cheat sheet of the learner's level)
      const l = pageContext.get()?.label;
      if (l) tab.label = l.replace(/^Deutsch · /, "");
      saveTabs();
    }
    if (tab?.scroll && tab.scroll.href === tab.href) restoreScroll(box, tab.scroll.at);
    paintStrip();
  },
};

/** A new tab, at the end of the strip. A fifth pushes out the one used least recently, never the one in front. */
function addTab(hash, label = "") {
  const tab = { id: "t" + Math.random().toString(36).slice(2, 9), key: tabKey(hash), href: hash, label, used: Date.now(), teacher: false, opened: null, fresh: false, scroll: null };
  tabs.push(tab);
  while (tabs.length > MAX_TABS) {
    const out = tabs.filter((t) => t !== tab && t.id !== frontId).sort((a, b) => a.used - b.used)[0];
    if (!out) break;
    leftBehind(out); // (the teacher's, gone with nothing handed in, as when the learner closes it; unless the teacher opened the fifth)
    removeTab(out);
  }
  return tab;
}
/** A tab goes: the page asleep in it with it. The tab in front keeps its box until the router has moved on from it. */
function removeTab(tab) {
  tabs = tabs.filter((t) => t !== tab);
  const rec = asleep.get(tab.id);
  if (rec) { dropPage(rec.page); asleep.delete(tab.id); }
  const box = boxes.get(tab.id);
  boxes.delete(tab.id);
  if (tab !== shownTab) box?.remove();
  if (frontId === tab.id) frontId = null;
}

/** Bring a tab forward (the learner picked it). A page in front that runs something live isn't left: the learner hears
    why (check: false, for a tab chosen because the one in front closed). -> false when refused. */
function bring(tab, { check = true } = {}) {
  if (!tab) return false;
  if (tab === shownTab && isOpenRoute()) return true;
  const note = check && isOpenRoute() ? leavingNote() : "";
  if (note) { toast(note); return false; }
  intent = { href: tab.href, id: tab.id };
  go(tab.href);
  return true;
}

/** Open something in the panel from outside it (the teacher's tools, a pill, a receipt or a link in the chat, the Plan,
    the card rail): in its own tab, or the tab that already holds it, which comes forward at this address. by: "teacher"
    (label: what the server called it) or "learner". While the page in front runs something live (a speaking session),
    what the teacher opens waits in its tab, marked new, and the learner's own click is refused with why. */
export function openInPanel(href, { by = "learner", label = "" } = {}) {
  const key = tabKey(href);
  if (!key) { go(href); return true; }
  syncFront(); // (the page in front may have said where it is since: the same sheet, asked for by its own address)
  let tab = tabs.find((t) => t.key === key) || null;
  const note = tab && tab === shownTab ? "" : isOpenRoute() ? leavingNote() : "";
  if (note && by !== "teacher") { toast(note); return false; }
  if (!tab) tab = addTab(href, label);
  if (by === "teacher") noteOpened(tab, label);
  if (note) { // (the teacher's, behind the conversation under way; at its address, which a page asleep there takes as it wakes)
    tab.fresh = true;
    tab.href = href;
    saveTabs();
    paintStrip();
    toast(`Your teacher opened ${label ? `"${label}"` : "something"}: it waits in its own tab`);
    return false;
  }
  if (tab === shownTab && location.hash === href && isOpenRoute()) { saveTabs(); paintStrip(); return true; }
  intent = { href, id: tab.id };
  go(href);
  return true;
}

/** The learner closes a tab (its close button, Delete). The teacher's, not handed in, is noted for the next message;
    the tab in front gives way to the one used most recently, and the last one closes the panel. */
export function closeTab(tab) {
  if (!tab || !tabs.includes(tab)) return;
  const front = tab === shownTab && isOpenRoute();
  leftBehind(tab);
  removeTab(tab);
  if (!front) { saveTabs(); paintStrip(); syncOpen(); return; }
  const next = [...tabs].sort((a, b) => b.used - a.used)[0];
  focusTo = next?.id || null;
  if (next) bring(next, { check: false });
  else closePane({ force: true });
}

/** Leaving Tandem: the pages behind go (the one in front is unmounted by the next route); the tabs are kept as they
    are, for the next visit. */
function putTabsAway() {
  saveTabs();
  for (const rec of asleep.values()) dropPage(rec.page);
  asleep.clear();
  // (the box in front holds the router's page until the next route unmounts it and draws over #view, laid out as #view
  // itself meanwhile (app.css); a box nobody knows of any more, it goes as such when Tandem is entered again: core.js
  // render, holder.stow)
  const showing = shownTab ? boxes.get(shownTab.id) : baseBox;
  for (const b of [...boxes.values(), baseBox]) if (b && b !== showing) b.remove();
  boxes.clear();
  baseBox = null;
  shownTab = null;
  intent = null;
}

/** The strip: a tab per thing open, the one in front marked by its hairline and weight, each with its kind's icon, its
    label (cut short with the whole of it as its tooltip) and a close. A tablist: the arrow keys, Home and End move the
    focus between the tabs, Enter or Space brings the one focused forward (moving through them doesn't load each page on
    the way, nor fill the history), Delete closes one. The close buttons are for the pointer (Delete is the keyboard's),
    so a screen reader finds only tabs in the list. */
function paintStrip() {
  const strip = $("#tm-tabs");
  if (!strip) return;
  const had = strip.contains(document.activeElement) ? document.activeElement.closest(".tm-tab")?.dataset.id : null;
  const alt = isMac ? "⌥" : "Alt+";
  strip.innerHTML = !isTeacherMode() ? "" : tabs.map((t) => {
    const on = t.id === frontId, label = tabLabel(t), kind = KIND[kindOf(t.key)] || ["file"];
    const tip = t.key === "cards" ? `${label} · ${alt}↑ ${alt}↓ previous and next card` : label;
    return `<div class="tm-tab${on ? " on" : ""}${t.fresh ? " fresh" : ""}" data-id="${t.id}" role="presentation">
      <button type="button" role="tab" class="tm-tab-btn" id="tm-tab-${t.id}" aria-selected="${on}" aria-controls="view" aria-keyshortcuts="Delete" tabindex="${on ? 0 : -1}" title="${esc(tip)}">
        <span class="tm-tab-ic" aria-hidden="true">${ICONS[kind[0]] || ICONS.file}</span><span class="tm-tab-label">${esc(label)}</span>${t.fresh ? `<span class="tm-tab-new" title="New from your teacher"><span>new</span></span>` : ""}</button>
      <button type="button" class="tm-tab-x" tabindex="-1" aria-hidden="true" title="Close this tab (Delete)">${ICONS.x}</button></div>`;
  }).join("");
  // (the focus follows into the strip only from it, or from nowhere: not from the composer the learner went on to type in)
  const a = document.activeElement, free = !a || a === document.body || strip.contains(a) || !a.isConnected;
  const to = free ? focusTo || had : had;
  focusTo = null;
  if (to) (strip.querySelector(`[data-id="${to}"] .tm-tab-btn`) || strip.querySelector(".tm-tab.on .tm-tab-btn"))?.focus();
  syncOpen();
}
function wireStrip() {
  const strip = $("#tm-tabs");
  if (!strip) return;
  strip.addEventListener("click", (e) => {
    const tab = byId(e.target.closest(".tm-tab")?.dataset.id);
    if (!tab) return;
    if (e.target.closest(".tm-tab-x")) return closeTab(tab);
    bring(tab);
  });
  strip.addEventListener("auxclick", (e) => { if (e.button === 1) { e.preventDefault(); closeTab(byId(e.target.closest(".tm-tab")?.dataset.id)); } });
  strip.addEventListener("keydown", (e) => {
    if (!e.target.matches(".tm-tab-btn") || e.altKey || e.metaKey || e.ctrlKey) return;
    const i = tabs.findIndex((t) => t.id === e.target.closest(".tm-tab").dataset.id);
    const to = { ArrowLeft: i - 1, ArrowRight: i + 1, Home: 0, End: tabs.length - 1 }[e.key];
    if (to !== undefined && tabs.length) { // (the focus only: Enter or Space, the button's click, brings it forward)
      e.preventDefault();
      strip.querySelector(`[data-id="${tabs[(to + tabs.length) % tabs.length].id}"] .tm-tab-btn`)?.focus();
    } else if (e.key === "Delete") {
      e.preventDefault();
      const t = tabs[i];
      if (t !== shownTab) focusTo = shownTab?.id || null; // (the focus stays in the strip, on the tab in front)
      closeTab(t);
    }
  });
}

/** What the teacher is told with each message about the panel: its tabs, the one in front (whose page the page's own
    sections are), the ones it opened. Short: the page's sections say the rest. */
export function panelContext() {
  const name = (t) => `"${tabLabel(t).slice(0, 80)}"${t.teacher ? " (you opened it)" : ""}`;
  if (!tabs.length) return "nothing open: the chat alone";
  if (!isOpenRoute()) return `closed: the chat alone. Its ${tabs.length === 1 ? "tab is" : `${tabs.length} tabs are`} kept for when the learner opens it again: ${tabs.map(name).join(", ")}`;
  const front = shownTab || byId(frontId), rest = tabs.filter((t) => t !== front);
  return `${front ? `${name(front)} in front` : "open"}${rest.length ? `; also open in ${rest.length === 1 ? "a tab" : "tabs"} behind it: ${rest.map(name).join(", ")}` : ", no other tab"}`;
}
/** Tandem's lines with each message (assistant.js): the panel, and what the teacher opened that the learner closed. */
export function tandemContext() {
  const closed = leftNote();
  return { panel: panelContext(), ...(closed ? { closed } : {}) };
}

/* ---------- the day's cards: Alt+↑ / Alt+↓, and Esc ----------
   Whoever shows the day's cards says how to move between them (setCardNav): the chat page's rail (teacher.js) opens one
   in the panel; the canvas in the panel (playground.js) brings the previous or next onto its stage. With another tab in
   front, or from the chat, the keys bring the cards' tab forward. Esc closes the panel when nothing in it needs the key. */
let cardNav = null;
export function setCardNav(nav) { cardNav = nav; }
// (the keys are the page in front's: a page that loaded too late, or one waking, doesn't keep another's; core.js onPark)
onPark({ save: () => cardNav, put: (nav) => { cardNav = nav ?? null; } });
const editing = (el) => !!el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));
function onKey(e) {
  if (!isTeacherMode() || e.defaultPrevented) return;
  if (e.altKey && !e.metaKey && !e.ctrlKey && !e.shiftKey && (e.key === "ArrowUp" || e.key === "ArrowDown")) {
    // (not inside a card's own field, where the keys move the caret or open a select; the composer keeps them for the cards)
    if (e.target.closest?.("#main") && editing(e.target)) return;
    const d = e.key === "ArrowUp" ? -1 : 1, open = isOpenRoute();
    if (open && shownTab?.key === "cards") { if (cardNav) { e.preventDefault(); cardNav.step(d); } return; }
    const cards = tabs.find((t) => t.key === "cards");
    if (cards) { e.preventDefault(); if (bring(cards)) showPane(true); return; }
    if (cardNav) { e.preventDefault(); cardNav.step(d); return; } // (the chat's rail: the day's last or first card)
    if (open) { e.preventDefault(); openInPanel(cardDay ? `#/de/tandem/cards/${cardDay}` : "#/de/tandem/cards"); }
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
    // (something open: that day's cards take the panel, in the cards' tab; nothing open: the rail shows them)
    if (isOpenRoute() || narrow) {
      if (openInPanel(day.dataset.day === cd.today ? "#/de/tandem/cards" : `#/de/tandem/cards/${day.dataset.day}`) && narrow) showPane(true);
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
let lastOpenAt = 0; // when the teacher last opened something
/** main.js, once the window's learner is known (their keys): the tabs, and what the teacher opened and the learner
    left, as a reload found them. */
export function loadTeacherWindow() {
  loadTabs();
  left = ses.get(own("left")) || null;
  ses.set(own("opened"), null); // (what one "opened" key kept before the tabs: each tab keeps its own now)
  syncOpen();
}
/** The teacher opened a page or a card in this tab (de.agentic do: open): label, what the server called it. */
function noteOpened(tab, label) {
  tab.opened = { label, at: Date.now() };
  tab.teacher = true;
  if (label && !tab.label) tab.label = label;
  lastOpenAt = Date.now();
  setLeft(null);
  markFresh();
}
/** The teacher opened a page or a card (its tools, on the server: de.agentic {do: "open"}, or ag/state's screen for a
    window opened later): this window shows it, once, in a tab of its own (or the tab that holds it, which comes
    forward), and keeps it as what the teacher opened. A screen from hours ago isn't brought back. */
const SCREEN_FRESH = 6 * 3600;
export function showScreen(screen) {
  if (!screen?.href || !isTeacherMode()) return;
  const seen = +(ses.get(own("screen")) || 0);
  if (!(screen.at > seen) || Date.now() / 1000 - screen.at > SCREEN_FRESH) return;
  ses.set(own("screen"), String(screen.at));
  openInPanel(screen.href, { by: "teacher", label: screen.label || "" });
}
/** A report about the learner's work reached the teacher: what it opened isn't left unfinished. */
export function noteReported() { for (const t of tabs) t.opened = null; saveTabs(); setLeft(null); }
/* Closing what the teacher opened sends nothing: the learner may close a tab whenever they like. What was left goes
   with their next message instead, as a line of the context (tandemContext), until something else is opened or
   reported. Moving between tabs, or closing the panel, which keeps them, isn't leaving. */
let left = null; // the label of what the teacher opened and the learner closed without a result
function setLeft(label) { left = label || null; ses.set(own("left"), left); }
/** A tab the teacher opened goes (closed, or its content replaced by a link inside it) with nothing handed in: once the
    reports have settled (a step finished just before is still on its way), it is noted for the next message. */
function leftBehind(tab) {
  const was = tab.opened;
  if (!was) return;
  tab.opened = null;
  // (a card by the title the server gave it, not the canvas's "Your cards · …"; a course page by its own label)
  const label = ((tab.key === "cards" ? was.label || tab.label : tab.label || was.label) || "the page").replace(/^Deutsch · /, "");
  const at = Date.now();
  // (">=": the teacher's open that pushed it out comes in the same moment)
  afterReports(() => { if (isTeacherMode() && !(lastReportAt > was.at) && !(lastOpenAt >= at)) { setLeft(label); pageContext.changed(); } });
}
/** Tandem was reset (Settings): what this window kept about it goes (what was reported, opened, shown, left; the tabs;
    the day of cards on screen). */
export function forgetTandemWindow() {
  for (const k of ["upto", "opened", "screen", "left"]) ses.set(own(k), null);
  left = null;
  cardDay = null;
  for (const rec of asleep.values()) dropPage(rec.page);
  asleep.clear();
  for (const t of [...tabs]) if (t !== shownTab) removeTab(t);
  if (shownTab) removeTab(shownTab);
  tabs = [];
  frontId = null;
  ses.set(TABS, null);
  if (isTeacherMode() && isOpenRoute()) closePane({ force: true });
  paintStrip();
}
// (not "unfinished": they may have finished it and not handed it in, which since_last_time shows, seen in passing)
export const leftNote = () => (left ? `The learner closed "${left}", which you opened, without handing it in; what they did there, if anything, is in since_last_time (seen in passing). No need to mention it unless it matters for what's next.` : "");

function onRouteChange(e) {
  // (the address the page in front had until now, its own replaceState included: its tab goes back to it. Only when it
  // is that thing: two addresses set before the first hashchange came give the second an old one that was never drawn)
  if (shownTab && isTeacherMode() && e?.oldURL) {
    const old = new URL(e.oldURL).hash, k = tabKey(old);
    if (samePlace(shownTab.key, k) && !tabs.some((t) => t !== shownTab && t.key === k)) Object.assign(shownTab, { href: old, key: k });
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
   nothing is asked for, the Hand in's count is brought up to date), "card" (one of the teacher's cards: the canvas
   reports it) and "none" (housekeeping). The server decides; this only asks. */
let timer = null, armed = false, armedAt = 0, inflight = 0, chain = Promise.resolve(), lastReportAt = 0;
// ms: a quiet this long after a submission's last line (the lines of one piece of work can come in two requests: a
// writing task's feedback, then its step; a conversation's end, then its exam part). Never longer than SETTLE_MAX after
// the first line: a stream of them still gets its report.
const SETTLE = 1500, SETTLE_MAX = 6000;
function onActivity(data) {
  if (!isTeacherMode() || data.profile !== pid()) return;
  if (data.signal === "handin" || data.signal === "progress") return refreshHandIn(600);
  if (data.signal !== "done") return;
  refreshHandIn(600); // (a mixed review's end, or a submission on a page with practice on it)
  const now = Date.now();
  if (!armed) armedAt = now;
  clearTimeout(timer);
  armed = true;
  timer = setTimeout(() => { armed = false; report(); }, Math.max(0, Math.min(SETTLE, armedAt + SETTLE_MAX - now)));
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

/* ---------- handing in: the learner decides when the teacher hears of their practice ----------
   A practice page (a unit's steps, a grammar rule's exercises, a cheat sheet's practice, the word bank, Review,
   Vocabulary, a mixed review) sends nothing by itself. Its tab, in front, has "Hand in" in the panel's header, with what
   it would send ("Hand in · 12 exercises", the server's count: GET ag/handin), shown only while there is something new;
   the page offers the same quietly where it reaches a natural end (common.js handInSpot). Pressing either sends that
   page's work since it was last handed in (POST ag/handin: the server claims it, so a second press finds nothing) as
   one "[App]" message with one receipt, and the teacher replies once. Only the tab in front's: never what waits in the
   other tabs. */
const HANDIN_KINDS = new Set(["unit", "grammar", "sheet", "words", "review", "vocab", "mix", "input"]);
let hand = { key: null, n: 0, label: "" }; // what the tab in front has to hand in, as the server last said
// A Hand in going ("busy") or just gone ("done", for a moment), and whose tab it is: another tab in front meanwhile
// shows its own, not this one's.
let handState = { key: null, s: "" };
const stateOf = (tab) => (tab && handState.key === tab.key ? handState.s : "");
let handTimer = null, handSeq = 0;
let common = null; // language/js/common.js, for a page's own active time (pageSecs: less the time it slept behind)
import("/language/js/common.js").then((m) => { common = m; }).catch(() => {});
const pageSecsOf = (box) => (common && box ? common.pageSecs(box) : null);
/** The tab whose work Hand in would send: the one in front, while the panel is open, when it is a practice page. */
const handTab = () => { const t = isTeacherMode() && isOpenRoute() ? shownTab : null; return t && HANDIN_KINDS.has(kindOf(t.key)) ? t : null; };
/** Ask the server what the tab in front has to hand in, after `wait` ms (a burst of answers asks once). It is the
    page's, whichever window the work was done in: the server's count is the same in every window. */
function refreshHandIn(wait = 400) {
  clearTimeout(handTimer);
  paintHandIn(); // (another tab in front: its button goes at once, until the server says)
  handTimer = setTimeout(async () => {
    const tab = handTab(), seq = ++handSeq;
    if (!tab) { hand = { key: null, n: 0, label: "" }; return paintHandIn(); }
    let next = { key: tab.key, n: 0, label: "" };
    try {
      const r = await ag(`ag/handin?scope=${encodeURIComponent(tab.key)}`);
      next = { key: tab.key, n: +r.n || 0, label: String(r.label || "") };
    } catch {} // (nothing known: nothing offered)
    if (seq !== handSeq) return; // (a later ask is on its way: the tab in front changed, or more was done)
    hand = next;
    paintHandIn();
  }, wait);
}
/** The header's Hand in and the page's own offers, as the tab in front stands: shown only while it has something new to
    hand in (or one is going, or has just gone). While it goes it is aria-disabled, not disabled, so a keyboard press
    keeps its focus (handIn ignores it meanwhile); when it then hides, the focus goes to the tab in front. */
function paintHandIn() {
  const tab = handTab(), mine = !!tab && hand.key === tab.key, n = mine ? hand.n : 0, st = stateOf(tab);
  const show = !!tab && (n > 0 || !!st);
  const label = mine ? hand.label : "", what = label ? `: ${label}` : "";
  const tip = `Hand in what you did on this page since you last handed it in${what}. Your teacher replies once.`;
  const b = $("#tm-handin");
  if (b) {
    const had = document.activeElement === b;
    b.hidden = !show;
    b.setAttribute("aria-disabled", st ? "true" : "false");
    b.innerHTML = st === "done" ? `${ICONS.check}Handed in` : st === "busy" ? "Handing in…"
      : `Hand in${label ? `<span class="tm-handin-n">· ${esc(label)}</span>` : ""}`; // (the button's gap spaces them)
    b.setAttribute("aria-label", st === "done" ? "Handed in to your teacher" : st === "busy" ? "Handing in to your teacher" : `Hand in to your teacher${what}`);
    b.title = tip;
    if (had && b.hidden) $("#tm-tabs .tm-tab.on .tm-tab-btn")?.focus(); // (the focus stays in the header, on the tab in front)
  }
  const box = tab ? boxes.get(tab.id) : null;
  for (const x of document.querySelectorAll(".tm-handin-inline")) {
    const had = document.activeElement === x, on = show && !!box?.contains(x);
    x.hidden = !on;
    x.setAttribute("aria-disabled", st ? "true" : "false");
    x.textContent = st === "done" ? "Handed in" : "Hand in to your teacher";
    x.title = tip;
    if (had && !on) $("#tm-tabs .tm-tab.on .tm-tab-btn")?.focus();
  }
}
/** Hand in the tab in front's work: one "[App]" message with its receipt, the page's active time since it was last
    handed in going with it (what the rows can't tell: answers midway). Nothing new: nothing is sent. The server's claim
    stands once the message carries it (handed_in, with the span it took); one that never goes (this window reloaded,
    or left Tandem, while the message waited for the teacher's answer) is let go after a while, and can be handed in
    again. Only this tab's: what the teacher opened elsewhere and the learner closed is still said. */
async function handIn() {
  const tab = handTab();
  if (!tab || handState.s === "busy" || stateOf(tab)) return;
  const key = tab.key;
  handState = { key, s: "busy" };
  paintHandIn();
  let r = null;
  const now = pageSecsOf(boxes.get(tab.id));
  try {
    r = await ag("ag/handin", { scope: key, href: tab.href,
      secs: now != null && tab.secsAt != null ? Math.max(0, Math.round(now - tab.secsAt)) : 0 });
  } catch (e) { toast(`Couldn't hand it in: ${e.message}`); }
  if (r?.text && isTeacherMode()) {
    tab.secsAt = now;
    hand = { key, n: 0, label: "" };
    tab.opened = null; // (what the teacher opened here was handed in: closing it now leaves nothing unsaid)
    saveTabs();
    // (the server counts it handed in once it reaches the teacher; its receipt is what the chat shows on the learner's side)
    tell(r.text, agThread(), "app", { handed_in: [{ scope: r.scope, from: r.from, upto: r.upto }], receipts: r.receipts || [] });
    handState = { key, s: "done" };
    paintHandIn();
    if ($("#app").classList.contains("tm-pane")) toast("Handed in to your teacher"); // (the chat, and its receipt, are out of sight)
    setTimeout(() => { if (handState.key === key) handState = { key: null, s: "" }; refreshHandIn(0); }, 2000);
    return;
  }
  if (r && !r.text) toast("Nothing new to hand in from this page");
  handState = { key: null, s: "" };
  refreshHandIn(0);
}

/* ---------- start ---------- */
/** main.js, before the assistant and the first page: the mode as this window left it. */
export function initTeacherMode() {
  setHolder(holder);
  if (ses.get(FLAG) === "1") {
    const app = $("#app");
    app.classList.add("teacher-mode", "show-assistant");
    app.classList.toggle("tm-open", isOpenRoute());
    $("#view").setAttribute("role", "tabpanel");
    applyWidth();
    paintPlan();
  }
  wireStrip();
  window.addEventListener("keydown", onKey);
  $("#tm-days")?.addEventListener("click", (e) => openPicker(e.currentTarget));
  // The page in front says what it is: its tab's label (the router clears it while the next one is drawn). Not while a
  // page is loading: one the learner already went on from may set its own then (holder.drawn takes the label instead).
  document.addEventListener("context-change", () => {
    const l = shownTab && isTeacherMode() && !routing() ? pageContext.get()?.label : null;
    if (!l) return;
    const v = l.replace(/^Deutsch · /, "");
    if (v !== shownTab.label) { shownTab.label = v; saveTabs(); paintStrip(); }
  });
  // (before main.js's own hashchange listener renders the next page, so the page being left can still be read)
  window.addEventListener("hashchange", onRouteChange);
  window.addEventListener("pagehide", () => { if (isTeacherMode()) { saveScroll(shownTab); saveTabs(); } }); // (a reload finds it scrolled as it was)
  // Back and Forward (the history's) go to an address in a tab of its own, or the tab that holds it: they don't replace
  // what the tab in front holds as a link inside it does. (Where the browser can't say so, they count as links.)
  window.navigation?.addEventListener("navigate", (e) => { traversing = e.navigationType === "traverse" ? e.destination.url : null; });
  // Any other sidebar item (or the brand) leaves Teacher mode, before the route changes.
  document.addEventListener("click", (e) => {
    const a = e.target.closest("#nav .nav-item, #nav .brand");
    if (!a || !isTeacherMode()) return;
    if (a.getAttribute("href") === "#/de/tandem") return;
    leaveTeacherMode();
  }, true);
  // The narrow layout's switch; the panel's close; the Plan. A link in the chat (a card's or a page's pill, a receipt,
  // a link in a reply) opens in the panel in a tab of its own, and takes you to it in a narrow window.
  document.addEventListener("click", (e) => {
    if (!isTeacherMode()) return;
    if (e.target.closest("#tm-show")) {
      const front = byId(frontId);
      if (!isOpenRoute() && front && !bring(front, { check: false })) return;
      return showPane(true);
    }
    if (e.target.closest("#tm-back")) return showPane(false);
    if (e.target.closest("#tm-handin, .tm-handin-inline")) return handIn();
    if (e.target.closest("#tm-close")) return closePane();
    if (e.target.closest("#tm-plan")) {
      const plan = tabs.find((t) => t.key === "plan");
      if (plan && plan === shownTab && isOpenRoute()) return closeTab(plan);
      if (openInPanel("#/de/tandem/plan")) showPane(true);
      return;
    }
    const a = e.target.closest("#assistant a[href^='#/de']");
    if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    if (openInPanel(a.getAttribute("href"))) showPane(true);
  });
  document.addEventListener("server-event", (e) => {
    const { type, data } = e.detail;
    if (type === "de.activity") onActivity(data);
    if (type === "de.agentic" && data.profile === pid()) {
      if (data.do === "open") showScreen(data);
      else if (data.do === "refresh") window.dispatchEvent(new CustomEvent("teacher-plan", { detail: { unit: data.unit } }));
    }
  });
  // A page put its offer to hand in where it reached its end (common.js handInSpot): shown when there's something new.
  window.addEventListener("tandem-handin-spot", () => refreshHandIn(300));
  // A message from the app to the teacher (a report, the canvas's card): what was opened has been reported. A hand-in
  // alone covers its own tabs only: what the teacher opened elsewhere, and the learner closed, is still said.
  window.addEventListener("teacher-report", (e) => {
    const handed = e.detail?.handed;
    if (!handed) { lastReportAt = Date.now(); noteReported(); return; }
    for (const t of tabs) if (handed.includes(t.key)) t.opened = null;
    saveTabs();
  });
}
