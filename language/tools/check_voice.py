"""Check the voice loop's timing rules: the heard turn's countdown (static/js/speak.js), the last sentence sent to the
voice at </say>, the kept connection to Azure (language/app/tts.py), and a hands-free turn heard early (static/js/mic.js,
speak.js, language/app/voice.py STT). The page's own code runs in node on a virtual clock, fed microphone frames: mic.js
with its two imports stubbed, and speak.js's "voice in" block inside a stand-in for its session. Azure is a local stand-in
server and Whisper a stand-in worker, so nothing leaves this Mac and no model is loaded.

  python3 language/tools/check_voice.py

Nothing outside a temporary folder is written. Prints each failed check and exits 1 if there were any.
"""

import errno
import http.server
import json
import os
import re
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ["DEUTSCH_MIND_WORKER"] = "0"  # no background thread
HERE = Path(__file__).resolve().parent
JS = HERE.parent / "static" / "js"
sys.path.insert(0, str(HERE.parent / "app"))

FAILED = []


def check(ok, what):
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        FAILED.append(what)


# -- the page, replayed -----------------------------------------------------------------------------------------------

def page_source():
    """mic.js (imports stubbed) and speak.js's voice-in block, wrapped so a scenario can drive them."""
    mic = (JS / "mic.js").read_text(encoding="utf-8")
    mic = mic.replace('import { apiHeaders } from "/js/core.js";', "const apiHeaders = {};")
    mic = mic.replace('import { hold, markActive } from "./clock.js";', "const hold = () => () => {}; const markActive = () => {};")
    speak = (JS / "speak.js").read_text(encoding="utf-8")
    block = speak[speak.index("/* --- the voice in --- */"):speak.index("  const send = async")]
    orb = re.search(r"if \(paused\) \{ mic\?\.listen\(false\);[^\n]*", speak).group(0)  # the orb's pause / listen
    return mic, block, orb


HARNESS = r"""
__MIC__

// A session's voice in, as speak.js has it, on a virtual clock. cfg.script: the room, [[kind, ms, amp, ampAtEnd]] (hiss,
// speech: syllables of 8 frames on and 3 off, tone: one steady sound; ampAtEnd: its level falling (or rising) to that
// by its end). cfg.hiss: the room's noise. cfg.reply(call): what the stand-in Whisper writes.
async function scenario(cfg) {
  let now = 0, seq = 0;
  const timers = new Map(), log = [], calls = [], sent = [], windows = [];
  const setTimeout = (fn, ms) => { const id = ++seq; timers.set(id, { at: now + ms, fn }); return id; };
  const clearTimeout = (id) => { timers.delete(id); };
  const Date = { now: () => now };
  const fire = () => { for (let ran = true; ran;) { ran = false; for (const [id, t] of [...timers].sort((a, b) => a[1].at - b[1].at)) if (t.at <= now + 1e-9) { timers.delete(id); t.fn(); ran = true; break; } } };
  const flush = async () => { for (let i = 0; i < 4; i++) { fire(); await new Promise((r) => setImmediate(r)); } };

  let state = "idle", stopped = false, paused = false, pending = null, editedSecs = [], replyDone = true, phase = cfg.phase || null, mic = null;
  const opt = { canHear: true, holdMode: false }, meta = { mode: cfg.mode || "free" }, speechSecs = [];
  const setState = (s, text) => { state = s; log.push([Math.round(now), s]); };
  const cls = () => ({ add() {}, remove() {}, toggle() {} });
  const heardBox = { hidden: true, innerHTML: "", className: "", classList: cls() };
  const typed = [];
  const inp = { value: "", addEventListener(type, fn) { if (type === "input") typed.push(fn); }, focus() {}, blur() {} };
  const document = { activeElement: null };
  const esc = (s) => s, collapseRepeats = (s) => s, toast = (m) => log.push([Math.round(now), "toast " + m]);
  const monoAdd = (t) => log.push([Math.round(now), "mono " + t]);
  const send = (text, extra, how) => { sent.push({ at: now, text, how }); state = "thinking"; };
  // (how a turn was made, speak.js howNow: the mode and its seconds are the turn's own; the wait and the help aren't this block's)
  let beganAt = 0, editedText = "", monoSaid = [], monoSecs = 0;
  const began = () => {}, howNow = (mode, secs = []) => ({ mode, secs });
  const pcms = [], finals = [];
  const hear = (pcm, lang, o = {}) => new Promise((res, rej) => {
    const call = { at: now, secs: pcm.length / 16000, samples: pcm.length, early: !!o.early, key: o.key || "" };
    calls.push(call); pcms.push(pcm);
    setTimeout(() => { const r = cfg.reply(call, calls.length); call.done = now; r instanceof Error ? rej(r) : res(r); }, cfg.whisperMs ?? 350);
  });

__BLOCK__

  const pauseOrb = () => { paused = !paused; __ORB__ };
  // (the countdown each heard window starts with, read off the bar it draws, as the learner sees it)
  const seen = () => { const m = /animation-duration:(\d+)ms(?:;animation-delay:(-?\d+)ms)?/.exec(heardBox.innerHTML); return m ? +m[1] + +(m[2] || 0) : null; };
  let lastDue = null;
  const onClip = (pcm, secs, cut) => { finals.push({ at: Math.round(now), samples: pcm ? pcm.length : 0, early: cut ? cut.early : null, pcm }); return onUtterance(pcm, secs, cut); };
  mic = new Mic({ silenceMs: cfg.silenceMs || 1700, onUtterance: onClip, onSpeechStart, ...(typeof onPause === "function" && cfg.early !== false ? { onPause } : {}) });
  mic.mode = "auto"; mic.ratio = 3;
  listen();

  const FRAME = 1024, SR = 48000, FMS = FRAME / SR * 1000;
  let rnd = 12345; const rand = () => ((rnd = (rnd * 1103515245 + 12345) & 0x7fffffff) / 0x7fffffff) * 2 - 1;
  const segs = []; let t = 0;
  for (const [kind, ms, amp, amp1] of cfg.script) { segs.push({ kind, from: t, to: t + ms, amp, amp1: amp1 ?? amp }); t += ms; }
  const end = t, acts = [...(cfg.actions || [])];
  let speechEnd = 0, soundEnd = 0;
  for (let guard = 0; guard < 200000 && (now < end || (!sent.length && now < end + 20000)); guard++) {
    const s = segs.find((g) => now >= g.from && now < g.to);
    const f = new Float32Array(FRAME);
    const on = s && (s.kind === "tone" || (s.kind === "speech" && Math.floor((now - s.from) / FMS + 1e-6) % 11 < 8));
    const amp = s ? s.amp + (s.amp1 - s.amp) * (now - s.from) / (s.to - s.from) : 0;
    if (on && amp >= 0.05) speechEnd = now + FMS; // (the end of the last loud sound: T0)
    if (on && amp > 0) soundEnd = now + FMS; // (the end of the last sound of any level: what a turn's clip must hold)
    for (let i = 0; i < FRAME; i++) f[i] = (cfg.hiss ?? 0.002) * rand() + (on ? amp * Math.sin(2 * Math.PI * 300 * i / SR) : 0);
    mic.frame(f);
    now += FMS;
    await flush();
    while (acts.length && acts[0].at <= now) { const a = acts.shift(); if (a.do === "pause") pauseOrb(); if (a.do === "stop") { stopped = true; mic.close?.(); } if (a.do === "type") { inp.value = a.value; typed.forEach((fn) => fn()); } }
    if (state === "heard" && pending && pending.due !== lastDue) { lastDue = pending.due; windows.push({ at: Math.round(now), ms: seen(), due: pending && Math.round(pending.due), text: pending && pending.text }); }
    if (state === "thinking" && sent.length && now > end) break;
  }
  // each call's clip against the last turn's whole clip: the same samples from its start?
  const last = [...finals].reverse().find((f) => f.pcm);
  calls.forEach((c, i) => { const p = pcms[i]; c.prefix = !!last && p.length <= last.pcm.length && p.every((v, k) => v === last.pcm[k]); });
  return { sent: sent.map((x) => ({ at: Math.round(x.at), text: x.text })), windows, calls, log, finals: finals.map(({ pcm, ...f }) => f), speechEnd: Math.round(speechEnd), soundEnd: Math.round(soundEnd) };
}

const out = {};
for (const [name, cfg] of Object.entries(__CASES__)) {
  const c = { ...cfg, reply: new Function("call", "n", cfg.reply) };
  out[name] = await scenario(c);
}
console.log(JSON.stringify(out));
"""


