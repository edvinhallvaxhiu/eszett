import { apiHeaders } from "/js/core.js";
import { hold, markActive } from "./clock.js";
// The microphone for voice mode: 16 kHz mono PCM16 clips, cut by voice activity detection (hands-free) or by
// holding a key (push to talk), and sent to the server's Whisper to be heard.
const RATE = 16000;
// The longest clip: the server's limit (server.py MAX_CLIP_SECS), long enough for the B2 exam's 4-minute talk.
export const MAX_SECS = 300;
// A hands-free turn heard early (opts.onPause): once the microphone has been back at the room's own level for EARLY_MS,
// the clip so far goes to the page to be heard while the longer pause that ends a turn (silenceMs) runs on; emit then
// says whether that copy still holds the whole turn. 300 ms: Whisper (about 0.3-0.45 s on a turn of up to 12 s) is then
// done inside even C1's 900 ms pause.
// None past EARLY_MAX_SECS of clip: Whisper takes longer there (0.6 s at 25 s, 1-3 s past 50 s), so a copy let go when
// the learner went on could still be running when the turn ends and make its whole clip wait, and a drill take or
// "Say it again" sent meanwhile waits for it too (the worker hears one clip at a time; voice.py STT). Up to 15 s, one
// running pass is about half a second at most, inside every level's pause. A longer turn is heard whole, as before.
const EARLY_MS = 300, EARLY_MAX_SECS = 15;
// "The room's own level": the quietest ROOM_FRAMES stretch (about 170 ms) heard since the microphone began listening,
// before the turn and in it, and a stretch in the turn counts as quiet only within ROOM_X of it. Measured against the
// room, not against the turn's own quieter moments: a sentence that trails off, or a quiet speaker, stays well above
// the room to its last word, and the "loud" rule (which floats up with the voice) would let that word go. The quietest
// so far, never an average: a level only ever gets stricter (the room heard quieter in the pause, as the browser's
// gain control can make it after loud speech, makes an afterthought there stand out the more). Over a stretch, not a
// frame: a steady room varies by a few percent there, so a voice at about the room's level still shows. ROOM_MIN: what
// counts as above a silent room (noise suppression can leave next to nothing), so a whisper of an afterthought there
// still counts. Any stretch after the cut above that, loud or not, and the copy no longer holds the turn: the whole
// clip is heard. A cough, a click or a room that grows louder count too, which only costs the early start, never the
// turn. Without ROOM_TRUST frames heard before the turn (the learner spoke as the microphone opened), no early copy.
// The room heard is kept while the microphone is off for less than ROOM_KEEP frames (about a second: a heard turn
// shown, the learner going on at once) and heard anew after longer (a reply played meanwhile, the room may be another).
const ROOM_FRAMES = 8, ROOM_X = 1.25, ROOM_MIN = 0.0002, ROOM_TRUST = 16, ROOM_KEEP = 47;

export class Mic {
  /** opts: onLevel(0-1), onSpeechStart(), onUtterance(Int16Array, seconds, {early}), silenceMs (pause that ends a turn);
      hands-free, onPause(Int16Array, id): the turn so far, cut at a pause, to be heard early. onUtterance's `early` is
      that cut's id when nothing above the room's level came since it (the copy holds the whole turn but the closing
      quiet), else null. */
  constructor(opts = {}) {
    this.opts = { silenceMs: 1200, minSpeechMs: 250, maxSecs: MAX_SECS, ...opts };
    this.mode = "auto";
    this.listening = false;
    this.chunks = []; this.pre = []; this.inSpeech = false; this.held = false;
    this.floor = 0.004; this.loudMs = 0; this.quietMs = 0; this.speechMs = 0;
    // the early copy (see EARLY_MS): the cut, the time back at the room's level, the last frames' energies, the room's level
    this.cut = null; this.cuts = 0; this.calmMs = 0; this.lvl = []; this.room = Infinity; this.roomN = 0;
    this.frames = 0; this.offAt = -Infinity; // (frames heard in all, and the count when listening last stopped: ROOM_KEEP)
  }

  async open() {
    if (this.ctx) return;
    this.stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
    this.ctx = new AudioContext();
    await this.ctx.audioWorklet.addModule("/language/js/mic-worklet.js");
    this.src = this.ctx.createMediaStreamSource(this.stream);
    this.node = new AudioWorkletNode(this.ctx, "tap");
    this.node.port.onmessage = (e) => this.frame(e.data);
    this.src.connect(this.node);
    this.ratio = this.ctx.sampleRate / RATE;
  }

