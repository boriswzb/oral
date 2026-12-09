"""Deterministic scoring for the three exam parts."""

from __future__ import annotations

from . import text as T

IDEAL_WPM = (110, 165)


def clamp(x: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, x))


def pace_score(wpm: float) -> float:
    lo, hi = IDEAL_WPM
    if wpm <= 0:
        return 0.0
    if lo <= wpm <= hi:
        return 100.0
    if wpm < lo:
        return clamp(100 - (lo - wpm) * 1.8)
    return clamp(100 - (wpm - hi) * 1.1)


def pause_score(stats: dict) -> float:
    if not stats.get("duration"):
        return 0.0
    longest = stats.get("longest_pause", 0.0)
    ratio = stats.get("speech_ratio", 0.0)
    score = 100.0
    if longest > 2.5:
        score -= min(35.0, (longest - 2.5) * 12)
    if ratio < 0.55:
        score -= (0.55 - ratio) * 90
    if ratio > 0.97:
        score -= (ratio - 0.97) * 250
    return clamp(score)


def intelligibility(conf: dict) -> float | None:
    mean = conf.get("mean")
    if mean is None:
        return None
    low_ratio = conf.get("low_ratio") or 0.0
    return clamp(mean * 100 * 1.08 - low_ratio * 55)


def range_score(transcript: str) -> float:
    toks = T.words(transcript)
    if len(toks) < 10:
        return 0.0
    ttr = len(set(toks)) / len(toks)
    connectives = T.count_phrases(transcript, T.CONNECTIVES)
    long_words = sum(1 for w in toks if len(w) >= 8) / len(toks)
    return clamp(35 + ttr * 90 + min(20, connectives * 4) + long_words * 120)


def speech_metrics(*, asr: dict, stats: dict, conf: dict) -> dict:
    """Everything measurable without a human rater."""
    transcript = asr.get("text", "")
    toks = T.words(transcript)
    duration = stats.get("duration") or asr.get("duration") or 0.0
    speak_seconds = max(1.0, stats.get("speech_seconds") or duration)
    wpm = len(toks) / (duration / 60) if duration else 0.0
    articulation = len(toks) / (speak_seconds / 60) if speak_seconds else 0.0

    fillers = T.filler_hits(transcript)
    hedges = T.hedge_hits(transcript)
    sentences = T.sentence_split(transcript)
    avg_sentence = (sum(len(T.words(s)) for s in sentences) / len(sentences)) if sentences else 0.0
    per_100 = (len(fillers) / max(1, len(toks))) * 100

    comps = {
        "fluency": clamp(0.5 * pace_score(wpm) + 0.3 * pause_score(stats) + 0.2 * 100
                         - min(30.0, per_100 * 9)),
        "range": range_score(transcript),
    }
    intel = intelligibility(conf)
    if intel is not None:
        comps["pronunciation"] = intel
    weights = {"fluency": 0.4, "range": 0.25, "pronunciation": 0.35}
    total_w = sum(weights[k] for k in comps)
    local = sum(comps[k] * weights[k] for k in comps) / total_w

    return {
        "words": len(toks),
        "duration": round(duration, 2),
        "speech_seconds": round(speak_seconds, 2),
        "wpm": round(wpm, 1),
        "articulation_wpm": round(articulation, 1),
        "avg_sentence_words": round(avg_sentence, 1),
        "type_token_ratio": round(len(set(toks)) / len(toks), 3) if toks else 0.0,
        "fillers": len(fillers),
        "filler_examples": sorted(set(fillers))[:6],
        "hedges": len(hedges),
        "hedge_examples": sorted(set(hedges))[:8],
        "repeated_phrases": T.repeated_ngrams(transcript, 2, 2)[:6],
        "connectives": T.count_phrases(transcript, T.CONNECTIVES),
        "pause_count": stats.get("pause_count", 0),
        "pause_seconds": stats.get("pause_seconds", 0.0),
        "longest_pause": stats.get("longest_pause", 0.0),
        "speech_ratio": stats.get("speech_ratio", 0.0),
        "low_conf_words": [w["word"] for w in conf.get("low", [])][:10],
        "components": {k: round(v, 1) for k, v in comps.items()},
        "local_score": round(local, 1),
    }


def keyword_coverage(transcript: str, points: list[dict]) -> list[dict]:
    """Offline fallback: did he say anything that contains each point's keywords?"""
    spoken = set(T.words(transcript))
    out = []
    for p in points:
        keys = [T.normalise(k) for k in p.get("keywords", []) if k]
        keys = [k for k in keys if k]
        hit = any(k in spoken or (len(k.split()) > 1 and k in T.normalise(transcript)) for k in keys)
        out.append({"point": p.get("text", ""), "hit": hit, "evidence": ""})
    return out


def retell_score(*, metrics: dict, coverage: list[dict], opinion: dict | None = None) -> tuple[float, dict]:
    total = len(coverage) or 1
    covered = sum(1 for c in coverage if c["hit"])
    cov_ratio = covered / total
    comps = {
        "coverage": round(cov_ratio * 100, 1),
        "fluency": metrics["components"].get("fluency", 0),
        "range": metrics["components"].get("range", 0),
        "pronunciation": metrics["components"].get("pronunciation"),
    }
    weights = {"coverage": 0.4, "fluency": 0.25, "range": 0.2, "pronunciation": 0.15}
    usable = {k: v for k, v in comps.items() if v is not None}
    tw = sum(weights[k] for k in usable)
    local = sum(usable[k] * weights[k] for k in usable) / tw if tw else 0.0
    return round(local, 1), comps


def pitch_timing(*, marks: list[dict], duration: float, words: list[dict]) -> list[dict]:
    """marks: [{"label": str, "at": seconds}] in order. Clamped to the real duration."""
    if not marks or duration <= 0:
        return []
    clean = [m for m in marks if float(m.get("at", 0)) < duration - 1]
    if not clean:
        clean = [marks[0]]
    out = []
    for i, m in enumerate(clean):
        start = max(0.0, min(float(m.get("at", 0)), duration))
        end = min(float(clean[i + 1]["at"]), duration) if i + 1 < len(clean) else duration
        secs = max(0.1, end - start)
        span_words = [w for w in words if start <= w.get("start", 0) < end]
        out.append({
            "label": m.get("label", f"section {i+1}"),
            "target_sec": m.get("target_sec"),
            "actual_sec": round(secs, 1),
            "words": len(span_words),
            "wpm": round(len(span_words) / (secs / 60), 1) if secs else 0.0,
        })
    return out
