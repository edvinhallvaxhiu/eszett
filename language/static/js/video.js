// A grammar point's optional video (language/app/videos.py; none are in the repository): a quiet row above the explanation that becomes the player when it's opened.
// The player is the app's own, not the browser's: its buttons, segmented control and colors, a timeline marked with
// the video's scenes (hover one to see its name), the scene playing named under it, and speeds a learner needs
// (0.8× and 0.9× to follow the German, 1.25× to go over it again). Keys while it has focus: space or k plays and
// pauses, ←/→ go 5 s, m mutes, f fills the screen.
// Where they stopped is kept per profile, so a video picks up where it was left; while it plays it counts as study
// time (the study clock's media hold), like the app's other audio.
import { $, $$, esc, icon, ICONS, store } from "/js/core.js";
import { ownKey } from "./common.js";
import { hold } from "./clock.js";

const svg = (body) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">${body}</svg>`;
const PAUSE = svg('<rect x="6.5" y="5" width="3.5" height="14" rx="1" fill="currentColor" stroke="none"/><rect x="14" y="5" width="3.5" height="14" rx="1" fill="currentColor" stroke="none"/>');
const MUTED = svg('<path d="M11 5 6 9H3v6h3l5 4V5z"/><path d="m16 9 6 6M22 9l-6 6"/>');
const FULL = svg('<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>');
const SMALL = svg('<path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"/>');
const SPEEDS = [0.8, 0.9, 1, 1.25];

