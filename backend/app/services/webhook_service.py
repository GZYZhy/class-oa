"""自定义 Webhook 通知渠道

用户填一个地址，我们把通知 POST 过去 —— 接企业微信/钉钉/飞书的群机器人、
自建的接收端都行。相比 Bark（要装 App）和浏览器推送（要订阅），它的好处是
不挑接收方；坏处是**这是全项目唯一一处让普通账号指挥服务器发起请求的地方**，
所以地址判定格外严（见 utils/url_guard）。

这里只管 webhook 这一个渠道：`webhook_targets` 查收件配置、`push` 真正发送。
「这件事该走哪几个渠道」的路由在 notify_service。

**本模块任何函数都不许把异常抛出去** —— 同 bark_service，对方服务器不回话
绝不能连累请假提交、公告发布这些主流程。

「防错配阻塞系统」靠三件事：单条请求 5 秒超时（DNS 解析不受它保护，所以还要
总预算兜底）、整轮 20 秒总预算、以及下面那个**不跟随重定向**的 opener。
"""

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from sqlalchemy.orm import Session

from ..config import settings
from ..models import Student, User
from ..utils.notify_text import BODY_LIMIT, TITLE_LIMIT, clip
from ..utils.url_guard import is_allowed_webhook_url

# 单条请求超时秒数。和 Bark 保持一致，别调到 15 秒以上：前端 axios 超时就是
# 15 秒，「发送测试」会先被前端掐断，用户看到的是「网络错误」而不是真实原因
TIMEOUT = 5
# 整轮的总时间预算。TIMEOUT 管不住 DNS 解析（那一步是 libc 在做，不看 socket
# 超时），一堆解析不出来的域名照样能把线程占很久
BUDGET = 20
# 单次通知最多发给几个 webhook 地址。用户表一共几十行，防的是以后人多或调用方出错
MAX_TARGETS = 100
# 模板长度上限。给足空间写嵌套结构，同时挡住「把整个文件塞进这个字段」
MAX_TEMPLATE_LEN = 4000
# 自定义请求头的限制：数量、单条长度、整体 JSON 长度，防止构造超大请求头
MAX_HEADERS = 20
MAX_HEADER_NAME_LEN = 64
MAX_HEADER_VALUE_LEN = 1024
MAX_HEADERS_TEXT_LEN = 8000
# 全局 webhook 是给每个收件人各发一次，上限比个人 webhook 宽一些
MAX_GLOBAL_TARGETS = 200

# 以下请求头由程序控制或属于逐跳头，用户自定义会破坏请求语义甚至有注入风险，直接禁止。
# proxy-* 另外按下面前缀再拦一层
_FORBIDDEN_HEADERS = frozenset({
    "host", "content-length", "content-type", "transfer-encoding",
    "connection", "keep-alive", "upgrade", "expect", "te", "trailer",
    "proxy-authorization", "proxy-authenticate", "proxy-connection",
})
# RFC 7230 token 字符集，排除冒号、空白和逗号等分隔符
_HEADER_NAME = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]+$")
# 值只允许可见 ASCII + 空格（不含控制字符与换行），避免 CRLF 注入和编码问题
_HEADER_VALUE = re.compile(r"^[\x20-\x7e]*$")

# 模板里认的占位符。**值全部由服务端生成，绝不接受用户模板传变量值**。
# 后五项是收件人档案里的信息，主要给全局 webhook 使用，个人 webhook 同样可用
PLACEHOLDER_KEYS = (
    "title", "content", "page", "time",
    "name", "student_no", "phone", "email", "qq",
)
_PLACEHOLDER = re.compile(r"\{\{(" + "|".join(PLACEHOLDER_KEYS) + r")\}\}")