  close() {
    this.cancelRecording(); // (a take cut off here still lets go of the study clock)
    this.listening = false;
    try { this.src?.disconnect(); this.node?.disconnect(); } catch {}
    this.stream?.getTracks().forEach((t) => t.stop());
    this.ctx?.close().catch(() => {});
    this.ctx = this.stream = this.src = this.node = null;
  }

  /** Hands-free: listen for the next turn (true) or stop listening (false). */
  listen(on) {
    if (on && !this.listening && this.frames - this.offAt > ROOM_KEEP) { this.lvl = []; this.room = Infinity; this.roomN = 0; } // (the room as it is now)
    if (!on && this.listening) this.offAt = this.frames;
    this.listening = on;
    if (!on) { this.inSpeech = false; this.chunks = []; this.cut = null; } // (a copy cut before is of no turn now)
  }
  /** Record right away (no waiting for the voice to start): resolves {pcm, secs} once there was speech and then a
      pause of `silenceMs`, at `maxSecs`, or on stopRecording(); null if nothing was said or on cancelRecording(). */
  record({ silenceMs = 700, maxSecs = 6 } = {}) {
    this.cancelRecording();
    return new Promise((resolve) => {
      markActive();
      const release = hold("media", (maxSecs + 30) * 1000); // (recording an answer is studying, with no key pressed;
      // capped past the take's own limit, so one the worklet never finishes can't keep the clock running)
      this.rec = { resolve: (v) => { release(); markActive(); resolve(v); }, silenceMs, maxSecs, chunks: [...this.pre.slice(-5)], ms: 0, speechMs: 0, quietMs: 0, peak: 0 };
    });
  }
  stopRecording() { if (this.rec) this.finishRecording(); }
  cancelRecording() { const r = this.rec; this.rec = null; r?.resolve(null); }
  finishRecording() {
    const r = this.rec;
    this.rec = null;
    if (!r || r.speechMs < 120) return r?.resolve(null);
    r.resolve({ pcm: pcm16(r.chunks), secs: r.speechMs / 1000 });
  }
  holdStart() { this.held = true; this.chunks = [...this.pre]; this.speechMs = 0; this.cut = null; markActive(); this.opts.onSpeechStart?.(); }
  holdEnd() {
    if (!this.held) return;
    this.held = false;
    this.emit();
  }

  /** ~21 ms of samples at the context's rate → 16 kHz, then the voice detector. */
  frame(f32) {
    this.frames++;
    const out = new Float32Array(Math.floor(f32.length / this.ratio));
    for (let i = 0; i < out.length; i++) { // average over each output sample's span: a simple low-pass
      const a = Math.floor(i * this.ratio), b = Math.min(f32.length, Math.floor((i + 1) * this.ratio));
      let s = 0; for (let k = a; k < b; k++) s += f32[k];
      out[i] = s / Math.max(1, b - a);
    }
    let e = 0; for (const v of out) e += v * v;
    const rms = Math.sqrt(e / Math.max(1, out.length));
    const ms = (out.length / RATE) * 1000;
    this.opts.onLevel?.(Math.min(1, rms * 12));
    // Noise floor: follows quiet quickly and loud slowly.
    this.floor = rms < this.floor ? this.floor * 0.9 + rms * 0.1 : this.floor * 0.995 + rms * 0.005;
    const loud = rms > Math.max(this.floor * 3.2, 0.012);
    this.pre.push(out);
    if (this.pre.length > 15) this.pre.shift(); // ~300 ms before the voice starts
    if (this.rec) {
      // A recording: speech is anything well above the room's level, relative to the loudest moment so far, so a
      // quiet voice or a short word still counts; it ends on the first pause after speech.
      const r = this.rec;
      r.chunks.push(out);
      r.ms += ms;
      r.peak = Math.max(r.peak * 0.995, rms);
      const voiced = rms > Math.max(this.floor * 2.2, 0.006) && rms > r.peak * 0.18;
      if (voiced) { r.speechMs += ms; r.quietMs = 0; } else r.quietMs += ms;
      if ((r.speechMs >= 120 && r.quietMs >= r.silenceMs) || r.ms >= r.maxSecs * 1000) this.finishRecording();
      return;
    }
    if (this.held) {
      this.chunks.push(out);
      if (loud) this.speechMs += ms;
      if (this.chunks.length * ms >= MAX_SECS * 1000) this.holdEnd(); // still held at the limit: send what there is
      return;
    }
    if (!this.listening || this.mode !== "auto") return;
    this.lvl.push(rms * rms);
    if (this.lvl.length > ROOM_FRAMES) this.lvl.shift();
    const level = this.lvl.length < ROOM_FRAMES ? Infinity : Math.sqrt(this.lvl.reduce((a, x) => a + x, 0) / ROOM_FRAMES);
    if (level < this.room) this.room = level;
    if (!this.inSpeech) {
      this.roomN++;
      this.loudMs = loud ? this.loudMs + ms : 0;
      if (this.loudMs >= 120) {
        this.inSpeech = true;
        this.chunks = [...this.pre];
        this.quietMs = 0; this.speechMs = this.loudMs;
        this.cut = null; this.calmMs = 0;
        markActive(); // (speaking in a conversation is input, as a key is)
        this.opts.onSpeechStart?.();
      }
      return;
    }
    this.chunks.push(out);
    if (loud) { this.quietMs = 0; this.speechMs += ms; } else this.quietMs += ms;
    const secs = this.chunks.length * ms / 1000;
    if (this.opts.onPause) this.early(loud, level, ms, secs);
    if (this.quietMs >= this.opts.silenceMs || secs >= this.opts.maxSecs) {
      this.inSpeech = false;
      this.emit();
    }
  }

