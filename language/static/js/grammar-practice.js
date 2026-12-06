// Exercises one at a time: a grammar rule's, a card's and a unit point's, with a running count. A rule's are fresh, written
// by Claude for its page (deutsch.py _do_fresh), so they're never the unit's own.
import { $, $$, esc, icon, ICONS, toast, mayFocus } from "/js/core.js";
import { de, exercise, job, sittingDone, pageSecs, handInSpot, answerOf } from "./common.js";

/** items: [{ex, key?, topic?, tag?}], plain exercises work too. answered: {index: ok}. onAnswer(i, result) saves one.
    count(text): the count, whenever it changes. end(el): fills what shows after the last one. quiet: don't take the focus.
    meta(k, item): a line over exercise k (its own record, say), painted when it shows and after each answer.
    sitting: {title, where, href}: in Tandem, reaching the end after answering here notes the set as finished (common.js
    sittingDone), once, for the learner's Hand in, which the end offers beside the page's own next actions (handInSpot);
    a set opened already finished, or left midway, notes nothing. */
export function exerciseRunner(host, items, { answered = {}, onAnswer, topic, count, end, start, quiet = false, meta, sitting }) {
  const list = items.map((x) => (x.ex ? x : { ex: x }));
  const open = list.findIndex((_, k) => answered[k] === undefined);
  let at = start ?? (open < 0 ? list.length : open);
  host.innerHTML = `<div class="xr"><div class="xr-dots">${list.map((x, k) => `<button type="button" class="xr-dot" data-k="${k}" title="${k + 1}${x.tag ? ` · ${esc(x.tag)}` : ""}"></button>`).join("")}</div>
    <div class="card xr-card">${meta ? `<div class="xr-meta muted small"></div>` : ""}<div class="xr-stage"></div>
      <div class="xr-end" hidden></div>
      <div class="xr-nav"><button class="btn xr-prev" type="button">${ICONS.arrowLeft}Back</button><span class="spacer"></span><button class="btn xr-next" type="button">Skip${ICONS.arrowRight}</button><span class="xr-check"></span></div></div></div>`;
  const stage = $(".xr-stage", host), mounted = new Map();
  let here = 0, from = 0, told = false; // (answers given in this visit, the active time at the first of them, the end told)
  const paintMeta = () => { const el = $(".xr-meta", host); if (el) { el.innerHTML = at < list.length ? meta(at, list[at]) || "" : ""; el.hidden = !el.innerHTML; } };
  const paintCount = () => {
    const done = Object.keys(answered).length, right = Object.values(answered).filter(Boolean).length;
    count?.(`${Math.min(done, list.length)} of ${list.length} done${done ? ` · ${right} right` : ""}`);
    $$(".xr-dot", host).forEach((d) => {
      const k = +d.dataset.k;
      d.classList.toggle("on", k === at);
      d.classList.toggle("right", answered[k] === true);
      d.classList.toggle("wrong", answered[k] === false);
    });
    const done2 = at < list.length && answered[at] !== undefined;
    const now = mounted.get(at);
    mounted.forEach((m) => { if (m.check) m.check.hidden = m !== now || m.api.done; });
    const checking = now?.check && !now.api.done; // (Check is the row's main button until there's an answer)
    $(".xr-next", host).innerHTML = at >= list.length - 1 ? `Finish${ICONS.arrowRight}` : `${done2 ? "Next" : "Skip"}${ICONS.arrowRight}`;
    $(".xr-next", host).classList.toggle("primary", done2 && !checking);
    $(".xr-next", host).hidden = at >= list.length;
    $(".xr-prev", host).hidden = at === 0;
  };
  const show = (k) => {
    at = Math.max(0, Math.min(list.length, k));
    mounted.forEach((m) => { m.box.hidden = true; });
    const finished = at >= list.length;
    $(".xr-end", host).hidden = !finished;
    if (finished) {
      const right = Object.values(answered).filter(Boolean).length;
      $(".xr-end", host).innerHTML = `<div class="xr-score"><b>${right}</b> of ${list.length} right</div><div class="xr-extra"></div>`;
      end?.($(".xr-extra", host));
      if (sitting) $(".xr-extra", host).insertAdjacentHTML("beforeend", handInSpot());
      if (sitting && here && !told) {
        told = true;
        const n = Object.keys(answered).length;
        sittingDone({ what: "exercises", n, wrong: n - right, secs: pageSecs(host) - from, ...sitting }); // (not the time in another of Tandem's cards)
      }
    } else {
      let m = mounted.get(at);
      if (!m) {
        const box = document.createElement("div"), item = list[at], i = at;
        stage.appendChild(box);
        const api = exercise(box, item.ex, { n: i + 1, seed: i + 3, topic: item.topic || topic, answered: answered[i] === undefined ? null : { ok: answered[i] },
          onResult: async (r) => {
            if (!here++) from = pageSecs(host);
            answered[i] = r.ok;
            paintCount();
            if (!r.judged && at === i) $(".xr-next", host).focus(); // Enter goes on to the next
            try { await onAnswer?.(i, r, item); } catch (e) { toast(e.message); }
            if (at === i) paintMeta();
          } });
        const check = $(".ex-check", box); // (moved down to the row with Back and Skip)
        if (check) { check.classList.remove("small"); $(".xr-check", host).append(check); }
        m = { box, api, check };
        mounted.set(at, m);
      }
      m.box.hidden = false;
      if (!quiet) { m.api.activate(); if (mayFocus()) m.api.focus(); }
      quiet = false; // (only the first paint: a list opened behind another doesn't take the focus or the tutor's attention)
    }
    paintCount();
    paintMeta();
  };
  $(".xr-prev", host).onclick = () => show(at - 1);
  $(".xr-next", host).onclick = () => show(at + 1);
  $(".xr-dots", host).onclick = (e) => { const d = e.target.closest(".xr-dot"); if (d) show(+d.dataset.k); };
  show(at);
  return { show, get at() { return at; } };
}