# 没填模板时用的默认结构。挑这四个键是因为企微/钉钉/飞书/Slack 的群机器人
# 都能靠改键名对上（飞书 msg_type+content.text、钉钉 msgtype+text.content、
# Slack/Discord text），用户照着改比从零写容易
DEFAULT_TEMPLATE = {
    "title": "{{title}}",
    "content": "{{content}}",
    "page": "{{page}}",
    "time": "{{time}}",
}
# 给前端当 placeholder / 说明用，和上面必须同一份，别在两处各写一遍
DEFAULT_TEMPLATE_TEXT = json.dumps(DEFAULT_TEMPLATE, ensure_ascii=False, indent=2)

# 全局 webhook 的默认模板：除了通知本身，还把收件人的档案信息一起带上
DEFAULT_GLOBAL_TEMPLATE = {
    "title": "{{title}}",
    "content": "{{content}}",
    "page": "{{page}}",
    "time": "{{time}}",
    "student": {
        "name": "{{name}}",
        "student_no": "{{student_no}}",
        "phone": "{{phone}}",
        "email": "{{email}}",
        "qq": "{{qq}}",
    },
}
DEFAULT_GLOBAL_TEMPLATE_TEXT = json.dumps(DEFAULT_GLOBAL_TEMPLATE, ensure_ascii=False, indent=2)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """拒绝跟随任何重定向（3xx 直接当失败）

    这是**必须**的，不是洁癖。默认的 HTTPRedirectHandler 会真的跟过去 ——
    实测起一个回 302、Location 指向 169.254.169.254 的地址，urlopen 确实跟了
    过去并挂到超时。也就是说「只校验用户填的那个地址」根本挡不住 SSRF：
    攻击者让公网那台机器回一个 Location: http://169.254.169.254/... 就绕过了
    全部校验，而那个地址本身是合法的公网地址。

    redirect_request 返回 None，urllib 就会抛 HTTPError(3xx)，落进我们自己的
    错误分支，用户能看到「对方要跳转，出于安全没跟」这句人话。
    """

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


# 模块级私有 opener：**绝不能调 install_opener()**，那是全局的，
# 会把 bark_service 里的 urlopen 一起改掉（那边依赖默认行为）。
#
# ProxyHandler({}) 那个空 dict 是故意的：只要环境里有 http_proxy/https_proxy，
# 默认 handler 就会走代理，而**代理负责解析域名** —— 我们在 url_guard 里
# 校验的那个 IP 和实际连过去的完全不是一回事，DNS 校验形同虚设。
# 代价：部署如果必须靠代理才能出网，webhook 渠道会不通（Bark 也同理不受影响，
# 因为它走的是各自独立的 opener）。
_OPENER = urllib.request.build_opener(_NoRedirect, urllib.request.ProxyHandler({}))


def parse_headers(text: str) -> dict[str, str]:
    """解析并校验用户填写的自定义请求头（JSON 对象）

    安全约束：键必须是合法 HTTP 头名称，值只能是可见 ASCII（不含 CR/LF/控制字符），
    禁止 Host / Content-Length / Transfer-Encoding / Connection 等由程序控制的头，
    限制条目数、单条长度和总长度。校验失败抛 ValueError（中文原因可直接展示）。
    """
    raw = (text or "").strip()
    if not raw:
        return {}
    if len(raw) > MAX_HEADERS_TEXT_LEN:
        raise ValueError(f"请求头内容太长了，请控制在 {MAX_HEADERS_TEXT_LEN} 个字符以内")
    if raw.startswith("["):
        raise ValueError("请求头必须是一个 JSON 对象（用一对花括号包起来）")
    try:
        parsed = json.loads(raw)
    except ValueError as exc:
        raise ValueError(f"请求头不是合法的 JSON：{exc}")
    if not isinstance(parsed, dict):
        raise ValueError("请求头必须是一个 JSON 对象（用一对花括号包起来）")
    if len(parsed) > MAX_HEADERS:
        raise ValueError(f"请求头最多只能填 {MAX_HEADERS} 项")

    result: dict[str, str] = {}
    seen: set[str] = set()
    for raw_name, raw_value in parsed.items():
        if not isinstance(raw_name, str) or not isinstance(raw_value, str):
            raise ValueError("请求头必须是 JSON 对象，且每个键和值都必须是字符串")
        name = raw_name.strip()
        value = raw_value.strip()
        if not name:
            raise ValueError("请求头名称不能为空")
        if len(name) > MAX_HEADER_NAME_LEN:
            raise ValueError(f"请求头名称太长了：{name[:20]}…")
        if not _HEADER_NAME.match(name):
            raise ValueError(f"请求头名称格式不正确：{name}")
        lower = name.lower()
        if lower in _FORBIDDEN_HEADERS or lower.startswith("proxy-"):
            raise ValueError(f"请求头 {name} 由系统控制，不能自定义")
        if lower in seen:
            raise ValueError(f"请求头重复（名称不区分大小写）：{name}")
        if len(value) > MAX_HEADER_VALUE_LEN:
            raise ValueError(f"请求头 {name} 的值太长了，请控制在 {MAX_HEADER_VALUE_LEN} 个字符以内")
        if not _HEADER_VALUE.match(value):
            raise ValueError(f"请求头 {name} 的值包含不允许的字符（只支持可见 ASCII 字符）")
        seen.add(lower)
        result[name] = value
    return result


