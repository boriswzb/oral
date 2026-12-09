"""Local oral-exam trainer — FastAPI app (listening retell / pitch / client Q&A)."""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool

from . import asr, audio, coach, config, ctx, news, report, scoring, store, tts, users
from . import text as T

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("trainer")

app = FastAPI(title="Oral Exam Trainer", docs_url="/api/docs")


_INITIALISED: set[str] = set()
_PUBLIC_PREFIXES = ("/static", "/media", "/api/login", "/api/logout", "/api/users", "/api/me",
                    "/api/docs", "/openapi.json", "/api/redoc")


@app.middleware("http")
async def auth_and_headers(request: Request, call_next):
    """Resolve the student from the signed cookie, then serve with no-cache assets."""
    path = request.url.path
    is_api = path.startswith("/api")
    public = path == "/" or any(path.startswith(p) for p in _PUBLIC_PREFIXES)
    if is_api and not public:
        uid = users.unsign(request.cookies.get(users.COOKIE, ""))
        if not uid or not users.get(uid):
            return JSONResponse({"detail": "login required"}, status_code=401)
        ctx.current_uid.set(uid)
        if uid not in _INITIALISED:
            store.init()
            _INITIALISED.add(uid)
    response = await call_next(request)
    if path.startswith("/static") or path.startswith("/media"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
    return response

PERSONAS = [
    {"id": "cto", "name": "Ahmed", "role": "客户方 CTO",
     "style": "technical, wants numbers and integration details", "voice": "en-US-AndrewNeural"},
    {"id": "procurement", "name": "Laila", "role": "采购总监",
     "style": "price, contract, competitors, 'why you and not Huawei/Nokia'", "voice": "en-GB-SoniaNeural"},
    {"id": "ops", "name": "Karim", "role": "运维负责人",
     "style": "skeptical, asks what breaks and who fixes it at 3am", "voice": "en-IN-PrabhatNeural"},
    {"id": "director", "name": "Nadia", "role": "项目总监",
     "style": "fast, interruptive, cares about timeline and risk", "voice": "en-US-AvaMultilingualNeural"},
]

QA_SESSIONS: dict[str, dict] = {}


@app.on_event("startup")
def startup() -> None:
    users.ensure_bootstrapped()
    for u in users.load_users():
        store.init_for(u["id"])
    if not coach.configured():
        log.warning("no DEEPSEEK_API_KEY - running in local-only scoring mode")
    threading.Thread(target=asr.warmup, daemon=True).start()


# ---------------------------------------------------------------- helpers
async def analyse(file: UploadFile) -> tuple[Path, dict, dict]:
    raw = await file.read()
    if len(raw) < 2000:
        raise HTTPException(400, "recording is empty or too short")
    data, rate = await run_in_threadpool(audio.load_audio, raw)
    stats = audio.stats(data, rate)
    if stats["duration"] < 1.0:
        raise HTTPException(400, "recording shorter than one second")
    path = config.rec_dir() / f"{uuid.uuid4().hex}.wav"
    audio.write_wav(path, data, rate)
    return path, data, stats


async def transcribe(path: Path) -> tuple[dict, dict]:
    meta = await run_in_threadpool(asr.transcribe, path)
    return meta, asr.confidence(meta["words"])


def local_retell_feedback(metrics: dict, coverage: list[dict], comps: dict) -> dict:
    missed = [c["point"] for c in coverage if not c["hit"]]
    return {
        "source": "local",
        "band": None,
        "score": round(metrics.get("local_score", 0)),
        "verdict": "本地评分（未接 DeepSeek）：只看覆盖点和流利度，观点结构没有评。",
        "coverage": coverage,
        "factual_errors": [],
        "summary_quality": {"complete": not missed, "note": f"漏了 {len(missed)} 个要点" if missed else "要点基本覆盖"},
        "opinion": {"present": False, "stance": "", "reason": "", "example": "",
                    "strength": "unknown", "note": "需要 DeepSeek 才能评观点结构"},
        "language_fixes": [],
        "upgrade": {},
        "next_drill": "把漏掉的要点用一句话各说一遍，再整段复述一次。",
        "components": comps,
    }


# ---------------------------------------------------------------- bootstrap
@app.get("/")
def index() -> FileResponse:
    return FileResponse(config.STATIC_DIR / "index.html")


# ---------------------------------------------------------------- accounts
class LoginBody(BaseModel):
    name: str
    pin: str = ""


class NewUserBody(BaseModel):
    name: str
    pin: str = ""


@app.get("/api/me")
def whoami(request: Request) -> dict:
    uid = users.unsign(request.cookies.get(users.COOKIE, ""))
    u = users.get(uid) if uid else None
    return {
        "user": users.public_user(u) if u else None,
        "app": {"name": config.APP_NAME, "version": config.APP_VERSION,
                "author": config.APP_AUTHOR, "basis": config.APP_BASIS},
    }


@app.post("/api/login")
def login(body: LoginBody, response: Response) -> dict:
    u = users.verify(body.name, (body.pin or "").strip())
    if not u:
        raise HTTPException(401, "名字或 PIN 不对")
    store.init_for(u["id"])
    _INITIALISED.add(u["id"])
    response.set_cookie(users.COOKIE, users.sign(u["id"]), httponly=True, samesite="lax",
                        max_age=60 * 60 * 24 * 365)
    return {"user": users.public_user(u)}


@app.post("/api/logout")
def logout(response: Response) -> dict:
    response.delete_cookie(users.COOKIE)
    return {"ok": True}


@app.get("/api/users")
def list_users() -> dict:
    return {"users": [users.public_user(u) for u in users.load_users()]}


@app.post("/api/users")
def new_user(body: NewUserBody) -> dict:
    try:
        u = users.create(users.clean_name(body.name), (body.pin or "").strip())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    store.init_for(u["id"])
    return {"user": users.public_user(u)}


class PasswordBody(BaseModel):
    old: str = ""
    new: str = ""


@app.post("/api/password")
def change_password(body: PasswordBody) -> dict:
    try:
        users.change_pin(ctx.current_uid.get(), (body.old or "").strip(), (body.new or "").strip())
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True}


