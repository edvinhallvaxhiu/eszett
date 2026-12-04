// Deutsch · Memories, read as a wiki: the pages the Learner Mind writes (mind/okf/, an Open Knowledge Format
// bundle, and mind/index.md, what the tutor reads), as they are on disk, the same text every Claude in the course
// reads. A side list of every page by section (with a filter), the page itself with its links followed inside the
// app, its sources and what it links to and from. Managing (Edit, Forget…) stays on the main page.
import { $, $$, esc, icon, ICONS, pageContext, renderMarkdown, ago, bar, store } from "/js/core.js";
import { de, studyKind, ownKey } from "./common.js";
import { TYPE, trust, source, confWord, sourcesOf } from "./mind.js";

// The wiki's folders, in reading order (the bundle has a folder per type).
const ORDER = [["goal", "Goal"], ["gap", "Gaps"], ["strength", "Strengths"], ["works", "What works"], ["doesnt", "What doesn't"],
  ["preference", "Preferences"]];
const href = (path) => `#/de/mind/wiki/${path.split("/").map(encodeURIComponent).join("/")}`;
const pageOf = (x) => `${x.type}/${x.slug}.md`;

/** A link in a page, resolved against the page's folder (the bundle links "/gap/x.md", "x.md", "/gap/"). */
function resolve(link, from) {
  if (!link || /^(https?:|mailto:|#)/.test(link)) return null;
  const parts = link.startsWith("/") ? [] : from.split("/").slice(0, -1);
  for (const seg of link.split("#")[0].split("/")) {
    if (seg === "..") parts.pop();
    else if (seg && seg !== ".") parts.push(seg);
  }
  let path = parts.join("/");
  if (!path || link.endsWith("/")) path += (path ? "/" : "") + "index.md";
  return path;
}

export async function render(view, path = "") {
  studyKind("browse");
  path = path || "index.md";
  const [d, page, pg] = await Promise.all([de("mind"), de(`mind/wiki?path=${encodeURIComponent(path)}`).catch((e) => ({ error: e.message })),
    de("pg/sessions").catch(() => ({ sessions: [] }))]);
  const items = (d.items || []).filter((x) => x.status !== "deprecated" && x.slug);
  const byId = Object.fromEntries((d.items || []).map((x) => [x.id, x]));
  const titles = Object.fromEntries((pg.sessions || []).map((s) => [s.id, s.title || s.focus || ""]));
  const item = page.memory_id ? byId[page.memory_id] : null;

  // The tree, by page title: the overview, what the tutor reads, a section per kind, what changed.
  // Folders open and close (remembered); the one holding the page on screen is always open.
  const closed = new Set(store.get(ownKey("mind.wiki.closed"), []));
  const file = (to, label, { cls = "", q = "", draft = false, tip = "" } = {}) =>
    `<a class="mw-file ${cls} ${to === path ? "on" : ""}" href="${href(to)}" title="${esc(tip || label)}"${q ? ` data-q="${esc(q)}"` : ""}><span>${esc(label)}</span>${draft ? `<span class="mw-draft" title="Tentative"></span>` : ""}</a>`;
  const folder = (t, label, xs) => {
    const open = !closed.has(t) || path.startsWith(t + "/");
    return `<div class="mw-folder ${open ? "open" : ""}" data-type="${t}">
      <button type="button" class="mw-dir" data-dir="${t}" aria-expanded="${open}">${ICONS.chevron}<span>${esc(label)}</span><span class="muted small mw-count">${xs.length}</span></button>
      <div class="mw-kids">${file(`${t}/index.md`, "Overview", { cls: "mw-index" })}
        ${xs.map((x) => file(pageOf(x), x.title || x.text, { cls: "mw-page-link", q: `${x.title} ${x.text}`.toLowerCase(), draft: x.status === "draft" })).join("")}</div></div>`;
  };
  view.innerHTML = `<div class="page mw-shell"><div class="page-inner mw-page">
    <a class="back top" href="#/de/mind">${ICONS.arrowLeft}All memories</a>
    <div class="page-head"><div><h1>Memories</h1></div></div>
    <div class="mw-layout">
      <nav class="mw-nav" aria-label="Wiki pages">
        <input class="mw-filter" type="search" placeholder="Filter pages…" aria-label="Filter pages">
        <div class="mw-tree fade-top">
          ${file("index.md", "Overview")}
          ${file("tutor", "What the tutor reads")}
          ${ORDER.map(([t, label]) => { const xs = items.filter((x) => x.type === t); return xs.length ? folder(t, label, xs) : ""; }).join("")}
          ${file("log.md", "What changed")}
        </div>
      </nav>
      <article class="mw-article fade-top">${page.error ? `<p class="muted">${esc(page.error)}</p>` : article(page, item, byId, titles, path)}</article>
    </div>
  </div></div>`;
  $$(".mw-dir[data-dir]", view).forEach((b) => b.addEventListener("click", () => {
    const f = b.parentElement, open = !f.classList.contains("open");
    f.classList.toggle("open", open);
    b.setAttribute("aria-expanded", open);
    open ? closed.delete(b.dataset.dir) : closed.add(b.dataset.dir);
    store.set(ownKey("mind.wiki.closed"), [...closed]);
  }));

  // A footnote mark scrolls to its source: "#fn-s1" as the location's hash would be a route (the router leaves the wiki).
  $$(".mw-fn a", view).forEach((a) => a.addEventListener("click", (e) => {
    e.preventDefault();
    const li = view.querySelector(`.mw-notes li[id="${CSS.escape(a.getAttribute("href").slice(1))}"]`);
    $$(".mw-notes li.on", view).forEach((x) => x.classList.remove("on"));
    li?.classList.add("on");
    li?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }));
  // Links inside a page stay in the wiki.
  $$(".mw-body a[href]", view).forEach((a) => {
    const to = resolve(a.getAttribute("href"), path === "tutor" ? "" : path);
    if (to) a.setAttribute("href", href(to.replace(/^okf\//, "")));
  });
  // Filtering shows the matching pages with their folders (opened), and hides the rest.
  $(".mw-filter", view).addEventListener("input", (e) => {
    const q = e.target.value.trim().toLowerCase();
    $(".mw-tree", view).classList.toggle("filtering", !!q);
    $$(".mw-page-link", view).forEach((a) => (a.hidden = !!q && !a.dataset.q.includes(q)));
    $$(".mw-folder[data-type]", view).forEach((g) => (g.hidden = !!q && !$$(".mw-page-link", g).some((a) => !a.hidden)));
  });
  $(".mw-nav .on", view)?.scrollIntoView({ block: "nearest" });

  pageContext.set(() => ({
    label: "Deutsch · Memories (wiki)",
    context: { page: "Eszett: the Learner Mind read as a wiki (the pages every Claude in the course reads about the learner)",
      wiki_page: path, text: (page.body || "").slice(0, 4000) },
    suggestions: ["Is anything on this page wrong or out of date?", "How do I work on this?"],
  }));
}

/** The page: for a concept, a header from the item's own data (kind, how sure, how confirmed, where seen), then its text. */
function article(page, x, byId, titles, path) {
  // Footnotes ("[^s1]" and "[^s1]: …") become numbered marks and a list of sources under the page.
  const notes = [];
  let body = (page.body || "").replace(/^\[\^([\w-]+)\]:\s*(.*)$/gm, (_, id, text) => { notes.push({ id, text }); return ""; });
  body = body.replace(/\[\^([\w-]+)\]/g, (_, id) => `<sup class="mw-fn"><a href="#fn-${esc(id)}">${esc(id.replace(/^s/, ""))}</a></sup>`);
  if (x) body = body.replace(/^#\s+.*\n?/, ""); // (the header shows the title)
  else body = body.replace(/^#\s+Learner Mind\b.*\n?/, "").replace(/Concept pages are under okf\/[^.]*\.\s*/, ""); // (the page's heading says it; no paths on screen)
  const html = `<div class="md-render mw-body">${renderMarkdown(body, { inWordBold: true })}</div>`;
  const fnList = notes.length ? `<div class="mw-notes"><div class="eyebrow">Sources</div><ol>${notes.map((n) => `<li id="fn-${esc(n.id)}">${esc(n.text)}</li>`).join("")}</ol></div>` : "";
  if (!x) {
    const what = page.kind === "tutor" ? `<p class="muted small mw-note">Word for word what the tutor reads before it answers you.</p>`
      : page.kind === "log" ? `<p class="muted small mw-note">Everything Claude and you changed, newest first.</p>` : "";
    return what + html + fnList;
  }
  const [, label, ic] = TYPE[x.type] || [x.type, x.type, "spark"];
  const [tk, tLabel, tTone, tTip] = trust(x);
  const c = x.confidence || 0;
  const seen = sourcesOf(x).map((s) => source(s, titles)).filter((s) => s.label);
  const linksTo = (x.related || []).map((id) => byId[id]).filter((y) => y && y.slug && y.status !== "deprecated");
  const linkedFrom = Object.values(byId).filter((y) => (y.related || []).includes(x.id) && y.slug && y.status !== "deprecated");
  const link = (y) => `<a href="${href(pageOf(y))}">${esc(y.title || y.text)}</a>`;
  return `<header class="mw-head-block">
      <div class="mw-kind">${icon(ic)}<span>${esc(label)}</span>${x.pinned ? `<span class="chip">Pinned</span>` : ""}${x.private ? `<span class="chip">Private</span>` : ""}</div>
      <h1 class="mw-title">${esc(x.title || x.text)}</h1>
      <div class="mw-meta small">
        <span class="chip ${tTone}" title="${esc(tTip)}">${esc(tLabel)}</span>
        <span class="mw-conf" title="${Math.round(c * 100)}% sure">${bar(c, "mw-bar")}<span class="muted">${confWord(c)}</span></span>
        ${x.evidence_count ? `<span class="muted">seen ${x.evidence_count}×</span>` : ""}
        ${x.updated ? `<span class="muted">updated ${esc(ago(Date.parse(x.updated)))}</span>` : ""}
        ${(x.tags || []).map((t) => `<span class="chip mw-tag">${esc(t.replace(/^[a-z]+:/, ""))}</span>`).join("")}
      </div>
    </header>
    ${html}
    ${x.detail ? `<div class="mw-detail"><div class="eyebrow">What works for this</div><p>${esc(x.detail)}</p></div>` : ""}
    ${seen.length ? `<div class="mw-seen"><div class="eyebrow">Seen in</div><div class="chips">${seen.map((s) => s.href ? `<a class="chip" href="${esc(s.href)}">${esc(s.label)}</a>` : `<span class="chip">${esc(s.label)}</span>`).join("")}</div></div>` : ""}
    ${linksTo.length || linkedFrom.length ? `<div class="mw-rel">${linksTo.length ? `<div><div class="eyebrow">Related</div>${linksTo.map(link).join("")}</div>` : ""}
      ${linkedFrom.length ? `<div><div class="eyebrow">Linked from</div>${linkedFrom.map(link).join("")}</div>` : ""}</div>` : ""}
    ${fnList}
    <p class="muted small mw-manage">${x.status === "draft" ? "Tentative: more evidence firms it up or retires it. " : ""}<a href="#/de/mind">Edit or forget it on the main page</a></p>`;
}
