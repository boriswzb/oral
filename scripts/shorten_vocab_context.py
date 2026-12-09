"""Shorten stored context sentences in every student's word bank to one sentence."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.main import _one_sentence  # noqa: E402

LIMIT = 180


def main() -> int:
    users_file = ROOT / "data" / "users.json"
    users = json.loads(users_file.read_text(encoding="utf-8")) if users_file.exists() else []
    total = 0
    for user in users:
        path = ROOT / "data" / "users" / user["id"] / "vocab.json"
        if not path.exists():
            continue
        items = json.loads(path.read_text(encoding="utf-8"))
        changed = 0
        for item in items:
            old = item.get("context") or ""
            new = _one_sentence(item.get("word", ""), old, LIMIT)
            if new != old:
                item["context"] = new
                changed += 1
        if changed:
            path.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"{user['name']}: {changed}/{len(items)} contexts shortened")
        total += changed
        if items:
            sample = items[0]
            print(f"   e.g. {sample['word']}: {sample.get('context', '')[:120]}")
    print("total changed:", total)
    return 0


if __name__ == "__main__":
    sys.exit(main())