def replay(cases):
    """Each case run through the page's own code; {name: {sent, windows, calls, log}}."""
    node = shutil.which("node")
    if not node:
        return None
    mic, block, orb = page_source()
    src = HARNESS.replace("__MIC__", mic).replace("__BLOCK__", block).replace("__ORB__", orb).replace("__CASES__", json.dumps(cases))
    done = subprocess.run([node, "--input-type=module", "-e", src], capture_output=True, text=True, timeout=300)
    if done.returncode:
        check(False, f"the page replay runs ({done.stderr.strip()[-600:]})")
        return {}
    return json.loads(done.stdout)


def state_at(log, s, after=0):
    return next((t for t, x in log if x == s and t >= after), None)


TURN = [["hiss", 1000, 0], ["speech", 3000, 0.2]]  # a learner's turn, then the room


def check_preview():
    """A noise in the heard preview that adds nothing lets its countdown go on; added words start it again (speak.js)."""
    said = 'return n === 1 ? {text: "Ich möchte einen Kaffee."} : {text: ""}'
    words = 'return n === 1 ? {text: "Ich möchte einen Kaffee."} : {text: "Ähm."}'
    # The preview opens about 1700 ms (A1's pause) + 350 ms (Whisper) after the turn; the noise comes so far into it.
    pre = 1700 + 350 + 40
    cases = {
        "clean": {"script": TURN + [["hiss", 6000, 0]], "reply": said},
        # (a guided dialogue and an exam: no preview, the turn goes as it is heard)
        "guided": {"script": TURN + [["hiss", 6000, 0]], "reply": said, "mode": "guided"},
        "exam": {"script": TURN + [["hiss", 6000, 0]], "reply": said, "mode": "exam"},
        "short@800": {"script": TURN + [["hiss", pre + 800, 0], ["tone", 150, 0.2], ["hiss", 6000, 0]], "reply": said},
        "short@2350": {"script": TURN + [["hiss", pre + 2300, 0], ["tone", 150, 0.2], ["hiss", 6000, 0]], "reply": said},
        "empty@800": {"script": TURN + [["hiss", pre + 800, 0], ["tone", 400, 0.2], ["hiss", 6000, 0]], "reply": said},
        "words@800": {"script": TURN + [["hiss", pre + 800, 0], ["tone", 400, 0.2], ["hiss", 6000, 0]], "reply": words},
        "pause@800": {"script": TURN + [["hiss", 9000, 0]], "reply": said, "actions": [{"at": 1000 + 3000 + pre + 800, "do": "pause"}, {"at": 1000 + 3000 + pre + 2000, "do": "pause"}]},
        # typed into the field 800 ms in (the countdown stops for their choice), cleared at 1000, then a noise at 1500
        "typed@800": {"script": TURN + [["hiss", pre + 1500, 0], ["tone", 150, 0.2], ["hiss", 6000, 0]], "reply": said,
                      "actions": [{"at": 1000 + 3000 + pre + 800, "do": "type", "value": "Ich"}, {"at": 1000 + 3000 + pre + 1000, "do": "type", "value": ""}]},
    }
    out = replay({k: {**v, "early": False} for k, v in cases.items()})
    if out is None:
        print("skip  the page replay needs node")
        return
    if not out:
        return
    c = out["clean"]
    check(len(c["windows"]) == 1 and c["windows"][0]["ms"] == 2500 and c["sent"] and c["sent"][0]["at"] - c["windows"][0]["at"] in range(2480, 2521),
          f"a clean turn: one 2500 ms countdown, then sent ({c['windows']}, {c['sent']})")
    for name in ("guided", "exam"):
        r = out[name]
        check(not r["windows"] and len(r["sent"]) == 1 and r["sent"][0]["text"] == "Ich möchte einen Kaffee."
              and r["sent"][0]["at"] < c["windows"][0]["at"] + 100,
              f"{name}: no heard preview, the turn is sent as soon as it is heard ({r['windows']}, {r['sent']})")
    for name, floor in (("short@800", False), ("short@2350", True), ("empty@800", False)):
        r = out[name]
        w = r["windows"]
        opened, held = w[0]["at"], state_at(r["log"], "hearing", w[0]["at"])
        left = 2500 - (held - opened)
        want = max(1000, left)
        ok = len(w) == 2 and r["sent"] and abs(w[1]["ms"] - want) <= 25 and abs(r["sent"][0]["at"] - w[1]["at"] - w[1]["ms"]) <= 25
        check(ok, f"{name}: the countdown goes on with what was left ({left} ms{', at least 1000' if floor else ''}): "
                  f"{[x['ms'] for x in w]}, sent {r['sent'][0]['at'] - w[1]['at'] if r['sent'] else None} ms after")
        check(r["sent"] and r["sent"][0]["text"] == "Ich möchte einen Kaffee.", f"{name}: the turn is unchanged ({r['sent']})")
    r = out["words@800"]
    check(len(r["windows"]) == 2 and r["windows"][1]["ms"] == 2500 and r["sent"] and r["sent"][0]["text"] == "Ich möchte einen Kaffee. Ähm.",
          f"words added: a full countdown again, with the words in the turn ({[x['ms'] for x in r['windows']]}, {r['sent']})")
    r = out["pause@800"]
    check(len(r["windows"]) == 2 and r["windows"][1]["ms"] == 2500, f"paused and back: a full countdown, as before ({[x['ms'] for x in r['windows']]})")
    r = out["typed@800"]
    w = r["windows"]
    check(len(w) == 2 and w[1]["ms"] == 2500 and r["sent"] and abs(r["sent"][0]["at"] - w[1]["at"] - 2500) <= 25,
          f"held by typing, then a noise: a full countdown, as before, not what was left when typing began "
          f"({[x['ms'] for x in w]}, sent {r['sent'][0]['at'] - w[-1]['at'] if r['sent'] and w else None} ms after)")


