"""Weekly news collector: pull the newest episode of each brand feed, cut to ~5 minutes, import.

Usage:
    python scripts/weekly.py                     # this week, 1 clip per brand
    python scripts/weekly.py --per-brand 2       # two newest per brand
    python scripts/weekly.py --days 8 --brands BBC,CBC
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import sys
import time
from email.utils import parsedate_to_datetime
from pathlib import Path

import httpx

BASE = "http://127.0.0.1:8770"
ROOT = Path(__file__).resolve().parent.parent
REGISTRY = Path(__file__).resolve().parent / "feeds.json"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) exam-console/1.0"}


def normalise_url(u: str) -> str:
    u = html.unescape(u).strip()
    m = re.match(r"https?://prfx\.byspotify\.com/e/(.+)$", u)
    if m:
        u = m.group(1)
        if not u.startswith("http"):
            u = "https://" + u
    return u


def parse(xml: str) -> list[dict]:
    out = []
    for block in re.findall(r"<item>([\s\S]*?)</item>", xml):
        enc = re.search(r'<enclosure[^>]+url="([^"]+)"', block)
        if not enc:
            continue
        title = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", block, flags=re.S)
        date = re.search(r"<pubDate>(.*?)</pubDate>", block)
        try:
            ts = parsedate_to_datetime(date.group(1).strip()).timestamp() if date else 0.0
        except Exception:  # noqa: BLE001
            ts = 0.0
        out.append({
            "title": html.unescape(title.group(1).strip()) if title else "",
            "url": normalise_url(enc.group(1)),
            "ts": ts,
        })
    return out


def existing_titles() -> set[str]:
    try:
        boot = httpx.get(f"{BASE}/api/bootstrap", timeout=30).json()
        return {n["title"][:60].lower() for n in boot.get("news", [])}
    except Exception:  # noqa: BLE001
        return set()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-brand", type=int, default=1)
    ap.add_argument("--days", type=int, default=8)
    ap.add_argument("--brands", default="")
    args = ap.parse_args()

    feeds = json.loads(REGISTRY.read_text(encoding="utf-8"))["feeds"]
    wanted = {b.strip().upper() for b in args.brands.split(",") if b.strip()}
    if wanted:
        feeds = [f for f in feeds if f["brand"].upper() in wanted]

    have = existing_titles()
    cutoff = time.time() - args.days * 86400
    week = dt.date.today().isocalendar()
    week_tag = f"{week[0]}-W{week[1]:02d}"
    print(f"collecting week {week_tag}, {len(feeds)} feeds, per_brand={args.per_brand}")

    total = 0
    for f in feeds:
        try:
            xml = httpx.get(f["feed"], timeout=60, follow_redirects=True, headers=UA).text
        except Exception as exc:  # noqa: BLE001
            print(f"[{f['brand']}] feed failed: {exc}")
            continue
        eps = parse(xml)
        recent = [e for e in eps if e["ts"] >= cutoff] or eps[:1]
        recent = recent[: args.per_brand]
        if not recent:
            print(f"[{f['brand']}] no episodes")
            continue
        for ep in recent:
            title = f"{f['brand']} · {ep['title'][:90]}"
            if title[:60].lower() in have:
                print(f"[{f['brand']}] skip existing: {ep['title'][:60]}")
                continue
            print(f"[{f['brand']}] downloading {ep['title'][:70]!r}")
            try:
                audio = httpx.get(ep["url"], timeout=300, follow_redirects=True, headers=UA)
                audio.raise_for_status()
            except Exception as exc:  # noqa: BLE001
                print(f"   download failed: {exc}")
                continue
            t0 = time.time()
            try:
                r = httpx.post(
                    f"{BASE}/api/news",
                    files={"file": ("ep.mp3", audio.content, "audio/mpeg")},
                    data={"title": title, "source": f["brand"],
                          "start": str(f.get("start", 0)), "length": str(f.get("length", 0))},
                    timeout=1200,
                )
                r.raise_for_status()
            except Exception as exc:  # noqa: BLE001
                print(f"   import failed: {exc}")
                continue
            item = r.json()["item"]
            have.add(title[:60].lower())
            total += 1
            print(f"   -> {item['id']} {item['duration']}s status={item['status']} ({time.time()-t0:.0f}s)")
    print(f"done, imported {total} clips")
    return 0


if __name__ == "__main__":
    sys.exit(main())
