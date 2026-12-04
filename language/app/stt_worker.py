"""Speech to text for the Deutsch hub's voice mode: Whisper large-v3-turbo on the Mac's GPU (MLX), kept loaded.

Runs in its own environment (language/.voice/, made by language/tools/setup_voice.sh), started by voice.py. One JSON request per line
on stdin, {"id", "path", "lang", "plain"}: path holds raw 16 kHz mono 16-bit PCM;
plain (a pronunciation drill) drops the conversational prompt, which would turn one word into a sentence, for
the drill's own word list (context). One reply per line on stdout,
{"id", "text", "ms"} or {"id", "error"}. The first line out is {"ready": true} once the model is loaded.
"""

import json
import os
import re
import sys
import time

import numpy as np
import mlx_whisper

MODEL = os.environ.get("STT_MODEL", "mlx-community/whisper-large-v3-turbo")
# Learner speech: keep the hesitations and the mistakes, not a tidied-up version of what they meant. Whisper copies the
# prompt's style, so it is learner German with the usual slips (wrong endings, articles, verb forms and word order);
# with a fluent prompt it "hears" the correct form (ein Bruder → einen Bruder). Tried on synthetic learner sentences:
# 15 of 18 kept as said (13 with a fluent prompt), the correct ones still correct; a dropped -n (Jahre/Jahren,
# ein/einen) is still often restored.
PROMPT = {"de": "Ähm… also, ich habe ein Bruder und zwei Schwester. Meine Bruder wohnen seit drei Jahre in die Stadt, mit "
                "seine Frau. Gestern ich bin gegeht, äh, gegangen zu der Arbeit, weil ich muss arbeiten. Er haben ein Kind.",
          "en": "Um, so, I was… I mean, yes."}
# What Whisper says over silence and noise (it learned them from subtitles).
GHOSTS = re.compile(r"untertitel|zdf|swr|wdr|\bard\b|copyright|vielen dank (fürs|für's) zu(sehen|schauen)|"
                    r"thanks? for watching|bis zum nächsten mal|abonnier", re.I)


def transcribe(path, lang, plain=False, context=None):
    audio = np.fromfile(path, dtype=np.int16).astype(np.float32) / 32768
    if audio.size < 16000 * 0.12:
        return ""
    if audio.size < 16000 * 1.5:  # Whisper misses one short word (Tee, wo) unless it sits in some silence
        pad = np.zeros(int(16000 * 0.5), dtype=np.float32)
        audio = np.concatenate([pad, audio, pad, np.zeros(max(0, int(16000 * 1.5) - audio.size), dtype=np.float32)])
    r = mlx_whisper.transcribe(audio, path_or_hf_repo=MODEL, language=lang or None, temperature=0.0,
                               # A drill's context is its word list: it steers Whisper towards those words (one short
                               # word alone is often misheard) without forcing the one asked for.
                               initial_prompt=(context or None) if plain else PROMPT.get(lang or "de"), condition_on_previous_text=False,
                               no_speech_threshold=None if plain else 0.5)
    limit = 0.95 if plain else 0.6  # a drill is a word the learner was asked to say: trust it more
    parts = [s["text"] for s in r.get("segments", []) if s.get("no_speech_prob", 0) < limit and not GHOSTS.search(s["text"])]
    return " ".join(p.strip() for p in parts).strip()


def main():
    transcribe_silence = np.zeros(16000, dtype=np.int16)
    tmp = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".stt-warmup.pcm")
    transcribe_silence.tofile(tmp)
    try:
        transcribe(tmp, "de")  # loads (and on first run downloads) the model
    finally:
        os.remove(tmp)
    print(json.dumps({"ready": True, "model": MODEL}), flush=True)
    for line in sys.stdin:
        try:
            req = json.loads(line)
        except ValueError:
            continue
        t = time.time()
        try:
            text = transcribe(req["path"], req.get("lang", "de"), bool(req.get("plain")), req.get("context"))
            print(json.dumps({"id": req.get("id"), "text": text, "ms": int((time.time() - t) * 1000)}), flush=True)
        except Exception as e:  # one bad clip must not end the worker
            print(json.dumps({"id": req.get("id"), "error": str(e)}), flush=True)


if __name__ == "__main__":
    main()