def check_early():
    """A hands-free turn heard early (mic.js onPause, speak.js onUtterance): its transcript is used only when its copy
    holds the whole turn; otherwise the whole clip is heard, as before."""
    T = 'return {text: (call.early ? "early " : "whole ") + call.samples}'
    hiss = lambda ms: ["hiss", ms, 0]
    sp = lambda ms, amp=0.2: ["speech", ms, amp]
    end = [hiss(6000)]
    cases = {
        "single": {"script": [hiss(1000), sp(3000)] + end, "reply": T},
        "single-today": {"script": [hiss(1000), sp(3000)] + end, "reply": T, "early": False},
        "hesitant": {"script": [hiss(1000), sp(1500), hiss(600), sp(1500), hiss(500), sp(1000)] + end, "reply": T},
        "soft-mid": {"script": [hiss(1000), sp(2000), hiss(600), sp(500, 0.012)] + end, "reply": T},
        "soft-late": {"script": [hiss(1000), sp(2000), hiss(1250), sp(400, 0.012)] + end, "reply": T},
        "late": {"script": [hiss(1000), sp(3000)] + end, "reply": T, "whisperMs": 2500},
        "failed": {"script": [hiss(1000), sp(3000)] + end, "reply": 'return call.early ? new Error("Whisper failed") : {text: "whole " + call.samples}'},
        "replaced": {"script": [hiss(1000), sp(3000)] + end, "reply": 'return call.early ? {text: "", superseded: true} : {text: "whole " + call.samples}'},
        "empty": {"script": [hiss(1000), sp(3000)] + end, "reply": 'return call.early ? {text: ""} : {text: "whole " + call.samples}'},
        "paused": {"script": [hiss(1000), sp(2000), hiss(5000), sp(1500)] + end, "reply": T,
                   "actions": [{"at": 3000 + 700, "do": "pause"}, {"at": 3000 + 3000, "do": "pause"}]},
        "stopped": {"script": [hiss(1000), sp(2000)] + end, "reply": T, "actions": [{"at": 3000 + 700, "do": "stop"}]},
        "monologue": {"script": [hiss(1000), sp(3000)] + end, "reply": T, "phase": "monologue"},
        "exam": {"script": [hiss(1000), sp(3000)] + end, "reply": T, "mode": "exam", "silenceMs": 900},
        "long": {"script": [hiss(1000)] + [sp(2600), hiss(600)] * 6 + [sp(1000)] + end, "reply": T, "silenceMs": 900},
        "noise": {"script": [hiss(1000), ["tone", 150, 0.2]] + end, "reply": T},
        # A sentence that trails off (its level falling to a sixteenth) in a livelier room: its last words are under the
        # "loud" rule, and quieter than anything before them, but well above the room.
        "decline": {"script": [hiss(1000), ["speech", 3000, 0.2, 0.012]] + end, "reply": T, "hiss": 0.008},
        "decline-C1": {"script": [hiss(1000), ["speech", 3000, 0.2, 0.012]] + end, "reply": T, "hiss": 0.008, "silenceMs": 900},
        # A faint afterthought in a near-silent room (what noise suppression leaves): 38 dB under the sentence.
        "faint": {"script": [hiss(1000), sp(2000), hiss(500), sp(600, 0.0025)] + end, "reply": T, "hiss": 0.0003},
        # Talking as the microphone opens: no room heard before the turn to measure the pause against.
        "no-room": {"script": [sp(3000)] + end, "reply": T},
        # Going on 200 ms after the heard turn shows (the microphone open again): the room heard before is kept.
        "go-on": {"script": [hiss(1000), sp(2000), hiss(1900), sp(1500)] + end, "reply": T},
    }
    out = replay(cases)
    if out is None:
        print("skip  the page replay needs node")
        return
    if not out:
        return
    if os.environ.get("CHECK_VOICE_DEBUG"):
        print(json.dumps({k: {x: v[x] for x in ("sent", "calls", "finals", "speechEnd")} for k, v in out.items()})[:6000])
    kinds = lambda r: ["early" if c["early"] else "whole" for c in r["calls"]]
    text = lambda r: r["sent"][0]["text"] if r["sent"] else None
    r, today = out["single"], out["single-today"]
    check(kinds(r) == ["early"] and text(r) == f"early {r['calls'][0]['samples']}" and r["calls"][0]["prefix"] and r["finals"][0]["early"] == 1,
          f"a turn ending in silence: its early copy, the whole turn but the quiet, is its transcript ({kinds(r)}, {text(r)})")
    opened, was = r["windows"][0]["at"] - r["speechEnd"], today["windows"][0]["at"] - today["speechEnd"]
    check(opened < 1700 + 60 and was - opened > 300, f"the heard turn shows as the pause ends, not Whisper's time after it ({opened} ms after the speech, was {was})")
    check(kinds(today) == ["whole"] and text(today) == f"whole {today['finals'][0]['samples']}", "without onPause, as before: the whole clip")
    r = out["hesitant"]
    check(kinds(r) == ["early"] * 3 and text(r) == f"early {r['calls'][-1]['samples']}" and all(c["prefix"] for c in r["calls"])
          and r["calls"][0]["samples"] < r["calls"][1]["samples"] < r["calls"][2]["samples"],
          f"paused twice mid-turn: a copy at each pause, the last one used ({kinds(r)}, {[c['samples'] for c in r['calls']]}, {text(r)})")
    r = out["soft-mid"]
    check(kinds(r) == ["early", "early"] and text(r) == f"early {r['calls'][1]['samples']}" and r["calls"][1]["prefix"],
          f"a soft afterthought mid-pause: the first copy is let go, a later one holding it is used ({kinds(r)}, {text(r)})")
    r = out["soft-late"]
    check(kinds(r) == ["early", "whole"] and r["finals"][0]["early"] is None and text(r) == f"whole {r['finals'][0]['samples']}",
          f"a soft word in the pause's last moments: the whole clip is heard, as before ({kinds(r)}, {text(r)})")
    r = out["late"]
    check(kinds(r) == ["early"] and text(r) == f"early {r['calls'][0]['samples']}" and abs(r["windows"][0]["at"] - r["calls"][0]["done"]) < 30,
          f"an early transcript still coming when the pause ends is waited for, not heard twice ({kinds(r)})")
    for name in ("failed", "replaced", "empty"):
        r = out[name]
        check(kinds(r) == ["early", "whole"] and text(r) == f"whole {r['finals'][0]['samples']}" and r["calls"][1]["at"] >= r["finals"][0]["at"],
              f"early copy {name}: the whole clip is heard at the pause's end ({kinds(r)}, {text(r)})")
    r = out["paused"]
    check(len(r["sent"]) == 1 and text(r) == f"early {r['calls'][-1]['samples']}" and r["calls"][-1]["prefix"] and len(r["finals"]) == 1,
          f"paused during an early copy: that turn is dropped (as before) and the next turn stands alone ({kinds(r)}, {r['sent']})")
    r = out["stopped"]
    check(not r["sent"] and not [x for x in r["log"] if "toast" in x[1]], f"ended during an early copy: nothing sent, no error ({r['sent']})")
    r = out["monologue"]
    check(kinds(r) == ["whole"] and any(x[1].startswith("mono whole") for x in r["log"]), f"a Thema talk is heard as before ({kinds(r)})")
    r = out["exam"]
    check(kinds(r) == ["whole"] and text(r) == f"whole {r['finals'][0]['samples']}" and r["sent"][0]["at"] - r["speechEnd"] in range(900 + 350 - 30, 900 + 350 + 80),
          f"an exam turn is heard whole at the end of the pause, as before ({kinds(r)}, {r['sent']}, speech ended {r['speechEnd']})")
    r = out["long"]
    late = [c for c in r["calls"] if c["early"] and c["secs"] > 15.1]
    check(not late and kinds(r)[-1] == "whole" and text(r) == f"whole {r['finals'][0]['samples']}",
          f"a long turn: no early copy past 15 s of clip, its whole clip heard as before ({[(round(c['secs'], 1), c['early']) for c in r['calls']]})")
    r = out["noise"]
    check(not r["calls"], f"a noise too short to be a turn sends no early copy ({kinds(r)})")
    for name in ("decline", "decline-C1", "faint"):
        r = out[name]
        used = next((c for c in r["calls"] if text(r) == f"early {c['samples']}"), None)
        check(r["sent"] or r["windows"], f"{name}: a turn is heard ({r['sent']}, {r['windows']})")
        check(not used or used["at"] >= r["soundEnd"] + 250,
              f"{name}: an early copy used was cut after the turn's last sound, however quiet ({kinds(r)}, cut at "
              f"{used and round(used['at'])}, sound ended {r['soundEnd']})")
    r = out["decline"]
    check(kinds(r)[-1] == "early" and text(r).startswith("early"), f"a trailing-off sentence still gets its head start once it has ended ({kinds(r)})")
    r = out["go-on"]
    check(len(r["finals"]) == 2 and r["finals"][1]["early"] is not None and kinds(r)[-1] == "early",
          f"going on at once after a heard turn: the room heard before it still counts, so the next piece is heard early too ({r['finals']}, {kinds(r)})")
    r = out["no-room"]
    check(kinds(r) == ["whole"], f"no room heard before the turn: its whole clip, as before ({kinds(r)})")
    for name, r in out.items():  # every turn whose early transcript was used: the copy held all of it
        used = [c for c in r["calls"] if c["early"] and any(x["text"] == f"early {c['samples']}" for x in r["sent"])]
        if used:
            check(all(c["prefix"] and c["at"] >= r["soundEnd"] for c in used), f"{name}: the early copy used holds the turn's every sound")
    # Off in the app until the rule also asks for the voice to stand well clear of the room (speak.js, HEAR_EARLY).
    speak = (JS / "speak.js").read_text(encoding="utf-8")
    check("const HEAR_EARLY = false;" in speak and "...(HEAR_EARLY ? { onPause } : {})" in speak,
          "switched off in the app: the session's microphone is given no onPause, so every clip is heard whole")


