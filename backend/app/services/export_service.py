"""学生信息导出服务

三种导出：
1. Excel 名单（excel_list）：选字段，一张表
2. 个人信息表 PDF（pdf_individual）：每人一份正式表格，含考勤与办件记录，打包 zip
3. 照片压缩包（photo_zip）：按学号_姓名_照片类型打包

PDF 导出打不可见水印（复用 pdf_watermark_service），照片压缩包保持原图。
"""

import io
import json
import re
import zipfile
from datetime import datetime
from pathlib import Path
from typing import List

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import cm
from reportlab.lib.utils import ImageReader
from reportlab.platypus import (
    Image,
    KeepTogether,
    PageBreak,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy.orm import Session

from ..models import CertificateRequest, SubmissionRequest, ChangeRequest, EvPassRequest, LeaveRequest
from ..models.student import Student
from ..utils.pdf_kit import _Paragraph, _register_family, _style, _title_font
from ..utils.student_fields import FIELD_GROUPS, FIELD_MAP, field_label
from .ballot_pdf_service import _numbered_canvas, _site_label
from .pdf_watermark_service import add_invisible_watermark
from .review_flow import STATUS_LABELS

# 字段清单 FIELD_GROUPS / FIELD_MAP 放在 utils/student_fields.py：操作日志也要用
# 同一份中文名，各存一份迟早会走散（加字段只改一边，另一边冒英文 prop）。

# 版心尺寸（A4 竖版），个人信息表的列宽都按它分摊
PAGE_W, PAGE_H = A4

# 页脚、页码与「导出自 …」的站点名跟选票共用（见 ballot_pdf_service 模块头：字号、
# 字体、水印、页脚是共用基础设施）。名字带下划线是那边模块的内部习惯，这里刻意复用
# 而不是各写一份 —— 两份人工材料的页脚迟早会走散

# 默认选中的字段（Excel 导出时前端默认勾上的）：只留最常用的三项
DEFAULT_FIELDS = ["name", "gender", "student_no"]

# 照片导出的三类照片；字段名与学生表一致
PHOTO_FIELDS = (
    ("gaokao_photo", "高考照片"),
    ("on_site_photo", "实地照片"),
    ("id_photo", "自备证件照"),
)
PHOTO_LABELS = dict(PHOTO_FIELDS)
ALL_PHOTO_FIELDS = [prop for prop, _label in PHOTO_FIELDS]

# 签字图样：**只能通过导出申请拿**，不进 PHOTO_FIELDS ——
# 照片那条链路是「班委看得见这个学生就能看他的照片」，而签字要凭审批
# （见 models/student.py 的 sign_photo 注释）。导出申请本身就要管理员批准，
# 等于把审批留在原地；混进 PHOTO_FIELDS 才是绕开它的那条直通车。
SIGN_PHOTO = "sign_photo"
EXPORT_PHOTO_FIELDS = PHOTO_FIELDS + ((SIGN_PHOTO, "签字图样"),)
EXPORT_PHOTO_LABELS = dict(EXPORT_PHOTO_FIELDS)
# 默认仍然只有三张常规照片：把签字图样算进默认值，等于每份「导照片」申请
# 都悄悄带上全班的签字，而申请人根本没勾过它
DEFAULT_EXPORT_PHOTO_FIELDS = ALL_PHOTO_FIELDS


def get_field_groups():
    """返回字段分组信息（给前端渲染复选框用），只含 prop 和 label，不含 getter"""
    return [
        {
            "key": g["key"],
            "label": g["label"],
            "fields": [{"prop": prop, "label": label} for prop, label, _ in g["fields"]],
        }
        for g in FIELD_GROUPS
    ]


def get_default_fields():
    """默认选中的字段列表"""
    return DEFAULT_FIELDS


# 导出范围的中文名。日志、审核列表、水印溯源都要展示，
# 集中在这里，免得几个地方各写一份对不上（把 scope_type 原样抛出去，
# 用户看到的就是「selected」这种内部代号）
SCOPE_LABELS = {
    "all": "全部",
    "filtered": "当前筛选",
    "selected": "手动勾选",
    "id_range": "学号范围",
}


def scope_label(scope_type: str, count: int | None = None) -> str:
    """范围的中文描述，给了人数就带上：手动勾选（3 人）"""
    label = SCOPE_LABELS.get(scope_type, scope_type or "未知")
    return f"{label}（{count} 人）" if count is not None else label


def _get_student_value(student: Student, prop: str) -> str:
    """从 Student 对象取字段值，格式化后返回字符串"""
    info = FIELD_MAP.get(prop)
    if not info:
        return ""
    val = getattr(student, prop, None)
    return info["getter"](val)


def _escape_html(text: str) -> str:
    """把 & < > 换成实体

    备注是用户随手写的，里面出现「A&B」「<3」很常见。reportlab 的 Paragraph 是
    按 XML 解析的，裸的 & 或 < 会直接抛异常 —— 一个人备注里写了个小于号，
    整批导出就失败。所以先转义再往里加我们的标签。
    """
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def _apply_links(s: str) -> str:
    """把 `[文字](地址)` 换成可点的链接，`![说明](地址)` 换成「［图片：说明］」

    **为什么不用一条正则**：Markdown 的地址允许带成对括号，维基百科那种
    `统计_(学科)` 就是。`\\(([^)]+)\\)` 会在第一个右括号处截断，把「)」留在正文里，
    链接也只指到半截地址。这里手工扫：从开括号起数括号，配平的那个才是地址结尾。

    **图片为什么不真插进去**：reportlab 只能排本地文件，远程图片要先下载 ——
    备注里的地址可能是内网、可能挂了、也可能是别人贴的恶意地址，为了印一行备注
    去联网下载不值当。所以印成「［图片：说明］」占位，人看得懂那里原本有张图。
    """
    out: list[str] = []
    i, n = 0, len(s)
    while i < n:
        start = s.find("[", i)
        if start == -1:
            out.append(s[i:])
            break

        close = s.find("]", start + 1)
        # 必须是 [文字]( 这个形状；否则这个方括号就是普通字符
        if close == -1 or close + 1 >= n or s[close + 1] != "(":
            out.append(s[i:start + 1])
            i = start + 1
            continue

        # 从 '(' 起数括号，找到配平的那个 ')'
        depth, j, end = 0, close + 1, -1
        while j < n:
            if s[j] == "(":
                depth += 1
            elif s[j] == ")":
                depth -= 1
                if depth == 0:
                    end = j
                    break
            j += 1
        if end == -1:      # 括号没配平：当普通字符处理，别吞掉后面的内容
            out.append(s[i:start + 1])
            i = start + 1
            continue

        # 「!」前缀是图片；它紧挨着方括号，要一起吃掉
        is_image = start > i and s[start - 1] == "!"
        out.append(s[i:start - 1] if is_image else s[i:start])
        label = s[start + 1:close]
        if is_image:
            out.append(f"［图片：{label}］" if label else "［图片］")
        else:
            out.append(f'<a href="{s[close + 2:end]}" color="#1565C0"><u>{label}</u></a>')
        i = end + 1

    return "".join(out)


def _inline_md(text: str) -> str:
    """一行里的行内语法：链接/图片、粗体、斜体、行内代码

    先转义再加标签，顺序不能反 —— 反了会把我们自己生成的标签也转义掉。
    """
    s = _escape_html(text)
    # 链接与图片：手工扫描，地址里带括号也不会截断（见 _apply_links）
    s = _apply_links(s)
    # 粗体：**text**
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    # 斜体：*text*（粗体已经处理过了，剩下的 * 就是斜体）
    s = re.sub(r"(?<!\*)\*([^*\n]+?)\*(?!\*)", r"<i>\1</i>", s)
    # 行内代码：`text`
    s = re.sub(r"`([^`]+)`", r'<font face="Courier">\1</font>', s)
    return s


def _split_long(text: str, limit: int) -> list[str]:
    """按句末标点把一段长文本切到 limit 以内

    不按字数硬切，是因为硬切会把 `**加粗**`、`[文字](链接)` 这类标记劈成两半，
    页面上就露出两个星号或半个方括号。语言里没有标点（一长串数字、英文标识符）
    时只能退化成按长度切 —— 那种内容本来也不含标记。
    """
    parts: list[str] = []
    rest = text
    while len(rest) > limit:
        head = rest[:limit]
        cut = max(head.rfind(mark) for mark in "。；！？，、")
        if cut <= 0:
            cut = limit - 1
        parts.append(rest[:cut + 1])
        rest = rest[cut + 1:]
    parts.append(rest)
    return parts


def _markdown_blocks(text: str, limit: int = 800) -> list[tuple[str, str]]:
    """把备注的简易 Markdown 切成 [(样式键, HTML), ...]

    返回的每一项对应纸上的一「块」。样式键是 _pdf_styles() 里的 key：
    `md_h1`/`md_h2`/`md_h3` 是标题，`value` 是正文。

    **为什么按块而不是整段拼一串 HTML**：reportlab 的 `<font size>` 只改字形，
    不改行距 —— 一个 13pt 的标题行仍然只占 9.5pt 正文的 13pt 行距，上下两行会
    互相压住。标题必须换成独立的 ParagraphStyle（字号和 leading 一起变），
    所以这里把标题单独拆成一块，其余（正文、列表、引用）连成一块。

    **为什么要切成多块**：整段塞进表格的一行，这一行比一整页还高就无处可拆，
    reportlab 抛 LayoutError，整批导出失败。表格只能按行分页，所以段落要多行。

    **按空行分段**、段内按行分类：段内的 <br/> 交给 leading，纸上才和网页一致；
    跨段留一个空行做段间距。单行超长时按句末标点再切（见 _split_long）。
    """
    blocks: list[tuple[str, str]] = []
    buf: list[str] = []
    buf_len = 0

    def flush() -> None:
        nonlocal buf_len
        if buf:
            # 段末补一个空行：表格行之间只有几个 pt 内边距，不留一行会挤成一片
            blocks.append(("value", "<br/>".join(buf) + "<br/>"))
            buf.clear()
            buf_len = 0

    def push(html: str) -> None:
        """往当前段里加一行；这一段攒得太长就先断成新的一块

        表格的一行超过一整页就无处可分（LayoutError 那条教训），所以每一块的
        总长度都得压在一页之内 —— 一页正文大约能排 40 行、每行 50 字，取 1500
        字符留足余量。断点落在行边界上，不切开半行。
        """
        nonlocal buf_len
        if buf_len and buf_len + len(html) > limit:
            flush()
        buf.append(html)
        buf_len += len(html)

    def emit(style: str, html: str) -> None:
        """标题单独成块；连续几行同级的标题之间不留空行"""
        flush()
        blocks.append((style, html))

    for raw in (text or "").replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()

        # 空行 = 段落结束
        if not line.strip():
            flush()
            continue

        # 代码块围栏：只去掉围栏本身，里面的内容按普通文字排
        if re.fullmatch(r"\s*(`{3,}|~{3,})[\w+-]*\s*", line):
            continue

        # 分隔线：表格里不能真画一条横线（会和外框、续页切断处打架），
        # 所以排成一行浅灰色的横线字符 —— 保留「这里有分隔」的视觉含义。
        # 必须先于无序列表判断 —— `- - -` 会被列表规则吃掉
        if re.fullmatch(r"\s*([-*_])(\s*\1){2,}\s*", line):
            flush()
            emit("value", f'<font color="#C8C9CC">{"─" * 30}</font>')
            continue

        heading = re.match(r"^\s*(#{1,4})\s+(.*)$", line)
        if heading:
            level = min(len(heading.group(1)), 3)
            emit(f"md_h{level}", _inline_md(heading.group(2)))
            continue

        # 引用 / 列表 / 普通行：**先把原文切短，再逐段套标签**。
        # 反过来（先套标签再切）会把 HTML 标签劈成两半
        quote = re.match(r"^\s*>\s?(.*)$", line)
        if quote:
            for part in _split_long(quote.group(1), limit):
                push(f'&nbsp;&nbsp;<font color="#666666">{_inline_md(part)}</font>')
            continue

        unordered = re.match(r"^\s*[-*+]\s+(.*)$", line)
        if unordered:
            for part in _split_long(unordered.group(1), limit):
                push(f"&nbsp;&nbsp;•&nbsp;&nbsp;{_inline_md(part)}")
            continue

        ordered = re.match(r"^\s*(\d+\.)\s+(.*)$", line)
        if ordered:
            for part in _split_long(ordered.group(2), limit):
                push(f"&nbsp;&nbsp;{ordered.group(1)}&nbsp;{_inline_md(part)}")
            continue

        for part in _split_long(line, limit):
            push(_inline_md(part))

    flush()

    # 兜底：整篇只有标题或只有分隔线时也要有一块，否则表格里只剩标题行
    if not blocks:
        return [("value", "（无）")]
    return blocks


def _parse_remark_attachments_pdf(student: Student) -> list[dict]:
    """从学生对象读备注附件列表（PDF 导出用）"""
    if not getattr(student, "remark_attachments", ""):
        return []
    try:
        items = json.loads(student.remark_attachments or "")
    except (ValueError, TypeError):
        return []
    return items if isinstance(items, list) else []


# ---------------------------------------------------------------------------
# Excel 导出
# ---------------------------------------------------------------------------

def generate_excel(students: List[Student], fields: List[str]) -> bytes:
    """生成学生名单 Excel，返回二进制

    fields 是 prop 列表，顺序就是列的顺序。
    """
    # 过滤掉不在白名单里的字段
    valid_fields = [f for f in fields if f in FIELD_MAP]
    if not valid_fields:
        # 如果一个都没选（不应该发生），退回默认字段
        valid_fields = DEFAULT_FIELDS

    wb = Workbook()
    ws = wb.active
    ws.title = "学生名单"

    # 表头行
    header_font = Font(bold=True)
    header_fill = PatternFill(start_color="E8F0FE", end_color="E8F0FE", fill_type="solid")
    for col_idx, prop in enumerate(valid_fields, 1):
        cell = ws.cell(row=1, column=col_idx, value=FIELD_MAP[prop]["label"])
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")

    # 数据行
    for row_idx, stu in enumerate(students, 2):
        for col_idx, prop in enumerate(valid_fields, 1):
            val = _get_student_value(stu, prop)
            cell = ws.cell(row=row_idx, column=col_idx, value=val)
            cell.alignment = Alignment(vertical="center", wrap_text=True)

    # 列宽：按内容估算，中文占 2 个字符宽度
    for col_idx, prop in enumerate(valid_fields, 1):
        label_len = len(FIELD_MAP[prop]["label"]) * 2
        # 取「表头宽度」和「最长内容宽度」的较大值，再加 2 个 padding
        max_content = max(
            (len(_get_student_value(s, prop)) for s in students),
            default=0
        ) * 2
        width = min(max(label_len, max_content) + 2, 40)  # 最宽 40，别太夸张
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    # 首行冻结
    ws.freeze_panes = "A2"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# PDF 个人信息表
#
# 版式按「正规表格」来：粗标题 + 栏目行 + 细线格，一栏一项；字段名、顺序、取值
# 格式化全部取 utils/student_fields.py 那一份（Excel 导出、操作日志用的是同一份），
# 以后加字段只改那边一处。
#
# 字体、页脚、页码与选票、计票报告共用一套（pdf_kit 的朱雀仿宋 + 思源宋体标题，
# 页脚由 ballot_pdf_service._numbered_canvas 画）—— 两份人工材料的页脚长两个样，
# 摆在一起就像两个人做的。
# ---------------------------------------------------------------------------

# 版心：A4 去掉左右各 2cm。下面所有列宽都按这个宽度分摊，加起来必须正好等于它
MARGIN_X = 2 * cm
USABLE_W = PAGE_W - 2 * MARGIN_X

# 「标签 | 值 | 标签 | 值」四列：标签固定，两列值平分剩下的
LABEL_W = 2.9 * cm
VALUE_W = (USABLE_W - 2 * LABEL_W) / 2

GRID_COLOR = colors.HexColor("#333333")      # 表格线：细黑线才像正式表格
HEAD_BG = colors.HexColor("#E9ECEF")         # 栏目行（「一、基本信息」那一行）
LABEL_BG = colors.HexColor("#F7F8FA")        # 标签列，浅得能印出字
MUTED = colors.HexColor("#666666")

# 照片格的框：三张横排，每张按框等比缩放。高度按一寸照（2.5×3.5cm）再放大一档 ——
# 登记表上照片太小像贴纸；5cm 是实测的上限，再高就会把「备注」挤到第二页去
PHOTO_BOX_W = 3.6 * cm
PHOTO_BOX_H = 4.4 * cm

# 一页表格里最多列多少条记录。个人材料是给人看的，印成十几页没人翻 ——
# 超出的部分在表下写一句「共 N 条」，要全的就去看页面
MAX_ROW = 50

# 栏目序号。写成「一、」而不是「1.」，正式表格的习惯
NUMERALS = "一二三四五六七八九十"

# 个人信息表里「可以被勾选带不带」的四栏，顺序就是纸面上的顺序。
# 与 api/exports.py 的 PDF_SECTIONS 是同一份键（那边带中文名给接口用，
# 这里只管排版）。**不在这里定义默认值**：默认由接口层决定，
# 这个模块收到什么就印什么，免得两处各说一套
ALL_PDF_SECTIONS = ("remark", "attendance", "dockets", "grades")


def student_attendance(db: Session, student: Student) -> list:
    """某个学生的考勤明细（点名 + 签到），按时间倒序

    直接复用 api/attendance.py 里「我的考勤」那个函数：签到没结算时要按签到时点、
    请假区间推状态，这套判断抄一遍必定会和页面说的不一样。延迟导入是为了
    别让 service 反向依赖 api 的模块加载顺序。
    """
    from ..api.attendance import _student_attendance_items

    return _student_attendance_items(db, student)


def student_grades(db: Session, student: Student) -> list[dict]:
    """某个学生的各科成绩（按测试日期倒序）

    直接复用 grade_service.my_grades：位次（「排在前百分之几」）只有那一处实现，
    抄一份到这里，纸面上和「我的成绩」页迟早会给出两个数。
    """
    from .grade_service import my_grades

    return my_grades(db, student.student_no)


# 成绩最多列多少场。不按「行」截断 —— 截在中间会让一场测试只剩半张，
# 看的人分不清是没考还是漏印；按场次截，每场内部永远是完整的
MAX_GRADE_TESTS = 20


# 信息修改申请的三种状态（它没有「受理」那一档，和三个办件不是同一套状态机）
CHANGE_STATUS_LABELS = {"pending": "待审核", "approved": "已通过", "rejected": "已驳回"}


def _change_title(changes_json: str) -> str:
    """信息修改申请改了哪些字段，写成「修改 QQ、电子邮箱」"""
    try:
        keys = list(json.loads(changes_json or "{}"))
    except (ValueError, TypeError):
        return "修改学生信息"
    labels = "、".join(field_label(k) for k in keys[:6])
    return f"修改 {labels}" if labels else "修改学生信息"


def student_dockets(db: Session, student: Student) -> list[dict]:
    """某个学生的办件记录，按提交时间倒序

    只收「他自己提交的件」：请假、电动车通行证、证明开具、报送盖章、信息修改。
    导出申请和意见反馈不算 —— 前者是「要一份名单」，后者是意见，
    都不是这个人办过的事（与办件空间里按人筛出来的这些类型一致）。

    每条的 title 尽量写成「一看就知道是哪件」：
    请假带起止日期，通行证带品牌车牌，证明带标题，改信息带改了哪几个字段。
    """
    rows: list[dict] = []

    for leave in db.query(LeaveRequest).filter(
        LeaveRequest.student_no == student.student_no
    ).all():
        period = ""
        if leave.start_at and leave.end_at:
            period = f"（{leave.start_at:%Y-%m-%d} 至 {leave.end_at:%Y-%m-%d}）"
        rows.append(_docket(
            "请假", f"{leave.leave_type or '请假'}{period}", leave,
        ))

    for ev in db.query(EvPassRequest).filter(
        EvPassRequest.student_id == student.id
    ).all():
        rows.append(_docket(
            "电动车通行证", "　".join(x for x in (ev.brand, ev.plate_number) if x), ev,
        ))

    for cert in db.query(CertificateRequest).filter(
        CertificateRequest.student_id == student.id
    ).all():
        rows.append(_docket("证明开具", cert.title or "开具证明", cert))
    for item in db.query(SubmissionRequest).filter(SubmissionRequest.student_id == student.id):
        rows.append(_docket("报送盖章", item.title or "申请报送", item))

    for change in db.query(ChangeRequest).filter(
        ChangeRequest.student_no == student.student_no
    ).all():
        rows.append(
            _docket("信息修改", _change_title(change.changes), change,
                    labels=CHANGE_STATUS_LABELS)
        )

    # 时间倒序：纸面上最先看到的应该是最近办的那件。没有提交时间的排在最后
    rows.sort(key=lambda r: r["created_at"] or datetime.min, reverse=True)
    return rows


def _docket(kind: str, title: str, row, *, labels: dict | None = None) -> dict:
    """一条办件记录，只留 PDF 上要印的五项

    labels 不给就按三个办件那套状态名（review_flow.STATUS_LABELS）翻译；
    信息修改申请的状态档数不同，由调用方自己带一份。
    """
    table = labels or STATUS_LABELS
    return {
        "type": kind,
        "title": title or "—",
        "status": table.get(row.status or "", row.status or ""),
        "created_at": row.created_at,
        "reviewed_at": getattr(row, "reviewed_at", None),
    }


def _pdf_styles() -> dict:
    """字号表：标题 20pt 思源宋体，栏目 9.5pt，格子 9pt

    正文一律朱雀仿宋（pdf_kit 注册的那套，带避头尾与补字），
    标题用思源宋体 SemiBold —— 和选票、计票报告同一个做法。

    这里顺带把字体族登记上：备注里的 `<b>` 要能真的加粗。不登记的话
    reportlab 找不到「仿宋-Bold」就静默退回 Regular，**不报错也不加粗**。
    """
    _register_family()
    return {
        "title": _style(20, 26, TA_CENTER, fontName=_title_font()),
        "section": _style(9.5, 13, TA_LEFT, fontName=_title_font()),
        "label": _style(9.5, 13, TA_LEFT),
        "value": _style(9.5, 13, TA_LEFT),
        "cell": _style(9, 12, TA_CENTER),
        "note": _style(8.5, 12, TA_CENTER, textColor=MUTED),
        # 备注里的 Markdown 小标题。**必须单独成样式**：reportlab 的 `<font size>`
        # 只改字形大小、不改行距，塞在同段里会让大字的行被压住。
        #
        # 字号比正文（9.5pt）拉得比较开：思源宋体 SemiBold 的字面比朱雀仿宋小一圈，
        # 只大 1pt 时肉眼几乎看不出层级（11.5 对 9.5 实测看着差不多大）
        "md_h1": _style(15, 22, TA_LEFT, fontName=_title_font()),
        "md_h2": _style(13, 19, TA_LEFT, fontName=_title_font()),
        "md_h3": _style(11.5, 17, TA_LEFT, fontName=_title_font()),
    }


def _section_table(title: str, pairs: list[tuple[str, str]], styles: dict) -> Table:
    """一栏表格：首行是跨列的栏目名，下面每行排两组「标签 | 值」

    栏目行跟着表格走，所以整栏一起换页时标题不会留在上一页；repeatRows=1 让
    这一栏真被拆开时，续页顶上照样有栏目名（否则续页只剩几行格子，不知道是哪栏）。
    """
    rows: list[list] = [[_Paragraph(title, styles["section"]), "", "", ""]]
    row: list = []
    for label, value in pairs:
        row.append(_Paragraph(label, styles["label"]))
        # 空值给空串而不是空段落：空段落会白占一行高，表格里就是一条空荡荡的格
        row.append(_Paragraph(value, styles["value"]) if value else "")
        if len(row) == 4:
            rows.append(row)
            row = []
    if row:
        rows.append(row + [""] * (4 - len(row)))

    table = Table(
        rows,
        colWidths=[LABEL_W, VALUE_W, LABEL_W, VALUE_W],
        hAlign="CENTER",
        repeatRows=1,
    )
    table.setStyle(_form_style())
    return table


def _form_style() -> TableStyle:
    """正式表格的线框：栏目行浅灰底、标签列浅灰底，其余留白

    上下内边距取 3pt：一页里这样的行有二十来行，4pt 就多出近 1cm，
    正好把「备注」挤到第二页去 —— 表格该紧凑的地方就得紧凑。
    """
    return TableStyle([
        ("SPAN", (0, 0), (-1, 0)),
        ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG),
        ("BACKGROUND", (0, 1), (0, -1), LABEL_BG),
        ("BACKGROUND", (2, 1), (2, -1), LABEL_BG),
        ("GRID", (0, 0), (-1, -1), 0.6, GRID_COLOR),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ])


