"""Printable practice reports (DOCX / PDF) with title, date and outlet at the top."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

from . import config

MODE_LABEL = {"retell": "听力复述", "pitch": "宣讲", "qa": "客户问答", "qa_debrief": "问答复盘"}


def _fmt_when(ts: float) -> str:
    return dt.datetime.fromtimestamp(ts or 0).strftime("%Y-%m-%d %H:%M")


def _dur(sec) -> str:
    try:
        sec = int(float(sec))
    except (TypeError, ValueError):
        return "—"
    return f"{sec // 60}:{sec % 60:02d}"


def collect(attempt: dict, item: dict | None, student: str) -> dict:
    """Turn one attempt into a structure both writers can render."""
    fb = attempt.get("feedback") or {}
    m = attempt.get("metrics") or {}
    mode = attempt.get("mode", "retell")
    title = (item or {}).get("title") or attempt.get("label") or "练习报告"
    date = (item or {}).get("date") or ""
    source = (item or {}).get("source") or ""
    meta_bits = [
        f"日期　{date}" if date else "",
        f"媒体　{source}" if source else "",
        f"学员　{student}",
        f"练习时间　{_fmt_when(attempt.get('ts'))}",
        f"时长　{_dur(m.get('duration') or attempt.get('duration'))}",
    ]
    meta = "　｜　".join(b for b in meta_bits if b)

    sections: list[tuple[str, list[str]]] = []
    score = attempt.get("score")
    band = attempt.get("band") or ""
    head = []
    if score is not None:
        head.append(f"得分　{round(float(score))} / 100" + (f"（{band}）" if band else ""))
    if fb.get("verdict") or fb.get("one_line"):
        head.append(fb.get("verdict") or fb.get("one_line"))
    if head:
        sections.append(("结果", head))

    cov = fb.get("points") or fb.get("coverage") or []
    if cov:
        lines = []
        for p in cov:
            mark = "√" if p.get("hit") else "×"
            line = f"{mark} {p.get('point', '')}"
            if p.get("evidence"):
                line += f"　—— 原话：{p['evidence']}"
            lines.append(line)
        hits = sum(1 for p in cov if p.get("hit"))
        sections.append((f"要点覆盖 {hits}/{len(cov)}", lines))

    if fb.get("opinion"):
        o = fb["opinion"]
        sections.append(("观点", [
            f"立场：{o.get('stance') or '—'}",
            f"理由：{o.get('reason') or '—'}",
            f"例子：{o.get('example') or '—'}",
            f"评价：{o.get('strength') or ''}　{o.get('note') or ''}".strip(),
        ]))

    if (attempt.get("mode") == "pitch") and fb.get("sections"):
        sections.append(("分段用时", [
            f"{s.get('label')}　实际 {s.get('actual_sec', 0)}s / 目标 {s.get('target_sec', 0)}s　{s.get('verdict', '')}"
            for s in fb["sections"]
        ]))

    if fb.get("structure"):
        sections.append(("结构", [f"{k}：{v}" for k, v in fb["structure"].items()]))
    if fb.get("audience_fit"):
        sections.append(("客户视角", [fb["audience_fit"]]))

    if (fb.get("language_fixes") or []):
        lines = []
        for f in fb["language_fixes"]:
            lines.append(f"原话：{f.get('quote', '')}")
            lines.append(f"问题：{f.get('issue', '')}")
            lines.append(f"改说：{f.get('better', '')}")
            lines.append("")
        sections.append(("语言修正", [x for x in lines if x is not None]))

    if fb.get("upgrade", {}).get("improved"):
        sections.append(("升级一句", [
            f"原句：{fb['upgrade'].get('original', '')}",
            f"改写：{fb['upgrade']['improved']}",
        ]))

    for key, label in (("strengths", "做得好的"), ("weaknesses", "丢分的")):
        if fb.get(key):
            sections.append((label, [f"· {x}" for x in fb[key]]))

    if fb.get("client_questions"):
        sections.append(("客户可能追问", [f"{i + 1}. {q}" for i, q in enumerate(fb["client_questions"])]))

    # NOTE: the transcript of his own speech is deliberately not exported.

    drill = fb.get("next_drill") or fb.get("retry")
    if drill:
        sections.append(("下一步", [drill]))

    return {
        "mode": MODE_LABEL.get(mode, mode),
        "title": title,
        "meta": meta,
        "sections": sections,
        "footer": f"由本地口试训练台生成 · {dt.datetime.now().strftime('%Y-%m-%d %H:%M')} · 录音与原文仅存于本机",
    }


def collect_vocab(words: list[dict], student: str) -> dict:
    """Printable word list: header, then one entry per word."""
    import datetime as _dt

    meta = f"学员　{student}　｜　导出时间　{_dt.datetime.now().strftime('%Y-%m-%d %H:%M')}　｜　共 {len(words)} 个词"
    return {
        "mode": "生词本",
        "title": "生词本",
        "meta": meta,
        "words": words,
        "footer": "由本地口试训练台生成 · 建议每天挑 5 个词各造一句",
    }


def vocab_to_docx(data: dict, path: Path) -> Path:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Microsoft YaHei"
    style.font.size = Pt(10)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    for s in doc.sections:
        s.top_margin = s.bottom_margin = Pt(48)
        s.left_margin = s.right_margin = Pt(52)

    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = t.add_run(data["title"])
    run.bold = True
    run.font.size = Pt(18)
    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sr = sub.add_run(data["meta"])
    sr.font.size = Pt(8.5)
    sr.font.color.rgb = RGBColor(0x66, 0x66, 0x66)

    table = doc.add_table(rows=1, cols=5)
    table.style = "Table Grid"
    heads = ["单词", "音标 / 词性", "中文", "英文释义", "原句"]
    for i, h in enumerate(heads):
        cell = table.rows[0].cells[i]
        cell.text = ""
        r = cell.paragraphs[0].add_run(h)
        r.bold = True
        r.font.size = Pt(9)

    for w in data["words"]:
        row = table.add_row().cells
        values = [w.get("word", ""), f"{w.get('ipa', '')} {w.get('pos', '')}".strip(),
                  w.get("zh", ""), w.get("en", ""), w.get("context", "")]
        for i, v in enumerate(values):
            row[i].text = ""
            r = row[i].paragraphs[0].add_run(str(v))
            r.font.size = Pt(8.5)

    foot = doc.add_paragraph()
    foot.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fr = foot.add_run(data["footer"])
    fr.font.size = Pt(7.5)
    fr.font.color.rgb = RGBColor(0x99, 0x99, 0x99)
    doc.save(str(path))
    return path


def _ipa_font() -> str | None:
    """A Latin font with real IPA glyphs, otherwise the CJK font renders boxes."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for cand in ("l_10646.ttf", "seguisym.ttf", "arial.ttf", "calibri.ttf"):
        p = Path("C:/Windows/Fonts") / cand
        if not p.exists():
            continue
        try:
            pdfmetrics.registerFont(TTFont("LatIPA", str(p)))
            return "LatIPA"
        except Exception:  # noqa: BLE001
            continue
    return None


