"""签到：状态、距离与结算

状态、能不能签、最后算到还是请假，**全在这里定义**（同 poll_service 的口径），
接口只负责搬运，前端只认字段不重算 —— 否则迟早出现「页面说进行中、结算说已结束」。
"""

import os
from datetime import datetime, timedelta
from dataclasses import dataclass
from math import asin, cos, radians, sin, sqrt
from pathlib import Path

from sqlalchemy import or_
from sqlalchemy.orm import Session

from ..config import BASE_DIR
from ..models import AttendanceItem, AttendanceRecord, Checkin, CheckinTarget, LeaveRequest
from ..models.checkin import CheckinReceipt
from ..models.schedule import ScheduleAttendanceLink

CHECKIN_PENDING = "pending"
CHECKIN_ONGOING = "ongoing"
CHECKIN_PAUSED = "paused"
CHECKIN_ENDED = "ended"
NETWORK_GRACE = timedelta(minutes=5)

# 签到照片单独一个目录，不和学生照片/请假证明混在一起。
# 测试用 CHECKIN_DIR 指到临时目录；生产默认落在挂载出来的 data/ 下，备份会一起打包
CHECKIN_DIR = Path(os.environ.get("CHECKIN_DIR") or (BASE_DIR / "data" / "checkins"))
CHECKIN_DIR.mkdir(parents=True, exist_ok=True)

# 地球平均半径（米）。距离只用来判「在不在允许范围」，这个精度足够了
EARTH_RADIUS_M = 6371000


def present_deadline(checkin: Checkin) -> datetime:
    return checkin.end_at + timedelta(minutes=checkin.grace_minutes or 0)


def closing_time(checkin: Checkin) -> datetime:
    return checkin.closed_at or (present_deadline(checkin) + timedelta(minutes=checkin.late_minutes or 0))


def arrival_status(checkin: Checkin, arrived: datetime) -> str | None:
    """新时段的右边界包含在内；未启用新时段时保留旧版严格截止行为。"""
    if checkin.start_at is not None and arrived < checkin.start_at:
        return None
    if checkin.closed_at is not None and arrived >= checkin.closed_at:
        return None
    normal_end = present_deadline(checkin)
    if arrived < normal_end or ((checkin.grace_minutes or 0) > 0 and arrived == normal_end):
        return "present"
    if (checkin.late_minutes or 0) > 0 and arrived <= closing_time(checkin):
        return "late"
    return None


@dataclass(frozen=True)
class Qualification:
    arrived_at: datetime
    status: str
    until: datetime


def protection_until(checkin: Checkin, arrived: datetime) -> datetime | None:
    return arrived + NETWORK_GRACE if arrival_status(checkin, arrived) else None


def qualify(checkin: Checkin, arrived: datetime, now: datetime) -> Qualification | None:
    """扫码/开页取得的资格怎么延续。

    前 5 分钟是弱网保护（原样保留，跨阶段也认原资格）。保护期过了以后：
    · 现在仍在「记到」阶段 —— 沿用原资格到记到截止（present_deadline），
      不因为签到窗口很长就中途失效（17:40 扫的码，17:50 仍能提交）；
    · 现在已进入迟到时段 —— 按迟到记，资格到 close（closing_time）；
    · 其余（已关闭/还没到开始时间等）不再延续。
    """
    status = arrival_status(checkin, arrived)
    if not status or arrived > now:
        return None
    until = arrived + NETWORK_GRACE
    if now <= until:
        return Qualification(arrived, status, until)
    now_status = arrival_status(checkin, now)
    if now_status == "present":
        return Qualification(arrived, "present", present_deadline(checkin))
    if checkin.closed_at is None and now_status == "late":
        return Qualification(arrived, "late", closing_time(checkin))
    return None


def can_extend_checkin(checkin: Checkin, now: datetime | None = None) -> bool:
    """只有正常时段（正常截止时间之前）允许延长；宽限期和迟到期内不再允许。"""
    if checkin.finalized_at is not None or checkin.closed_at is not None:
        return False
    return (now or datetime.now()) < checkin.end_at


def checkin_status(checkin: Checkin, now: datetime | None = None) -> str:
    """未开始 / 进行中 / 已暂停 / 已结束

    `finalized_at` 优先于时间判断：提前结束的签到 closed_at 已经落了，
    再怎么等也不会重新变成进行中。
    `start_at` 为空 = 老数据（发布即可签），不做开始时间判断。
    **暂停排在截止之后**：暂停只是暂时不收签到，不是把终点推后；到点了
    照样自动结束并结算，锁着不放不会让这场签到永远挂着。
    """
    if checkin.finalized_at is not None:
        return CHECKIN_ENDED
    now = now or datetime.now()
    end = closing_time(checkin)
    if now > end or (now == end and not ((checkin.grace_minutes or 0) or (checkin.late_minutes or 0))):
        return CHECKIN_ENDED
    if checkin.start_at is not None and now < checkin.start_at:
        return CHECKIN_PENDING
    if checkin.paused_at is not None:
        return CHECKIN_PAUSED
    return CHECKIN_ONGOING


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """两点间的大圆距离（米）

    两个点都是 GCJ-02（高德坐标系）。**不要**拿浏览器原始定位（WGS-84）直接比：
    在内地两者差几十到几百米，100 米半径会整片误判。转换在前端做，见
    frontend/src/utils/geolocation.js。
    """
    p1, p2 = radians(lat1), radians(lat2)
    dp = p2 - p1
    dl = radians(lng2 - lng1)
    a = sin(dp / 2) ** 2 + cos(p1) * cos(p2) * sin(dl / 2) ** 2
    # 球面中心角 = 2·asin(√a)。班级场景里两点不会正好是地球两端，a 远小于 1，
    # 直接 asin 没有精度问题
    return 2 * EARTH_RADIUS_M * asin(sqrt(a))


