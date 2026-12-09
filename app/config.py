"""Runtime configuration for the local oral-exam trainer."""

from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = ROOT / "app"
STATIC_DIR = APP_DIR / "static"
CONTENT_DIR = ROOT / "content"
DATA_DIR = ROOT / "data"
MODELS_DIR = ROOT / "models"
REC_DIR = DATA_DIR / "recordings"
TTS_DIR = DATA_DIR / "tts"
NEWS_DIR = DATA_DIR / "news"
USERS_DIR = DATA_DIR / "users"
DB_PATH = DATA_DIR / "trainer.sqlite3"
SETTINGS_PATH = DATA_DIR / "settings.json"
NEWS_INDEX = DATA_DIR / "news" / "index.json"
PITCH_FILE = DATA_DIR / "pitches.json"

for _d in (DATA_DIR, REC_DIR, TTS_DIR, NEWS_DIR, USERS_DIR, MODELS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

os.environ.setdefault("HF_HOME", str(MODELS_DIR / "hf"))
os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(MODELS_DIR / "hf" / "hub"))
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

HOST = os.environ.get("TRAINER_HOST", "127.0.0.1")
PORT = int(os.environ.get("TRAINER_PORT", "8770"))

APP_NAME = "Oral Exam Console"
APP_VERSION = "1.1.0"
APP_AUTHOR = "Boris Wang"
APP_BASIS = "英语大练兵"

# --- ASR -------------------------------------------------------------------
ASR_MODEL = os.environ.get("TRAINER_ASR_MODEL", "small.en")
ASR_DEVICE = os.environ.get("TRAINER_ASR_DEVICE", "cpu")
ASR_COMPUTE = os.environ.get("TRAINER_ASR_COMPUTE", "int8")
ASR_THREADS = int(os.environ.get("TRAINER_ASR_THREADS", "6"))

# --- Coach (DeepSeek official API, OpenAI-compatible) ----------------------
COACH_BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
COACH_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
COACH_TIMEOUT = float(os.environ.get("TRAINER_COACH_TIMEOUT", "120"))

VOICE_DEFAULT = "en-US-AvaMultilingualNeural"

# --- Text to speech ---------------------------------------------------------
# auto  = Edge TTS first (online, free), fall back to Piper when offline
# edge  = Edge TTS only
# piper = local Piper only (no network at all)
TOOLS_DIR = ROOT / "tools"
TTS_ENGINE = os.environ.get("TTS_ENGINE", "auto")
PIPER_MODEL = os.environ.get("PIPER_MODEL", str(MODELS_DIR / "piper" / "en_US-lessac-medium.onnx"))
PIPER_BIN = os.environ.get("PIPER_BIN", "")
FFMPEG_BIN = os.environ.get("FFMPEG_BIN", "")

# Exam shape, in seconds — used by the UI timers and by the pitch defaults.
EXAM = {
    "retell_listen": 300,
    "retell_prep": 20,
    "retell_speak": 300,
    "pitch_total": 600,
    "qa_total": 900,
}

DEFAULT_SECTIONS = [
    {"label": "Opening / hook", "target_sec": 60, "notes": "名字 + 一句话价值 + 今天讲三件事"},
    {"label": "Why it matters", "target_sec": 120, "notes": "客户的问题、痛点、为什么现在"},
    {"label": "How it works", "target_sec": 240, "notes": "方案/内容主体，最好有 2-3 个具体细节"},
    {"label": "Proof", "target_sec": 120, "notes": "数字、案例、对比"},
    {"label": "Close & next step", "target_sec": 60, "notes": "总结一句话 + 明确的下一步"},
]


def _load_dotenv() -> None:
    path = ROOT / ".env"
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv()


def load_settings() -> dict:
    if SETTINGS_PATH.exists():
        try:
            return json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}
    return {}


def save_settings(patch: dict) -> dict:
    data = load_settings()
    data.update({k: v for k, v in patch.items() if v is not None})
    SETTINGS_PATH.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return data


def api_key() -> str:
    """Per-student key first, then the shared .env fallback."""
    llm = (user_settings().get("llm") or {})
    return llm.get("api_key") or os.environ.get("DEEPSEEK_API_KEY") or ""


def coach_model() -> str:
    return (user_settings().get("llm") or {}).get("model") or COACH_MODEL


def coach_base_url() -> str:
    return ((user_settings().get("llm") or {}).get("base_url") or COACH_BASE_URL).rstrip("/")


def user_settings() -> dict:
    """Settings that belong to the logged-in student."""
    from . import ctx

    uid = ctx.current_uid.get()
    if not uid:
        return {}
    path = USERS_DIR / uid / "settings.json"
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def save_user_settings(patch: dict) -> dict:
    from . import ctx

    uid = ctx.current_uid.get()
    if not uid:
        raise RuntimeError("not logged in")
    path = USERS_DIR / uid / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = user_settings()
    for section, values in (patch or {}).items():
        if isinstance(values, dict):
            merged = dict(data.get(section) or {})
            for k, v in values.items():
                if v is None:
                    continue
                merged[k] = v
            data[section] = merged
        elif values is not None:
            data[section] = values
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data


def asr_config() -> dict:
    """Whisper settings for the current student (falls back to .env defaults)."""
    asr_cfg = user_settings().get("asr") or {}
    return {
        "model": asr_cfg.get("model") or ASR_MODEL,
        "device": asr_cfg.get("device") or ASR_DEVICE,
        "compute": asr_cfg.get("compute") or ASR_COMPUTE,
        "threads": int(asr_cfg.get("threads") or ASR_THREADS),
    }


# --- per-student paths ------------------------------------------------------
# Everything private to a student lives under data/users/<uid>/; the news library,
# the DeepSeek key and the dictionary cache stay shared.
def _uid() -> str:
    from . import ctx

    return ctx.current_uid.get()


def user_dir(uid: str | None = None) -> Path:
    uid = uid or _uid()
    return USERS_DIR / uid if uid else DATA_DIR


def db_path() -> Path:
    uid = _uid()
    return (USERS_DIR / uid / "trainer.sqlite3") if uid else DB_PATH


def rec_dir() -> Path:
    uid = _uid()
    path = (USERS_DIR / uid / "recordings") if uid else REC_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def vocab_path() -> Path:
    uid = _uid()
    return (USERS_DIR / uid / "vocab.json") if uid else (DATA_DIR / "vocab.json")


def pitches_path() -> Path:
    uid = _uid()
    return (USERS_DIR / uid / "pitches.json") if uid else PITCH_FILE
