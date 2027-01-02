"""Bark 推送服务

把「跟你有关系的事」推到手机上：自己的办件状态变了、有新通知公告、
有新的办件等自己审核。用户在自己账号里填一个 Bark 设备 key 就能收到。

这里只管 Bark 这一个渠道：`bark_keys` 查收件人、`push` 真正发送。
「这件事该走哪几个渠道」的路由在 notify_service，业务代码只跟那一层打交道。

**本模块任何函数都不许把异常抛出去** —— 推送是锦上添花，绝不能因为 Bark
挂了就让请假提交、公告发布这些主流程跟着失败。
"""

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from sqlalchemy.orm import Session

from ..config import settings
from ..models import User
# 长度上限和 clip 是所有渠道共用的口径，放在 utils 里（原先寄生在本模块，
# 导致 webpush 反向 import Bark）。这里再导出一次，是为了让
# `from .bark_service import clip / TITLE_LIMIT` 这类既有写法继续能用
from ..utils.notify_text import BODY_LIMIT, TITLE_LIMIT, clip  # noqa: F401

# Bark 单次请求最多推 100 个设备，超了要分批（全班几十人够用，防的是以后人多）
MAX_DEVICE_KEYS = 100
# 单次请求超时秒数。推送不值得让线程干等。
# 注意别调到 15 秒以上：前端 axios 的超时是 15 秒，测试推送会先被前端掐断，
# 用户看到的就成了「网络错误」而不是真实原因
TIMEOUT = 5
# 批量失败后逐条重发的总时间预算，防止一堆坏 key 把线程占死
FALLBACK_BUDGET = 20


@dataclass(frozen=True)
class BarkTarget:
    """一个 Bark 设备及其归属账号；auto_read 表示该账号选了推送成功即已读"""
    key: str
    student_no: str
    auto_read: bool = False


def bark_targets(
    db: Session,
    roles: list[str] | None = None,
    only_no: str | None = None,
    exclude_no: str | None = None,
) -> list[BarkTarget]:
    """查收件人的设备 key、归属账号和自动已读开关

    必须在请求处理过程中调用：返回值是纯数据，交给后台任务就能直接发，
    后台任务因此不需要数据库会话（响应发出后会话可能已经关了）。
    """
    if not settings.notify_bark_enabled:
        return []
    query = db.query(
        User.bark_key, User.student_no, User.bark_auto_read,
    ).filter(User.bark_key.isnot(None), User.bark_key != "")
    if roles:
        query = query.filter(User.role.in_(roles))
    if only_no:
        query = query.filter(User.student_no == only_no)
    if exclude_no:
        query = query.filter(User.student_no != exclude_no)
    return [
        BarkTarget(key=key, student_no=no, auto_read=bool(auto))
        for key, no, auto in query.all()
    ]


def bark_keys(
    db: Session,
    roles: list[str] | None = None,
    only_no: str | None = None,
    exclude_no: str | None = None,
) -> list[str]:
    """查收件人的设备 key（兼容旧调用方；新代码要用归属账号请用 bark_targets）"""
    return [
        target.key for target in bark_targets(
            db, roles=roles, only_no=only_no, exclude_no=exclude_no,
        )
    ]


def icon_url() -> str | None:
    """推送通知里的校徽地址；没配 public_base_url 时返回 None（推送就不带图标）

    只此一处定义，设置界面的预览和真正发出去的推送必须完全一致。
    ?v=1 是历史遗留：nginx 原本给 .png 打 1 年 immutable，靠它破缓存。现在 nginx 已对
    /logo.png 改成 no-cache，换校徽不用再动这个版本号；留着只是为了兼容老客户端
    已经按这个 URL 建好的缓存键。
    """
    base = settings.public_base_url.rstrip("/")
    return f"{base}/logo.png?v=1" if base else None


