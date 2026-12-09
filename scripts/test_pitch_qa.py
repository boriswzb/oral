"""Exercise the pitch and Q&A flows with synthetic audio."""
import asyncio
import json

import edge_tts
import httpx

BASE = "http://127.0.0.1:8770"
PITCH_ANSWER = (
    "Thanks for having me. In the next ten minutes I want to cover three things: the problem with your "
    "current radio access network, what we propose, and what it costs. First, the problem. Your network "
    "carries forty percent more traffic than last year, but your energy bill grew faster than revenue. "
    "Second, the proposal. We replace the outdoor units with a dual-band massive MIMO radio, which cuts "
    "energy per gigabyte by about thirty percent in our tests. We have done this in two other markets. "
    "Third, cost. The equipment is capital intensive, but the payback is under three years at current "
    "tariffs. To close, I suggest a six-week pilot on twenty sites."
)
QA_ANSWER = (
    "That is a fair question. The payback calculation assumes your current tariff and a thirty percent "
    "energy saving, which we measured on twenty sites in a similar climate. If traffic grows slower than "
    "ten percent a year, payback moves to four years. The main risk is site access: if the landlord "
    "approvals take longer than two months, the rollout slips, and we would then phase it, starting with "
    "the busiest twenty sites."
)


async def say(text, out, voice="en-US-AndrewNeural"):
    await edge_tts.Communicate(text, voice).save(out)


async def main():
    await say(PITCH_ANSWER, "data/_t_pitch.mp3")
    await say(QA_ANSWER, "data/_t_qa.mp3")

    async with httpx.AsyncClient(timeout=600) as c:
        # 1) create a pitch
        sections = [
            {"label": "Opening / hook", "target_sec": 60},
            {"label": "Why it matters", "target_sec": 120},
            {"label": "How it works", "target_sec": 240},
            {"label": "Proof", "target_sec": 120},
            {"label": "Close & next step", "target_sec": 60},
        ]
        r = await c.post(f"{BASE}/api/pitches", json={
            "title": "Smart RAN for the New Capital", "audience": "customer CTO",
            "outline": "1. traffic +40% yoy\n2. energy bill grows faster than revenue\n"
                       "3. dual-band massive MIMO cuts kWh/GB by 30%\n4. payback under 3 years\n5. propose 6-week pilot on 20 sites",
            "sections": sections,
        })
        r.raise_for_status()
        pitch = r.json()["pitch"]
        print("pitch created:", pitch["id"], pitch["title"], "target", pitch["target_total"])

        # 2) run the pitch: marks at 0/55/150/330/480 (fake segment boundaries)
        marks = [
            {"label": "Opening / hook", "at": 0, "target_sec": 60},
            {"label": "Why it matters", "at": 55, "target_sec": 120},
            {"label": "How it works", "at": 150, "target_sec": 240},
            {"label": "Proof", "at": 330, "target_sec": 120},
            {"label": "Close & next step", "at": 480, "target_sec": 60},
        ]
        with open("data/_t_pitch.mp3", "rb") as f:
            r = await c.post(f"{BASE}/api/pitch/run",
                             files={"file": ("pitch.mp3", f, "audio/mpeg")},
                             data={"pitch_id": pitch["id"], "marks": json.dumps(marks)})
        r.raise_for_status()
        res = r.json()
        print("pitch score:", res["feedback"].get("score"), "band:", res["feedback"].get("band"))
        print("timing:", [(t["label"][:12], t["actual_sec"], t["wpm"]) for t in res["timing"]])
        print("verdict:", str(res["feedback"].get("verdict"))[:160])
        print("client questions:", res["feedback"].get("client_questions"))

        # 3) Q&A
        r = await c.post(f"{BASE}/api/qa/start", json={"persona_id": "procurement", "pitch_id": pitch["id"]})
        r.raise_for_status()
        qa = r.json()
        print("qa sid:", qa["session_id"], "| first q:", qa["question"][:90])
        with open("data/_t_qa.mp3", "rb") as f:
            r = await c.post(f"{BASE}/api/qa/turn",
                             files={"file": ("a.mp3", f, "audio/mpeg")},
                             data={"session_id": qa["session_id"]})
        r.raise_for_status()
        turn = r.json()
        print("turn ok. transcript:", turn["transcript"][:90])
        print("  next q:", turn["reply"]["question"][:110], "| pressure:", turn["reply"].get("pressure"))
        r = await c.post(f"{BASE}/api/qa/finish", json={"session_id": qa["session_id"]})
        r.raise_for_status()
        fin = r.json()
        print("debrief:", fin["feedback"].get("score"), fin["feedback"].get("band"),
              "|", str(fin["feedback"].get("verdict"))[:120])
        print("turns:", fin["turns"])


if __name__ == "__main__":
    asyncio.run(main())
