"""签到结果通知：自然结束、应到人员到齐时通知发起人。

只读签到与考勤数据并写通知，不创建结算记录、不改签到结果，和结算逻辑互不影响。
自然结束由后台巡检发现（宽限和迟到期都过了才发），手动结束不发；应到人员到齐时
在最后一人签到后立即发，巡检也会兜底补发。
"""

import os
import threading
import time
import traceback
from datetime import datetime

from ..database import SessionLocal
from ..models import AttendanceItem, Checkin, CheckinTarget
from . import notify_service as ns
from .checkin_service import approved_leave_nos, closing_time
from .share_service import share_path

TICK_SECONDS = 60
_thread: threading.Thread | None = None


def _enabled() -> bool:
    return os.environ.get("CHECKIN_RESULT_NOTIFY_SCHEDULER", "1") != "0"


def _tick_seconds() -> float:
    try:
        return float(os.environ.get("CHECKIN_RESULT_NOTIFY_TICK", TICK_SECONDS))
    except ValueError:
        return TICK_SECONDS


def _names(targets) -> str:
    return "、".join(target.student_name or target.student_no for target in targets)


def _states(db, checkin):
    """返回 (目标列表, [(目标, 最终/当前出勤状态)], 截止时刻请假学号集合)。"""
    targets = (
        db.query(CheckinTarget)
        .filter(CheckinTarget.checkin_id == checkin.id)
        .order_by(CheckinTarget.student_no)
        .all()
    )
    final = {}
    if checkin.attendance_record_id:
        final = dict(
            db.query(AttendanceItem.student_no, AttendanceItem.status)
            .filter(AttendanceItem.record_id == checkin.attendance_record_id)
            .all()
        )
    leaves = approved_leave_nos(db, [t.student_no for t in targets], closing_time(checkin))
    rows = []
    for target in targets:
        status = final.get(target.student_no)
        if status is None:
            status = (
                (target.attendance_status or "present")
                if target.signed_at is not None
                else ("leave" if target.student_no in leaves else "absent")
            )
        rows.append((target, status))
    return targets, rows, leaves


def _send(db, checkin, field, title, body, background=None, now=None) -> bool:
    """抢占发送权并通知发起人；通知失败只打印日志，不影响主流程。"""
    try:
        claimed = (
            db.query(Checkin)
            .filter(Checkin.id == checkin.id, field.is_(None))
            .update({field: now or datetime.now()}, synchronize_session=False)
        )
        db.commit()
        if not claimed:
            return False
        if not checkin.created_by_no:
            return True
        targets = ns.recipients(db, only_no=checkin.created_by_no)
        if not targets:
            return True
        kwargs = dict(
            level="timeSensitive",
            page=share_path("checkin", checkin.code),
            topic=f"checkin-result:{checkin.id}",
        )
        if background is not None:
            ns.notify(db, background, targets, title, body, **kwargs)
        else:
            ns.deliver_now(db, targets, title, body, **kwargs)
        return True
    except Exception:
        db.rollback()
        print(
            f"[签到通知] 签到 {checkin.id} 发送失败：\n{traceback.format_exc()}",
            flush=True,
        )
        return False


def notify_all_arrived_if_ready(db, checkin, background=None, now=None) -> bool:
    """应到人员（范围内且未持有有效请假）全部签到后通知发起人。"""
    if checkin.arrived_notified_at is not None:
        return False
    now = now or datetime.now()
    if checkin.start_at is not None and now < checkin.start_at:
        return False
    targets, _, leaves = _states(db, checkin)
    if not targets:
        return False
    expected = [t for t in targets if t.student_no not in leaves]
    if not expected or any(t.signed_at is None for t in expected):
        return False
    leave_targets = [t for t in targets if t.student_no in leaves]
    body = "应到人员已全部签到。"
    if leave_targets:
        body += f"请假：{_names(leave_targets)}"
    return _send(
        db, checkin, Checkin.arrived_notified_at,
        f"签到到齐：{checkin.title}", body, background=background, now=now,
    )


def notify_natural_end(db, checkin, now=None) -> bool:
    """宽限和迟到期都结束后通知发起人；手动结束或提前结束的不发。"""
    if checkin.ended_notified_at is not None or checkin.closed_at is not None:
        return False
    now = now or datetime.now()
    if now < closing_time(checkin):
        return False
    _, rows, _ = _states(db, checkin)
    attended = sum(1 for _, status in rows if status in ("present", "late"))
    absent = [target for target, status in rows if status == "absent"]
    body = f"实到 {attended} 人；无应答：{_names(absent) if absent else '无'}"
    return _send(
        db, checkin, Checkin.ended_notified_at,
        f"签到结束：{checkin.title}", body, now=now,
    )


def tick(db=None, now=None) -> int:
    """巡检一轮：补发应到到齐通知，并给自然结束的签到发结束通知。"""
    now = now or datetime.now()
    own_session = db is None
    if own_session:
        db = SessionLocal()
    sent = 0
    try:
        for checkin in (
            db.query(Checkin).filter(Checkin.arrived_notified_at.is_(None)).all()
        ):
            try:
                if notify_all_arrived_if_ready(db, checkin, now=now):
                    sent += 1
            except Exception:
                db.rollback()
                print(
                    f"[签到通知] 到齐通知检查失败（签到 {checkin.id}）：\n"
                    f"{traceback.format_exc()}",
                    flush=True,
                )
        for checkin in (
            db.query(Checkin)
            .filter(
                Checkin.closed_at.is_(None),
                Checkin.ended_notified_at.is_(None),
                Checkin.end_at <= now,
            )
            .all()
        ):
            try:
                if notify_natural_end(db, checkin, now=now):
                    sent += 1
            except Exception:
                db.rollback()
                print(
                    f"[签到通知] 结束通知检查失败（签到 {checkin.id}）：\n"
                    f"{traceback.format_exc()}",
                    flush=True,
                )
        return sent
    finally:
        if own_session:
            db.close()


def _loop() -> None:
    while True:
        started = time.monotonic()
        try:
            tick()
        except Exception:
            print("[签到通知] 巡检异常：\n" + traceback.format_exc(), flush=True)
        elapsed = time.monotonic() - started
        time.sleep(max(1.0, _tick_seconds() - elapsed))


def start() -> None:
    """启动守护线程；重复调用只启一次。"""
    global _thread
    if not _enabled():
        print("[签到通知] 已禁用（CHECKIN_RESULT_NOTIFY_SCHEDULER=0）", flush=True)
        return
    if _thread is not None and _thread.is_alive():
        return
    _thread = threading.Thread(
        target=_loop, name="checkin-result-notify", daemon=True,
    )
    _thread.start()
    print(
        f"[签到通知] 调度任务已启动：每 {_tick_seconds():.0f} 秒巡检一次",
        flush=True,
    )