# -- Whisper's worker: an early copy never makes another clip wait ------------------------------------------------------

WORKER = r"""
import json, os, sys, time
print(json.dumps({"ready": True}), flush=True)
for line in sys.stdin:
    req = json.loads(line)
    n = os.path.getsize(req["path"])
    with open(os.environ["ORDER"], "a") as f:
        f.write(json.dumps({"start": time.time(), "bytes": n, "plain": req.get("plain")}) + "\n")
    if n == 7:
        time.sleep(0.3)
        os._exit(3)  # (a clip of 7 bytes: the worker dies while on it)
    time.sleep(n / 32000 * 0.1 + 0.05)  # (a stand-in: 0.15 s for a second of audio)
    print(json.dumps({"id": req["id"], "text": f"{n} bytes" + (" plain" if req.get("plain") else ""), "ms": 1}), flush=True)
"""


def check_stt(tmp):
    import voice
    w = tmp / "worker.py"
    w.write_text(WORKER, encoding="utf-8")
    order = tmp / "order.jsonl"
    saved = voice.VENV_PY, voice.WORKER, os.environ.get("ORDER")
    voice.VENV_PY, voice.WORKER, os.environ["ORDER"] = sys.executable, str(w), str(order)

    class Hub:
        def publish(self, *a):
            pass
    stt = voice.STT(Hub())
    try:
        results, lock = {}, threading.Lock()

        def go(name, secs, at, **kw):
            def run():
                time.sleep(at)
                t0 = time.time()
                try:
                    r = stt.transcribe(b"\0" * int(secs * 32000), **kw)
                except Exception as e:  # noqa: BLE001
                    r = e
                with lock:
                    results[name] = (r, time.time() - t0, t0)
            th = threading.Thread(target=run)
            th.start()
            return th
        stt.transcribe(b"\0" * 3200)  # (started, and the order file from here on)
        order.write_text("")

        # A page's early copy while the worker is free: heard at once.
        [t.join() for t in [go("e1", 2, 0, early=True, key="p1")]]
        check(results["e1"][0] == ("64000 bytes", 1) and results["e1"][1] < 0.4, f"an early copy on a free worker is heard at once ({results['e1']})")

        # Busy with a drill: a page's early copies wait, the newer replacing the older; a drill that comes meanwhile goes
        # first; the page's whole clip (same key) takes the place of its early copy still waiting.
        order.write_text("")
        ths = [go("drill", 4, 0, plain=True), go("e2", 1, 0.05, early=True, key="p1"), go("e3", 1.5, 0.1, early=True, key="p1"),
               go("drill2", 2, 0.15, plain=True), go("other", 1, 0.2, early=True, key="p2")]
        [t.join() for t in ths]
        seen = [json.loads(x)["bytes"] for x in order.read_text().split("\n") if x]
        check(results["e2"][0] == (None, None), f"an early copy still waiting is replaced by the page's newer one ({results['e2'][0]})")
        check(results["drill"][0] == ("128000 bytes plain", 1) and results["drill2"][0] == ("64000 bytes plain", 1),
              "each drill take gets its own clip's transcript")
        check(seen == [128000, 64000, 48000, 32000], f"the drills go first, then the early copies, one per page ({seen})")
        check(results["drill2"][1] < 0.75, f"a drill isn't kept waiting by early copies held meanwhile ({results['drill2'][1]:.2f} s)")

        order.write_text("")
        ths = [go("busy", 4, 0, plain=True), go("e4", 1, 0.05, early=True, key="p1"), go("whole", 1.2, 0.1, key="p1")]
        [t.join() for t in ths]
        seen = [json.loads(x)["bytes"] for x in order.read_text().split("\n") if x]
        check(results["e4"][0] == (None, None) and results["whole"][0] == ("38400 bytes", 1) and seen == [128000, 38400],
              f"the page's whole clip takes the place of its early copy still waiting ({results['e4'][0]}, {seen})")

        # An early copy already being heard is let finish; the whole clip after it waits only for its rest.
        order.write_text("")
        ths = [go("e5", 4, 0, early=True, key="p1"), go("whole2", 1, 0.1, key="p1")]
        [t.join() for t in ths]
        check(results["e5"][0] == ("128000 bytes", 1) and results["whole2"][0] == ("32000 bytes", 1) and results["whole2"][1] < 0.6,
              f"an early copy being heard finishes; the next waits only for its rest ({results['whole2'][1]:.2f} s: 0.35 of it left, 0.15 its own)")
        check(stt.busy == 0 and not stt.held, f"nothing left counted or held ({stt.busy}, {stt.held})")

        # An early copy longer than the page ever sends (mic.js EARLY_MAX_SECS) isn't heard: it can't hold another clip up long.
        order.write_text("")
        [t.join() for t in [go("long", 17, 0, early=True, key="p1")]]
        check(results["long"][0] == (None, None) and not order.read_text(), f"an early copy past {voice.EARLY_MAX_SECS} s is answered as replaced, not heard ({results['long'][0]})")

        # The worker dies with an early copy held: every caller hears of it, and a new worker starts clean.
        order.write_text("")
        ths = [go("dies", 7 / 32000, 0, plain=True), go("e6", 1, 0.05, early=True, key="p1")]
        [t.join() for t in ths]
        check(isinstance(results["dies"][0], RuntimeError) and isinstance(results["e6"][0], RuntimeError) and stt.busy == 0 and not stt.held,
              f"the worker stopping fails the waiting early copy too ({results['dies'][0]!r}, {results['e6'][0]!r})")
        [t.join() for t in [go("again", 1, 0, early=True, key="p1")]]
        check(results["again"][0] == ("32000 bytes", 1), f"and the next clip starts a new worker ({results['again'][0]!r})")
    finally:
        stt.shutdown()
        voice.VENV_PY, voice.WORKER = saved[0], saved[1]
        os.environ.pop("ORDER", None) if saved[2] is None else os.environ.__setitem__("ORDER", saved[2])


