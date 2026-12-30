"""PDF 不可见水印服务

三道防线，一道比一道难拆：

1. **多通道**：令牌写进三个互不相干的地方 —— 正文（1pt 不可见文本，每页 12 处）、
   XMP 元数据、文档目录的自定义键。常见的「打开 PDF 删掉那段小字」
   只能清掉第一处。

   **故意不写 /Info 的 Keywords 与 Subject**：那两处会直接显示在阅读器的
   「文档属性」面板里，等于告诉去水印的人「这里有三段乱码，删掉它」——
   通道再多也不该把入口指给对手。
2. **拆段**：令牌按字符交错拆成三段（第 0/3/6… 个字符、第 1/4/7…、第 2/5/8…），
   **且不带任何段标记**（不写 `~1` `~2`）。序号靠「这一行在页面的第几行、
   哪一列」还原：不知道切分规则的人，看到的只是一串乱码，既搜不到 `OAWM2`，
   也没有可照抄的标记去正则全局替换。
3. **签名**：令牌里带 8 位实例码和 10 位 HMAC 截断签名。签名密钥只在本实例的
   data/.watermark.json 里，所以
   · 伪造：改任何一段（账号 / 时间 / 文件号）都算不出对应签名；
   · 认错：其他实例签发的文件，实例码不同，直接判「不是本实例」，不会拿它的
     file_id 去查本库同号记录（那样会溯到无辜的人身上）。

令牌格式（纯 ASCII，点号分隔）：

    OAWM2.<实例码8>.<来源>.<file_id>.<时间戳>.<签名10>.<账号>

字段顺序是**定死的**：账号放在最后，因为域外登录名里可能有 `.`，放中间会让
正则产生歧义（百分号编码不处理点号）。

不兼容旧格式：旧令牌（OA-WM:…）没有实例码和签名，验不了真假，新版本一律不认。
水印是「事后追责」用的，宁可认不出，也不能认错。

代价：拆段后的碎片在 get_text() 里是一串乱码（1pt 文本不显示，所以看着不影响阅读），
PDF 体积每页多一两百字节，可以忽略。
"""

import hashlib
import hmac
import io
import json
import logging
import os
import re
import secrets
import time
from urllib.parse import quote, unquote

from pypdf import PageObject, PdfReader, PdfWriter
from pypdf.generic import NameObject, TextStringObject
from pypdf.xmp import XmpInformation
from reportlab.pdfgen.canvas import Canvas

from ..config import BASE_DIR
from ..utils.pdf_overlay import merge_overlay, open_pdf_for_overlay, write_pdf

logger = logging.getLogger(__name__)

# 水印令牌前缀。和旧的 OA-WM: 不同：那个没有签名，认不出真假
TOKEN_PREFIX = "OAWM2."

# 令牌拆成几段（交错切分）。改这个数会让已经发出去的 PDF 认不出来，
# 加通道可以，别动它
SEG_TOTAL = 3

# 实例码 + 签名密钥的存放位置。跟着 data 目录一起备份/迁移 ——
# 换机器恢复数据后旧 PDF 还要能验签，这一点和会话密钥（换了就换了）不同
WM_FILE = BASE_DIR / "data" / ".watermark.json"

# 令牌里的来源短码，一个字母都别多 —— 每页要重复写十几处
# （和 file_access_logs.source 用长名是两个概念：那边给人看，这边尽量短）
TOKEN_SOURCE_ANNOUNCEMENT = "ann"
TOKEN_SOURCE_EXPORT = "exp"
TOKEN_SOURCE_LEAVE = "lea"
# 电动车那两份（见模块头：名字差一个字母也是必须的，两份的 file_id 是同一个数）
TOKEN_SOURCE_EV_APPLY = "evpa"
TOKEN_SOURCE_EV_PROMISE = "evpc"
# 行驶证复印件（管理员打印用）：file_id 同样是 ev_pass_requests.id，三份共用 id，
# 只能靠来源段分清是哪一份
TOKEN_SOURCE_EV_COPY = "evcp"
# 选票 PDF：file_id 是 polls.id，和导出申请、请假等表各自编号会撞号
TOKEN_SOURCE_POLL_BALLOT = "pvb"
# 计票报告：file_id 同样是 polls.id（和选票同号），但溯源要分清是哪种 PDF
TOKEN_SOURCE_POLL_TALLY = "pvt"
# 材料类：学生自己传上来的 PDF（依据、证明材料、行驶证、答卷附件），系统只是
# 转手发出去 —— 一样要能溯源到「谁取走的」
TOKEN_SOURCE_CERTIFICATE = "crt"    # 证明（成品与依据/范本），file_id = certificate_requests.id
TOKEN_SOURCE_LEAVE_PROOF = "lep"    # 请假证明材料，file_id = leave_requests.id
TOKEN_SOURCE_EV_LICENSE = "evl"     # 电动车行驶证，file_id = ev_pass_requests.id
TOKEN_SOURCE_COLLECTION = "col"     # 文件收集的答卷附件，file_id = collections.id
TOKEN_SOURCE_STUDENT_REMARK = "sra"  # 学生备注附件，file_id = students.id