def check_headers(text: str) -> str | None:
    """校验请求头 JSON；返回错误原因，None 表示合法。空串合法（= 不带额外请求头）"""
    try:
        parse_headers(text)
    except ValueError as exc:
        return str(exc)
    return None


def profile_context(
    student_no: str, name: str = "", phone: str = "", email: str = "", qq: str = "",
) -> dict[str, str]:
    """收件人档案占位符的取值；所有值都由服务端从库里读出并经 clip 清洗"""
    return {
        "name": clip(name or "", 50),
        "student_no": clip(student_no or "", 50),
        "phone": clip(phone or "", 50),
        "email": clip(email or "", 100),
        "qq": clip(qq or "", 30),
    }


def webhook_targets(
    db: Session,
    roles: list[str] | None = None,
    only_no: str | None = None,
    exclude_no: str | None = None,
) -> list[dict]:
    """查收件配置

    必须在请求处理过程中调用：返回的是纯数据（字符串 + 已解析的 dict），
    交给后台任务就能直接发，后台任务因此不需要数据库会话。

    模板在这里就解析成 dict 存进返回值，不留到发送时再解析 —— 那一层是后台任务，
    JSON 出错只能打日志，而保存接口（PUT）那边已经用 check_template() 拦过一次了。

    roles 为空表示不限角色；only_no 只发给某一个人（如办件的申请人）；
    exclude_no 用来把操作人自己排除掉。

    两个条件都要满足才发：**开关开着，且填了地址**。
    单独看开关会漏掉「开着但没地址」的空发；单独看地址会让用户没法在不丢掉
    地址和模板的情况下先停一阵子 —— 那正是加这个开关的原因。
    """
    if not settings.notify_webhook_enabled:
        return []
    query = (
        db.query(
            User.student_no, User.webhook_url, User.webhook_template,
            User.webhook_headers, User.webhook_auto_read, User.display_name,
            Student.name, Student.phone, Student.email, Student.qq,
        )
        .outerjoin(Student, Student.student_no == User.student_no)
        .filter(
            User.webhook_enabled.is_(True),
            User.webhook_url.isnot(None), User.webhook_url != "",
        )
    )
    if roles:
        query = query.filter(User.role.in_(roles))
    if only_no:
        query = query.filter(User.student_no == only_no)
    if exclude_no:
        query = query.filter(User.student_no != exclude_no)

    targets = []
    for (student_no, url, template, headers_text, auto_read, display_name,
         name, phone, email, qq) in query.all():
        try:
            headers = parse_headers(headers_text or "")
        except ValueError:
            # 保存时已校验；这里只兜底手动改库等异常情况，不让整条渠道失效
            headers = {}
        targets.append({
            "url": (url or "").strip(),
            "template": parse_template(template),
            "headers": headers,
            "context": profile_context(
                student_no, name or display_name or "", phone, email, qq
            ),
            # 用于把发送结果按人对应回「推送成功即标记已读」
            "student_no": student_no,
            "auto_read": bool(auto_read),
        })
    if len(targets) > MAX_TARGETS:
        print(
            f"[Webhook] 收件人多于 {MAX_TARGETS} 个，只发前 {MAX_TARGETS} 个"
            f"（共 {len(targets)} 个）",
            flush=True,
        )
    return targets[:MAX_TARGETS]