def _fit_image(path: Path, max_w: float, max_h: float):
    """按框等比缩放照片；读不出来就返回 None（少一张照不该让整张表生不出来）"""
    try:
        px_w, px_h = ImageReader(str(path)).getSize()
    except Exception:  # noqa: BLE001 —— 坏图、半截文件都可能，统一当「没有照片」
        return None
    if not px_w or not px_h:
        return None
    scale = min(max_w / px_w, max_h / px_h)
    return Image(str(path), width=px_w * scale, height=px_h * scale)


def _photo_table(student: Student, photos_dir: Path, styles: dict) -> Table:
    """照片栏：三张横排、每张下面写名称；缺的格子写「（无照片）」

    照片按框等比缩放（不是按宽拉伸），竖版证件照才不会变成一个矮胖子。
    """
    cells, captions = [], []
    for prop, label in PHOTO_FIELDS:
        raw = getattr(student, prop, None)
        image = None
        if raw:
            image = _fit_image(photos_dir / Path(str(raw)).name, PHOTO_BOX_W, PHOTO_BOX_H)
        cells.append(image or _Paragraph("（无照片）", styles["note"]))
        captions.append(_Paragraph(label, styles["cell"]))

    width = USABLE_W / 3
    table = Table(
        [[_Paragraph("五、照片", styles["section"]), "", ""],
         cells,
         captions],
        colWidths=[width] * 3,
        rowHeights=[None, PHOTO_BOX_H + 6, None],
        hAlign="CENTER",
        repeatRows=1,
    )
    table.setStyle(TableStyle([
        ("SPAN", (0, 0), (-1, 0)),
        ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG),
        ("GRID", (0, 0), (-1, -1), 0.6, GRID_COLOR),
        ("ALIGN", (0, 1), (-1, -1), "CENTER"),
        ("VALIGN", (0, 1), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))
    return table


def _record_table(
    title: str, heads: list[str], widths: list[float], rows: list[list],
    styles: dict, *, empty_text: str,
) -> Table:
    """记录类表格（考勤、办件）：栏目行 + 表头行 + 明细

    没有记录时也出一张表，里面写「（暂无记录）」—— 整栏消失会让人以为漏印了。
    """
    data: list[list] = [[_Paragraph(title, styles["section"])] + [""] * (len(heads) - 1)]
    data.append([_Paragraph(head, styles["cell"]) for head in heads])
    if rows:
        data.extend(rows)
    else:
        data.append([_Paragraph(empty_text, styles["note"])] + [""] * (len(heads) - 1))

    table = Table(data, colWidths=widths, hAlign="CENTER", repeatRows=2)
    cmds = [
        ("SPAN", (0, 0), (-1, 0)),
        ("BACKGROUND", (0, 0), (-1, 1), HEAD_BG),
        ("GRID", (0, 0), (-1, -1), 0.6, GRID_COLOR),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (1, 2), (-1, -1), "CENTER"),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]
    if not rows:
        # 没有记录时那一行只有一句「暂无」，横跨整表才不像漏了一格
        cmds.append(("SPAN", (0, 2), (-1, 2)))
    table.setStyle(TableStyle(cmds))
    return table


