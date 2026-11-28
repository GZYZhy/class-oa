"""电子选票 PDF：一张 A4，按纸质选票版式绘制候选人、符号、另选他人和说明。

现场只有填好的电子选票需要导出；空白模板后续可以复用同一个绘制函数。
"""

from __future__ import annotations

import io
import re
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Iterable

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..models import Poll, PollBallotCandidate, PollBallotConfig, PollBallotSubmission
from ..config import BASE_DIR
from ..utils.pdf_kit import _font

MARK_TEXT = {"agree": "○", "disagree": "×", "abstain": ""}
MAX_COLUMNS_PER_BLOCK = 12


def _block_sizes(total: int, max_cols: int) -> list[int]:
    """候选人多时平均分块，避免出现 10+2 这种第二行被拉得很宽的情况"""
    if total <= 0:
        return []
    blocks = (total + max_cols - 1) // max_cols
    base, extra = divmod(total, blocks)
    return [base + 1] * extra + [base] * (blocks - extra)
FANGSONG_FONT = "FangSong"
FANGSONG_PATH = BASE_DIR / "assets" / "fonts" / "ZhuqueFangsong-Regular.ttf"
_fangsong_registered = False


def _ballot_font() -> str:
    """优先仿宋；字体文件缺失时退回项目已有的宋体，别让导出直接挂掉"""
    global _fangsong_registered
    if _fangsong_registered:
        return FANGSONG_FONT
    if FANGSONG_PATH.exists():
        pdfmetrics.registerFont(TTFont(FANGSONG_FONT, str(FANGSONG_PATH)))
        _fangsong_registered = True
        return FANGSONG_FONT
    return _font()


def _safe_name(value: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', "_", value or "").strip() or "未命名"


def _styles():
    font = _ballot_font()
    return {
        "org": ParagraphStyle(
            "org", fontName=font, fontSize=13, leading=19, alignment=TA_CENTER,
            spaceAfter=2,
        ),
        "title": ParagraphStyle(
            "title", fontName=font, fontSize=18, leading=25, alignment=TA_CENTER,
            spaceAfter=2,
        ),
        "subtitle": ParagraphStyle(
            "subtitle", fontName=font, fontSize=10.5, leading=15, alignment=TA_CENTER,
            spaceAfter=10,
        ),
        "cell": ParagraphStyle(
            "cell", fontName=font, fontSize=10, leading=14, alignment=TA_CENTER,
        ),
        "label": ParagraphStyle(
            "label", fontName=font, fontSize=10, leading=14, alignment=TA_CENTER,
        ),
        "body": ParagraphStyle(
            "body", fontName=font, fontSize=9.5, leading=15, alignment=TA_LEFT,
        ),
        "date": ParagraphStyle(
            "date", fontName=font, fontSize=10.5, leading=16, alignment=TA_RIGHT,
        ),
    }


def _mark_map(submission: PollBallotSubmission | None) -> tuple[dict[int, str], list[tuple[int, str, str]]]:
    if not submission:
        return {}, []
    from ..models import PollBallotMark
    from ..database import SessionLocal

    # 调用方通常已经有 session；这个服务只拿 ORM 对象，按对象关系会复杂，
    # 所以这里用 submission 所属库的 session 取一次即可。
    # 实际上 API 会传 marks 已经解析好，保留这个分支主要方便独立调用。
    marks = getattr(submission, "_ballot_marks", None)
    if marks is None:
        db = SessionLocal()
        try:
            marks = (
                db.query(PollBallotMark)
                .filter(PollBallotMark.submission_id == submission.id)
                .all()
            )
        finally:
            db.close()
    by_candidate = {}
    writeins = []
    for mark in marks:
        if mark.candidate_id is not None:
            by_candidate[mark.candidate_id] = mark.mark or "abstain"
        elif (mark.mark or "") == "agree" and (mark.candidate_name or "").strip():
            writeins.append((
                mark.writein_order or 0,
                mark.candidate_name.strip(),
                mark.mark or "",
            ))
    writeins.sort(key=lambda row: row[0])
    return by_candidate, writeins


def _candidate_table(
    candidates: list[PollBallotCandidate],
    marks: dict[int, str],
    config: PollBallotConfig,
    styles: dict,
    page_width: float,
):
    """候选人表；超过每行列数时按块拆开"""
    max_cols = max(1, min(20, config.columns_per_row or MAX_COLUMNS_PER_BLOCK))
    label_w = 64
    tables = []
    start = 0
    for size in _block_sizes(len(candidates), max_cols):
        chunk = candidates[start:start + size]
        start += size
        col_w = (page_width - label_w) / len(chunk)
        header = [Paragraph("候选人", styles["label"])]
        symbols = [Paragraph("符号", styles["label"])]
        for candidate in chunk:
            header.append(Paragraph(candidate.name or "", styles["cell"]))
            symbols.append(Paragraph(MARK_TEXT.get(marks.get(candidate.id, "abstain"), ""), styles["cell"]))
        table = Table(
            [header, symbols],
            colWidths=[label_w] + [col_w] * len(chunk),
            rowHeights=[30, 28],
        )
        table.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.8, colors.black),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("BACKGROUND", (0, 0), (0, -1), colors.Color(0.97, 0.97, 0.97)),
        ]))
        tables.append(table)
    return tables