def approved_leave_nos(db: Session, student_nos: list[str], moment: datetime) -> set[str]:
    """在 `moment` 这一刻持有已批准请假的学生

    用 `<=` / `>=` 两端都算在内：请假到 10:00、签到截止也是 10:00，这个人
    应当按「请假」算，不能因为差一秒被推成无应答。
    """
    if not student_nos:
        return set()
    rows = (
        db.query(LeaveRequest.student_no)
        .filter(
            LeaveRequest.status == "approved",
            LeaveRequest.student_no.in_(student_nos),
            LeaveRequest.start_at <= moment,
            LeaveRequest.end_at >= moment,
        )
        .all()
    )
    return {no for (no,) in rows}


def finalize_due(db: Session, now: datetime | None = None) -> None:
    """把到点或已提前结束、但还没结算的签到逐个结算

    懒结算：不另起定时任务。考勤列表、签到列表、公开信息页都会先调它，
    所以班委就算不打开签到页，到点后的考勤记录也会出现在「考勤记录」里。
    """
    now = now or datetime.now()
    rows = (
        db.query(Checkin)
        .filter(
            Checkin.finalized_at.is_(None),
            or_(Checkin.closed_at.isnot(None), Checkin.end_at <= now),
        )
        .all()
    )
    for checkin in rows:
        if checkin_status(checkin, now) == CHECKIN_ENDED:
            finalize_checkin(db, checkin)


def finalize_checkin(db: Session, checkin: Checkin) -> bool:
    """结算一次签到，生成一条普通考勤记录

    规则的唯一出处（用户口径）：
      - 签到了 → 按保存的 present / late 结算（请假者签到也按进入阶段计）
      - 没签、且截止时刻在已批准请假区间内 → leave
      - 其余 → absent（页面上的「无应答」）

    返回是否由本次调用完成结算。并发调用时靠条件 UPDATE 抢：
    两个请求同时进来，只有第一个能把 finalized_at 从 NULL 改掉，
    第二个 rowcount=0 直接退出，不会生成两条考勤记录。
    """
    reference = closing_time(checkin)
    claimed = (
        db.query(Checkin)
        .filter(Checkin.id == checkin.id, Checkin.finalized_at.is_(None))
        .update({Checkin.finalized_at: reference}, synchronize_session=False)
    )
    if not claimed:
        # 别人已经结算过了。结束本次事务，让后面读到的是最新状态
        db.rollback()
        return False

    targets = (
        db.query(CheckinTarget)
        .filter(CheckinTarget.checkin_id == checkin.id)
        .order_by(CheckinTarget.student_no)
        .all()
    )
    leave_nos = approved_leave_nos(db, [t.student_no for t in targets], reference)

    scope = f"签到·{len(targets)}人"
    remark = f"签到：{checkin.title}"
    if checkin.remark:
        remark += f"；{checkin.remark}"
    record = AttendanceRecord(
        call_date=reference.date(),
        scope=scope,
        scope_label_snapshot=checkin.scope_label_snapshot or f"{len(targets)}人",
        called_at=reference,
        operator_no=checkin.created_by_no,
        operator_name=checkin.created_by_name,
        remark=remark[:200],
    )
    db.add(record)
    db.flush()   # 拿到自增 id，明细要用

    db.add_all(
        [
            AttendanceItem(
                record_id=record.id,
                student_no=t.student_no,
                student_name=t.student_name,
                status=(
                    (t.attendance_status or "present")
                    if t.signed_at is not None
                    else ("leave" if t.student_no in leave_nos else "absent")
                ),
            )
            for t in targets
        ]
    )
    # attendance_record_id 是普通字段赋值，会和上面的 UPDATE 在同一个事务里提交
    checkin.attendance_record_id = record.id
    db.commit()
    return True


def remove_checkin(db: Session, checkin: Checkin) -> list[str]:
    """删掉一次签到的落库数据（不提交事务、不写操作日志）

    结算生成的考勤记录必须一起删：attendance.delete_attendance 会拦着不让
    单独删它，留下的话就是一条永远删不掉的「签到·N人」。
    返回照片文件名，由调用方在提交成功后再删文件 —— 事务回滚时照片还在。
    """
    targets = (
        db.query(CheckinTarget)
        .filter(CheckinTarget.checkin_id == checkin.id)
        .all()
    )
    from .material_check_service import delete_material_versions
    delete_material_versions(db, "checkin_sheet", checkin.id)
    if checkin.attendance_record_id:
        delete_material_versions(db, "attendance_sheet", checkin.attendance_record_id)
        db.query(AttendanceItem).filter(
            AttendanceItem.record_id == checkin.attendance_record_id
        ).delete(synchronize_session=False)
        record = (
            db.query(AttendanceRecord)
            .filter(AttendanceRecord.id == checkin.attendance_record_id)
            .first()
        )
        if record:
            db.delete(record)

    db.query(CheckinTarget).filter(
        CheckinTarget.checkin_id == checkin.id
    ).delete(synchronize_session=False)
    db.query(CheckinReceipt).filter_by(checkin_id=checkin.id).delete(synchronize_session=False)
    db.query(ScheduleAttendanceLink).filter_by(checkin_id=checkin.id).delete(synchronize_session=False)
    db.delete(checkin)
    return [Path(t.photo_file).name for t in targets if t.photo_file]


def remove_photos(photo_files: list[str]) -> None:
    """删签到照片。文件已经不在也不报错"""
    for name in photo_files:
        (CHECKIN_DIR / Path(name).name).unlink(missing_ok=True)
