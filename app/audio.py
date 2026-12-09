"""Audio decoding and prosody-ish statistics (pure numpy, no system ffmpeg)."""

from __future__ import annotations

import io
import wave
from pathlib import Path

import numpy as np

TARGET_SR = 16000
FRAME_SEC = 0.02
PAUSE_SEC = 0.35


def _read_wav_bytes(raw: bytes) -> tuple[np.ndarray, int]:
    with wave.open(io.BytesIO(raw), "rb") as wf:
        channels = wf.getnchannels()
        width = wf.getsampwidth()
        rate = wf.getframerate()
        frames = wf.readframes(wf.getnframes())
    if width == 2:
        data = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    elif width == 1:
        data = (np.frombuffer(frames, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif width == 4:
        data = np.frombuffer(frames, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        raise ValueError(f"unsupported sample width {width}")
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    return data, rate


def _decode_any(raw: bytes) -> tuple[np.ndarray, int]:
    try:
        return _read_wav_bytes(raw)
    except Exception:  # noqa: BLE001 - fall back to PyAV for webm/mp3/m4a
        import av

        container = av.open(io.BytesIO(raw))
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="flt", layout="mono", rate=TARGET_SR)
        chunks: list[np.ndarray] = []
        for frame in container.decode(stream):
            for out in resampler.resample(frame):
                chunks.append(out.to_ndarray().reshape(-1))
        if not chunks:
            raise ValueError("no audio frames decoded")
        return np.concatenate(chunks).astype(np.float32), TARGET_SR


def _resample(data: np.ndarray, rate: int, target: int = TARGET_SR) -> np.ndarray:
    if rate == target or data.size == 0:
        return data
    duration = data.size / rate
    n_out = int(duration * target)
    src_idx = np.linspace(0, data.size - 1, num=n_out)
    return np.interp(src_idx, np.arange(data.size), data).astype(np.float32)


def load_audio(raw: bytes) -> tuple[np.ndarray, int]:
    data, rate = _decode_any(raw)
    return _resample(data, rate), TARGET_SR


def write_wav(path: Path, data: np.ndarray, rate: int = TARGET_SR) -> None:
    pcm = np.clip(data, -1.0, 1.0)
    pcm = (pcm * 32767).astype("<i2")
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(rate)
        wf.writeframes(pcm.tobytes())


def stats(data: np.ndarray, rate: int = TARGET_SR) -> dict:
    """Energy-based speech/pause statistics. Robust to quiet laptop microphones."""
    if data.size == 0:
        return {"duration": 0.0, "speech_seconds": 0.0, "speech_ratio": 0.0,
                "pause_count": 0, "pause_seconds": 0.0, "longest_pause": 0.0,
                "mean_db": -99.0, "peak": 0.0, "clipping": 0.0}

    hop = max(1, int(rate * FRAME_SEC))
    n_frames = max(1, data.size // hop)
    trimmed = data[: n_frames * hop].reshape(n_frames, hop)
    rms = np.sqrt(np.mean(trimmed.astype(np.float64) ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(rms + 1e-9)

    loud = float(np.percentile(db, 95))
    floor = float(np.percentile(db, 10))
    threshold = max(floor + 8.0, loud - 25.0)
    voiced = db > threshold

    duration = data.size / rate
    speech_frames = int(voiced.sum())
    speech_seconds = speech_frames * FRAME_SEC
    speech_ratio = speech_seconds / duration if duration else 0.0

    # pause detection between voiced runs
    pauses: list[float] = []
    run = 0
    for v in voiced:
        if not v:
            run += 1
        else:
            if run:
                length = run * FRAME_SEC
                if length >= PAUSE_SEC:
                    pauses.append(length)
                run = 0
    pauses_seconds = float(sum(pauses))
    peak = float(np.max(np.abs(data)))
    clipping = float(np.mean(np.abs(data) > 0.985))

    return {
        "duration": round(duration, 2),
        "speech_seconds": round(speech_seconds, 2),
        "speech_ratio": round(speech_ratio, 3),
        "pause_count": len(pauses),
        "pause_seconds": round(pauses_seconds, 2),
        "longest_pause": round(max(pauses) if pauses else 0.0, 2),
        "mean_db": round(float(np.mean(db[voiced])) if voiced.any() else floor, 1),
        "peak": round(peak, 3),
        "clipping": round(clipping, 4),
    }


def waveform_peaks(data: np.ndarray, bins: int = 96) -> list[float]:
    """Downsampled absolute envelope for the UI."""
    if data.size == 0:
        return [0.0] * bins
    size = max(1, data.size // bins)
    trimmed = data[: size * bins]
    chunks = trimmed.reshape(-1, size)
    peaks = np.max(np.abs(chunks), axis=1)
    scale = float(np.max(peaks)) or 1.0
    return [round(float(p / scale), 3) for p in peaks]
