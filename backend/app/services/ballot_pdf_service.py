"""电子选票 PDF：一张 A4，按纸质选票版式绘制候选人、符号、另选他人和说明。

现场只有填好的电子选票需要导出；空白模板后续可以复用同一个绘制函数。

另有一份**计票报告**（`generate_tally_report_pdf`）：选举结束后由发起人/管理员生成，
是一张竖版 A4 的公文式正文 + 得票情况表 + 监票人/计票人落款。它和选票不是同一版式，
但字号、字体、水印、页脚这些基础设施是共用的，所以放在同一个模块里。
"""

from __future__ import annotations

import hashlib
import hmac
import io
import os
import re
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Iterable
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import (
    Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle,
)

from ..models import Poll, PollBallotCandidate, PollBallotConfig, PollBallotSubmission
from ..config import BASE_DIR, settings
from ..utils.pdf_kit import _font, _mix, _title_font
from .pdf_watermark_service import add_invisible_watermark, watermark_identity


class _MixedParagraph(Paragraph):
    """票面段落：主字体缺的字（○、① 这类符号）自动换成补字字体

    朱雀仿宋没有 U+25CB「○」—— 选票上「同意的画○」和符号栏会印成空白。补字逻辑本来
    只挂在 pdf_kit._Paragraph 上，而票面用的是原生 Paragraph（不参与避头尾规则），
    所以在这儿补一层：_mix 只把缺字的字符包成 <font name=补字字体>，全角 1em 宽，
    折行位置一个都不动。
    """

    def __init__(self, text, style=None, *args, **kw):
        super().__init__(_mix(text), style, *args, **kw)


# 本模块后面所有 Paragraph(...) 一律走补字版，不用逐处改
Paragraph = _MixedParagraph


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
def _ballot_font() -> str:
    """票面字体 = 正文那套朱雀仿宋（由 pdf_kit 统一注册，这儿不再各存一份）

    以前这里单独注册了一份字体（FANGSONG_FONT / FANGSONG_PATH），与 pdf_kit 各存一份；
    同一个字在进程里挂两个字体名，一旦两边字宽不一样，_shrink 与
    盖章定位就会各算各的，出了问题还看不出是哪份字体干的。
    """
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
        # 封面：机构名 21pt、票名 26pt，和纸质封面一样只放这两行大字
        "cover_org": ParagraphStyle(
            "cover_org", fontName=font, fontSize=21, leading=32,
            alignment=TA_CENTER, spaceAfter=10,
        ),
        "cover_title": ParagraphStyle(
            "cover_title", fontName=title_font, fontSize=26, leading=38,
            alignment=TA_CENTER,
        ),
    }


def _fit_heading_style(base: ParagraphStyle, size: int) -> ParagraphStyle:
    if size == base.fontSize:
        return base
    return ParagraphStyle("cover-fit", parent=base, fontSize=size, leading=size * 1.45)


# 折行的优先断点：断在这些字后面，多半落在词尾（「委员会 / 第一次…」），
# 比硬按一半切（「委员会第一 / 次党员…」）读着顺。
# 不收「学」：「大学」后面断开固然好，「学生」后面断开却是把词劈了
_BREAK_AFTER = "，。、；：的和与及会后部门院组室委局处司厅届"


def _heading_break(text: str, font: str, size: float, usable: float) -> int:
    """在字数一半附近挑个断点：半个字差以内优先落在词尾，都不行就正中切"""
    mid = (len(text) + 1) // 2
    picks = sorted(
        (p for p in range(max(1, mid - 3), min(len(text), mid + 3) + 1)
         if text[p - 1] in _BREAK_AFTER),
        key=lambda p: abs(p - mid),
    )
    for p in picks:
        if (pdfmetrics.stringWidth(text[:p], font, size) <= usable
                and pdfmetrics.stringWidth(text[p:], font, size) <= usable):
            return p
    return mid


def _fit_heading(
    text: str, base: ParagraphStyle, usable: float, sizes: tuple[int, ...],
) -> Paragraph:
    """封面大字：先缩字号压成一行，压不住再折成两行，两行尽量一样长

    封面只有半页宽，长机构名、长票名一行放不下很常见。先按档位缩字号
    （最小到 20pt/17pt —— 再小就不像封面标题了），缩到底还放不下才折行。
    折行不是让 reportlab 按宽度切到哪算哪：那样会折出「…学生代表大 /
    会代表选举选票」，一行顶满、一行剩个零头；这里对半分，并在断点附近
    找词尾，读起来顺、两行也齐。
    """
    font = base.fontName
    for size in sizes:
        if pdfmetrics.stringWidth(text, font, size) <= usable:
            return Paragraph(text, _fit_heading_style(base, size))
    for size in sizes:
        p = _heading_break(text, font, size, usable)
        head, tail = text[:p], text[p:]
        if (pdfmetrics.stringWidth(head, font, size) <= usable
                and pdfmetrics.stringWidth(tail, font, size) <= usable):
            return Paragraph(f"{head}<br/>{tail}", _fit_heading_style(base, size))
    return Paragraph(text, base)


