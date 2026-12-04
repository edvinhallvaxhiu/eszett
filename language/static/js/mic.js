import { apiHeaders } from "/js/core.js";
import { hold, markActive } from "./clock.js";
// The microphone for voice mode: 16 kHz mono PCM16 clips, cut by voice activity detection (hands-free) or by
// holding a key (push to talk), and sent to the server's Whisper to be heard.
const RATE = 16000;
// The longest clip: the server's limit (server.py MAX_CLIP_SECS), long enough for the B2 exam's 4-minute talk.
export const MAX_SECS = 300;

export class Mic {
  /** opts: onLevel(0-1), onSpeechStart(), onUtterance(Int16Array, seconds), silenceMs (pause that ends a turn). */
  constructor(opts = {}) {
    this.opts = { silenceMs: 1200, minSpeechMs: 250, maxSecs: MAX_SECS, ...opts };
    this.mode = "auto";
    this.listening = false;
    this.chunks = []; this.pre = []; this.inSpeech = false; this.held = false;
    this.floor = 0.004; this.loudMs = 0; this.quietMs = 0; this.speechMs = 0;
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
    this.listening = on;
    if (!on) { this.inSpeech = false; this.chunks = []; }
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
    const n = r.chunks.reduce((a, c) => a + c.length, 0), pcm = new Int16Array(n);
    let o = 0;
    for (const c of r.chunks) for (const v of c) pcm[o++] = Math.max(-32768, Math.min(32767, Math.round(v * 32767)));
    r.resolve({ pcm, secs: r.speechMs / 1000 });
  }
  holdStart() { this.held = true; this.chunks = [...this.pre]; this.speechMs = 0; markActive(); this.opts.onSpeechStart?.(); }
  holdEnd() {
    if (!this.held) return;
    this.held = false;
    this.emit();
  }

  /** ~21 ms of samples at the context's rate → 16 kHz, then the voice detector. */
  frame(f32) {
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
    if (!this.inSpeech) {
      this.loudMs = loud ? this.loudMs + ms : 0;
      if (this.loudMs >= 120) {
        this.inSpeech = true;
        this.chunks = [...this.pre];
        this.quietMs = 0; this.speechMs = this.loudMs;
        markActive(); // (speaking in a conversation is input, as a key is)
        this.opts.onSpeechStart?.();
      }
      return;
    }
    this.chunks.push(out);
    if (loud) { this.quietMs = 0; this.speechMs += ms; } else this.quietMs += ms;
    const secs = this.chunks.length * ms / 1000;
    if (this.quietMs >= this.opts.silenceMs || secs >= this.opts.maxSecs) {
      this.inSpeech = false;
      this.emit();
    }
  }

  emit() {
    markActive();
    const chunks = this.chunks;
    this.chunks = [];
    if (this.speechMs < this.opts.minSpeechMs) return this.opts.onUtterance?.(null, 0);
    const n = chunks.reduce((a, c) => a + c.length, 0);
    const pcm = new Int16Array(n);
    let o = 0;
    for (const c of chunks) for (const v of c) pcm[o++] = Math.max(-32768, Math.min(32767, Math.round(v * 32767)));
    this.opts.onUtterance?.(pcm, this.speechMs / 1000);
  }
}

/** Whisper's transcript of a clip: {text, ms}. */
export async function hear(pcm, lang = "de", { plain = false, context = "" } = {}) {
  // plain: a drill (one word or sentence): Whisper writes what it heard, with the drill's words as its context
  const q = new URLSearchParams({ lang, ...(plain ? { plain: "1", context: context.slice(0, 600) } : {}) });
  const release = hold("wait"); // (Whisper writing it down: the learner waits for it)
  let res, data;
  try {
    res = await fetch(`/api/de/voice/hear?${q}`, { method: "POST", headers: { ...apiHeaders, "Content-Type": "application/octet-stream" }, body: pcm.buffer });
    data = await res.json().catch(() => ({}));
  } finally { release(); markActive(); }
  if (!res.ok) throw new Error(data.error || res.statusText);
  return data;
}