def _attendance_block(items: list, styles: dict, no: str) -> list:
    """考勤栏：栏目行里带汇总（到几次、请几次假），下面按时间倒序列明细

    *no* 是栏目序号（「七」这种）。序号由 generate_student_pdf 统一分配 ——
    哪几栏被勾上是不定的，序号必须跟着实际印出来的顺序走，不能写死。
    """
    counts: dict[str, int] = {}
    for item in items:
        label = item.status_label or item.status or "—"
        counts[label] = counts.get(label, 0) + 1
    # 四种常规状态按这个顺序说，其余（未签到、已暂停这类临时态）跟在后面
    order = ("到", "迟到", "请假", "无应答")
    parts = [f"{k} {counts.pop(k)}" for k in order if k in counts]
    parts += [f"{k} {v}" for k, v in counts.items()]
    summary = f"共 {len(items)} 次" + ("：" + "、".join(parts) if parts else "")
    title = f"{no}、考勤记录（{summary}）" if items else f"{no}、考勤记录"

    rows = [
        [
            _Paragraph(str(i), styles["cell"]),
            _Paragraph(f"{item.occurred_at:%Y-%m-%d %H:%M}" if item.occurred_at else "", styles["cell"]),
            _Paragraph(item.category or "", styles["cell"]),
            _Paragraph(item.title or "", styles["cell"]),
            _Paragraph(item.status_label or item.status or "", styles["cell"]),
        ]
        for i, item in enumerate(items[:MAX_ROW], 1)
    ]
    return [_record_table(
        title, ["序号", "时间", "类型", "事项", "状态"],
        [1.2 * cm, 4.2 * cm, 2.0 * cm, 6.0 * cm, 3.6 * cm],
        rows, styles, empty_text="（暂无考勤记录）",
    )]


