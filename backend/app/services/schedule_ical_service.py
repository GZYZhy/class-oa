"""生成与网页发生日期一致的 iCalendar 订阅。"""

import json
from datetime import date, datetime, timedelta, timezone

from icalendar import Alarm, Calendar, Event, vUri
from sqlalchemy.orm import Session

from ..config import settings
from ..models.schedule import REPEAT_WEEKLY, Schedule
from .schedule_service import Period, list_semester_periods, occurrences_between

_LOCAL_TZ = timezone(timedelta(hours=8))
_WEEKDAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")


def _load_geo_titles(raw: str) -> dict[tuple[float, float], str]:
    """SCHEDULE_GEO_TITLES → {(纬度, 经度): 显示名}

    校区坐标与楼名属于各部署自己的数据，放在环境变量里，不进公开源码。
    空值、坏 JSON、坏条目都按「没有配置」处理 —— 地点文本兜底就够了。
    """
    if not (raw or "").strip():
        return {}
    try:
        items = json.loads(raw)
    except (TypeError, ValueError):
        print("[iCal] SCHEDULE_GEO_TITLES 不是合法 JSON，按未配置处理", flush=True)
        return {}
    if not isinstance(items, list):
        return {}
    out: dict[tuple[float, float], str] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        try:
            key = (round(float(item["lat"]), 6), round(float(item["lng"]), 6))
        except (KeyError, TypeError, ValueError):
            continue
        name = str(item.get("name") or "").strip()
        if name:
            out[key] = name
    return out


# 为什么按坐标反查、不用 location 文本：多地点日程的 location 是一整串分组教室
# （如「a:教学楼301,实验楼501 b:…」），直接塞进 X-TITLE 又长又容易被 Apple 再拿去
# 地理编码；而坐标是补库时已经定好的主地点，用它反查出的名字才和 pin 一致。
# 查不到就用原 location 文本兜底。
_GEO_TITLES = _load_geo_titles(settings.schedule_geo_titles)


def _apple_location_title(lat: float, lng: float, fallback: str) -> str:
    """结构化地点的显示名：先按坐标找，找不到退回 location 文本"""
    title = _GEO_TITLES.get((round(float(lat), 6), round(float(lng), 6)))
    return title or (fallback or "地点")


def generate_ical(db: Session, student_id: int, student_name: str) -> str:
    """按每条日程自己的有效日期范围生成订阅。"""
    templates = (
        db.query(Schedule)
        .filter(Schedule.student_id == student_id)
        .order_by(Schedule.start_time)
        .all()
    )

    calendar = Calendar()
    calendar.add("version", "2.0")
    calendar.add("prodid", "-//class-oa//My Schedule//CN")
    calendar.add("x-wr-calname", f"{student_name}的日程")
    calendar.add("x-wr-timezone", "Asia/Shanghai")
    calendar.add("calscale", "GREGORIAN")
    calendar.add("method", "PUBLISH")

    periods = list_semester_periods(db, student_id)
    for template in templates:
        _add_schedule(calendar, template, periods)
    return calendar.to_ical().decode("utf-8")


def _add_schedule(calendar: Calendar, template: Schedule, periods: list[Period]) -> None:
    start = template.start_time.date()
    # 历史单次日程可能残留早于开始日的重复结束日期。
    until = max(start, template.repeat_end_date or start)
    days = occurrences_between(template, periods, start, until)
    if not days:
        return

    if template.repeat_type == REPEAT_WEEKLY:
        event = _build_event(template, days[0], _uid(template.id))
        if template.repeat_end_date:
            # UNTIL 和 DTSTART 都用日期或浮动本地时间，时刻取每次发生的开始时刻。
            end_date = template.repeat_end_date
            event.add("rrule", {
                "freq": "weekly",
                "interval": 1,
                "byday": _WEEKDAYS[start.weekday()],
                "until": end_date if template.all_day else datetime.combine(
                    end_date, template.start_time.time()
                ),
            })
        calendar.add_component(event)
        return

    # 学期单双周和月末补齐按网页的发生日逐场输出。沿用原订阅的 UID 规则。
    for day in days:
        uid = _uid(template.id, day if len(days) > 1 else None)
        calendar.add_component(_build_event(template, day, uid))


def _uid(schedule_id: int, day: date | None = None) -> str:
    if day is None:
        return f"schedule-{schedule_id}@class-oa"
    return f"schedule-{schedule_id}-{day.strftime('%Y%m%d')}@class-oa"


def _build_event(template: Schedule, day: date, uid: str) -> Event:
    event = Event()
    event.add("uid", uid)
    created_at = template.created_at or datetime.now(_LOCAL_TZ)
    event.add("dtstamp", _as_utc(created_at))
    event.add("summary", template.title)

    start = datetime.combine(day, template.start_time.time())
    if template.all_day:
        event.add("dtstart", day)
        event.add("dtend", day + timedelta(days=1))
    else:
        event.add("dtstart", start)
        event.add("dtend", start + (template.end_time - template.start_time))

    if template.location:
        event.add("location", template.location)
    if template.lat is not None and template.lng is not None:
        event.add("geo", (template.lat, template.lng))
        title = _apple_location_title(template.lat, template.lng, template.location)
        # Apple 日历使用此属性显示地图和计算出发时间。
        event.add(
            "x-apple-structured-location",
            vUri(f"geo:{template.lat},{template.lng}"),
            parameters={
                "VALUE": "URI",
                "X-APPLE-RADIUS": "100",
                "X-TITLE": " ".join(title.split()),
            },
        )

    description = template.description
    if not description and template.event_type:
        description = f"类型：{template.event_type}"
    if template.source_type == "batch":
        description = "\n".join(filter(None, (description, "（班委分配）")))
    if description:
        event.add("description", description)

    if template.notify_enabled:
        alarm = Alarm()
        alarm.add("action", "DISPLAY")
        alarm.add("description", template.title)
        advance = timedelta(minutes=template.notify_minutes_before or 10)
        if template.all_day:
            # 用绝对时刻兼容不能处理全天事件相对闹钟的客户端。
            alarm.add("trigger", _as_utc(start - advance), parameters={"VALUE": "DATE-TIME"})
        else:
            alarm.add("trigger", -advance)
        event.add_component(alarm)

    return event


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_LOCAL_TZ)
    return dt.astimezone(timezone.utc)