TOKEN_SOURCE_ATTENDANCE_SHEET = "att"  # 点名签字记录，file_id = attendance_records.id
TOKEN_SOURCE_CHECKIN_SHEET = "chk"     # 签到签字记录，file_id = checkins.id

TOKEN_SOURCES = (
    TOKEN_SOURCE_ANNOUNCEMENT, TOKEN_SOURCE_EXPORT, TOKEN_SOURCE_LEAVE,
    TOKEN_SOURCE_EV_APPLY, TOKEN_SOURCE_EV_PROMISE, TOKEN_SOURCE_EV_COPY,
    TOKEN_SOURCE_POLL_BALLOT, TOKEN_SOURCE_POLL_TALLY,
    TOKEN_SOURCE_CERTIFICATE, TOKEN_SOURCE_LEAVE_PROOF,
    TOKEN_SOURCE_EV_LICENSE, TOKEN_SOURCE_COLLECTION,
    TOKEN_SOURCE_STUDENT_REMARK, TOKEN_SOURCE_ATTENDANCE_SHEET, TOKEN_SOURCE_CHECKIN_SHEET,
)

# 令牌正则：OAWM2.<实例码>.<来源>.<文件ID>.<时间戳>.<签名>.<账号>
# 账号段放最后、字符集放宽到 [A-Za-z0-9._%~-]（% 是百分号编码，点号是未编码的
# 域外登录名），前面的字段都是定长/纯数字，不会抢位
TOKEN_PATTERN = re.compile(
    rf"{re.escape(TOKEN_PREFIX)}([0-9a-f]{{8}})\.([a-z]{{2,4}})\.(\d+)\.(\d+)"
    rf"\.([0-9a-f]{{10}})\.([A-Za-z0-9._%~-]+)"
)

# ---------- 实例身份与签名 ----------

_identity_cache: tuple[str, bytes] | None = None


def watermark_identity() -> tuple[str, bytes]:
    """本实例的 (实例码, 签名密钥)

    首次调用时生成并落盘，之后一直复用。落盘失败（只读目录之类）也不影响使用：
    退回一个进程内的临时身份，只是重启后旧文件验不了签，不会崩。
    """
    global _identity_cache
    if _identity_cache is not None:
        return _identity_cache

    try:
        raw = json.loads(WM_FILE.read_text(encoding="utf-8"))
        instance_id = str(raw.get("instance_id") or "")
        secret = bytes.fromhex(str(raw.get("secret") or ""))
        if len(instance_id) == 8 and len(secret) >= 16:
            _identity_cache = (instance_id, secret)
            return _identity_cache
    except (OSError, ValueError, KeyError, TypeError):
        pass

    instance_id = secrets.token_hex(4)
    secret = secrets.token_bytes(32)
    try:
        WM_FILE.parent.mkdir(parents=True, exist_ok=True)
        WM_FILE.write_text(
            json.dumps({"instance_id": instance_id, "secret": secret.hex()}),
            encoding="utf-8",
        )
        os.chmod(WM_FILE, 0o600)  # 仅属主可读写
    except OSError:
        pass
    _identity_cache = (instance_id, secret)
    return _identity_cache


