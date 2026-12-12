"""Bridge to a headless Claude Code process (stream-json in/out): the app's assistant.

The system prompt and the per-turn context come from the thread's profile (language/app/profiles.py): each user
turn starts with an <app-context> block describing the page the learner is on, split into named sections. Only
sections that changed since the last turn are sent; an unchanged screen sends a one-line marker instead of the
context again.

Conversations are threads: "de" (the original learner's German teacher), "de:<profile>" (another learner's) and
"pg:<profile>:<session>" (a Playground session's teacher), so going back to a page finds its own conversation; "main"
is the server's starting thread, with no teacher of its own (server.py). One Claude process runs at a time, for the
current thread; switching threads ends it and resumes the other thread's session (--resume).
Each thread's session id and what it last saw are kept in a JSON file, so threads outlive restarts.

A profile may want to know when a conversation pauses (left for another thread, idle IDLE_LEFT seconds after its last
answer, or the app closing): it then defines chat_left(thread, session_id) (Eszett learns from the new turns).

Optional profile hooks (each looked up with getattr, so a profile without them is untouched; Teacher mode's Coach,
language/app/agentic.py, has them all):
  on_turn(thread, role, text, origin[, receipts])
                                        a user message was written to the process ("user"), or a reply ended
                                        ("assistant", with its whole text): the Coach keeps its conversation's log.
                                        receipts: what an app message submitted (page["receipts"], receipts_of), only
                                        when it has some
  on_turn_lost(thread)                  the message on_turn("user") told of never reached Claude (the turn ended in an
                                        error, the process exited, the watch or Stop ended it before any answer came):
                                        what the message moved can be put back, so the next one carries it again
  on_resent(thread)                     the same message went again by itself (RESEND_LOST, below), without on_turn
  on_compacted(thread, session_id)      the conversation was compacted (by /compact or by itself)
  RESEND_LOST = True                    a message whose session Claude Code no longer has goes again at once, in a new
                                        session, instead of ending in an error for the learner to retry
  WANTS_SESSION = True                  context_block gets session=<the thread's session id or None>
  epoch()                               a profile whose conversation can be reset elsewhere (another window, the
                                        other server): a change forgets the thread's session, and a page's session is
                                        resumed only with the epoch it was started under (assistant.init says it); a
                                        reply from a process started before the change isn't logged (on_turn). It may
                                        raise when it can't tell: not knowing isn't a reset
Thread "ag:<profile>" is Teacher mode's one endless conversation.
"""

import json
import re
import os
import tempfile
import shutil
import signal
import subprocess
import threading
import time

# A Claude Code session id, as the page hands one back: a UUID. Anything else (a "--settings=..." passed as one) is ignored.
SESSION_ID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")
# A tool result the CLI made itself (no such tool, a bad input, a cancel), wrapped in its own markup: "<\tool_use_error>…"
# (some builds write it without the backslash).
TOOL_USE_ERROR = re.compile(r"<\\?tool_use_error>")

TOOLS = "Read,Grep,Glob,WebSearch,WebFetch"
# Web pages it may open without asking: Claude's and the API's docs. Any other URL is refused
# (a headless process has no one to ask), so web search results are read from their summaries.
DOCS = ("code.claude.com", "docs.claude.com", "platform.claude.com", "docs.anthropic.com", "www.anthropic.com")
WEB = ["WebSearch"] + [f"WebFetch(domain:{d})" for d in DOCS]
# Read, Grep and Glob are allowed under the course content and the learner's progress only (the profile's
# tutor.read_rules(): a Read rule covers Grep and Glob);
# a bare "Read" would let dontAsk approve reading any file on the disk.


# An app message's receipts (Tandem: what the learner submitted, drawn on their side of the chat), as the page sends
# them: at most 8, each a few short fields. Anything else is left out; they are shown, never sent to Claude.
RECEIPT_TEXT = {"kind": 24, "title": 120, "what": 80, "result": 120, "href": 200}


