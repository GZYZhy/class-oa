"""电子选票 PDF：一张 A4，按纸质选票版式绘制候选人、符号、另选他人和说明。

现场只有填好的电子选票需要导出；空白模板后续可以复用同一个绘制函数。

另有一份**计票报告**（`generate_tally_report_pdf`）：选举结束后由发起人/管理员生成，
是一张竖版 A4 的公文式正文 + 得票情况表 + 监票人/计票人落款。它和选票不是同一版式，
但字号、字体、水印、页脚这些基础设施是共用的，所以放在同一个模块里。
"""

from __future__ import annotations

import io
import os
import re
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Iterable

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.units import mm
from reportlab.platypus import (
    Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from ..models import Poll, PollBallotCandidate, PollBallotConfig, PollBallotSubmission
from ..config import BASE_DIR, settings
from ..utils.pdf_kit import _font, _title_font
from .pdf_watermark_service import add_invisible_watermark

def _site_label() -> str:
    """页脚「导出自」后面的名字：站点大标题，不是选举名

    和前端的页头大标题同源 —— 前端 SITE.name 读 site-config.js 的 name，
    那个值是入口脚本从 .env 的 SITE_NAME 注入的；后端读的也是同一个变量。
    留空时回落 app_name，和通知/两步验证里的发信人口径一致
    （见 api/notices.py、api/two_factor.py）。
    """
    return settings.site_name.strip() or settings.app_name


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
    # 只有标题换思源宋体，其余（含机构名、正文、落款）仍是仿宋
    title_font = _title_font()
    return {
        "org": ParagraphStyle(
            "org", fontName=font, fontSize=13, leading=19, alignment=TA_CENTER,
            spaceAfter=2,
        ),
        "title": ParagraphStyle(
            "title", fontName=title_font, fontSize=18, leading=25, alignment=TA_CENTER,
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
    # 选票日期统一用选举截止日期，不再由填票人自填
    end_at = poll.end_at
    if end_at:
        date_text = f"{end_at.year}年{end_at.month}月{end_at.day}日"
    else:
        date_text = "　　年　　月　　日"
    story.append(Paragraph(date_text, styles["date"]))

    exported_at = exported_at or datetime.now()
    footer = (
        f"导出自“{_site_label()}”，"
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


# ---------- 计票报告 ----------

# 计票报告存档目录：每场只有一份，生成时写进这个目录，之后「下载」读的就是它。
# 放 data/ 下面是因为 docker-compose 把 data 挂成了卷 —— 重建容器不会把签好字的
# 报告弄丢；备份也只打包 data 一个目录。
# 目录吃环境变量（照 LEAVE_DIR / EXPORT_DIR 的先例）：接口测试一起后端就会写文件，
# 不给它一个临时目录，测试产物会落进真实数据目录，事后没人清得掉
TALLY_REPORT_DIR = Path(
    os.environ.get("TALLY_REPORT_DIR") or BASE_DIR / "data" / "tally_reports"
)


def tally_report_path(poll_id: int) -> Path:
    """某场选举的计票报告存档路径（一份，文件名就是 poll_id）"""
    return TALLY_REPORT_DIR / f"{poll_id}.pdf"


# 签字图的框：宽 120pt 够写三四个字，高 34pt 不至于把两行落款撑得太开。
# 框是「最大」不是「固定」——图按等比缩放，宽扁的签字不会变形
SIGN_BOX = (120, 34)
# SimpleDocTemplate 给正文框默认留的内边距（左右各一份，共占 12pt 可用宽度）
FRAME_PAD = 6
# 没有可印的签字时，落款处印这条横线给人手写
SIGN_UNDERLINE = "＿" * 7


def _report_styles() -> dict:
    """公文式正文：标题 22pt、正文 12pt 行距 24pt、首行缩进两个字

    首行缩进用 absolute 的 firstLineIndent=24（两个 12pt 字），不用全角空格 ——
    reportlab 对段首空格的处理跟浏览器不一样，用空格会缩得忽多忽少。
    """
    font = _ballot_font()
    return {
        # 计票报告的标题同样用思源宋体，正文（问候语、正文、表格、落款）保持仿宋
        "title": ParagraphStyle(
            "r-title", fontName=_title_font(), fontSize=22, leading=34,
            alignment=TA_CENTER, spaceAfter=20,
        ),
        "greet": ParagraphStyle("r-greet", fontName=font, fontSize=12, leading=24),
        "body": ParagraphStyle(
            "r-body", fontName=font, fontSize=12, leading=24,
            firstLineIndent=24, spaceAfter=2,
        ),
        "head": ParagraphStyle(
            "r-head", fontName=font, fontSize=11, leading=16, alignment=TA_CENTER,
        ),
        "cell": ParagraphStyle(
            "r-cell", fontName=font, fontSize=11, leading=16, alignment=TA_CENTER,
        ),
        "sign": ParagraphStyle("r-sign", fontName=font, fontSize=12, leading=26),
        "date": ParagraphStyle(
            "r-date", fontName=font, fontSize=12, leading=24, alignment=TA_RIGHT,
        ),
    }


def _vote_table(rows: list[dict], styles: dict, usable: float) -> Table:
    """得票情况表：和页面上的票数表同一份数据、同样的列

    另选他人的行没有 candidate_id，名字后标「（另选）」区分 —— 纸面上没法像网页那样
    挂个 tag，只能写进名字里。
    """
    data = [[
        Paragraph(text, styles["head"])
        for text in ("候选人", "同意", "不同意", "弃权", "同意率")
    ]]
    for row in rows:
        name = row.get("name") or ""
        if row.get("is_writein"):
            name = f"{name}（另选）"
        data.append([
            Paragraph(name, styles["cell"]),
            Paragraph(str(row.get("agree", 0)), styles["cell"]),
            Paragraph(str(row.get("disagree", 0)), styles["cell"]),
            Paragraph(str(row.get("abstain", 0)), styles["cell"]),
            Paragraph(f'{row.get("percent", 0)}%', styles["cell"]),
        ])
    table = Table(
        data,
        colWidths=[usable * 0.4] + [usable * 0.15] * 4,
        hAlign="CENTER",
        repeatRows=1,  # 候选人多到要换页时，表头跟着翻到下一页
    )
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.8, colors.black),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BACKGROUND", (0, 0), (-1, 0), colors.Color(0.94, 0.94, 0.94)),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    return table


def _pct(part: int, whole: int) -> str:
    """百分比：整数不带小数点，除不尽留一位

    应到会 / 实到会是手填的，schema 只挡负数，0 也可能传进来 —— 除不了就写 0，
    别在纸上印出「None%」。整数时写「100%」而不是「100.0%」，公文里不这么写。
    """
    if whole <= 0:
        return "0"
    value = round(part * 100 / whole, 1)
    return f"{value:.0f}" if value.is_integer() else f"{value:.1f}"


def _election_note(candidate_total: int, seats: int) -> str:
    """本次是等额还是差额选举；差额的还要报一个差额率

    等额 = 选票上的候选人正好等于应选名额；多出来的都算差额。差额率按公文习惯
    写「差额人数 / 应选名额」，不是除以候选人总数 —— 差额率和候选人数放在一起
    算，同一个差额在不同规模下会得出两个数，说不清。

    候选人没配、名额没设（数据不全）就返回空串：宁可少印一句，也别在凭证上
    写「本次为等额选举」这种可能是错的话。
    """
    if candidate_total <= 0 or seats <= 0:
        return ""
    if candidate_total <= seats:
        return "本次为等额选举。"
    return f"本次为差额选举（差额率{_pct(candidate_total - seats, seats)}%）。"


def _sign_flowable(sign: Path | None) -> Image | None:
    """签字图缩到 SIGN_BOX 以内；读不出图就当没签（宁可留空也不能让报告生不出来）"""
    if sign is None:
        return None
    try:
        px_w, px_h = ImageReader(str(sign)).getSize()
    except Exception:  # noqa: BLE001 —— 坏图/半截文件都可能，统一按「没签」处理
        return None
    if not px_w or not px_h:
        return None
    scale = min(SIGN_BOX[0] / px_w, SIGN_BOX[1] / px_h)
    return Image(str(sign), width=px_w * scale, height=px_h * scale)


def _signature_blocks(
    supervisor_name: str,
    supervisor_sign: Path | None,
    counter_name: str,
    counter_sign: Path | None,
    styles: dict,
) -> Table:
    """落款两行：打印姓名在左、签字在右，整块贴着页面右边距

    一行里三格：标签 | 姓名 | 签字位。原来姓名放在最后一格、列宽又固定 116pt，
    短名字后面就拖出一大段空白，签字图反而挤在姓名左边、和它对调了位置。

    现在签字那格的宽度按图的实际宽度算（没图时按手写横线算），整块右对齐 ——
    签字贴着右边距，姓名紧跟标签，中间不再夹着无意义的空白。

    图直接塞进「监票人：张三」这一行会把姓名盖住（行内图的基线和行距是两套坐标），
    交给表格就没有这问题：图在自己的单元格里垂直居中，行高由它撑。
    """
    font, size = styles["sign"].fontName, styles["sign"].fontSize
    label_w = max(
        pdfmetrics.stringWidth(text, font, size) for text in ("监票人：", "计票人：")
    ) + 6
    name_w = max(
        pdfmetrics.stringWidth(name or "", font, size)
        for name in (supervisor_name, counter_name)
    )
    # 一两个字的姓名也别挤成一条，至少留三个字的宽度
    name_w = max(name_w + 10, 3 * size)
    images = [_sign_flowable(supervisor_sign), _sign_flowable(counter_sign)]
    sign_w = max(
        [image.drawWidth for image in images if image is not None]
        + [pdfmetrics.stringWidth(SIGN_UNDERLINE, font, size)]
    ) + 8

    rows = []
    for label, name, image in (
        ("监票人：", supervisor_name, images[0]),
        ("计票人：", counter_name, images[1]),
    ):
        rows.append([
            Paragraph(label, styles["sign"]),
            Paragraph(name, styles["sign"]) if name else "",
            image if image is not None else Paragraph(SIGN_UNDERLINE, styles["sign"]),
        ])
    table = Table(
        rows,
        colWidths=[label_w, name_w, sign_w],
        hAlign="RIGHT",
    )
    table.setStyle(TableStyle([
        ("ALIGN", (0, 0), (0, -1), "RIGHT"),   # 标签贴着姓名
        ("ALIGN", (1, 0), (1, -1), "LEFT"),    # 姓名紧跟标签
        ("ALIGN", (2, 0), (2, -1), "LEFT"),    # 签字位紧接姓名，右缘贴页面边距
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 2),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    return table


def _title_paragraph(text: str, styles: dict, usable: float) -> Paragraph:
    """报告标题：长标题自动缩字号，别让最后只剩一个字掉到第二行

    22pt 放不下就依次试 20/18/16，实在还放不下才允许折行 —— 折行本身没问题，
    难看的是一行末尾只剩一个「告」。
    """
    for size in (22, 20, 18, 16):
        if pdfmetrics.stringWidth(text, styles["title"].fontName, size) <= usable:
            if size != styles["title"].fontSize:
                style = ParagraphStyle(
                    "r-title-fit", parent=styles["title"], fontSize=size, leading=size * 1.5,
                )
                return Paragraph(text, style)
            return Paragraph(text, styles["title"])
    return Paragraph(text, styles["title"])


def generate_tally_report_pdf(
    poll: Poll,
    result: dict,
    *,
    title: str = "计票报告",
    attendees_expected: int,
    attendees_present: int,
    candidate_total: int = 0,
    seats: int = 0,
    supervisor_name: str = "",
    supervisor_sign: Path | None = None,
    counter_name: str = "",
    counter_sign: Path | None = None,
    exported_at: datetime | None = None,
    watermark_token: str | None = None,
) -> bytes:
    """生成一张「计票报告」PDF（竖版 A4）

    数字的口径（`result` 就是 ballot_result 的返回值，别在这里重新数一遍票）：

    - **发出选票 = 实到会人数**：纸质流程是到场的人一人一张，所以发出多少由「实到」
      决定，不是由名单人数决定 —— 名单 35 人、实到 30 人时发出的是 30 张。
    - **收回选票 = 平台实际提交张数**（含无效票），所以 收回 = 有效 + 无效。
    - **应到 / 实到由生成时手填**（会议实况系统无从得知），接口那边已经校验
      实到 ≤ 应到 且 收回 ≤ 实到，所以正文里那句「收回选票数少于发出选票数」
      可以放心按比较结果写：相等时写「一致」，不能硬写「少于」。
    """
    styles = _report_styles()
    exported_at = exported_at or datetime.now()

    issued = max(attendees_present, 0)
    returned = int(result.get("total_submissions", 0))
    valid = int(result.get("valid_count", 0))
    invalid = int(result.get("invalid_count", 0))
    if returned < issued:
        compare_text = "收回选票数少于发出选票数，本次选举有效。"
    elif returned == issued:
        compare_text = "收回选票数与发出选票数一致，本次选举有效。"
    else:
        # 正常走不到（接口拦过），手改库时至少别印出一句自相矛盾的「少于」
        compare_text = "收回选票数多于发出选票数，请核对发放与收回记录。"

    # 等额/差额这一句单独算好，数据不齐时是空串、整段不出现
    election_note = _election_note(candidate_total, seats)

    buf = io.BytesIO()
    page_w, page_h = A4
    margin_x, margin_y = 22 * mm, 20 * mm
    doc = SimpleDocTemplate(
        buf, pagesize=A4,
        leftMargin=margin_x, rightMargin=margin_x,
        topMargin=margin_y, bottomMargin=margin_y,
        title=(title or "计票报告"),
        author="class-oa",
    )
    # 排版可用宽度要减掉 SimpleDocTemplate 给正文框默认留的 6pt 内边距：
    # 只按「页宽 - 左右页边距」算会让标题判断差 12pt，正好卡掉一个字
    usable = page_w - 2 * margin_x - 2 * FRAME_PAD

    story = [
        _title_paragraph((title or "计票报告").strip(), styles, usable),
        Paragraph("各位同志：", styles["greet"]),
        Paragraph(
            "受大会委托，我作为监票人，现在向各位报告计票情况。",
            styles["body"],
        ),
        Paragraph(
            "根据相关规定，监票人、计票人在会议主持人的组织下，"
            "对本次选举进行了监票、计票工作。",
            styles["body"],
        ),
        # 数字两侧一律不留空格：留了空格就等于给 reportlab 一个断点，
        # 行尾放不下时整个「23 张」会被挤到下一行，出现「收回选票」一行、
        # 「23 张」一行的孤行（CJK 无空格时才逐字折行）
        Paragraph(
            f"本次应到会{attendees_expected}人，实到会{attendees_present}人，"
            f"到会率{_pct(attendees_present, attendees_expected)}%；"
            f"共发出选票{issued}张，收回选票{returned}张，"
            f"收回选票数占发出总数的{_pct(returned, issued)}%。{compare_text}",
            styles["body"],
        ),
        Paragraph(
            f"经清点核对：有效票{valid}张，无效票{invalid}张。",
            styles["body"],
        ),
        # 先交代这次是等额还是差额，再看票数 —— 读者判断「得票够不够」的前提
        *([Paragraph(election_note, styles["body"])] if election_note else []),
        Paragraph("得票情况如下：", styles["body"]),
        Spacer(1, 8),
        _vote_table(list(result.get("candidates") or []), styles, usable),
        Spacer(1, 14),
        Paragraph("以上计票结果已经监票人、计票人共同核对无误。", styles["body"]),
        Paragraph("特此报告。", styles["body"]),
        Spacer(1, 24),
        _signature_blocks(supervisor_name, supervisor_sign, counter_name, counter_sign, styles),
        Paragraph(
            f"{exported_at.year}年{exported_at.month}月{exported_at.day}日",
            styles["date"],
        ),
    ]

    footer = (
        f"计票报告 · 导出自“{_site_label()}”，"
        f"导出时间 {exported_at:%Y-%m-%d %H:%M}"
    )

    def _draw_footer(canvas, doc_obj):
        canvas.saveState()
        canvas.setFont(_ballot_font(), 8)
        canvas.setFillColor(colors.HexColor("#666666"))
        canvas.drawCentredString(page_w / 2, 9 * mm, footer)
        canvas.restoreState()

    doc.build(story, onFirstPage=_draw_footer, onLaterPages=_draw_footer)
    pdf = buf.getvalue()
    if watermark_token:
        pdf = add_invisible_watermark(pdf, watermark_token)
    return pdf
