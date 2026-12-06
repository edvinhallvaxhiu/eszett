// Plays an explainer card. A card is HTML with scripts, written by the course or by the tutor, so it never runs in the
// app's page: each gets a frame with no origin (no cookies, no storage, no reaching the app) and a policy with no network.
// All it can do is tell this page its height, a script error, a German text to say aloud, or that the learner is active.
import { speak } from "/language/js/common.js";
import { markActive } from "/language/js/clock.js";

// A course card (reviewed) may have scripts of its own. One the tutor wrote can't: only the kit runs, by its nonce, which
// also closes what no policy covers once a card has script (navigating its frame away, WebRTC).
const policy = (scripts) => `default-src 'none'; style-src 'unsafe-inline'; script-src ${scripts}; img-src data:; font-src data:; media-src data:; form-action 'none'; base-uri 'none'`;
const TOKENS = ["--bg", "--surface", "--surface-2", "--border", "--border-strong", "--text", "--text-2", "--muted", "--accent", "--accent-strong", "--accent-soft", "--ok", "--danger", "--code-bg", "--sans", "--serif", "--mono",
  // (the kit's buttons, focus ring, corners, control height and type sizes are the app's)
  "--focus", "--lh-btn", "--lh-btn-hover", "--lh-ink", "--lh-ink-hover", "--lh-on-ink", "--act", "--act-hover", "--on-act",
  "--r-ctl", "--r-card", "--ctl", "--fs-caption", "--fs-footnote", "--fs-body", "--fs-heading", "--fs-reading",
  // (its scrollbars are the app's too: kit.css repeats app.css's rules, which can't reach into the frame)
  "--scroll-thumb", "--scroll-thumb-hover", "--r-pill"];

let kit = null;
// (A load that failed is forgotten, so the next card tries again: a server restarting must not break cards until a reload.)
const loadKit = () => (kit ||= Promise.all(["kit.css", "kit.js"].map((f) => fetch(`/language/explainers/${f}`).then((r) => { if (!r.ok) throw new Error("The card kit didn't load."); return r.text(); })))
  .catch((e) => { kit = null; throw e; }));

const isDark = () => {
  const t = document.documentElement.dataset.theme;
  return t ? t === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
};
function tokens() {
  const cs = getComputedStyle(document.documentElement);
  return `:root { color-scheme: ${isDark() ? "dark" : "light"}; ${TOKENS.map((t) => `${t}: ${cs.getPropertyValue(t).trim()};`).join(" ")} }`;
}

const live = new Map(); // a frame's window → {frame, onError, said}
window.addEventListener("message", (e) => {
  const f = live.get(e.source), m = e.data;
  if (!f || !m || m.ex !== true) return;
  if (m.type === "size") {
    f.frame.style.height = `${Math.max(40, Math.min(4000, +m.h || 0))}px`;
    f.frame.dataset.wide = m.wide ? "1" : "";
  } else if (m.type === "say" && typeof m.text === "string") {
    // Only when the learner just tapped it, and not often: each clip spends the voice allowance everyone shares.
    if (navigator.userActivation && !navigator.userActivation.isActive) return;
    if (Date.now() - (f.said || 0) < 800) return;
    f.said = Date.now();
    speak(m.text.slice(0, 300));
  } else if (m.type === "activity") {
    if (document.hasFocus()) markActive(); // (the learner working on the card: the study clock's input)
  } else if (m.type === "error") {
    f.frame.dataset.error = String(m.message).slice(0, 300);
    f.onError?.(f.frame.dataset.error);
  }
});
const retheme = () => {
  for (const [win, f] of live) {
    if (!f.frame.isConnected) { live.delete(win); continue; }
    f.frame.style.colorScheme = isDark() ? "dark" : "light";
    win.postMessage({ ex: true, type: "theme", css: tokens(), dark: isDark() }, "*");
  }
};
new MutationObserver(retheme).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", retheme);

/** Plays `html` (a card's body, no head) in `host`, replacing what's there. */
export async function mountCard(host, html, { title = "Explainer card", onError, ownScripts = false } = {}) {
  const [css, js] = await loadKit();
  for (const [win, f] of live) if (!f.frame.isConnected) live.delete(win);
  const frame = document.createElement("iframe");
  frame.className = "ex-frame";
  frame.title = title;
  frame.setAttribute("sandbox", "allow-scripts");
  frame.setAttribute("referrerpolicy", "no-referrer");
  frame.style.colorScheme = isDark() ? "dark" : "light"; // (a frame whose scheme differs from its page's isn't see-through)
  const nonce = crypto.getRandomValues(new Uint32Array(4)).join("");
  frame.srcdoc = `<!doctype html><html lang="de"${isDark() ? " data-dark" : ""}${document.documentElement.classList.contains("classic-scroll") ? ' class="classic-scroll"' : ""}><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${policy(ownScripts ? "'unsafe-inline'" : `'nonce-${nonce}'`)}"><meta name="viewport" content="width=device-width, initial-scale=1"><style id="ex-tokens">${tokens()}</style><style>${css}</style><script nonce="${nonce}">${js}</script></head><body><div class="ex">${html}</div></body></html>`;
  let loads = 0;
  frame.addEventListener("load", () => { // a second load means the card sent itself somewhere else: it stops here
    if (++loads > 1) { live.delete(frame.contentWindow); frame.remove(); host.innerHTML = `<p class="muted small">This card tried to leave its page, so it was stopped.</p>`; }
  });
  host.replaceChildren(frame);
  live.set(frame.contentWindow, { frame, onError });
  return frame;
}
