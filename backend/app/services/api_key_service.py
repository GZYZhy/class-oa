"""密钥的签发、校验与限速

限速放在**进程内存**里：单实例部署，计数只在本进程有意义；多实例各算各的
（真要全局限速得进 Redis，这个项目没有）。重启清零，可以接受 —— 它挡的是
「脚本失控疯狂重试」，不是精确配额。
"""
import hashlib
import secrets
import threading
import time
from collections import deque
from datetime import datetime

from sqlalchemy.orm import Session

from ..models import ApiKey, ApiKeySettings

# 默认每分钟多少次。取值理由：溯源/校验都是人按需调的低频动作，
# 60 次/分钟已经远超正常手速，只有脚本死循环才会碰到
DEFAULT_RPM = 60
# 上限挡一下手滑：填个 100000 等于没限
MAX_RPM = 600

# 每个密钥一个滑动窗口（60 秒）。key 是密钥 id
_hits: dict[int, deque[float]] = {}
_hits_lock = threading.Lock()


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def issue(db: Session, name: str, owner_no: str, owner_name: str = "") -> tuple[ApiKey, str]:
    """签发一把新密钥，返回 (记录, 明文)

    明文只在这里返回一次 —— 库里存的是 sha256，之后谁也取不回原文。
    """
    raw = "oa_" + secrets.token_urlsafe(24)
    key = ApiKey(
        name=(name or "").strip()[:50],
        prefix=raw[:11],
        key_hash=_hash(raw),
        owner_no=owner_no,
        owner_name=owner_name or "",
    )
    db.add(key)
    db.commit()
    db.refresh(key)
    return key, raw


def find_by_raw(db: Session, raw: str) -> ApiKey | None:
    """按明文找记录；停用的照样返回（调用方要看它是否 enabled 才好给准话）"""
    raw = (raw or "").strip()
    if not raw:
        return None
    return db.query(ApiKey).filter(ApiKey.key_hash == _hash(raw)).first()


def touch(db: Session, key: ApiKey) -> None:
    """记一笔最后使用时间。失败不影响调用本身"""
    try:
        key.last_used_at = datetime.now()
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()


def allow_call(key_id: int, limit: int) -> bool:
    """这个密钥这一分钟还能不能调用

    `limit <= 0` 视为不限（配成 0 就是「关掉限速」，给人留一条路）。
    """
    if limit <= 0:
        return True
    now = time.time()
    with _hits_lock:
        window = _hits.setdefault(key_id, deque())
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= limit:
            return False
        window.append(now)
        return True


def reset_counters() -> None:
    """清空计数（测试与「改了上限想立刻生效」时用）"""
    with _hits_lock:
        _hits.clear()


def get_settings(db: Session) -> ApiKeySettings:
    """取设置，没有就建一行默认值（单行表，理由见模型注释）"""
    row = db.query(ApiKeySettings).first()
    if row is None:
        row = ApiKeySettings(id=1, rpm_limit=DEFAULT_RPM)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def set_rpm(db: Session, limit: int) -> ApiKeySettings:
    """改上限：0 表示不限，上限挡手滑"""
    row = get_settings(db)
    row.rpm_limit = max(0, min(int(limit), MAX_RPM))
    db.commit()
    db.refresh(row)
    return row