def check_hear_route(tmp):
    """The hear route passes early and key on, and an early copy replaced comes back as such."""
    src = (HERE.parent.parent / "app" / "server.py").read_text(encoding="utf-8")
    check('bool(q.get("early")), q.get("key", [""])[0][:40]' in src, "server.py's hear route passes early and key")
    import deutsch

    class STT:
        calls = []

        def transcribe(self, pcm, lang, plain=False, context="", early=False, key=""):
            STT.calls.append((early, key))
            return (None, None) if early else ("Hallo.", 300)
    api = deutsch.DeutschAPI.__new__(deutsch.DeutschAPI)
    api.stt = STT()
    check(api.hear(b"\0" * 10, "de", False, "", True, "k1") == {"text": "", "ms": None, "superseded": True}
          and api.hear(b"\0" * 10, "de", False, "", False, "k1") == {"text": "Hallo.", "ms": 300} and STT.calls == [(True, "k1"), (False, "k1")],
          f"api.hear: an early copy replaced says so; others as before ({STT.calls})")


# -- the voice out: the last sentence at </say> ------------------------------------------------------------------------

def voice_out_source():
    speak = (JS / "speak.js").read_text(encoding="utf-8")
    out = speak[speak.index("  const ttsQueue = [];"):speak.index("  const speechSecs = [];")]  # (its queue and flags)
    out += speak[speak.index("  /* --- the voice out --- */"):speak.index("  /* --- the voice in --- */")]
    on = speak.index("  const off = onServer((type, data) => {\n    if (data.session !== sid) return;")  # (the session's, not the lobby's)
    handler = speak[on:speak.index("\n  });\n", on) + 6]
    interrupt = re.search(r"  const interrupt = [^\n]*", speak).group(0)
    parse = speak[speak.index("const CONTROL ="):speak.index("// A Hint's phrase")]
    return out, handler, interrupt, parse


OUT_HARNESS = r"""
__PARSE__
// A session's voice out, as speak.js has it, on a virtual clock: each clip takes 60 ms to come and 70 ms a character
// to say (a stand-in for Azure and the speakers); events come in at their times.
async function scenario(cfg) {
  let now = 0, seq = 0;
  const timers = new Map(), log = [];
  const setTimeout = (fn, ms) => { const id = ++seq; timers.set(id, { at: now + ms, fn }); return id; };
  const fire = () => { for (let ran = true; ran;) { ran = false; for (const [id, t] of [...timers].sort((a, b) => a[1].at - b[1].at)) if (t.at <= now + 1e-9) { timers.delete(id); t.fn(); ran = true; break; } } };
  const flush = async () => { for (let i = 0; i < 6; i++) { fire(); await new Promise((r) => setImmediate(r)); } };
  const sid = "s1", view = {}, opt = {};
  let state = "thinking", stopped = false, replyText = "", spokenUpTo = 0, replyDone = false, playing = 0;
  const el = () => ({ textContent: "", classList: { add() {}, remove() {} } });
  let replyEl = el();
  const $ = () => el();
  const setState = (s) => { state = s; };
  const listen = () => log.push([Math.round(now), "mic", playing]);
  const prefetch = () => {};
  const speak = (s) => new Promise((res) => { log.push([Math.round(now), "say", s]); playing++; setTimeout(() => { playing--; res(); }, 60 + 70 * s.length); });
  const stopSpeaking = () => {};
  const paintClaude = () => {}, bottom = () => {}, paintTracker = () => {}, newCue = () => {}, setPhase = () => {}, helpFor = () => {};
  let handler = null;
  const onServer = (fn) => { handler = fn; return () => {}; };
__OUT__
__INTERRUPT__
__HANDLER__
  for (const [at, type, data] of cfg.events) {
    while (now < at) { now = Math.min(at, now + 5); await flush(); }
    if (type === "space") { interrupt(); log.push([Math.round(now), "space"]); }
    else handler(type, { session: sid, ...data });
    await flush();
  }
  for (let i = 0; i < 4000; i++) { now += 5; await flush(); }
  return { log };
}
const out = {};
for (const [name, cfg] of Object.entries(__CASES__)) out[name] = await scenario(cfg);
console.log(JSON.stringify(out));
"""