def receipts_of(v):
    out = []
    for r in v[:8] if isinstance(v, list) else []:
        if not isinstance(r, dict):
            continue
        x = {k: " ".join(r[k].split())[:n] for k, n in RECEIPT_TEXT.items() if isinstance(r.get(k), str)}
        if not x.get("title") and not x.get("what"):
            continue
        if not str(x.get("href") or "").startswith("#/"):  # (an address inside the app, nothing else)
            x.pop("href", None)
        for k in ("score", "secs"):
            if isinstance(r.get(k), (int, float)) and not isinstance(r.get(k), bool) and 0 <= r[k] <= (1 if k == "score" else 86400):
                x[k] = r[k]
        out.append(x)
    return out


IDLE_LEFT = 15 * 60  # a conversation with no new message this long after its last answer counts as paused
# While Claude Code compacts the conversation (its status "compacting", by itself or by /compact) it may say nothing for a
# long while: the watch allows this much silence then, instead of the profile's IDLE_LIMIT.
COMPACT_LIMIT = 20 * 60

# What a thread remembers between switches and restarts.
THREAD_STATE = {"session_id": None, "hashes": {}, "prev_timed": False, "roleplay": None, "roleplay_count": 0, "epoch": None}
_UNKNOWN = object()  # (a profile's epoch() that couldn't tell)


