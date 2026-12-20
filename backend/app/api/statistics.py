"""办件与考勤的汇总统计（班委及以上）

和 `/api/students/statistics` 分开：那边回答「班里都是些什么人」（性别、民族、
政治面貌…），这边回答「这学期办了多少事、办得快不快」—— 两组数字的取数表、
涨跌原因、给谁看都不一样，混在一个接口里迟早互相牵制。

三个办件（请假 / 通行证 / 证明）的列名一致（status / created_at / reviewed_at），
所以用同一套循环跑，加第四个办件只要往列表里追加一项。
"""
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import (
    AttendanceItem,
    AttendanceRecord,
    CertificateRequest,
    SubmissionRequest,
    EvPassRequest,
    LeaveRequest,
    User,
)
from .deps import committee_required
from ..services.review_flow import STATUS_LABELS as REVIEW_STATUS_LABELS

# 本项目的惯例：每个 router 自己带 /api 前缀（api_router 本身没有 prefix）
router = APIRouter(prefix="/api/statistics", tags=["统计"])

# 办件的状态短码 → 页面上的中文名。**出自 services/review_flow.py**（状态机的
# 那份），这里只做转出 —— 导出 PDF 用的也是同一份，纸面和页面上说的才是同一句话
STATUS_LABELS = dict(REVIEW_STATUS_LABELS)

# 出勤的四个状态 → 页面上的中文名
ATTENDANCE_LABELS = {
    "present": "到",
    "late": "迟到",
    "leave": "请假",
    "absent": "无应答",
}


def _month_keys(months: int, now: datetime) -> list[str]:
    """近 N 个月（含当月）的 YYYY-MM 列表，从旧到新"""
    keys = []
    year, month = now.year, now.month
    for _ in range(months):
        keys.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            year -= 1
            month = 12
    return list(reversed(keys))


def _request_block(
    db: Session, model: Any, key: str, label: str, months: list[str],
) -> dict:
    """一个办件的汇总：总数、状态分布、月度趋势、平均办理耗时"""
    total = db.query(func.count(model.id)).scalar() or 0

    by_status: dict[str, int] = {code: 0 for code in STATUS_LABELS}
    for status, count in (
        db.query(model.status, func.count(model.id)).group_by(model.status).all()
    ):
        if status in by_status:
            by_status[status] = count

    monthly = {month: 0 for month in months}
    for month, count in (
        db.query(func.strftime("%Y-%m", model.created_at), func.count(model.id))
        .group_by(func.strftime("%Y-%m", model.created_at))
        .all()
    ):
        if month in monthly:
            monthly[month] = count

    # 办理耗时：只看已经落定的单子（通过 / 驳回），进行中的没有「耗时」可言
    done = (
        db.query(model.created_at, model.reviewed_at)
        .filter(model.reviewed_at.isnot(None))
        .all()
    )
    hours = [
        (reviewed - created).total_seconds() / 3600
        for created, reviewed in done
        if created and reviewed and reviewed >= created
    ]
    avg_hours = round(sum(hours) / len(hours), 1) if hours else None

    return {
        "key": key,
        "label": label,
        "total": total,
        "by_status": by_status,
        "monthly": [{"month": m, "count": monthly[m]} for m in months],
        "done_count": len(hours),
        "avg_hours": avg_hours,
    }


@router.get("/workload", summary="办件与考勤的汇总（班委及以上）")
def workload_statistics(
    months: int = Query(6, ge=1, le=24, description="看最近几个月（含当月）"),
    _: User = Depends(committee_required),
    db: Session = Depends(get_db),
):
    """三个办件的量、状态分布、月度趋势、平均办理时长，加上考勤的出勤情况

    只给汇总数字，不列名单：班委看得见这些数，但不该从统计页把人名带走 ——
    要名单去各办件自己的列表页，那里有权限和脱敏。
    """
    now = datetime.now()
    month_keys = _month_keys(months, now)

    requests = [
        _request_block(db, LeaveRequest, "leave", "请假", month_keys),
        _request_block(db, EvPassRequest, "evpass", "电动车通行证", month_keys),
        _request_block(db, CertificateRequest, "certificate", "证明开具", month_keys),
        _request_block(db, SubmissionRequest, "submission", "报送盖章", month_keys),
    ]

    # 考勤：按场次的月份归堆，数四种状态
    monthly = {
        m: {"records": 0, **{code: 0 for code in ATTENDANCE_LABELS}}
        for m in month_keys
    }
    rows = (
        db.query(
            func.strftime("%Y-%m", AttendanceRecord.call_date),
            AttendanceRecord.id,
            AttendanceItem.status,
            func.count(AttendanceItem.id),
        )
        .join(AttendanceItem, AttendanceItem.record_id == AttendanceRecord.id)
        .group_by(
            func.strftime("%Y-%m", AttendanceRecord.call_date),
            AttendanceRecord.id,
            AttendanceItem.status,
        )
        .all()
    )
    seen_records: dict[str, set[int]] = {m: set() for m in month_keys}
    for month, record_id, status, count in rows:
        bucket = monthly.get(month)
        if bucket is None:
            continue
        seen_records[month].add(record_id)
        if status in bucket:
            bucket[status] += count

    # 出勤率 = (到 + 迟到) / 应到。请假单独列出来，不吃进分母也不吃进分子 ——
    # 请假的人本来就不该被算作缺勤，也不该算成到场
    attendance = []
    for month in month_keys:
        b = monthly[month]
        expected = b["present"] + b["late"] + b["leave"] + b["absent"]
        attended = b["present"] + b["late"]
        attendance.append({
            "month": month,
            # **b 里也有一个 records（初值 0），必须排在它后面，否则场次数被覆盖成 0
            **b,
            "records": len(seen_records[month]),
            "expected": expected,
            "rate": round(attended / expected, 3) if expected else None,
        })

    return {
        "months": month_keys,
        "generated_at": now.isoformat(timespec="seconds"),
        "requests": requests,
        "status_labels": STATUS_LABELS,
        "attendance_labels": ATTENDANCE_LABELS,
        "attendance": attendance,
    }