def _sign(instance_id: str, source: str, file_id: int, timestamp: int,
          user_no: str, secret: bytes) -> str:
    """截断签名：10 位十六进制，够防伪造（40 bit），又不至于让令牌太长"""
    payload = f"{instance_id}.{source}.{file_id}.{timestamp}.{quote(user_no, safe='')}"
    return hmac.new(secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()[:10]


def make_watermark_token(
    file_id: int, user_no: str, timestamp: int | None = None,
    source: str = TOKEN_SOURCE_ANNOUNCEMENT,
    secret: bytes | None = None, instance_id: str | None = None,
) -> str:
    """构造水印令牌

    账号做一次百分号编码，令牌保证是纯 ASCII：水印是用内置 Helvetica 写进
    PDF 的，非 ASCII 的登录名能不能写进去要看字体回退，拼运气不如直接编码。

    secret / instance_id 只是给测试注入用的，正常调用不传。
    """
    if timestamp is None:
        timestamp = int(time.time())
    inst, key = watermark_identity()
    inst = instance_id or inst
    key = secret or key
    signature = _sign(inst, source, file_id, timestamp, user_no, key)
    return (
        f"{TOKEN_PREFIX}{inst}.{source}.{file_id}.{timestamp}"
        f".{signature}.{quote(user_no, safe='')}"
    )


def parse_watermark_token(token: str) -> dict | None:
    """解析水印令牌

    返回 {instance, source, file_id, user_no, timestamp, sig}；格式不对返回 None。
    这里**不做验签**：格式能认出来不等于内容可信，调用方要接着调
    verify_watermark_token 才知道真假。
    """
    m = TOKEN_PATTERN.search(token or "")
    if not m:
        return None
    return {
        "instance": m.group(1),
        "source": m.group(2),
        "file_id": int(m.group(3)),
        "timestamp": int(m.group(4)),
        "sig": m.group(5),
        "user_no": unquote(m.group(6)),
    }


def verify_watermark_token(parsed: dict) -> str:
    """验真，返回空串表示通过，否则是给管理员看的原因

    两种失败要分开说：
    · 实例码不对 —— 这份文件不是我签的（别的班 / 别的部署，或者伪造的）；
    · 签名不对 —— 实例码对得上但内容被改过（改账号、改时间、改文件号）。
    """
    inst, key = watermark_identity()
    if parsed.get("instance") != inst:
        return "不是本实例签发的"
    expect = _sign(
        parsed["instance"], parsed["source"], parsed["file_id"],
        parsed["timestamp"], parsed["user_no"], key,
    )
    if not hmac.compare_digest(expect, parsed.get("sig", "")):
        return "签名校验失败，令牌被改过"
    return ""


# ---------- 拆段：交错切分，且不写任何标记 ----------

def _split_token(token: str) -> list[str]:
    """把令牌按字符交错拆成三段（**不带标记**）

    段 1 = 第 0/3/6… 个字符，段 2 = 第 1/4/7…，段 3 = 第 2/5/8…。

    两个刻意的地方：
    · 交错而不是首尾切 —— 首尾切的话第一段仍是「OAWM2.3f9a」，按关键词全局替换照样命中；
    · **不加 `~1` 这类段标记** —— 加了就等于在页面上明写「这里是水印、共三段」，
      看一眼属性面板或提取文本就能照着替换。现在这三段是不带任何标记的乱码，
      序号靠「写在哪一行」还原，不知道切分规则就拼不回去。
    """
    return [token[i::SEG_TOTAL] for i in range(SEG_TOTAL)]


def _interleave(segments: list[str]) -> str:
    """三段交错字符合并回令牌（_split_token 的逆运算）"""
    out: list[str] = []
    for index in range(max(len(seg) for seg in segments)):
        for seg in segments:
            if index < len(seg):
                out.append(seg[index])
    return "".join(out)


# ---------- 写入 ----------


XMP_NS = "https://class-oa.local/ns/wm/1.0/"
RDF_NS = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"


def _stamp_xmp(writer: PdfWriter, token: str) -> None:
    """追加水印字段，保留原有 XMP 和其中可能存在的其它水印。"""
    xmp = writer.xmp_metadata or XmpInformation.create()
    document = xmp.rdf_root.ownerDocument
    description = document.createElement("rdf:Description")
    description.setAttribute("xmlns:rdf", RDF_NS)
    description.setAttribute("rdf:about", "")
    description.setAttribute("xmlns:oa", XMP_NS)
    description.setAttribute("oa:wm", token)
    xmp.rdf_root.appendChild(description)
    writer.xmp_metadata = document.toxml(encoding="utf-8")
    metadata = writer.root_object["/Metadata"]
    metadata[NameObject("/Type")] = NameObject("/Metadata")
    metadata[NameObject("/Subtype")] = NameObject("/XML")


def add_invisible_watermark(
    pdf_bytes: bytes, token: str, reset_info: bool = False,
) -> bytes:
    """在每页、XMP 和文档目录写入同一令牌。"""
    writer = open_pdf_for_overlay(pdf_bytes)
    if reset_info:
        keywords = (writer.metadata or {}).get("/Keywords") or ""
        if TOKEN_PREFIX in str(keywords) or "OA-WM:" in str(keywords):
            writer.add_metadata({"/Keywords": "", "/Subject": ""})

    segments = _split_token(token)

    def draw(canvas: Canvas, width: float, height: float) -> None:
        # 每列独立一组文本，含两套完整分片。重复盖章时也可以按文本组分别读回。
        for column in (0.25, 0.75):
            text = canvas.beginText(width * column, height * 11 / 12)
            text.setFont("Helvetica", 1)
            text.setLeading(height / 6)
            text.setTextRenderMode(3)
            for segment in segments * 2:
                text.textLine(segment)
            canvas.drawText(text)

    merge_overlay(writer.pages, draw)
    try:
        _stamp_xmp(writer, token)
        writer.pdf_header = max(writer.pdf_header.strip(), "%PDF-1.4")
    except Exception:
        # 原文档的 XMP 出错时，仍保留页面和目录两路水印。
        logger.debug("PDF 水印无法写入 XMP", exc_info=True)
    writer.root_object[NameObject("/OAWM")] = TextStringObject(token)
    return write_pdf(writer)


def _tokens_from_fragments(fragments: list[str]) -> list[str]:
    """在同一文本组内合并分片。单行缺失时，仍能找到下一套完整分片。"""
    found = []
    for start in range(len(fragments) - SEG_TOTAL + 1):
        token = _interleave(fragments[start:start + SEG_TOTAL])
        if TOKEN_PATTERN.fullmatch(token):
            found.append(token)
    return found


def _page_tokens(page: PageObject) -> list[str]:
    """从本系统写入的 1pt 不可见文本组还原令牌。"""
    content = page.get_contents()
    if content is None:
        return []
    tokens = []
    fragments = []
    font_size = 0
    render_mode = 0
    for operands, operator in content.operations:
        if operator == b"BT":
            fragments = []
            font_size = 0
            render_mode = 0
        elif operator == b"Tf" and len(operands) >= 2:
            font_size = operands[1]
        elif operator == b"Tr" and operands:
            render_mode = operands[0]
        elif operator == b"Tj" and font_size == 1 and render_mode == 3 and operands:
            if isinstance(operands[0], str):
                fragments.append(operands[0])
        elif operator == b"ET" and fragments:
            tokens.extend(_tokens_from_fragments(fragments))
            fragments = []
    return tokens


def extract_watermarks(pdf_bytes: bytes) -> list[str]:
    """按页面、XMP、目录顺序收集全部令牌并去重。验签与冲突判断由调用方处理。"""
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        if reader.is_encrypted:
            return []
    except Exception:
        return []

    found: dict[str, None] = {}
    try:
        for page in reader.pages:
            try:
                found.update(dict.fromkeys(_page_tokens(page)))
            except Exception:
                logger.debug("无法读取 PDF 页面水印", exc_info=True)
    except Exception:
        logger.debug("无法读取 PDF 页树", exc_info=True)

    try:
        xmp = reader.xmp_metadata
        if xmp is not None:
            for node in xmp.rdf_root.getElementsByTagNameNS(RDF_NS, "Description"):
                value = node.getAttributeNS(XMP_NS, "wm")
                if TOKEN_PATTERN.fullmatch(value):
                    found[value] = None
    except Exception:
        logger.debug("无法读取 PDF 的 XMP 水印", exc_info=True)

    try:
        root = reader.root_object
        if "/OAWM" in root:
            value = root["/OAWM"]
            if isinstance(value, str) and TOKEN_PATTERN.fullmatch(value):
                found[value] = None
    except Exception:
        logger.debug("无法读取 PDF 的目录水印", exc_info=True)

    return list(found)


def extract_watermark(pdf_bytes: bytes) -> str | None:
    """只有一个水位时的简写：取第一组，找不到返回 None

    仲裁相关的场景（可能有多组）请用 extract_watermarks。
    """
    tokens = extract_watermarks(pdf_bytes)
    return tokens[0] if tokens else None
