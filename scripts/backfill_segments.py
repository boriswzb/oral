"""Attach sentence-level segments to news items that were imported before subtitles existed."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import os

os.environ.setdefault("HF_HOME", str(Path(__file__).resolve().parent.parent / "models" / "hf"))

from app import asr, config, news  # noqa: E402


def main() -> int:
    items = news._load()
    changed = 0
    for it in items:
        if it.get("segments"):
            print(f"skip {it['id']} (already has {len(it['segments'])} segments)")
            continue
        audio = config.NEWS_DIR / (it.get("audio") or "")
        if not audio.exists():
            print(f"skip {it['id']} (audio missing)")
            continue
        print(f"transcribing {it['id']} {it['title'][:50]!r} ...", flush=True)
        result = asr.transcribe(audio)
        it["segments"] = result.get("segments", [])
        if not it.get("transcript"):
            it["transcript"] = result.get("text", "")
        changed += 1
        print(f"  -> {len(it['segments'])} segments")
    news._save(items)
    print(f"updated {changed} items")
    return 0


if __name__ == "__main__":
    sys.exit(main())