def global_webhook_targets(db: Session, inbox: list[str]) -> list[dict]:
    """给这次站内信的每个收件人生成全局 webhook 目标

    域外账号（is_external=True）没有学生档案，按需求不请求全局 webhook；
    其余收件人每人一条目标，模板占位符里的姓名/学号/手机号/邮箱/QQ 都取自学生表。
    全局 Webhook 由管理员配置：不受个人 Webhook 全局开关和域名白名单限制，
    仍要经过 HTTPS / 公网 IP 校验；未配置地址或没有非域外收件人时返回空列表。
    """
    url = (settings.notify_global_webhook_url or "").strip()
    if not url:
        return []
    numbers = list(dict.fromkeys(no for no in (inbox or []) if no))
    if not numbers:
        return []
    template = _parse_template(settings.notify_global_webhook_template, DEFAULT_GLOBAL_TEMPLATE)
    try:
        headers = parse_headers(settings.notify_global_webhook_headers or "")
    except ValueError:
        # 保存时已校验；手动改库等异常情况回落到不带额外请求头
        headers = {}
    rows = (
        db.query(
            User.student_no, User.display_name, User.is_external,
            Student.name, Student.phone, Student.email, Student.qq,
        )
        .outerjoin(Student, Student.student_no == User.student_no)
        .filter(User.student_no.in_(numbers))
        .all()
    )
    by_no = {row[0]: row for row in rows}
    targets: list[dict] = []
    for no in numbers:
        row = by_no.get(no)
        if row is None or bool(row[2]):
            continue
        _, display_name, _, name, phone, email, qq = row
        targets.append({
            "url": url,
            "template": template,
            "headers": headers,
            "context": profile_context(no, name or display_name or "", phone, email, qq),
            # 全局 Webhook 由管理员配置，发送时跳过域名白名单（公网 IP 校验仍执行）
            "skip_domain_whitelist": True,
        })
    if len(targets) > MAX_GLOBAL_TARGETS:
        print(
            f"[Webhook] 全局 Webhook 收件人多于 {MAX_GLOBAL_TARGETS} 个，只发前 "
            f"{MAX_GLOBAL_TARGETS} 个（共 {len(targets)} 个）",
            flush=True,
        )
    return targets[:MAX_GLOBAL_TARGETS]


def _result_key(target: dict, index: int) -> str:
    """结果字典的键：优先用收件人学号，测试或临时目标退回下标"""
    return str(target.get("student_no") or index)


def push_results(
    targets: list[dict], title: str, body: str,
    level: str = "active", page: str | None = None,
) -> dict[str, bool]:
    """逐个地址发送并返回 {键: 是否成功}，给「推送成功即标记已读」用

    level 收下但不用：webhook 渠道的口径是「所有通知都发」，不分等级。
    单条成功判据是对方返回 HTTP 200（不是任意 2xx）。
    """
    keys = [_result_key(target, index) for index, target in enumerate(targets)]
    results = {key: False for key in keys}
    if not targets:
        return results
    try:
        deadline = time.monotonic() + BUDGET
        for index, target in enumerate(targets):
            if time.monotonic() > deadline:
                # 不静默截断：剩几个没发到要留在日志里，否则「有人没收到」无从查起
                print(
                    f"[Webhook] 超出 {BUDGET} 秒预算，剩余 {len(targets) - index} 个地址未发送",
                    flush=True,
                )
                break
            results[keys[index]] = _send(target, title, body, page)
    except Exception as exc:
        # 最外层兜底：后台任务的异常没人接，会变成响应发完之后的一整段 traceback
        print(f"[Webhook] 发送异常：{exc!r}", flush=True)
    return results