def _writein_tables(
    writeins: list[tuple[int, str, str]], slots: int, styles: dict, page_width: float,
) -> list[Table]:
    """另选他人：姓名 + 符号两行；人多时按列拆块，避免一格挤成一团"""
    slots = max(0, min(100, slots or 0))
    if not slots:
        return []
    label_w = 64
    max_cols = MAX_COLUMNS_PER_BLOCK
    by_order = {order: name for order, name, _mark in writeins}
    by_mark = {order: mark for order, _name, mark in writeins}
    tables = []
    start = 1
    for count in _block_sizes(slots, max_cols):
        end = start + count - 1
        col_w = (page_width - label_w) / count
        names = [Paragraph("另选他人", styles["label"])]
        symbols = [Paragraph("符号", styles["label"])]
        for order in range(start, end + 1):
            names.append(Paragraph(by_order.get(order, ""), styles["cell"]))
            symbols.append(Paragraph(MARK_TEXT.get(by_mark.get(order, "abstain"), ""), styles["cell"]))
        table = Table(
            [names, symbols],
            colWidths=[label_w] + [col_w] * count,
            rowHeights=[30, 28],
        )
        table.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.8, colors.black),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("BACKGROUND", (0, 0), (0, -1), colors.Color(0.97, 0.97, 0.97)),
        ]))
        tables.append(table)
        start = end + 1
    return tables


def generate_ballot_pdf(
    poll: Poll,
    config: PollBallotConfig,
    candidates: Iterable[PollBallotCandidate],
    submission: PollBallotSubmission | None = None,
) -> bytes:
    """生成一张选票 PDF；submission 为空时是空白模板"""
    candidates = list(candidates)
    styles = _styles()
    buf = io.BytesIO()
    page_w, page_h = landscape(A4)
    margin = 14 * mm
    doc = SimpleDocTemplate(
        buf, pagesize=landscape(A4),
        leftMargin=margin, rightMargin=margin,
        topMargin=margin, bottomMargin=margin,
        title=f"{poll.title or '选票'}",
        author="class-oa",
    )
    usable = page_w - 2 * margin
    story = []

    org = (config.org_name or "").strip()
    title = (config.ballot_title or poll.title or "选票").strip()
    subtitle = (config.subtitle or "").strip()
    if org:
        story.append(Paragraph(org, styles["org"]))
    story.append(Paragraph(title, styles["title"]))
    if subtitle:
        story.append(Paragraph(subtitle, styles["subtitle"]))
    else:
        story.append(Spacer(1, 8))

    marks, writeins = _mark_map(submission)
    for table in _candidate_table(candidates, marks, config, styles, usable):
        story.append(table)
        story.append(Spacer(1, 4))

    # 另选他人栏数与候选人数量一致：示例选票有多少候选人就有多少另选栏
    for writein_table in _writein_tables(writeins, len(candidates), styles, usable):
        story.append(writein_table)
        story.append(Spacer(1, 4))

    instructions = (config.instructions or "").strip()
    if instructions:
        story.append(Spacer(1, 10))
        story.append(Paragraph("选票填写说明：", styles["body"]))
        for line in instructions.splitlines():
            line = line.strip()
            if line:
                story.append(Paragraph(line, styles["body"]))

    story.append(Spacer(1, 18))
    # 选票日期统一用投票截止日期，不再由填票人自填
    end_at = poll.end_at
    if end_at:
        date_text = f"{end_at.year}年{end_at.month}月{end_at.day}日"
    else:
        date_text = "　　年　　月　　日"
    story.append(Paragraph(date_text, styles["date"]))

    doc.build(story)
    return buf.getvalue()


def generate_ballot_zip(
    poll: Poll,
    config: PollBallotConfig,
    candidates: list[PollBallotCandidate],
    submissions: list[PollBallotSubmission],
    anonymous: bool,
) -> bytes:
    """打包已提交选票；记名按学号_姓名_选票，不记名按选票_序号"""
    buf = io.BytesIO()
    ordered = sorted(submissions, key=lambda row: (row.submitted_at or datetime.min, row.id))
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for index, submission in enumerate(ordered, start=1):
            pdf = generate_ballot_pdf(poll, config, candidates, submission)
            if anonymous:
                name = f"选票_{index:04d}.pdf"
            else:
                name = f"{submission.student_no}_{submission.student_name}_选票.pdf"
            zf.writestr(_safe_name(name), pdf)
    return buf.getvalue()
