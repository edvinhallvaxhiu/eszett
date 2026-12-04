// What every explainer card can use, inside its frame. Docs for authors: tutor-plugin/skills/grammar-card/SKILL.md.
(() => {
  const post = (m) => window.parent.postMessage({ ex: true, ...m }, "*");
  const reduced = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  window.addEventListener("error", (e) => post({ type: "error", message: String(e.message || "script error").slice(0, 300) }));
  window.addEventListener("unhandledrejection", (e) => post({ type: "error", message: String(e.reason || "rejected").slice(0, 300) }));
  // The app's study clock can't see input in here: say so, at most every 5 s.
  let told = 0;
  const active = () => { if (Date.now() - told > 5000) { told = Date.now(); post({ type: "activity" }); } };
  // (Not pointermove or scroll: hovering over a card in a window that hasn't focus, or a card scrolling itself, isn't.)
  ["keydown", "pointerdown", "wheel", "input"].forEach((t) => window.addEventListener(t, active, { passive: true, capture: true }));
  window.addEventListener("message", (e) => {
    if (e.source !== window.parent || !e.data?.ex) return;
    if (e.data.type === "theme") { document.getElementById("ex-tokens").textContent = e.data.css; document.documentElement.toggleAttribute("data-dark", e.data.dark); }
  });

  /** Runs mutate(), then slides the children of `root` from where they were to where they are now. */
  function flip(root, mutate) {
    const kids = () => [...root.children];
    const was = new Map(kids().map((k) => [k, k.getBoundingClientRect()]));
    mutate();
    if (reduced()) return;
    for (const k of kids()) {
      const a = was.get(k), b = k.getBoundingClientRect();
      if (!a || !b.width) continue;
      const dx = a.left - b.left, dy = a.top - b.top;
      if (dx || dy) k.animate([{ transform: `translate(${dx}px, ${dy}px)` }, { transform: "none" }], { duration: 480, easing: "cubic-bezier(.2,.7,.2,1)" });
    }
  }
  /** Puts a sentence's tokens in the order of `ids` (their data-t); those not named are taken out. */
  function order(sentence, ids) {
    flip(sentence, () => {
      const all = [...sentence.querySelectorAll(":scope > [data-t]")];
      for (const t of all) t.classList.toggle("ex-gone", !ids.includes(t.dataset.t));
      for (const id of ids) { const t = all.find((x) => x.dataset.t === id); if (t) sentence.appendChild(t); }
    });
  }

  const words = (s) => String(s || "").trim().split(/\s+/).filter(Boolean);
  function steps(box) {
    const list = [...box.querySelectorAll(":scope > .ex-step")];
    if (!list.length) return;
    const body = document.createElement("div");
    body.className = "ex-step-body";
    list[0].before(body);
    body.append(...list);
    const nav = document.createElement("div");
    nav.className = "ex-nav";
    nav.innerHTML = `<span class="ex-dots">${list.map(() => "<i></i>").join("")}</span><button type="button" class="ex-btn back">Back</button><button type="button" class="ex-btn go">Next</button>`;
    box.append(nav);
    const go = nav.querySelector(".go"), back = nav.querySelector(".back"), dots = [...nav.querySelectorAll("i")];
    const inBox = (id) => box.querySelectorAll(`[data-t="${CSS.escape(id)}"]`);
    let at = -1;
    const show = (n) => {
      at = n;
      list.forEach((s, i) => s.classList.toggle("now", i === n));
      dots.forEach((d, i) => d.classList.toggle("on", i <= n));
      back.disabled = n === 0;
      go.textContent = n === list.length - 1 ? "Again" : "Next";
      const shown = new Set(), hidden = new Set();
      // data-show and data-hide count from the first step up to this one; data-on and data-order are this step's alone.
      list.slice(0, n + 1).forEach((s) => {
        words(s.dataset.show).forEach((t) => { shown.add(t); hidden.delete(t); });
        words(s.dataset.hide).forEach((t) => { hidden.add(t); shown.delete(t); });
      });
      const later = new Set(list.slice(n + 1).flatMap((s) => words(s.dataset.show)));
      box.querySelectorAll("[data-t]").forEach((t) => {
        const id = t.dataset.t;
        t.classList.toggle("ex-hide", hidden.has(id) || (later.has(id) && !shown.has(id)));
        t.classList.remove("on");
      });
      words(list[n].dataset.on).forEach((id) => inBox(id).forEach((t) => t.classList.add("on")));
      let ord = list.slice(0, n + 1).reverse().find((s) => s.dataset.order)?.dataset.order;
      if (ord) {
        const target = box.querySelector(list[n].dataset.target || ".ex-sentence");
        if (target) order(target, words(ord));
      }
      box.dispatchEvent(new CustomEvent("ex:step", { detail: { index: n, step: list[n] } }));
    };
    go.onclick = () => show(at === list.length - 1 ? 0 : at + 1);
    back.onclick = () => show(Math.max(0, at - 1));
    box.addEventListener("keydown", (e) => {
      if (e.key === "ArrowRight" && at < list.length - 1) show(at + 1);
      if (e.key === "ArrowLeft" && at > 0) show(at - 1);
    });
    show(0);
  }

  window.Ex = { flip, order, reduced, say: (text) => post({ type: "say", text: String(text).slice(0, 300) }) };

  addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll(".ex-steps").forEach(steps);
    document.addEventListener("click", (e) => {
      if (e.target.closest("a")) e.preventDefault(); // a card is one page: it goes nowhere
      const flash = e.target.closest(".ex-flash");
      const say = e.target.closest("[data-say]");
      if (say) { Ex.say(say.dataset.say || say.textContent); if (!flash) return; }
      if (flash) flash.classList.toggle("turned");
    });
    const size = () => post({ type: "size", h: Math.ceil(document.documentElement.getBoundingClientRect().height), wide: document.documentElement.scrollWidth > innerWidth + 1 });
    new ResizeObserver(size).observe(document.documentElement);
    size();
  });
})();
