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
from reportlab.platypus import (
    KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from ..models import Poll, PollBallotCandidate, PollBallotConfig, PollBallotSubmission
from ..config import BASE_DIR
from ..utils.pdf_kit import _font
from .pdf_watermark_service import add_invisible_watermark

MARK_TEXT = {"agree": "○", "disagree": "×", "abstain": ""}
# 一行最多 6 名候选人（PDF 比电子选票宽，多放两人，纸张利用更充分）；
# 多了另起一张表，一张纸放不下时整块换页
MAX_COLUMNS_PER_BLOCK = 6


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
        "voter": ParagraphStyle(
            "voter", fontName=font, fontSize=10.5, leading=16, alignment=TA_RIGHT,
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


def _ballot_tables(
    candidates: list[PollBallotCandidate],
    marks: dict[int, str],
    writeins: list[tuple[int, str, str]],
    styles: dict,
    page_width: float,
) -> list[Table]:
    """候选人、符号和另选他人放在同一张表里，保持连续边框。

    另选他人不再显示序号，也没有独立符号行：对应候选人为不同意时，
    这一格的姓名本身视作同意另选人。
    """
    # 版式固定按 5 列分块，不再走配置里的 columns_per_row
    max_cols = MAX_COLUMNS_PER_BLOCK
    label_w = 64
    by_order = {order: name for order, name, _mark in writeins}
    tables = []
    start = 0
    for size in _block_sizes(len(candidates), max_cols):
        chunk = candidates[start:start + size]
        col_w = (page_width - label_w) / size
        header = [Paragraph("候选人", styles["label"])]
        symbols = [Paragraph("符号", styles["label"])]
        writein_names = [Paragraph("另选他人", styles["label"])]
        for offset, candidate in enumerate(chunk, start=start + 1):
            header.append(Paragraph(candidate.name or "", styles["cell"]))
            symbols.append(
                Paragraph(MARK_TEXT.get(marks.get(candidate.id, "abstain"), ""), styles["cell"])
            )
            writein_names.append(Paragraph(by_order.get(offset, ""), styles["cell"]))
        # 每块都按「本块人数」平分页宽：不满 6 人的行也跟着铺满、等宽居中，
        # 不会被挤在左边，也不会留下一条空列
        table = Table(
            [header, symbols, writein_names],
            colWidths=[label_w] + [col_w] * size,
            rowHeights=[30, 28, 30],
            hAlign="CENTER",
        )
        table.setStyle(TableStyle([
            ("GRID", (0, 0), (-1, -1), 0.8, colors.black),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("BACKGROUND", (0, 0), (0, -1), colors.Color(0.97, 0.97, 0.97)),
            # 候选人/符号与另选他人/符号之间不再留空白，仍是一条完整表格
        ]))
        tables.append(table)
        start += size
    return tables


def generate_ballot_pdf(
    poll: Poll,
    config: PollBallotConfig,
    candidates: Iterable[PollBallotCandidate],
    submission: PollBallotSubmission | None = None,
    *,
    exported_at: datetime | None = None,
    index: int = 1,
    total: int = 1,
    watermark_token: str | None = None,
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

    # 记名投票的选票要写清是谁投的；不记名投票即使库里有姓名也不印
    voter_name = ""
    if submission is not None and not poll.anonymous:
        voter_name = (submission.student_name or "").strip()
    if voter_name:
        story.append(Paragraph(f"投票人姓名：{voter_name}", styles["voter"]))
        story.append(Spacer(1, 6))

    marks, writeins = _mark_map(submission)
    # 候选人与另选他人放在同一张表里，中间不再出现第二张表的间隙；
    # 一张表连在一起，当前页放不下就整块换到下一页
    for table in _ballot_tables(candidates, marks, writeins, styles, usable):
        story.append(KeepTogether([table, Spacer(1, 4)]))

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

    exported_at = exported_at or datetime.now()
    footer = (
        f"导出自投票“{poll.title or '未命名投票'}”，"
        f"导出时间 {exported_at:%Y-%m-%d %H:%M}，"
        f"第{index}张/共{total}张"
    )

    def _draw_footer(canvas, doc_obj):
        canvas.saveState()
        canvas.setFont(_ballot_font(), 8)
        canvas.setFillColor(colors.HexColor("#666666"))
        canvas.drawCentredString(page_w / 2, 7 * mm, footer)
        canvas.restoreState()

    doc.build(story, onFirstPage=_draw_footer, onLaterPages=_draw_footer)
    pdf = buf.getvalue()
    if watermark_token:
        pdf = add_invisible_watermark(pdf, watermark_token)
    return pdf


def generate_ballot_zip(
    poll: Poll,
    config: PollBallotConfig,
    candidates: list[PollBallotCandidate],
    submissions: list[PollBallotSubmission],
    anonymous: bool,
    *,
    exported_at: datetime | None = None,
    watermark_token: str | None = None,
) -> bytes:
    """打包已提交选票；记名按学号_姓名_选票，不记名按选票_序号"""
    buf = io.BytesIO()
    exported_at = exported_at or datetime.now()
    ordered = sorted(submissions, key=lambda row: (row.submitted_at or datetime.min, row.id))
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for index, submission in enumerate(ordered, start=1):
            pdf = generate_ballot_pdf(
                poll, config, candidates, submission,
                exported_at=exported_at,
                index=index,
                total=len(ordered),
                watermark_token=watermark_token,
            )
            if anonymous:
                name = f"选票_{index:04d}.pdf"
            else:
                name = f"{submission.student_no}_{submission.student_name}_选票.pdf"
            zf.writestr(_safe_name(name), pdf)
    return buf.getvalue()
