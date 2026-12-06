// Shared building blocks: DOM and API helpers, icons, markdown, editors, the router,
// small UI components, and the page-context registry the assistant reads from.

/* ================= DOM, text, storage ================= */
// (an id looked up in a page's own box finds it while the page sleeps behind another of Tandem's cards too, its ids put
// aside then: core.js sleepPage)
export const $ = (sel, root = document) => root.querySelector(sel) ?? (root !== document && /^#[\w-]+$/.test(sel) ? root.querySelector(`[data-sleep-id="${sel.slice(1)}"]`) : null);
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
export const uid = () => Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
export const plural = (n, word, many) => `${n} ${n === 1 ? word : many || word + "s"}`;
export const isMac = navigator.platform.toUpperCase().includes("MAC");
// Which app this page is (index.html's <html data-app>).
export const APP = document.documentElement.dataset.app || "language";
export const modKey = (e) => (isMac ? e.metaKey : e.ctrlKey);
/** A shortcut as keycaps, one per key: kbd("mod", "K") → ⌘ K (Ctrl K off Mac). Names: mod, enter, esc, shift, alt. */
export const kbd = (...keys) => keys.map((k) => `<span class="kbd">${{ mod: isMac ? "⌘" : "Ctrl", enter: "↵", esc: "esc", shift: "⇧", alt: isMac ? "⌥" : "Alt" }[k] || k}</span>`).join("");

export const store = {
  get(key, fallback) { try { const v = localStorage.getItem(key); return v === null ? fallback : JSON.parse(v); } catch { return fallback; } },
  set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch {} },
};

export function el(html) {
  const t = document.createElement("template");
  t.innerHTML = html.trim();
  const node = t.content.firstElementChild;
  hydrateIcons(node);
  return node;
}

/** Run fn once on the next animation frame, or after `ms` if frames are paused (a hidden or
    background tab), so scheduled renders never get stuck waiting. */
export function nextFrame(fn, ms = 120) {
  let done = false;
  const once = (t) => { if (done) return; done = true; cancelAnimationFrame(raf); clearTimeout(timer); fn(t ?? performance.now()); };
  const raf = requestAnimationFrame(once);
  const timer = setTimeout(() => once(), ms);
}