def _docket_block(dockets: list[dict], styles: dict, no: str) -> list:
    """办件栏：请假 / 通行证 / 证明 / 信息修改，按提交时间倒序（*no* 同考勤栏）"""
    rows = [
        [
            _Paragraph(str(i), styles["cell"]),
            _Paragraph(d["type"], styles["cell"]),
            _Paragraph(d["title"], styles["cell"]),
            _Paragraph(f"{d['created_at']:%Y-%m-%d}" if d["created_at"] else "", styles["cell"]),
            _Paragraph(f"{d['reviewed_at']:%Y-%m-%d}" if d["reviewed_at"] else "", styles["cell"]),
            _Paragraph(d["status"], styles["cell"]),
        ]
        for i, d in enumerate(dockets[:MAX_ROW], 1)
    ]
    title = f"{no}、办件记录" + (f"（共 {len(dockets)} 条）" if dockets else "")
    return [_record_table(
        title, ["序号", "类别", "事项", "提交时间", "办结时间", "状态"],
        [1.2 * cm, 2.6 * cm, 5.4 * cm, 2.8 * cm, 2.8 * cm, 2.2 * cm],
        rows, styles, empty_text="（暂无办件记录）",
    )]


def _rank_text(entry: dict) -> str:
    """位次的写法：「前 12%」。算不出来（通过制、缺考、空着）就留白

    rank_percent 是「排在前百分之几」，不是名次 —— 印名次要给分母，
    而分母（这一科多少人考了）按用户口径只给班委，不给纸面。
    """
    pct = entry.get("rank_percent")
    if pct is None:
        return ""
    value = float(pct)
    return f"前 {value:.0f}%" if value.is_integer() else f"前 {value:.1f}%"