def push(
    targets: list[dict], title: str, body: str,
    level: str = "active", page: str | None = None,
) -> bool:
    """把通知 POST 给每个地址；失败只打印一行日志，绝不抛出

    调用方是 Starlette 的后台任务，异常抛出去没人接，只会污染日志。
    返回值只给「发送测试」用 —— 那个场景用户正等着看结果。
    """
    if not targets:
        return True
    return all(push_results(targets, title, body, level, page).values())


def _send(target: dict, title: str, body: str, page: str | None) -> bool:
    """发给一个地址，返回是否成功

    **发送前再判一次地址**（不是只在保存时判）：域名今天解析到公网、明天可能
    解析到内网（对方自己改的，或者被劫持）。只在保存时校验等于把信任永久固化。
    """
    url = target["url"]
    host = _host_of(url)

    # 全局 Webhook 不受域名白名单限制；个人 Webhook 仍按管理员配置的白名单校验。
    # 两种情况都会在 is_allowed_webhook_url 里继续做 HTTPS + 公网 IP 校验
    domains = "" if target.get("skip_domain_whitelist") else settings.notify_webhook_domains
    allowed, reason = is_allowed_webhook_url(url, domains=domains)
    if not allowed:
        print(f"[Webhook] 跳过 {host}：{reason}", flush=True)
        return False

    payload = _render(
        target["template"],
        _context(title, body, page, target.get("context")),
    )
    headers = {"Content-Type": "application/json; charset=utf-8"}
    headers.update(target.get("headers") or {})
    try:
        request = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with _OPENER.open(request, timeout=TIMEOUT) as response:
            code = response.status
            # 成功就到此为止，**不读响应体** —— 对方可能回一个几百兆的东西，
            # 而我们对它的内容没有任何用处
        # 需求约定：只有 HTTP 200 才算推送成功（201/204 等不算，避免误标已读）
        if code == 200:
            return True
        print(f"[Webhook] {host} 返回 HTTP {code}", flush=True)
        return False
    except urllib.error.HTTPError as exc:
        # 3xx 走这里（redirect_request 返回 None 时 urllib 抛 HTTPError）。
        # 必须和 4xx/5xx 分开说：用户看到「404」会去改地址，而真实原因是
        # 「对方要求跳转、我们出于安全没跟」，改地址是白费功夫
        if 300 <= exc.code < 400:
            print(
                f"[Webhook] {host} 要求跳转到别处（HTTP {exc.code}），"
                f"出于安全没有跟随。请直接填跳转后的最终地址",
                flush=True,
            )
        else:
            # 失败原因一般在响应正文里。只打状态码，线上就只剩「HTTP 400」这种没法查的日志
            detail = exc.read(200).decode("utf-8", errors="replace")
            print(f"[Webhook] {host} 返回 HTTP {exc.code}：{detail}", flush=True)
        return False
    except Exception as exc:
        # 连不上、解析不了、超时、对方回了非法响应都会走到这里，一律只记一行
        print(f"[Webhook] 发送到 {host} 失败：{exc!r}", flush=True)
        return False


def _host_of(url: str) -> str:
    """只取主机名用于日志

    **永远不打完整 URL**：webhook 地址里通常内嵌着密钥
    （飞书/钉钉/Server 酱的地址就是 /open-apis/bot/v2/hook/<一串 uuid>），
    打全等于把全班每一条密钥写进日志，而日志的可见范围比数据库宽得多。
    """
    try:
        return urllib.parse.urlsplit(url).hostname or "?"
    except ValueError:
        return "?"