/* ================= API ================= */
// Headers every API request carries (Eszett names its learner here: X-Profile).
export const apiHeaders = {};
// (Tandem's routes also need the window's key, a cookie the launch link set: server.py page_token. It goes by itself.)
export async function api(path, body, method) {
  const res = await fetch(path, {
    method: method || (body === undefined ? "GET" : "POST"),
    headers: { ...apiHeaders, ...(body === undefined ? {} : { "Content-Type": "application/json" }) },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(data.error || res.statusText), { status: res.status, data }); // (data: e.g. an upload's problems)
  return data;
}

/* ================= icons ================= */
const svg = (body, extra = "") =>
  `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" ${extra}>${body}</svg>`;
export const ICONS = {
  spark: svg('<path d="M12 3v18M3 12h18M5.6 5.6l12.8 12.8M18.4 5.6 5.6 18.4"/>', 'stroke-width="2.6"'),
  plus: svg('<path d="M12 5v14M5 12h14"/>'),
  play: svg('<path d="M7 4.5v15l12.5-7.5z" fill="currentColor" stroke-width="1.5"/>'),
  playAll: svg('<path d="M5 4.5v15L15 12z"/><path d="M19 5v14"/>'),
  stop: svg('<rect x="6" y="6" width="12" height="12" rx="2" fill="currentColor"/>'),
  restart: svg('<path d="M3 12a9 9 0 1 0 3-6.7L3 8"/><path d="M3 3v5h5"/>'),
  panelLeft: svg('<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M9 4v16"/>'),
  panelRight: svg('<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M15 4v16"/>'),
  newChat: svg('<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z"/>'),
  x: svg('<path d="M18 6 6 18M6 6l12 12"/>'),
  arrowUp: svg('<path d="M12 19V5M5 12l7-7 7 7"/>'),
  arrowDown: svg('<path d="M12 5v14M19 12l-7 7-7-7"/>'),
  arrowRight: svg('<path d="M5 12h14M12 5l7 7-7 7"/>'),
  arrowLeft: svg('<path d="M19 12H5M12 19l-7-7 7-7"/>'),
  up: svg('<path d="m18 15-6-6-6 6"/>'),
  down: svg('<path d="m6 9 6 6 6-6"/>'),
  chevron: svg('<path d="m9 6 6 6-6 6"/>'),
  eraser: svg('<path d="m7 21-4.3-4.3a1 1 0 0 1 0-1.4l10-10a1 1 0 0 1 1.4 0l5.6 5.6a1 1 0 0 1 0 1.4L12 20.5"/><path d="M7 21h14M9.5 9.5l5 5"/>'),
  beaker: svg('<path d="M9 3h6M10 3v6.5L4.5 19a1.5 1.5 0 0 0 1.3 2h12.4a1.5 1.5 0 0 0 1.3-2L14 9.5V3"/><path d="M7 15h10"/>'),
  wand: svg('<path d="m4 20 11-11M14 4v2M14 10v2M18 6h2M10 6h2M16.5 7.5l1.5-1.5"/>'),
  trash: svg('<path d="M3 6h18M8 6V4h8v2M19 6l-1 14H6L5 6"/>'),
  type: svg('<path d="M4 7V4h16v3M9 20h6M12 4v16"/>'),
  code: svg('<path d="m16 18 6-6-6-6M8 6l-6 6 6 6"/>'),
  copy: svg('<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/>'),
  check: svg('<path d="M20 6 9 17l-5-5"/>'),
  enter: svg('<path d="M20 5v6a4 4 0 0 1-4 4H5"/><path d="m9 10-5 5 5 5"/>'),
  more: svg('<circle cx="12" cy="5" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="12" cy="19" r="1"/>'),
  eye: svg('<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>'),
  eyeOff: svg('<path d="M3 3l18 18"/><path d="M10.6 5.1A10 10 0 0 1 12 5c6.5 0 10 7 10 7a17 17 0 0 1-3.2 4.2M6.6 6.6A17 17 0 0 0 2 12s3.5 7 10 7a9.6 9.6 0 0 0 5.4-1.6"/>'),
  file: svg('<path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z"/><path d="M14 3v6h6"/>'),
  search: svg('<circle cx="11" cy="11" r="7"/><path d="m21 21-4.3-4.3"/>'),
  alert: svg('<circle cx="12" cy="12" r="9"/><path d="M12 8v4M12 16h.01"/>'),
  home: svg('<path d="M3 11l9-7 9 7"/><path d="M5 10v10h14V10"/>'),
  target: svg('<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><circle cx="12" cy="12" r="1.2" fill="currentColor"/>'),
  book: svg('<path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z"/><path d="M4 19V5"/><path d="M8 7h7"/>'),
  layers: svg('<path d="m12 3 9 5-9 5-9-5z"/><path d="m3 13 9 5 9-5"/>'),
  library: svg('<path d="M5 4v16M9 4v16"/><path d="m13 5 4-1 3 15-4 1z"/>'),
  flask: svg('<path d="M9 3h6M10 3v6L4.5 18.5A1.6 1.6 0 0 0 6 21h12a1.6 1.6 0 0 0 1.5-2.5L14 9V3"/><path d="M7 15h10"/>'),
  sun: svg('<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>'),
  moon: svg('<path d="M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z"/>'),
  monitor: svg('<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>'),
  clock: svg('<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'),
  flame: svg('<path d="M12 21c4 0 7-2.7 7-6.6 0-3.5-2.5-5.8-4-7.4-.4 2-1.5 3-2.6 3.3C13 7.5 11.5 4.5 9 3c.4 3-1.6 5-3 7-1 1.4-1 2.6-1 4.4C5 18.3 8 21 12 21z"/>'),
  bulb: svg('<path d="M9 18h6M10 21h4"/><path d="M12 3a6 6 0 0 0-3.6 10.8c.6.5 1 1.3 1 2.2h5.2c0-.9.4-1.7 1-2.2A6 6 0 0 0 12 3z"/>'),
  flag: svg('<path d="M5 21V4M5 4h11l-2 4 2 4H5"/>'),
  video: svg('<rect x="3" y="5" width="13" height="14" rx="2"/><path d="m16 10 5-3v10l-5-3"/>'),
  volume: svg('<path d="M11 5 6 9H3v6h3l5 4V5z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/>'),
  globe: svg('<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>'),
  headphones: svg('<path d="M4 15v-3a8 8 0 0 1 16 0v3"/><rect x="3" y="14" width="4" height="7" rx="1.5"/><rect x="17" y="14" width="4" height="7" rx="1.5"/>'),
  chart: svg('<path d="M6 20V10M12 20V4M18 20v-7M21 20H3"/>'),
  map: svg('<path d="m9 4-6 2.5v13.5l6-2.5 6 2.5 6-2.5V4l-6 2.5z"/><path d="M9 4v13.5M15 6.5V20"/>'),
  mic: svg('<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>'),
  users: svg('<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20a6.5 6.5 0 0 1 13 0"/><path d="M16 4.5a3.5 3.5 0 0 1 0 7M18 14.5a6.5 6.5 0 0 1 3.5 5.5"/>'),
  external: svg('<path d="M14 4h6v6M20 4l-9 9"/><path d="M19 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5"/>'),
  shuffle: svg('<path d="M16 3h5v5M4 20 21 3M21 16v5h-5M15 15l6 6M4 4l5 5"/>'),
  lock: svg('<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>'),
  pencil: svg('<path d="M4 20h4L19 9l-4-4L4 16z"/>'),
  filter: svg('<path d="M3 5h18l-7 8v6l-4 2v-8z"/>'),
  calendar: svg('<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4M8 3v4M3 10h18"/>'),
  bookmark: svg('<path d="M6 3h12v18l-6-4-6 4z"/>'),
  image: svg('<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="M21 17l-5-5-9 8"/>'),
  brain: svg('<path d="M9 4a3 3 0 0 0-3 3 3 3 0 0 0-2 5 3 3 0 0 0 2 5 3 3 0 0 0 6 1V4.5A2.5 2.5 0 0 0 9 4zM15 4a3 3 0 0 1 3 3 3 3 0 0 1 2 5 3 3 0 0 1-2 5 3 3 0 0 1-6 1"/>'),
};
export const icon = (name, cls = "") => `<span class="ic ${cls}">${ICONS[name] || ""}</span>`;
export function hydrateIcons(root = document) {
  if (!root) return;
  const nodes = root.matches?.("[data-icon]") ? [root, ...root.querySelectorAll("[data-icon]")] : root.querySelectorAll("[data-icon]");
  nodes.forEach((n) => {
    if (!n.querySelector(":scope > svg")) n.insertAdjacentHTML("afterbegin", ICONS[n.dataset.icon] || "");
  });
}

/* ================= toast & modal ================= */
let toastTimer;
export function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => t.classList.remove("show"), 2600);
}

