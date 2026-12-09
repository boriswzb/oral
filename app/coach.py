"""LLM layer (DeepSeek official API) — written for the 45-minute oral exam."""

from __future__ import annotations

import json
import logging
import re

import httpx

from . import config

log = logging.getLogger("trainer.coach")

SYSTEM = """You are an examiner and coach for a Chinese telecom engineer working in Egypt.
He is taking his company's 45-minute oral English assessment, which has three parts:
1) listening: a 5-minute BBC/VOA news clip, then 5 minutes retelling it and giving his own view;
2) pitching: 10 minutes to pitch something to a client (either a topic assigned by judges such as
   "introduce a steak / your city / a piece of art", or his own client-facing material);
3) Q&A: 15 minutes where judges question him as if they were the client.

Rules:
- Be a strict examiner, not a cheerleader. Score what he actually said.
- Quote his exact words whenever you point at a problem.
- At most three fixes per response, ordered by impact on his score.
- Every correction comes with natural spoken English an engineer could really say to a client.
- Chinese for explanation, English for examples, quotes and drills.
- Never invent facts about the news. If his retelling contradicts the source, flag it as a factual error.
- Never rewrite his whole answer; he must do the speaking.
"""

OUTLINE_SCHEMA = """Return STRICT JSON only:
{
 "summary": "<3-5 sentence neutral summary of the clip, plain English, no opinions>",
 "points": [{"text": "<one core point the retelling must include>", "keywords": ["<2-4 words a listener would say>"]}],
 "key_facts": ["<up to 8 concrete facts: numbers, names, organisations, dates>"],
 "angles": ["<3-4 opinion angles a thoughtful speaker could take>"],
 "hard_words": ["<up to 8 words/phrases that are hard to catch by ear>"],
 "topic": "<one short tag, e.g. tech policy / energy / telecom>"
}
Make 7-9 points. Points must be extractable facts, not vague themes."""

RETELL_SCHEMA = """Return STRICT JSON only:
{
 "band": "B1" | "B2" | "C1",
 "score": <0-100 integer>,
 "verdict": "<one Chinese sentence: what decides this score>",
 "coverage": [{"point": "<point text>", "hit": true|false, "evidence": "<his words, or empty if missed>"}],
 "factual_errors": [{"said": "<his claim>", "actually": "<what the source says>"}],
 "summary_quality": {"complete": true|false, "note": "<Chinese: did he cover who/what/why/so-what>"},
 "opinion": {"present": true|false, "stance": "<his position>", "reason": "<his reason>",
             "example": "<his example, empty if none>", "strength": "weak|ok|strong",
             "note": "<Chinese: what is missing to make it persuasive>"},
 "language_fixes": [{"quote": "<his words>", "issue": "<Chinese grammar/vocab point>", "better": "<natural English>"}],
 "upgrade": {"original": "<one of his sentences>", "improved": "<B2+ version, same meaning>"},
 "next_drill": "<one 20-second speaking task>"
}"""

PITCH_SCHEMA = """Return STRICT JSON only:
{
 "band": "B1" | "B2" | "C1",
 "score": <0-100 integer>,
 "verdict": "<one Chinese sentence>",
 "points": [{"point": "<must-cover point>", "hit": true|false, "evidence": "<his words, empty if missed>"}],
 "sections": [{"label": "<section>", "target_sec": <int>, "actual_sec": <int>,
               "verdict": "short|on time|long", "note": "<Chinese, one line>"}],
 "structure": {"opening": "<Chinese: hook and roadmap present?>", "transitions": "<Chinese>",
               "close": "<Chinese: is there a clear ask / next step?>"},
 "audience_fit": "<Chinese: would a client buy this? what is too technical or too vague>",
 "delivery": {"pace": "<Chinese>", "fillers": "<Chinese>", "clarity": "<Chinese>"},
 "language_fixes": [{"quote": "<his words>", "issue": "<Chinese>", "better": "<natural English>"}],
 "client_questions": ["<3 questions the judges are most likely to ask about this pitch>"],
 "next_drill": "<one concrete fix for the next run>"
}"""

PITCH_OUTLINE_SCHEMA = """Return STRICT JSON only:
{"title": "<short title, English>",
 "audience": "<who he is talking to, English>",
 "points": ["<5-8 things a strong 10-minute pitch must cover, each one line, English>"],
 "sections": [{"label": "<English section name>", "target_sec": <int>}]}
The sections must add up to about 600 seconds."""

QA_SCHEMA = """Return STRICT JSON only:
{"reaction": "<one short sentence as the client, reacting to his answer>",
 "question": "<your next question, under 30 words; if he was vague, press for a number or an example>",
 "pressure": "low|medium|high",
 "hint": "<optional Chinese one-liner: what a strong answer needs; empty if none>"}"""