/** The Exercises tab of a rule: its current set, or a new one written on the spot. */
export async function freshExercises(host, uid, gid, topic) {
  host.innerHTML = `<div class="gp-top"><span class="muted small" id="gp-count"></span><button class="btn" id="gp-reset" type="button" hidden>${ICONS.restart}Reset</button></div><div id="gp-list"></div><div class="row-gap" id="gp-end"></div>`;
  // (taken now: a set Claude finishes writing after the page went to sleep behind another card paints into them)
  const list = $("#gp-list", host), wait = $("#gp-end", host), count = $("#gp-count", host), reset = $("#gp-reset", host);
  const show = (d) => {
    wait.innerHTML = "";
    exerciseRunner(list, d.exercises, { answered: { ...d.answered }, topic, count: (t) => { count.textContent = t; },
      onAnswer: (i, r) => de(`grammar/${uid}/${gid}/fresh/answer`, { ...answerOf(r), i, ok: r.ok, topic: r.topic || topic }),
      sitting: { title: topic, where: `grammar:${uid}/${gid}`, href: location.hash },
      end: (el) => { el.innerHTML = `<button class="btn primary" id="gp-new" type="button">${ICONS.spark}20 new exercises</button>`; $("#gp-new", el).onclick = () => write(true); } });
    reset.hidden = false;
    reset.onclick = async () => {
      try { await de(`grammar/${uid}/${gid}/fresh/reset`, {}); show({ ...d, answered: {} }); host.closest(".page").scrollTop = 0; } catch (e) { toast(e.message); }
    };
  };
  const write = async (another) => {
    list.innerHTML = "";
    count.textContent = "";
    reset.hidden = true;
    wait.innerHTML = `<p class="muted small gp-wait"><span class="spark spin">${ICONS.spark}</span>Claude is writing 20 new exercises…</p>`;
    try {
      show(await job("fresh", { unit: uid, grammar: gid, another }));
    } catch (e) {
      wait.innerHTML = `<p class="muted small">${esc(e.message)}</p><button class="btn" id="gp-new" type="button">Try again</button>`;
      $("#gp-new", wait).onclick = () => write(another);
    }
  };
  const d = await de(`grammar/${uid}/${gid}/fresh`);
  if (d.exercises.length) show(d); else write(false);
}