def vocab_to_pdf(data: dict, path: Path) -> Path:
    from xml.sax.saxutils import escape

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    font = _pdf_font()
    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=15 * mm, bottomMargin=15 * mm,
                            title="生词本", author="Oral Exam Console")
    title_style = ParagraphStyle("t", fontName=font, fontSize=17, leading=22, alignment=1,
                                 spaceAfter=2, textColor=colors.HexColor("#111111"))
    meta_style = ParagraphStyle("m", fontName=font, fontSize=8.5, leading=12, alignment=1,
                                textColor=colors.HexColor("#666666"), spaceAfter=8)
    word_style = ParagraphStyle("w", fontName=font, fontSize=11, leading=15, spaceBefore=5,
                                textColor=colors.HexColor("#111111"))
    zh_style = ParagraphStyle("z", fontName=font, fontSize=9.5, leading=13,
                              textColor=colors.HexColor("#8a5a00"))
    en_style = ParagraphStyle("e", fontName=font, fontSize=8.5, leading=12,
                              textColor=colors.HexColor("#444444"))
    ctx_style = ParagraphStyle("c", fontName=font, fontSize=8, leading=11,
                               textColor=colors.HexColor("#888888"), spaceAfter=3)
    foot_style = ParagraphStyle("f", fontName=font, fontSize=7.5, leading=11, alignment=1,
                                textColor=colors.HexColor("#999999"), spaceBefore=10)

    flow = [Paragraph(escape(data["title"]), title_style), Paragraph(escape(data["meta"]), meta_style)]
    ipa_font = _ipa_font()
    for w in data["words"]:
        head = escape(w.get("word", ""))
        ipa = w.get("ipa", "")
        pos = w.get("pos", "")
        bits = []
        if ipa:
            bits.append(f"<font name='{ipa_font}'>{escape(ipa)}</font>" if ipa_font else escape(ipa))
        if pos:
            bits.append(escape(pos))
        extra = " ".join(bits)
        flow.append(Paragraph(f"<b>{head}</b>  <font size=8 color='#888888'>{extra}</font>", word_style))
        if w.get("zh"):
            flow.append(Paragraph(escape(w["zh"]), zh_style))
        if w.get("en"):
            flow.append(Paragraph(escape(w["en"]), en_style))
        if w.get("context"):
            flow.append(Paragraph("原句：" + escape(w["context"]), ctx_style))
    flow.append(Spacer(1, 4))
    flow.append(Paragraph(escape(data["footer"]), foot_style))
    doc.build(flow)
    return path
    raw = f"{data['mode']}-{data['title']}"
    out = "".join(ch for ch in raw if ch.isalnum() or ch in " -_·")
    return (out.strip()[:60] or "report") + ".docx"