def _grade_block(grades: list[dict], styles: dict, no: str) -> list:
    """成绩栏：一行一科

    不做成「科目当列」的宽表：各场测试的科目不一样（这次考三科、下次考五科），
    并成一张宽表必然出现大半列是空的，而且列一多就印不下。
    代价是测试名重复，但读的人一眼能看出这几行是同一场。
    """
    rows = []
    index = 0
    for test in grades[:MAX_GRADE_TESTS]:
        for entry in test["scores"]:
            index += 1
            rows.append([
                _Paragraph(str(index), styles["cell"]),
                _Paragraph(test["name"], styles["cell"]),
                _Paragraph(
                    f"{test['tested_at']:%Y-%m-%d}" if test["tested_at"] else "",
                    styles["cell"],
                ),
                _Paragraph(entry["subject"], styles["cell"]),
                _Paragraph(entry["value"] or "", styles["cell"]),
                _Paragraph(_rank_text(entry), styles["cell"]),
            ])

    count = len(grades)
    if grades:
        summary = f"共 {count} 场"
        if count > MAX_GRADE_TESTS:
            summary += f"，只列最近 {MAX_GRADE_TESTS} 场"
        title = f"{no}、成绩记录（{summary}）"
    else:
        title = f"{no}、成绩记录"

    return [_record_table(
        title, ["序号", "测试名称", "日期", "科目", "成绩", "位次"],
        [1.2 * cm, 5.0 * cm, 2.4 * cm, 3.0 * cm, 2.8 * cm, 2.6 * cm],
        rows, styles, empty_text="（暂无成绩记录）",
    )]


