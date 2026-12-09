"""Import the English Chengdu pitch from the docx into the city prompt as a sample."""
import json
import re
import sys
from pathlib import Path

import docx

DOCX = Path(r"C:\Users\Admin\Downloads\成都介绍_宣讲稿_五段式 (1).docx")
PROMPTS = Path(__file__).resolve().parent.parent / "content" / "pitch_prompts.json"


def parse_english(paragraphs: list[str]) -> list[str]:
    # start after the "English Script" heading
    start = next((i for i, t in enumerate(paragraphs) if "english script" in t.lower()), None)
    if start is None:
        return []
    sections: list[list[str]] = []
    current: list[str] = []
    for text in paragraphs[start + 1:]:
        t = text.strip()
        if not t:
            continue
        # stop if a Chinese section starts again
        if re.match(r"^[一二三四五六七八九十]+、", t):
            break
        if re.match(r"^\(\d\)\s", t):          # section header
            if current:
                sections.append(current)
            current = []
            continue
        if re.match(r"^About\s+[\d\s]+words", t, re.I):   # delivery note
            continue
        current.append(t)
    if current:
        sections.append(current)
    return [" ".join(sec).strip() for sec in sections if sec]


def main() -> int:
    doc = docx.Document(str(DOCX))
    paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
    parts = parse_english(paragraphs)
    if not parts:
        print("no English section found")
        return 1
    words = sum(len(p.split()) for p in parts)
    print(f"sections: {len(parts)} | words: {words}")
    for i, p in enumerate(parts, 1):
        print(f"  [{i}] {len(p.split()):3d}w  {p[:90]}…")

    data = json.loads(PROMPTS.read_text(encoding="utf-8"))
    city = next((p for p in data if p["id"] == "pp_city"), None)
    if not city:
        print("pp_city not found")
        return 1
    city["sample_en"] = parts
    city["sample_title"] = "成都 · 10 分钟英文宣讲稿（五段式）"
    city["sample_source"] = "成都介绍_宣讲稿_五段式.docx"
    PROMPTS.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print("written to", PROMPTS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
