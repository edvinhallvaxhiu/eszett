"""Eszett: a local German course (Python stdlib only).

  python3 app/server.py [--port 8766] [--workspace notebooks] [--no-browser]

Serves the single-page app (static/, and language/static under /language/), the German course and each learner's
progress (language/app, under /api/de/) and the assistant (assistant.py). `--app language` is still accepted (the
Mac app passes it); it is the only app.
"""

import argparse
import errno
import hashlib
import hmac
import json
import mimetypes
import os
import queue
import re
import secrets
import signal
import sys
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# Eszett's own code lives in language/ (its server modules in language/app).
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "language", "app"))
from assistant import Assistant  # noqa: E402
from profiles import Profiles  # noqa: E402
from deutsch import sweep_settings  # noqa: E402
import tutor_base  # noqa: E402  (language/app: what the German tutor's Claude Code runs with)
import videos  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC = os.path.join(ROOT, "static")
LANGUAGE_STATIC = os.path.join(ROOT, "language", "static")  # served under /language/
# The longest clip the microphone sends to Whisper (mic.js MAX_SECS): room for the B2 exam's 4-minute talk and the C1
# Vortrag's 5. The page
# cuts a clip on the first audio frame at or past the cap, with a few frames of pre-roll before it, so a clip cut there
# is a little longer: CLIP_SLACK_SECS more are accepted, or a talk that ran to the cap (a C1 Vortrag) would be refused.
MAX_CLIP_SECS = 300
CLIP_SLACK_SECS = 1
# This server runs Claude for the page: no other site may frame its pages (clickjacking), nor sniff its responses as
# something else, and its pages load nothing from anywhere else. (Scripts may be inline: the explainer cards run in
# sandboxed srcdoc frames, which inherit this policy, each under its own nonce'd policy on top.)
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "media-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; frame-src 'self' about:; object-src 'none'; "
       "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
SAFE_HEADERS = {"X-Frame-Options": "DENY", "Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff"}
KEY_FILE = ".eszett-key"  # (in the workspace: the key a window of the app proves itself with, page_key)


def page_key(workspace):
    """The key of this workspace's app windows: random, made once and kept in the workspace (0600), so a server started
    again (or the other one sharing the folder) takes the same, and a window left open keeps working. Never in a page:
    a window gets it as an HttpOnly cookie from the launch link (Handler.launch), and the key itself is only in this
    file, which no other user can read."""
    path = os.path.join(workspace, KEY_FILE)
    os.makedirs(workspace, exist_ok=True)
    for _ in range(20):
        try:
            with open(path) as f:
                key = f.read().strip()
            if len(key) >= 32:
                os.chmod(path, 0o600)
                return key
        except FileNotFoundError:
            fd, tmp = tempfile.mkstemp(dir=workspace, prefix=".eszett-key-")  # (0600)
            with os.fdopen(fd, "w") as f:
                f.write(secrets.token_urlsafe(32))
            try:
                os.link(tmp, path)  # (made whole, or not at all: two servers starting at once take the same one)
            except FileExistsError:
                pass
            finally:
                os.unlink(tmp)
            continue
        time.sleep(0.05)  # (another server is writing it)
    raise RuntimeError(f"{path} isn't a key: remove it, and start Eszett again.")


class Hub:
    """Fan-out of server events to every connected EventSource."""

    def __init__(self):
        self.clients = set()
        self.lock = threading.Lock()

    def subscribe(self):
        q = queue.Queue()
        with self.lock:
            self.clients.add(q)
        return q

    def unsubscribe(self, q):
        with self.lock:
            self.clients.discard(q)

    def publish(self, event, data):
        payload = f"event: {event}\ndata: {json.dumps(data)}\n\n".encode()
        with self.lock:
            for q in self.clients:
                q.put(payload)


class NoMainThread:
    """The assistant's "main" thread. Eszett's conversations are the German teacher's ("de", "de:<id>"), the
    Playground teachers' ("pg:...") and Teacher mode's ("ag:<id>"): the page names one with every message, and only a page that hasn't said yet whose
    it is would send on "main". There is no teacher for it, so such a message is refused (409) rather than answered."""

    def system_prompt(self):
        raise RuntimeError("Open a page of the course first, then ask again.")


