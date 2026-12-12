"""Eszett's learners on this Mac: profiles, each with its own progress (deutsch.DeutschAPI per profile).

language/content/profiles.json lists them: [{id, name, dir, created}]. `dir` is the profile's progress folder, relative
to language/content (or absolute): the first profile keeps the original `progress/` folder, so nothing moved when
profiles came in; new ones get `profiles/<id>/`. A removed profile's folder goes to `profiles/.trash/`, never deleted.

The page names its profile in an X-Profile header on every /api/de request (each window remembers its own); without
one, the first profile answers. The course content, the speech recognizer (one Whisper worker) and the assistant
bridge are shared; the German teacher's conversation is per profile (thread "de:<id>"), and so is Teacher mode's
(thread "ag:<id>", agentic.py).
"""

import datetime as dt
import json
import os
import re
import secrets
import shutil
import tempfile
import threading
from pathlib import Path

from deutsch import DeutschAPI
from voice import STT
from tts import AzureTTS

NAME_MAX = 40


class Profiles:
    def __init__(self, root, hub, tutor_module=None):
        self.root = Path(root).resolve()
        self.hub = hub
        self.tutor_module = tutor_module
        # DEUTSCH_PROGRESS (trying the app without touching anyone's progress) moves the list and every profile under it.
        self.base = Path(os.environ["DEUTSCH_PROGRESS"]) if os.environ.get("DEUTSCH_PROGRESS") else self.root
        self.path = self.base / "profiles.json"
        self.lock = threading.RLock()
        self.stt = STT(hub)
        self.tts = AzureTTS(self.root.parent / ".tts-cache")  # the Azure voice and its clips: shared, not a learner's
        self.apis = {}  # profile id -> DeutschAPI
        self.chat_sessions = None  # the assistant's {thread: Claude session id} (server.py sets it): what the mind reads
        self.data = self._load()

    # -- the list ------------------------------------------------------------

    def _load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("profiles"):
                return data
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:  # never start over on top of a list we can't read
            raise RuntimeError(f"{self.path} can't be read ({e}). Fix or move it.")
        # First run with profiles: whoever used the app so far is the first profile, in the original folder.
        return {"profiles": [{"id": "me", "name": "Me", "dir": "progress", "created": dt.date.today().isoformat()}]}

    def _save(self):
        self.base.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.base, prefix=".profiles-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except BaseException:  # (a save that fails takes its temp file with it)
            Path(tmp).unlink(missing_ok=True)
            raise

    def _find(self, pid):
        p = next((p for p in self.data["profiles"] if p["id"] == pid), None)
        if p is None and pid:  # made by another Eszett server (the Mac app and ./run.sh can both run)
            self.data = self._load()
            p = next((p for p in self.data["profiles"] if p["id"] == pid), None)
        return p

    def _fresh(self):
        """Reread the list before changing it, so two servers don't write each other's changes away."""
        self.data = self._load()

    def _original(self):
        return next((p for p in self.data["profiles"] if p["dir"] == "progress"), None)

    def _dir(self, p):
        # An older DEUTSCH_PROGRESS folder holds the progress itself (state.json at its top): it's the first profile's.
        if p["dir"] == "progress" and self.base != self.root and (self.base / "state.json").exists() \
                and not (self.base / "progress").exists():
            return self.base
        return self.base / p["dir"]

    def listing(self):
        with self.lock:
            self._fresh()
            original = self._original() or self.data["profiles"][0]
            return {"profiles": [{**{k: p[k] for k in ("id", "name", "created")}, "original": p is original}
                                 for p in self.data["profiles"]], "default": original["id"]}

    @staticmethod
    def _name(name):
        name = re.sub(r"\s+", " ", str(name or "")).strip()
        if not name:
            raise ValueError("A profile needs a name.")
        return name[:NAME_MAX]

    def create(self, name):
        with self.lock:
            self._fresh()
            name = self._name(name)
            if any(p["name"].lower() == name.lower() for p in self.data["profiles"]):
                raise ValueError(f"There's already a profile called {name}.")
            pid = "p-" + secrets.token_hex(3)
            p = {"id": pid, "name": name, "dir": f"profiles/{pid}", "created": dt.date.today().isoformat()}
            self._dir(p).mkdir(parents=True, exist_ok=True)
            self.data["profiles"].append(p)
            self._save()
            return {"id": pid, "name": name, "created": p["created"]}

    def rename(self, pid, name):
        with self.lock:
            self._fresh()
            p = self._find(pid)
            if not p:
                raise LookupError("No such profile.")
            name = self._name(name)
            if any(q is not p and q["name"].lower() == name.lower() for q in self.data["profiles"]):
                raise ValueError(f"There's already a profile called {name}.")
            p["name"] = name
            self._save()
            return {"id": pid, "name": name}

    def delete(self, pid):
        """Remove a profile: its folder moves to profiles/.trash/ (recoverable). The last one can't be removed."""
        with self.lock:
            self._fresh()
            p = self._find(pid)
            if not p:
                raise LookupError("No such profile.")
            if p["dir"] == "progress":  # the original learner's folder never moves
                raise ValueError(f"{p['name']} is the original profile, so it can't be removed (you can rename it).")
            if len(self.data["profiles"]) == 1:
                raise ValueError("The last profile can't be removed.")
            api = self.apis.pop(pid, None)
            if api:
                with api.lock:  # (after a write in progress: the mind checks it under this lock before each file)
                    api.closed = True  # requests and jobs still running on it write nothing from now on
                api.shutdown(stt=False)
            src = self._dir(p)
            if src.exists():
                trash = self.base / "profiles" / ".trash"
                trash.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(trash / f"{pid}-{dt.datetime.now():%Y%m%d-%H%M%S}"))
            self.data["profiles"].remove(p)
            self.data.setdefault("removed", []).append({**p, "removed": dt.datetime.now().isoformat(timespec="seconds")})
            self._save()
            return self.listing()

    # -- each profile's API ----------------------------------------------------

    def api(self, pid=None):
        """The DeutschAPI of profile `pid` (the first profile when None). LookupError for an unknown id."""
        with self.lock:
            p = self._find(pid) if pid else (self._original() or self.data["profiles"][0])
            if not p:
                raise LookupError("This profile no longer exists. Pick another one.")
            api = self.apis.get(p["id"])
            if not api:
                api = self.apis[p["id"]] = DeutschAPI(self.root, self.hub, self.tutor_module, prog=self._dir(p), stt=self.stt,
                                                      profile=p, chat_sessions=lambda: self.chat_sessions() if self.chat_sessions else {})
            api.profile = p  # (renamed since)
            return api

    def for_thread(self, thread):
        """The assistant's profile for a German thread: "de" is the original learner's teacher (the conversation from
        before profiles), "de:<id>" another profile's. A removed profile's thread is a LookupError: never someone
        else's teacher. "pg:<id>:<session>" is the Playground teacher of that learner's session, "ag:<id>" their
        Teacher-mode teacher (the Coach)."""
        if thread and thread.startswith("pg:"):  # a Playground session's teacher: "pg:<profile>:<session>"
            _, pid, sid = (thread.split(":", 2) + ["", ""])[:3]
            return self.api(pid).playground.teacher(sid)
        if thread and thread.startswith("ag:"):  # Teacher mode's: "ag:<profile>"
            return self.api(thread.split(":", 1)[1] or None).agentic.coach()
        pid = thread.split(":", 1)[1] if thread and ":" in thread else None
        return self.api(pid)

    def chat_left(self, thread, session):
        """A German conversation paused (assistant.py: left, idle, or the app closing): its learner's mind learns from
        it. A Playground teacher's chat is learnt from with its session instead; Teacher mode's as the tutor's (its
        Coach leaves its private plan out)."""
        if not thread or thread.startswith("pg:"):
            return
        try:
            api = self.api(thread.split(":", 1)[1] or None) if thread.startswith("ag:") else self.for_thread(thread)
        except LookupError:
            return
        if thread.startswith("ag:"):
            api.agentic.chat_left(thread, session)
        else:
            api.chat_left(thread, session)

    def shutdown(self):
        self.stt.shutdown()
        for api in self.apis.values():
            api.shutdown(stt=False)
