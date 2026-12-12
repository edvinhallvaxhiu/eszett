// Eszett's learners on this Mac. Each window remembers whose it is (sessionStorage: its own, kept across reloads),
// names that profile on every /api/de request (X-Profile) and shows it in the sidebar, where you switch, add, rename
// or remove profiles. A new window asks "Who's learning?" when there are several.
import { $, api, apiHeaders, esc, store, modal, confirmDialog, popupMenu, toast } from "/js/core.js";

const KEY = "de.profile";
const FLASH = "de.profile.flash"; // a message to show after the reload that switches profile
const session = {
  get: (k) => { try { return sessionStorage.getItem(k); } catch { return null; } },
  set: (k, v) => { try { v == null ? sessionStorage.removeItem(k) : sessionStorage.setItem(k, v); } catch {} },
};
let current = null, all = [];

const initial = (name) => (name.trim()[0] || "?").toUpperCase();
const hue = (id) => [...id].reduce((h, c) => (h * 31 + c.charCodeAt(0)) % 360, 7); // (each learner's own colour, from the profile's id)
const avatar = (p, big = false) => `<span class="avatar ${big ? "big" : ""}" style="--h:${hue(p.id)}">${esc(initial(p.name))}</span>`;

/** Before the first page: find this window's profile (asking "Who's learning?" when there are several and none was
    chosen here yet), then send it with every request. */
export async function initProfile() {
  const list = await api("/api/de/profiles");
  all = list.profiles;
  let id = session.get(KEY);
  if (!all.some((p) => p.id === id)) id = all.length > 1 ? await choose() : list.default;
  use(id);
  paintChip();
  const flash = session.get(FLASH);
  if (flash) { session.set(FLASH, null); setTimeout(() => toast(flash), 400); }
}

function use(id) {
  current = all.find((p) => p.id === id) || all[0];
  session.set(KEY, current.id);
  store.set(KEY, current.id); // (the last one used: only a hint, never chosen for a new window by itself)
  apiHeaders["X-Profile"] = current.id;
  document.documentElement.dataset.profile = current.id;
  document.documentElement.dataset.profileOriginal = current.original ? "1" : "";
}

/** Switch this window to another learner: everything on screen is theirs after a reload. Leaving the page first
    lets it end what runs (a voice conversation's Claude process). */
export function switchTo(id, flash) {
  session.set(KEY, id);
  session.set("teacherMode", null); // (Teacher mode is a learner's own: the next one starts in the course, static/js/teacher-mode.js)
  if (flash) session.set(FLASH, flash);
  if (location.hash !== "#/de") location.hash = "#/de";
  setTimeout(() => location.reload(), 120);
}

/** This window's profile was removed (in another window): ask again whose window it is. */
export function profileGone() {
  session.set(KEY, null);
  session.set("teacherMode", null);
  location.reload();
}

/** "Who's learning?" until a profile is chosen: Escape or a click outside asks again (never the first profile by
    itself: what this window did would go into that learner's progress). */
async function choose() {
  let id = null;
  while (!id) id = await modal({
    title: "Who's learning?",
    body: `<div class="who-grid">${all.map((p) => `<button class="who" data-id="${esc(p.id)}">${avatar(p, true)}<span>${esc(p.name)}</span></button>`).join("")}</div>`,
    actions: [],
    onMount: (node, close) => {
      node.querySelector("[data-close]")?.remove(); // (no way out but a profile)
      node.querySelectorAll(".who").forEach((b) => (b.onclick = () => close(b.dataset.id)));
    },
  });
  return id;
}

function paintChip() {
  let chip = $("#profile-chip");
  if (!chip) {
    chip = document.createElement("button");
    chip.id = "profile-chip";
    chip.className = "profile-chip";
    chip.setAttribute("aria-haspopup", "menu");
    $(".nav-foot").prepend(chip);
    chip.onclick = () => menu(chip);
  }
  chip.title = `Learning as ${current.name}: switch, add or manage profiles`;
  chip.innerHTML = `${avatar(current)}<span class="pname">${esc(current.name)}</span>`;
}

function menu(chip) {
  popupMenu(chip, [
    ...all.map((p) => ({ label: p.name, checked: p.id === current.id, onClick: () => p.id !== current.id && switchTo(p.id) })),
    "sep",
    { label: "Add a profile…", onClick: add },
    { label: `Rename ${current.name}…`, onClick: rename },
    ...(all.length > 1 && !current.original ? [{ label: `Remove ${current.name}…`, onClick: remove }] : []),
  ]);
}

async function askName(title, value = "", ok = "Save") {
  const v = await modal({
    title,
    body: `<label class="field">Name<input id="profile-name" maxlength="40" value="${esc(value)}" autocomplete="off"></label>`,
    actions: [{ label: "Cancel", value: () => null }, { label: ok, primary: true, value: (n) => n.querySelector("#profile-name").value.trim() || false }],
    onMount: (node) => {
      const inp = node.querySelector("#profile-name");
      inp.select();
      inp.onkeydown = (e) => { if (e.key === "Enter") node.querySelector(".modal-foot .btn.primary").click(); };
    },
  });
  return v || null;
}

async function add() {
  const name = await askName("Add a profile", "", "Add");
  if (!name) return;
  try {
    const p = await api("/api/de/profiles", { name });
    switchTo(p.id, `Willkommen, ${p.name}! You start at A1, Unit 1; know some German already? Find my level, on Today.`);
  } catch (e) { toast(e.message); }
}

async function rename() {
  const name = await askName(`Rename ${current.name}`, current.name);
  if (!name || name === current.name) return;
  try {
    const p = await api("/api/de/profiles/rename", { id: current.id, name });
    current.name = p.name;
    paintChip();
  } catch (e) { toast(e.message); }
}

async function remove() {
  const ok = await confirmDialog({ title: `Remove ${current.name}?`, ok: "Remove", danger: true,
    body: `${current.name}'s progress (cards, units, conversations, texts) leaves the app. It's kept in language/content/profiles/.trash/, so it can be restored by hand.` });
  if (!ok) return;
  try {
    const list = await api("/api/de/profiles/delete", { id: current.id });
    switchTo(list.default, `${current.name} was removed`);
  } catch (e) { toast(e.message); }
}