PAGE_NO_SIZE = 8
PAGE_NO_COLOR = colors.HexColor("#666666")
# 续页页眉（票名 + 续表）：9pt 小字，压在正文上边距里，比正文低一档
HEADER_SIZE = 9
HEADER_COLOR = colors.HexColor("#333333")
HEADER_TOP = 10 * mm

# 封面左下角那枚「已计入统计」的戳：只有导出已投的票才盖，空白票不盖。
# 五行的底子（四行说明 + 最后一行校验码），窄了排不下
STAMP_COLOR = colors.HexColor("#E01B1B")
STAMP_W = 80 * mm
STAMP_H = 32 * mm
STAMP_Y = 18 * mm
STAMP_PAD = 4 * mm
STAMP_SIZE = 9.5
STAMP_LEAD = 5 * mm

# ---- 校验码 ---------------------------------------------------------------
#
# 章里最后那行「校验码」是这份材料在库里的**位置**（或版本），不是内容摘要：
#     第 1 位    种类：B 选票 / T 计票报告 / A 请假审批表 / E 电动车申请表 / P 电动车承诺书
#                      C 证明成品 / S 报送盖章成品
#     接下来 4 位  记录号（投票是 poll id；办件成品是 leave_requests / ev_pass_requests id）
#     再 5 位    记录号（选票是投票记录 id；报告一场一份填 0；办件成品是内容版本摘要）
#     末 2 位    校验位：抄错一位就过不了，不会查到「另一张票」
# 拿着码去后台查，能把这票**应有的样子**调出来 —— 纸、PDF、屏幕三边逐项
# 对，对得上就说明纸上的字没被改过。
#
# 校验位里掺着**这一场的发起时刻**（精确到整分钟）。这么做是为了堵一个真
# 存在的洞：删一场投票是连票带报告一起硬删的，而 SQLite 的自增 id 取的是
# 「当前最大值 +1」，删掉的号会被**重新发出去**。删掉一场只有 25 张票的选
# 举、再建一场 25 人的，新票很可能又拿到同一批号；场次号是最后一场时也会
# 被复用。号撞上了、纸就对到了别人的票上 —— 比查不到还坏。掺了发起时刻，
# 号撞上、时刻也撞不上（差一分钟就对不上），校验位当场露馅。
#
# 早先做的是「HMAC 全文指纹」，那种码只有在**手上还有 PDF 原件**时才核得
# 动：纸质件没有原件，而照着纸面手抄永远不可能逐字还原 PDF 文本（空格、
# 折行、页码、导出人都不一样），校验码就成了只能自证、核不了纸的东西。
#
# 代价有两条，得说清：
#   1. 必须联网查库才能核。码本身只能验出「抄没抄错」，验不出「对不对」；
#   2. 码不防「照抄」。伪造者把真票连码带字复印一份，两份的码一模一样，
#      这种情况只能靠发放登记、存档副本和监票人签字去发现。
CHECK_CODE_LEN = 12
CHECK_CODE_GROUPS = (4, 4, 4)
# Crockford Base32：去掉 I、L、O、U，手抄、口述不会把 1 认成 I、0 认成 O
_CHECK_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
# 抄的人常把 O 写成 0、I/L 写成 1，认下来，别为一个字母把人挡在门外
_CODE_REDEEM = {"O": "0", "I": "1", "L": "1", "U": "V"}
_CODE_KINDS = {
    "B": "ballot",
    "T": "tally",
    "A": "leave_form",
    "E": "ev_pass_form",
    "P": "ev_promise",
    "C": "certificate_result",
    "S": "submission_result",
    "R": "attendance_sheet",
    "H": "checkin_sheet",
}
_CODE_KIND_CHARS = {kind: char for char, kind in _CODE_KINDS.items()}
_CODE_POLL_LEN = 4
_CODE_RECORD_LEN = 5
_CODE_CHECK_LEN = 2
_CODE_POLL_MAX = 32 ** _CODE_POLL_LEN - 1
_CODE_RECORD_MAX = 32 ** _CODE_RECORD_LEN - 1
_CODE_EPOCH = datetime(1970, 1, 1)


