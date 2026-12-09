"""Smoke test: TTS -> ASR -> metrics, all local (TTS uses the free Edge endpoint)."""
import asyncio
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault("HF_HOME", os.path.join(ROOT, "models", "hf"))

import edge_tts  # noqa: E402


TEXT = (
    "So basically, what I'm trying to say is that the migration, um, it didn't go "
    "the way we planned. We had a couple of issues with the database, and honestly "
    "I think we should have tested it more thoroughly before the release."
)


async def list_voices():
    voices = await edge_tts.list_voices()
    want = {
        "en-US-AvaMultilingualNeural",
        "en-US-AndrewNeural",
        "en-GB-RyanNeural",
        "en-GB-SoniaNeural",
        "en-IN-PriyaNeural",
        "en-IN-PrabhatNeural",
        "en-AU-NatashaNeural",
        "en-AU-WilliamNeural",
        "en-US-JennyNeural",
        "en-US-BrianNeural",
    }
    have = {v["ShortName"] for v in voices}
    print("voices found:", len(have))
    for name in sorted(want):
        print(f"  {'OK ' if name in have else 'MISSING'} {name}")


async def synth(text, voice, rate, out):
    comm = edge_tts.Communicate(text, voice, rate=rate)
    await comm.save(out)


def main():
    os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
    mp3 = os.path.join(ROOT, "data", "_selftest.mp3")

    t0 = time.time()
    asyncio.run(list_voices())
    try:
        asyncio.run(synth(TEXT, "en-US-AvaMultilingualNeural", "+0%", mp3))
        print(f"tts ok {os.path.getsize(mp3)//1024} KB in {time.time()-t0:.1f}s")
    except Exception as exc:  # noqa: BLE001
        print("TTS FAILED:", type(exc).__name__, exc)
        return 1

    from faster_whisper import WhisperModel

    t1 = time.time()
    model = WhisperModel(
        "small.en",
        device="cpu",
        compute_type="int8",
        download_root=os.path.join(ROOT, "models", "whisper"),
        cpu_threads=6,
    )
    print(f"model loaded in {time.time()-t1:.1f}s")

    t2 = time.time()
    segments, info = model.transcribe(
        mp3, word_timestamps=True, vad_filter=True, beam_size=5, language="en"
    )
    segments = list(segments)
    dur = time.time() - t2
    text = " ".join(s.text.strip() for s in segments).strip()
    words = [w for s in segments for w in (s.words or [])]
    print(f"asr in {dur:.1f}s | audio {info.duration:.1f}s | rtf {dur/info.duration:.2f}")
    print("text:", text)
    print("words:", len(words), "| first:", words[0].word, round(words[0].start, 2), round(words[0].probability, 2))
    print("lang_prob:", round(info.language_probability, 3))

    ref = TEXT.replace(",", "").replace(".", "").split()
    print("ref words:", len(ref))
    json.dump(
        {
            "text": text,
            "duration": info.duration,
            "words": len(words),
            "asr_seconds": round(dur, 2),
            "min_prob": round(min(w.probability for w in words), 3) if words else None,
        },
        open(os.path.join(ROOT, "data", "_selftest.json"), "w", encoding="utf-8"),
        indent=2,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
