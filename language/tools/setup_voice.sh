#!/bin/sh
# Sets up speech recognition for Eszett's voice mode: a Python environment in language/.voice/ with MLX Whisper,
# and the Whisper large-v3-turbo model (about 1.6 GB, kept in ~/.cache/huggingface). Apple Silicon only.
# The app runs this from the Speak page; you can also run it yourself: sh language/tools/setup_voice.sh
set -e
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"
if [ "$(uname -m)" != "arm64" ]; then echo "Voice mode needs a Mac with Apple Silicon (MLX)." >&2; exit 1; fi
echo "STEP Creating the environment (language/.voice/)"
[ -x .voice/bin/python ] || "$PY" -m venv .voice
echo "STEP Installing MLX Whisper"
.voice/bin/python -m pip install --disable-pip-version-check -q mlx-whisper==0.4.3  # (pinned: the version this app is tested with)
echo "STEP Downloading the Whisper model (about 1.6 GB, once)"
.voice/bin/python -c "
from huggingface_hub import snapshot_download
snapshot_download('mlx-community/whisper-large-v3-turbo', revision='a4aaeec0636e6fef84abdcbe3544cb2bf7e9f6fb')  # (pinned to a known revision)
"
echo "STEP Done"