const mmss = (s) => { s = Math.max(0, Math.floor(s || 0)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`; };
const posKey = (src) => ownKey("video.at." + src.split("?")[0]);

/** The row for a point's video (`v` from the API: {src, title, seconds, chapters}), or "" when it has none. */
export function videoRow(v) {
  if (!v?.src) return "";
  const at = store.get(posKey(v.src), 0);
  const left = at > 5 && at < v.seconds - 10 ? ` · stopped at ${mmss(at)}` : "";
  return `<div class="gram-video" data-src="${esc(v.src)}" data-chapters="${esc(JSON.stringify(v.chapters || []))}">
    <button type="button" class="gram-video-open">${icon("play")}<span class="gv-main"><span class="gv-title">Watch the video</span>
      <span class="muted small">${v.seconds ? mmss(v.seconds) : ""} · Ava and Florian talk it through${left}</span></span><span class="muted small gv-note" title="Ava and Florian are synthetic Azure neural voices, not real people">AI voices</span></button></div>`;
}

/** Open the row in `root` into the player when it's clicked. */
export function wireVideo(root) {
  const box = $(".gram-video", root);
  if (!box) return;
  $(".gram-video-open", box).onclick = () => open(box);
}

function open(box) {
  const src = box.dataset.src, key = posKey(src);
  let chapters = [];
  try { chapters = JSON.parse(box.dataset.chapters || "[]"); } catch {}
  const speed = SPEEDS.includes(store.get(ownKey("video.speed"), 1)) ? store.get(ownKey("video.speed"), 1) : 1;
  box.innerHTML = `<div class="vp" tabindex="0" aria-label="Video player">
      <div class="vp-screen"><video playsinline preload="auto" disablepictureinpicture disableremoteplayback src="${esc(src)}"></video>
        <button type="button" class="vp-big" aria-label="Play">${ICONS.play}</button></div>
      <div class="vp-bar">
        <button type="button" class="icon-btn vp-play" aria-label="Play">${ICONS.play}</button>
        <span class="vp-time">0:00 / 0:00</span>
        <div class="vp-track" role="slider" aria-label="Seek" aria-valuemin="0" tabindex="-1">
          <div class="vp-rail"><div class="vp-buffer"></div><div class="vp-fill"></div></div><div class="vp-marks"></div>
          <div class="vp-knob"></div><div class="vp-tip" hidden></div></div>
        <button type="button" class="icon-btn vp-mute" aria-label="Mute">${ICONS.volume}</button>
        <button type="button" class="icon-btn vp-full" aria-label="Full screen">${FULL}</button>
      </div>
      <div class="vp-foot"><span class="vp-chapter"></span>
        <span class="seg small-seg vp-speed" role="group" aria-label="Speed">${SPEEDS.map((s) => `<button type="button" data-s="${s}">${s}×</button>`).join("")}</span></div>
    </div>`;
  const vp = $(".vp", box), v = $("video", vp), track = $(".vp-track", vp), tip = $(".vp-tip", vp);
  let release = null, saved = 0, dragging = false, raf = 0;
  const dur = () => (isFinite(v.duration) ? v.duration : 0);
  const chapterAt = (t) => { let c = null; for (const x of chapters) if (x.at <= t + 0.05) c = x; return c; };

  const paint = () => {
    const d = dur(), t = v.currentTime, f = d ? t / d : 0;
    $(".vp-fill", vp).style.width = `${f * 100}%`;
    $(".vp-knob", vp).style.left = `${f * 100}%`;
    let b = 0;
    for (let i = 0; i < v.buffered.length; i++) if (v.buffered.start(i) <= t + 0.5) b = Math.max(b, v.buffered.end(i));
    $(".vp-buffer", vp).style.width = `${d ? (b / d) * 100 : 0}%`;
    $(".vp-time", vp).textContent = `${mmss(t)} / ${mmss(d)}`;
    track.setAttribute("aria-valuemax", Math.round(d));
    track.setAttribute("aria-valuenow", Math.round(t));
    const c = chapterAt(t), n = c ? chapters.indexOf(c) + 1 : 0;
    $(".vp-chapter", vp).textContent = c ? `${n} of ${chapters.length} · ${c.label}` : "";
    const playing = !v.paused && !v.ended;
    vp.classList.toggle("playing", playing);
    for (const b of [$(".vp-play", vp), $(".vp-big", vp)]) {
      b.innerHTML = playing ? PAUSE : v.ended ? ICONS.restart : ICONS.play;
      b.setAttribute("aria-label", playing ? "Pause" : "Play");
    }
    $(".vp-mute", vp).innerHTML = v.muted ? MUTED : ICONS.volume;
    $(".vp-mute", vp).setAttribute("aria-label", v.muted ? "Unmute" : "Mute");
  };
  const loop = () => { paint(); raf = !v.paused ? requestAnimationFrame(loop) : 0; };
  const toggle = () => (v.paused || v.ended ? v.play().catch(() => {}) : v.pause());
  const seek = (t) => { v.currentTime = Math.min(Math.max(0, t), dur()); paint(); };
  const keep = (force) => {
    if (!force && Math.abs(v.currentTime - saved) < 3) return;
    saved = v.currentTime;
    store.set(key, v.ended ? 0 : Math.floor(v.currentTime));
  };
  const stop = () => { release?.(); release = null; };
  const setSpeed = (s) => {
    v.playbackRate = s;
    v.defaultPlaybackRate = s;
    $$(".vp-speed button", vp).forEach((b) => b.classList.toggle("on", +b.dataset.s === s));
  };

  v.addEventListener("loadedmetadata", () => {
    const at = store.get(key, 0);
    if (at > 5 && at < dur() - 10) v.currentTime = at;
    $(".vp-marks", vp).innerHTML = chapters.filter((c) => c.at > 0.5 && c.at < dur()).map((c) => `<i style="left:${(c.at / dur()) * 100}%"></i>`).join("");
    paint();
  }, { once: true });
  v.addEventListener("play", () => { if (!release) release = hold("media"); cancelAnimationFrame(raf); loop(); });
  v.addEventListener("pause", () => { stop(); keep(true); paint(); });
  v.addEventListener("ended", () => { stop(); keep(true); paint(); });
  v.addEventListener("timeupdate", () => keep(false));
  v.addEventListener("progress", paint);
  v.addEventListener("volumechange", paint);
  v.addEventListener("error", () => { // (the server refuses an older render's address: the video was made again)
    stop();
    box.innerHTML = `<p class="muted small gram-video-gone">This video was updated since the page opened. Reload the page to watch the new one.</p>`;
  });

  $(".vp-screen", vp).onclick = toggle;
  $(".vp-play", vp).onclick = toggle;
  $(".vp-mute", vp).onclick = () => { v.muted = !v.muted; };
  $(".vp-full", vp).onclick = () => (document.fullscreenElement ? document.exitFullscreen() : vp.requestFullscreen?.()).catch?.(() => {});
  vp.addEventListener("fullscreenchange", () => { $(".vp-full", vp).innerHTML = document.fullscreenElement === vp ? SMALL : FULL; });
  $$(".vp-speed button", vp).forEach((b) => (b.onclick = () => { setSpeed(+b.dataset.s); store.set(ownKey("video.speed"), +b.dataset.s); }));

  // The timeline: drag or click to go anywhere; hovering it names the scene at that point.
  const at = (e) => { const r = track.getBoundingClientRect(); return Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)) * dur(); };
  track.addEventListener("pointerdown", (e) => { dragging = true; track.setPointerCapture(e.pointerId); vp.classList.add("dragging"); seek(at(e)); });
  track.addEventListener("pointermove", (e) => {
    const t = at(e), r = track.getBoundingClientRect(), c = chapterAt(t);
    tip.hidden = false;
    tip.innerHTML = `<b>${mmss(t)}</b>${c?.label ? ` · ${esc(c.label)}` : ""}`;
    tip.style.left = `${Math.min(Math.max(e.clientX - r.left, 60), r.width - 60)}px`;
    if (dragging) seek(t);
  });
  const end = () => { dragging = false; vp.classList.remove("dragging"); };
  track.addEventListener("pointerup", end);
  track.addEventListener("pointercancel", end);
  track.addEventListener("pointerleave", () => { if (!dragging) tip.hidden = true; });

  vp.addEventListener("keydown", (e) => {
    if (e.target.closest("button") && (e.key === " " || e.key === "Enter")) return; // a focused button does its own
    const k = e.key.toLowerCase();
    if (k === " " || k === "k") toggle();
    else if (k === "arrowleft") seek(v.currentTime - 5);
    else if (k === "arrowright") seek(v.currentTime + 5);
    else if (k === "m") v.muted = !v.muted;
    else if (k === "f") $(".vp-full", vp).click();
    else return;
    e.preventDefault();
  });

  // Leaving the page (the view is replaced) stops it: no sound from a page that's gone, no study time either.
  const gone = new MutationObserver(() => { if (!v.isConnected) { v.pause(); stop(); cancelAnimationFrame(raf); gone.disconnect(); } });
  gone.observe(document.body, { childList: true, subtree: true });
  setSpeed(speed);
  paint();
  vp.focus({ preventScroll: true });
  v.play().catch(() => paint());
}