@app.get("/api/bootstrap")
def bootstrap() -> dict:
    me = users.get(ctx.current_uid.get())
    return {
        "me": users.public_user(me) if me else None,
        "app": {
            "name": config.APP_NAME,
            "version": config.APP_VERSION,
            "author": config.APP_AUTHOR,
            "basis": config.APP_BASIS,
        },
        "exam": config.EXAM,
        "news": [news.public(n) for n in news.all_items()],
        "news_stats": news.stats(),
        "pitches": load_pitches(),
        "pitch_prompts": load_pitch_prompts(),
        "personas": PERSONAS,
        "voices": [{"id": k, "label": v} for k, v in tts.VOICES.items()],
        "coach": {"configured": coach.configured(), "model": config.coach_model()},
        "progress": store.summary(),
        "today": store.recent(8),
    }


# ---------------------------------------------------------------- news
@app.post("/api/news")
async def upload_news(
    file: UploadFile = File(...),
    title: str = Form(""),
    source: str = Form(""),
    start: float = Form(0.0),
    length: float = Form(0.0),
    date: str = Form(""),
) -> dict:
    raw = await file.read()
    if len(raw) < 5000:
        raise HTTPException(400, "file too small")
    item = await news.import_bytes(raw, file.filename or "clip.mp3", title, source, start, length, date)
    return {"item": news.public(item)}


class UrlBody(BaseModel):
    url: str
    title: str = ""
    source: str = ""


@app.post("/api/news/url")
async def news_from_url(body: UrlBody) -> dict:
    try:
        import yt_dlp
    except ImportError as exc:
        raise HTTPException(400, "yt-dlp not installed") from exc

    target = config.NEWS_DIR / f"_dl_{uuid.uuid4().hex[:6]}.%(ext)s"
    opts = {"format": "bestaudio/best", "outtmpl": str(target), "quiet": True,
            "noplaylist": True, "max_filesize": 120 * 1024 * 1024}
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(body.url, download=True)
            title = body.title or info.get("title", "")
        files = sorted(config.NEWS_DIR.glob(target.stem.replace("%(ext)s", "*")))
        if not files:
            raise RuntimeError("download produced no file")
        raw = files[0].read_bytes()
        name = files[0].name
        files[0].unlink(missing_ok=True)
        item = await news.import_bytes(raw, name, title, body.source or info.get("channel", ""))
        return {"item": news.public(item)}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"download failed: {exc}") from exc


@app.get("/api/news/{news_id}/reveal")
def news_reveal(news_id: str) -> dict:
    item = news.get(news_id)
    if not item:
        raise HTTPException(404, "not found")
    return {"transcript": item.get("transcript", ""), "summary": item.get("summary", ""),
            "points": item.get("points", []), "key_facts": item.get("key_facts", []),
            "angles": item.get("angles", []), "hard_words": item.get("hard_words", []),
            "segments": item.get("segments", [])}


@app.get("/api/news/{news_id}/model")
async def news_model(news_id: str) -> dict:
    """One reference retelling per clip; generated on first request, then cached."""
    try:
        return await news.ensure_model_retell(news_id)
    except KeyError as exc:
        raise HTTPException(404, "unknown news") from exc