  /** Hands-free: the early copy. Cut once the last EARLY_MS were all at the room's level (and the turn is no noise:
      minSpeechMs, as emit); let go of at the first stretch above it, and cut again once it is back there. */
  early(loud, level, ms, secs) {
    const room = this.roomN >= ROOM_TRUST && !loud && level <= Math.max(ROOM_MIN, ROOM_X * this.room);
    if (!room) { this.cut = null; this.calmMs = 0; return; }
    this.calmMs += ms;
    // (the first stretch back at the room's level already covers ROOM_FRAMES frames of it)
    if (this.cut || this.calmMs + (ROOM_FRAMES - 1) * ms < EARLY_MS) return;
    if (secs > EARLY_MAX_SECS || this.speechMs < this.opts.minSpeechMs || this.quietMs >= this.opts.silenceMs) return;
    this.cut = { id: ++this.cuts };
    this.opts.onPause(pcm16(this.chunks), this.cut.id);
  }

  emit() {
    markActive();
    const chunks = this.chunks, early = this.cut?.id ?? null;
    this.chunks = [];
    this.cut = null;
    if (this.speechMs < this.opts.minSpeechMs) return this.opts.onUtterance?.(null, 0);
    this.opts.onUtterance?.(pcm16(chunks), this.speechMs / 1000, { early });
  }
}

/** Frames of float samples as one clip of 16-bit PCM. */
function pcm16(chunks) {
  const n = chunks.reduce((a, c) => a + c.length, 0), pcm = new Int16Array(n);
  let o = 0;
  for (const c of chunks) for (const v of c) pcm[o++] = Math.max(-32768, Math.min(32767, Math.round(v * 32767)));
  return pcm;
}

/** Whisper's transcript of a clip: {text, ms}, or {superseded: true} for an early copy a newer request of the same
    key took the place of before it was heard (voice.py STT). */
export async function hear(pcm, lang = "de", { plain = false, context = "", early = false, key = "" } = {}) {
  // plain: a drill (one word or sentence): Whisper writes what it heard, with the drill's words as its context
  // early: a hands-free turn cut at a pause (Mic onPause), heard while the learner may still be talking; key: the page's,
  // so that its newer clips replace an early one still waiting for Whisper
  const q = new URLSearchParams({ lang, ...(plain ? { plain: "1", context: context.slice(0, 600) } : {}), ...(key ? { key } : {}), ...(early ? { early: "1" } : {}) });
  // (Whisper writing it down: the learner waits for it. Not for an early copy: nobody waits for it yet, and the
  // learner may be talking on)
  const release = early ? () => {} : hold("wait");
  let res, data;
  try {
    res = await fetch(`/api/de/voice/hear?${q}`, { method: "POST", headers: { ...apiHeaders, "Content-Type": "application/octet-stream" }, body: pcm.buffer });
    data = await res.json().catch(() => ({}));
  } finally { release(); if (!early) markActive(); }
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}
