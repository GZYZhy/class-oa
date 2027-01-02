"""WebDAV 请求限流（进程内）

WebDAV 客户端一次挂载或同步会发出大量请求，必须单独限流；和脚本用的 PAT 限流分开
计数、分开开关，避免互抢额度。两个维度：
- 每把访问令牌（通开密码按账号）每分钟上限；
- 同一来源 IP 每分钟上限，统计所有 DAV 请求（含未带凭据、凭据无效、401/403/429）。

开关和上限都放在运维配置里，改完立即生效。这里不做 IP 封禁 —— 全局黑名单和临时封禁
由调用方通过 get_active_ban 单独检查，关闭限流也仍然生效。
"""

from datetime import datetime, timedelta

from ..config import settings

MAX_PER_MINUTE = 600
MAX_PER_IP_MINUTE = 3000
_WINDOW = timedelta(minutes=1)

# 结构：{ 主键: {"count": n, "window_start": datetime} }
_principal_hits: dict[object, dict] = {}
_ip_hits: dict[str, dict] = {}


def enabled() -> bool:
    return bool(getattr(settings, "dav_rate_limit_enabled", True))


def _limit(name: str, fallback: int) -> int:
    try:
        return int(getattr(settings, name, fallback))
    except (TypeError, ValueError):
        return fallback


def _bump(store: dict, key: object, limit: int, now: datetime) -> int | None:
    if limit <= 0:
        return None
    record = store.get(key)
    if record is None or (now - record["window_start"]) >= _WINDOW:
        store[key] = {"count": 1, "window_start": now}
        return None
    record["count"] += 1
    if record["count"] > limit:
        return max(1, int((record["window_start"] + _WINDOW - now).total_seconds()))
    return None


def hit_principal(key: object) -> int | None:
    """记一次已通过凭据校验的 DAV 请求；超限返回还需等待秒数。"""
    if not enabled():
        return None
    return _bump(
        _principal_hits, key,
        _limit("dav_rate_limit", MAX_PER_MINUTE), datetime.now(),
    )


def hit_ip(ip: str | None) -> int | None:
    """记一次来源 IP 的 DAV 请求（无论凭据是否有效）；超限返回等待秒数。"""
    if not enabled() or not ip:
        return None
    return _bump(
        _ip_hits, ip,
        _limit("dav_ip_rate_limit", MAX_PER_IP_MINUTE), datetime.now(),
    )


def snapshot() -> dict:
    """给后台展示用的只读快照（结构沿用 token_guard）。"""
    now = datetime.now()
    token_limit = _limit("dav_rate_limit", MAX_PER_MINUTE)
    ip_limit = _limit("dav_ip_rate_limit", MAX_PER_IP_MINUTE)

    def dump(store: dict, limit: int) -> list[dict]:
        rows = []
        for key, record in store.items():
            left = int((record["window_start"] + _WINDOW - now).total_seconds())
            if left <= 0:
                continue
            rows.append({
                "key": str(key),
                "count": record["count"],
                "limit": limit,
                "reset_in": max(1, left),
            })
        return rows

    return {
        "enabled": enabled(),
        "token_limit": token_limit,
        "ip_limit": ip_limit,
        "tokens": dump(_principal_hits, token_limit),
        "ips": dump(_ip_hits, ip_limit),
    }


def reset() -> None:
    _principal_hits.clear()
    _ip_hits.clear()
