// A Playground card: its frame (number, kind, title, level, exam part, "Save as drill") around the body its type
// renders. The types live by skill in read.js, listen.js, speak.js, write.js and practice.js, loaded when first
// needed; each exports `renderers`: {type: (body, spec, ctx) => cleanup?}.
//
// ctx, as a renderer gets it:
//   done, result   the card is finished: show it with its result (the learner's answers, the feedback), no inputs
//   submit(result) finish the card: {score 0-1 or null, summary (one or two lines for the teacher: how it went, what
//                  was missed), answers (whatever is needed to show it done again), feedback, errors [{wrong, right,
//                  why, topic}], missed_topics, band, secs, choice}
//   assess(p)      Claude's assessment of a free answer: p = {spec, answer, secs?, note?} → ASSESS_SCHEMA's object
//   imageUrl(file) the URL of a card's picture
//   mode           "session" (on the canvas) or "drill" (done again from Saved)
//   tell(text)     (session only) say something to the Playground teacher, e.g. the option a choice card picked
import { $, esc, ICONS, icon, toast } from "/js/core.js";

export const TYPES = {
  reading: ["Reading", "book", "read"], headings: ["Headings", "book", "read"], ads: ["Ads and situations", "book", "read"],
  opinions: ["Who thinks what", "users", "read"], gap_text: ["Gap text", "book", "read"],
  listening: ["Listening", "headphones", "listen"], dictation: ["Dictation", "headphones", "listen"], ear: ["Ear training", "volume", "listen"],
  picture: ["Describe the picture", "image", "speak"], roleplay: ["Role-play", "users", "speak"], dialogue: ["Guided dialogue", "users", "speak"],
  presentation: ["Short talk", "mic", "speak"],
  question_cards: ["Question cards", "mic", "speak"], shadowing: ["Shadowing", "mic", "speak"],
  email: ["Email", "pencil", "write"], form: ["Form", "pencil", "write"], forum: ["Forum post", "pencil", "write"], essay: ["Essay", "pencil", "write"],
  picture_story: ["Picture story", "image", "write"], register: ["Formal or informal", "pencil", "write"],
  translation: ["Translate into German", "pencil", "write"],
  exercises: ["Exercises", "type", "practice"], lesson: ["Mini lesson", "bulb", "practice"], words: ["Words from this session", "layers", "practice"],
  plan: ["Plan for today", "map", "practice"], choice: ["Your choice", "shuffle", "practice"], wrap: ["Wrap-up", "flag", "practice"],
};
export const META = new Set(["plan", "choice", "wrap"]);
/** A 0-1 score's band (good, mid, low), and its badge. */
export const scoreClass = (x) => (x >= 0.75 ? "good" : x >= 0.5 ? "mid" : "low");
export const scoreBadge = (x) => `<span class="pg-badge ${scoreClass(x)}">${Math.round(x * 100)}%</span>`;
export const CATEGORIES = { reading: ["Reading", "book"], listening: ["Listening", "headphones"], speaking: ["Speaking", "mic"], writing: ["Writing", "pencil"], grammar: ["Grammar & words", "type"] };

const modules = {};
const load = (name) => (modules[name] ||= import(`./${name}.js`));

/** Render card {n, spec, state, result} into host. ctx: see above, plus onSaveDrill() (session cards) and
    actions (extra HTML for the head). Returns {destroy()}. */
export async function renderCard(host, card, ctx) {
  const s = card.spec, [label, ic, mod] = TYPES[s.type] || [s.type, "spark", null];
  const done = card.state === "done";
  host.className = `pg-card t-${s.type} ${done ? "is-done" : card.state === "preparing" ? "is-preparing" : "is-open"}${META.has(s.type) ? " is-meta" : ""}`;
  host.dataset.n = card.n || "";
  const score = done && typeof card.result?.score === "number" ? card.result.score : null;
  host.innerHTML = `<header class="pg-card-head">
      <div class="pg-card-kind">${icon(ic)}<span>${card.n ? `${card.n} · ` : ""}${esc(label)}</span>${s.exam ? `<span class="chip exam">${esc(s.exam)}</span>` : ""}</div>
      <div class="pg-card-tools">${score !== null ? scoreBadge(score) : done ? `<span class="pg-badge">${ICONS.check}</span>` : ""}
        <span class="level-badge lv-${esc(s.level)}">${esc(s.level)}</span>${ctx.actions || ""}
        ${!META.has(s.type) && ctx.onSaveDrill && card.state !== "preparing" ? `<button type="button" class="icon-btn pg-save ${card.drill ? "on" : ""}" title="${card.drill ? "Saved" : "Save to do again later"}">${ICONS.bookmark}</button>` : ""}</div>
    </header>
    ${s.title && !META.has(s.type) ? `<h3 class="pg-card-title de-text">${esc(s.title)}</h3>` : ""}
    ${s.intro ? `<p class="pg-intro">${esc(s.intro)}</p>` : ""}
    ${(s.focus || []).length ? `<div class="pg-focus">${s.focus.map((f) => `<span class="chip">${esc(f)}</span>`).join("")}</div>` : ""}
    <div class="pg-card-body"></div>`;
  $(".pg-save", host)?.addEventListener("click", async (e) => {
    const b = e.currentTarget;
    try { await ctx.onSaveDrill(); b.classList.add("on"); b.title = "Saved"; } catch (err) { toast(err.message); }
  });
  const body = $(".pg-card-body", host);
  if (card.state === "preparing") {
    body.innerHTML = `<div class="pg-working"><span class="spark spin">${ICONS.spark}</span>Finding a photo that shows the scene, and checking it fits…</div>`;
    return { destroy() {} };
  }
  let cleanup = null;
  try {
    const fn = mod ? (await load(mod)).renderers?.[s.type] : null;
    if (!fn) throw new Error(`This app can't show a ${s.type} card yet.`);
    cleanup = await fn(body, s, { ...ctx, done, result: card.result || null, n: card.n });
  } catch (e) {
    console.error(e);
    body.innerHTML = `<div class="msg-error">${esc(e.message)}</div>`;
  }
  return { destroy() { try { typeof cleanup === "function" ? cleanup() : cleanup?.destroy?.(); } catch {} } };
}
