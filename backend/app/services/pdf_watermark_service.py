"""PDF 不可见水印服务

三道防线，一道比一道难拆：

1. **多通道**：令牌写进三个互不相干的地方 —— 正文（1pt 不可见文本，每页 12 处）、
   XMP 元数据、文档目录的 PieceInfo 自定义键。常见的「打开 PDF 删掉那段小字」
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
import os
import re
import secrets
import time
from urllib.parse import quote, unquote

import pymupdf as fitz  # PyMuPDF（新版本包名是 pymupdf，fitz 作为别名兼容旧代码）

from ..config import BASE_DIR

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


def _stamp_xmp(doc, payload: str) -> None:
    """往 XMP 里加一段 Description，尽量不动原有内容

    **不能直接 set_xml_metadata 一整个新包**：那样会把原文件的 XMP 覆盖掉
    （作者、生成工具、某些合规标记都在里面）。有现成的 <rdf:RDF> 就往里加一条，
    没有才新建一个最小包。

    失败不影响其它通道，吞掉即可。
    """
    marker = f'<rdf:Description rdf:about="" xmlns:oa="{XMP_NS}" oa:wm="{payload}"/>'
    try:
        existing = doc.get_xml_metadata() or ""
    except Exception:  # noqa: BLE001
        existing = ""

    if existing and "</rdf:RDF>" in existing:
        doc.set_xml_metadata(existing.replace("</rdf:RDF>", f"{marker}</rdf:RDF>", 1))
        return

    doc.set_xml_metadata(
        '<?xpacket begin="" id="W5M0MpCehiHzreSzNTczkc9d"?>'
        '<x:xmpmeta xmlns:x="adobe:ns:meta/">'
        '<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
        f"{marker}"
        "</rdf:RDF></x:xmpmeta><?xpacket end=\"w\"?>"
    )


def add_invisible_watermark(
    pdf_bytes: bytes, token: str, reset_info: bool = False,
) -> bytes:
    """给 PDF 打不可见水印，返回打了水印的字节

    `reset_info=True` 时顺手清掉 /Info 里可能残留的旧令牌。给**已经存过**的文件
    重打水印时才需要（计票报告这类生成一次、之后反复下载的）：升级前那批把令牌
    写在 Keywords 里，属性面板一眼就能看到，不清掉等于留下一条旧线索。

    内容流：每页用 fontsize=1 + render_mode=3（既不描边也不填充），按 2 列 ×
    6 行写段碎片，12 行正好循环覆盖三段 4 遍 —— 每页能独立拼出 4 份完整令牌，
    裁掉一角也留得住。

    **每列一次 insert_text 写多行**，不是逐行逐处写：insert_text 每次约 11ms，
    按 24 处/页逐处写，7 页要 1.9 秒，而这是用户等首字节的路径。
    """
    segments = _split_token(token)

    doc = fitz.open(stream=pdf_bytes, filetype="pdf")

    if reset_info:
        try:
            keywords = (doc.metadata or {}).get("keywords") or ""
            if TOKEN_PREFIX in keywords or "OA-WM:" in keywords:
                doc.set_metadata({"keywords": "", "subject": ""})
        except Exception:  # noqa: BLE001 —— 清不掉就带着旧值继续，不影响新水印
            pass

    cols = 2
    rows = 6
    fontsize = 1.0
    # 行内容按 1/2/3 循环，一次 insert_text 写 6 行
    lines = "\n".join(segments[i % SEG_TOTAL] for i in range(rows))

    for page in doc:
        rect = page.rect
        for c in range(cols):
            x = rect.x0 + (c + 0.5) * (rect.width / cols)
            page.insert_text(
                (x, rect.y0 + rect.height / (2 * rows)),
                lines,
                fontsize=fontsize,
                fontname="helv",
                render_mode=3,
                color=(0, 0, 0),
                lineheight=rect.height / rows,
            )

    # 通道 2：XMP 元数据（Adobe 扩展块）。**不写 /Info 的 Keywords / Subject**：
    # 那两处会直接显示在阅读器的「文档属性」里（关键帧就是一张截图：关键词一栏
    # 明晃晃一串 ~1…），等于告诉去水印的人「这里有东西，而且是三段」
    _stamp_xmp(doc, token)

    # 通道 3：文档目录上的自定义键（PieceInfo 的用法）。阅读器不认识就原样跳过，
    # 不影响打开；但它是文件结构的一部分，属性面板看不到，删元数据的工具一般不管
    try:
        doc.xref_set_key(doc.pdf_catalog(), "OAWM", f"({token})")
    except Exception:  # noqa: BLE001 —— 通道失败不影响其它通道，水印少一处而已
        pass

    out = io.BytesIO()
    # garbage=1 只清掉不再被引用的对象，够用；别用 garbage=3（在 1.7MB 的 PDF 上
    # 实测 1485ms，而这里是每次在线查看/下载都要跑的路径，garbage=1 只要 133ms）
    doc.save(out, deflate=True, garbage=1)
    doc.close()
    return out.getvalue()


# ---------- 提取 ----------

def _page_fragments(page) -> list[str]:
    """取出页面上 1pt 的字（就是水印碎片），按列分开、每列从上到下

    碎片没有标记，靠「字号 1pt + 写在哪一列」定位：
    · 正文字号不可能这么小，按字号筛不会误伤正文；
    · 两列各写 6 行，行序就是段序（1,2,3,1,2,3），按位置还原比看标记更可靠。
    """
    spans: list[tuple[float, float, str]] = []
    try:
        data = page.get_text("dict")
    except Exception:  # noqa: BLE001
        return []
    for block in data.get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                text = (span.get("text") or "").strip()
                if text and span.get("size", 99) <= 1.2:
                    spans.append((span["bbox"][0], span["bbox"][1], text))
    if not spans:
        return []

    mid = page.rect.width / 2
    columns: list[list[str]] = [[], []]
    for x0, _y0, text in sorted(spans, key=lambda it: it[1]):
        columns[0 if x0 < mid else 1].append(text)
    return [text for column in columns for text in column]


def _tokens_from_fragments(fragments: list[str]) -> list[str]:
    """把碎片按「每三段一组」拼回去，返回**所有**拼得出的令牌

    跨列组合会拼出乱码，正则直接不认 —— 不需要额外判断列边界。
    返回复数而不是第一个：一份文件里可能有多组（被拼接、被重复导出），
    仲裁交给调用方，这里不做取舍。
    """
    out: list[str] = []
    for start in range(0, max(len(fragments) - SEG_TOTAL + 1, 0), SEG_TOTAL):
        token = _interleave(fragments[start:start + SEG_TOTAL])
        m = TOKEN_PATTERN.search(token)
        if m and m.group(0) not in out:
            out.append(m.group(0))
    return out


def extract_watermarks(pdf_bytes: bytes) -> list[str]:
    """从 PDF 里提取**全部**水印令牌（去重、按发现顺序）

    三个通道都扫：正文碎片（1pt 不可见文本）→ XMP → 文档目录自定义键。
    **/Info 的 Keywords / Subject 里没有水印**：那两处会显示在「文档属性」面板上，
    等于直接告诉别人去哪儿删。

    为什么要复数：一份文件被拼接、被两个实例各打过一次、或者只删掉了其中一处，
    都会留下多组令牌。只报第一组等于「谁先冒出来就信谁」，反而把拼接过这件事
    藏了起来 —— 仲裁（验签、比对、报冲突）交给调用方。
    """
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception:
        return []

    found: list[str] = []

    def add(token: str | None) -> None:
        if token and token not in found:
            found.append(token)

    try:
        # 1. 正文碎片
        for page in doc:
            for token in _tokens_from_fragments(_page_fragments(page)):
                add(token)

        # 2. XMP（完整令牌，可能有多条）
        try:
            xmp = doc.get_xml_metadata() or ""
        except Exception:  # noqa: BLE001
            xmp = ""
        for m in TOKEN_PATTERN.finditer(xmp):
            add(m.group(0))

        # 3. 目录自定义键（完整令牌）
        try:
            _kind, value = doc.xref_get_key(doc.pdf_catalog(), "OAWM")
            for m in TOKEN_PATTERN.finditer(value or ""):
                add(m.group(0))
        except Exception:  # noqa: BLE001
            pass
        return found
    finally:
        doc.close()


def extract_watermark(pdf_bytes: bytes) -> str | None:
    """只有一个水位时的简写：取第一组，找不到返回 None

    仲裁相关的场景（可能有多组）请用 extract_watermarks。
    """
    tokens = extract_watermarks(pdf_bytes)
    return tokens[0] if tokens else None