class Assistant:
    def __init__(self, hub, base, state_path=None, profiles=None):
        self.hub = hub
        self.base = base  # the profile of a thread no hub claims ("main")
        # Threads of another hub ("de", "de:…") have their own tutor: prompt, readable folder, context.
        self.profiles = profiles or {}
        self.proc = None
        self.lock = threading.Lock()
        self.model = None
        self.busy = False
        self.stderr_tail = []
        self.streamed_messages = set()
        self.tool_names = {}  # tool_use id -> name, until its result (Tandem's tools' results go into the events)
        self.prompt = None  # the system prompt the running process was started with
        self.seen_init = False  # whether the running process has started its session
        self.claude = shutil.which("claude")
        self.state_path = state_path
        self.threads = self._load()  # thread -> THREAD_STATE
        self.thread = None
        self.idle = None  # the timer that tells the profile a conversation paused (_left)
        self.last_output = 0.0  # when the process last said anything (_watch)
        self.turn = 0  # counts the turns, so a watch on an earlier one lets go
        self.reply = None  # the text of the reply being written, for on_turn (None while a compaction runs)
        self.proc_epoch = None  # the thread's epoch when the running process started (a reset since: its reply isn't logged)
        self.finishing = None  # the turn whose result is in (its hooks run): nothing left to stop
        # The message of the turn running now, while nothing of Claude's answer has come ((turn, text, page, origin,
        # receipts), or None): a turn that ends before any answer never reached Claude (on_turn_lost), and a lost
        # session's message can go again (RESEND_LOST).
        self.asking = None
        self.compacting = False  # Claude Code said it is compacting (status "compacting"), until its boundary
        self._enter("main")

    @property
    def learn(self):
        """The current thread's profile: "de" or "de:<learner>" is the German teacher for that learner, "pg:…" a
        Playground session's teacher (language/app/profiles.py); any other thread gets the base."""
        hub = self.profiles.get((self.thread or "").split(":")[0])
        if hub is None:
            return self.base
        return hub.for_thread(self.thread) if hasattr(hub, "for_thread") else hub

    # -- threads -----------------------------------------------------------

    def _load(self):
        try:
            with open(self.state_path) as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (TypeError, OSError, ValueError):
            return {}

    def _store(self):
        """Save the current thread's state, then the whole file (atomically)."""
        self.threads[self.thread] = {k: getattr(self, k) for k in THREAD_STATE}
        if not self.state_path:
            return
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(self.state_path), prefix=".assistant-")
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(self.threads, f)
            os.replace(tmp, self.state_path)
        except BaseException:  # (a save that fails takes its temp file with it)
            os.unlink(tmp)
            raise

    def _enter(self, thread):
        state = {**THREAD_STATE, **self.threads.get(thread, {})}
        for k in THREAD_STATE:
            setattr(self, k, state[k] if not isinstance(state[k], dict) else dict(state[k]))
        self.thread = thread

    def _switch(self, thread):
        """Make `thread` current (lock held). Its process starts on the next send."""
        thread = thread or "main"
        if thread == self.thread:
            return
        if self.busy:
            raise RuntimeError("The assistant is still answering in another conversation.")
        self._left(self.thread, self.session_id)
        self._store()
        self._kill()
        self.streamed_messages.clear()
        self._enter(thread)

    def drop_thread(self, thread):
        """Forget a thread (its profile or Playground session was deleted); if it was current, go back to main."""
        with self.lock:
            stopped = self.thread == thread and self.busy
            if self.thread == thread:
                self._kill()
                self.busy = False
                self.asking = None
                self.streamed_messages.clear()
                self._enter("main")
            self.threads.pop(thread, None)
            self._store()
        if stopped:  # its reply was cut off: the page must stop waiting for it
            self.hub.publish("assistant.done", {"stopped": True, "thread": thread})

    def sessions(self):
        with self.lock:
            out = {k: v.get("session_id") for k, v in self.threads.items()}
            out[self.thread] = self.session_id
            return out

    def _publish(self, kind, data):
        self.hub.publish(kind, {**data, "thread": self.thread})

    # -- process lifecycle -------------------------------------------------

    def _spawn(self, resume=False):
        if not self.claude:
            raise RuntimeError("The `claude` CLI was not found on PATH. Install Claude Code and run `claude` once to log in.")
        self.prompt = self.learn.system_prompt()
        cmd = [
            self.claude, "-p",
            "--input-format", "stream-json",
            "--output-format", "stream-json",
            "--verbose",
            "--include-partial-messages",
            "--append-system-prompt", self.prompt,
            # The prompt carries today's date and the learner's state (level, progress, the mind brief): render it
            # afresh on every request and resume (Claude Code's default snapshot would replay a conversation's first prompt as-is).
            "--system-prompt-snapshot", "off",
            "--tools", TOOLS + getattr(self.learn.tutor, "EXTRA_TOOLS", ""),
            "--allowedTools", ",".join(self.learn.tutor.read_rules() + WEB),
            "--permission-mode", "dontAsk",  # refuse the rest, whatever the user's own default mode
            "--strict-mcp-config",
            *getattr(self.learn.tutor, "CLI_ARGS", ()),
        ]
        # What its Read rules cover but it may not read (Teacher mode's private plan): a deny wins over an allow.
        deny = getattr(self.learn.tutor, "deny_rules", None)
        if deny and deny():
            cmd += ["--disallowedTools", ",".join(deny())]
        if self.model:
            cmd += ["--model", self.model]
        if resume and self.session_id:
            cmd += ["--resume", self.session_id]
        self.stderr_tail = []
        self.seen_init = False
        self.proc_epoch = self.epoch
        proc = subprocess.Popen(
            cmd, cwd=getattr(self.learn, "cwd", None) or str(self.learn.root), env={**os.environ, **self.learn.tutor.ENV},
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, bufsize=1, start_new_session=True,
        )
        self.proc = proc
        threading.Thread(target=self._read_stdout, args=(proc,), daemon=True).start()
        threading.Thread(target=self._read_stderr, args=(proc,), daemon=True).start()

    def _alive(self):
        return self.proc is not None and self.proc.poll() is None

    def _ready(self):
        """Make sure a process runs, started with today's system prompt (lock held, not busy): a process left
        running since yesterday, or since the learner's state changed the prompt, is restarted on the same session."""
        if self._alive() and self.learn.system_prompt() != self.prompt:
            self._kill()
        if not self._alive():
            self._spawn(resume=bool(self.session_id))

    def _forget_lost_session(self, said):
        """Claude Code no longer has the session it was asked to resume (it cleans old transcripts up): forget it,
        so the next message starts a new conversation with the whole page (lock held). True if it was forgotten."""
        if self.seen_init or not self.session_id or "No conversation found" not in said:
            return False
        self.session_id = None
        self.hashes = {}
        self._store()
        return True

    @staticmethod
    def _epoch_of(learn):
        """learn's epoch() (see the module docstring): None for a profile without one, _UNKNOWN when it can't tell."""
        ep = getattr(learn, "epoch", None)
        if not callable(ep):
            return None
        try:
            return ep()
        except Exception:
            return _UNKNOWN

    def _reset_elsewhere(self):
        """The thread's conversation was reset since this server last used it (lock held): its profile's epoch() moved
        on (another window's Reset, or the other server's). Forget the session, so neither this server nor a page that
        still holds the old one resumes what the learner asked to wipe. True if it was forgotten. (An epoch that can't be
        read, a damaged store, forgets nothing.)"""
        cur = self._epoch_of(self.learn)
        if cur is _UNKNOWN or cur == self.epoch:
            return False
        self._kill()
        self.session_id = None
        self.hashes = {}
        self.epoch = cur
        self._store()
        return True

    def _kill(self):
        proc, self.proc = self.proc, None
        if proc and proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass

    def reset(self, model=None, thread=None):
        """Start a new conversation in `thread` (the current one by default)."""
        with self.lock:
            self._switch(thread or self.thread)
            self._left(self.thread, self.session_id)  # the conversation it ends paused for good
            self._kill()
            self.model = model or None
            self.busy = False
            self.asking = None
            self.streamed_messages.clear()
            for k, v in THREAD_STATE.items():
                setattr(self, k, dict(v) if isinstance(v, dict) else v)
            self._store()
        self._publish("assistant.reset", {"model": self.model})

    def stop(self):
        """Abort the current turn. The conversation is kept via --resume. (A turn whose result is in has ended: its
        process is kept, and its own done follows.)"""
        with self.lock:
            if not self.busy or self.finishing == self.turn:
                return
            self._kill()
            self.busy = False
            lost = self._unanswered(self.turn)
        self._lost_turn(lost)
        self._publish("assistant.done", {"stopped": True})

    def shutdown(self):
        self._kill()
        if self.idle:
            self.idle.cancel()
        self._left(self.thread, self.session_id, wait=True)

    def _left(self, thread, session, wait=False):
        """Tell the thread's profile its conversation paused, if it wants to know. On a thread of its own (it may take the
        profile's locks, and this runs with the assistant's lock held), unless the app is closing."""
        hub = self.profiles.get((thread or "").split(":")[0])
        if not session or not hasattr(hub, "chat_left"):
            return

        def run():
            try:
                hub.chat_left(thread, session)
            except Exception as exc:  # never in the way of the conversation
                print("[assistant] chat_left failed:", exc)
        if wait:
            run()
        else:
            threading.Thread(target=run, daemon=True).start()

    # -- sending -----------------------------------------------------------

    def _adopt(self, session, epoch, stale):
        """The page's session for the thread, when this server has none on record (lock held): only a session id (never
        a flag for the CLI), and only one started under the thread's epoch as it is now (the page has it from
        assistant.init): a window that missed a reset never brings the wiped conversation back."""
        if session and not stale and not self.session_id and SESSION_ID.fullmatch(str(session)) and (epoch or None) == self.epoch:
            self.session_id = session

    def send(self, text, page, model=None, thread=None, session=None, origin=None, epoch=None):
        """page: {"context": {section: value}, "label": str, "timed": bool, "roleplay": mode or None,
        "roleplayStart": bool}, from the page the learner is on. thread: whose conversation.
        session: the session the browser last saw for it, resumed if this server has none on record (epoch: the one it
        was started under, _adopt).
        origin: "app" for a message the app sends itself (a rejected card or block to fix)."""
        page = page or {}
        receipts = receipts_of(page.get("receipts")) if origin else []  # (only the app's own messages submit something)
        with self.lock:
            if self.busy:
                raise RuntimeError("The assistant is still answering.")
            self._switch(thread)
            stale = self._reset_elsewhere()  # (then the page's session is the wiped one too)
            if self.idle:  # a new message: the conversation isn't idle (its answer starts the clock again)
                self.idle.cancel()
            self._adopt(session, epoch, stale)
            if model is not None and (model or None) != self.model:
                # Switching models keeps the conversation by resuming it.
                self.model = model or None
                self._kill()
            block, kind, sent, gone = self._write(text, page, origin, receipts)
            learn, thread = self.learn, self.thread
        # (after the lock: the hook takes the profile's locks, and a profile's lock is never held while waiting for this one)
        self._hook(learn, "on_turn", thread, "user", text, origin, *((receipts,) if receipts else ()))
        self._publish("assistant.user", {"text": text, "origin": origin, "context": sent, "gone": gone, "kind": kind,
                                            "contextBlock": block, "roleplay": self.roleplay, **({"receipts": receipts} if receipts else {})})

    def _write(self, text, page, origin, receipts):
        """One message to the process (lock held, not busy): started when it isn't, the page's context put together, the
        line written. -> (block, kind, sent, gone). RuntimeError when the process can't be reached (nothing moved)."""
        self._ready()
        before = (self.hashes, self.prev_timed, self.roleplay, self.roleplay_count)
        block, kind, sent, gone = self._context(page)
        # Text starting with "/" is the learner's, never a Claude Code command (tutor.as_text adds a space).
        content = f"{block}\n\n{text}" if block else self.learn.tutor.as_text(text)
        self.busy = True
        self.turn += 1
        self.last_output = time.monotonic()
        self.compacting = False
        limit = getattr(self.learn.tutor, "IDLE_LIMIT", 0)  # (a profile's choice: Eszett's tutor sets it)
        if limit:
            threading.Thread(target=self._watch, args=(self.proc, self.turn, limit), daemon=True).start()
        line = json.dumps({"type": "user", "message": {"role": "user", "content": content}})
        try:
            self.proc.stdin.write(line + "\n")
            self.proc.stdin.flush()
        except (BrokenPipeError, OSError):
            self.busy = False
            # It never got this message: the next one must send what this one would have.
            self.hashes, self.prev_timed, self.roleplay, self.roleplay_count = before
            raise RuntimeError("Could not reach the Claude process. " + "".join(self.stderr_tail[-5:]))
        self.reply = []
        self.asking = (self.turn, text, page, origin, receipts)
        return block, kind, sent, gone

    def _unanswered(self, turn=None):
        """The message of the turn that ends now, when nothing of Claude's answer came for it (lock held), and forget it:
        (thread, profile, message) or None. turn: only that turn's."""
        a, self.asking = self.asking, None
        if not a or (turn is not None and a[0] != turn):
            return None
        return self.thread, self.learn, a

    def _lost_turn(self, lost):
        """A turn ended before Claude answered anything (_unanswered's lost, or None): the profile hears that its message
        never reached the teacher (on_turn_lost), so what that message moved (Tandem: what the teacher has seen, the
        catch-up after time away) is put back and goes with the next message. Outside the lock."""
        if lost:
            self._hook(lost[1], "on_turn_lost", lost[0])

    def _resend(self, lost):
        """A message whose session Claude Code no longer has (it cleans old transcripts up) goes again at once in a new
        session, with the whole page (and Tandem's recap of the conversation so far), when its profile asks for it
        (RESEND_LOST): the learner sees the answer, not an error to retry. Once. Outside the lock (its hooks take the
        profile's locks). -> whether it went."""
        if not lost or not getattr(lost[1], "RESEND_LOST", False):
            return False
        thread, learn, (_, text, page, origin, receipts) = lost
        with self.lock:
            if self.busy or self.thread != thread or self.session_id:
                return False
            self._kill()  # (a process that answered with the error may still be running: the new session is a new process)
            try:
                self._write(text, page, origin, receipts)
            except RuntimeError:
                return False
            self.asking = None  # (once: a second lost session is the learner's to retry)
        self._hook(learn, "on_resent", thread)
        return True

    def compact(self, thread=None, session=None, epoch=None):
        """Summarise the conversation so far (Claude Code's /compact), freeing context; same session."""
        with self.lock:
            if self.busy:
                raise RuntimeError("The assistant is still answering.")
            self._switch(thread)
            stale = self._reset_elsewhere()
            self._adopt(session, epoch, stale)
            if not self.session_id:
                raise RuntimeError("There's nothing to compact yet.")
            self._ready()
            self.busy = True
            self.turn += 1  # (a compaction may be silent for long: not watched)
            self.reply = None  # (its result is the summary, not a reply)
            self.asking = None
            self.hashes = {}  # the summary drops the page details: the next message sends them all again
            try:
                # The tutor's /compact, with its instructions: keep an open item's key, hints and fix out of the summary.
                self.proc.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": self.learn.tutor.COMPACT}}) + "\n")
                self.proc.stdin.flush()
            except (BrokenPipeError, OSError):
                self.busy = False
                raise RuntimeError("Could not reach the Claude process. " + "".join(self.stderr_tail[-5:]))
        self._publish("assistant.compact_start", {})

    def _watch(self, proc, turn, limit):
        """A turn with no output for `limit` seconds is over: a hung process would otherwise say "Thinking…" for good."""
        while True:
            time.sleep(min(5, limit))
            with self.lock:
                if proc is not self.proc or turn != self.turn or not self.busy:
                    return
                # (Claude Code compacting the conversation by itself, inside this turn, may be silent for long)
                quiet = max(limit, COMPACT_LIMIT) if self.compacting else limit
                if time.monotonic() - self.last_output < quiet:
                    continue
                self._kill()
                self.busy = False
                self.hashes = {}  # whether it took the message is unknown: the next one sends the whole page again
                self._store()
                lost = self._unanswered(turn)
            self._lost_turn(lost)
            self._publish("assistant.error", {"message": f"No answer for {quiet // 60} minutes, so this reply was stopped. Your conversation is safe."})
            self._publish("assistant.done", {"stopped": True, "timedOut": True})
            return

    @staticmethod
    def _hook(learn, name, *args):
        """An optional profile hook (see the module docstring): never in the way of the conversation."""
        fn = getattr(learn, name, None)
        if not fn:
            return
        try:
            fn(*args)
        except Exception as exc:
            print(f"[assistant] {name} failed:", exc)

    def _context(self, page):
        timed = bool(page.get("timed"))
        mode = "still" if timed and self.prev_timed else "on" if timed else "off" if self.prev_timed else ""
        rp = page.get("roleplay") if page.get("roleplay") in self.learn.roleplays else None
        start = bool(rp) and (bool(page.get("roleplayStart")) or rp != self.roleplay)
        self.roleplay_count = 1 if start else self.roleplay_count + 1 if rp else 0
        rp_line = self.learn.roleplay_line(rp, self.roleplay, self.roleplay_count, start)
        # (a profile that asks for it is told whether the thread has a session: Teacher mode recaps a lost one)
        extra = {"session": self.session_id} if getattr(self.learn, "WANTS_SESSION", False) else {}
        block, kind, sent, gone, hashes = self.learn.context_block(
            page.get("context"), page.get("label") or "", mode, self.hashes, rp_line, **extra)
        if hashes is not None:
            self.hashes = hashes
        self.prev_timed = timed
        self.roleplay = rp
        return block, kind, sent, gone

    # -- reading -----------------------------------------------------------

    def _read_stderr(self, proc):
        for line in proc.stderr:
            if proc is self.proc:  # not a stopped process's last words in the next one's error
                self.stderr_tail = (self.stderr_tail + [line])[-20:]

    def _read_stdout(self, proc):
        for line in proc.stdout:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if proc is not self.proc:
                continue  # a process ended by a thread switch
            self.last_output = time.monotonic()
            try:
                self._handle(msg)
            except Exception as exc:  # never let one odd event kill the reader
                print("[assistant] failed to handle event:", exc)
        proc.wait()
        with self.lock:
            if proc is not self.proc:
                return
            # Exited on its own (crash, auth failure, a session it can't resume, ...).
            was_busy = self.busy
            self.busy = False
            self.proc = None
            detail = "".join(self.stderr_tail[-8:]).strip() or f"exit code {proc.returncode}"
            lost = self._forget_lost_session(detail)
            if was_busy and not lost:
                self.hashes = {}  # whether it took the message is unknown: the next one sends the whole page again
                self._store()
            unanswered = self._unanswered() if was_busy else None
        self._lost_turn(unanswered)
        if lost and self._resend(unanswered):  # (a new session took the message: its answer comes as usual)
            return
        if lost:
            self._publish("assistant.init", {"model": None, "session": None})
        if was_busy:
            self._publish("assistant.error", {"message": "Claude Code no longer has this conversation (old ones are cleaned up), "
                                                          "so the next message starts a new one." if lost else
                                                          "Claude exited unexpectedly: " + detail})
            self._publish("assistant.done", {"stopped": True})

    def _handle(self, msg):
        kind = msg.get("type")
        if kind == "stream_event":
            # (Claude is answering: the message reached it. A whole "assistant" message without a stream is Claude Code's
            # own, an API error's text, which isn't an answer)
            self.asking = None
        if kind == "system" and msg.get("subtype") == "status":
            was, self.compacting = self.compacting, msg.get("status") == "compacting"
            if was != self.compacting:  # (by itself, inside a reply: the chat says so while it waits, a summary takes a while)
                self._publish("assistant.compacting", {"on": self.compacting})
        if kind == "system" and msg.get("subtype") == "compact_boundary":
            self.compacting = False
            meta = msg.get("compact_metadata") or {}
            self.hashes = {}  # compacted (on its own, too): the summary drops the page, so the next message sends it all
            with self.lock:  # (kept at once: an app closed before this reply ends starts again knowing it)
                self._store()
            self._publish("assistant.compacted", {"before": meta.get("pre_tokens"), "after": meta.get("post_tokens")})
            learn, thread, session = self.learn, self.thread, self.session_id
            if getattr(learn, "on_compacted", None):  # (on a thread of its own: it may take the profile's locks)
                threading.Thread(target=self._hook, args=(learn, "on_compacted", thread, session), daemon=True).start()
        elif kind == "system" and msg.get("subtype") == "init":
            self.seen_init = True
            self.session_id = msg.get("session_id") or self.session_id
            tools = msg.get("tools")
            # Tandem's teacher acts only through its own tools: a process whose tools didn't load (its MCP server's list
            # failed) would talk on without them, for as long as it runs. Say so, and start it again on the next send.
            toolless = (str(self.thread).startswith("ag:") and isinstance(tools, list)
                        and not any(str(n).startswith("mcp__tandem__") for n in tools))
            with self.lock:
                self._store()
                if toolless:
                    self.prompt = None  # (_ready restarts a process whose prompt isn't today's)
            self._publish("assistant.init", {"model": msg.get("model"), "session": self.session_id, "epoch": self.epoch})
            if toolless:
                self._publish("assistant.error", {"message": "Your teacher's tools didn't load, so it can talk but can't "
                                                             "open pages or give cards. Your next message starts it again."})
        elif kind == "stream_event":
            ev = msg.get("event", {})
            etype = ev.get("type")
            if etype == "message_start":
                self.streamed_messages.add(ev.get("message", {}).get("id"))
            elif etype == "content_block_start":
                block = ev.get("content_block", {})
                if block.get("type") == "text":
                    self._publish("assistant.text_start", {})
                elif block.get("type") == "thinking":
                    self._publish("assistant.thinking", {})
                elif block.get("type") == "tool_use":
                    # (a tool's call takes shape: its name is known before its input is written, which for a
                    # card is most of the wait, so the page can say what is being made from the start)
                    self._publish("assistant.tool_start", {"id": block.get("id"), "name": block.get("name")})
            elif etype == "content_block_delta":
                delta = ev.get("delta", {})
                if delta.get("type") == "text_delta":
                    self._publish("assistant.text_delta", {"text": delta.get("text", "")})
        elif kind == "assistant":
            message = msg.get("message", {})
            streamed = message.get("id") in self.streamed_messages
            for block in message.get("content", []):
                btype = block.get("type")
                if btype == "tool_use":
                    self.tool_names[block.get("id")] = block.get("name")
                    self._publish("assistant.tool", {"id": block.get("id"), "name": block.get("name"), "input": block.get("input")})
                if btype == "text" and self.reply is not None:
                    self.reply.append(block.get("text", ""))
                if btype == "text" and not streamed:
                    # No partial deltas (e.g. synthetic error messages): send whole text.
                    self._publish("assistant.text_start", {})
                    self._publish("assistant.text_delta", {"text": block.get("text", "")})
        elif kind == "user":
            for block in msg.get("message", {}).get("content", []) or []:
                if isinstance(block, dict) and block.get("type") == "tool_result":
                    ev = {"id": block.get("tool_use_id"), "isError": bool(block.get("is_error"))}
                    # (Tandem's own tools: their one-line result is what the chat shows in their place; other tools'
                    # results, a file read, stay out of the events)
                    name = str(self.tool_names.pop(block.get("tool_use_id"), ""))
                    if name.startswith("mcp__tandem__"):
                        c = block.get("content")
                        t = (c if isinstance(c, str) else " ".join(x.get("text", "") for x in c or [] if isinstance(x, dict))).strip()
                        if TOOL_USE_ERROR.match(t):  # the CLI's own error (markup and the tool's inner name), not the app's line
                            t = ""
                        ev["text"] = t[:600]
                        # (the reply that is logged keeps what the teacher did, in order with its words: the recap of a
                        # lost session and "Earlier messages" would otherwise show only the words)
                        if self.reply is not None:
                            short = name[len("mcp__tandem__"):]
                            # (the profile may leave out what a result adds after the card's name: Coach.mark_text)
                            keep = getattr(self.learn, "mark_text", None)
                            m = (keep(short, t) if keep and not ev["isError"] else t)
                            self.reply.append(f"[{short}{' refused' if ev['isError'] else ''}"
                                              f"{': ' + ' '.join(m.split())[:160] if m else ''}]")
                    self._publish("assistant.tool_result", ev)
        elif kind == "result":
            # Busy until done is out: a send let in earlier would switch the thread, and this turn's log line and done
            # event would go to the other conversation (so what follows uses the turn's own thread and profile).
            self.streamed_messages.clear()
            payload = {
                "isError": bool(msg.get("is_error")),
                "durationMs": msg.get("duration_ms"),
                "cost": msg.get("total_cost_usd"),
            }
            if msg.get("is_error"):
                payload["message"] = msg.get("result") or "; ".join(msg.get("errors") or []) or "Claude returned an error."
            with self.lock:
                thread, learn, turn, spawned = self.thread, self.learn, self.turn, self.proc_epoch
                reply, self.reply = self.reply, None
                self.finishing = turn
                full = getattr(learn.tutor, "FULL_RESULT", False)
                lost = self._forget_lost_session(payload.get("message") or "")
                unanswered = self._unanswered(turn) if msg.get("is_error") else None
                self.asking = None
                self.compacting = False
                self._store()
                if self.idle:
                    self.idle.cancel()
                self.idle = threading.Timer(IDLE_LEFT, self._left, (thread, self.session_id))
                self.idle.daemon = True
                self.idle.start()
            if full and not msg.get("is_error"):
                payload["text"] = msg.get("result")
            self._lost_turn(unanswered)
            if lost and unanswered and getattr(learn, "RESEND_LOST", False):
                with self.lock:
                    if self.turn == turn:
                        self.busy = False  # (free for the message to go again in a new session)
                if self._resend(unanswered):
                    return
            if lost:
                self.hub.publish("assistant.init", {"model": None, "session": None, "thread": thread})
                payload["message"] = "Claude Code no longer has this conversation (old ones are cleaned up), so the next message starts a new one."
            # (a reply from a process started before a reset, the other server's: what it said and did belongs to the
            # wiped conversation, never to the new one's log)
            cur = self._epoch_of(learn)
            if reply is not None and not msg.get("is_error") and (cur is _UNKNOWN or cur == spawned):
                # (the reply's whole text: every text block of the turn)
                self._hook(learn, "on_turn", thread, "assistant", "\n\n".join(t for t in reply if t) or msg.get("result") or "", None)
            with self.lock:
                if self.turn == turn:  # (a Stop meanwhile ended this turn, and a send may have started the next)
                    self.busy = False
            self.hub.publish("assistant.done", {**payload, "thread": thread})
