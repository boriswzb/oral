#!/usr/bin/env bash
# Start the console on Linux / macOS. Reads .env, listens on 127.0.0.1:8770.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"

if [ -f .env ]; then
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
fi

export PYTHONIOENCODING=utf-8
export HF_HOME="${HF_HOME:-$root/models/hf}"
exec "$root/.venv/bin/python" -m uvicorn app.main:app \
  --host "${TRAINER_HOST:-127.0.0.1}" --port "${TRAINER_PORT:-8770}"
