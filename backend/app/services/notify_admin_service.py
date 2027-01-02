"""管理员「消息通知」设置：统计各渠道开启人数、批量设置与浏览器订阅吊销

管理员页签只做展示和操作，具体统计口径与批量写库集中在这里，
避免接口层和测试各写一套「怎样算开启」。
"""

from sqlalchemy import func
from sqlalchemy.orm import Session

from ..config import settings, smtp_enabled
from ..models import PushSubscription, User
from . import runtime_config, weather_notify_service
from .webhook_service import DEFAULT_GLOBAL_TEMPLATE_TEXT, PLACEHOLDER_KEYS


def _total_users(db: Session) -> int:
    """统计真实账号数，排除初始化临时账号（用完即删的 bootstrap）"""
    return (
        db.query(func.count(User.id))
        .filter(User.is_bootstrap.is_(False))
        .scalar()
        or 0
    )


def _count_users(db: Session, *conditions) -> int:
    query = db.query(func.count(User.id)).filter(
        User.is_bootstrap.is_(False), *conditions,
    )
    return query.scalar() or 0


def get_settings(db: Session) -> dict:
    """当前全局通知设置 + 各渠道开启人数统计"""
    total = _total_users(db)
    browser_subscriptions = db.query(func.count(PushSubscription.id)).scalar() or 0
    browser_users = (
        db.query(func.count(func.distinct(PushSubscription.student_no))).scalar() or 0
    )
    return {
        "email": {
            "enabled": bool(settings.notify_email_enabled),
            "enabled_users": _count_users(db, User.notify_email_enabled.is_(True)),
            "total_users": total,
            "smtp_enabled": smtp_enabled(),
        },
        "bark": {
            "enabled": bool(settings.notify_bark_enabled),
            "enabled_users": _count_users(
                db, User.bark_key.isnot(None), User.bark_key != "",
            ),
            "total_users": total,
        },
        "webhook": {
            "enabled": bool(settings.notify_webhook_enabled),
            "enabled_users": _count_users(
                db, User.webhook_enabled.is_(True),
                User.webhook_url.isnot(None), User.webhook_url != "",
            ),
            "total_users": total,
            "domains": settings.notify_webhook_domains or "",
            "global_url": settings.notify_global_webhook_url or "",
            "global_template": settings.notify_global_webhook_template or "",
            "global_headers": settings.notify_global_webhook_headers or "",
            "default_global_template": DEFAULT_GLOBAL_TEMPLATE_TEXT,
            "placeholders": list(PLACEHOLDER_KEYS),
        },
        "pushplus": {
            "enabled": bool(settings.notify_pushplus_enabled),
            "enabled_users": _count_users(
                db, User.pushplus_token.isnot(None), User.pushplus_token != "",
            ),
            "total_users": total,
        },
        "serverchan": {
            "enabled": bool(settings.notify_serverchan_enabled),
            "enabled_users": _count_users(
                db, User.serverchan_key.isnot(None), User.serverchan_key != "",
            ),
            "total_users": total,
        },
        "weather": {
            "enabled": bool(settings.notify_weather_enabled),
            "enabled_users": weather_notify_service.count_enabled_users(db),
            "total_users": total,
            "defaults": {
                "conditions": list(weather_notify_service.DEFAULT_CONDITIONS),
                "rain_threshold": weather_notify_service.DEFAULT_RAIN_THRESHOLD,
                "heat_threshold": weather_notify_service.DEFAULT_HEAT_THRESHOLD,
                "cold_threshold": weather_notify_service.DEFAULT_COLD_THRESHOLD,
                "wind_threshold": weather_notify_service.DEFAULT_WIND_THRESHOLD,
                "window": "tomorrow",
                "quiet_start": weather_notify_service.DEFAULT_QUIET_START,
                "quiet_end": weather_notify_service.DEFAULT_QUIET_END,
            },
            "available_conditions": [
                {"code": code, "label": label}
                for code, label in weather_notify_service.CONDITIONS.items()
            ],
            "windows": [
                {"code": code, "label": label}
                for code, label in weather_notify_service.WINDOWS.items()
            ],
        },
        "browser": {
            "enabled_users": browser_users,
            "subscriptions": browser_subscriptions,
            "total_users": total,
        },
    }


def save_settings(db: Session, payload, *, updated_by_no: str, updated_by_name: str) -> list[str]:
    """把管理员提交的全局通知配置写入 runtime_settings，返回变更的键"""
    values = {
        "notify_email_enabled": "true" if payload.email_enabled else "false",
        "notify_bark_enabled": "true" if payload.bark_enabled else "false",
        "notify_webhook_enabled": "true" if payload.webhook_enabled else "false",
        "notify_pushplus_enabled": "true" if payload.pushplus_enabled else "false",
        "notify_serverchan_enabled": "true" if payload.serverchan_enabled else "false",
        "notify_weather_enabled": "true" if payload.weather_enabled else "false",
        "notify_webhook_domains": (payload.webhook_domains or "").strip(),
        "notify_global_webhook_url": (payload.global_webhook_url or "").strip(),
        "notify_global_webhook_template": (payload.global_webhook_template or "").strip(),
        "notify_global_webhook_headers": (payload.global_webhook_headers or "").strip(),
    }
    return runtime_config.save(
        db, values,
        updated_by_no=updated_by_no,
        updated_by_name=updated_by_name,
    )


def force_email(db: Session, enabled: bool) -> int:
    """手动强制打开或关闭所有真实账号的邮件通知开关，返回受影响行数"""
    return db.query(User).filter(User.is_bootstrap.is_(False)).update(
        {User.notify_email_enabled: bool(enabled)},
        synchronize_session=False,
    )


def revoke_all_webpush(db: Session) -> tuple[int, int]:
    """一键吊销全部浏览器通知订阅，返回 (删除的订阅数, 涉及的账号数)"""
    users = (
        db.query(func.count(func.distinct(PushSubscription.student_no))).scalar() or 0
    )
    deleted = db.query(PushSubscription).delete(synchronize_session=False)
    return deleted or 0, users


def force_weather_enable(db: Session, payload) -> int:
    """按指定配置强制开启尚未开启者的天气提醒；已开启者保持原配置"""
    return weather_notify_service.force_enable(db, payload)


def force_weather_disable(db: Session) -> int:
    """强制关闭所有真实账号的天气提醒，返回受影响账号数"""
    return weather_notify_service.force_disable(db)