def poll_stamp(created_at: datetime | None) -> int:
    """场次的「发起时刻」换算成整分钟数，当校验位的盐

    不取模：取模就有循环，隔上几年会转回同一个值，白留个洞。相差一分钟就是
    两个不同的值，删掉重建的场次不可能撞上。
    """
    moment = created_at or _CODE_EPOCH
    return int((moment - _CODE_EPOCH).total_seconds() // 60)


def _check_key() -> bytes:
    """校验位的密钥：由会话密钥再派生一份专用子密钥，不直接拿会话密钥用"""
    from ..config import resolve_session_secret

    secret = resolve_session_secret().encode("utf-8")
    return hmac.new(secret, b"class-oa/ballot-check/v1", hashlib.sha256).digest()


def _check_digits(kind: str, poll_id: int, record_id: int, stamp: int) -> str:
    """两位校验位：带密钥算的，随便编个号撞不出能过校验的码

    payload 里掺了**本实例的实例码**（data/.watermark.json 里那份）。不掺的话
    校验位只有 2 个字符 = 10 bit，一台机器上印的码拿到另一台上会有 1/1024 的
    概率「恰好」通过，然后指到那台机器同号记录上 —— 认错人比查不到更糟。
    掺进去之后跨实例**必然**对不上（两台各自生成实例码，撞上的概率是零）。
    """
    try:
        instance = watermark_identity()[0]
    except Exception:  # noqa: BLE001 —— 取不到身份也不该让出报告失败
        instance = ""
    digest = hmac.new(
        _check_key(),
        f"{instance}|{kind}|{poll_id}|{record_id}|{stamp}".encode("utf-8"),
        hashlib.sha256,
    ).digest()
    return "".join(_CHECK_ALPHABET[byte % 32] for byte in digest[:_CODE_CHECK_LEN])


def _encode_number(value: int, length: int) -> str:
    chars = []
    for _ in range(length):
        chars.append(_CHECK_ALPHABET[value % 32])
        value //= 32
    return "".join(reversed(chars))


def _decode_number(digits: str) -> int | None:
    value = 0
    for char in digits:
        index = _CHECK_ALPHABET.find(char)
        if index < 0:
            return None
        value = value * 32 + index
    return value


def make_check_code(
    kind: str, doc_id: int, revision: int = 0, created_at: datetime | None = None,
) -> str:
    """发一个校验码：种类位 + 材料号 + 记录/版本号 + 校验位，12 位分 4-4-4

    对选票/计票报告，`doc_id` 是场次 id、`revision` 是投票记录 id（报告填 0）；
    对请假审批表、电动车申请表/承诺书，`doc_id` 是办件 id、`revision` 是内容版本的
    摘要值。`created_at` 是这张单子不可变的发起/提交时刻 —— 校验位靠它认这张单子；
    它不随补签字/补意见变化，所以旧版本的码仍然验得过，查询时再拿版本号判断是否过时。
    """
    if kind not in _CODE_KIND_CHARS:
        raise ValueError(f"不认识的文档种类：{kind}")
    if not 0 <= doc_id <= _CODE_POLL_MAX:
        raise ValueError("记录号超出校验码能表示的范围")
    if not 0 <= revision <= _CODE_RECORD_MAX:
        raise ValueError("版本号超出校验码能表示的范围")
    raw = (
        _CODE_KIND_CHARS[kind]
        + _encode_number(doc_id, _CODE_POLL_LEN)
        + _encode_number(revision, _CODE_RECORD_LEN)
        + _check_digits(kind, doc_id, revision, poll_stamp(created_at))
    )
    parts, at = [], 0
    for size in CHECK_CODE_GROUPS:
        parts.append(raw[at:at + size])
        at += size
    return "-".join(parts)


def poll_check_code(
    kind: str, poll_id: int, record_id: int = 0, created_at: datetime | None = None,
) -> str:
    """选票/计票报告发码的旧入口：语义与 `make_check_code` 相同"""
    return make_check_code(kind, poll_id, record_id, created_at)


def parse_check_code(code: str) -> tuple[str, int, int, str] | None:
    """把码拆回 `(种类, 记录号, 记录/版本号, 校验位)`；格式不对一律 None

    这里只认形状，不判真伪 —— 判真伪要用这一场的发起时刻重算校验位，那一步
    是 `check_code_matches`。分两步是为了让「码抄错了」和「号被别的场次用掉
    了」这两种情况各自说清楚。
    """
    raw = re.sub(r"[\s\-]", "", (code or "")).upper()
    raw = "".join(_CODE_REDEEM.get(char, char) for char in raw)
    if len(raw) != CHECK_CODE_LEN:
        return None
    kind = _CODE_KINDS.get(raw[0])
    if kind is None:
        return None
    poll_id = _decode_number(raw[1:1 + _CODE_POLL_LEN])
    record_id = _decode_number(
        raw[1 + _CODE_POLL_LEN:1 + _CODE_POLL_LEN + _CODE_RECORD_LEN]
    )
    if poll_id is None or record_id is None:
        return None
    return kind, poll_id, record_id, raw[-_CODE_CHECK_LEN:]


def check_code_matches(
    parsed: tuple[str, int, int, str], created_at: datetime | None,
) -> bool:
    """拿这一场的发起时刻重算校验位，和码里带的比

    对不上有两种可能：数字抄错了，或者这张纸出自一场已被删除、场次号被后来
    的场次用掉的选举 —— 两种都不能把记录当成手里那张纸。
    """
    kind, poll_id, record_id, given = parsed
    expected = _check_digits(kind, poll_id, record_id, poll_stamp(created_at))
    return expected == given


def _numbered_canvas(
    footer: str, *, page_w: float, page_h: float, left_x: float, right_x: float,
    y: float, skip: int, header: str = "", stamp: list[str] | None = None,
    header_right: str = "续表",
):
    """页脚带「第x页，共y页」的 canvas

    总页数得等所有页排完才知道，所以先把每页的绘制状态攒下来，最后统一回填：
    边排边写只能写出「第x页」，写不出「共y页」。

    前 `skip` 页是封面 —— 封面不写页脚、也不占页数，正文才从「第1页」算起。
    传了 `header` 的（选票）从正文第二页起在页顶补一行：左边票名、右边「续表」，
    换页后单看这一页也知道是哪张票、接着哪张表。`header_right` 是右边那两个字 ——
    选票说「续表」，个人信息表说「续页」，两种材料各说各的行话。

    传了 `stamp` 的在封面左下角盖一枚戳 —— 那是「这张票已经算进统计了」的
    凭证，所以只给导出已投的票，空白票不盖。
    """

    class _PageNumberedCanvas(canvas.Canvas):
        def __init__(self, *args, **kwargs):
            self._pages: list[dict] = []
            super().__init__(*args, **kwargs)

        def showPage(self):
            self._pages.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            total = len(self._pages) - skip
            for no, state in enumerate(self._pages, start=1):
                self.__dict__.update(state)
                if stamp and no <= skip:
                    # 封面（skip=1 时是第 1 页）左下角盖章：位置是页坐标，
                    # 不跟正文的排版走，所以放在 canvas 这一层画
                    self._draw_stamp(stamp)
                if no > skip:
                    self._draw_footing(no - skip, total)
                    if header and no > skip + 1:
                        self._draw_header()
                super().showPage()
            super().save()

        def _draw_footing(self, page_no: int, total: int) -> None:
            self.saveState()
            self.setFont(_ballot_font(), PAGE_NO_SIZE)
            self.setFillColor(PAGE_NO_COLOR)
            # 空白票不带「导出自…第x张/共y张」，传空串就只剩页码
            if footer:
                self.drawCentredString(page_w / 2, y, footer)
            # 页码靠右对齐到正文右缘，和居中的那行各占一边，互不压字
            self.drawRightString(right_x, y, f"第{page_no}页，共{total}页")
            self.restoreState()

        def _draw_stamp(self, lines: list[str]) -> None:
            # 仿印章画法：外框一条粗红线，四行字共用一个字距、各自居中。
            # 字距按最长那行反解，不长不短各排各的 —— 各排各的会一行紧一行散，
            # 而且字距一拉开，PDF 取文字时能把一行拆成一行一个字
            font = _title_font()
            usable = STAMP_W - 2 * STAMP_PAD
            block = (len(lines) - 1) * STAMP_LEAD + STAMP_SIZE
            first = STAMP_Y + STAMP_H - (STAMP_H - block) / 2 - STAMP_SIZE * 0.72
            widths = [
                [pdfmetrics.stringWidth(ch, font, STAMP_SIZE) for ch in line]
                for line in lines
            ]
            gap = min(
                (usable - sum(ws)) / max(1, len(line) - 1)
                for ws, line in zip(widths, lines)
            )
            gap = max(0.4 * mm, min(gap, 2.0 * mm))
            self.saveState()
            self.setStrokeColor(STAMP_COLOR)
            self.setFillColor(STAMP_COLOR)
            self.setLineWidth(1.4)
            self.rect(left_x, STAMP_Y, STAMP_W, STAMP_H, stroke=1, fill=0)
            self.setFont(font, STAMP_SIZE)
            # 字距没有跨版本的 canvas API，干脆一个字一个字摆：
            # 位置自己算，行宽也自己算得准
            for row, (line, ws) in enumerate(zip(lines, widths)):
                width = sum(ws) + gap * (len(line) - 1)
                x = left_x + (STAMP_W - width) / 2
                base_y = first - row * STAMP_LEAD
                for ch, ch_w in zip(line, ws):
                    # 同一个字压两遍、第二遍右移一丝，笔画粗一档：
                    # 像盖上去的戳，不像打印机打的字
                    self.drawString(x, base_y, ch)
                    self.drawString(x + 0.2, base_y, ch)
                    x += ch_w + gap
            self.restoreState()

        def _draw_header(self) -> None:
            # 只写票名，不写机构名：一行小字，够认票、不抢版面
            self.saveState()
            self.setFont(_ballot_font(), HEADER_SIZE)
            self.setFillColor(HEADER_COLOR)
            self.drawString(left_x, page_h - HEADER_TOP, header)
            self.drawRightString(right_x, page_h - HEADER_TOP, header_right)
            self.restoreState()

    return _PageNumberedCanvas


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


def _render_ballot(
    poll: Poll,
    config: PollBallotConfig,
    candidates: Iterable[PollBallotCandidate],
    submission: PollBallotSubmission | None,
    *,
    exported_at: datetime,
    index: int,
    total: int,
    show_footer: bool,
    stamp: list[str] | None,
    watermark_token: str | None,
) -> bytes:
    """排一张票、产出字节；章上写几行、盖不盖、加不加水印都由调用方定

    校验码要印进章里，而码又要覆盖票面 —— 顺序上只能先排一版不带码的算码，
    再带着码排一版，所以排版这一段抽出来给 `generate_ballot_pdf` 调两次。
    """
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
    org = (config.org_name or "").strip()
    title = (config.ballot_title or poll.title or "选票").strip()
    subtitle = (config.subtitle or "").strip()

    # 每张票配一张封面：印机构名和票名两行大字，和纸质票的封面一个样子。
    # 封面单独一页、不占页数（页码从正文算起），所以放在正文 story 前面。
    #
    # 位置在**右半页**：横版 A4 竖着对折就是一本小册子，右半页是封面、
    # 左半页是封底 —— 字排在正中，折完就被折缝从中间劈开了。
    # 用半页宽的表格顶到正文右缘，左边线正好落在折缝上，字在右半页居中
    half = usable / 2
    cover_rows = []
    if org:
        cover_rows.append([_fit_heading(org, styles["cover_org"], half, (21, 19, 17))])
        cover_rows.append([Spacer(1, 12)])
    cover_rows.append([
        _fit_heading(title, styles["cover_title"], half, (26, 24, 22, 20)),
    ])
    cover: list = [
        Spacer(1, 150),
        Table(
            cover_rows, colWidths=[half], hAlign="RIGHT",
            style=TableStyle([
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]),
        ),
        PageBreak(),
    ]

    story = []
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
    if not poll.anonymous:
        # 记名票：「投票人姓名」右侧一条给人写名字的横线，名字压在线上面 ——
        # 和纸质票「投票人姓名 ______」一个样子。空白票（拿去现场发的模板）
        # 名字留空、只印横线，让人当场手写；不记名票整行都不印，印了等于
        # 要求署名
        #
        # 线用表格格子的下框线画，不用 HRFlowable 凑：Flowable 是照着「当前
        # 光标位置」下笔的，配个负的 spaceBefore 才能压到字底，字号、行高、
        # 页边距一变，线就飘到字的腰上或者拖出正文框；表格的框线跟着格子走，
        # 名字换行、字号变化都在格子底边，怎么调都不歪
        style = styles["voter"]
        # 名字贴着「投票人姓名：」左起写，线从名字左端往右画出去 ——
        # 名字若右对齐，会跑到线的另一端，读起来像线是空的、名字是另写的
        left_style = ParagraphStyle("voter_left", parent=style, alignment=TA_LEFT)
        name_style = ParagraphStyle("voter_name", parent=style, alignment=TA_CENTER)
        label = "投票人姓名："
        label_w = pdfmetrics.stringWidth(label, style.fontName, style.fontSize)
        name_w = (
            pdfmetrics.stringWidth(voter_name, style.fontName, style.fontSize)
            if voter_name else 0
        )
        # 线比名字宽出一截，留着手写的余地；名字太长时封顶，别顶到页边
        line_w = min(max(name_w + 18 * mm, 42 * mm), 80 * mm)
        voter_row = Table(
            [[
                Paragraph(label, left_style),
                Paragraph(escape(voter_name) or "&#160;", name_style),
            ]],
            colWidths=[label_w + 2, line_w],
            hAlign="LEFT",
        )
        voter_row.setStyle(TableStyle([
            ("LINEBELOW", (1, 0), (1, 0), 0.8, colors.black),
            ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            # 名字与底线之间留 2pt：贴着线写字，字脚会和线糊成一道
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]))
        story.append(voter_row)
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

    footer = (
        f"导出自“{_site_label()}”，"
        f"导出时间 {exported_at:%Y-%m-%d %H:%M}，"
        f"第{index}张/共{total}张"
    ) if show_footer else ""

    doc.build(
        cover + story,
        # 封面是第一页：页脚和页码都从那之后算（skip=1）；
        # 票面换页时页眉补一行「票名 + 续表」；封面左下角盖章
        canvasmaker=_numbered_canvas(
            footer, page_w=page_w, page_h=page_h,
            left_x=margin, right_x=page_w - margin, y=7 * mm, skip=1,
            header=title, stamp=stamp,
        ),
    )
    pdf = buf.getvalue()
    if watermark_token:
        pdf = add_invisible_watermark(pdf, watermark_token)
    return pdf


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
    show_footer: bool = True,
    show_stamp: bool = True,
) -> bytes:
    """生成一张选票 PDF；submission 为空时是空白模板

    `show_footer=False` 用于下载空白票：页脚那行「导出自…导出时间…第x张/共y张」
    只对「从系统导出的一摞成品票」有意义，空白票是拿去现场发的，印上第几张
    反倒让人以为是投过的票。页码照旧。

    `show_stamp` 管封面左下角那枚「已计入统计」的戳，和 `show_footer` 不是
    一回事：戳靠 `submission` 判断这张票算没算进统计，空白票没有 submission，
    自然不会盖。
    """
    exported_at = exported_at or datetime.now()
    valid = submission.is_valid is not False if submission is not None else True

    # 封面左下角那枚戳：只盖在已投的票上。前四行说清「算进统计了、是第几张、
    # 什么时候计的、核验下来有没有效」，第五行是防伪的校验码
    #
    # 日期取这张票的**提交时刻**，不取导出时刻：同一张票隔几天再导一遍，戳上
    # 的日期也得一样，否则拿旧纸对着「按码重排」的副本一核，日期先对不上，人
    # 以为是码失效了。提交时刻是这张票自己的、不会变的数。
    stamp = None
    if show_stamp and submission is not None:
        stamped_at = submission.submitted_at or exported_at
        stamp = [
            "本张选票数据已计入统计",
            f"本张选票为第{index}张，共收到{total}张",
            f"计票时间：{stamped_at.year}年{stamped_at.month}月{stamped_at.day}日",
            f"经核验本张为{'有效' if valid else '无效'}票",
        ]

    candidates = list(candidates)
    if stamp is not None:
        # 码就是这条投票记录在库里的号：拿着它去后台查，能调出这张票应有的
        # 样子，纸、PDF、屏幕三边对得上，就说明纸上的字没人动过
        stamp = [
            *stamp,
            "校验码：" + poll_check_code(
                "ballot", poll.id, submission.id, poll.created_at,
            ),
        ]
    return _render_ballot(
        poll, config, candidates, submission,
        exported_at=exported_at, index=index, total=total,
        show_footer=show_footer, stamp=stamp, watermark_token=watermark_token,
    )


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
        # 校验码：贴着落款日期的一行小字，右对齐、和日期一竖列
        "code": ParagraphStyle(
            "r-code", fontName=font, fontSize=9, leading=16, alignment=TA_RIGHT,
        ),
    }


