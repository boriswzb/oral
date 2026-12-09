"""Merge sample pitches written by the subagents into content/pitch_prompts.json."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "content" / "samples"
PROMPTS = ROOT / "content" / "pitch_prompts.json"

CJK = re.compile(r"[\u4e00-\u9fff]")

# the five timed sections of the reference script, with the word budget each one needs
# (10 minutes at a deliberately SLOW ~100 wpm: about 1,000 words, with margin)
RANGES = [(95, 118), (185, 215), (340, 405), (178, 205), (88, 112)]
SECTION_LABELS = [
    "0:00–1:00 开场钩子（60 秒）",
    "1:00–3:00 为什么重要（120 秒）",
    "3:00–7:00 具体怎么做（240 秒）",
    "7:00–9:00 可信证据（120 秒）",
    "9:00–10:00 收尾与下一步（60 秒）",
]


def main() -> int:
    data = json.loads(PROMPTS.read_text(encoding="utf-8"))
    by_id = {p["id"]: p for p in data}
    files = sorted(SAMPLES.glob("*.json"))
    if not files:
        print("no sample files in", SAMPLES)
        return 1

    total_ok = 0
    for path in files:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:  # noqa: BLE001
            print(f"!! {path.name}: unreadable JSON ({exc})")
            continue
        pid = payload.get("id") or path.stem
        target = by_id.get(pid)
        if not target:
            print(f"!! {path.name}: id {pid} not in pitch_prompts.json")
            continue
        paras = [p.strip() for p in (payload.get("paragraphs") or []) if p and p.strip()]
        counts = [len(p.split()) for p in paras]
        words = sum(counts)
        cjk = sum(len(CJK.findall(p)) for p in paras)
        flags = []
        if len(paras) != 5:
            flags.append(f"paragraphs={len(paras)}")
        for i, (lo, hi) in enumerate(RANGES):
            if i < len(counts) and not (lo <= counts[i] <= hi):
                flags.append(f"p{i + 1}={counts[i]}(want {lo}-{hi})")
        if cjk:
            flags.append(f"cjk={cjk}")
        target["sample_en"] = paras
        target["sample_sections"] = SECTION_LABELS
        target["sample_title"] = payload.get("title") or f"{target['title']} · 参考范文"
        target["sample_source"] = payload.get("source") or "AI 撰写 · 待重点复核"
        status = "OK " if not flags else "WARN"
        if not flags:
            total_ok += 1
        print(f"{status} {pid:14s} {words:4d}w  {counts}  {' '.join(flags)}")

    PROMPTS.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    have = [p["id"] for p in data if (p.get("sample_en") or [])]
    print(f"\nwritten. prompts with samples: {len(have)}/{len(data)} -> {have}")
    print("clean:", total_ok, "/", len(files))
    return 0


if __name__ == "__main__":
    sys.exit(main())
