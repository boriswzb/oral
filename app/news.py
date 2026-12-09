"""News library: import a clip, transcribe it, build a must-cover outline."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import subprocess
import time
import uuid
from pathlib import Path

from . import asr, coach, config
from . import text as T

log = logging.getLogger("trainer.news")


def _load() -> list[dict]:
    if not config.NEWS_INDEX.exists():
        return []
    try:
        data = json.loads(config.NEWS_INDEX.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:  # noqa: BLE001
        return []


def _save(items: list[dict]) -> None:
    config.NEWS_INDEX.write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")


def all_items() -> list[dict]:
    """Newest clip date first, so the list reads like a timeline."""
    return sorted(_load(), key=lambda x: (x.get("date") or "", x.get("created", 0)), reverse=True)


def get(news_id: str) -> dict | None:
    return next((x for x in _load() if x.get("id") == news_id), None)


def public(item: dict) -> dict:
    """Whitelist only what the list needs: nothing that hints at the topic."""
    keep = ("id", "source", "brand", "week", "duration", "audio", "created", "status", "date")
    out = {k: item.get(k) for k in keep if k in item}
    out["display"] = display_label(item)
    return out


def display_label(item: dict) -> str:
    """e.g. '12月3日 · CBS' — no headline, so the list cannot hint at the topic."""
    import datetime as _dt

    raw = item.get("date") or ""
    day = ""
    for fmt in ("%Y-%m-%d", "%Y%m%d"):
        try:
            d = _dt.datetime.strptime(raw, fmt)
            day = f"{d.month}月{d.day}日"
            break
        except ValueError:
            continue
    if not day:
        ts = item.get("created")
        if ts:
            d = _dt.datetime.fromtimestamp(ts)
            day = f"{d.month}月{d.day}日"
    brand = (item.get("source") or "").strip() or "news"
    return f"{day} · {brand}" if day else brand


def ffmpeg() -> str:
    import shutil

    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    local = config.ROOT / "tools" / "ffmpeg" / "bin" / "ffmpeg.exe"
    if local.exists():
        return str(local)
    raise RuntimeError("ffmpeg not found (tools\\ffmpeg\\bin or PATH)")


def to_mp3(src: Path, dst: Path, start: float = 0.0, length: float = 0.0) -> None:
    cmd = [ffmpeg(), "-y", "-v", "error"]
    if start > 0:
        cmd += ["-ss", str(start)]
    cmd += ["-i", str(src)]
    if length > 0:
        cmd += ["-t", str(length)]
    cmd += ["-ac", "1", "-ar", "24000", "-b:a", "64k", str(dst)]
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr.decode("utf-8", "replace")[:300])


def _ffprobe() -> str | None:
    probe = Path(ffmpeg()).with_name("ffprobe.exe")
    return str(probe) if probe.exists() else None


def duration_of(path: Path) -> float:
    probe = _ffprobe()
    if not probe:
        return 0.0
    try:
        out = subprocess.run(
            [probe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(path)],
            capture_output=True, timeout=30,
        ).stdout.decode("utf-8", "replace").strip()
        return round(float(out.splitlines()[0]), 2)
    except Exception:  # noqa: BLE001
        return 0.0


def _fallback_outline(transcript: str) -> dict:
    sentences = T.sentence_split(transcript)
    points = [{"text": s.strip(), "keywords": T.words(s)[:4]} for s in sentences[:9]]
    numbers = re.findall(r"\b\d[\d,\.]*%?\b", transcript)[:8]
    return {
        "summary": " ".join(sentences[:4]),
        "points": points,
        "key_facts": numbers,
        "angles": [],
        "hard_words": [],
        "topic": "news",
        "source": "local",
    }


async def build(item_id: str, transcript: str, title: str) -> dict:
    outline = await coach.news_outline(transcript, title)
    if not outline:
        outline = _fallback_outline(transcript)
    items = _load()
    for it in items:
        if it["id"] == item_id:
            it.update({
                "transcript": transcript,
                "summary": outline.get("summary", ""),
                "points": outline.get("points", []),
                "key_facts": outline.get("key_facts", []),
                "angles": outline.get("angles", []),
                "hard_words": outline.get("hard_words", []),
                "topic": outline.get("topic", ""),
                "outline_source": outline.get("source", "deepseek"),
            })
            break
    _save(items)
    return next(i for i in items if i["id"] == item_id)


async def import_bytes(raw: bytes, filename: str, title: str = "", source: str = "",
                       start: float = 0.0, length: float = 0.0, date: str = "") -> dict:
    news_id = "n_" + uuid.uuid4().hex[:8]
    suffix = Path(filename).suffix.lower() or ".mp3"
    # source and output must never share a path, or ffmpeg refuses to write
    src = config.NEWS_DIR / f"{news_id}_src{suffix}"
    src.write_bytes(raw)
    dst = config.NEWS_DIR / f"{news_id}.mp3"
    try:
        await asyncio.to_thread(to_mp3, src, dst, start, length)
        src.unlink(missing_ok=True)
    except Exception as exc:  # noqa: BLE001
        log.warning("transcode failed: %s", exc)
        dst = src

    dur = await asyncio.to_thread(duration_of, dst if dst.exists() else src)
    import datetime as _dt

    iso = _dt.date.today().isocalendar()
    meta = {
        "id": news_id,
        "title": (title or Path(filename).stem)[:160],
        "source": source,
        "brand": source,
        "week": f"{iso[0]}-W{iso[1]:02d}",
        "date": (date or "").strip(),
        "duration": round(dur, 1),
        "audio": dst.name if dst.exists() else src.name,
        "created": time.time(),
        "transcript": "",
        "points": [],
        "key_facts": [],
        "status": "transcribing",
    }
    items = _load()
    items.append(meta)
    _save(items)

    try:
        result = await asyncio.to_thread(asr.transcribe, config.NEWS_DIR / meta["audio"])
        transcript = result.get("text", "").strip()
        items = _load()
        for it in items:
            if it["id"] == news_id:
                it["status"] = "ready" if transcript else "empty"
                it["transcript"] = transcript
                it["segments"] = result.get("segments", [])
        _save(items)
        if transcript:
            return await build(news_id, transcript, meta["title"])
        return get(news_id) or meta
    except Exception as exc:  # noqa: BLE001
        log.exception("news transcribe failed")
        items = _load()
        for it in items:
            if it["id"] == news_id:
                it["status"] = "error"
                it["error"] = str(exc)[:200]
        _save(items)
        return get(news_id) or meta


def delete(news_id: str) -> bool:
    items = _load()
    keep = []
    for it in items:
        if it["id"] == news_id:
            for name in {it.get("audio"), f"{it['id']}.mp3", f"{it['id']}.wav"}:
                if name:
                    (config.NEWS_DIR / name).unlink(missing_ok=True)
        else:
            keep.append(it)
    _save(keep)
    return len(keep) != len(items)


def stats() -> dict:
    items = _load()
    ready = [i for i in items if i.get("status") == "ready"]
    return {"count": len(items), "ready": len(ready),
            "minutes": round(sum(i.get("duration", 0) for i in ready) / 60, 1)}


async def ensure_model_retell(news_id: str) -> dict:
    """One reference retelling per clip, generated on first request and cached."""
    item = get(news_id)
    if not item:
        raise KeyError(news_id)
    if item.get("model_retell"):
        return {"text": item["model_retell"], "cached": True}
    result = await coach.model_retell(
        title=item.get("title", ""),
        points=[p.get("text", "") for p in item.get("points", [])],
        transcript=item.get("transcript", ""),
    )
    if not result or not result.get("retell"):
        return {"text": "", "cached": False, "error": "生成失败，检查 DeepSeek 配置"}
    text = result["retell"].strip()
    items = _load()
    for it in items:
        if it["id"] == news_id:
            it["model_retell"] = text
            break
    _save(items)
    return {"text": text, "cached": False}
