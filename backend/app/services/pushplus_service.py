"""PushPlus 推送渠道

用户在 PushPlus 官网微信扫码登录后复制 token，填到「通知设置」里即可收到微信推送。
和 Bark 一样属于「填了凭据就是开启」的渠道，没有额外的个人开关；
管理员可以在「运行维护 → 消息通知」里通过全局开关临时暂停整个渠道。

**本模块任何函数都不许把异常抛出去** —— 推送失败绝不能连累业务主流程。
"""

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from sqlalchemy.orm import Session

from ..config import settings
from ..models import User
from ..utils.notify_text import BODY_LIMIT, TITLE_LIMIT, clip

API_URL = "https://www.pushplus.plus/send"
TIMEOUT = 5
BUDGET = 20
MAX_TARGETS = 100
# PushPlus 正文可以比通知栏长一些，给足展示空间，同时避免把超大内容塞过去
MAX_CONTENT_LEN = 2000


@dataclass(frozen=True)
class PushplusTarget:
    """一个 PushPlus token 及其归属账号；auto_read 表示推送成功即标记已读"""
    token: str
    student_no: str
    auto_read: bool = False


def pushplus_targets(
    db: Session,
    roles: list[str] | None = None,
    only_no: str | None = None,
    exclude_no: str | None = None,
) -> list[PushplusTarget]:
    """查收件人的 PushPlus 目标（token、学号、自动已读开关）；全局开关关闭时返回空"""
    if not settings.notify_pushplus_enabled:
        return []
    query = db.query(
        User.pushplus_token, User.student_no, User.pushplus_auto_read,
    ).filter(User.pushplus_token.isnot(None), User.pushplus_token != "")
    if roles:
        query = query.filter(User.role.in_(roles))
    if only_no:
        query = query.filter(User.student_no == only_no)
    if exclude_no:
        query = query.filter(User.student_no != exclude_no)

    targets = [
        PushplusTarget(token=str(token).strip(), student_no=no, auto_read=bool(auto))
        for token, no, auto in query.all()
        if token and str(token).strip()
    ]
    if len(targets) > MAX_TARGETS:
        print(
            f"[PushPlus] 收件人多于 {MAX_TARGETS} 个，只发前 {MAX_TARGETS} 个"
            f"（共 {len(targets)} 个）",
            flush=True,
        )
    return targets[:MAX_TARGETS]


def pushplus_keys(
    db: Session,
    roles: list[str] | None = None,
    only_no: str | None = None,
    exclude_no: str | None = None,
) -> list[str]:
    """兼容旧调用方：只取 token 列表"""
    return [
        target.token for target in pushplus_targets(
            db, roles=roles, only_no=only_no, exclude_no=exclude_no,
        )
    ]


def _content(body: str, page: str | None) -> str:
    text = (body or "").strip()
    base = settings.public_base_url.rstrip("/")
    if base:
        link = f"{base}/#{page}" if page else base
        if link:
            text = f"{text}\n\n查看详情：{link}" if text else f"查看详情：{link}"
    return text[:MAX_CONTENT_LEN]


def _send(token: str, title: str, body: str, page: str | None) -> bool:
    """发一条 PushPlus 消息；只打印不含 token 的失败日志"""
    payload = {
        "token": token,
        "title": clip(title, TITLE_LIMIT),
        "content": _content(body, page),
        "template": "txt",
    }
    try:
        request = urllib.request.Request(
            API_URL,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            text = response.read().decode("utf-8", errors="replace")
        parsed = json.loads(text)
        if int(parsed.get("code", -1)) == 200:
            return True
        message = str(parsed.get("msg") or parsed.get("message") or text[:200])
        print(f"[PushPlus] 推送被拒绝：{message[:200]}", flush=True)
        return False
    except urllib.error.HTTPError as exc:
        detail = exc.read(200).decode("utf-8", errors="replace")
        print(f"[PushPlus] 推送被拒绝：HTTP {exc.code} {detail}", flush=True)
        return False
    except Exception as exc:
        print(f"[PushPlus] 推送失败：{type(exc).__name__}", flush=True)
        return False


def push_results(
    tokens: list[str], title: str, body: str,
    level: str = "active", page: str | None = None,
) -> dict[str, bool]:
    """逐 token 发送并返回 {token: 是否成功}，给「推送成功即标记已读」用"""
    unique = list(dict.fromkeys(token for token in tokens if token))
    results = {token: False for token in unique}
    if not unique:
        return results
    try:
        deadline = time.monotonic() + BUDGET
        for index, token in enumerate(unique):
            if time.monotonic() > deadline:
                print(
                    f"[PushPlus] 超出 {BUDGET} 秒预算，剩余 {len(unique) - index} 个未发送",
                    flush=True,
                )
                break
            results[token] = _send(token, title, body, page)
    except Exception as exc:
        print(f"[PushPlus] 发送异常：{type(exc).__name__}", flush=True)
    return results


def push(
    tokens: list[str], title: str, body: str,
    level: str = "active", page: str | None = None,
) -> bool:
    """给所有 token 各发一条；返回是否全部成功。level 收下不用，保持渠道签名一致"""
    if not tokens:
        return True
    return all(push_results(tokens, title, body, level, page).values())