def _context(
    title: str, body: str, page: str | None, extra: dict[str, str] | None = None,
) -> dict[str, str]:
    """模板占位符的取值。**全部由服务端生成，用户模板只能引用、不能定义**"""
    base = settings.public_base_url.rstrip("/")
    ctx = {
        "title": clip(title, TITLE_LIMIT),
        "content": clip(body, BODY_LIMIT),
        # 没配 public_base_url 时给空串而不是相对路径：相对路径在别人的服务器上
        # 毫无意义，给空串至少能让「用 if 判空」的模板自己处理
        "page": f"{base}/#{page}" if base and page else base,
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "name": "",
        "student_no": "",
        "phone": "",
        "email": "",
        "qq": "",
    }
    for key in ("name", "student_no", "phone", "email", "qq"):
        if extra and extra.get(key):
            ctx[key] = clip(str(extra.get(key)), 100)
    return ctx


def _render(node, ctx: dict[str, str]):
    """递归替换模板里的占位符

    为什么是「解析成 JSON 之后在结构上替换」，而不是对原文做 str.replace：

    1. **str.replace 会二次替换**。先替换 {{title}}，如果这次进来的标题里恰好
       含 {{page}}（学生请假事由里完全可能写这个），下一轮替换会把它再展开一次 ——
       值被当成了模板。
    2. **它能注入 JSON 结构**。对原文替换时，标题里塞一段
       `"}}, "msgtype":"markdown", "content":{"text":"`  就能改变整个 payload 的
       结构 —— 甲填的请假事由会改写乙收到的 webhook 内容。

    re.sub 只扫一遍输入、不重扫替换进去的文本，且替换只发生在**字符串值**里，
    键名/数字/布尔一律不动，所以产出必然是合法 JSON，值也越不出字符串的边界。
    """
    if isinstance(node, str):
        return _PLACEHOLDER.sub(lambda m: ctx[m.group(1)], node)
    if isinstance(node, dict):
        return {key: _render(value, ctx) for key, value in node.items()}
    if isinstance(node, list):
        return [_render(value, ctx) for value in node]
    return node


def _parse_template(text: str, default: dict) -> dict:
    raw = (text or "").strip()
    if not raw:
        return dict(default)
    try:
        parsed = json.loads(raw)
    except ValueError:
        return dict(default)
    return parsed if isinstance(parsed, dict) else dict(default)


def parse_template(text: str) -> dict:
    """把库里存的模板串解析成对象；空值或坏值一律回落到默认模板

    正常不该走到回落分支：保存接口用 check_template() 挡过一次。这里是给
    「手动改库」「以后接口改坏了」留的兜底 —— 宁可发默认结构，也不要因为
    一个字段把整条渠道弄失效。
    """
    return _parse_template(text, DEFAULT_TEMPLATE)


def check_template(text: str) -> str | None:
    """校验用户填的模板；返回错误原因，None 表示合法。空串合法（= 用默认模板）

    保存时就渲染一遍样例数据，是为了把「配错」暴露在**保存那一刻**：
    模板是自由文本，写错一个引号的话，等到某天真有通知时才在后台任务里报错，
    用户完全看不到反馈，只会觉得「我的 webhook 装了但从来没响过」。
    """
    raw = (text or "").strip()
    if not raw:
        return None
    if len(raw) > MAX_TEMPLATE_LEN:
        return f"模板太长了，请控制在 {MAX_TEMPLATE_LEN} 个字符以内"
    try:
        parsed = json.loads(raw)
    except ValueError as exc:
        return f"模板不是合法的 JSON：{exc}"
    if not isinstance(parsed, dict):
        # 必须是对象：数组/裸字符串做 payload 的平台几乎没有，
        # 而且顶层是对象才能让用户自己加 msgtype 这类平级字段
        return "模板必须是一个 JSON 对象（用一对花括号包起来）"
    try:
        sample = _context(
            "测试标题", "测试内容", "/",
            {
                "name": "测试学生", "student_no": "2024000001",
                "phone": "13800138000", "email": "student@example.com",
                "qq": "10001",
            },
        )
        json.dumps(_render(parsed, sample), ensure_ascii=False)
    except Exception as exc:
        return f"模板渲染失败：{exc!r}"
    return None
