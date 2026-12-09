"""End-to-end check: import news -> outline -> retell -> score."""
import asyncio
import json
import sys
import time

import edge_tts
import httpx

BASE = "http://127.0.0.1:8770"
NEWS = (
    "European regulators have opened a formal review of foreign-made equipment used in 5G "
    "networks, according to documents published on Monday. The review covers radio access gear "
    "installed since 2021 and could lead to removal orders in member states that have not yet "
    "tightened their rules. Industry analysts say the process will take at least eighteen months "
    "and will probably focus on two vendors. Shares in several network operators fell three "
    "percent on the news. A spokesperson for one affected vendor said the company complies with "
    "local law and would cooperate fully. Consumer groups welcomed the move, arguing that "
    "security concerns have been unresolved for years, while operator associations warned that "
    "replacing equipment could cost more than two billion euros and delay rural coverage targets."
)
RETELL = (
    "So, the news is about European regulators reviewing foreign equipment in 5G networks. They "
    "published documents on Monday, and the review covers radio equipment installed since twenty "
    "twenty one. Some member states may have to remove equipment. Analysts say it will take about "
    "eighteen months. In my opinion, this is reasonable because security is important, but I also "
    "think operators will lose money and rural coverage will be delayed, which is a real problem "
    "for customers."
)


async def say(text, out, voice="en-US-AndrewNeural"):
    await edge_tts.Communicate(text, voice).save(out)


async def main():
    print("synthesising test audio…")
    await say(NEWS, "data/_t_news.mp3")
    await say(RETELL, "data/_t_retell.mp3")
    async with httpx.AsyncClient(timeout=300) as c:
        print("importing news…")
        t0 = time.time()
        with open("data/_t_news.mp3", "rb") as f:
            r = await c.post(f"{BASE}/api/news", files={"file": ("news.mp3", f, "audio/mpeg")},
                             data={"title": "EU opens review of foreign 5G equipment", "source": "test"})
        r.raise_for_status()
        item = r.json()["item"]
        print(f"  imported in {time.time()-t0:.1f}s: {item['title']} | {item['duration']}s | status={item['status']}")

        with open("data/_t_retell.mp3", "rb") as f:
            print("scoring retelling…")
            t0 = time.time()
            r = await c.post(f"{BASE}/api/retell",
                             files={"file": ("retell.mp3", f, "audio/mpeg")},
                             data={"news_id": item["id"], "part": "full"})
        r.raise_for_status()
        res = r.json()
        print(f"  scored in {time.time()-t0:.1f}s")
        fb = res["feedback"]
        print("  score:", fb.get("score"), "| band:", fb.get("band"), "| source:", fb.get("source"))
        print("  verdict:", fb.get("verdict"))
        print("  coverage:", sum(1 for x in res["coverage"] if x["hit"]), "/", len(res["coverage"]))
        print("  points:")
        for p in (item.get("points") or [])[:9]:
            print("   -", p.get("text"))
        print("  transcript:", (res["transcript"] or "")[:160])
        print("  opinion:", json.dumps(fb.get("opinion"), ensure_ascii=False)[:300])
        print("  fixes:", json.dumps(fb.get("language_fixes"), ensure_ascii=False)[:300])
        json.dump(res, open("data/_t_result.json", "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print("saved data/_t_result.json")


if __name__ == "__main__":
    asyncio.run(main())
