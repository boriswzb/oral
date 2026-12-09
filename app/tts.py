"""Model audio generation.

Two engines:
  * Edge TTS  — Microsoft's online neural voices, free and keyless, needs internet.
  * Piper     — fully offline neural TTS (ONNX), used when the network is unavailable
                or when TTS_ENGINE=piper is set.

Results are cached on disk, so the same sentence is only synthesised once.
"""

from __future__ import annotations

import hashlib
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

import edge_tts

from . import config

log = logging.getLogger("trainer.tts")

VOICES: dict[str, str] = {
    "en-US-AvaMultilingualNeural": "US · Ava (warm female)",
    "en-US-AndrewNeural": "US · Andrew (male)",
    "en-US-JennyNeural": "US · Jenny (female)",
    "en-US-BrianNeural": "US · Brian (male)",
    "en-GB-RyanNeural": "UK · Ryan (male)",
    "en-GB-SoniaNeural": "UK · Sonia (female)",
    "en-IN-PrabhatNeural": "India · Prabhat (male)",
    "en-IN-NeerjaNeural": "India · Neerja (female)",
    "en-AU-NatashaNeural": "Australia · Natasha (female)",
}

# Persona/voice names used by older content files -> voices that exist today.
ALIASES = {
    "en-IN-PriyaNeural": "en-IN-NeerjaNeural",
    "en-AU-WilliamNeural": "en-GB-RyanNeural",
}


def resolve(voice: str | None) -> str:
    name = ALIASES.get(voice or "", voice or config.VOICE_DEFAULT)
    return name if name in VOICES else config.VOICE_DEFAULT


def cache_path(text: str, voice: str, rate: str = "+0%") -> "config.Path":
    key = hashlib.sha1(f"{voice}|{rate}|{text}".encode("utf-8")).hexdigest()[:20]
    return config.TTS_DIR / f"{key}.mp3"


# --- local engine (Piper) ---------------------------------------------------

def piper_bin() -> str | None:
    if config.PIPER_BIN and Path(config.PIPER_BIN).exists():
        return config.PIPER_BIN
    exe = "piper.exe" if sys.platform == "win32" else "piper"
    local = Path(sys.executable).parent / exe
    if local.exists():
        return str(local)
    return shutil.which("piper")


def ffmpeg_bin() -> str | None:
    if config.FFMPEG_BIN and Path(config.FFMPEG_BIN).exists():
        return config.FFMPEG_BIN
    for cand in (config.TOOLS_DIR / "ffmpeg" / "bin" / "ffmpeg.exe",
                 config.TOOLS_DIR / "ffmpeg" / "bin" / "ffmpeg"):
        if cand.exists():
            return str(cand)
    return shutil.which("ffmpeg")


def available() -> dict:
    return {
        "edge": True,
        "piper": bool(piper_bin() and Path(config.PIPER_MODEL).exists()),
        "piper_bin": piper_bin(),
        "piper_model": config.PIPER_MODEL,
        "ffmpeg": ffmpeg_bin(),
        "engine": config.TTS_ENGINE,
    }


def _synth_piper(text: str, path: Path) -> bool:
    bin_path = piper_bin()
    model = Path(config.PIPER_MODEL)
    if not bin_path or not model.exists():
        return False
    ffmpeg = ffmpeg_bin()
    wav = path.with_suffix(".wav")
    try:
        proc = subprocess.run(  # noqa: S603
            [bin_path, "--model", str(model), "--output_file", str(wav)],
            input=text.encode("utf-8"), capture_output=True, timeout=180,
        )
        if proc.returncode != 0 or not wav.exists() or wav.stat().st_size < 512:
            log.warning("piper failed: %s", proc.stderr[-300:])
            return False
        if ffmpeg:
            subprocess.run(  # noqa: S603
                [ffmpeg, "-y", "-i", str(wav), "-codec:a", "libmp3lame", "-b:a", "64k", str(path)],
                capture_output=True, timeout=120,
            )
        else:
            path.write_bytes(wav.read_bytes())
        return path.exists() and path.stat().st_size > 512
    except Exception as exc:  # noqa: BLE001
        log.warning("piper exception: %s", exc)
        return False
    finally:
        if wav.exists() and path.exists() and path.suffix == ".mp3":
            wav.unlink(missing_ok=True)


# --- public API -------------------------------------------------------------

async def synthesise(text: str, voice: str | None = None, rate: str = "+0%") -> "config.Path":
    voice = resolve(voice)
    path = cache_path(text, voice, rate)
    if path.exists() and path.stat().st_size > 512:
        return path

    engine = (config.TTS_ENGINE or "auto").lower()
    if engine in ("auto", "edge"):
        try:
            comm = edge_tts.Communicate(text, voice, rate=rate)
            await comm.save(str(path))
            log.info("tts edge %s %.1f KB", path.name, path.stat().st_size / 1024)
            return path
        except Exception as exc:  # noqa: BLE001
            if engine == "edge":
                raise
            log.warning("edge tts unavailable (%s), falling back to piper", exc)

    if engine in ("auto", "piper") and _synth_piper(text, path):
        log.info("tts piper %s %.1f KB", path.name, path.stat().st_size / 1024)
        return path

    raise RuntimeError("no TTS engine available: Edge TTS unreachable and Piper not installed")