def collect_transcript(item: dict, student: str) -> dict:
    """The clip's own text as normal prose paragraphs — no timestamps, no line-per-fragment."""
    segs = item.get("segments") or []
    sentences: list[str] = []
    buf: list[str] = []
    for s in segs:
        text = (s.get("text") or "").strip()
        if not text:
            continue
        buf.append(text)
        if text.endswith((".", "!", "?", "…")):
            sentences.append(" ".join(buf))
            buf = []
    if buf:
        sentences.append(" ".join(buf))
    if not sentences:
        raw = (item.get("transcript") or "").strip()
        sentences = [raw] if raw else []

    paragraphs: list[str] = []
    current: list[str] = []
    size = 0
    for sent in sentences:
        current.append(sent)
        size += len(sent)
        if size >= 420 or len(current) >= 5:
            paragraphs.append(" ".join(current))
            current, size = [], 0
    if current:
        paragraphs.append(" ".join(current))
    if not paragraphs:
        paragraphs = ["（这条素材没有可用原文）"]

    dur = item.get("duration")
    dur_txt = "—"
    if dur:
        try:
            total = int(float(dur))
            dur_txt = f"{total // 60}:{total % 60:02d}"
        except (TypeError, ValueError):
            dur_txt = "—"
    meta = "　｜　".join([
        f"日期　{item.get('date') or '—'}",
        f"媒体　{item.get('source') or '—'}",
        f"时长　{dur_txt}",
        f"学员　{student}",
        f"导出　{dt.datetime.now().strftime('%Y-%m-%d %H:%M')}",
    ])
    return {
        "mode": "听力素材",
        "subtitle": "新闻原文（字幕稿）",
        "title": item.get("title") or "新闻原文",
        "meta": meta,
        "sections": [("原文", paragraphs)],
        "footer": "由本地口试训练台导出 · 仅供个人练习使用",
    }


def collect_sample(prompt: dict, student: str) -> dict:
    """A reference pitch as a printable script: five timed sections, words per section."""
    paras = [p for p in (prompt.get("sample_en") or []) if p and p.strip()]
    labels = prompt.get("sample_sections") or []
    words = sum(len(p.split()) for p in paras)
    sections: list[tuple[str, list[str]]] = []
    for i, para in enumerate(paras):
        label = labels[i] if i < len(labels) else f"第 {i + 1} 段"
        sections.append((f"{label}　·　{len(para.split())} 词", [para.strip()]))
    meta = "　｜　".join([
        f"题目　{prompt.get('title') or '—'}",
        f"{words} 词",
        f"按 100 wpm 慢速约 {words / 100:.1f} 分钟",
        f"学员　{student}",
        f"导出　{dt.datetime.now().strftime('%Y-%m-%d %H:%M')}",
    ])
    return {
        "mode": "宣讲参考范文",
        "subtitle": "10 分钟宣讲参考范文（五段式）",
        "title": prompt.get("sample_title") or prompt.get("title") or "参考范文",
        "meta": meta,
        "sections": sections,
        "footer": "由本地口试训练台导出 · 五段对应 1′/2′/4′/2′/1′ · 仅供个人练习",
    }