DEBRIEF_SCHEMA = """Return STRICT JSON only:
{
 "band": "B1" | "B2" | "C1",
 "score": <0-100>,
 "verdict": "<one Chinese sentence>",
 "strengths": ["<2 concrete things, quoting him>"],
 "weaknesses": ["<3 things that would lose marks in a real exam>"],
 "language_fixes": [{"quote": "<his words>", "issue": "<Chinese>", "better": "<English>"}],
 "client_confidence": "<Chinese: did he sound like someone a client would trust? why>",
 "next_drill": "<one task for tomorrow>"
}"""

WORD_SCHEMA = """Return STRICT JSON only:
{"word": "<lowercase headword>", "ipa": "<IPA, e.g. /ˈtærɪf/>", "pos": "<n./v./adj./phr.>",
 "zh": "<one short Chinese gloss, max 12 chars>",
 "en": "<one plain-English definition, under 20 words>",
 "in_context": "<how it is used in this sentence, one short Chinese clause, empty if not applicable>",
 "example": "<one short example sentence a business English speaker would say>"}"""


def configured() -> bool:
    return bool(config.api_key())


async def _post(payload: dict) -> dict:
    key = config.api_key()
    if not key:
        raise RuntimeError("no API key")
    url = config.coach_base_url().rstrip("/") + "/chat/completions"
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=config.COACH_TIMEOUT) as client:
        resp = await client.post(url, headers=headers, json=payload)
        if resp.status_code >= 400:
            raise RuntimeError(f"DeepSeek {resp.status_code}: {resp.text[:300]}")
        return resp.json()


def _extract_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start, end = text.find("{"), text.rfind("}")
        if start >= 0 and end > start:
            return json.loads(text[start:end + 1])
        raise


async def _ask(user: str, *, schema_hint: str = "", temperature: float = 0.4,
               max_tokens: int = 1400) -> dict:
    data = await _post({
        "model": config.coach_model(),
        "messages": [
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": user + ("\n\n" + schema_hint if schema_hint else "")},
        ],
        "response_format": {"type": "json_object"},
        "temperature": temperature,
        "max_tokens": max_tokens,
    })
    parsed = _extract_json(data["choices"][0]["message"]["content"])
    parsed["source"] = "deepseek"
    return parsed