def _remark_table(student: Student, styles: dict, no: str) -> Table:
    """备注栏：标题行 + Markdown 各块 + 附件清单

    附件只写名字和大小，不写存盘名（那是内部 UUID，印在纸上没有意义）。

    行与行之间**不画线**（只用 BOX 画外框），视觉上仍是一个大格子里的连续文字；
    但表格层面是多行，长备注可以按行续页，不会因为一张纸放不下而崩掉整次导出。
    """
    text = _get_student_value(student, "remark")
    # 每块对应表格的一行：标题单独一行（样式不同），正文/列表/引用各连成一块
    blocks = _markdown_blocks(text)
    rows = [[_Paragraph(f"{no}、备注", styles["section"])]]
    rows += [[_Paragraph(html, styles[key])] for key, html in blocks]

    attaches = _parse_remark_attachments_pdf(student)
    if attaches:
        names = "；".join(
            f"{i}. {att.get('name', '未知文件')}（{_format_file_size(att.get('size', 0))}）"
            for i, att in enumerate(attaches, 1)
        )
        rows.append([_Paragraph(f"附件：{names}", styles["value"])])
    elif not text:
        rows.append([_Paragraph("（无）", styles["value"])])

    # **单列表格**（一行就是一整行），不排成四列再跨列合并：
    # 跨列合并的行在换页处会留下一个没有内容的空框，页面上就是一道悬空的细线。
    # 单列一样铺满版心，视觉上没有区别
    table = Table(
        rows,
        colWidths=[USABLE_W],
        hAlign="CENTER",
        repeatRows=1,   # 备注长到要续页时，续页顶上照样有「六、备注」
    )
    cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG),
        ("BOX", (0, 0), (-1, -1), 0.6, GRID_COLOR),
        # 栏目行下面那条线要有，否则标题和正文糊在一起。
        # 正文各行之间不画线，视觉上仍是一个大格子里的连续文字
        ("LINEBELOW", (0, 0), (-1, 0), 0.6, GRID_COLOR),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
    ]
    # 逐行给内边距：**标题上下留得多、正文块之间留得少**。
    # 表格行内边距是段间距的唯一来源（正文块自己的 <br/> 只管段内换行），
    # 一律给 2pt 的话，段落之间几乎看不出来是两段
    for index, key in enumerate(["section"] + [k for k, _ in blocks], start=0):
        if index == 0:
            cmds += [("TOPPADDING", (0, 0), (-1, 0), 5),
                     ("BOTTOMPADDING", (0, 0), (-1, 0), 5)]
        elif key.startswith("md_h"):
            # 标题：上面多留一点（和上一段分开），下面少留（和它管的正文贴住）
            cmds += [("TOPPADDING", (0, index), (-1, index), 7),
                     ("BOTTOMPADDING", (0, index), (-1, index), 1)]
        else:
            cmds += [("TOPPADDING", (0, index), (-1, index), 3),
                     ("BOTTOMPADDING", (0, index), (-1, index), 3)]
    table.setStyle(TableStyle(cmds))
    return table