def stream(reply, start=0, step=20, done_after=300, error=None):
    """A reply as voice.delta events every `step` ms (a few characters each), then voice.done `done_after` ms later."""
    ev, t = [], start
    for i in range(0, len(reply), 6):
        ev.append([t, "voice.delta", {"text": reply[i:i + 6]}])
        t += step
    say_end = start + step * (reply.index("</say>") // 6) if "</say>" in reply else None
    ev.append([t + done_after, "voice.done", {"isError": True, "message": error} if error else {"text": reply}])
    return ev, say_end, t + done_after


def check_say_end():
    """speak.js: the last sentence goes to the voice at </say>; the microphone still opens only after voice.done, with
    nothing playing; nothing is said twice; an interrupted or failed reply is as before."""
    node = shutil.which("node")
    if not node:
        print("skip  the voice-out replay needs node")
        return
    two = "<say>Gut, danke! Und Ihnen?</say>\n<fix>Ich bin müde — wir sagen „müde“.</fix>\n<en>Fine, thanks! And you?</en>\n<goals>1</goals><focus>2</focus>"
    one = "<say>Ja.</say><en>Yes.</en><goals>1</goals><focus>2</focus>\n<next n=\"2\"><task>Ask him back.</task><guide>And you?</guide><model>Und du?</model></next>"
    bare = "Hallo, ohne Tags. Wie geht's?"
    cases, marks = {}, {}
    for name, reply, kw in (("two", two, {}), ("one", one, {}), ("bare", bare, {}), ("failed", two, {"error": "Claude exited"}),
                            ("one-failed", one, {"error": "Claude exited"}),
                            ("three", "<say>Ach so… Das ist „gut“! Wirklich?</say><en>Oh. That's good! Really?</en>", {})):
        ev, say_end, done = stream(reply, **kw)
        cases[name], marks[name] = {"events": ev}, (say_end, done)
    # Failed 150 ms after </say> of a one-sentence reply, with that sentence still being said (it takes 270 ms here).
    ev, say_end, done = stream("<say>Ja.</say>", done_after=150, error="Claude exited")
    cases["one-failed-playing"], marks["one-failed-playing"] = {"events": ev}, (say_end, done)
    ev, say_end, done = stream(two)
    cases["hushed"] = {"events": sorted(ev + [[say_end - 40, "space", {}]], key=lambda e: e[0])}
    marks["hushed"] = (say_end, done)
    out_src, handler, interrupt, parse = voice_out_source()
    src = OUT_HARNESS.replace("__PARSE__", parse).replace("__OUT__", out_src).replace("__INTERRUPT__", interrupt).replace("__HANDLER__", handler).replace("__CASES__", json.dumps(cases))
    run = subprocess.run([node, "--input-type=module", "-e", src], capture_output=True, text=True, timeout=120)
    if run.returncode:
        check(False, f"the voice-out replay runs ({run.stderr.strip()[-600:]})")
        return
    out = json.loads(run.stdout)
    if os.environ.get("CHECK_VOICE_DEBUG"):
        print(json.dumps(out)[:3000])
    said = lambda n: [x[2] for x in out[n]["log"] if x[1] == "say"]
    when = lambda n, s: next((x[0] for x in out[n]["log"] if x[1] == "say" and x[2] == s), 10 ** 9)
    mic = lambda n: [x for x in out[n]["log"] if x[1] == "mic"]
    check(said("two") == ["Gut, danke!", "Und Ihnen?"], f"two sentences, each said once, in order ({said('two')})")
    check(said("one") == ["Ja."] and when("one", "Ja.") < marks["one"][1], f"a one-sentence reply is said at </say>, before voice.done ({when('one', 'Ja.')} < {marks['one'][1]})")
    check(when("two", "Und Ihnen?") >= marks["two"][0] - 25 and when("two", "Und Ihnen?") > 0, "the last sentence waits for its </say>")
    check(len(mic("one")) == 1 and mic("one")[0][0] >= marks["one"][1] and mic("one")[0][2] == 0,
          f"the microphone opens only after voice.done, with nothing playing ({mic('one')}, done at {marks['one'][1]})")
    check(len(mic("two")) == 1 and mic("two")[0][2] == 0 and mic("two")[0][0] >= marks["two"][1], f"and after the last sentence is said ({mic('two')})")
    check(said("bare") == ["Hallo, ohne Tags.", "Wie geht's?"] and when("bare", "Wie geht's?") >= marks["bare"][1], f"a reply without tags: its last sentence at voice.done, as before ({said('bare')})")
    space = next(x[0] for x in out["hushed"]["log"] if x[1] == "space")
    check(all(x[0] <= space for x in out["hushed"]["log"] if x[1] == "say") and "Und Ihnen?" not in said("hushed"),
          f"interrupted before </say>: nothing more is said ({out['hushed']['log']})")
    check(said("three") == ["Ach so…", "Das ist „gut“!", "Wirklich?"], f"quotes and an ellipsis split as before ({said('three')})")
    check(said("failed") == ["Gut, danke!"], f"failed after </say>, its first sentence still playing: the last isn't said ({said('failed')})")
    check(said("one-failed") == ["Ja."] and len(mic("one-failed")) == 1, f"failed after the only sentence was said: the microphone opens once ({said('one-failed')}, {mic('one-failed')})")
    r, (_, done) = mic("one-failed-playing"), marks["one-failed-playing"]
    end = when("one-failed-playing", "Ja.") + 60 + 70 * len("Ja.")
    check(said("one-failed-playing") == ["Ja."] and when("one-failed-playing", "Ja.") < done < end and len(r) == 1 and r[0][2] == 0 and r[0][0] >= end,
          f"failed while the only sentence is being said: it finishes, and the microphone opens once, after it, not over it ({r}, error at {done}, said until {end})")
    # Reloaded between </say> and voice.done: the say already whole isn't said again (speak.js, back from a reload).
    probe = parse + """
const t = '<say>Gut, danke! Und Ihnen?</say><en>Fine</en>', u = '<say>Gut, danke! Und Ih';
console.log(JSON.stringify([parse(t).whole, parse(u).whole, parse('Hallo.').whole, parse('<say>Hallo <goals>1</say>').whole]));"""
    run = subprocess.run([node, "-e", probe], capture_output=True, text=True)
    check(run.stdout.strip() == "[true,false,false,false]", f"parse says when the say is whole ({run.stdout.strip() or run.stderr[-200:]})")


# -- Azure on a kept connection ----------------------------------------------------------------------------------------

class Azure(http.server.BaseHTTPRequestHandler):
    """A stand-in for Azure's synthesis route: answers each clip with bytes of its own, as told (Azure.mode)."""
    protocol_version = "HTTP/1.1"
    mode = {}
    seen = {"conns": 0, "requests": 0, "keys": set()}
    timeout = None  # (set: an idle connection is closed after that many seconds, as Azure does after a few minutes)

    def setup(self):
        super().setup()
        Azure.seen["conns"] += 1
        self.n = 0

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.n += 1
        Azure.seen["requests"] += 1
        Azure.seen["keys"].add(self.headers.get("Ocp-Apim-Subscription-Key"))
        m = Azure.mode
        if m.get("silent") and self.n > 1:  # (a kept connection that has gone quiet: the request is read, nothing comes)
            m.pop("silent")
            time.sleep(1)
            self.close_connection = True
            return
        if m.get("reset") and self.n > 1:  # (cut off half-way through the answer on a kept connection)
            m.pop("reset")
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", "4000")
            self.end_headers()
            self.wfile.write(b"ID3" + b"\0" * 1000)
            self.wfile.flush()
            time.sleep(0.05)
            self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))  # (a reset, not a close)
            self.close_connection = True
            return
        if m.get("drop") == "all" or (m.get("drop") == "reused" and self.n > 1):
            if m.get("drop") == "reused":
                m.pop("drop")
            self.close_connection = True
            return  # (closed with no answer)
        time.sleep(m.get("delay", 0))
        status = m.get("status", 200)
        audio = b"ID3" + body[-40:]
        self.send_response(status)
        self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Content-Length", str(len(audio) + (100 if m.get("truncate") else 0)))
        self.end_headers()
        self.wfile.write(audio)
        if m.get("truncate"):
            m.pop("truncate")
            self.close_connection = True


