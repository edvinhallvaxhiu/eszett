// The voice on a Speak session's page: five rounded bars above the box you type in. They follow Claude's sound as it
// plays, or the microphone when the learner talks; while Claude thinks, a slow wave passes through them.
import { speechLevel } from "./common.js";

const WHO = { speaking: "claude", hearing: "you", recording: "you", listening: "you", thinking: "thinking" };

export function voiceMeter(box) {
  const bars = [...box.querySelectorAll(".voice-bars i")];
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const SHAPE = [0.55, 0.85, 1, 0.75, 0.5], LOW = 6, TALL = 44;
  let state = "idle", mic = 0, shown = 0, last = 0;
  // Only when the Mac's voice can't be measured.
  const phrases = (t) => Math.max(0.12, 0.5 + 0.3 * Math.sin(t * 2.3) + 0.2 * Math.sin(t * 6.1 + 1));
  const paint = (v, t) => bars.forEach((b, i) => {
    const h = state === "thinking" ? 0.22 + 0.2 * Math.sin(t * 4 - i * 0.8) : v * SHAPE[i] * (still ? 1 : 0.8 + 0.2 * Math.sin(t * 9 + i * 2));
    b.style.height = `${(LOW + (TALL - LOW) * Math.max(0, h)).toFixed(1)}px`;
  });
  const tick = (now) => {
    if (!box.isConnected) return; // the page moved on
    const dt = Math.min(0.25, (now - last) / 1000 || 0), t = now / 1000;
    last = now;
    let want = 0;
    if (state === "speaking") { const said = speechLevel(); want = said === null ? phrases(t) : said; }
    else if (WHO[state] === "you") want = mic;
    shown += (want - shown) * Math.min(1, dt * (want > shown ? 30 : 9)); // (quick up, softer down, so it keeps time with the voice)
    mic *= Math.pow(0.02, dt);
    paint(shown, t);
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
  return {
    state(s) { state = s; box.dataset.voice = WHO[s] || "rest"; },
    level(v) { mic = Math.max(mic, v); },
  };
}