def generate_student_pdf(
    student: Student,
    photos_dir: Path,
    *,
    attendance: list | None = None,
    dockets: list[dict] | None = None,
    grades: list[dict] | None = None,
    sections: list[str] | None = None,
    exported_at: datetime | None = None,
) -> bytes:
    """生成单个学生的个人信息表 PDF，返回二进制

    结构：前四栏（基本信息、联系方式、学习信息、宿舍与职务）和照片是**固定**的，
    后面按 *sections* 决定印哪几栏 —— 考勤、办件、成绩、备注，顺序固定、
    序号跟着实际印出来的顺序连续编（跳过一栏不会出现「六、」后面接「八、」）。

    *sections* 为 None 时按「四栏全带」处理：那是本函数最早的行为，
    直接调用它的老代码（和测试）不用改。

    备注在登记页末尾；考勤/办件/成绩另起一页 —— 半截记录表吊在登记表底下
    最不像正式材料。一栏都没勾就只在登记页收尾，不硬留一张空白的第二页。

    页码与页脚每一页都画（skip=0，没有封面），换页后的页顶补一行「是谁的表、续页」。
    记录由调用方查好传进来（见 student_attendance / student_dockets / student_grades），
    这里只管排版，不碰库。
    """
    styles = _pdf_styles()
    exported_at = exported_at or datetime.now()
    chosen = set(ALL_PDF_SECTIONS if sections is None else sections)

    # 顶上只有表名，不印系统名 —— 这是一张个人材料，不是系统的输出凭证
    story: list = [
        _Paragraph("学生个人信息表", styles["title"]),
        Spacer(1, 0.2 * cm),
    ]

    # 分组字段全部按 utils/student_fields.py 的顺序排，不在这里另抄一份
    groups = {
        g["key"]: [(label, _get_student_value(student, prop)) for prop, label, _ in g["fields"]]
        for g in FIELD_GROUPS
    }
    for index, (key, name) in enumerate([
        ("basic", "基本信息"), ("contact", "联系方式"),
        ("study", "学习信息"), ("dorm", "宿舍与职务"),
    ]):
        story.append(_section_table(f"{NUMERALS[index]}、{name}", groups[key], styles))
        story.append(Spacer(1, 0.1 * cm))

    story.append(_photo_table(student, photos_dir, styles))

    # 序号从「六」起：前五栏是固定的（基本/联系/学习/宿舍/照片），都用掉了。
    # 后面的栏按「实际会被印出来的」往下数 —— 跳过一栏不会出现「六、」接「八、」。
    # no 是 NUMERALS 的下标（0 起），所以固定栏目占用 0..4，下一个是下标 5 的「六」
    no = 5
    counters = {}
    for key in ("remark", "attendance", "dockets", "grades"):
        if key in chosen:
            counters[key] = NUMERALS[no]
            no += 1

    if "remark" in counters:
        story.append(Spacer(1, 0.1 * cm))
        # KeepTogether：备注放不下就整块挪到下一页，不在页底留半截空框。
        # 比一页还长时 reportlab 会照常拆开续排，仍然不丢字
        story.append(KeepTogether([_remark_table(student, styles, counters["remark"])]))

    # 记录三栏：一栏都没勾就不另起页
    if any(k in counters for k in ("attendance", "dockets", "grades")):
        story.append(PageBreak())
        first = True
        for key, builder, data in (
            ("attendance", _attendance_block, attendance or []),
            ("dockets", _docket_block, dockets or []),
            ("grades", _grade_block, grades or []),
        ):
            if key not in counters:
                continue
            if not first:
                story.append(Spacer(1, 0.1 * cm))
            story.extend(builder(data, styles, counters[key]))
            first = False

    footer = f"导出自“{_site_label()}”，导出时间 {exported_at:%Y-%m-%d %H:%M}"
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=MARGIN_X,
        rightMargin=MARGIN_X,
        topMargin=2.1 * cm,
        bottomMargin=2.0 * cm,
        title=f"{student.name} 个人信息表",
        author=_site_label(),
    )
    doc.build(
        story,
        # skip=0：没有封面，每一页都写页脚和页码；换页后的页顶补一行「学号 姓名 + 续页」
        canvasmaker=_numbered_canvas(
            footer, page_w=PAGE_W, page_h=PAGE_H,
            left_x=MARGIN_X, right_x=PAGE_W - MARGIN_X, y=1.2 * cm, skip=0,
            header=f"{student.student_no} {student.name}　学生个人信息表",
            header_right="续页",
        ),
    )
    return buf.getvalue()


