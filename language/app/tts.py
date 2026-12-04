"""The German voice from Azure Speech (neural voices, free F0 tier), shared by every profile.

The key and region come from ~/.config/eszett/azure.env (AZURE_SPEECH_KEY=…, AZURE_SPEECH_REGION=…) or the
same names in the environment; without them the app keeps the Mac's voices. Every clip is cached on disk by voice,
speed, pitch and text, so a word or a unit's text is paid for once. A monthly guard stops well before the free
500,000 characters (Azure would refuse beyond them on F0, not bill), and the page then falls back to the Mac's voice.
"""

import hashlib
import json
import os
import re
import threading
import time
import urllib.error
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


class AzureTTS:
    def __init__(self, cache_dir):
        self.dir = Path(cache_dir)
        self.lock = threading.Lock()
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
        req = urllib.request.Request(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1", data=ssml.encode(),
                                     headers={"Ocp-Apim-Subscription-Key": k, "Content-Type": "application/ssml+xml",
                                              "X-Microsoft-OutputFormat": FORMAT, "User-Agent": "eszett"})
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                audio = r.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 429):  # too many requests (F0 allows about 20 a minute) or the quota: rest a while
                self.down_until = time.time() + (20 if e.code == 429 else 3600)
            raise RuntimeError(f"Azure Speech refused ({e.code}): the Mac's voice speaks instead.") from None
        except (urllib.error.URLError, OSError) as e:  # offline, slow, cut off: the Mac's voice for half a minute
            self.down_until = time.time() + 30
            raise RuntimeError(f"Azure Speech didn't answer ({e}): the Mac's voice speaks instead.") from None
        with self.lock:
            self._count(len(body))
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(audio)
            tmp.replace(path)
        return audio
