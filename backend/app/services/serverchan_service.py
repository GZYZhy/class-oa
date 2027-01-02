"""Server酱（Turbo）推送渠道

用户在 Server酱控制台微信扫码登录后复制 SendKey，填到「通知设置」里即可收到微信推送。
Server酱 Turbo 的发送接口是 `https://sctapi.ftqq.com/<SendKey>.send`，
POST 表单字段为 title 和 desp；返回 JSON 的 code 为 0 表示成功。

和 Bark / PushPlus 一样：填了 SendKey 就是开启，管理员另有全局开关。
**本模块任何函数都不许把异常抛出去**。
"""

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from sqlalchemy.orm import Session

from ..config import settings
from ..models import User
from ..utils.notify_text import clip

API_BASE = "https://sctapi.ftqq.com"
TIMEOUT = 5
BUDGET = 20
MAX_TARGETS = 100
# Server酱 Turbo 的标题最长 32 个字符
TITLE_LIMIT = 32
MAX_CONTENT_LEN = 4000


@dataclass(frozen=True)
class ServerchanTarget:
    """一个 Server酱 SendKey 及其归属账号；auto_read 表示推送成功即标记已读"""
    key: str
    student_no: str
    auto_read: bool = False


def serverchan_targets(
    db: Session,
    roles: list[str] | None = None,
    only_no: str | None = None,
    exclude_no: str | None = None,
) -> list[ServerchanTarget]:
    """查收件人的 Server酱目标（SendKey、学号、自动已读开关）；全局开关关闭时返回空"""
    if not settings.notify_serverchan_enabled:
        return []
    query = db.query(
        User.serverchan_key, User.student_no, User.serverchan_auto_read,
    ).filter(User.serverchan_key.isnot(None), User.serverchan_key != "")
    if roles:
        query = query.filter(User.role.in_(roles))
    if only_no:
        query = query.filter(User.student_no == only_no)
    if exclude_no:
        query = query.filter(User.student_no != exclude_no)

    targets = [
        ServerchanTarget(key=str(key).strip(), student_no=no, auto_read=bool(auto))
        for key, no, auto in query.all()
        if key and str(key).strip()
    ]
    if len(targets) > MAX_TARGETS:
        print(
            f"[ServerChan] 收件人多于 {MAX_TARGETS} 个，只发前 {MAX_TARGETS} 个"
            f"（共 {len(targets)} 个）",
            flush=True,
        )
    return targets[:MAX_TARGETS]


def serverchan_keys(
    db: Session,
    roles: list[str] | None = None,
    only_no: str | None = None,
    exclude_no: str | None = None,
) -> list[str]:
    """兼容旧调用方：只取 SendKey 列表"""
    return [
        target.key for target in serverchan_targets(
            db, roles=roles, only_no=only_no, exclude_no=exclude_no,
        )
    ]


def _content(body: str, page: str | None) -> str:
    text = (body or "").strip()
    base = settings.public_base_url.rstrip("/")
    if base:
        link = f"{base}/#{page}" if page else base
        if link:
            text = f"{text}\n\n[查看详情]({link})" if text else f"[查看详情]({link})"
    return text[:MAX_CONTENT_LEN]


def _send(key: str, title: str, body: str, page: str | None) -> bool:
    """发一条 Server酱消息；日志里绝不打印含 SendKey 的地址"""
    url = f"{API_BASE}/{urllib.parse.quote(key, safe='')}.send"
    # clip 超长时会在末尾加省略号，这里保证算上省略号也不超过 32 个字符
    title_text = clip(title, TITLE_LIMIT)
    if len(title_text) > TITLE_LIMIT:
        title_text = title_text[:TITLE_LIMIT - 1] + "…"
    data = urllib.parse.urlencode({
        "title": title_text,
        "desp": _content(body, page),
    }).encode("utf-8")
    try:
        request = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded; charset=utf-8"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            text = response.read().decode("utf-8", errors="replace")
        parsed = json.loads(text)
        if int(parsed.get("code", -1)) == 0:
            return True
        message = str(parsed.get("message") or parsed.get("msg") or text[:200])
        print(f"[ServerChan] 推送被拒绝：{message[:200]}", flush=True)
        return False
    except urllib.error.HTTPError as exc:
        detail = exc.read(200).decode("utf-8", errors="replace")
        print(f"[ServerChan] 推送被拒绝：HTTP {exc.code} {detail}", flush=True)
        return False
    except Exception as exc:
        # 异常对象可能包含请求 URL（里面有 SendKey），所以只打印异常类型
        print(f"[ServerChan] 推送失败：{type(exc).__name__}", flush=True)
        return False


def push_results(
    keys: list[str], title: str, body: str,
    level: str = "active", page: str | None = None,
) -> dict[str, bool]:
    """逐 SendKey 发送并返回 {SendKey: 是否成功}，给「推送成功即标记已读」用"""
    unique = list(dict.fromkeys(key for key in keys if key))
    results = {key: False for key in unique}
    if not unique:
        return results
    try:
        deadline = time.monotonic() + BUDGET
        for index, key in enumerate(unique):
            if time.monotonic() > deadline:
                print(
                    f"[ServerChan] 超出 {BUDGET} 秒预算，剩余 {len(unique) - index} 个未发送",
                    flush=True,
                )
                break
            results[key] = _send(key, title, body, page)
    except Exception as exc:
        print(f"[ServerChan] 发送异常：{type(exc).__name__}", flush=True)
    return results


def push(
    keys: list[str], title: str, body: str,
    level: str = "active", page: str | None = None,
) -> bool:
    """给所有 SendKey 各发一条；返回是否全部成功。level 收下不用，保持渠道签名一致"""
    if not keys:
        return True
    return all(push_results(keys, title, body, level, page).values())