class App:
    def __init__(self, workspace):
        self.name = "language"  # (on /api/status: the Mac app checks it found its own server)
        self.workspace = workspace
        self.hub = Hub()
        # Eszett's learners: each profile has its own progress, course, voice mode and German teacher
        # (language/app/profiles.py); tutor_base: the teacher's Claude Code settings and its context block.
        self.deutsch = Profiles(os.path.join(ROOT, "language", "content"), self.hub, tutor_module=tutor_base)
        # The assistant's conversations are threads, one per learner's teacher and Playground session; their sessions are
        # kept beside them in this file (its name is kept, so existing conversations carry over).
        self.assistant = Assistant(self.hub, NoMainThread(), os.path.join(workspace, ".assistant-threads-language.json"),
                                   profiles={"de": self.deutsch, "pg": self.deutsch, "ag": self.deutsch})
        self.deutsch.chat_sessions = self.assistant.sessions  # (what each learner's mind reads its chats from)
        # Tandem's tools (language/app/tandem_tools.py) call back into this server with this secret: random per start,
        # never sent to a page or in an event; only the teacher's MCP server has it (its config file, agentic.mcp_config).
        self.tandem_secret = secrets.token_urlsafe(32)
        # The key of the app's own windows (page_key): asked of the requests that act in Tandem's name (Handler.page_token),
        # as a cookie only the launch link sets, so another local process (another user's too) can't drive them.
        self.api_token = page_key(workspace)
        self.cookie_name = "eszett-" + hashlib.sha256(self.api_token.encode()).hexdigest()[:10]  # (a cookie ignores the port)

    def launch_url(self, url):
        """The link that opens a window of the app with its key (the server's own browser tab, the Mac app's window)."""
        return f"{url}/?launch={self.api_token}"

    def delete_profile(self, pid):
        """Remove a learner: their folder goes to the trash, and their German teacher's and Teacher mode's threads go."""
        out = self.deutsch.delete(pid)
        for thread in (f"de:{pid}", f"ag:{pid}"):
            self.assistant.drop_thread(thread)
        return out


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):
            pass

        def end_headers(self):
            for k, v in SAFE_HEADERS.items():
                self.send_header(k, v)
            super().end_headers()

        # -- helpers --
        def send_json(self, data, status=200):
            body = json.dumps(data).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def read_json(self):
            length = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(length) or b"{}")

        def error(self, message, status=400):
            self.send_json({"error": message}, status)

        def send_ranged(self, path, ctype, etag=None):
            """A file the page plays (a grammar video): in the byte ranges it asks for, so the player can seek."""
            size = path.stat().st_size
            start, end, status = 0, size - 1, 200
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", (self.headers.get("Range") or "").strip())
            if m and (m.group(1) or m.group(2)):
                if m.group(1):
                    start = int(m.group(1))
                    end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
                else:  # the last n bytes
                    start = max(0, size - int(m.group(2)))
                if start >= size or start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status = 206
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Cache-Control", "private, max-age=86400")  # (a new render has a new address)
            if etag:
                self.send_header("ETag", f'"{etag}"')
            self.end_headers()
            try:
                with open(path, "rb") as f:
                    f.seek(start)
                    left = end - start + 1
                    while left > 0:
                        chunk = f.read(min(256 * 1024, left))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):  # the player moved on (it seeks by dropping a request)
                self.close_connection = True

        def same_origin(self):
            # Reject cross-site writes; this server can run code.
            origin = self.headers.get("Origin")
            return origin is None or urlparse(origin).netloc == self.headers.get("Host")

        def page_token(self):
            """Whether the request comes from a window of the app: it carries the key's cookie (HttpOnly, SameSite=Strict),
            which only the launch link sets (launch). No page shows the key, so a process that can only ask this server for
            pages can't send it."""
            for part in (self.headers.get("Cookie") or "").split(";"):
                name, _, value = part.strip().partition("=")
                if name == app.cookie_name and hmac.compare_digest(value.encode(), app.api_token.encode()):
                    return True
            return False

        def launch(self, query):
            """GET /?launch=<key>: the window is the app's own from now on (its cookie set), then the address loses the key.
            A wrong key is ignored: the page loads as it would, without Tandem."""
            key = parse_qs(query).get("launch", [""])[0]
            if not hmac.compare_digest(key.encode(), app.api_token.encode()):
                return self.static("/")
            self.send_response(303)
            self.send_header("Location", "/")
            self.send_header("Set-Cookie", f"{app.cookie_name}={app.api_token}; Path=/; HttpOnly; SameSite=Strict; Max-Age=31536000")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def forbidden(self):
            return self.send_json({"error": "This window can't use Tandem: open Eszett from its own link (./run.sh or the Mac "
                                            "app opens it)."}, 403)

        def parse_request(self):
            # Only answer requests addressed to localhost (blocks DNS rebinding).
            if not super().parse_request():
                return False
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
            if host not in ("127.0.0.1", "localhost", "[::1]"):
                self.send_error(403, "Forbidden host")
                return False
            return True

        # -- routes --
        def deutsch(self, method):
            url = urlparse(self.path)
            sub = url.path[len("/api/de/"):]
            try:
                # A request's body is read first, whatever happens next: one left unread on a kept-alive connection
                # would be taken for the start of the next request. (A voice clip is raw audio, read where it's used.)
                body = self.read_json() if method == "POST" and sub != "voice/hear" else {}
                if sub == "voice/hear":
                    self.close_connection = True  # (if it fails before the clip is read, the clip isn't the next request)
                profiles = app.deutsch
                if sub == "profiles" and method == "GET":
                    return self.send_json(profiles.listing())
                if sub.startswith("profiles"):  # profiles, profiles/rename, profiles/delete
                    action = {"profiles": lambda: profiles.create(body.get("name")),
                              "profiles/rename": lambda: profiles.rename(body.get("id"), body.get("name")),
                              "profiles/delete": lambda: app.delete_profile(str(body.get("id")))}.get(sub)
                    if not action:
                        raise LookupError("Not found")
                    return self.send_json(action())
                if (m := re.fullmatch(r"video/([a-z0-9-]+)/([a-z0-9-]+)\.mp4", sub)) and method == "GET":
                    f = videos.path(videos.folder(profiles.root), *m.groups())
                    if not f:
                        raise LookupError("No video for this grammar point.")
                    asked = parse_qs(url.query).get("v", [None])[0]
                    if asked and asked != videos.version(f):  # an older render's address: never pieces of the new file
                        return self.send_json({"error": "This video was made again since the page opened."}, 410)
                    return self.send_ranged(f, "video/mp4", etag=videos.version(f))
                if sub == "tts/status":  # the Azure voice: its voices and this month's use (shared by every profile)
                    return self.send_json(profiles.tts.status())
                if sub == "tts" and method == "POST":  # a clip of German speech (MP3), cached
                    data = profiles.tts.speak(body.get("text"), body.get("voice"), body.get("rate", 1), body.get("pitch", 1))
                    self.send_response(200)
                    self.send_header("Content-Type", "audio/mpeg")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    return self.wfile.write(data)
                if sub == "pg/image" and method == "GET":  # a Playground card's picture (an <img> names its profile)
                    q = parse_qs(url.query)
                    data = profiles.api(q.get("p", [None])[0]).playground.image_path(q.get("f", [""])[0]).read_bytes()
                    self.send_response(200)
                    self.send_header("Content-Type", "image/jpeg")
                    self.send_header("Content-Length", str(len(data)))
                    self.send_header("Cache-Control", "private, max-age=86400")
                    self.end_headers()
                    return self.wfile.write(data)
                # Tandem's own routes act for the learner (its chat, its plan, its reset): only this server's page may
                # call them, never another local process (its tools' route has its own secret).
                if sub.startswith("ag/") and sub != "ag/tool" and not self.page_token():
                    return self.forbidden()
                if sub == "progress/export" and not self.page_token():  # (the zip holds agentic/, Tandem's chat and plan)
                    return self.send_json({"error": "Export works only in Eszett's own window: open it from its link (./run.sh or the Mac app opens it)."}, 403)
                if sub == "ag/reset" and method == "POST":  # Tandem starts over: its conversation (and its memory)
                    api = profiles.api(self.headers.get("X-Profile") or None)
                    thread = api.agentic.thread()
                    out = api.agentic.reset(bool(body.get("memory")), profiles.base / "profiles" / ".trash")
                    # Only once it's done (a refused reset leaves the conversation alone): the thread goes (a reply in
                    # flight is stopped), and every window forgets its copy, which would otherwise resume it.
                    app.assistant.drop_thread(thread)
                    app.hub.publish("assistant.reset", {"thread": thread, "model": None})
                    return self.send_json(out)
                if sub.startswith("pg/session/") and sub.endswith("/delete") and method == "POST":
                    pid = self.headers.get("X-Profile") or None
                    out = profiles.api(pid).playground.delete(sub.split("/")[2])
                    app.assistant.drop_thread(out["thread"])
                    return self.send_json(out)
                if sub == "ag/tool" and method == "POST":  # Tandem's tools: its MCP server, never a page (its secret)
                    if not hmac.compare_digest(str(self.headers.get("X-Tandem-Secret") or ""), app.tandem_secret):
                        return self.send_json({"error": "Forbidden"}, 403)
                    if not body.get("profile"):
                        raise ValueError("A tool call names its profile.")
                    agentic = profiles.api(str(body["profile"])).agentic
                    if body.get("list"):
                        return self.send_json({"tools": __import__("agentic").TOOLS})
                    epoch = body.get("epoch")  # (the reset id the teacher's process started under, tandem_tools.py)
                    return self.send_json(agentic.tool(body.get("name"), body.get("input") or {}, None if epoch is None else str(epoch)))
                # Everything else is one learner's: the profile the page names (each window keeps its own).
                api = profiles.api(self.headers.get("X-Profile") or None)
                # (whether the window is in Tandem: the learner's work says where it was done, deutsch.py window)
                mode = self.headers.get("X-Tandem")
                with api.window(None if mode not in ("0", "1") else mode == "1"):
                    status, payload = self.deutsch_call(api, method, sub, url, body)
            except LookupError as exc:
                status, payload = 404, {"error": str(exc)}
            except (ValueError, TypeError) as exc:
                status, payload = 400, {"error": str(exc)}
            except RuntimeError as exc:
                status, payload = 409, {"error": str(exc)}
            except Exception as exc:  # show it in the app rather than dropping the request
                status, payload = 500, {"error": f"{type(exc).__name__}: {exc}"}
            return self.send_json(payload, status)

        def deutsch_call(self, api, method, sub, url, body):
            """One learner's route (deutsch): GET, the microphone's clip, or POST."""
            if method == "GET":
                return api.get(sub, {k: v[0] for k, v in parse_qs(url.query).items()})
            if sub == "voice/hear":  # raw 16 kHz mono PCM16 from the page's microphone
                q = parse_qs(url.query)
                length = int(self.headers.get("Content-Length") or 0)
                if not 0 < length <= 16000 * 2 * (MAX_CLIP_SECS + CLIP_SLACK_SECS):
                    self.close_connection = True  # the unread body must not be parsed as the next request
                    raise ValueError(f"A clip is {MAX_CLIP_SECS // 60} minutes at most.")
                return 200, api.hear(self.rfile.read(length), q.get("lang", ["de"])[0], bool(q.get("plain")), q.get("context", [""])[0],
                                     bool(q.get("early")), q.get("key", [""])[0][:40])
            return api.post(sub, body)

        def do_GET(self):
            url = urlparse(self.path)
            path = url.path
            # Reading is the app's own too: another site's page may not make it fetch, start Claude's background work, or
            # play a clip (the browser says where a request comes from; an older one that doesn't is let through).
            if path.startswith("/api/") and self.headers.get("Sec-Fetch-Site") not in (None, "same-origin", "none"):
                return self.error("Forbidden", 403)
            if path.startswith("/api/de/"):
                return self.deutsch("GET")
            if path == "/api/events":
                return self.events()
            if path == "/api/status":
                return self.send_json({
                    "app": app.name,
                    "assistant": {"available": bool(app.assistant.claude), "busy": app.assistant.busy, "model": app.assistant.model, "session": app.assistant.session_id, "thread": app.assistant.thread, "threads": app.assistant.sessions()},
                })
            if path == "/" and "launch=" in url.query:
                return self.launch(url.query)
            return self.static(path)

        def do_POST(self):
            if not self.same_origin():
                return self.error("Forbidden", 403)
            path = urlparse(self.path).path
            if path.startswith("/api/de/"):
                return self.deutsch("POST")
            try:
                body = self.read_json()
            except ValueError:
                return self.error("Invalid JSON")
            # Tandem's conversation runs its tools: only the app's page may write to it, start it over or compact it.
            # (A reset that names no thread is the current one's, which may be Tandem's: it names the one checked.)
            if path == "/api/assistant/reset" and isinstance(body, dict) and not body.get("thread"):
                body["thread"] = app.assistant.thread or "main"
            if (path in ("/api/assistant/send", "/api/assistant/compact", "/api/assistant/reset")
                    and isinstance(body, dict) and str(body.get("thread") or "").startswith("ag:") and not self.page_token()):
                return self.forbidden()
            try:
                if path == "/api/assistant/send":
                    app.assistant.send(body.get("text", ""), body.get("page"), body.get("model"), body.get("thread"), body.get("session"), body.get("origin"),
                                        body.get("epoch"))
                    return self.send_json({"ok": True})
                if path == "/api/assistant/compact":
                    app.assistant.compact(body.get("thread"), body.get("session"), body.get("epoch"))
                    return self.send_json({"ok": True})
                if path == "/api/assistant/stop":
                    app.assistant.stop()
                    return self.send_json({"ok": True})
                if path == "/api/assistant/reset":
                    app.assistant.reset(body.get("model"), body.get("thread"))
                    return self.send_json({"ok": True})
            except (RuntimeError, LookupError, ValueError, OSError) as exc:
                return self.error(str(exc), 409)
            return self.error("Not found", 404)

        def events(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            q = app.hub.subscribe()
            try:
                self.wfile.write(b"event: hello\ndata: {}\n\n")
                self.wfile.flush()
                while True:
                    try:
                        payload = q.get(timeout=15)
                    except queue.Empty:
                        payload = b": keepalive\n\n"
                    self.wfile.write(payload)
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass
            finally:
                app.hub.unsubscribe(q)
                self.close_connection = True

        def static(self, path):
            if path == "/":
                path = "/index.html"
            base, rel = (LANGUAGE_STATIC, path[len("/language/"):]) if path.startswith("/language/") else (STATIC, path.lstrip("/"))
            target = os.path.normpath(os.path.join(base, rel))
            if not target.startswith(base + os.sep) or not os.path.isfile(target):
                return self.error("Not found", 404)
            with open(target, "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", (mimetypes.guess_type(target)[0] or "application/octet-stream") + ("; charset=utf-8" if target.endswith((".html", ".js", ".css")) else ""))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(body)

    return Handler


def _exit(signum, frame):
    raise SystemExit(128 + signum)  # a normal exit: what runs on the way out (below) runs


def main():
    if sys.version_info < (3, 10):
        sys.exit(f"Eszett needs Python 3.10 or newer (this is {sys.version.split()[0]}).")
    parser = argparse.ArgumentParser(description="Eszett: a local German course with a Claude teacher")
    parser.add_argument("--port", type=int, default=None, help="default 8766 ($PORT overrides)")
    parser.add_argument("--workspace", default=os.path.join(ROOT, "notebooks"),
                        help="where the assistant's conversations are kept (.assistant-threads-language.json)")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--app", choices=("language",), default="language",
                        help="language (the only app; accepted so older launchers keep working)")
    args = parser.parse_args()

    workspace = os.path.abspath(args.workspace)
    os.makedirs(workspace, exist_ok=True)
    if args.port is None:
        args.port = int(os.environ.get("PORT") or 8766)
    # SIGTERM and SIGHUP (the terminal closed) end the server through its normal exit, so the assistant and the speaking
    # partners are stopped, unless something set them up otherwise (nohup). SIGTERM becomes Ctrl-C once it serves (below).
    for sig in (signal.SIGTERM, signal.SIGHUP):
        if signal.getsignal(sig) is signal.SIG_DFL:
            signal.signal(sig, _exit)
    sweep_settings()  # (the sign-in files a server that crashed left in the temp folder)
    app = App(workspace)

    # If the port is taken (e.g. another copy is running), try the next few.
    server = None
    for port in range(args.port, args.port + 20):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
            break
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE:
                raise
            print(f"Port {port} is in use, trying {port + 1}…")
    if server is None:
        sys.exit(f"No free port between {args.port} and {args.port + 19}. Pass --port to choose another.")
    server.daemon_threads = True
    url = f"http://127.0.0.1:{port}"
    import agentic  # (language/app: Tandem's tools call back here, on the port actually bound)
    agentic.configure_tools(url, app.tandem_secret)
    print(f"Eszett running at {url}  (workspace: {workspace})")
    print(f"Tandem works in the window it opens; in another browser, open {url}/?launch=<the key in {os.path.join(workspace, KEY_FILE)}>")
    if not app.assistant.claude:
        print("Warning: `claude` CLI not found on PATH — the assistant panel will be unavailable.")
    if not args.no_browser:
        threading.Timer(0.6, lambda: webbrowser.open(app.launch_url(url))).start()
    # The Mac app stops the server with SIGTERM (desktop/main.js): the same as Ctrl-C here, so what runs on the way out
    # runs then too (the assistant telling the Learner Mind a conversation paused, the speaking partners' processes).
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.assistant.shutdown()
        app.deutsch.shutdown()


if __name__ == "__main__":
    main()
