#!/usr/bin/env bash
# One-shot setup for Linux / macOS: venv, dependencies, piper voice, model warm-up.
# Usage:  bash scripts/setup.sh
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

echo "== 1/5 python =="
python3 --version

echo "== 2/5 virtualenv =="
[ -d .venv ] || python3 -m venv .venv
vpy="$root/.venv/bin/python"
source .venv/bin/activate

echo "== 3/5 dependencies =="
"$vpy" -m pip install --upgrade pip --quiet
"$vpy" -m pip install -r requirements.txt

echo "== 4/5 .env =="
if [ ! -f .env ]; then
  cp .env.example .env
  echo "!! .env created - put your DEEPSEEK_API_KEY in it"
fi

echo "== 5/5 piper voice (offline TTS) =="
if [ ! -f models/piper/en_US-lessac-medium.onnx ]; then
  mkdir -p models/piper
  "$vpy" -m piper_tts.download_voices en_US-lessac-medium --download-dir "$root/models/piper"
fi

echo "== warm-up: whisper (downloads ~480 MB on first run) =="
"$vpy" -c "from app import asr; asr.warmup(); print('whisper ok')"

echo
echo "done. start with:  bash scripts/start.sh"
echo "ffmpeg is required (apt-get install -y ffmpeg) for audio import and wav->mp3."