/** A centered dialog. body: HTML string. Resolves with the value passed to close(). */
export function modal({ title, body, actions = [], wide = false, onMount }) {
  return new Promise((resolve) => {
    const root = $("#modal-root");
    const node = el(`<div class="modal-back"><div class="modal ${wide ? "wide" : ""}" role="dialog">
      <div class="modal-head"><h3>${esc(title)}</h3><button class="icon-btn" data-close data-icon="x"></button></div>
      <div class="modal-body">${body}</div>
      <div class="modal-foot">${actions.map((a, i) => `<button class="btn ${a.primary ? "primary" : ""} ${a.danger ? "danger" : ""}" data-act="${i}">${esc(a.label)}</button>`).join("")}</div>
    </div></div>`);
    const close = (v) => { node.remove(); document.removeEventListener("keydown", onKey); resolve(v); };
    const onKey = (e) => { if (e.key === "Escape") close(null); };
    node.addEventListener("mousedown", (e) => { if (e.target === node) close(null); });
    node.querySelector("[data-close]").onclick = () => close(null);
    node.querySelectorAll("[data-act]").forEach((b) => (b.onclick = () => {
      const a = actions[+b.dataset.act];
      const v = a.value ? a.value(node) : a.label;
      if (v !== false) close(v);
    }));
    document.addEventListener("keydown", onKey);
    root.appendChild(node);
    onMount?.(node, close);
    node.querySelector("input, textarea, select")?.focus();
  });
}

/** Our replacement for window.confirm: resolves true only when the confirm button is pressed. */
export async function confirmDialog({ title, body = "", ok = "OK", danger = false }) {
  const v = await modal({
    title, body: body ? `<p class="confirm-text">${esc(body)}</p>` : "",
    actions: [{ label: "Cancel", value: () => null }, { label: ok, primary: true, danger, value: () => true }],
    // Enter confirms, except when confirming destroys something: then it cancels.
    onMount: (node) => node.querySelector(`.modal-foot .btn:${danger ? "first" : "last"}-child`).focus(),
  });
  return v === true;
}

