"""访问令牌的调用限流（进程内）

**为什么要限**：令牌天然是给脚本、定时任务、MCP 这类东西用的。Cookie 那条路被
「人点鼠标的速度」天然限住了，令牌没有这个约束 —— 一个写错的循环、一个失控的
定时任务就能把接口打满，而本站是 SQLite + 小机器，全班会跟着一起变慢。

两个维度：**有效令牌**按令牌 id 计数；**来源 IP**按所有带本站令牌格式的请求计数，
不管令牌是否有效、最终返回 401/403 还是 200（无效令牌刷 401 也占 IP 额度）。
同一出口 IP 下可能有好几把正常令牌，IP 额度是它们共用的。

用内存字典，和登录失败计数（login_guard）同一套理由：量级很小、重启清空无所谓、
窗口过了自己就失效。

字典**只增不删**，所以条目数不是按「生效中的令牌」封顶的，而是按「累计创建过的
令牌」—— 一次没再被用过的令牌，它的条目会一直留着。这是有意为之：每个条目只有
几十字节，而令牌创建一个要输一次密码、每个账号还限 10 个生效中，一个班的全部
历史令牌加起来也就几十上百条，为它写清理逻辑不划算。
（令牌行不会被物理删除，所以 id 不会复用，也就不存在「旧计数算到新令牌头上」。）
"""

from datetime import datetime, timedelta

# 每分钟允许多少次。2 次/秒是给「一次拉一批数据」留的余量：
# 正常脚本远到不了，而失控的死循环会被立刻挡住。
# 实际生效值从 runtime_settings 读（后台「运维 → 登录安全」可改），这里是兜底默认
MAX_PER_MINUTE = 120

_WINDOW = timedelta(minutes=1)

# 同一个 IP 每分钟所有令牌合计的上限。按令牌计数挡不住「一台机器开很多把，
# 或者这把被限了就换一把接着刷」—— 所以两个维度都记
MAX_PER_IP_MINUTE = 300

# 结构：{ token_id: {"count": n, "window_start": datetime} }
_hits: dict[int, dict] = {}
# 结构同上，键是来源 IP
_ip_hits: dict[str, dict] = {}


def _ip_limit() -> int:
    """同一 IP 每分钟的上限。读不到就退回常量"""
    try:
        from . import runtime_config

        return int(runtime_config.get("pat_ip_rate_limit"))
    except (ImportError, TypeError, ValueError):
        return MAX_PER_IP_MINUTE


def _bump(store: dict, key, limit: int, now: datetime) -> int | None:
    """固定窗口计数：没超限返回 None，超了返回还要等多少秒

    两个维度共用这一段 —— 窗口语义必须一致，否则「令牌这分钟满了、IP 那分钟还空」
    这种边界会算不清。
    """
    if limit <= 0:
        return None
    rec = store.get(key)
    if rec is None or (now - rec["window_start"]) >= _WINDOW:
        store[key] = {"count": 1, "window_start": now}
        return None
    rec["count"] += 1
    if rec["count"] > limit:
        return max(1, int((rec["window_start"] + _WINDOW - now).total_seconds()))
    return None


def _limit() -> int:
    """当前生效的上限。读不到就退回常量（配置被改坏也不该把令牌全锁死）"""
    try:
        from . import runtime_config

        return int(runtime_config.get("pat_rate_limit"))
    except (ImportError, TypeError, ValueError):
        return MAX_PER_MINUTE


def hit_ip(ip: str | None) -> int | None:
    """记一次来源 IP 的令牌接口调用（不论令牌是否有效、最终响应什么状态）。

    没超限返回 None；超限返回还要等多少秒。无效/过期/被吊销令牌的 401 也记进来，
    防止同一 IP 靠刷坏令牌绕过额度。固定窗口实现，代价是边界上可能短时到 2 倍。
    """
    if not ip:
        return None
    return _bump(_ip_hits, ip, _ip_limit(), datetime.now())


def hit_token(token_id: int) -> int | None:
    """记一次有效令牌的调用，返回还需等待秒数；没超限返回 None。"""
    return _bump(_hits, token_id, _limit(), datetime.now())


def hit(token_id: int, ip: str | None = None) -> int | None:
    """同时记令牌与 IP 两个维度（兼容旧调用方；鉴权路径分别调用上面两个函数）。"""
    wait_ip = hit_ip(ip)
    wait_token = hit_token(token_id)
    if wait_ip and wait_token:
        return max(wait_ip, wait_token)
    return wait_ip or wait_token


def snapshot() -> dict:
    """当前这一分钟内的限流占用（给后台看的只读快照）

    **这不是封禁**：令牌限速是 60 秒的固定窗口，过窗自动恢复，没有"解除"这个动作。
    所以它不进 ip_bans 表、也不许按「封禁」的口径来解释 —— 后台把它和封禁分开显示。
    """
    now = datetime.now()

    def dump(store: dict, limit: int) -> list[dict]:
        rows = []
        for key, rec in store.items():
            left = int((rec["window_start"] + _WINDOW - now).total_seconds())
            if left <= 0:
                continue
            rows.append({
                "key": str(key),
                "count": rec["count"],
                "limit": limit,
                "reset_in": max(1, left),
            })
        rows.sort(key=lambda row: (-row["count"], row["key"]))
        return rows[:20]

    return {
        "token_limit": _limit(),
        "ip_limit": _ip_limit(),
        "window_seconds": int(_WINDOW.total_seconds()),
        "tokens": dump(_hits, _limit()),
        "ips": dump(_ip_hits, _ip_limit()),
    }


def reset() -> None:
    """清空限流计数（管理员手动清零；窗口本身很短，一般用不着）"""
    _hits.clear()
    _ip_hits.clear()
