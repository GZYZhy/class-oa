"""考勤创建关联日程实例，参与人沿用同源日程在该日的实际发生范围。"""

from datetime import datetime
from fastapi import HTTPException
from sqlalchemy import and_, or_
from ..models import Schedule, ScheduleBatch, Student
from ..models.schedule import ScheduleAttendanceLink
from . import schedule_service as ss
from ..models.schedule import SCOPE_ALL, SCOPE_SINGLE
from ..utils.roles import ROLE_RANK


def _allowed(db, tpl, user):
    if not tpl:
        return False
    if not user.is_external:
        # 班委沿用查看学生日程权限，普通学生只读取自己的副本。
        return (
            ROLE_RANK.get(user.role, 0) >= ROLE_RANK["committee"]
            or db.query(Student.id).filter_by(student_no=user.student_no).scalar()
            == tpl.student_id
        )
    batch = db.get(ScheduleBatch, tpl.source_batch_id) if tpl.source_batch_id else None
    return bool(batch and (batch.target_all or batch.operator_user_id == user.id))


def _occurs(db, tpl, day, periods):
    if tpl.repeat_type == "none":
        return tpl.start_time.date() == day
    if tpl.student_id not in periods:
        periods[tpl.student_id] = ss.list_semester_periods(db, tpl.student_id)
    return ss._occurs_on(tpl, day, periods[tpl.student_id])


def resolve(db, user, ref, periods=None):
    if ref is None:
        return None
    tpl = db.get(Schedule, ref.schedule_id)
    if not _allowed(db, tpl, user):
        raise HTTPException(404, "关联日程不存在或无权查看")
    periods = periods if periods is not None else {}
    if not _occurs(db, tpl, ref.instance_date, periods):
        raise HTTPException(400, "该日期没有这条日程，请重新选择日程场次")
    group = (
        Schedule.source_series_id == tpl.source_series_id
        if tpl.source_series_id
        else Schedule.id == tpl.id
    )
    copies = db.query(Schedule).filter(group).all()
    ids = {
        row.student_id for row in copies if _occurs(db, row, ref.instance_date, periods)
    }
    numbers = [
        no
        for (no,) in db.query(Student.student_no)
        .filter(Student.id.in_(ids))
        .order_by(Student.student_no)
    ]
    event = ss._to_instance(tpl, ref.instance_date)
    return {
        **event,
        "source_series_id": tpl.source_series_id,
        "target_student_nos": numbers,
    }


def options(db, user, day):
    templates = (
        ss._external_templates(db, user)
        if user.is_external
        else db.query(Schedule)
        .filter(
            Schedule.start_time <= datetime.combine(day, datetime.max.time()),
            or_(
                and_(
                    Schedule.repeat_type == "none",
                    Schedule.start_time >= datetime.combine(day, datetime.min.time()),
                ),
                and_(
                    Schedule.repeat_type != "none",
                    or_(
                        Schedule.repeat_end_date.is_(None),
                        Schedule.repeat_end_date >= day,
                    ),
                ),
            ),
        )
        .all()
    )
    periods, seen, result = {}, set(), []
    for tpl in templates:
        key = tpl.source_series_id or f"id:{tpl.id}"
        if key in seen or not _occurs(db, tpl, day, periods):
            continue
        seen.add(key)
        # resolve 校验并计算同源日程范围，避免根据名称误合并无关日程。
        from types import SimpleNamespace

        result.append(
            resolve(
                db,
                user,
                SimpleNamespace(schedule_id=tpl.id, instance_date=day),
                periods=periods,
            )
        )
    return sorted(
        result, key=lambda event: (event["start_time"], event["title"], event["id"])
    )


def attach(db, event, *, attendance_id=None, checkin_id=None):
    if event is not None:
        db.add(
            ScheduleAttendanceLink(
                schedule_id=event["id"],
                schedule_series_id=event.get("source_series_id"),
                instance_date=event["instance_date"],
                attendance_record_id=attendance_id,
                checkin_id=checkin_id,
            )
        )


def refs(db, tpl, instance_date):
    # 不把某一场考勤挂到重复日程的其他日期。
    if instance_date is None:
        return []
    group = (
        ScheduleAttendanceLink.schedule_series_id == tpl.source_series_id
        if tpl.source_series_id
        else ScheduleAttendanceLink.schedule_id == tpl.id
    )
    rows = (
        db.query(ScheduleAttendanceLink)
        .filter(group, ScheduleAttendanceLink.instance_date == instance_date)
        .order_by(ScheduleAttendanceLink.id)
        .all()
    )
    return [
        {
            "kind": "checkin" if row.checkin_id else "attendance",
            "id": row.checkin_id or row.attendance_record_id,
        }
        for row in rows
    ]


def links_of(db, tpl, scope=SCOPE_ALL, instance_date=None):
    """这次删除会波及的关联行

    scope=single 只取那一天；forward/all 取整组。删日程时先按它把要连带删除的
    签到/考勤找出来，再决定删不删 —— 先删日程的话，这些行就无从查起了。
    """
    group = (
        ScheduleAttendanceLink.schedule_series_id == tpl.source_series_id
        if tpl.source_series_id
        else ScheduleAttendanceLink.schedule_id == tpl.id
    )
    if scope == SCOPE_SINGLE and instance_date:
        group = and_(group, ScheduleAttendanceLink.instance_date == instance_date)
    return db.query(ScheduleAttendanceLink).filter(group).all()


def linked_objects(db, tpl, scope=SCOPE_ALL, instance_date=None):
    """关联的签到与考勤（带标题），给删除确认弹窗用

    只报告，不删不改。考勤那条若是由签到折算来的，归到签到里报一次，
    免得前端把同一场活动数成两条。
    """
    from ..models import AttendanceRecord, Checkin

    rows = links_of(db, tpl, scope, instance_date)
    checkin_ids = [r.checkin_id for r in rows if r.checkin_id]
    record_ids = [r.attendance_record_id for r in rows if r.attendance_record_id]

    checkins = []
    if checkin_ids:
        checkins = [
            {"id": c.id, "title": c.title or "签到"}
            for c in db.query(Checkin).filter(Checkin.id.in_(checkin_ids))
        ]
    # 由签到折算出来的考勤已经在上面报过，这里排除，避免重复计数
    from_checkin = {
        c.attendance_record_id
        for c in db.query(Checkin)
        .filter(Checkin.attendance_record_id.in_(record_ids or [0]))
        if c.attendance_record_id
    }
    attendances = []
    plain_ids = [rid for rid in record_ids if rid not in from_checkin]
    if plain_ids:
        attendances = [
            {
                "id": r.id,
                "title": f"{r.call_date} {r.scope or ''}".strip(),
                "remark": r.remark or "",
            }
            for r in db.query(AttendanceRecord).filter(
                AttendanceRecord.id.in_(plain_ids)
            )
        ]
    return {"checkins": checkins, "attendances": attendances}