@app.get("/api/news/{news_id}/transcript")
def news_transcript_export(news_id: str, fmt: str = "docx"):
    """Printable subtitle script: headline, date and outlet at the top."""
    item = news.get(news_id)
    if not item:
        raise HTTPException(404, "unknown news")
    me = users.get(ctx.current_uid.get())
    data = report.collect_transcript(item, me["name"] if me else "")
    safe = "".join(ch for ch in f"原文-{data['title']}" if ch.isalnum() or ch in " -_")[:50].strip() or "transcript"
    out_dir = config.DATA_DIR / "exports"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M")
    if fmt.lower() == "pdf":
        path = report.to_pdf(data, out_dir / f"{safe}-{news_id}-{stamp}.pdf")
        return FileResponse(path, filename=f"{safe}.pdf", media_type="application/pdf")
    path = report.to_docx(data, out_dir / f"{safe}-{news_id}-{stamp}.docx")
    return FileResponse(
        path, filename=f"{safe}.docx",
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


@app.post("/api/news/{news_id}/rebuild")
async def news_rebuild(news_id: str) -> dict:
    item = news.get(news_id)
    if not item:
        raise HTTPException(404, "not found")
    if not item.get("transcript"):
        raise HTTPException(400, "no transcript to rebuild from")
    rebuilt = await news.build(news_id, item["transcript"], item.get("title", ""))
    return {"item": news.public(rebuilt)}


@app.delete("/api/news/{news_id}")
def news_delete(news_id: str) -> dict:
    return {"deleted": news.delete(news_id)}


# ---------------------------------------------------------------- pitches
PITCH_PROMPTS_FILE = config.CONTENT_DIR / "pitch_prompts.json"


def load_pitch_prompts() -> list[dict]:
    if not PITCH_PROMPTS_FILE.exists():
        return []
    try:
        data = json.loads(PITCH_PROMPTS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:  # noqa: BLE001
        return []


def extract_text(filename: str, raw: bytes) -> str:
    """Read .txt/.md/.docx/.pdf into plain text (local only)."""
    suffix = Path(filename).suffix.lower()
    if suffix in (".txt", ".md", ""):
        return raw.decode("utf-8", "replace")
    if suffix == ".docx":
        import io as _io

        import docx  # python-docx

        doc = docx.Document(_io.BytesIO(raw))
        parts = [p.text for p in doc.paragraphs if p.text.strip()]
        for table in doc.tables:
            for row in table.rows:
                cells = [c.text.strip() for c in row.cells if c.text.strip()]
                if cells:
                    parts.append(" | ".join(cells))
        return "\n".join(parts)
    if suffix == ".pdf":
        import io as _io

        from pypdf import PdfReader

        reader = PdfReader(_io.BytesIO(raw))
        return "\n".join((page.extract_text() or "") for page in reader.pages[:40])
    raise HTTPException(400, f"不支持的文件类型：{suffix or '未知'}（支持 txt / md / docx / pdf）")


def load_pitches() -> list[dict]:
    path = config.pitches_path()
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:  # noqa: BLE001
        return []


def save_pitches(items: list[dict]) -> None:
    config.pitches_path().write_text(json.dumps(items, indent=2, ensure_ascii=False), encoding="utf-8")


class PitchBody(BaseModel):
    id: str | None = None
    title: str
    audience: str = "client"
    outline: str = ""
    sections: list[dict] = []
    key_points: list[str] = []
    source: str = "manual"
    brief: str = ""
    prompt_id: str | None = None


@app.get("/api/pitches")
def get_pitches() -> dict:
    return {"pitches": load_pitches(), "defaults": config.DEFAULT_SECTIONS,
            "prompts": load_pitch_prompts()}


@app.post("/api/pitches")
def upsert_pitch(body: PitchBody) -> dict:
    items = load_pitches()
    pid = body.id or ("p_" + uuid.uuid4().hex[:8])
    sections = body.sections or config.DEFAULT_SECTIONS
    total = sum(int(s.get("target_sec", 0)) for s in sections)
    record = {"id": pid, "title": body.title.strip()[:160], "audience": body.audience.strip()[:120],
              "outline": body.outline.strip()[:6000], "sections": sections,
              "target_total": total, "updated": time.time(),
              "key_points": [p for p in body.key_points if p][:12],
              "source": body.source or "manual", "brief": body.brief[:600],
              "prompt_id": body.prompt_id}
    items = [i for i in items if i.get("id") != pid] + [record]
    save_pitches(items)
    return {"pitch": record}


class PromptBody(BaseModel):
    prompt_id: str


@app.get("/api/pitch/sample/{prompt_id}")
def pitch_sample_export(prompt_id: str, fmt: str = "docx"):
    """Printable reference script for one pitch prompt."""
    prompt = next((p for p in load_pitch_prompts() if p["id"] == prompt_id), None)
    if not prompt or not (prompt.get("sample_en") or []):
        raise HTTPException(404, "no sample for this prompt")
    me = users.get(ctx.current_uid.get())
    data = report.collect_sample(prompt, me["name"] if me else "")
    safe = "".join(ch for ch in f"范文-{data['title']}" if ch.isalnum() or ch in " -_")[:50].strip() or "sample"
    out_dir = config.DATA_DIR / "exports"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M")
    if fmt.lower() == "pdf":
        path = report.to_pdf(data, out_dir / f"{safe}-{prompt_id}-{stamp}.pdf")
        return FileResponse(path, filename=f"{safe}.pdf", media_type="application/pdf")
    path = report.to_docx(data, out_dir / f"{safe}-{prompt_id}-{stamp}.docx")
    return FileResponse(
        path, filename=f"{safe}.docx",
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


@app.post("/api/pitch/from_prompt")
def pitch_from_prompt(body: PromptBody) -> dict:
    prompt = next((p for p in load_pitch_prompts() if p["id"] == body.prompt_id), None)
    if not prompt:
        raise HTTPException(404, "unknown prompt")
    sections = prompt.get("sections") or config.DEFAULT_SECTIONS
    record = {"id": "p_" + uuid.uuid4().hex[:8], "title": prompt["title"],
              "audience": prompt.get("audience", "client"), "outline": prompt.get("brief", ""),
              "sections": sections, "target_total": sum(int(s["target_sec"]) for s in sections),
              "updated": time.time(), "key_points": prompt.get("points", []),
              "source": "builtin", "brief": prompt.get("brief_zh", ""), "prompt_id": prompt["id"]}
    items = load_pitches()
    items = [i for i in items if i.get("id") != record["id"]] + [record]
    save_pitches(items)
    return {"pitch": record}


class TextBody(BaseModel):
    title: str = ""
    text: str


async def _pitch_from_material(title: str, text: str) -> dict:
    text = (text or "").strip()
    if len(text) < 80:
        raise HTTPException(400, "材料太短，至少写 80 个字符")
    outline = await coach.pitch_outline_from_text(text, title)
    if not outline:
        raise HTTPException(503, "提要点失败：检查 DeepSeek 配置")
    sections = outline.get("sections") or config.DEFAULT_SECTIONS
    total = sum(int(s.get("target_sec", 60)) for s in sections) or 600
    record = {"id": "p_" + uuid.uuid4().hex[:8],
              "title": (outline.get("title") or title or "我的材料")[:160],
              "audience": outline.get("audience", "client"),
              "outline": text[:4000],
              "sections": sections, "target_total": total, "updated": time.time(),
              "key_points": [p for p in outline.get("points", []) if p][:12],
              "source": "upload", "brief": "根据你上传的材料自动提取的要点", "prompt_id": None}
    items = load_pitches()
    save_pitches([i for i in items if i.get("id") != record["id"]] + [record])
    return record


@app.post("/api/pitch/from_text")
async def pitch_from_text(body: TextBody) -> dict:
    return {"pitch": await _pitch_from_material(body.title, body.text)}


@app.post("/api/pitch/upload")
async def pitch_upload(file: UploadFile = File(...), title: str = Form("")) -> dict:
    raw = await file.read()
    if len(raw) < 100:
        raise HTTPException(400, "文件是空的")
    text = await run_in_threadpool(extract_text, file.filename or "material.txt", raw)
    return {"pitch": await _pitch_from_material(title or Path(file.filename or "").stem, text),
            "chars": len(text)}


@app.delete("/api/pitches/{pitch_id}")
def delete_pitch(pitch_id: str) -> dict:
    items = [i for i in load_pitches() if i.get("id") != pitch_id]
    save_pitches(items)
    return {"deleted": True}


# ---------------------------------------------------------------- retell
@app.post("/api/retell")
async def run_retell(
    file: UploadFile = File(...),
    news_id: str = Form(...),
    part: str = Form("full"),
) -> dict:
    item = news.get(news_id)
    if not item:
        raise HTTPException(404, "unknown news")
    path, _data, stats = await analyse(file)
    meta, conf = await transcribe(path)
    metrics = scoring.speech_metrics(asr=meta, stats=stats, conf=conf)

    coverage = scoring.keyword_coverage(meta["text"], item.get("points", []))
    local_score, comps = scoring.retell_score(metrics=metrics, coverage=coverage)

    fb = await coach.retell_review(news=item, transcript=meta["text"], metrics=metrics, part=part)
    if not fb:
        fb = local_retell_feedback(metrics, coverage, comps)
    else:
        fb["components"] = comps
        coverage = fb.get("coverage") or coverage
        if not fb.get("score"):
            fb["score"] = local_score

    attempt_id = store.add(
        mode="retell", item_id=news_id, label=news.display_label(item),
        transcript=meta["text"], duration=stats["duration"],
        score=fb.get("score") or local_score, band=fb.get("band"),
        metrics=metrics, feedback=fb, audio=path.name,
        extra={"part": part, "coverage": sum(1 for c in coverage if c.get("hit")),
               "points": len(coverage)},
    )
    return {
        "attempt_id": attempt_id,
        "audio_url": f"/media/rec/{path.name}",
        "transcript": meta["text"],
        "metrics": metrics,
        "coverage": coverage,
        "local_score": local_score,
        "feedback": fb,
        "news": {k: v for k, v in item.items() if k != "transcript"},
    }


# ---------------------------------------------------------------- pitch
class Mark(BaseModel):
    label: str
    at: float
    target_sec: int | None = None


@app.post("/api/pitch/run")
async def run_pitch(
    file: UploadFile = File(...),
    pitch_id: str = Form(...),
    marks: str = Form("[]"),
) -> dict:
    pitch = next((p for p in load_pitches() if p["id"] == pitch_id), None)
    if not pitch:
        raise HTTPException(404, "unknown pitch")
    path, _data, stats = await analyse(file)
    meta, conf = await transcribe(path)
    metrics = scoring.speech_metrics(asr=meta, stats=stats, conf=conf)

    try:
        marks_list = json.loads(marks)
    except Exception:  # noqa: BLE001
        marks_list = []
    timing = scoring.pitch_timing(marks=marks_list, duration=stats["duration"], words=meta["words"])
    metrics["sections"] = timing

    fb = await coach.pitch_review(pitch=pitch, transcript=meta["text"], metrics=metrics)
    if not fb:
        fb = {
            "source": "local", "band": None, "score": metrics["local_score"],
            "verdict": "本地评分（未接 DeepSeek）：只有语速、停顿、清晰度。",
            "sections": [{"label": s["label"], "target_sec": s.get("target_sec"),
                          "actual_sec": s["actual_sec"], "verdict": "unknown",
                          "note": f"{s['wpm']} wpm"} for s in timing],
            "structure": {}, "audience_fit": "", "delivery": {},
            "language_fixes": [], "client_questions": [],
            "next_drill": "对照分段用时，把超时的那段压掉 30 秒。",
        }

    attempt_id = store.add(
        mode="pitch", item_id=pitch_id, label=pitch.get("title", "")[:120],
        transcript=meta["text"], duration=stats["duration"],
        score=fb.get("score") or metrics["local_score"], band=fb.get("band"),
        metrics=metrics, feedback=fb, audio=path.name,
        extra={"sections": timing, "target_total": pitch.get("target_total")},
    )
    return {"attempt_id": attempt_id, "audio_url": f"/media/rec/{path.name}",
            "transcript": meta["text"], "metrics": metrics, "timing": timing,
            "feedback": fb, "pitch": pitch}


# ---------------------------------------------------------------- qa
class QAStart(BaseModel):
    pitch_id: str | None = None
    persona_id: str = "cto"


@app.post("/api/qa/start")
def qa_start(body: QAStart) -> dict:
    persona = next((p for p in PERSONAS if p["id"] == body.persona_id), PERSONAS[0])
    pitch = next((p for p in load_pitches() if p["id"] == body.pitch_id), None)
    sid = uuid.uuid4().hex[:10]
    opening = ("Thanks for the presentation. Let's get into it — walk me through why this matters for us "
               "and what it actually costs to run.")
    QA_SESSIONS[sid] = {"persona": persona, "pitch": pitch, "history": [], "turn": 0,
                        "started": time.time()}
    QA_SESSIONS[sid]["history"].append({"role": "judge", "text": opening})
    return {"session_id": sid, "persona": persona, "question": opening,
            "voice": tts.resolve(persona.get("voice"))}


@app.post("/api/qa/turn")
async def qa_turn(file: UploadFile = File(...), session_id: str = Form(...)) -> dict:
    session = QA_SESSIONS.get(session_id)
    if not session:
        raise HTTPException(404, "session expired - restart")
    path, _data, stats = await analyse(file)
    meta, conf = await transcribe(path)
    metrics = scoring.speech_metrics(asr=meta, stats=stats, conf=conf)

    session["history"].append({"role": "candidate", "text": meta["text"]})
    session["turn"] += 1
    reply = await coach.qa_turn(persona=session["persona"], pitch=session.get("pitch"),
                               history=session["history"], turn=session["turn"])
    if not reply:
        reply = {"reaction": "Okay.", "question": "Can you be more specific about the cost and the timeline?",
                 "pressure": "medium", "hint": ""}
    session["history"].append({"role": "judge", "text": reply.get("question", "")})

    attempt_id = store.add(
        mode="qa", item_id=session["persona"]["id"], label=reply.get("question", "")[:120],
        transcript=meta["text"], duration=stats["duration"], score=metrics["local_score"],
        band=None, metrics=metrics, feedback={"reaction": reply.get("reaction")}, audio=path.name,
        extra={"turn": session["turn"]},
    )
    return {"attempt_id": attempt_id, "audio_url": f"/media/rec/{path.name}",
            "transcript": meta["text"], "metrics": metrics, "reply": reply,
            "turn": session["turn"]}


class QAFinish(BaseModel):
    session_id: str


@app.post("/api/qa/finish")
async def qa_finish(body: QAFinish) -> dict:
    session = QA_SESSIONS.get(body.session_id)
    if not session:
        raise HTTPException(404, "session expired")
    fb = await coach.qa_debrief(history=session["history"], pitch=session.get("pitch"))
    if not fb:
        fb = {"source": "local", "score": None, "band": None,
              "verdict": "未接 DeepSeek，只记录了你答了几轮。",
              "strengths": [], "weaknesses": [], "language_fixes": [],
              "client_confidence": "", "next_drill": ""}
    store.add(mode="qa_debrief", item_id=session["persona"]["id"],
              label=f"{session['turn']} turns", transcript="", duration=None,
              score=fb.get("score"), band=fb.get("band"), metrics={}, feedback=fb,
              audio=None, extra={"history": session["history"][-20:]})
    history = session["history"]
    QA_SESSIONS.pop(body.session_id, None)
    return {"feedback": fb, "history": history, "turns": session["turn"]}


# ---------------------------------------------------------------- misc
@app.get("/api/attempts")
def attempts(limit: int = 40, mode: str | None = None) -> dict:
    return {"attempts": store.recent(limit, mode)}


@app.get("/api/attempts/{attempt_id}")
def attempt_detail(attempt_id: int) -> dict:
    a = store.get(attempt_id)
    if not a:
        raise HTTPException(404, "attempt not found")
    out = dict(a)
    out["audio_url"] = f"/media/rec/{a['audio']}" if a.get("audio") else None
    item = news.get(a.get("item_id") or "")
    out["display"] = news.display_label(item) if item else (a.get("label") or "")
    out["item_exists"] = bool(item)
    return out


@app.get("/api/attempts/{attempt_id}/report")
def attempt_report(attempt_id: int, fmt: str = "docx"):
    """Printable report: title, date and outlet at the top."""
    a = store.get(attempt_id)
    if not a:
        raise HTTPException(404, "attempt not found")
    item = news.get(a.get("item_id") or "")
    me = users.get(ctx.current_uid.get())
    data = report.collect(a, item, me["name"] if me else "")
    safe = "".join(ch for ch in f"{data['mode']}-{data['title']}"
                   if ch.isalnum() or ch in " -_")[:50].strip() or "report"
    out_dir = config.DATA_DIR / "exports"
    out_dir.mkdir(parents=True, exist_ok=True)
    if fmt.lower() == "pdf":
        path = report.to_pdf(data, out_dir / f"{safe}-{attempt_id}.pdf")
        return FileResponse(path, filename=f"{safe}.pdf", media_type="application/pdf")
    path = report.to_docx(data, out_dir / f"{safe}-{attempt_id}.docx")
    return FileResponse(
        path, filename=f"{safe}.docx",
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


@app.get("/api/progress")
def progress() -> dict:
    return {"summary": store.summary(), "recent": store.recent(30)}


class TTSBody(BaseModel):
    text: str
    voice: str | None = None
    rate: str = "+0%"


WORDS_PATH = config.DATA_DIR / "words.json"


def _load_vocab() -> list[dict]:
    path = config.vocab_path()
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:  # noqa: BLE001
            return []
    return []


def _save_vocab(items: list[dict]) -> None:
    path = config.vocab_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")


def _load_words() -> dict:
    if WORDS_PATH.exists():
        try:
            return json.loads(WORDS_PATH.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return {}
    return {}


def _save_words(data: dict) -> None:
    WORDS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


class WordBody(BaseModel):
    word: str
    sentence: str = ""


@app.post("/api/word")
async def word_definition(body: WordBody) -> dict:
    import hashlib
    import re as _re

    word = _re.sub(r"[^A-Za-z'\-]", "", body.word).lower()
    if not word:
        raise HTTPException(400, "word required")
    cache = _load_words()
    sentence = (body.sentence or "").strip()
    # The gloss is reusable anywhere, but "what it means in THIS sentence" is not —
    # so the cache key carries a short hash of the sentence when one is supplied.
    key = word if not sentence else f"{word}#{hashlib.sha1(sentence.encode('utf-8')).hexdigest()[:10]}"
    if key in cache:
        return cache[key]
    entry = await coach.word_lookup(word, sentence)
    if not entry:
        entry = {"word": word, "zh": "查不到（未连接 DeepSeek）", "source": "none"}
    entry.setdefault("word", word)
    entry["source"] = entry.get("source") or "deepseek"
    cache[key] = entry
    _save_words(cache)
    return entry


@app.post("/api/tts")
async def make_tts(body: TTSBody) -> FileResponse:
    if not body.text.strip():
        raise HTTPException(400, "text required")
    path = await tts.synthesise(body.text.strip()[:1500], body.voice, body.rate)
    return FileResponse(path, media_type="audio/mpeg")


ASR_MODELS = ["tiny.en", "base.en", "small.en", "medium.en", "large-v3", "large-v2",
              "distil-large-v3", "small", "medium", "tiny", "base"]


@app.get("/api/settings")
def get_settings() -> dict:
    import os as _os

    us = config.user_settings()
    llm = us.get("llm") or {}
    key = config.api_key()
    return {
        "llm": {
            "base_url": llm.get("base_url") or config.COACH_BASE_URL,
            "model": llm.get("model") or config.COACH_MODEL,
            "has_key": bool(key),
            "key_hint": ("…" + key[-4:]) if key else "",
            "custom": bool(llm.get("api_key") or llm.get("base_url") or llm.get("model")),
        },
        "asr": config.asr_config(),
        "asr_options": ASR_MODELS,
        "defaults": {
            "base_url": config.COACH_BASE_URL,
            "model": config.COACH_MODEL,
            "has_env_key": bool(_os.environ.get("DEEPSEEK_API_KEY")),
        },
    }


class LLMBody(BaseModel):
    base_url: str | None = None
    api_key: str | None = None
    model: str | None = None


class ASRBody(BaseModel):
    model: str | None = None
    device: str | None = None
    compute: str | None = None
    threads: int | None = None


class SettingsBody(BaseModel):
    llm: LLMBody | None = None
    asr: ASRBody | None = None


@app.post("/api/settings")
def post_settings(body: SettingsBody) -> dict:
    patch: dict = {}
    if body.llm:
        clean = {k: v.strip() for k, v in body.llm.dict().items() if isinstance(v, str) and v.strip()}
        if clean:
            patch["llm"] = clean
    if body.asr:
        clean_asr = {k: v for k, v in body.asr.dict().items() if v is not None and v != ""}
        if clean_asr:
            patch["asr"] = clean_asr
    if patch:
        config.save_user_settings(patch)
    return {"saved": list(patch.keys()), "settings": get_settings()}


@app.post("/api/settings/asr-check")
def asr_check() -> dict:
    return asr.probe()


@app.post("/api/settings/check")
async def check_settings() -> dict:
    return await coach.check_key()


def _load_vocab() -> list[dict]:
    path = config.vocab_path()
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, list) else []
        except Exception:  # noqa: BLE001
            return []
    return []


def _save_vocab(items: list[dict]) -> None:
    path = config.vocab_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")


class VocabBody(BaseModel):
    word: str
    ipa: str = ""
    pos: str = ""
    zh: str = ""
    en: str = ""
    example: str = ""
    context: str = ""
    source: str = ""


@app.get("/api/vocab")
def get_vocab() -> dict:
    items = _load_vocab()
    return {"words": items, "count": len(items)}


@app.get("/api/vocab/report")
def vocab_report(fmt: str = "docx"):
    """Printable word list (A4) with the student's name and export time at the top."""
    words = _load_vocab()
    if not words:
        raise HTTPException(400, "生词本是空的")
    me = users.get(ctx.current_uid.get())
    data = report.collect_vocab(words, me["name"] if me else "")
    out_dir = config.DATA_DIR / "exports"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M")
    if fmt.lower() == "pdf":
        path = report.vocab_to_pdf(data, out_dir / f"vocab-{stamp}.pdf")
        return FileResponse(path, filename=f"生词本-{stamp}.pdf", media_type="application/pdf")
    path = report.vocab_to_docx(data, out_dir / f"vocab-{stamp}.docx")
    return FileResponse(
        path, filename=f"生词本-{stamp}.docx",
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


def _word_variants(word: str) -> set[str]:
    """Cheap lemma guesses so 'tariffs' does not become a second entry for 'tariff'."""
    w = word.lower()
    out = {w}
    if w.endswith("ies") and len(w) > 4:
        out.add(w[:-3] + "y")
    if w.endswith("es") and len(w) > 3:
        out.add(w[:-2])
    if w.endswith("s") and len(w) > 3:
        out.add(w[:-1])
    if w.endswith("ing") and len(w) > 5:
        out.add(w[:-3])
        out.add(w[:-3] + "e")
    if w.endswith("ed") and len(w) > 4:
        out.add(w[:-2])
        out.add(w[:-1])
    return out


def _one_sentence(word: str, context: str, limit: int = 180) -> str:
    """Keep a short window around the word — long transcript chunks are useless in a word list."""
    text = " ".join((context or "").split())
    if not text:
        return ""
    if len(text) <= limit:
        return text
    low = (word or "").lower()
    if low and low in text.lower():
        idx = text.lower().find(low)
        start = max(0, idx - 60)
        end = min(len(text), idx + len(low) + 95)
        while start > 0 and text[start - 1] not in " \t":
            start -= 1
        while end < len(text) and text[end] not in " \t.!?":
            end += 1
        snippet = text[start:end].strip(" ,;:")
        return ("…" if start > 0 else "") + snippet + ("…" if end < len(text) else "")
    parts = re.split(r"(?<=[.!?])\s+", text)
    text = parts[0]
    if len(text) > limit:
        cut = text[:limit]
        if " " in cut:
            cut = cut[:cut.rfind(" ")]
        text = cut.rstrip(" ,;:") + "…"
    return text


@app.post("/api/vocab")
async def add_vocab(body: VocabBody) -> dict:
    import re as _re

    word = _re.sub(r"[^A-Za-z'\-]", "", body.word or "").lower()
    if not word:
        raise HTTPException(400, "word required")
    items = _load_vocab()
    variants = _word_variants(word)
    existing = next(
        (i for i in items
         if i.get("word") in variants or word in _word_variants(i.get("word", ""))),
        None,
    )
    if existing:
        return {"saved": False, "already": True, "word": existing.get("word"),
                "count": len(items)}
    entry = {
        "word": word,
        "ipa": body.ipa, "pos": body.pos, "zh": body.zh, "en": body.en,
        "example": body.example, "context": _one_sentence(word, body.context),
        "source": body.source, "added": time.time(),
    }
    # A failed lookup must not leave a word without a gloss: try once more before saving.
    if not (entry["zh"] or "").strip():
        filled = await coach.word_lookup(word, entry["context"])
        if filled:
            entry["ipa"] = entry["ipa"] or filled.get("ipa", "")
            entry["pos"] = entry["pos"] or filled.get("pos", "")
            entry["zh"] = filled.get("zh", "")
            entry["en"] = entry["en"] or filled.get("en", "")
            entry["example"] = entry["example"] or filled.get("example", "")
    items.insert(0, entry)
    _save_vocab(items)
    return {"saved": True, "count": len(items), "gloss": bool((entry["zh"] or "").strip())}


@app.post("/api/vocab/enrich")
async def enrich_vocab() -> dict:
    """Fill in missing glosses for words saved while the dictionary was unavailable."""
    items = _load_vocab()
    missing = [i for i in items if not (i.get("zh") or "").strip()]
    filled = 0
    for item in missing[:20]:
        got = await coach.word_lookup(item["word"], item.get("context", ""))
        if not got:
            continue
        item["ipa"] = item.get("ipa") or got.get("ipa", "")
        item["pos"] = item.get("pos") or got.get("pos", "")
        item["zh"] = got.get("zh", "")
        item["en"] = item.get("en") or got.get("en", "")
        item["example"] = item.get("example") or got.get("example", "")
        filled += 1
    if filled:
        _save_vocab(items)
    return {"fixed": filled, "remaining": len(missing) - filled}


@app.delete("/api/vocab/{word}")
def delete_vocab(word: str) -> dict:
    items = [i for i in _load_vocab() if i.get("word") != word.lower()]
    _save_vocab(items)
    return {"count": len(items)}


@app.get("/media/rec/{name}")
def media_rec(name: str) -> FileResponse:
    rec_dir = config.rec_dir()
    path = (rec_dir / name).resolve()
    if not str(path).startswith(str(rec_dir.resolve())) or not path.exists():
        raise HTTPException(404, "not found")
    return FileResponse(path, media_type="audio/wav")


@app.get("/media/news/{name}")
def media_news(name: str) -> FileResponse:
    path = (config.NEWS_DIR / name).resolve()
    if not str(path).startswith(str(config.NEWS_DIR.resolve())) or not path.exists():
        raise HTTPException(404, "not found")
    media = "audio/mpeg" if path.suffix == ".mp3" else None
    return FileResponse(path, media_type=media)


app.mount("/static", StaticFiles(directory=str(config.STATIC_DIR)), name="static")