def check_tts(tmp):
    import http.client
    import tts
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Azure)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    key = "check-key-not-a-real-one"
    saved_env = {k: os.environ.get(k) for k in ("AZURE_SPEECH_KEY", "AZURE_SPEECH_REGION")}
    saved_files, saved_keep, saved_wait = tts.ENV_FILES, tts.KEEP_SECS, tts.KEPT_WAIT
    tts.ENV_FILES = [tmp / "no-azure.env"]  # (the learner's own key file is never read here)
    os.environ.update({"AZURE_SPEECH_KEY": key, "AZURE_SPEECH_REGION": "checkregion"})
    hosts = []
    try:
        t = tts.AzureTTS(tmp / "tts")
        t._voices = [{"name": tts.DEFAULT, "locale": "de-DE"}]

        class Flaky(http.client.HTTPConnection):
            """A connection that fails as told (fail) the next time it is used again: kept, as the network leaves it."""
            fail = None

            def request(self, *a, **kw):
                self.used = getattr(self, "used", 0) + 1
                if self.used > 1 and Flaky.fail is not None:
                    e, Flaky.fail = Flaky.fail, None
                    raise e
                return super().request(*a, **kw)

        def connect(host):
            hosts.append(host)
            return Flaky("127.0.0.1", port, timeout=5)
        t.conns.connect = connect
        errors = []

        def say(text):
            try:
                return t.speak(text)
            except Exception as e:  # noqa: BLE001 (each is checked by kind below)
                errors.append(f"{type(e).__name__}: {e}")
                return e
        used = lambda: t.usage()["chars"]
        u0 = used()
        a, b = say("Eins."), say("Zwei.")
        check(isinstance(a, bytes) and isinstance(b, bytes) and a != b, "two clips come back")
        check(Azure.seen["conns"] == 1 and Azure.seen["requests"] == 2, f"the second clip goes on the first one's connection ({Azure.seen['conns']} connections, {Azure.seen['requests']} requests)")
        check(hosts == ["checkregion.tts.speech.microsoft.com"], f"connected to the region's host ({hosts})")
        check(Azure.seen["keys"] == {key}, "each request carries the key")
        check(used() - u0 == len("Eins.") + len("Zwei."), f"usage counted once a clip ({used() - u0})")
        say("Eins.")
        check(Azure.seen["requests"] == 2, "a clip on disk asks Azure nothing")

        # Clips fetched at the same time (a reply's sentences): each its own connection, none waiting for another.
        Azure.mode = {"delay": 0.3}
        c0 = Azure.seen["conns"]
        t0 = time.time()
        th = [threading.Thread(target=say, args=(f"Satz Nummer {i}.",)) for i in range(4)]
        [x.start() for x in th]
        [x.join() for x in th]
        took = time.time() - t0
        check(took < 0.9 and not errors, f"four clips at once run side by side ({took:.2f} s, {errors})")
        Azure.mode = {}
        c1 = Azure.seen["conns"]
        for i in range(4):
            say(f"Danach {i}.")
        check(c1 - c0 <= 3 and Azure.seen["conns"] == c1 and len(t.conns.idle) <= tts.KEEP,
              f"the connections opened for them are kept and used again ({c1 - c0} new, {Azure.seen['conns'] - c1} after)")

        def fresh():  # (no connection kept: the next one is opened under the stand-in's current rules)
            for c in t.conns.idle:
                c[1].close()
            t.conns.idle = []

        # Closed by Azure while idle: found before the clip goes, or when it goes; either way a new one, no pause.
        fresh()
        Azure.timeout = 0.15
        say("Wach.")
        time.sleep(0.5)
        c2, r2, u2 = Azure.seen["conns"], Azure.seen["requests"], used()
        ok = say("Nach der Pause.")
        check(isinstance(ok, bytes) and t.down_until == 0 and Azure.seen["conns"] == c2 + 1 and Azure.seen["requests"] == r2 + 1,
              f"a connection Azure closed while idle: the clip goes on a new one ({ok if not isinstance(ok, bytes) else 'ok'}, down_until {t.down_until})")
        Azure.timeout = None
        fresh()
        say("Warm.")
        Azure.mode = {"drop": "reused"}
        c3, u3 = Azure.seen["conns"], used()
        ok = say("Noch einmal.")
        check(isinstance(ok, bytes) and t.down_until == 0 and Azure.seen["conns"] == c3 + 1 and used() - u3 == len("Noch einmal."),
              f"cut off as it went on a kept connection: asked again on a new one, counted once, Azure not paused "
              f"({errors[-1:] if not isinstance(ok, bytes) else 'ok'}, {Azure.seen['conns'] - c3} new, {used() - u3} counted)")

        # The same answers to failures as before: a new connection cut off pauses Azure 30 s; 429 20 s; 403 an hour.
        fresh()
        Azure.mode = {"drop": "all"}
        e = say("Weg.")
        check(isinstance(e, RuntimeError) and "didn't answer" in str(e) and 25 < t.down_until - time.time() <= 30, f"no answer at all: the Mac's voice for 30 s ({e})")
        t.down_until = 0
        for code, rest in ((429, 20), (403, 3600), (500, 0)):
            Azure.mode = {"status": code}
            u4 = used()
            e = say(f"Fehler {code}.")
            check(isinstance(e, RuntimeError) and f"refused ({code})" in str(e) and (abs(t.down_until - time.time() - rest) < 2 if rest else t.down_until == 0)
                  and used() == u4 and not list((tmp / "tts").rglob("*.tmp")),
                  f"{code}: refused, Azure paused {rest} s, nothing counted or cached ({e})")
            t.down_until = 0
        Azure.mode = {"truncate": True}
        c5 = Azure.seen["conns"]
        e = say("Halb.")
        check(isinstance(e, http.client.IncompleteRead) and t.down_until == 0, f"an answer cut short: an error, as before, Azure not paused ({type(e).__name__})")
        Azure.mode = {}
        ok = say("Ganz.")
        check(isinstance(ok, bytes) and Azure.seen["conns"] == c5 + 1, "and the next clip goes on a new connection, not the half-read one")
        # Any failure of a kept connection before the answer begins: asked once more on a new one, Azure not paused.
        for err in (OSError(errno.ETIMEDOUT, "Operation timed out"), OSError(errno.ENETDOWN, "Network is down"),
                    OSError(errno.EHOSTUNREACH, "No route to host"), ssl.SSLError(1, "bad record mac"),
                    http.client.BadStatusLine("")):
            fresh()
            say(f"Vorher {err!r}.")
            Flaky.fail = err
            c7, r7, u7, n = Azure.seen["conns"], Azure.seen["requests"], used(), len(errors)
            ok = say(f"Nachher {err!r}.")
            check(isinstance(ok, bytes) and t.down_until == 0 and Azure.seen["conns"] == c7 + 1 and Azure.seen["requests"] == r7 + 1
                  and used() - u7 == len(f"Nachher {err!r}.") and len(errors) == n,
                  f"a kept connection failing with {type(err).__name__} {err}: asked on a new one, once, Azure not paused ({errors[n:]}, down_until {t.down_until})")
            t.down_until = 0
        # One that has gone quiet (the network dropped it without a word): KEPT_WAIT, then a new one.
        tts.KEPT_WAIT = 0.3
        fresh()
        say("Still davor.")
        Azure.mode = {"silent": True}
        u8, t0 = used(), time.time()
        ok = say("Still danach.")
        took = time.time() - t0
        check(isinstance(ok, bytes) and took < 0.8 and t.down_until == 0 and used() - u8 == len("Still danach."),
              f"a kept connection that has gone quiet: a new one after KEPT_WAIT, Azure not paused ({took:.2f} s, down_until {t.down_until})")
        tts.KEPT_WAIT = saved_wait
        t.down_until = 0
        Azure.mode = {}
        # Cut off once the answer has begun: not asked again (Azure has it), an error as on a new connection.
        fresh()
        say("Ganz davor.")
        Azure.mode = {"reset": True}
        r9, u9 = Azure.seen["requests"], used()
        e = say("Halb danach.")
        check(not isinstance(e, bytes) and Azure.seen["requests"] == r9 + 1 and used() == u9,
              f"cut off half-way through the answer on a kept connection: not asked again, nothing counted ({e!r})")
        t.down_until = 0
        Azure.mode = {}
        # Idle past KEEP_SECS while the Mac slept: the monotonic clock stood still, the wall clock didn't.
        fresh()
        say("Vor dem Schlaf.")
        t.conns.idle = [(h, c, m, w - tts.KEEP_SECS - 1) for h, c, m, w in t.conns.idle]
        c10 = Azure.seen["conns"]
        say("Nach dem Schlaf.")
        check(Azure.seen["conns"] == c10 + 1, "a connection idle past KEEP_SECS by the wall clock (the Mac asleep) isn't used again")
        tts.KEEP_SECS = 0.05
        c6 = Azure.seen["conns"]
        time.sleep(0.1)
        say("Zu lange her.")
        check(Azure.seen["conns"] == c6 + 1, "a connection idle past KEEP_SECS isn't used again")
        tts.KEEP_SECS = saved_keep
        os.environ["AZURE_SPEECH_REGION"] = "otherregion"
        say("Andere Region.")
        check(hosts[-1] == "otherregion.tts.speech.microsoft.com", f"a region changed while the app runs is picked up ({hosts[-1]})")
        check(not any(key in x for x in errors), "the key is in no error")

        # A proxy set for https: a new connection goes to it and asks for a tunnel to Azure's host, as urllib did.
        asked = []

        def proxy_once(s):
            c = s.accept()[0]
            asked.append(c.recv(4096).decode("latin-1"))
            c.sendall(b"HTTP/1.1 502 Standin\r\n\r\n")
            c.close()
        ps = socket.socket()
        ps.bind(("127.0.0.1", 0))
        ps.listen(1)
        threading.Thread(target=proxy_once, args=(ps,), daemon=True).start()
        saved_px = tts.urllib.request.getproxies, tts.urllib.request.proxy_bypass
        try:
            tts.urllib.request.getproxies = lambda: {"https": f"http://me:pw@127.0.0.1:{ps.getsockname()[1]}"}
            tts.urllib.request.proxy_bypass = lambda host: False
            conn = tts.Conns.connect("checkregion.tts.speech.microsoft.com")
            try:
                conn.connect()
                refused = ""
            except OSError as e:
                refused = str(e)
            check(asked and asked[0].startswith("CONNECT checkregion.tts.speech.microsoft.com:443 ") and "Proxy-Authorization: Basic bWU6cHc=" in asked[0]
                  and "502" in refused, f"with a proxy set, the connection asks it for a tunnel to Azure ({asked}, {refused})")
            tts.urllib.request.proxy_bypass = lambda host: True
            check(tts.Conns.connect("checkregion.tts.speech.microsoft.com").host == "checkregion.tts.speech.microsoft.com", "a host the proxy is not for is reached directly")
            tts.urllib.request.getproxies, tts.urllib.request.proxy_bypass = (lambda: {}), (lambda host: False)
            check(tts.Conns.connect("checkregion.tts.speech.microsoft.com").host == "checkregion.tts.speech.microsoft.com", "without a proxy, directly")
        finally:
            tts.urllib.request.getproxies, tts.urllib.request.proxy_bypass = saved_px
            ps.close()
    finally:
        tts.ENV_FILES, tts.KEEP_SECS, tts.KEPT_WAIT = saved_files, saved_keep, saved_wait
        for k, v in saved_env.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        srv.shutdown()


def main():
    tmp = Path(tempfile.mkdtemp(prefix="check-voice-"))
    try:
        check_preview()
        check_early()
        check_stt(tmp)
        check_hear_route(tmp)
        check_say_end()
        check_tts(tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{len(FAILED)} failed" if FAILED else "\n0 failed")
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
