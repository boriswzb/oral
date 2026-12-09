"""Import the latest episodes of a podcast RSS feed into the news library.

Usage:
    python scripts/fetch_news.py --feed https://feeds.npr.org/500005/podcast.xml --count 3
    python scripts/fetch_news.py --feed <url> --count 2 --length 300 --source "NPR News Now"
"""
from __future__ import annotations

import argparse
import html
import re
import sys
import time

import httpx

BASE = "http://127.0.0.1:8770"


def parse_feed(xml: str) -> list[dict]:
    items = re.findall(r"<item>(.*?)</item>", xml, flags=re.S) or re.findall(r"<entry>(.*?)</entry>", xml, flags=re.S)
    out = []
    for it in items:
        m = re.search(r'<enclosure[^>]+url="([^"]+)"', it)
        if not m:
            continue
        t = re.search(r"<title>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", it, flags=re.S)
        out.append({"title": html.unescape(t.group(1).strip()) if t else "", "url": normalise_url(m.group(1))})
    return out


def normalise_url(u: str) -> str:
    u = html.unescape(u).strip()
    # Spotify/podtrac tracking prefix: keep the real URL after /e/
    m = re.match(r"https?://prfx\.byspotify\.com/e/(.+)$", u)
    if m:
        u = m.group(1)
        if not u.startswith("http"):
            u = "https://" + u
    return u


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--feed", required=True)
    ap.add_argument("--count", type=int, default=3)
    ap.add_argument("--length", type=float, default=0, help="trim each clip to N seconds (0 = keep whole)")
    ap.add_argument("--start", type=float, default=0)
    ap.add_argument("--source", default="")
    args = ap.parse_args()

    feed = httpx.get(args.feed, timeout=60, follow_redirects=True,
                     headers={"User-Agent": "Mozilla/5.0 exam-console"}).text
    episodes = parse_feed(feed)[: args.count]
    print(f"feed ok, {len(episodes)} episodes")
    for ep in episodes:
        print(f"downloading {ep['title'][:70]!r}")
        try:
            audio = httpx.get(ep["url"], timeout=180, follow_redirects=True,
                              headers={"User-Agent": "Mozilla/5.0 exam-console"})
            audio.raise_for_status()
        except Exception as exc:  # noqa: BLE001
            print("  download failed:", exc)
            continue
        files = {"file": ("episode.mp3", audio.content, "audio/mpeg")}
        data = {"title": ep["title"], "source": args.source,
                "start": str(args.start), "length": str(args.length)}
        t0 = time.time()
        r = httpx.post(f"{BASE}/api/news", files=files, data=data, timeout=900)
        if r.status_code != 200:
            print("  import failed:", r.status_code, r.text[:200])
            continue
        item = r.json()["item"]
        print(f"  -> {item['id']} {item['duration']}s status={item['status']} ({time.time()-t0:.0f}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
