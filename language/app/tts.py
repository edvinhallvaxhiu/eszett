"""The German voice from Azure Speech (neural voices, free F0 tier), shared by every profile.

The key and region come from ~/.config/eszett/azure.env (AZURE_SPEECH_KEY=…, AZURE_SPEECH_REGION=…) or the
same names in the environment; without them the app keeps the Mac's voices. Every clip is cached on disk by voice,
speed, pitch and text, so a word or a unit's text is paid for once. A monthly guard stops well before the free
500,000 characters (Azure would refuse beyond them on F0, not bill), and the page then falls back to the Mac's voice.
"""

import base64
import hashlib
import http.client
import json
import os
import re
import select
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from xml.sax.saxutils import escape

# ~/.config/eszett/azure.env; the folder's earlier name (language-hub) is still read when it's the one there
ENV_FILES = [Path.home() / ".config" / d / "azure.env" for d in ("eszett", "language-hub")]
LIMIT = int(os.environ.get("AZURE_SPEECH_MONTHLY_LIMIT", 450_000))  # characters a month; F0 allows 500,000
DEFAULT = "de-DE-KatjaNeural"
FORMAT = "audio-24khz-48kbitrate-mono-mp3"
MAX_TEXT = 3000  # characters in one clip (a few minutes of speech); longer texts are left to the Mac's voice, never cut
# How each voice is offered: the standard neural ones (F0 has no HD voices), Germany first, then Austria and Switzerland.
REGION_NAME = {"de-DE": "Germany", "de-AT": "Austria", "de-CH": "Switzerland"}
# A sentence followed by another in the same clip: its pause is set shorter than Azure's.
SENTENCES = re.compile(r"[.!?…][\"“”»«)]*\s+\S")
PAUSE_MS = 450
TIMEOUT = 20  # seconds Azure has for one clip
# Kept connections to Azure (Conns): a clip on one already open skips the name lookup and the TCP and TLS handshakes,
# about 75 ms a clip when measured, and the lookup alone sometimes stalled about 3 s on this Mac. Up to KEEP are kept
# between clips (the page fetches a reply's sentences in parallel, one connection each). One idle for KEEP_SECS isn't
# used again: Azure kept one for 120 s in a test and had closed it by 240 s, and past that a connection the network
# dropped without a word could cost a whole timeout where a new one costs 80 ms.
KEEP = 4
KEEP_SECS = 100
# A kept connection has KEPT_WAIT seconds for Azure's answer to begin (a clip's normally does in under half a second),
# then the clip is asked for on a new one with the full TIMEOUT: one the network dropped without a word (a sleep, a
# changed Wi-Fi) would otherwise cost the whole timeout and then pause Azure, where a new connection answers at once.
KEPT_WAIT = 5


def env_file():
    """The key's file, found each time like the key itself (one saved or moved while the app runs is picked up)."""
    return next((p for p in ENV_FILES if p.exists()), ENV_FILES[0])


def _settings():
    env = {}
    try:
        for line in env_file().read_text().splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    key = os.environ.get("AZURE_SPEECH_KEY") or env.get("AZURE_SPEECH_KEY", "")
    region = os.environ.get("AZURE_SPEECH_REGION") or env.get("AZURE_SPEECH_REGION", "")
    return key.strip(), region.strip()


class Conns:
    """HTTPS connections to Azure kept open between clips, shared by the server's threads: each is lent to one request
    at a time, and given back once its answer is read whole."""

    def __init__(self):
        self.lock = threading.Lock()
        # [(host, connection, monotonic and wall-clock time it was given back)], the latest last. Both clocks: the
        # monotonic one stands still while the Mac sleeps, so a lid closed for an hour would leave a connection
        # looking seconds old; the wall clock counts the sleep (and one set back makes the connection too old too).
        self.idle = []

    @staticmethod
    def connect(host):
        # (through the system's proxy when one is set for https, as urllib went before connections were kept)
        proxy = None if urllib.request.proxy_bypass(host) else urllib.request.getproxies().get("https")
        if not proxy:
            return http.client.HTTPSConnection(host, timeout=TIMEOUT)
        p = urllib.parse.urlsplit(proxy if "//" in proxy else "//" + proxy)
        who = f"{urllib.parse.unquote(p.username or '')}:{urllib.parse.unquote(p.password or '')}"
        auth = {"Proxy-Authorization": "Basic " + base64.b64encode(who.encode()).decode()} if p.username else {}
        conn = http.client.HTTPSConnection(p.hostname, p.port or 80, timeout=TIMEOUT)
        conn.set_tunnel(host, 443, headers=auth)
        return conn

    def take(self, host):
        """(connection, kept): the latest one kept for `host` that is still open, else a new one."""
        now, wall = time.monotonic(), time.time()
        with self.lock:
            while self.idle:
                h, conn, since, since_wall = self.idle.pop()
                if h == host and now - since < KEEP_SECS and 0 <= wall - since_wall < KEEP_SECS and self._open(conn):
                    return conn, True
                conn.close()  # (too long idle, closed by Azure, or for a region no longer set)
        return self.connect(host), False

    def drop(self, host):
        """Close every connection kept for `host`: one of them failed, and the others went idle the same way."""
        with self.lock:
            gone = [c for c in self.idle if c[0] == host]
            self.idle = [c for c in self.idle if c[0] != host]
        for c in gone:
            c[1].close()

    @staticmethod
    def _open(conn):
        """Not closed by Azure meanwhile: an idle connection with something to read has been closed (or is broken)."""
        try:
            return conn.sock is not None and not select.select([conn.sock], [], [], 0)[0]
        except (OSError, ValueError):
            return False

    def give(self, host, conn):
        with self.lock:
            if len(self.idle) < KEEP:
                self.idle.append((host, conn, time.monotonic(), time.time()))
                return
        conn.close()