def to_docx(data: dict, path: Path) -> Path:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Microsoft YaHei"
    style.font.size = Pt(10.5)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    for s in doc.sections:
        s.top_margin = s.bottom_margin = Pt(54)
        s.left_margin = s.right_margin = Pt(64)

    t = doc.add_paragraph()
    t.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = t.add_run(data["title"])
    run.bold = True
    run.font.size = Pt(17)
    run.font.color.rgb = RGBColor(0x1A, 0x1A, 0x1A)

    sub = doc.add_paragraph()
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    srun = sub.add_run(data.get("subtitle") or f"{data['mode']}诊断报告")
    srun.font.size = Pt(10)
    srun.font.color.rgb = RGBColor(0x88, 0x88, 0x88)

    meta = doc.add_paragraph()
    meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    mrun = meta.add_run(data["meta"])
    mrun.font.size = Pt(9)
    mrun.font.color.rgb = RGBColor(0x66, 0x66, 0x66)

    for heading, lines in data["sections"]:
        h = doc.add_paragraph()
        hr = h.add_run(heading)
        hr.bold = True
        hr.font.size = Pt(11.5)
        hr.font.color.rgb = RGBColor(0xB4, 0x6A, 0x0F)
        for line in lines:
            p = doc.add_paragraph()
            r = p.add_run(str(line))
            r.font.size = Pt(10.5)
            p.paragraph_format.space_after = Pt(2)

    foot = doc.add_paragraph()
    foot.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fr = foot.add_run(data["footer"])
    fr.font.size = Pt(8)
    fr.font.color.rgb = RGBColor(0x99, 0x99, 0x99)

    doc.save(str(path))
    return path


def _pdf_font() -> str:
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for name, cand in (("YaHei", "msyh.ttf"), ("SimHei", "simhei.ttf"), ("SimSun", "simsun.ttc")):
        p = Path("C:/Windows/Fonts") / cand
        if p.exists() and cand.endswith(".ttf"):
            try:
                pdfmetrics.registerFont(TTFont(name, str(p)))
                return name
            except Exception:  # noqa: BLE001
                continue
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont

    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    return "STSong-Light"


def to_pdf(data: dict, path: Path) -> Path:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

    from xml.sax.saxutils import escape

    font = _pdf_font()
    doc = SimpleDocTemplate(str(path), pagesize=A4,
                            leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=16 * mm,
                            title=data["title"], author="Oral Exam Console")
    title_style = ParagraphStyle("t", fontName=font, fontSize=16, leading=22,
                                 alignment=1, spaceAfter=2, textColor=colors.HexColor("#111111"))
    sub_style = ParagraphStyle("s", fontName=font, fontSize=9, leading=13, alignment=1,
                               textColor=colors.HexColor("#888888"), spaceAfter=2)
    meta_style = ParagraphStyle("m", fontName=font, fontSize=8.5, leading=12, alignment=1,
                                textColor=colors.HexColor("#666666"), spaceAfter=10)
    h_style = ParagraphStyle("h", fontName=font, fontSize=11, leading=15, spaceBefore=8, spaceAfter=3,
                             textColor=colors.HexColor("#B46A0F"))
    b_style = ParagraphStyle("b", fontName=font, fontSize=9.5, leading=15, spaceAfter=2)
    f_style = ParagraphStyle("f", fontName=font, fontSize=7.5, leading=11, alignment=1,
                             textColor=colors.HexColor("#999999"), spaceBefore=12)

    flow = [Paragraph(escape(data["title"]), title_style),
            Paragraph(escape(data.get("subtitle") or f"{data['mode']}诊断报告"), sub_style),
            Paragraph(escape(data["meta"]), meta_style)]
    for heading, lines in data["sections"]:
        flow.append(Paragraph(escape(heading), h_style))
        for line in lines:
            if not str(line).strip():
                flow.append(Spacer(1, 3))
                continue
            flow.append(Paragraph(escape(str(line)).replace("\n", "<br/>"), b_style))
    flow.append(Paragraph(escape(data["footer"]), f_style))
    doc.build(flow)
    return path
