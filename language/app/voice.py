"""Voice mode for the Deutsch hub: hearing (Whisper, on device) and talking (a Claude process per speaking session).

STT: a long-lived worker (stt_worker.py) in the .voice/ environment, which keeps the Whisper model loaded; clips are
raw 16 kHz mono PCM16 sent by the page. `setup()` makes that environment (language/tools/setup_voice.sh), reporting progress
as "voice.setup" events.

Talk: one `claude -p` process (stream-json in and out, no tools) per speaking session, with the speaking partner's
system prompt (deutsch.py writes it). Each learner turn goes in as a user message; the reply streams out as
"voice.delta" events and ends with "voice.done", all tagged with the session id. The page speaks the reply as
it arrives. The transcript is kept here for the debrief, and so is the live state of the conversation's goals (meta):
each reply ends in <goals>, <focus> and sometimes <pivot> tags, which change that state and never reach the transcript.
A guided dialogue's reply (dialogues.py) also ends in <next>, the learner's next turn at three levels of help, kept in
meta["next"] and sent with "voice.done".
"""

import json
import os
import queue
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import uuid

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # language/
VENV_PY = os.path.join(ROOT, ".voice", "bin", "python")
WORKER = os.path.join(ROOT, "app", "stt_worker.py")
SETUP = os.path.join(ROOT, "tools", "setup_voice.sh")
# The longest early copy heard (seconds of clip): the page cuts none past 15 s (mic.js EARLY_MAX_SECS), so that one
# being heard when another clip comes holds that clip up by half a second at most; a longer one is answered as replaced.
EARLY_MAX_SECS = 16
# The partner's Claude Code: no CLAUDE.md, memory or extra traffic (as the tutor's, tutor_base.ENV).
ENV = {"CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
       "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "CLAUDE_CODE_DISABLE_BUNDLED_SKILLS": "1"}
CONTROL = re.compile(r"<(goals|focus|pivot|next|handover|finished)\b[^>]*?(/>|>.*?(</\1>|$))", re.S | re.I)  # the partner's tags about the goals
# A goal's check when nobody wrote one (the planner failed, a pivot): the page shows a check to the learner as what counts.
DEFAULT_CHECK = "You do this yourself, in your own words."


def parse_next(text):
    """A guided dialogue's <next n="k"><task/><guide/><model/></next>: {n, task, guide, model}, n 0 once every beat is
    done; None when the reply has none (or it's cut off)."""
    m = None
    for m in re.finditer(r"""<next\s+n=["']?(\d+)["']?\s*(?:/>|>(.*?)</next>)""", text, re.S | re.I):
        pass
    if not m:
        return None
    body = m.group(2) or ""
    part = lambda k: re.sub(r"<[^>]*>", "", (re.search(rf"<{k}>(.*?)</{k}>", body, re.S | re.I) or [None, ""])[1]).strip()[:300]
    return {"n": int(m.group(1)), "task": part("task"), "guide": part("guide"), "model": part("model")}


def parse_control(text):
    """A reply's tags about the goals: {goals: [n] or None if absent, focus: n or None, pivots: [(n, new text)],
    next: a guided dialogue's next turn or None}."""
    out = {"goals": None, "focus": None, "pivots": [], "next": parse_next(text),
           # a Thema talk (deutsch.py, mode "thema"): the partner hands the floor over for the learner's talk, and later
           # says the follow-up questions are done
           "handover": bool(re.search(r"<handover\s*/?>", text, re.I)), "finished": bool(re.search(r"<finished\s*/?>", text, re.I))}
    for m in re.finditer(r"<goals>(.*?)</goals>", text, re.S | re.I):
        out["goals"] = [int(x) for x in re.findall(r"\d+", m.group(1))]
    for m in re.finditer(r"<focus>\s*(\d+)\s*</focus>", text, re.I):
        out["focus"] = int(m.group(1))
    for m in re.finditer(r"""<pivot\s+n=["']?(\d+)["']?\s*>(.*?)</pivot>""", text, re.S | re.I):
        if m.group(2).strip():
            out["pivots"].append((int(m.group(1)), m.group(2).strip()))
    return out


def strip_control(text):
    return CONTROL.sub("", text).strip()


def goal_lines(goals, marks=False):
    """The goals as the partner and the debrief read them, one numbered line each. (A check is written to the learner,
    who sees it too: "you" in it is them.)"""
    return "\n".join(f"{g['n']}. {g['text']} (what counts, as the learner is told: {g['check']})" + (" [optional]" if g.get("optional") else "") +
                     ((" [ticked live]" if g.get("done") else " [not ticked live]") if marks else "") for g in goals)


class STT:
    def __init__(self, hub):
        self.hub = hub
        self.proc = None
        self.state = "missing" if not os.path.exists(VENV_PY) else "idle"  # idle | starting | ready | error
        self.error = ""
        self.lock = threading.Lock()
        self.waiting = {}  # request id -> Queue for its reply
        # The worker hears one clip at a time, in the order sent. An early copy (a hands-free turn cut at a pause, mic.js
        # onPause) is only a head start, so it is never put ahead of another clip: sent only when the worker has nothing
        # to do, else held (one per page key) until it has; a later clip of the same page takes the place of one still
        # held. One already being heard is let finish: the worker can't be stopped mid-clip (a new one takes a second to
        # load). So a clip that comes meanwhile (the turn's whole clip, a drill take, "Say it again") can wait for the
        # rest of that one pass, which EARLY_MAX_SECS keeps to about half a second.
        self.busy = 0  # clips sent to the worker and not yet answered
        self.held = {}  # page key -> (request id, line): an early copy waiting for the worker to be free
        self.ready = threading.Event()
        self.setup_proc = None
        self.setup_log = []

    def status(self):
        if self.setup_proc and self.setup_proc.poll() is None:
            return {"state": "installing", "log": self.setup_log[-6:]}
        if not os.path.exists(VENV_PY):
            return {"state": "missing", "log": self.setup_log[-6:]}
        if self.state == "missing":  # set up since the server started (sh tools/setup_voice.sh)
            self.state = "idle"
        return {"state": self.state, "error": self.error}

    # -- setup ---------------------------------------------------------------

    def setup(self):
        with self.lock:
            if self.setup_proc and self.setup_proc.poll() is None:
                return
            self.setup_log = []
            self.setup_proc = subprocess.Popen(["sh", SETUP], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                               text=True, bufsize=1, start_new_session=True)
        threading.Thread(target=self._watch_setup, args=(self.setup_proc,), daemon=True).start()

    def _watch_setup(self, proc):
        for line in proc.stdout:
            line = line.rstrip()
            if not line:
                continue
            self.setup_log = (self.setup_log + [line])[-40:]
            if line.startswith("STEP "):
                self.hub.publish("voice.setup", {"step": line[5:]})
        code = proc.wait()
        if code == 0:
            self.state = "idle"
            self.start()
        self.hub.publish("voice.setup", {"done": True, "ok": code == 0, "log": self.setup_log[-6:]})

    # -- the worker ----------------------------------------------------------

    def start(self):
        with self.lock:
            if self.proc and self.proc.poll() is None or not os.path.exists(VENV_PY):
                return
            self.ready.clear()
            self.state = "starting"
            self.error = ""
            self.busy, self.held = 0, {}
            self.proc = subprocess.Popen([VENV_PY, WORKER], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.PIPE, text=True, bufsize=1, start_new_session=True,
                                         env={**os.environ, "PYTHONUNBUFFERED": "1", "HF_HUB_OFFLINE": "1"})
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
        threading.Thread(target=self._read_err, args=(self.proc,), daemon=True).start()

    def _read_err(self, proc):
        for line in proc.stderr:
            if "Error" in line or "error" in line:
                self.error = line.strip()[-300:]

    def _read(self, proc):
        for line in proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("ready"):
                self.state = "ready"
                self.ready.set()
                self.hub.publish("voice.stt", {"state": "ready"})
            elif "id" in msg:
                if msg["id"] in self.waiting:
                    self.waiting.pop(msg["id"]).put(msg)
                with self.lock:  # (answered, even one nobody waits for any more: the worker is free for the next)
                    if proc is self.proc:
                        self.busy = max(0, self.busy - 1)
                        if not self.busy and self.held:
                            try:
                                self._send(self.held.pop(next(iter(self.held)))[1])
                            except OSError:
                                pass  # (the worker is going: its end, below, tells everyone waiting, that clip's caller too)
        proc.wait()
        if proc is self.proc:
            self.state = "error"
            self.error = self.error or f"The speech recognizer stopped (exit code {proc.returncode})."
            with self.lock:
                self.busy, self.held = 0, {}  # (their callers hear of it below, with everyone waiting)
            self.ready.set()
            for q in list(self.waiting.values()):
                q.put({"error": self.error})
            self.waiting.clear()
            self.hub.publish("voice.stt", {"state": "error", "error": self.error})

    def _send(self, line):
        """One clip's request to the worker (under self.lock)."""
        self.proc.stdin.write(line)
        self.proc.stdin.flush()
        self.busy += 1

    def transcribe(self, pcm, lang="de", timeout=60, plain=False, context="", early=False, key=""):
        """(text, ms) of a clip. early: a hands-free turn's copy cut at a pause, heard ahead in case the turn ends there
        (held while the worker is busy, see self.held); key: the page's, whose later clip replaces its early one still
        held. An early copy so replaced gives (None, None)."""
        early = bool(early and key)
        if early and len(pcm) > 32000 * EARLY_MAX_SECS:  # (the page sends none so long: see EARLY_MAX_SECS)
            return None, None
        if not os.path.exists(VENV_PY):
            raise RuntimeError("Speech recognition isn't set up yet.")
        timeout = max(timeout, 30 + len(pcm) / 32000 / 2)  # a long talk takes Whisper longer
        self.start()
        if not self.ready.wait(timeout=120) or self.state != "ready":
            raise RuntimeError(self.error or "The speech recognizer didn't start.")
        fd, path = tempfile.mkstemp(suffix=".pcm", prefix="clip-")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(pcm)
            rid = uuid.uuid4().hex
            q = self.waiting[rid] = queue.Queue()
            line = json.dumps({"id": rid, "path": path, "lang": lang, "plain": plain, "context": context[:600]}) + "\n"
            with self.lock:
                if key in self.held:  # this page's early copy, still waiting: this clip is newer
                    old = self.held.pop(key)[0]
                    self.waiting.pop(old, queue.Queue()).put({"superseded": True})
                if early and self.busy:
                    self.held[key] = (rid, line)
                else:
                    self._send(line)
            try:
                msg = q.get(timeout=timeout)
            except queue.Empty:
                with self.lock:
                    if self.held.get(key, ("",))[0] == rid:
                        del self.held[key]
                self.waiting.pop(rid, None)
                raise RuntimeError("Speech recognition took too long.")
        finally:
            os.remove(path)
        if msg.get("superseded"):
            return None, None
        if msg.get("error"):
            raise RuntimeError(msg["error"])
        return msg.get("text", ""), msg.get("ms")

    def shutdown(self):
        for p in (self.proc, self.setup_proc):
            if p and p.poll() is None:
                try:
                    os.killpg(p.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass


class Talk:
    """One speaking session: its Claude process and its transcript."""

    def __init__(self, hub, sid, system, model, meta, opener=None):
        self.hub = hub
        self.id = sid
        self.meta = meta
        self.model = model
        self.system = system
        self.turns = []  # {who: "you"|"claude", text, ts}
        self.busy = False
        self.reply = []
        self.proc = None
        self.started = time.time()
        self.stderr_tail = []
        self.drop_timer = None  # set while the page may be reloading (voice/drop with soon)
        self.notes = []  # for the partner's next turn: a pivot that wasn't applied
        self.asked = {}  # a guided dialogue's beats: how many learner turns each has been the one asked for
        self.tracks = bool(meta.get("goals")) and isinstance(meta["goals"][0], dict)  # (a list of dicts: see deutsch.talk_prompt)
        if opener:
            self.turns.append({"who": "claude", "text": opener, "ts": time.time()})

    def _spawn(self):
        claude = shutil.which("claude")
        if not claude:
            raise RuntimeError("The `claude` CLI was not found on PATH.")
        cmd = [claude, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
               "--include-partial-messages", "--system-prompt", self.system, "--tools", "", "--strict-mcp-config",
               "--permission-mode", "dontAsk", "--effort", "low"]  # a conversation needs speed, not deliberation
        if self.model:
            cmd += ["--model", self.model]
        self.proc = subprocess.Popen(cmd, cwd=os.path.expanduser("~"), env={**os.environ, **ENV}, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, text=True, bufsize=1, start_new_session=True)
        threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()
        threading.Thread(target=self._read_err, args=(self.proc,), daemon=True).start()

    def warm(self):
        """Start the process ahead of the first turn, so the first reply doesn't wait for it."""
        if not self.proc:
            self._spawn()

    def say(self, text, note="", hidden=False, aid=None, mono=False, how=None):
        """A learner turn. `note` is app information for Claude only (a goal hint, a time warning). hidden: the app's
        own line (the cue to start talking), sent to Claude but not part of the transcript. aid: in a guided dialogue,
        the beat the turn answered and the help the learner had showing ({beat, help}), kept with the turn. mono: in a
        Thema talk, the learner's talk itself (all they said while they had the floor, as one turn): the follow-up
        questions come next."""
        if self.busy:
            raise RuntimeError("Claude is still answering.")
        if not self.proc or self.proc.poll() is not None:
            restarted = self.proc is not None
            self._spawn()
            if restarted and self.turns:  # the old process died: give the new one the conversation so far
                said = "\n".join(f"{'Learner' if t['who'] == 'you' else 'You'}: {t['text']}" for t in self.turns)
                note = (note + " " if note else "") + f"Your process restarted; continue this conversation, don't start over. So far:\n{said}"
                if self.tracks:
                    note += "\nThe goals as they stand now:\n" + goal_lines(self.meta["goals"])
        if not hidden and self.meta.get("next", {}).get("n"):  # (a guided dialogue: the app counts, the partner doesn't reliably)
            n = self.meta["next"]["n"]
            self.asked[n] = self.asked.get(n, 0) + 1
            beat = next((g for g in self.meta.get("goals") or [] if g["n"] == n), None)
            if self.asked[n] >= 2 and beat and not beat["done"]:
                self.notes.append(f"This is the learner's second turn at beat {n}. If it doesn't do beat {n} either, let it go "
                                  f"now: don't ask for it again; lead to the next open beat and give that one in <next>.")
        mono = mono and self.meta.get("phase") in ("intro", "monologue")
        if mono:
            self.meta["phase"] = "followup"
            k = self.meta.get("followups") or 3
            note = (note + " " if note else "") + (
                f"That was the learner's talk on the Thema, as one turn. React to it in one short, friendly sentence (no "
                f"verdict, no corrections), then ask your first follow-up question about what they said. Ask {k} follow-up "
                f"questions in all, one per turn, each building on their answers. After their answer to the last one, thank "
                f"them in one sentence, say that they can now submit the talk for their review, and add <finished/>.")
        if self.tracks:
            note = (note + " " if note else "") + self._goal_note()
        if not hidden:
            self.turns.append({"who": "you", "text": text, "ts": time.time(), **({"aid": aid} if aid else {}), **({"mono": True} if mono else {}),
                               **({"how": how} if how else {})})
        content = text if not note else f"{text}\n\n[app: {note}]"
        if len(self.turns) <= 2 and self.turns and self.turns[0]["who"] == "claude" and not hidden:
            content = f"[app: you opened the conversation with: {self.turns[0]['text']}]\n\n{content}"
        self.busy = True
        self.reply = []
        try:
            self.proc.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n")
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError):
            self.busy = False
            raise RuntimeError("Could not reach Claude. " + "".join(self.stderr_tail[-3:]))

    def _goal_note(self):
        """Where the goals stand, for the partner's next reply (it keeps its tags honest over a long conversation), and
        while a goal that isn't optional is open, that the scene stays open: said every turn, since a scene that feels
        finished is when the partner would say goodbye. (Not in an exam: its script ends it.)"""
        goals = self.meta["goals"]
        done = [g["n"] for g in goals if g["done"]]
        left = [g["n"] for g in goals if not g["done"]]
        notes, self.notes = self.notes, []
        if self.meta.get("mode") not in ("exam", "thema") and any(not g["done"] and not g.get("optional") and self.asked.get(g["n"], 0) < 2 for g in goals):
            notes.append("Don't close the scene or say goodbye yet.")
        return " ".join([f"Goals achieved so far: {','.join(map(str, done)) or 'none'}. Still open: {','.join(map(str, left)) or 'none'}.", *notes])

    def apply_control(self, text):
        """A finished reply's tags, applied to the live goals. Pivots first; a tick needs a learner turn to have happened
        and is never taken back; a goal pivoted in this same reply can't be ticked by it."""
        c = parse_control(text)
        goals = {g["n"]: g for g in self.meta["goals"]}
        fresh = set()
        for n, new in c["pivots"]:
            g = goals.get(n)
            if g and not g["done"] and not g.get("fixed") and self.meta.get("pivots_left", 0) > 0:
                g.update(text=re.sub(r"<[^>]*>", "", new).strip()[:140], check=DEFAULT_CHECK, pivoted=True)
                self.meta["pivots_left"] -= 1
                fresh.add(n)
            else:
                self.notes.append(f"Your pivot of goal {n} was not applied: that goal stands as it was.")
        if any(t["who"] == "you" for t in self.turns):
            for n in c["goals"] or ():
                if n in goals and n not in fresh:
                    goals[n]["done"] = True
        focus = c["focus"] if c["focus"] is not None else self.meta.get("focus")
        if focus not in goals or goals[focus]["done"]:
            focus = next((g["n"] for g in self.meta["goals"] if not g["done"]), None)
        self.meta["focus"] = focus
        if self.meta.get("phase") == "intro" and c["handover"]:
            self.meta["phase"] = "monologue"
        if self.meta.get("phase") == "followup" and c["finished"]:
            self.meta["phase"] = "finished"
        if "next" in self.meta:  # a guided dialogue: the learner's next turn as the partner wrote it, else the beat as authored
            nxt = c["next"]
            beats = self.meta.get("beats") or []
            # (the partner's word, checked: a beat that exists, whole; the end only once no beat is open but those let go)
            open_ = [g["n"] for g in self.meta["goals"] if not g["done"] and self.asked.get(g["n"], 0) < 2]
            if (nxt is None or (nxt["n"] and not (nxt["task"] and nxt["guide"] and nxt["model"]))
                    or nxt["n"] > len(beats) or (nxt["n"] == 0 and open_)):
                beats = self.meta.get("beats") or []
                focus = next((n for n in open_ if n), None) if (focus is None or self.asked.get(focus, 0) >= 2) else focus
                b = beats[focus - 1] if focus and focus <= len(beats) else None
                nxt = {"n": focus, "task": b["task"], "guide": b["guide"], "model": b["model"]} if b else {"n": 0, "task": "", "guide": "", "model": ""}
            self.meta["next"] = nxt

    def _read_err(self, proc):
        for line in proc.stderr:
            self.stderr_tail = (self.stderr_tail + [line])[-10:]

    def _read(self, proc):
        for line in proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            kind = msg.get("type")
            if kind == "stream_event":
                ev = msg.get("event", {})
                if ev.get("type") == "content_block_delta" and ev.get("delta", {}).get("type") == "text_delta":
                    t = ev["delta"].get("text", "")
                    self.reply.append(t)
                    self.hub.publish("voice.delta", {"session": self.id, "text": t})
            elif kind == "result":
                text = "".join(self.reply)
                if not text and msg.get("result"):
                    text = msg["result"]
                    self.hub.publish("voice.delta", {"session": self.id, "text": text})
                if self.tracks and not msg.get("is_error"):
                    self.apply_control(text)
                text = strip_control(text)  # (a failed reply's tags, half-written or not, don't count and aren't kept either)
                self.turns.append({"who": "claude", "text": text, "ts": time.time()})
                self.busy = False
                # (with the whole reply, tags about the goals left out: a page that came back from a reload mid-reply
                # may have missed deltas between its snapshot and its listener)
                self.hub.publish("voice.done", {"session": self.id, "isError": bool(msg.get("is_error")),
                                                "message": msg.get("result") if msg.get("is_error") else None, "text": text,
                                                **({"goals": self.meta["goals"], "focus": self.meta["focus"]} if self.tracks else {}),
                                                **({"next": self.meta["next"]} if "next" in self.meta else {}),
                                                **({"phase": self.meta["phase"]} if "phase" in self.meta else {})})
        proc.wait()
        if self.busy:
            self.busy = False
            self.hub.publish("voice.done", {"session": self.id, "isError": True,
                                            "message": "Claude exited: " + "".join(self.stderr_tail[-3:]).strip()})

    def close(self):
        if self.proc and self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