def push_results(
    keys: list[str], title: str, body: str,
    level: str = "active", page: str | None = None,
) -> dict[str, bool]:
    """真正把通知发出去，返回每个设备 key 是否发送成功；失败只打印日志，绝不抛出

    调用方是 Starlette 的后台任务，异常抛出去没人接，只会污染日志。
    推送失败对用户而言只是没收到通知，业务数据是对的，所以不用惊动任何人。

    批量失败时逐条重发。只要有一个人的 key 失效（比如他重装了 Bark），
    整批就可能全被拒 —— 那等于全班静默失联，所以宁可慢一点也要把好的挑出来。
    返回逐 key 结果，是为了「推送成功即标记已读」只标记真正成功的人。
    """
    unique = list(dict.fromkeys(key for key in keys if key))
    if not unique:
        return {}
    results: dict[str, bool] = {}
    try:
        for i in range(0, len(unique), MAX_DEVICE_KEYS):
            batch = unique[i : i + MAX_DEVICE_KEYS]
            if _send(batch, title, body, level, page):
                for key in batch:
                    results[key] = True
                continue
            # 批量失败时逐条重发，并带总时间预算，防止一堆坏 key 把线程占死
            deadline = time.monotonic() + FALLBACK_BUDGET
            timed_out = False
            for key in batch:
                if time.monotonic() > deadline:
                    if not timed_out:
                        print("[Bark] 逐条重发超时，放弃剩余设备", flush=True)
                        timed_out = True
                    results[key] = False
                    continue
                results[key] = _send([key], title, body, level, page)
    except Exception as exc:
        # 最外层兜底。Starlette 的后台任务**不会**吞异常：漏出去就是 uvicorn 打一整段
        # traceback，而且是在响应已经发完之后 —— 对用户毫无意义，只是污染日志。
        # _send 内部已经各自兜过一次，这里防的是循环和分批本身出意外。
        print(f"[Bark] 推送异常：{exc!r}", flush=True)
    return {key: bool(results.get(key, False)) for key in unique}


def push(
    keys: list[str], title: str, body: str,
    level: str = "active", page: str | None = None,
) -> bool:
    """发一批设备，返回是否全部成功（测试推送和旧调用方使用）"""
    unique = list(dict.fromkeys(key for key in keys if key))
    if not unique:
        return True
    results = push_results(unique, title, body, level, page)
    return all(results.get(key, False) for key in unique)


def _send(keys: list[str], title: str, body: str, level: str, page: str | None) -> bool:
    """发一批（不超过 MAX_DEVICE_KEYS 个）设备，返回是否成功"""
    payload = {
        "device_keys": keys,
        "title": title[:TITLE_LIMIT],
        "body": body[:BODY_LIMIT],
        # passive 只在通知中心 / active 正常提醒 / timeSensitive 穿透专注模式。
        # critical 需要苹果单独审批的权限，申请不到会静默失败，所以不用
        "level": level,
        # 分组名用**部署时配置的站名**，不要用代码里写死的 app_name。
        # app_name 是「班级信息管理系统」这种通用名；同一套镜像服务两个班时，
        # 两个班的推送会在 Bark 里落进同一个分组，看不出是谁发的。
        # site_name 为空时才回落到 app_name。
        "group": (settings.site_name.strip() or settings.app_name),
    }

    base = settings.public_base_url.rstrip("/")
    icon = icon_url()
    if base and icon:
        payload["icon"] = icon
        # 点通知跳到站内对应页面。路由是 hash 模式，所以是 /#/xxx
        payload["url"] = f"{base}/#{page}" if page else base

    try:
        # Request 构造时会解析 URL：配置里少写 https:// 会抛 ValueError。
        # 所以必须放在 try 里面，否则异常会穿到后台任务之外变成一堆 traceback
        request = urllib.request.Request(
            f"{settings.bark_server.rstrip('/')}/push",
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            text = response.read().decode("utf-8", errors="replace")
        # 光看 HTTP 状态不够：设备 key 不对时 Bark 会回 200 但把 code 放在正文里
        if json.loads(text).get("code") == 200:
            return True
        print(f"[Bark] 推送被拒绝：{text[:200]}", flush=True)
        return False
    except urllib.error.HTTPError as exc:
        # 失败原因在响应正文里（如 failed to get device token），
        # 只打 str(exc) 会丢掉它，线上就只剩「HTTP Error 400」这种没法查的日志
        detail = exc.read().decode("utf-8", errors="replace")[:200]
        print(f"[Bark] 推送被拒绝：HTTP {exc.code} {detail}", flush=True)
        return False
    except Exception as exc:
        # 网络不通、域名解析不了、超时、配置写错都会走到这里，一律只记一行
        print(f"[Bark] 推送失败：{exc!r}", flush=True)
        return False