class AzureTTS:
    def __init__(self, cache_dir):
        self.dir = Path(cache_dir)
        self.lock = threading.Lock()
        self.conns = Conns()
        self._voices = None
        self.down_until = 0  # after a refusal (quota, too many requests): the Mac's voice for a while

    @property
    def key_region(self):
        return _settings()  # read each time: a key saved while the app runs is picked up

    def available(self):
        key, region = self.key_region
        return bool(key and region)

    # -- usage --------------------------------------------------------------

    def _usage_file(self):
        return self.dir / "usage.json"

    def usage(self):
        month = time.strftime("%Y-%m")
        try:
            u = json.loads(self._usage_file().read_text())
        except (OSError, ValueError):
            u = {}
        return {"month": month, "chars": int(u.get(month, 0)), "limit": LIMIT}

    def _count(self, n):
        month = time.strftime("%Y-%m")
        try:
            u = json.loads(self._usage_file().read_text())
        except (OSError, ValueError):
            u = {}
        u[month] = int(u.get(month, 0)) + n
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self._usage_file().with_suffix(".tmp")
        tmp.write_text(json.dumps(u))
        tmp.replace(self._usage_file())

    # -- voices -------------------------------------------------------------

    def voices(self):
        """The German standard neural voices: [{name, label, gender, locale, region}], fetched once (free)."""
        if self._voices is not None:
            return self._voices
        cached = self.dir / "voices.json"
        stale = None
        try:
            stale = json.loads(cached.read_text(encoding="utf-8"))
            if time.time() - cached.stat().st_mtime < 7 * 86400:
                self._voices = stale
                return stale
        except (OSError, ValueError):
            pass
        key, region = self.key_region
        req = urllib.request.Request(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/voices/list",
                                     headers={"Ocp-Apim-Subscription-Key": key})
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                raw = json.load(r)
        except (OSError, ValueError):
            if stale is None:
                raise
            self._voices = stale  # Azure didn't answer: the older list still names the voices (and their cached clips)
            return stale
        out = [{"name": v["ShortName"], "label": v.get("LocalName") or v["DisplayName"], "gender": "m" if v["Gender"] == "Male" else "f",
                "locale": v["Locale"], "region": REGION_NAME.get(v["Locale"], v["Locale"])}
               for v in raw if v["Locale"] in REGION_NAME and v.get("VoiceType") == "Neural" and ":" not in v["ShortName"]]
        out.sort(key=lambda v: (list(REGION_NAME).index(v["locale"]), "Multilingual" in v["name"], v["name"]))
        self.dir.mkdir(parents=True, exist_ok=True)
        cached.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        self._voices = out
        return out

    def status(self):
        if not self.available():
            return {"available": False}
        try:
            voices = self.voices()
        except Exception as e:  # a wrong key or no network: say why, the page keeps the Mac's voice
            return {"available": False, "error": f"Azure Speech didn't answer: {e}"}
        return {"available": True, "voices": voices, "default": DEFAULT, "usage": self.usage(),
                "paused": self.down_until > time.time()}

    # -- speech -------------------------------------------------------------

    def speak(self, text, voice=None, rate=1.0, pitch=1.0):
        """MP3 bytes of `text` said by `voice` at `rate` (1 = normal) and `pitch` (1 = the voice's own)."""
        text = " ".join(str(text or "").split())
        if not text:
            raise ValueError("Nothing to say.")
        if len(text) > MAX_TEXT:
            raise ValueError(f"Too long for one clip ({len(text):,} characters): the Mac's voice reads it.")
        names = {v["name"]: v for v in self.voices()}
        voice = voice if voice in names else DEFAULT
        rate = max(0.5, min(1.5, float(rate or 1)))
        pitch = max(0.7, min(1.3, float(pitch or 1)))
        # Azure bills what's inside <voice>: the escaped text and any markup around it, so markup only where it's needed:
        # prosody for a speed or pitch of its own, and shorter pauses between sentences (Azure's own are about a second).
        body = escape(text)
        if SENTENCES.search(text):
            body = f"<mstts:silence type='Sentenceboundary-exact' value='{PAUSE_MS}ms'/>{body}"
        if round(rate, 2) != 1 or round(pitch, 2) != 1:
            body = f"<prosody rate='{round((rate - 1) * 100):+d}%' pitch='{round((pitch - 1) * 100):+d}%'>{body}</prosody>"
        key = hashlib.sha1(f"{voice}|{body}".encode()).hexdigest()
        path = self.dir / "clips" / key[:2] / f"{key}.mp3"
        if path.exists():
            return path.read_bytes()
        if self.down_until > time.time():
            raise RuntimeError("Azure is paused for a moment: the Mac's voice speaks meanwhile.")
        u = self.usage()
        if u["chars"] + len(body) > u["limit"]:
            raise RuntimeError(f"This month's Azure allowance is used ({u['chars']:,} of {u['limit']:,} characters): the Mac's voice speaks until the 1st.")
        locale = names.get(voice, {}).get("locale", "de-DE")
        ssml = (f"<speak version='1.0' xmlns='http://www.w3.org/2001/10/synthesis' xmlns:mstts='http://www.w3.org/2001/mstts' "
                f"xml:lang='{locale}'><voice name='{voice}'>{body}</voice></speak>")
        k, region = self.key_region
        headers = {"Ocp-Apim-Subscription-Key": k, "Content-Type": "application/ssml+xml",
                   "X-Microsoft-OutputFormat": FORMAT, "User-Agent": "eszett"}
        try:
            status, audio = self._synth(f"{region}.tts.speech.microsoft.com", ssml.encode(), headers)
        except OSError as e:  # offline, slow, cut off: the Mac's voice for half a minute
            self.down_until = time.time() + 30
            raise RuntimeError(f"Azure Speech didn't answer ({e}): the Mac's voice speaks instead.") from None
        if not 200 <= status < 300:
            if status in (403, 429):  # too many requests (F0 allows about 20 a minute) or the quota: rest a while
                self.down_until = time.time() + (20 if status == 429 else 3600)
            raise RuntimeError(f"Azure Speech refused ({status}): the Mac's voice speaks instead.")
        with self.lock:
            self._count(len(body))
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(audio)
            tmp.replace(path)
        return audio

    def _synth(self, host, ssml, headers):
        """Azure's answer to one clip, (status, body), on a kept connection when there is one.

        A kept connection that fails in any way before Azure's answer begins (closed by Azure while idle, dropped by the
        network, no answer within KEPT_WAIT) is let go with the others kept for that host, and the clip is asked for
        once more on a new connection: a stale connection never pauses Azure (speak's OSError), and a new one fails as
        it always did. Mostly the clip never reached Azure then (an idle close is seen as it is sent); when it did and
        the connection broke before the answer, Azure may bill it twice and the app counts it once. A failure once the
        answer has begun is not asked again: it goes to speak as before."""
        conn, kept = self.conns.take(host)
        while True:
            sock = conn.sock  # (kept: open. An answer that closes the connection takes it from conn, not from r)
            try:
                if kept:
                    sock.settimeout(KEPT_WAIT)
                conn.request("POST", "/cognitiveservices/v1", body=ssml, headers=headers)
                r = conn.getresponse()
            except (OSError, http.client.HTTPException):
                conn.close()
                if not kept:
                    raise
                self.conns.drop(host)
                conn, kept = self.conns.connect(host), False
                continue
            except BaseException:
                conn.close()
                raise
            try:
                if kept:
                    sock.settimeout(TIMEOUT)  # (the answer has begun: the rest of it has the usual time)
                body = r.read()
            except BaseException:
                conn.close()  # (one left half-read would hand its rest to the next clip as that clip's answer)
                raise
            if r.will_close:
                conn.close()
            else:
                self.conns.give(host, conn)
            return r.status, body