def _format_file_size(size: int) -> str:
    """把字节数格式化成易读的字符串（备注附件清单用）"""
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / 1024 / 1024:.1f} MB"


def generate_individual_pdfs(
    students: List[Student],
    photos_dir: Path,
    watermark_token: str,
    *,
    db=None,
    sections: list[str] | None = None,
    exported_at: datetime | None = None,
) -> bytes:
    """生成多个学生的个人信息表 PDF，打包成 zip 返回二进制

    每个 PDF 单独打不可见水印（用同一个 token），然后打包 zip。
    zip 内文件名：「学号-姓名-个人信息表.pdf」

    *sections* 是申请时勾的栏（考勤/办件/成绩/备注）。**只查勾上的**：
    没勾考勤就不必逐人去翻考勤表 —— 几十人的名单省下的查询很可观，
    而且万一考勤那边有脏数据，也不会连带把一次用不上的导出搞失败。
    None 表示「四栏全带」（老调用点的行为）。

    db 给了才去查；不给就只出基本信息（测试里这么用，免得为了排个版去造一套库）。
    """
    exported_at = exported_at or datetime.now()
    chosen = set(ALL_PDF_SECTIONS if sections is None else sections)
    zip_buf = io.BytesIO()
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for stu in students:
            pdf_bytes = generate_student_pdf(
                stu, photos_dir,
                attendance=(
                    student_attendance(db, stu)
                    if db is not None and "attendance" in chosen else None
                ),
                dockets=(
                    student_dockets(db, stu)
                    if db is not None and "dockets" in chosen else None
                ),
                grades=(
                    student_grades(db, stu)
                    if db is not None and "grades" in chosen else None
                ),
                sections=sorted(chosen),
                exported_at=exported_at,
            )
            # 打不可见水印
            try:
                pdf_bytes = add_invisible_watermark(pdf_bytes, watermark_token)
            except Exception:
                # 水印失败不影响导出，至少文件要能拿到
                pass
            safe_name = f"{stu.student_no}-{stu.name}-个人信息表.pdf"
            zf.writestr(safe_name, pdf_bytes)
    return zip_buf.getvalue()


# ---------------------------------------------------------------------------
# 工具：按 scope_type + scope_param 从数据库取学生列表
# ---------------------------------------------------------------------------

def generate_photo_zip(
    students: List[Student], photos_dir: Path, photo_types: list[str]
) -> bytes:
    """把选中的照片按「学号_姓名_照片类型」打包成 zip

    某个人缺某类照片就跳过，不生成空文件；一个都没有时抛错，让申请变成生成失败。

    认的是 EXPORT_PHOTO_LABELS（含签字图样），比 PHOTO_LABELS 多一档：
    签字图样与三张照片同放在 PHOTO_DIR，取法完全一样，区别只在「谁能申请」。
    """
    selected = [
        (prop, EXPORT_PHOTO_LABELS[prop])
        for prop in photo_types
        if prop in EXPORT_PHOTO_LABELS
    ]
    if not selected:
        raise ValueError("没有选择照片类型")

    zip_buf = io.BytesIO()
    count = 0
    with zipfile.ZipFile(zip_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for stu in students:
            for prop, label in selected:
                raw = getattr(stu, prop, None)
                if not raw:
                    continue
                path = photos_dir / Path(raw).name
                if not path.is_file():
                    continue
                suffix = path.suffix or ".jpg"
                name = f"{stu.student_no}_{stu.name}_{label}{suffix}"
                name = re.sub(r'[\\/:*?"<>|]+', "_", name)
                try:
                    zf.write(path, arcname=name)
                    count += 1
                except OSError:
                    # 单张照片读不出来只跳过这张，不拖垮整包
                    continue
    if not count:
        raise ValueError("没有可导出的照片")
    return zip_buf.getvalue()


def resolve_students(db, scope_type: str, scope_param) -> List[Student]:
    """根据范围类型和参数，解析出学生列表

    scope_param 是 dict 或 None：
    - all: 全部学生
    - filtered: { keyword, gender, ethnicity, political_status, dormitory,
                  is_poor, is_commuting }
    - selected: { ids: [1, 2, 3] }
    - id_range: { start_no: "20260000001", end_no: "20260000010" }
    """
    from .student_service import get_students  # 延迟导入，避免循环依赖

    if scope_type == "all":
        result, _ = get_students(db, skip=0, limit=9999)
        return result

    if scope_type == "selected":
        ids = (scope_param or {}).get("ids", [])
        if not ids:
            return []
        return db.query(Student).filter(Student.id.in_(ids)).order_by(Student.student_no).all()

    if scope_type == "id_range":
        start = (scope_param or {}).get("start_no", "")
        end = (scope_param or {}).get("end_no", "")
        q = db.query(Student)
        if start:
            q = q.filter(Student.student_no >= start)
        if end:
            q = q.filter(Student.student_no <= end)
        return q.order_by(Student.student_no).all()

    if scope_type == "filtered":
        params = scope_param or {}
        result, _ = get_students(
            db,
            skip=0,
            limit=9999,
            keyword=params.get("keyword") or None,
            gender=params.get("gender") or None,
            ethnicity=params.get("ethnicity") or None,
            political_status=params.get("political_status") or None,
            dormitory=params.get("dormitory") or None,
            is_poor=params.get("is_poor") or None,
            is_commuting=params.get("is_commuting") or None,
            sort_by=params.get("sort_by") or None,
            sort_order=params.get("sort_order") or "asc",
        )
        return result

    return []