/* ================= time ================= */
/** A date as YYYY-MM-DD in local time, as the server counts days (toISOString gives the UTC date: a day off around midnight). */
export const isoDate = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
export const today = () => isoDate();
export function ago(ts) {
  if (!ts) return "";
  const s = (Date.now() - new Date(ts).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  const d = Math.floor(s / 86400);
  return d === 1 ? "yesterday" : d < 30 ? `${d} days ago` : APP === "language" ? new Date(ts).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : new Date(ts).toLocaleDateString(); // (3 Nov 2026: the short-month form of the hub's fmtDate)
}

/* ================= markdown ================= */
marked.setOptions({ gfm: true, breaks: false });
const LANG_MODES = { python: "python", py: "python", js: "javascript", javascript: "javascript", json: { name: "javascript", json: true }, bash: "shell", sh: "shell", shell: "shell", sql: "text/x-sql", "": "python", text: null, txt: null };

export function highlight(code, lang = "python", into) {
  const pre = into || document.createElement("pre");
  const mode = LANG_MODES[lang] !== undefined ? LANG_MODES[lang] : null;
  pre.textContent = "";
  if (mode && CodeMirror.runMode) CodeMirror.runMode(code, mode, pre);
  else pre.textContent = code;
  pre.classList.add("cm-s-default");
  return pre;
}

/**
 * Markdown to sanitized HTML with highlighted code blocks.
 * opts.codeActions: add a Copy button to code blocks ("chat" | false)
 * opts.inWordBold: keep bold inside a word (the German course's endings: mein**en**)
 * opts.noMedia: load nothing (no images, media or styles with URLs), as the assistant's replies: text from a file
 */
// The assistant's replies load nothing on their own (no images, media or styles with URLs): a reply steered by a
// web page it read could otherwise send https://anywhere/?data=… the moment it streams in.
const CHAT_PURIFY = { FORBID_TAGS: ["img", "picture", "source", "video", "audio", "image", "svg", "input"], FORBID_ATTR: ["style", "srcset", "poster", "background"] };
// Bold inside a word (mein**en**, Bund**es**land) is lost in marked when the word sits in italics: as <b> it holds.
const inWordBold = (t) => t.replace(/(?<=[\p{L}-])\*\*([^*\s|]+?)\*\*|\*\*([^*\s|]+?)\*\*(?=[\p{L}-])/gu, (_, a, b) => `<b>${a ?? b}</b>`);
const WORDS_ONLY = { ALLOWED_TAGS: ["p", "b", "i", "em", "strong", "code", "br", "ul", "ol", "li"], ALLOWED_ATTR: [] }; // opts.wordsOnly: text Claude wrote, shown in the page itself
/** The chat's table (app.css .md-table): a rounded box with the table in a sideways scroller; a header row with nothing
 *  in it is left out (no empty band), and a table with neither a header nor a row is nothing. Columns keep marked's
 *  align. Only the chat's replies get it (codeActions "chat"): pages, sheets and cards keep their own tables. Written as
 *  marked writes a table, so a streaming reply's rows land in the same body each time (assistant.js patchEntry appends
 *  them where they are); what a cell gets depends on that cell alone (and the box on the header's column count), so a
 *  row is drawn the same when the rows after it come. A short cell (a word or a few: "der Mann", "he / she / it is")
 *  stays on one line; a longer one wraps, never narrower than its length asks for (mt-long, mt-xl): past that the table
 *  scrolls. A table of one or two columns keeps them within its box (mt-few), so a pair of sentences wraps, not scrolls. */
function chatTable(header, body) {
  const plain = (html) => html.replace(/<[^>]*>/g, "").replace(/&[#\w]+;/g, "x").trim();
  if (!plain(header) && !body.trim()) return "";
  const head = plain(header) ? `<thead>\n${header}</thead>\n` : "";
  body = body.replace(/<td([^>]*)>([\s\S]*?)<\/td>/g, (cell, attrs, html) => {
    const n = plain(html).length, size = n <= 20 ? "mt-short" : n > 100 ? "mt-xl" : n > 48 ? "mt-long" : "";
    return size ? `<td${attrs} class="${size}">${html}</td>` : cell;
  });
  const few = (header.match(/<th[\s>]/g) || []).length <= 2 ? " mt-few" : "";
  return `<div class="md-table${few}"><div class="md-table-scroll"><table>\n${head}${body ? `<tbody>${body}</tbody>` : ""}</table></div></div>\n`;
}
const CHAT_MD = new marked.Renderer();
CHAT_MD.table = chatTable;
export function renderMarkdown(text, opts = {}) {
  const src = opts.inWordBold ? inWordBold(text || "") : text || "";
  const md = marked.parse(src, opts.codeActions === "chat" ? { renderer: CHAT_MD } : undefined);
  const html = DOMPurify.sanitize(md, opts.wordsOnly ? WORDS_ONLY : { ADD_ATTR: ["target"], ...(opts.codeActions === "chat" || opts.noMedia ? CHAT_PURIFY : {}) });
  const tpl = document.createElement("template");
  tpl.innerHTML = html;
  tpl.content.querySelectorAll("a[href]").forEach((a) => {
    const href = a.getAttribute("href");
    if (/^https?:/.test(href)) { a.setAttribute("target", "_blank"); a.setAttribute("rel", "noopener"); }
  });
  tpl.content.querySelectorAll("pre > code").forEach((code) => {
    let lang = ((code.className.match(/language-(\S+)/) || [])[1] || "").toLowerCase();
    const forPlayground = lang.endsWith("-playground");
    if (forPlayground) lang = lang.replace(/-playground$/, "");
    const src = code.textContent.replace(/\n$/, "");
    const pre = highlight(src, lang);
    if (!opts.codeActions) { code.parentElement.replaceWith(pre); return; }
    const wrap = document.createElement("div");
    wrap.className = "codeblock" + (forPlayground ? " to-playground" : "");
    wrap.dataset.code = src;
    wrap.innerHTML = `<div class="cb-head"><span>${forPlayground ? ICONS.flask + "For the Playground" : esc(lang || "python")}</span><span class="spacer"></span>
      <button data-cb="copy">${ICONS.copy}Copy</button></div>`;
    wrap.appendChild(pre);
    code.parentElement.replaceWith(wrap);
  });
  const div = document.createElement("div");
  div.appendChild(tpl.content);
  return div.innerHTML;
}

/* ================= menus ================= */
/** A menu under `anchor` (which must sit in a position: relative box): items are {icon, label, hint?, checked?,
    onClick} or "sep". Picking an item, clicking elsewhere, Esc or Tab closes it; clicking the anchor again too. host:
    a positioned box to put the menu in instead, placed under the anchor's right edge (for an anchor in CSS columns,
    which would split a menu beside it across them). Returns the menu. */
const openMenus = new WeakMap(); // anchor -> its open menu
export function popupMenu(anchor, items, { host } = {}) {
  const open = openMenus.get(anchor);
  if (open) return open.close();
  const menu = document.createElement("div");
  menu.className = "pop-menu";
  menu.setAttribute("role", "menu");
  for (const it of items) {
    if (it === "sep") { menu.insertAdjacentHTML("beforeend", `<div class="menu-sep"></div>`); continue; }
    const b = document.createElement("button");
    b.className = "menu-item";
    b.setAttribute("role", it.checked === undefined ? "menuitem" : "menuitemcheckbox");
    if (it.checked !== undefined) b.setAttribute("aria-checked", String(it.checked));
    b.innerHTML = `${ICONS[it.icon] || ""}<span>${esc(it.label)}${it.hint ? ` <small>· ${esc(it.hint)}</small>` : ""}</span>${it.checked ? `<span class="tick">${ICONS.check}</span>` : ""}`;
    b.onclick = () => { close(); it.onClick(); };
    menu.appendChild(b);
  }
  const away = (e) => { if (!menu.contains(e.target) && !anchor.contains(e.target)) close(); };
  const key = (e) => {
    if (e.key === "Escape") { e.stopPropagation(); close(); anchor.focus(); return; }
    // The arrows (and Home, End) move between the items, from the button too; Tab away closes it.
    const all = [...menu.querySelectorAll(".menu-item:not(:disabled)")], i = all.indexOf(document.activeElement);
    const to = { ArrowDown: i + 1, ArrowUp: i < 0 ? all.length - 1 : i - 1, Home: 0, End: all.length - 1 }[e.key];
    if (to !== undefined && all.length && (i >= 0 || document.activeElement === anchor)) { e.preventDefault(); all[(to + all.length) % all.length].focus(); }
    if (e.key === "Tab" && (i >= 0 || document.activeElement === anchor)) { close(); anchor.focus(); } // (then Tab goes on from the button)
  };
  const place = () => {
    const a = anchor.getBoundingClientRect(), h = host.getBoundingClientRect();
    menu.style.top = `${a.bottom - h.top - host.clientTop + host.scrollTop + 6}px`;
    menu.style.right = `${h.left + host.clientLeft + host.clientWidth - a.right}px`; // (from the host's padding edge)
  };
  function close() {
    menu.remove();
    openMenus.delete(anchor);
    anchor.setAttribute("aria-expanded", "false");
    document.removeEventListener("pointerdown", away, true);
    document.removeEventListener("keydown", key, true);
    if (host) window.removeEventListener("resize", place);
  }
  menu.close = close;
  openMenus.set(anchor, menu);
  if (host) { host.appendChild(menu); place(); window.addEventListener("resize", place); } else anchor.after(menu);
  anchor.setAttribute("aria-expanded", "true");
  document.addEventListener("pointerdown", away, true);
  document.addEventListener("keydown", key, true);
  return menu;
}

/* ================= small components ================= */
export function ring(pct, size = 44, stroke = 4, label = "") {
  const r = (size - stroke) / 2, c = 2 * Math.PI * r, off = c * (1 - Math.max(0, Math.min(1, pct)));
  return `<span class="ring" style="width:${size}px;height:${size}px"><svg viewBox="0 0 ${size} ${size}">
    <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="var(--ring-track)" stroke-width="${stroke}"/>
    <circle cx="${size / 2}" cy="${size / 2}" r="${r}" fill="none" stroke="var(--accent)" stroke-width="${stroke}" stroke-linecap="round"
      stroke-dasharray="${c}" stroke-dashoffset="${off}" transform="rotate(-90 ${size / 2} ${size / 2})"/></svg>
    ${label ? `<span class="ring-label">${label}</span>` : ""}</span>`;
}
export const bar = (pct, cls = "") => `<span class="bar ${cls}"><span style="width:${Math.round(Math.max(0, Math.min(1, pct)) * 100)}%"></span></span>`;
export const chip = (text, cls = "") => `<span class="chip ${cls}">${esc(text)}</span>`;

/* ================= page context for the assistant ================= */
// The active page registers a provider; the assistant calls it when the learner sends.
let contextProvider = null;
// Something shown over the page for a moment (an explainer played in a dialog, explainers.js openCard): its lines join the
// page's while it is open, so a question asked meanwhile is read with it. Cleared when it closes.
let contextOver = null;
export const pageContext = {
  set(fn) { contextProvider = fn; document.dispatchEvent(new CustomEvent("context-change")); },
  get() {
    try {
      const c = contextProvider ? contextProvider() : null;
      return c && contextOver ? { ...c, context: { ...(c.context || {}), ...contextOver } } : c;
    } catch (e) { console.warn(e); return null; }
  },
  changed() { document.dispatchEvent(new CustomEvent("context-change")); },
  over(lines) { contextOver = lines || null; this.changed(); },
};

/* ================= router ================= */
const routes = [];
let current = null;
let navSeq = 0, shownSeq = 0; // the latest navigation, and the latest one whose page finished loading
// raw: the captures are handed over as they are in the address (a query its page reads with URLSearchParams, which
// decodes it once: decoded here first, a topic's "%26" would split it at "&").
export function route(pattern, load, { raw = false } = {}) { routes.push({ pattern, load, raw }); }
export function go(hash) { if (location.hash === hash) render(); else location.hash = hash; }

/* ---------- pages side by side: Tandem's cards ----------
   Elsewhere the router shows one page at a time in #view. While a holder is set (static/js/teacher-mode.js, in Tandem)
   each route gets a box of its own inside #view, one box per card of the panel: the page in front before goes behind,
   asleep when it can be (its park()), so what was typed, picked and scrolled is still there when its card comes back
   on stage; a page that can't sleep is unmounted, and drawn again when it comes back.
   The holder: place(hash) -> {box, sleeping} (the route's box, and the page asleep in it, handed over), stow(box, page,
   provider) (the page in front goes behind: the holder puts it to sleep or drops it; page null: it had none, or it was
   still loading), fresh(box) (a page is about to be drawn there), drawn(box, woke) (it was), spoilt(box) (a page drawn
   there too late, after the learner had gone on, was dropped: what it left goes). A page that can sleep has park()
   (false: not now), and may have unpark(), reroute(hash) (it takes another address of its own without being drawn
   again: true) and leaving() (why leaving it now would end something live, e.g. a speaking session). */
let holder = null, shownIn = null; // shownIn: the box the page in front was drawn into (#view, or one of the holder's)
export function setHolder(h) { holder = h; }
/** The page in front: why leaving it now would end something it runs ("" when nothing would). */
export function leavingNote() { try { return (current?.leaving?.() || "").trim(); } catch (e) { console.warn(e); return ""; } }
/** Whether el belongs to the page in front, or to the one being drawn for it: not a page asleep in another of Tandem's
    boxes, nor one that finished loading after the learner had gone on. A page that changes the address by itself
    (replaceState) asks first. */
export const inFront = (el) => !!shownIn?.contains(el);
/** Whether a page is still being drawn (the latest navigation hasn't finished loading). */
export const routing = () => shownSeq !== navSeq;
/** The page in front (its page object), once it has loaded: Tandem asks its canvas whether it takes the teacher's next
    card where it is (offer). */
export const frontPage = () => (routing() ? null : current);
const keepers = [];
/** What the app keeps about the page in front, for the modules that keep such things (clock.js: the study kind;
    common.js: the exercise the assistant sees, the German voice, the time a page slept; teacher-mode.js: the card keys).
    k: {save() -> what it keeps now, put(v, waking): put that back (waking: for a page that wakes, at its address now), park(box): a page asleep in box lets go of what it mustn't
    run or show behind another, wake(box): it comes forward}. The router saves as a page goes to sleep and puts back as
    it wakes; it saves again for each page that comes to the front, and puts that back after a page drawn too late (the
    learner had gone on) wrote over it. */
export function onPark(k) { keepers.push(k); }
/** Whether a page drawn now may take the keyboard focus (its first field): not while the learner is typing to the teacher
    (the chat's composer: the rest of their sentence would land in the page, R13), nor for a page Tandem's teacher brought
    on stage, until the learner acts in the panel (teacher-mode.js sets #app's data-tm-by). */
export const mayFocus = () => !document.activeElement?.closest?.("#composer") && document.getElementById("app")?.dataset.tmBy !== "teacher";
const each = (fn) => keepers.map((k, i) => { try { return fn(k, i); } catch (e) { console.warn(e); return undefined; } });
const saveKept = () => each((k) => k.save?.());
const putKept = (state, waking = false) => state && each((k, i) => k.put?.(state[i], waking));
let front = null; // the page in front's context provider and what the keepers kept, as it last came to the front
function keepFront() { front = { provider: contextProvider, state: saveKept() }; }
/** The page in `box` goes behind another: asleep, as it is, when it can be. -> {page, provider, state} or null (it
    can't sleep: the caller unmounts it). Its media stop, and its ids are put aside while it sleeps, since pages look their
    elements up by id in the whole document and must find the one in front. */
export function sleepPage(box, page, provider) {
  if (typeof page?.park !== "function") return null;
  // (something live, a conversation, ends as its page goes, as it always has: it isn't left running where nobody hears it)
  try { if ((page.leaving?.() || "").trim()) return null; } catch (e) { console.warn(e); return null; }
  try { if (page.park() === false) return null; } catch (e) { console.warn(e); return null; }
  const state = saveKept();
  each((k) => k.park?.(box));
  box.querySelectorAll("audio, video").forEach((m) => { try { m.pause(); } catch {} });
  box.querySelectorAll("[id]").forEach((n) => { n.dataset.sleepId = n.id; n.removeAttribute("id"); });
  return { page, provider, state };
}
/** It comes forward as it was: its ids back (before anything of it runs, which looks them up), what was kept, then its
    own unpark(). */
function wakePage(box, rec) {
  box.querySelectorAll("[data-sleep-id]").forEach((n) => { if (!document.getElementById(n.dataset.sleepId)) n.id = n.dataset.sleepId; delete n.dataset.sleepId; });
  putKept(rec.state, true);
  each((k) => k.wake?.(box));
  try { rec.page.unpark?.(); } catch (e) { console.warn(e); }
}
export function dropPage(page) { try { page?.unmount?.(); } catch (e) { console.warn(e); } }
const watched = new WeakSet();

/** Draw the route of the address. again: the page in front is drawn afresh (a page drawn too late painted over it). */
export async function render(again) {
  again = again === true; // (hashchange calls it with its event)
  const seq = ++navSeq;
  const hash = location.hash.replace(/^#/, "") || "/";
  // Eszett's pages live under #/de: any other address goes to Today.
  const german = /^\/de(\/|$|\?)/.test(hash);
  if (!german) return location.replace("#/de");
  const view = $("#view");
  let m = null;
  const found = routes.find((x) => (m = hash.match(x.pattern)));
  const spot = holder?.place(location.hash) || null; // (Tandem: the route's card's box)
  if (!found && !spot) { shownSeq = seq; notFound(view); return; }
  const r = found || { load: notFound }; // (in Tandem's panel, "Not found" is that card's page)
  {
    const box = spot?.box || view;
    // A page that takes another address of its own where it is (Tandem's canvas: another card) isn't drawn again.
    if (spot && current && box === shownIn && !again) {
      let took = false;
      try { took = !!current.reroute?.(location.hash); } catch (e) { console.warn(e); }
      if (took) { shownSeq = seq; markNav(hash); pageContext.changed(); keepFront(); return; }
    }
    const leaving = current;
    current = null;
    // (it goes behind; or, a page that returned nothing or was still loading, what it drew goes: its card draws it again)
    if (spot && shownIn && box !== shownIn) holder.stow(shownIn, again ? (dropPage(leaving), null) : leaving, contextProvider);
    else dropPage(leaving);
    pageContext.set(null);
    // A page asleep in the route's box comes forward as it was, when it takes this address. It wakes first (its ids
    // back, its own state), since taking another address (reroute) looks up its elements.
    const sleeping = spot?.sleeping;
    if (sleeping) {
      const want = location.hash;
      shownIn = box;
      wakePage(box, sleeping);
      let takes = sleeping.href === want;
      if (!takes) try { takes = !!sleeping.page.reroute?.(want); } catch (e) { console.warn(e); }
      if (takes) {
        current = sleeping.page;
        pageContext.set(sleeping.provider);
        shownSeq = seq;
        markNav(hash);
        keepFront();
        holder.drawn(box, true);
        return;
      }
      dropPage(sleeping.page);
      box.replaceChildren();
    }
    if (spot) holder.fresh(box);
    shownIn = box;
    // The page on screen stays until the next one has painted, so a tab of the same hub swaps in place with no blank
    // between; only a slow load shows the spinner.
    const was = box.firstElementChild;
    setTimeout(() => { if (seq === navSeq && shownSeq !== seq && box.firstElementChild === was) box.innerHTML = `<div class="page-loading"><span class="spark spin">${ICONS.spark}</span></div>`; }, 400);
    markNav(hash);
    try {
      const page = await r.load(box, ...(m || []).slice(1).map((x) => (x === undefined || r.raw ? x : decodeURIComponent(x))));
      if (seq !== navSeq) return superseded(page, box);
      current = page || null;
    } catch (e) {
      if (seq !== navSeq) return box === view ? undefined : superseded(null, box); // (in a box of Tandem's: what it left goes)
      console.error(e);
      box.innerHTML = `<div class="page"><div class="empty-state">${icon("alert")}<h2>Couldn't load this page</h2><p>${esc(e.message)}</p></div></div>`;
    }
    shownSeq = seq;
    keepFront();
    hoistCrumb(box);
    setupFade(box);
    if (spot) {
      if (!watched.has(box)) { watched.add(box); new MutationObserver(() => hoistCrumb(box)).observe(box, { childList: true }); }
      holder.drawn(box, false);
    }
  }
}
function notFound(view) { view.innerHTML = `<div class="page"><div class="empty-state"><h2>Not found</h2><p><a href="#/">Back to Today</a></p></div></div>`; }

/** A page's breadcrumb ("← Playground") stays put while the page scrolls: it moves out of the scrolling page into a bar
    of its own above it, on the title-bar row, lined up with the page's content. Pages that paint themselves again
    later get the same (an observer on #view, and on each of Tandem's boxes, which have their own). */
function hoistCrumb(view) {
  // (One already in its bar stays; one outside a .page-inner, like a library document's, has no column to line up with.)
  const crumb = view.querySelector(":scope > :not(.crumb-bar, .tm-box) .page-inner .back.top");
  const page = crumb && [...view.children].find((c) => c.contains(crumb));
  if (!page) return;
  const inner = crumb.closest(".page-inner");
  const bar = document.createElement("div");
  bar.className = "crumb-bar";
  bar.innerHTML = `<div class="crumb-inner"></div>`;
  const cs = getComputedStyle(inner);
  Object.assign(bar.firstChild.style, { maxWidth: cs.maxWidth, paddingLeft: cs.paddingLeft, paddingRight: cs.paddingRight });
  bar.firstChild.appendChild(crumb);
  view.insertBefore(bar, page);
}
new MutationObserver(() => hoistCrumb($("#view"))).observe(document.getElementById("view") || document.body, { childList: true });

/** The sidebar link of the page: the longest data-nav prefix that matches (a link may list several). */
function markNav(hash) {
  let best = null, len = -1;
  document.querySelectorAll("[data-nav]").forEach((a) => {
    a.classList.remove("active");
    for (const nav of a.dataset.nav.split(" ")) {
      const hit = hash === "/" ? nav === "today" : hash === "/" + nav || hash.startsWith("/" + nav + "/") || hash.startsWith("/" + nav + "?");
      if (hit && nav.length > len) { best = a; len = nav.length; }
    }
  });
  best?.classList.add("active");
}

/** A page that finished loading after the learner had already gone on to another: it must not stay mounted, nor
    keep the assistant's context. In #view it has painted over the later page, if that one was already on screen: the
    later one is drawn again. In one of Tandem's boxes behind the page in front, what it drew goes, and the page in front
    stays as it is: its context and what the app keeps about it (the study kind, the card keys) are put back, since the
    late page set its own as it loaded. */
function superseded(page, box) {
  dropPage(page);
  const behind = box !== shownIn && box !== $("#view");
  if (behind) holder?.spoilt(box);
  const settled = shownSeq === navSeq; // (else the later page is still loading: it sets its own as it lands)
  if (behind && settled && shownIn?.isConnected) {
    pageContext.set(front?.provider || null);
    putKept(front?.state);
    return;
  }
  pageContext.set(null);
  if (settled) render(true);
}

/** Scroll areas fade their content under the top edge once scrolled. */
export function setupFade(root) {
  root.querySelectorAll(".fade-top").forEach((n) => {
    if (n.dataset.fade) return;
    n.dataset.fade = "1";
    const update = () => n.classList.toggle("scrolled", n.scrollTop > 2);
    n.addEventListener("scroll", update, { passive: true });
    update();
  });
}

/* ================= shared state refresh ================= */
// Pages call refreshBadges() after changing progress so the sidebar counts stay current. deState: Eszett's
// /api/de/state when the page already has it, so it isn't fetched again.
let badgeTimer;
export function refreshBadges(deState = null) {
  clearTimeout(badgeTimer);
  badgeTimer = setTimeout(async () => {
    try {
      const d = deState || await api("/api/de/state");
      const setBadge = (id, text, hot) => { const b = $("#" + id); if (b) { b.textContent = text || ""; b.classList.toggle("hot", !!hot); } };
      setBadge("badge-de-review", d.cards.due ? String(d.cards.due) : "", d.cards.due >= 20);
      setBadge("badge-de-level", d.level);
    } catch {}
  }, 150);
}

/* ---------- dropdowns: our own list in place of the system's ---------- */
// Every <select> (not multiple, not hidden, no data-native) gets a button and a list of our own. The select stays in
// the page, hidden, so pages keep reading .value and listening for "change".
const SELECT_VALUE = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value");
const SELECT_INDEX = Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "selectedIndex");

export function dropdown(sel) {
  if (sel.dataset.dd || sel.multiple || sel.size > 1 || sel.hidden || "native" in sel.dataset) return;
  sel.dataset.dd = "1";
  sel.classList.add("dd-native");
  const btn = document.createElement("button");
  btn.type = "button";
  btn.setAttribute("aria-haspopup", "listbox");
  btn.setAttribute("aria-expanded", "false");
  const sync = () => {
    btn.className = ["dd-btn", ...[...sel.classList].filter((c) => c !== "dd-native")].join(" ");
    btn.disabled = sel.disabled;
    if (sel.title) btn.title = sel.title;
    const o = sel.options[SELECT_INDEX.get.call(sel)];
    btn.innerHTML = `<span class="dd-label">${esc(o ? o.label : "")}</span>${ICONS.down}`;
  };
  // .value and .selectedIndex set from code show on the button too.
  for (const [k, d] of [["value", SELECT_VALUE], ["selectedIndex", SELECT_INDEX]])
    Object.defineProperty(sel, k, { configurable: true, get: () => d.get.call(sel), set: (v) => { d.set.call(sel, v); sync(); } });
  sel.focus = (opts) => btn.focus(opts); // the select is hidden: focusing it (modal(), a page) focuses the button
  new MutationObserver(sync).observe(sel, { attributes: true, attributeFilter: ["class", "disabled", "title"], childList: true, subtree: true, characterData: true });
  sel.addEventListener("change", sync);
  sel.after(btn);
  sync();

  let menu = null;
  const close = (refocus) => {
    if (!menu) return;
    menu.remove(); menu = null;
    btn.setAttribute("aria-expanded", "false");
    document.removeEventListener("pointerdown", away, true);
    document.removeEventListener("scroll", onScroll, true);
    window.removeEventListener("resize", onResize);
    window.removeEventListener("hashchange", onNav);
    if (refocus) btn.focus();
  };
  const away = (e) => { if (!menu?.contains(e.target) && !btn.contains(e.target)) close(); };
  const onNav = () => close(); // (the page changed under it: the list is in <body>, so it would outlive its page)
  // The window resizing (on a phone, the keyboard going away as the button takes focus): the list follows its button.
  const onResize = () => { if (!menu) return; if (btn.isConnected) place(); else close(); };
  // The page scrolling under it: the list follows its button, and closes once the button leaves the window.
  const onScroll = (e) => {
    if (!menu || menu.contains(e.target)) return;
    const r = btn.getBoundingClientRect();
    if (!btn.isConnected || r.bottom < 0 || r.top > innerHeight) close(); else place();
  };
  // Below the button, or above it when there's more room there; scrolls inside when long.
  const place = () => {
    const r = btn.getBoundingClientRect(), below = innerHeight - r.bottom - 12, above = r.top - 12;
    menu.style.minWidth = `${r.width}px`;
    menu.style.maxHeight = "";
    const up = menu.scrollHeight > below && above > below;
    menu.style.maxHeight = `${Math.max(120, up ? above : below)}px`;
    menu.style.left = `${Math.max(8, Math.min(r.left, innerWidth - menu.offsetWidth - 8))}px`;
    menu.style.top = `${up ? Math.max(8, r.top - 6 - menu.offsetHeight) : r.bottom + 6}px`;
  };
  const choose = (i) => {
    if (i !== SELECT_INDEX.get.call(sel)) {
      SELECT_INDEX.set.call(sel, i);
      sync();
      sel.dispatchEvent(new Event("input", { bubbles: true }));
      sel.dispatchEvent(new Event("change", { bubbles: true }));
    }
    close(true);
  };
  const open = () => {
    if (btn.disabled || menu) return close();
    menu = document.createElement("div");
    menu.className = "dd-menu";
    menu.setAttribute("role", "listbox");
    const item = (o) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "dd-item";
      b.setAttribute("role", "option");
      b.setAttribute("aria-selected", String(o.selected));
      b.disabled = o.disabled;
      b.innerHTML = `<span>${esc(o.label)}</span>${o.selected ? `<span class="tick">${ICONS.check}</span>` : ""}`;
      b.onclick = () => choose(o.index);
      menu.appendChild(b);
    };
    for (const n of sel.children) {
      if (n.tagName === "OPTGROUP") {
        menu.insertAdjacentHTML("beforeend", `<div class="dd-group">${esc(n.label)}</div>`);
        [...n.children].forEach(item);
      } else item(n);
    }
    document.body.appendChild(menu);
    place();
    btn.setAttribute("aria-expanded", "true");
    const items = () => [...menu.querySelectorAll(".dd-item:not(:disabled)")];
    (menu.querySelector('.dd-item[aria-selected="true"]') || items()[0])?.focus({ preventScroll: true });
    menu.querySelector('.dd-item[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
    menu.onkeydown = (e) => {
      const all = items(), at = all.indexOf(document.activeElement);
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); all[Math.max(0, Math.min(all.length - 1, at + (e.key === "ArrowDown" ? 1 : -1)))]?.focus(); }
      else if (e.key === "Home" || e.key === "End") { e.preventDefault(); all[e.key === "Home" ? 0 : all.length - 1]?.focus(); }
      else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(true); }
      else if (e.key === "Tab") close(true);
      else if (e.key.length === 1 && /\S/.test(e.key)) { // type to jump: the next item starting with that letter
        const k = e.key.toLowerCase(), order = [...all.slice(at + 1), ...all.slice(0, at + 1)];
        order.find((b) => b.textContent.trim().toLowerCase().startsWith(k))?.focus();
      }
    };
    document.addEventListener("pointerdown", away, true);
    document.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", onResize);
    window.addEventListener("hashchange", onNav);
  };
  btn.onclick = open;
  btn.onkeydown = (e) => { if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); open(); } };
  // A <label> around the select points at it; send its clicks to the button instead.
  sel.closest("label")?.addEventListener("click", (e) => { if (e.target !== btn && !btn.contains(e.target) && !menu) { e.preventDefault(); btn.focus(); } });
}

/** Turns every <select> under root, now and added later, into our dropdown. */
export function setupDropdowns(root = document.body) {
  const scan = (n) => { if (n.nodeType !== 1) return; if (n.tagName === "SELECT") dropdown(n); else n.querySelectorAll("select").forEach(dropdown); };
  scan(root);
  new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach(scan))).observe(root, { childList: true, subtree: true });
}
