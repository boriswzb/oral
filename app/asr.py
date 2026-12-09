"""Local speech recognition (faster-whisper), configured per student."""

from __future__ import annotations

import logging
import threading

from . import config

log = logging.getLogger("trainer.asr")

_cache: dict[tuple, object] = {}
_order: list[tuple] = []
_lock = threading.Lock()


def load(force: bool = False):
    """Return a WhisperModel for the current student's settings (cached per config)."""
    cfg = config.asr_config()
    key = (cfg["model"], cfg["device"], cfg["compute"], cfg["threads"])
    with _lock:
        if key in _cache and not force:
            return _cache[key]
        from faster_whisper import WhisperModel

        log.info("loading whisper %s (%s/%s) threads=%s",
                 cfg["model"], cfg["device"], cfg["compute"], cfg["threads"])
        model = WhisperModel(
            cfg["model"],
            device=cfg["device"],
            compute_type=cfg["compute"],
            download_root=str(config.MODELS_DIR / "whisper"),
            cpu_threads=cfg["threads"],
        )
        _cache[key] = model
        _order.append(key)
        # keep at most two models resident: one config per student is enough in practice
        while len(_order) > 2:
            old = _order.pop(0)
            _cache.pop(old, None)
        return model


def warmup() -> None:
    try:
        load()
        log.info("whisper ready")
    except Exception as exc:  # noqa: BLE001
        log.exception("whisper warmup failed: %s", exc)


def probe() -> dict:
    """Try the current configuration and report what happened."""
    try:
        model = load(force=True)
        return {"ok": True, "model": config.asr_config()}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:300], "model": config.asr_config()}


def transcribe(path) -> dict:
    model = load()
    segments, info = model.transcribe(
        str(path),
        language="en",
        beam_size=5,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 300},
        word_timestamps=True,
        condition_on_previous_text=False,
    )
    words: list[dict] = []
    texts: list[str] = []
    segments_out: list[dict] = []
    for seg in segments:
        texts.append(seg.text.strip())
        segments_out.append({
            "start": round(float(seg.start), 2),
            "end": round(float(seg.end), 2),
            "text": seg.text.strip(),
        })
        for w in seg.words or []:
            words.append({
                "word": w.word.strip(),
                "start": round(w.start, 3),
                "end": round(w.end, 3),
                "prob": round(float(w.probability), 3),
            })
    return {
        "text": " ".join(t for t in texts if t).strip(),
        "segments": segments_out,
        "words": words,
        "duration": round(float(info.duration), 2),
        "language": info.language,
        "language_probability": round(float(info.language_probability), 3),
    }


def confidence(words: list[dict]) -> dict:
    """Intelligibility proxy: how sure the recogniser was about each word."""
    probs = [w["prob"] for w in words if w.get("prob") is not None]
    if not probs:
        return {"mean": None, "low": [], "low_ratio": None}
    mean = sum(probs) / len(probs)
    low = [w for w in words if w.get("prob", 1) < 0.55]
    return {
        "mean": round(mean, 3),
        "low": [{"word": w["word"], "prob": w["prob"], "at": w["start"]} for w in low][:12],
        "low_ratio": round(len(low) / len(words), 3),
    }