_CONT_STYLE: ParagraphStyle | None = None
# 「续表」那一行的高度：上下 padding 各 4 + 10pt 字 14 的行高，再放 2 点余量
_CONT_ROW_H = 24.0


def _cont_label() -> Paragraph:
    """表格续页顶上的「续表」：10pt 仿宋靠右

    reportlab 的 repeatRows 只把表头抄到下一页，偏不说这是续表 —— 翻过去
    第一眼是表头，冷不丁当成又开了一张新表。纸面上要点明「续表」。
    """
    global _CONT_STYLE
    if _CONT_STYLE is None:
        _CONT_STYLE = ParagraphStyle(
            "r-cont", fontName=_ballot_font(), fontSize=10, leading=14,
            alignment=TA_RIGHT,
        )
    return Paragraph("续表", _CONT_STYLE)


def _vote_table_style(has_cont_row: bool) -> TableStyle:
    """得票表的线框：带「续表」行时，那一行不画框、不涂底色，只当个标签"""
    cmds = [
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    if has_cont_row:
        cmds += [
            ("SPAN", (0, 0), (-1, 0)),
            ("GRID", (0, 1), (-1, -1), 0.8, colors.black),
            ("BACKGROUND", (0, 1), (-1, 1), colors.Color(0.94, 0.94, 0.94)),
        ]
    else:
        cmds += [
            ("GRID", (0, 0), (-1, -1), 0.8, colors.black),
            ("BACKGROUND", (0, 0), (-1, 0), colors.Color(0.94, 0.94, 0.94)),
        ]
    return TableStyle(cmds)


def _is_cont_row(row) -> bool:
    """这一行是不是「续表」标签行：整行只有第一格有字，其余全空"""
    return not any(row[1:])


def _with_cont_row(part: Table) -> Table:
    """把续段顶上补一行跨列的「续表」，让这行长在表格里

    做成表格的第一行才能跟着表格一起分页：单排成一个独立 flowable 的话，
    上一页末尾若还剩十几点空间，它就孤零零留在页脚上方，跟表头分了家。
    续段的 `_cellvalues` 里本来就有表头（reportlab 把表头行一路抄下去），
    所以只往前面插这一行，`repeatRows` 随之变成 2。
    """
    ncols = len(part._colWidths)
    head = [_cont_label()] + [""] * (ncols - 1)
    table = _VoteTable(
        [head] + [list(row) for row in part._cellvalues],
        colWidths=list(part._colWidths),
        hAlign=part.hAlign,
        repeatRows=2,  # 再换页时「续表」和表头一起抄到下一页
    )
    table._is_continuation = True
    table.setStyle(_vote_table_style(True))
    return table


class _VoteTable(Table):
    """得票情况表：换页时续页顶上带一行「续表」

    续段是 reportlab 用 `self.__class__(...)` 现造的，构造参数里没有我们的标记，
    所以 `_is_continuation` 只能由 split 自己往造出来的续段上打。
    """

    _is_continuation = False

    def split(self, availWidth, availHeight):
        # 首段是原表开头，不需要续表，整页给满；续段要加一行续表，得先把那行的
        # 高度让出来 —— 让不出来就顶出页面，续段被再拆一次、再补一行，一页缩一行。
        # 已经补过续表的表（数据第一行就是续表），那行的高度已算在表内，不再让
        has_cont = _is_cont_row(self._cellvalues[0])
        extra = _CONT_ROW_H if self._is_continuation and not has_cont else 0.0
        parts = super().split(availWidth, availHeight - extra)
        if len(parts) <= 1:
            return parts
        out = [parts[0]]
        for part in parts[1:]:
            part._is_continuation = True
            # 补过续表的表，续段里那一行跟着数据一起被抄过来了，不能再补一条 ——
            # 补了就成「续表 / 续表」，repeatRows=2 重复的全是续表，表头被挤掉
            out.append(part if _is_cont_row(part._cellvalues[0]) else _with_cont_row(part))
        return out


def _vote_table(rows: list[dict], styles: dict, usable: float, target_count: int = 0) -> Table:
    """得票情况表：和页面上的票数表同一份数据、同样的列

    另选他人的行没有 candidate_id，名字后标「（另选）」区分 —— 纸面上没法像网页那样
    挂个 tag，只能写进名字里。同意率按一位小数显示：纸面要能看出和 50% 这类门槛
    的差距，整数四舍五入会把它抹掉。
    """
    data = [[
        Paragraph(text, styles["head"])
        for text in ("候选人", "同意", "不同意", "弃权", "同意率")
    ]]
    for row in rows:
        name = row.get("name") or ""
        if row.get("is_writein"):
            name = f"{name}（另选）"
        if target_count > 0:
            rate = f'{row.get("agree", 0) * 100 / target_count:.1f}%'
        else:
            rate = f'{float(row.get("percent", 0) or 0):.1f}%'
        data.append([
            Paragraph(name, styles["cell"]),
            Paragraph(str(row.get("agree", 0)), styles["cell"]),
            Paragraph(str(row.get("disagree", 0)), styles["cell"]),
            Paragraph(str(row.get("abstain", 0)), styles["cell"]),
            Paragraph(rate, styles["cell"]),
        ])
    table = _VoteTable(
        data,
        colWidths=[usable * 0.4] + [usable * 0.15] * 4,
        hAlign="CENTER",
        repeatRows=1,  # 候选人多到要换页时，表头跟着翻到下一页
    )
    table.setStyle(_vote_table_style(False))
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
        return f"本次应选{seats}名，为等额选举。"
    return f"本次应选{seats}名，为差额选举（差额率{_pct(candidate_total - seats, seats)}%）。"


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
        # 两行不许拆到两页：候选人一多，表格正好占满一页时 reportlab 会把
        # 「监票人」留在上页、「计票人」翻到次页 —— 落款分家的凭证没人敢签
        splitByRow=0,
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


def _last_line_chars(text: str, font: str, size: float, usable: float) -> int:
    """按字折行，算出最后一行的字数

    中文标题逐字断行，reportlab 也是这么折的；标题里偶尔夹的 ASCII 也按单字宽算，
    这里只要判断「末行是不是只剩一个字」，不必精确到分。
    """
    count, width = 0, 0.0
    for ch in text:
        w = pdfmetrics.stringWidth(ch, font, size)
        if count and width + w > usable:
            count, width = 1, w
        else:
            count += 1
            width += w
    return count


def _fit_title_style(base: ParagraphStyle, size: float) -> ParagraphStyle:
    return ParagraphStyle("r-title-fit", parent=base, fontSize=size, leading=size * 1.5)


def _title_paragraph(text: str, styles: dict, usable: float) -> Paragraph:
    """报告标题：先缩字号求一行，装不下再折两行，折在词尾、末行别剩一个字

    22pt 放不下就依次试 20/18/16 —— 20 字左右的标题压到 18pt 能占一行，比折成
    两行体面。16pt 还装不下就折行，但**不交给 reportlab 按宽度切**：它逐字断，
    会折出「…总支部委 / 员会委员选举…」这种把「委员会」劈开的行。这里沿用封面
    大字那套断点（`_heading_break`），对半分并在半个字的范围里找词尾，读着顺。

    两行都装不下（标题长得离谱）才退回老办法：从 22pt 往下退一档，挑末行不止
    一个字的字号 —— 41 个字用 22pt 折成「20+20+1」，最后一行孤零零一个「某」。
    """
    font = styles["title"].fontName
    for size in (22, 20, 18, 16):
        if pdfmetrics.stringWidth(text, font, size) <= usable:
            if size == styles["title"].fontSize:
                return Paragraph(text, styles["title"])
            return Paragraph(text, _fit_title_style(styles["title"], size))
    for size in range(22, 15, -1):
        pos = _heading_break(text, font, size, usable)
        head, tail = text[:pos], text[pos:]
        if (pdfmetrics.stringWidth(head, font, size) <= usable
                and pdfmetrics.stringWidth(tail, font, size) <= usable):
            style = (
                styles["title"] if size == styles["title"].fontSize
                else _fit_title_style(styles["title"], size)
            )
            return Paragraph(f"{escape(head)}<br/>{escape(tail)}", style)
    for size in range(22, 13, -1):
        if _last_line_chars(text, font, size, usable) >= 2:
            if size == styles["title"].fontSize:
                return Paragraph(text, styles["title"])
            return Paragraph(text, _fit_title_style(styles["title"], size))
    # 退到 14pt 仍然要孤字：那是标题长得离谱，按原字号折行，别再缩了
    return Paragraph(text, styles["title"])


def _render_tally_report(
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
    code: str = "",
) -> bytes:
    """排一张「计票报告」、产出字节；`code` 非空就印在落款日期上面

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
        # 先交代这次是等额还是差额，再看票数 —— 读者判断「得票够不够」的前提。
        # 「得票情况如下：」接在这句后面同一段，不换段：它本来就是那句话的落点，
        # 另起一段读起来像换了个话题
        Paragraph(
            f"{election_note}得票情况如下：" if election_note else "得票情况如下：",
            styles["body"],
        ),
        Spacer(1, 8),
        _vote_table(
            list(result.get("candidates") or []), styles, usable,
            int(result.get("target_count") or 0),
        ),
        Spacer(1, 14),
        # 收尾这几行是一整块：结语、落款、日期被表格挤散到两页，纸上就成了
        # 「特此报告」在上一页、签字在下一页。整块挪到下一页比拆开体面
        KeepTogether([
            Paragraph("以上计票结果已经监票人、计票人共同核对无误。", styles["body"]),
            Paragraph("特此报告。", styles["body"]),
            Spacer(1, 24),
            _signature_blocks(supervisor_name, supervisor_sign, counter_name, counter_sign, styles),
            # 校验码印在签字下面、日期上面：日期是整份文件的落款，码贴着它，
            # 翻到最后一页一眼能对上
            *([Paragraph(f"校验码：{code}", styles["code"])] if code else []),
            Paragraph(
                f"{exported_at.year}年{exported_at.month}月{exported_at.day}日",
                styles["date"],
            ),
        ]),
    ]

    footer = (
        f"计票报告 · 导出自“{_site_label()}”，"
        f"导出时间 {exported_at:%Y-%m-%d %H:%M}"
    )

    # 计票报告没有封面，页码就从第一页数起（skip=0）；续表标在表格里，不用页眉
    doc.build(
        story,
        canvasmaker=_numbered_canvas(
            footer, page_w=page_w, page_h=page_h,
            left_x=margin_x, right_x=page_w - margin_x, y=9 * mm, skip=0,
        ),
    )
    pdf = buf.getvalue()
    if watermark_token:
        pdf = add_invisible_watermark(pdf, watermark_token)
    return pdf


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
    """生成一张「计票报告」PDF（竖版 A4），落款处带防伪校验码

    数字的口径全在 `_render_tally_report` 里，这里只多一道：先排一版不带码的，
    拿它的文字算码，再带着码排一版。和选票是同一套机制、不同域 —— 选票的码
    套到报告上算不对，反过来也一样。
    """
    exported_at = exported_at or datetime.now()
    return _render_tally_report(
        poll,
        result,
        title=title,
        attendees_expected=attendees_expected,
        attendees_present=attendees_present,
        candidate_total=candidate_total,
        seats=seats,
        supervisor_name=supervisor_name,
        supervisor_sign=supervisor_sign,
        counter_name=counter_name,
        counter_sign=counter_sign,
        exported_at=exported_at,
        watermark_token=watermark_token,
        # 码指向这一场，谁拿着纸来问，都能把报告应有的一页调出来对
        code=poll_check_code("tally", poll.id, 0, poll.created_at),
    )