async def news_outline(transcript: str, title: str) -> dict | None:
    if not configured():
        return None
    try:
        return await _ask(
            f"Title: {title}\nTranscript of the news clip:\n{transcript[:12000]}",
            schema_hint=OUTLINE_SCHEMA, temperature=0.2,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("news outline failed: %s", exc)
        return None


async def retell_review(*, news: dict, transcript: str, metrics: dict,
                        part: str = "full") -> dict | None:
    if not configured():
        return None
    points = "\n".join(f"- {p['text']}" for p in news.get("points", []))
    facts = "; ".join(news.get("key_facts", [])[:8])
    try:
        return await _ask(
            f"""TASK: he listened to a news clip once and is now retelling it and giving his own view.
Clip title: {news.get('title')}
Must-cover points:
{points}
Key facts: {facts}
What he actually said ({part}):
{transcript!r}

Acoustic measures (trust these numbers):
{json.dumps({k: metrics.get(k) for k in ('words','wpm','duration','pause_count','longest_pause','fillers','filler_examples')}, ensure_ascii=False)}

Judge: did he cover the points, get facts right, and does the opinion have stance + reason + example?""",
            schema_hint=RETELL_SCHEMA,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("retell review failed: %s", exc)
        return None


async def pitch_review(*, pitch: dict, transcript: str, metrics: dict) -> dict | None:
    if not configured():
        return None
    sections = "\n".join(
        f"- {s['label']} (target {s['target_sec']}s)" for s in pitch.get("sections", [])
    )
    must = pitch.get("key_points") or []
    must_block = ("Must-cover points for this topic:\n" + "\n".join(f"- {p}" for p in must) + "\n"
                  if must else "No fixed point list — judge the content on its own merits.\n")
    timing = json.dumps(metrics.get("sections", []), ensure_ascii=False)
    try:
        return await _ask(
            f"""TASK: 10-minute spoken pitch, judges stop him at 10:00.
Topic: {pitch.get('title')}
Audience: {pitch.get('audience', 'client')}
Planned sections:
{sections}
Planned talking points:
{pitch.get('outline', '')[:1500]}

{must_block}
Actual timing per section: {timing}
What he actually said:
{transcript[:9000]}

Acoustic: {json.dumps({k: metrics.get(k) for k in ('words','wpm','fillers','filler_examples','longest_pause')}, ensure_ascii=False)}

Judge it as the client in the room: did he cover each must-cover point (quote his words when he did),
is the structure and timing sound, is it audience-appropriate, and how was the delivery?""",
            schema_hint=PITCH_SCHEMA, max_tokens=1600,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("pitch review failed: %s", exc)
        return None


async def pitch_outline_from_text(text: str, title: str = "") -> dict | None:
    """Turn an uploaded script or notes into key points and a section plan."""
    if not configured():
        return None
    try:
        return await _ask(
            f"Title hint: {title or '(none)'}\nMaterial written by the speaker:\n{text[:9000]}\n\n"
            "Extract what a 10-minute spoken pitch on this material must cover, and a section plan.",
            schema_hint=PITCH_OUTLINE_SCHEMA, temperature=0.3, max_tokens=900,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("pitch outline failed: %s", exc)
        return None


async def qa_turn(*, persona: dict, pitch: dict | None, history: list[dict], turn: int) -> dict | None:
    if not configured():
        return None
    convo = "\n".join(
        f"{'Client' if h['role'] == 'judge' else 'Candidate'}: {h['text']}" for h in history[-10:]
    )
    material = ""
    if pitch:
        material = (f"He pitched: {pitch.get('title')} to {pitch.get('audience', 'a client')}. "
                    f"Talking points: {pitch.get('outline', '')[:900]}")
    try:
        return await _ask(
            f"""You are {persona.get('name')} ({persona.get('role')}). {material}
This is the 15-minute client Q&A of his exam; turn {turn}.
Conversation so far:
{convo if convo else '(he has just finished pitching)'}

Ask like a real client: money, risk, timeline, integration, competitors, "what happens if it fails".
Vary the pressure. Never ask two questions at once.""",
            schema_hint=QA_SCHEMA, temperature=0.8, max_tokens=400,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("qa turn failed: %s", exc)
        return None


async def qa_debrief(*, history: list[dict], pitch: dict | None) -> dict | None:
    if not configured():
        return None
    convo = "\n".join(
        f"{'Client' if h['role'] == 'judge' else 'Candidate'}: {h['text']}" for h in history
    )
    try:
        return await _ask(
            f"""TASK: full 15-minute client Q&A just finished. Material pitched: {pitch.get('title') if pitch else 'none'}.
Transcript:
{convo[:12000]}

Give the result a real examiner would give, and the three things that cost him the most marks.""",
            schema_hint=DEBRIEF_SCHEMA,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("qa debrief failed: %s", exc)
        return None


async def word_lookup(word: str, sentence: str = "") -> dict | None:
    """Dictionary entry for a single word, explained in Chinese, for learners."""
    if not configured():
        return None
    try:
        return await _ask(
            f"Word: {word}\nIt appears in this sentence: {sentence[:300]}\n"
            "Explain it for a Chinese engineer preparing for an oral exam. "
            "Give the meaning in this context, not every possible meaning.",
            schema_hint=WORD_SCHEMA, temperature=0.2, max_tokens=300,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("word lookup failed: %s", exc)
        return None


MODEL_RETELL_SCHEMA = """Return STRICT JSON only:
{"retell": "<a model answer of 520-600 words, spoken register, no bullet points, no headings>"}"""


async def model_retell(*, title: str, points: list[str], transcript: str) -> dict | None:
    """One good reference retelling, so the learner can compare after trying."""
    if not configured():
        return None
    pts = "\n".join(f"- {p}" for p in points[:9])
    try:
        return await _ask(
            f"""Write ONE model answer for this exam task.

Task: listen to a 5-minute news clip once, then in five minutes retell the main content
and give your own view. Spoken register — what a senior engineer would actually say in an exam room.

Clip title: {title}
Must-cover points:
{pts}
What the clip actually said:
{transcript[:7000]}

Requirements:
- 520-600 words, roughly five minutes at a calm pace.
- First 2-3 sentences: what happened, who, when. No preamble like "This news is about".
- Then three or four concrete facts WITH the numbers and names.
- Then a clear opinion: stance, one reason, one concrete example or consequence.
- Finish with one forward-looking sentence, not a summary.
- Use natural spoken connectors (so, but, the point is, what worries me is), not essay language.
- Never mention that this is a model answer.""",
            schema_hint=MODEL_RETELL_SCHEMA, temperature=0.6, max_tokens=1800,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("model retell failed: %s", exc)
        return None


async def check_key() -> dict:
    if not configured():
        return {"ok": False, "reason": "no key configured"}
    try:
        data = await _post({
            "model": config.coach_model(),
            "messages": [{"role": "user", "content": "reply with the single word ok"}],
            "max_tokens": 5,
            "temperature": 0,
        })
        return {"ok": True, "model": config.coach_model(),
                "reply": data["choices"][0]["message"]["content"][:40]}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "reason": str(exc)[:200]}
